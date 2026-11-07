"""SQL-backed tools the LLM agent can call.

Guardrails, in order:
1. Inputs are validated by Pydantic models (allowlisted metrics and buckets,
   device ID pattern, timezone-aware bounded time ranges).
2. SQL text is fixed. User values only ever travel as bound parameters; optional
   filters are added from a fixed set of fragments, never from user strings.
3. Every query runs on a read-only session with a statement timeout.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..db import Database
from ..models import (
    AnomaliesResult,
    AnomalyEpisode,
    DeviceEvent,
    DeviceEventsInput,
    DeviceInfo,
    FindAnomaliesInput,
    Incident,
    IncidentHistoryInput,
    MetricPoint,
    MetricsResult,
    QueryMetricsInput,
)

EPISODE_GAP = timedelta(minutes=30)  # flagged buckets closer than this merge into one episode
SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}

_QUERY_METRICS_SQL = """
SELECT date_bin(%(bucket)s::interval, ts, TIMESTAMPTZ '2000-01-01 00:00:00+00') AS bucket_start,
       min(value) AS min, avg(value) AS avg, max(value) AS max, count(*) AS samples
FROM readings
WHERE device_id = %(device_id)s AND metric = %(metric)s
  AND ts >= %(start)s AND ts < %(end)s
GROUP BY 1
ORDER BY 1
"""

# Anomaly detection runs entirely in SQL, in three stages:
#   1. a source of 5-minute buckets (raw readings averaged on the fly, or the rollup table)
#   2. a detector that gives each bucket a value v, an expected value mu and a z-score
#   3. shared post-processing: keep |z| >= threshold, merge flagged buckets into
#      episodes (gaps-and-islands), drop very short episodes
#
# Detector "rolling" (v1): z against the trailing 24 h of buckets. Simple, but the
#   daily load cycle inflates the spread, and a long anomaly leaks into its own baseline.
# Detector "seasonal" (v2): expected value = mean of the same 5-minute slot over the
#   previous 7 days, so the daily cycle is removed. Noise is the spread of those
#   residuals over the trailing 24 h, skipping the most recent hour so the start of an
#   anomaly does not dilute its own score.

_SOURCE_RAW = """
    SELECT device_id, metric,
           date_bin('5 minutes', ts, TIMESTAMPTZ '2000-01-01 00:00:00+00') AS bucket,
           avg(value) AS v
    FROM readings
    WHERE ts >= %(lookback_start)s AND ts < %(end)s {filters}
    GROUP BY 1, 2, 3
"""

_SOURCE_ROLLUP = """
    SELECT device_id, metric, bucket, v_avg AS v
    FROM readings_5min
    WHERE bucket >= %(lookback_start)s AND bucket < %(end)s {filters}
"""

_DETECTOR_ROLLING = """
scored AS (
    SELECT device_id, metric, bucket, v,
           avg(v::numeric) OVER w AS mu,
           stddev_samp(v::numeric) OVER w AS sd,
           count(*) OVER w AS n
    FROM buckets
    WINDOW w AS (PARTITION BY device_id, metric ORDER BY bucket
                 ROWS BETWEEN 288 PRECEDING AND 1 PRECEDING)
), detected AS (
    SELECT device_id, metric, bucket, v, mu::float8 AS mu, ((v - mu) / sd)::float8 AS z
    FROM scored
    WHERE bucket >= %(start)s AND n >= 72 AND sd > 0
)
"""

_DETECTOR_SEASONAL = """
seasonal AS (
    SELECT device_id, metric, bucket, v,
           -- Rounded on purpose: an unrounded numeric avg carries ~20 decimal places,
           -- which made the rolling stddev below ~15x slower (see AI_USAGE.md #4).
           round(avg(v::numeric) OVER s, 4) AS season,
           count(*) OVER s AS days_n
    FROM buckets
    WINDOW s AS (PARTITION BY device_id, metric, bucket::time ORDER BY bucket
                 ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING)
), resid AS (
    SELECT *, round(v::numeric - season, 4) AS r FROM seasonal WHERE days_n >= 3
), scored AS (
    SELECT *,
           avg(r) OVER w AS r_mu,
           stddev_samp(r) OVER w AS r_sd,
           count(*) OVER w AS n
    FROM resid
    WINDOW w AS (PARTITION BY device_id, metric ORDER BY bucket
                 ROWS BETWEEN 288 PRECEDING AND 12 PRECEDING)
), detected AS (
    SELECT device_id, metric, bucket, v, (season + r_mu)::float8 AS mu,
           ((r - r_mu) / r_sd)::float8 AS z
    FROM scored
    WHERE bucket >= %(start)s AND n >= 72 AND r_sd > 0
)
"""

_POSTPROCESS = """
, flagged AS (
    SELECT * FROM detected WHERE abs(z) >= %(z)s
), marked AS ("""

# Filled only from the fixed fragments above (source/detector/filters), never user input.
_FIND_ANOMALIES_SQL = """
WITH buckets AS ({source}),
{detector}""" + _POSTPROCESS + """
    SELECT *,
           CASE WHEN bucket - lag(bucket) OVER (PARTITION BY device_id, metric ORDER BY bucket)
                     <= %(gap)s::interval THEN 0 ELSE 1 END AS new_episode
    FROM flagged
), episodes AS (
    SELECT *, sum(new_episode) OVER (PARTITION BY device_id, metric ORDER BY bucket) AS episode
    FROM marked
)
SELECT device_id, metric,
       min(bucket) AS start,
       max(bucket) + interval '5 minutes' AS "end",
       (array_agg(v ORDER BY abs(z) DESC))[1] AS peak_value,
       (array_agg(mu ORDER BY abs(z) DESC))[1] AS baseline,
       (array_agg(z ORDER BY abs(z) DESC))[1] AS peak_z
FROM episodes
GROUP BY device_id, metric, episode
HAVING max(bucket) + interval '5 minutes' - min(bucket) >= %(min_duration)s::interval
ORDER BY max(abs(z)) DESC
LIMIT %(limit)s
"""  # noqa: S608


LOOKBACK = {"rolling": timedelta(hours=24), "seasonal": timedelta(days=8)}


class TelemetryTools:
    """The SQL tools, bound to one database. Shared by the API, MCP server, and agent.

    `detector` and `source` exist for evaluation and benchmarking; the defaults are
    the best-performing configuration (see results/).
    """

    def __init__(self, db: Database | None = None, detector: str = "seasonal",
                 source: str = "rollup") -> None:
        if detector not in LOOKBACK:
            raise ValueError(f"unknown detector {detector!r}")
        if source not in ("raw", "rollup"):
            raise ValueError(f"unknown source {source!r}")
        self.db = db or Database()
        self.detector = detector
        self.source = source

    # ------------------------------------------------------------ list_devices
    def list_devices(self) -> list[DeviceInfo]:
        with self.db.readonly() as conn:
            rows = conn.execute(
                "SELECT device_id, model, kind, site, installed_on::text AS installed_on "
                "FROM devices ORDER BY device_id"
            ).fetchall()
        return [DeviceInfo(**r) for r in rows]

    # ----------------------------------------------------------- query_metrics
    def query_metrics(self, params: QueryMetricsInput | dict[str, Any]) -> MetricsResult:
        p = QueryMetricsInput.model_validate(params)
        with self.db.readonly() as conn:
            rows = conn.execute(_QUERY_METRICS_SQL, p.model_dump()).fetchall()
        points = [MetricPoint(**r) for r in rows]
        if not points:
            return MetricsResult(device_id=p.device_id, metric=p.metric, bucket=p.bucket,
                                 points=[], overall_min=None, overall_max=None,
                                 overall_avg=None, peak_at=None)
        peak = max(points, key=lambda pt: pt.max)
        total = sum(pt.samples for pt in points)
        return MetricsResult(
            device_id=p.device_id,
            metric=p.metric,
            bucket=p.bucket,
            points=points,
            overall_min=min(pt.min for pt in points),
            overall_max=peak.max,
            overall_avg=sum(pt.avg * pt.samples for pt in points) / total,
            peak_at=peak.bucket_start,
        )

    # ---------------------------------------------------------- find_anomalies
    def find_anomalies(self, params: FindAnomaliesInput | dict[str, Any]) -> AnomaliesResult:
        p = FindAnomaliesInput.model_validate(params)
        filters = ""
        args: dict[str, Any] = {
            "start": p.start,
            "end": p.end,
            "lookback_start": p.start - LOOKBACK[self.detector],
            "z": p.z_threshold,
            "gap": EPISODE_GAP,
            "min_duration": timedelta(minutes=p.min_duration_minutes),
            "limit": p.limit,
        }
        # Optional filters come from this fixed set of fragments only.
        if p.device_id is not None:
            filters += " AND device_id = %(device_id)s"
            args["device_id"] = p.device_id
        if p.metric is not None:
            filters += " AND metric = %(metric)s"
            args["metric"] = p.metric
        source = (_SOURCE_ROLLUP if self.source == "rollup" else _SOURCE_RAW).format(
            filters=filters
        )
        detector = _DETECTOR_SEASONAL if self.detector == "seasonal" else _DETECTOR_ROLLING
        sql = _FIND_ANOMALIES_SQL.format(source=source, detector=detector)
        with self.db.readonly() as conn:
            rows = conn.execute(sql, args).fetchall()
        episodes = [
            AnomalyEpisode(
                device_id=r["device_id"],
                metric=r["metric"],
                start=r["start"],
                end=r["end"],
                duration_minutes=int((r["end"] - r["start"]).total_seconds() // 60),
                direction="high" if r["peak_z"] > 0 else "low",
                peak_value=round(r["peak_value"], 3),
                baseline=round(r["baseline"], 3),
                max_abs_z=round(abs(r["peak_z"]), 2),
            )
            for r in rows
        ]
        return AnomaliesResult(z_threshold=p.z_threshold, episodes=episodes)

    # ------------------------------------------------------- get_device_events
    def get_device_events(self, params: DeviceEventsInput | dict[str, Any]) -> list[DeviceEvent]:
        p = DeviceEventsInput.model_validate(params)
        allowed = [s for s, rank in SEVERITY_RANK.items() if rank >= SEVERITY_RANK[p.min_severity]]
        with self.db.readonly() as conn:
            rows = conn.execute(
                "SELECT ts, code, severity, message FROM device_events "
                "WHERE device_id = %(device_id)s AND ts >= %(start)s AND ts < %(end)s "
                "AND severity = ANY(%(severities)s) ORDER BY ts LIMIT %(limit)s",
                {**p.model_dump(), "severities": allowed},
            ).fetchall()
        return [DeviceEvent(**r) for r in rows]

    # ---------------------------------------------------- get_incident_history
    def get_incident_history(
        self, params: IncidentHistoryInput | dict[str, Any]
    ) -> list[Incident]:
        p = IncidentHistoryInput.model_validate(params)
        with self.db.readonly() as conn:
            rows = conn.execute(
                "SELECT incident_id, device_id, opened_at, closed_at, summary, root_cause "
                "FROM incidents WHERE device_id = %(device_id)s "
                "ORDER BY opened_at DESC LIMIT %(limit)s",
                p.model_dump(),
            ).fetchall()
        return [Incident(**r) for r in rows]

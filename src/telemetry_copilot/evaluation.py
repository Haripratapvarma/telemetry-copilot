"""Score find_anomalies against the injected ground-truth anomalies.

An episode is a true positive when it is on the same device, on one of the metrics
the anomaly affects, and overlaps the anomaly's interval (with a 60-minute grace
period after it ends). Recall counts each injected signal anomaly once; dropouts
are excluded because they remove data rather than distort it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .db import Database
from .models import AnomalyEpisode

GRACE = timedelta(minutes=60)


@dataclass
class Truth:
    anomaly_id: str
    device_id: str
    kind: str
    start: datetime
    end: datetime
    metrics: list[str]


@dataclass
class Score:
    true_positives: int
    false_positives: int
    detected: list[str]
    missed: list[str]
    n_episodes: int

    @property
    def precision(self) -> float:
        return self.true_positives / self.n_episodes if self.n_episodes else 0.0

    @property
    def recall(self) -> float:
        total = len(self.detected) + len(self.missed)
        return len(self.detected) / total if total else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def load_truth(db: Database, start: datetime, end: datetime) -> list[Truth]:
    """Signal anomalies that overlap [start, end). Reads the evaluation-only table."""
    with db.writable() as conn:
        rows = conn.execute(
            "SELECT anomaly_id, device_id, kind, start_ts, end_ts, affected_metrics "
            "FROM injected_anomalies WHERE kind <> 'sensor_dropout' "
            "AND start_ts < %s AND end_ts > %s ORDER BY anomaly_id",
            (end, start),
        ).fetchall()
    return [Truth(r[0], r[1], r[2], r[3], r[4], list(r[5])) for r in rows]


def _matches(ep: AnomalyEpisode, t: Truth) -> bool:
    return (
        ep.device_id == t.device_id
        and ep.metric in t.metrics
        and ep.start < t.end + GRACE
        and ep.end > t.start
    )


def score(episodes: list[AnomalyEpisode], truth: list[Truth]) -> Score:
    tp = sum(1 for ep in episodes if any(_matches(ep, t) for t in truth))
    detected = [t.anomaly_id for t in truth if any(_matches(ep, t) for ep in episodes)]
    missed = [t.anomaly_id for t in truth if t.anomaly_id not in detected]
    return Score(tp, len(episodes) - tp, detected, missed, len(episodes))

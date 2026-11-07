from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from telemetry_copilot.evaluation import load_truth, score
from telemetry_copilot.tools import TelemetryTools

pytestmark = pytest.mark.db

DAY10 = datetime(2026, 10, 11, tzinfo=UTC)  # day offset 10 = T01 overheat on PUMP-03
WINDOW = dict(start=datetime(2026, 10, 5, tzinfo=UTC), end=datetime(2026, 10, 13, tzinfo=UTC))


def test_list_devices(tools):
    devices = tools.list_devices()
    assert [d.device_id for d in devices] == ["COMP-02", "CONV-02", "PUMP-01", "PUMP-03"]
    assert devices[0].kind == "Air compressor"


def test_query_metrics_hourly_buckets(tools):
    r = tools.query_metrics(dict(device_id="PUMP-01", metric="pressure_bar",
                                 start=DAY10, end=DAY10 + timedelta(days=1)))
    assert len(r.points) == 24
    assert all(p.samples == 60 for p in r.points)
    assert all(p.min <= p.avg <= p.max for p in r.points)


def test_query_metrics_finds_overheat_peak(tools):
    r = tools.query_metrics(dict(device_id="PUMP-03", metric="temperature_c",
                                 start=DAY10, end=DAY10 + timedelta(days=1)))
    assert r.overall_max > 75
    assert DAY10 + timedelta(hours=14) <= r.peak_at <= DAY10 + timedelta(hours=17)


def test_query_metrics_is_timezone_correct(tools):
    """The same instant expressed in Central time must return identical data."""
    chicago = ZoneInfo("America/Chicago")
    utc = tools.query_metrics(dict(device_id="PUMP-03", metric="temperature_c",
                                   start=DAY10, end=DAY10 + timedelta(hours=6)))
    local = tools.query_metrics(dict(device_id="PUMP-03", metric="temperature_c",
                                     start=DAY10.astimezone(chicago),
                                     end=(DAY10 + timedelta(hours=6)).astimezone(chicago)))
    assert [p.avg for p in utc.points] == [p.avg for p in local.points]


def test_query_metrics_empty_range(tools):
    r = tools.query_metrics(dict(device_id="PUMP-01", metric="current_a",
                                 start=datetime(2025, 1, 1, tzinfo=UTC),
                                 end=datetime(2025, 1, 2, tzinfo=UTC)))
    assert r.points == [] and r.overall_max is None


def test_query_metrics_shows_dropout_gap(tools):
    start = datetime(2026, 10, 9, 0, tzinfo=UTC)  # T03 dropout: day 8, 02:00-03:30
    r = tools.query_metrics(dict(device_id="PUMP-01", metric="current_a", start=start,
                                 end=start + timedelta(hours=6), bucket="15 minutes"))
    assert sum(p.samples for p in r.points) == 6 * 60 - 90


def test_find_anomalies_detects_overheat(tools):
    r = tools.find_anomalies(dict(device_id="PUMP-03", **WINDOW))
    temp = [e for e in r.episodes if e.metric == "temperature_c"]
    assert temp, "overheat not detected"
    ep = temp[0]
    assert ep.direction == "high"
    assert DAY10 + timedelta(hours=13) <= ep.start <= DAY10 + timedelta(hours=16)
    assert ep.peak_value > ep.baseline + 10


def test_find_anomalies_detects_pressure_drop_as_low(tools):
    r = tools.find_anomalies(dict(device_id="COMP-02", metric="pressure_bar", **WINDOW))
    assert r.episodes and r.episodes[0].direction == "low"


def test_clean_device_has_no_anomalies(tools):
    assert tools.find_anomalies(dict(device_id="CONV-02", **WINDOW)).episodes == []


def test_sources_agree(db):
    raw = TelemetryTools(db, source="raw").find_anomalies(dict(**WINDOW))
    rollup = TelemetryTools(db, source="rollup").find_anomalies(dict(**WINDOW))
    key = lambda r: [(e.device_id, e.metric, e.start, e.end) for e in r.episodes]  # noqa: E731
    assert key(raw) == key(rollup)


def test_fleet_scan_scores_perfectly_on_test_data(db, tools):
    truth = load_truth(db, WINDOW["start"], WINDOW["end"])
    s = score(tools.find_anomalies(dict(**WINDOW)).episodes, truth)
    assert s.recall == 1.0
    assert s.precision >= 0.75


def test_unknown_detector_is_rejected(db):
    with pytest.raises(ValueError):
        TelemetryTools(db, detector="magic")


def test_device_events_severity_filter(tools):
    start, end = datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 13, tzinfo=UTC)
    crit = tools.get_device_events(dict(device_id="PUMP-03", start=start, end=end,
                                        min_severity="critical"))
    everything = tools.get_device_events(dict(device_id="PUMP-03", start=start, end=end,
                                              min_severity="info"))
    assert crit and all(e.severity == "critical" for e in crit)
    assert len(everything) > len(crit)
    assert [e.ts for e in everything] == sorted(e.ts for e in everything)


def test_incident_history_newest_first(tools):
    inc = tools.get_incident_history(dict(device_id="PUMP-03"))
    assert len(inc) == 2  # one historical + T01
    assert inc[0].opened_at > inc[1].opened_at
    assert inc[0].root_cause == "Cooling fan failure"
    assert len(tools.get_incident_history(dict(device_id="PUMP-03", limit=1))) == 1

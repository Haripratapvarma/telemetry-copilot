from datetime import datetime, timedelta

import numpy as np
import pytest

from telemetry_copilot.simulator import (
    METRICS,
    AnomalySpec,
    TelemetrySimulator,
    _at,
    default_anomalies,
    default_fleet,
)

FLEET = default_fleet()
TWO = [d for d in FLEET if d.device_id in ("PUMP-01", "CHIL-01")]


def frames(sim):
    return {dev.device_id: df for dev, df in sim.iter_device_frames()}


def series(df, metric):
    return df[df.metric == metric].set_index("ts")["value"]


def test_default_fleet_has_20_devices_with_unique_ids():
    assert len(FLEET) == 20
    assert len({d.device_id for d in FLEET}) == 20


def test_default_schedule_references_real_devices():
    ids = {d.device_id for d in FLEET}
    anomalies = default_anomalies()
    assert len(anomalies) == 14
    assert all(a.device_id in ids for a in anomalies)
    assert len({a.anomaly_id for a in anomalies}) == len(anomalies)


def test_row_count_is_one_reading_per_minute_per_metric():
    sim = TelemetrySimulator(devices=TWO, anomalies=[], days=2)
    out = frames(sim)
    for df in out.values():
        assert len(df) == 2 * 1440 * len(METRICS)


def test_same_seed_is_deterministic():
    a = frames(TelemetrySimulator(devices=TWO, anomalies=[], days=1, seed=5))
    b = frames(TelemetrySimulator(devices=TWO, anomalies=[], days=1, seed=5))
    for k in a:
        assert a[k].equals(b[k])


def test_different_seed_changes_values():
    a = frames(TelemetrySimulator(devices=TWO, anomalies=[], days=1, seed=5))
    b = frames(TelemetrySimulator(devices=TWO, anomalies=[], days=1, seed=6))
    assert not np.allclose(a["PUMP-01"]["value"].to_numpy(), b["PUMP-01"]["value"].to_numpy())


def test_values_are_physically_plausible():
    df = frames(TelemetrySimulator(devices=TWO, anomalies=[], days=3))["PUMP-01"]
    assert (series(df, "vibration_mm_s") > 0).all()
    assert (series(df, "current_a") >= 0).all()
    temp = series(df, "temperature_c")
    assert 45 < temp.mean() < 70


def test_overheat_raises_temperature_by_roughly_its_magnitude():
    spec = AnomalySpec("X", "PUMP-01", "overheat", _at(1, 10), 120, 20.0, "test")
    sim = TelemetrySimulator(devices=TWO, anomalies=[spec], days=2)
    temp = series(frames(sim)["PUMP-01"], "temperature_c")
    start = sim.start + timedelta(minutes=spec.start_offset_min)
    during = temp[start : start + timedelta(minutes=120)]
    before = temp[start - timedelta(hours=3) : start]
    assert during.max() - before.mean() > 15


def test_pressure_drop_lowers_pressure():
    spec = AnomalySpec("X", "PUMP-01", "pressure_drop", _at(1, 10), 120, -1.0, "test")
    sim = TelemetrySimulator(devices=TWO, anomalies=[spec], days=2)
    p = series(frames(sim)["PUMP-01"], "pressure_bar")
    start = sim.start + timedelta(minutes=spec.start_offset_min)
    mid = p[start + timedelta(minutes=40) : start + timedelta(minutes=80)]
    before = p[start - timedelta(hours=2) : start]
    assert before.mean() - mid.mean() > 0.8


def test_anomaly_only_affects_its_own_device():
    spec = AnomalySpec("X", "PUMP-01", "overheat", _at(1, 10), 120, 20.0, "test")
    clean = frames(TelemetrySimulator(devices=TWO, anomalies=[], days=2))
    dirty = frames(TelemetrySimulator(devices=TWO, anomalies=[spec], days=2))
    assert clean["CHIL-01"].equals(dirty["CHIL-01"])
    assert not clean["PUMP-01"].equals(dirty["PUMP-01"])


def test_sensor_dropout_removes_rows_for_all_metrics():
    spec = AnomalySpec("X", "PUMP-01", "sensor_dropout", _at(0, 6), 90, 0.0, "t", ticketed=False)
    df = frames(TelemetrySimulator(devices=TWO, anomalies=[spec], days=1))["PUMP-01"]
    assert len(df) == (1440 - 90) * len(METRICS)


def test_events_are_emitted_for_anomalies():
    specs = [
        AnomalySpec("X", "PUMP-01", "overheat", _at(0, 6), 120, 20.0, "t"),
        AnomalySpec("Y", "CHIL-01", "sensor_dropout", _at(0, 9), 30, 0.0, "t", ticketed=False),
    ]
    events = TelemetrySimulator(devices=TWO, anomalies=specs, days=1).build_events()
    pump = events[(events.device_id == "PUMP-01") & (events.code == "E201")]
    assert set(pump.severity) == {"warning", "critical"}
    chil = events[events.device_id == "CHIL-01"]
    assert {"E900", "E901"} <= set(chil.code)
    assert events.ts.is_monotonic_increasing


def test_incidents_only_for_ticketed_anomalies():
    specs = [
        AnomalySpec("X", "PUMP-01", "overheat", _at(0, 6), 120, 20.0, "fan"),
        AnomalySpec("Y", "PUMP-01", "sensor_dropout", _at(0, 12), 30, 0.0, "t", ticketed=False),
    ]
    inc = TelemetrySimulator(devices=TWO, anomalies=specs, days=1).build_incidents()
    assert "X" in set(inc.anomaly_id) and "Y" not in set(inc.anomaly_id)
    assert inc.incident_id.is_unique


def test_anomalies_past_the_horizon_are_dropped():
    sim = TelemetrySimulator(days=5)
    assert all(a.start_offset_min < 5 * 1440 for a in sim.anomalies)


def test_naive_start_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        TelemetrySimulator(start=datetime(2026, 10, 1))


def test_ground_truth_timestamps_are_utc_iso():
    truth = TelemetrySimulator(days=30).ground_truth()
    assert truth[0]["start"].endswith("+00:00")

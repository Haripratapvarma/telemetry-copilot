"""Benchmark tool latency under three storage setups.

  1. raw, no indexes       - the naive first version
  2. raw + indexes         - composite (device_id, metric, ts) B-tree + BRIN on ts
  3. indexes + rollup      - fleet-wide anomaly scans read the 5-minute rollup

Each query runs with random parameters; we report p50 and p95 in milliseconds.
This script drops and recreates indexes, so run it on a dev database only.

Usage: STATEMENT_TIMEOUT_MS=600000 python scripts/benchmark_queries.py
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from telemetry_copilot.db import Database, run_sql_file
from telemetry_copilot.models import METRICS_LIST
from telemetry_copilot.tools import TelemetryTools

DATA_START = datetime(2026, 10, 9, tzinfo=UTC)  # leave 8 days of history for baselines
DATA_END = datetime(2026, 10, 31, tzinfo=UTC)
DROP_INDEXES = """
DROP INDEX IF EXISTS readings_device_metric_ts;
DROP INDEX IF EXISTS readings_ts_brin;
DROP INDEX IF EXISTS device_events_device_ts;
DROP INDEX IF EXISTS incidents_device_opened;
"""


def percentile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def timed(fn: Callable[[], object], runs: int, warmup: int = 1) -> dict[str, float]:
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return {"p50_ms": round(statistics.median(samples), 1),
            "p95_ms": round(percentile(samples, 0.95), 1), "runs": runs}


def random_window(rng: random.Random, days: int) -> tuple[datetime, datetime]:
    latest = DATA_END - timedelta(days=days) - DATA_START
    start = DATA_START + timedelta(hours=rng.randrange(int(latest.total_seconds() // 3600)))
    return start, start + timedelta(days=days)


def run_suite(tools: TelemetryTools, devices: list[str], rng: random.Random,
              runs: int, slow_runs: int) -> dict[str, dict[str, float]]:
    def q_metrics(days: int) -> Callable[[], object]:
        def f() -> object:
            s, e = random_window(rng, days)
            return tools.query_metrics(dict(device_id=rng.choice(devices),
                                            metric=rng.choice(METRICS_LIST),
                                            start=s, end=e, bucket="1 hour"))
        return f

    def q_anom_device() -> object:
        s, e = random_window(rng, 7)
        return tools.find_anomalies(dict(device_id=rng.choice(devices), start=s, end=e))

    def q_anom_fleet() -> object:
        s, e = random_window(rng, 7)
        return tools.find_anomalies(dict(start=s, end=e))

    def q_events() -> object:
        s, e = random_window(rng, 7)
        return tools.get_device_events(dict(device_id=rng.choice(devices), start=s, end=e,
                                            min_severity="info"))

    def q_incidents() -> object:
        return tools.get_incident_history(dict(device_id=rng.choice(devices)))

    suite = {
        "query_metrics (1 day, hourly)": (q_metrics(1), runs),
        "query_metrics (7 days, hourly)": (q_metrics(7), runs),
        "find_anomalies (1 device, 7 days)": (q_anom_device, slow_runs),
        "find_anomalies (fleet, 7 days)": (q_anom_fleet, slow_runs),
        "get_device_events (7 days)": (q_events, runs),
        "get_incident_history": (q_incidents, runs),
    }
    out = {}
    for name, (fn, n) in suite.items():
        out[name] = timed(fn, n)
        print(f"    {name:36} p50 {out[name]['p50_ms']:9.1f} ms   p95 {out[name]['p95_ms']:9.1f} ms")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=40)
    ap.add_argument("--slow-runs", type=int, default=8)
    ap.add_argument("--out", type=Path, default=Path("results/latency_benchmark.json"))
    args = ap.parse_args()

    db = Database()
    devices = [d.device_id for d in TelemetryTools(db).list_devices()]
    with db.writable() as conn:
        n_rows = conn.execute("SELECT count(*) FROM readings").fetchone()[0]
    print(f"readings: {n_rows:,} rows, {len(devices)} devices\n")

    results: dict[str, object] = {
        "rows": n_rows,
        "machine": f"{platform.system()} {platform.machine()}, {platform.python_version()}",
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "configs": {},
    }
    configs = [
        ("1_raw_no_indexes", "raw", False),
        ("2_raw_with_indexes", "raw", True),
        ("3_indexes_plus_rollup", "rollup", True),
    ]
    for name, source, indexed in configs:
        with db.writable() as conn:
            conn.autocommit = True
            if indexed:
                run_sql_file(conn, "indexes.sql")
            else:
                conn.execute(DROP_INDEXES)
            conn.execute("ANALYZE")
        print(f"  [{name}]")
        tools = TelemetryTools(db, source=source)
        results["configs"][name] = run_suite(tools, devices, random.Random(7), args.runs,
                                             args.slow_runs)
        print()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()

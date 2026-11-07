"""Generate simulated telemetry and load it into PostgreSQL.

Usage:
    python -m telemetry_copilot.load                 # 20 devices, 30 days, with indexes
    python -m telemetry_copilot.load --no-indexes    # baseline for the latency benchmark
"""

from __future__ import annotations

import argparse
import io
import json
import time
from pathlib import Path

import psycopg

from .db import Database, run_sql_file
from .simulator import TelemetrySimulator


def _copy_frame(conn: psycopg.Connection, table: str, columns: list[str], frame) -> None:
    buf = io.StringIO()
    frame[columns].to_csv(buf, index=False, header=False, date_format="%Y-%m-%dT%H:%M:%S%z")
    buf.seek(0)
    with conn.cursor() as cur:
        with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN WITH (FORMAT csv)") as cp:
            while chunk := buf.read(1 << 20):
                cp.write(chunk)


def load(sim: TelemetrySimulator, db: Database, with_indexes: bool = True,
         with_rollup: bool = True, ground_truth_path: Path | None = None,
         verbose: bool = True) -> dict[str, int]:
    t0 = time.perf_counter()
    counts: dict[str, int] = {}
    with db.writable() as conn:
        run_sql_file(conn, "schema.sql")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO devices (device_id, model, kind, site, installed_on) "
                "VALUES (%s, %s, %s, %s, %s)",
                [(d.device_id, d.model, d.profile.kind, d.site, d.installed_on)
                 for d in sim.devices],
            )
        total = 0
        for device, frame in sim.iter_device_frames():
            _copy_frame(conn, "readings", ["device_id", "ts", "metric", "value"], frame)
            total += len(frame)
            if verbose:
                print(f"  {device.device_id}: {len(frame):,} readings")
        counts["readings"] = total

        events = sim.build_events()
        _copy_frame(conn, "device_events", ["device_id", "ts", "code", "severity", "message"],
                    events)
        counts["device_events"] = len(events)

        incidents = sim.build_incidents()
        _copy_frame(conn, "incidents", ["incident_id", "device_id", "opened_at", "closed_at",
                                        "summary", "root_cause", "anomaly_id"], incidents)
        counts["incidents"] = len(incidents)

        truth = sim.ground_truth()
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO injected_anomalies VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [(g["anomaly_id"], g["device_id"], g["kind"], g["start"], g["end"],
                  g["magnitude"], g["metrics"], g["root_cause"]) for g in truth],
            )
        counts["injected_anomalies"] = len(truth)

        if with_indexes:
            run_sql_file(conn, "indexes.sql")
        if with_rollup:
            run_sql_file(conn, "rollup.sql")
        # Grant read access if the read-only role exists (Docker creates it).
        conn.execute(
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'copilot_ro') THEN "
            "GRANT SELECT ON ALL TABLES IN SCHEMA public TO copilot_ro; END IF; END $$;"
        )
        conn.commit()
    with db.writable() as conn:
        conn.autocommit = True
        conn.execute("VACUUM ANALYZE")

    if ground_truth_path:
        ground_truth_path.parent.mkdir(parents=True, exist_ok=True)
        ground_truth_path.write_text(json.dumps(sim.ground_truth(), indent=2))
    if verbose:
        print(f"Loaded {counts} in {time.perf_counter() - t0:.1f}s")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-indexes", action="store_true")
    parser.add_argument("--no-rollup", action="store_true")
    parser.add_argument("--ground-truth", type=Path, default=Path("data/ground_truth.json"))
    args = parser.parse_args()
    sim = TelemetrySimulator(days=args.days, seed=args.seed)
    load(sim, Database(), with_indexes=not args.no_indexes, with_rollup=not args.no_rollup,
         ground_truth_path=args.ground_truth)


if __name__ == "__main__":
    main()

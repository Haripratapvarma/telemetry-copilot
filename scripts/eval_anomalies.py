"""Compare anomaly detectors and z thresholds against the injected ground truth.

Usage: python scripts/eval_anomalies.py [--out results/anomaly_eval.json]
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from telemetry_copilot.db import Database
from telemetry_copilot.evaluation import load_truth, score
from telemetry_copilot.tools import TelemetryTools

START = datetime(2026, 10, 2, tzinfo=UTC)
END = datetime(2026, 10, 31, tzinfo=UTC)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("results/anomaly_eval.json"))
    ap.add_argument("--thresholds", default="3,3.5,4,5,6")
    args = ap.parse_args()

    db = Database()
    truth = load_truth(db, START, END)
    print(f"{len(truth)} injected signal anomalies in {START:%Y-%m-%d}..{END:%Y-%m-%d}\n")
    results = []
    header = f"{'detector':9} {'z':>4} {'episodes':>8} {'prec':>6} {'recall':>6} {'f1':>5}  missed"
    print(header)
    print("-" * len(header))
    for detector in ("rolling", "seasonal"):
        tools = TelemetryTools(db, detector=detector, source="rollup")
        for z in (float(x) for x in args.thresholds.split(",")):
            t0 = time.perf_counter()
            res = tools.find_anomalies(dict(start=START, end=END, z_threshold=z, limit=100))
            elapsed = time.perf_counter() - t0
            s = score(res.episodes, truth)
            results.append(dict(detector=detector, z=z, episodes=s.n_episodes,
                                precision=round(s.precision, 3), recall=round(s.recall, 3),
                                f1=round(s.f1, 3), missed=s.missed, seconds=round(elapsed, 2)))
            print(f"{detector:9} {z:4.1f} {s.n_episodes:8d} {s.precision:6.0%} {s.recall:6.0%} "
                  f"{s.f1:5.2f}  {','.join(s.missed) or '-'}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2))
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()

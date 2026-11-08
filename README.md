# Telemetry Copilot

An AI assistant that answers plain-English questions about industrial device telemetry,
such as *"Why did PUMP-03 overheat last Tuesday?"*, by combining SQL analytics over sensor
data with retrieval over maintenance manuals and incident reports.

Built by **Hari Pratap Varma Alluri**, extending experience building a production telemetry
gateway. The simulated data mirrors the shape of real gateway output: per-device, per-metric
time series with error codes and maintenance tickets.

> **Status:** Phase 1 of 4 complete (data layer, SQL tools, guardrails, tests, benchmarks).
> Next: RAG over documents → FastAPI + MCP server → LLM agent with evals.

## What's here so far

| Layer | Status |
|---|---|
| Telemetry simulator: 20 devices × 4 metrics × 1/min × 30 days = **3.46M readings**, 14 injected anomalies with ground truth | ✅ |
| PostgreSQL schema, loader (COPY), indexes, 5-minute rollup | ✅ |
| Tools: `list_devices`, `query_metrics`, `find_anomalies`, `get_device_events`, `get_incident_history` | ✅ |
| Guardrails: Pydantic input validation, parameterized SQL, SELECT-only DB role, statement timeout | ✅ |
| 53 pytest tests (93% coverage), ruff, GitHub Actions CI with a Postgres service | ✅ |
| Anomaly-detection eval and latency benchmark (reproducible scripts) | ✅ |
| RAG over manuals and incident reports (pgvector) | Phase 2 |
| FastAPI service and MCP server over the same tools | Phase 3 |
| LLM agent (`/ask`) with tool selection, citations, and an answer-accuracy eval | Phase 3–4 |

## Results (all measured; rerun with the scripts below)

### Anomaly detection vs. injected ground truth

Scored against the 12 injected signal anomalies (sensor dropouts excluded), fleet-wide over Oct 2–31.

| Detector | z | Precision | Recall | F1 |
|---|---|---|---|---|
| v1 rolling 24 h z-score | 4.0 | 100% | 67% | 0.80 |
| **v2 seasonal baseline** (default) | **5.0** | **94%** | **100%** | **0.97** |
| v2 on **held-out data** (different seed) | 5.0 | 88% | 100% | 0.94 |

v1 missed subtle events because the daily load cycle inflated its spread, and long anomalies
leaked into their own baseline. v2 compares each 5-minute bucket with the same time of day
over the prior week, and estimates noise from a window that skips the most recent hour.
Full sweep: [`results/anomaly_eval.json`](results/anomaly_eval.json),
[`results/anomaly_eval_holdout.json`](results/anomaly_eval_holdout.json).

### Query latency (3.46M rows)

| Query | Before | After | Change |
|---|---|---|---|
| `query_metrics` (1 day, typical / p50) | 76 ms (no index) | 11 ms | composite `(device_id, metric, ts)` index, ~7× faster |
| `find_anomalies` (1 device, 7 days, p95) | 205 ms | 134 ms | index + 5-minute rollup |
| `find_anomalies` (fleet, 7 days, p95) | 2.83 s | 1.90 s | 5-minute rollup, ~33% faster |

Measured on a Windows 11 laptop, PostgreSQL 16 in Docker Desktop
([`results/latency_benchmark.json`](results/latency_benchmark.json)).
Small queries have a ~30 ms p95 floor from opening a new connection per call; connection
pooling is the next fix. Earlier, profiling found a numeric-precision issue that made fleet
scans ~15× slower (32.6 s → 2.1 s on a Linux VM, see `AI_USAGE.md` #4). That fix is already
included in the numbers above.

### Bugs caught by validation

Seven issues in AI-assisted code were caught by tests, evals, profiling, or review before they
shipped, including a read-only bypass that let a `DELETE` succeed.
See [`AI_USAGE.md`](AI_USAGE.md).

## Architecture

```
 simulator.py ──COPY──▶ PostgreSQL 16 + pgvector
                        ├─ devices, readings (3.46M), device_events, incidents
                        ├─ readings_5min (rollup)
                        └─ injected_anomalies (ground truth, eval only)
                               ▲
                   read-only role, statement timeout, always rollback
                               │
                  tools/sql_tools.py  (Pydantic-validated inputs/outputs)
                               │
          ┌────────────────────┼─────────────────────┐
     FastAPI (phase 3)    MCP server (phase 3)   LLM agent /ask (phase 3)
```

## Run it locally

Requirements: Python 3.12+, Docker Desktop (or a local PostgreSQL 16 with pgvector).

```bash
git clone https://github.com/<you>/telemetry-copilot && cd telemetry-copilot
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env

docker compose up -d db                  # Postgres + pgvector, creates the read-only role
python -m telemetry_copilot.load         # ~1 min: generates and loads 3.46M readings

pytest                                   # 53 tests; loads a small dataset into telemetry_test
python scripts/eval_anomalies.py         # detector precision/recall sweep
STATEMENT_TIMEOUT_MS=600000 python scripts/benchmark_queries.py   # ~15 min
```

Try a tool directly:

```python
from telemetry_copilot.tools import TelemetryTools
t = TelemetryTools()
r = t.query_metrics({"device_id": "PUMP-03", "metric": "temperature_c",
                     "start": "2026-10-27T00:00:00Z", "end": "2026-10-28T00:00:00Z"})
print(r.overall_max, r.peak_at)        # ~83.9 °C at 16:00 UTC: the injected cooling-fan failure

for e in t.find_anomalies({"start": "2026-10-20T00:00:00Z", "end": "2026-10-31T00:00:00Z"}).episodes:
    print(e.device_id, e.metric, e.start, e.direction, e.peak_value)
```

## Project layout

```
src/telemetry_copilot/
  simulator.py      fleet, metric profiles, anomaly schedule, events, incidents
  load.py           schema + COPY loader + indexes + rollup
  db.py             writable vs read-only connections
  models.py         Pydantic tool inputs/outputs (the first guardrail)
  tools/sql_tools.py
  evaluation.py     scoring detections against ground truth
db/                 schema.sql, indexes.sql, rollup.sql, init/ (Docker: extensions, read-only role)
scripts/            eval_anomalies.py, benchmark_queries.py
tests/              simulator, validation, tools, guardrails
results/            measured outputs referenced above
AI_USAGE.md         what AI tools generated and what review caught
```

## Known limitations (next improvements)

- **Past anomalies contaminate the seasonal baseline.** The Oct 27 PUMP-03 overheat sits in
  the next week's same-time-of-day average, so a normal Oct 30 reading gets flagged as "low".
  This is most of v2's false positives. Fix to try: exclude buckets already flagged, or use a
  median baseline.
- `peak_value` is the 5-minute average with the largest |z|, not the raw maximum
  (73.3 °C vs. an 83.9 °C raw peak for PUMP-03). The agent should call `query_metrics` for exact peaks.
- The held-out set reuses the anomaly *schedule* with different noise. A randomized schedule
  would be a stronger test.
- Fleet-wide 7-day scans take ~2.3 s on a 2-vCPU VM. Incremental rollups or per-device
  parallelism would bring this down.
- `docker-compose.yml` and the CI workflow are written, but not yet run in this environment.
  They will be verified on the first push to GitHub.

## Design decisions

- **Long-format readings** `(device_id, ts, metric, value)`: adding a metric needs no schema change, and every tool query fits one composite index.
- **Detection in SQL**, not pandas: the database does the heavy lifting, so tools stay fast and the LLM never pulls millions of rows.
- **Ground truth lives in its own table** that the tools never read, so the agent can't "cheat" during evaluation.
- **Timezone-aware everything**: naive datetimes are rejected at the API boundary, and ranges are half-open `[start, end)`.

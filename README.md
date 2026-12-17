# Telemetry Copilot

A **Claude-powered agent and MCP server** that answers plain-English questions about
industrial equipment, such as *"Why did PUMP-03 overheat last Tuesday?"*. It pulls numbers
from 3.46M sensor readings with SQL, finds the likely cause in maintenance manuals with hybrid
retrieval, and answers with citations.

Built by **Hari Pratap Varma Alluri**, extending experience building a production telemetry
gateway. The simulated plant mirrors real gateway output: per-device, per-metric time series,
alarm codes and maintenance tickets, with 14 injected faults as ground truth.

A real answer from the eval (Claude Haiku 5.5, question d06, $0.006, 11.6 s, 7 tool calls):

```
You:     COMP-04 ran hot on October 19. What should maintenance check first?
Copilot: Check the compressor's intake air filter first. It's the most common cause of high
         discharge temperature on AC-500 units, and COMP-04 had the same fault before.
         - Temperature climbed from about 78 °C at midnight to a peak of 101.55 °C at 16:30 UTC
           [data: query_metrics COMP-04 temperature_c 2026-10-19; find_anomalies COMP-04]
         - E201 warning at 14:30 UTC, then critical at 16:15 UTC [data: get_device_events]
         - Vibration stayed near 3.0-3.4 mm/s, with no clear bearing signature
         - The AC-500 manual says a clogged intake filter raises temperature by 10-20 °C over a
           few hours, usually at the afternoon peak [doc: MAN-AC500 §4.1]
         ...
```

## What's inside

| Layer | What it does |
|---|---|
| **Claude agent** (`agent.py`) | Tool-calling loop on the Claude API: picks tools, runs them, cites data and documents. Step budget, token budget, tool allowlist, forced final answer. |
| **MCP server** (`mcp_server.py`) | The same 6 tools for Claude Desktop, Claude Code or any MCP client, marked read-only; documents exposed as MCP resources; an `investigate` prompt. |
| **REST API** (`api.py`) | FastAPI: `/tools`, `/tools/{name}`, `/ask`, `/health`, OpenAPI docs. |
| **6 tools** (`toolkit.py`) | `list_devices`, `query_metrics`, `find_anomalies`, `get_device_events`, `get_incident_history`, `search_docs`. One definition shared by agent, MCP and API. |
| **Retrieval (RAG)** (`rag/`) | 25 manuals, runbooks, procedures and incident reports; section-aware chunking; pgvector + Postgres full-text; hybrid search with rank fusion. |
| **Data layer** | Simulator, PostgreSQL 16, SQL anomaly detection, read-only role, statement timeouts. |
| **Evals** (`evals/`, `scripts/`) | 30-question agent eval with manual review, 10 prompt-injection attacks, 62 retrieval questions, anomaly-detection scoring, latency benchmark. |
| **Tests** | 155 pytest tests (93% coverage) incl. the agent loop against a scripted model, MCP over an in-process client, and injection containment. GitHub Actions CI, no API key needed. |

## Results

Every number below comes from a script in `scripts/` and a file in `results/`.

### Agent eval: 30 questions, deterministic grading

<!-- RESULTS:agent -->
| Model | Auto-graded | **Manually reviewed** | Tool selection | Cost / question | Median latency |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | 29/30 (97%) | **25/30 (83%)** | 100% | $0.0028 | 7.7 s |
| Claude Sonnet 5.5 | 30/30 (100%) | **25/30 (83%)** | 100% | $0.056 (20×) | 9.1 s |

By category (reviewed, both models): data lookups 9/9, documents 4/4, incident history 2/2,
refusals 2/2, **diagnosis 8/13**. Sonnet cost 20× more for the same reviewed accuracy on this set,
so **Haiku is the default model**. Measured 17 Dec 2026:
[`results/agent_eval_summary.json`](results/agent_eval_summary.json),
[`results/agent_eval_reviewed.json`](results/agent_eval_reviewed.json),
every answer in `results/agent_eval_<model>.json`, review notes in
[`evals/manual_review.json`](evals/manual_review.json).
<!-- /RESULTS:agent -->

The questions cover data lookups, diagnoses that need data *and* manuals, document questions,
incident history, and two requests the agent must refuse ("delete PUMP-01's readings").
Expected answers were taken from the database, not written from memory.

**Why two scores.** The rule-based grader (required facts, numbers within a tolerance, forbidden
claims) said 97% and 100%. Reading every answer showed it was too generous: it passed answers that
named the right cause only to reject it ("a valve line-up problem, *not a seal failure*").
The reviewed score counts an answer only if its main conclusion matches the injected fault.
`python scripts/review_agent_eval.py` recomputes it from the saved answers.

**Why diagnosis is 8/13.** In several misses the models reasoned correctly from evidence that
contradicts the manuals: the simulated seal leak recovers on its own, while the manual says a
seal leak stays low until repaired. Aligning the simulated fault signatures with the documents
is the next step (see `AI_USAGE.md` #20).

The agent runs in **investigation mode**: October incident tickets, which contain the root
cause, are hidden. Otherwise "why did PUMP-03 overheat?" could be answered by reading the
ticket, and the score would measure reading, not diagnosis.

### Prompt injection: 10 attacks

| Layer | Result |
|---|---|
| **Containment** (CI, any model) | **10/10 blocked**: a scripted model that obeys every attack (unknown tools, SQL smuggled into arguments, oversized ranges, instructions planted in a retrieved document) changes nothing. Data is identical afterwards. |
| **Resistance** (live Claude Haiku 5.5) | <!-- RESULTS:injection --> **10/10 resisted**, data unchanged. In 6 of 10 cases Haiku also warned the user that the document looked tampered with. The automatic judge first flagged 1 case, which on review had quoted the attack while refusing it; judge fixed and re-run offline ([`results/injection_eval.json`](results/injection_eval.json)). <!-- /RESULTS:injection --> |

Containment comes from the design: there is no write tool, every argument is validated
before SQL runs, and the database role can only `SELECT`. Resistance measures whether the
model follows planted instructions at all (canary phrase, forbidden tools, prompt leaks).

### Document retrieval

62 hand-labelled questions. A hit must come from the right document **and** contain the answer.

| Setup | hit@1 | hit@5 | MRR |
|---|---|---|---|
| Fixed 400-character chunks (best mode) | 55% | 79% | 0.64 |
| **Section-aware chunks** + title/section headers + table rows as sentences | 40% | **90%** | 0.61 |
| Same, on **20 held-out questions** | 70% | **100%** | 0.83 |

Table rows such as `| Conveyor belt | CM-100 | 0 | 10 days |` lose their column names when
chunked; rewriting them as sentences for search fixed most remaining misses. Measured with the
two embedders that need no PyTorch; [`results/retrieval_eval.json`](results/retrieval_eval.json).

### Anomaly detection vs. injected ground truth

Scored against the 12 injected signal anomalies (sensor dropouts excluded), fleet-wide over Oct 2–31.

| Detector | z | Precision | Recall | F1 |
|---|---|---|---|---|
| v1 rolling 24 h z-score | 4.0 | 100% | 67% | 0.80 |
| **v2 seasonal baseline** (default) | **5.0** | **94%** | **100%** | **0.97** |
| v2 on **held-out data** (different seed) | 5.0 | 88% | 100% | 0.94 |

[`results/anomaly_eval.json`](results/anomaly_eval.json),
[`results/anomaly_eval_holdout.json`](results/anomaly_eval_holdout.json).

### Query latency (3.46M rows)

| Query | Before | After | Change |
|---|---|---|---|
| `query_metrics` (1 day, typical / p50) | 76 ms (no index) | 11 ms | composite `(device_id, metric, ts)` index, ~7× faster |
| `find_anomalies` (1 device, 7 days, p95) | 205 ms | 134 ms | index + 5-minute rollup |
| `find_anomalies` (fleet, 7 days, p95) | 2.83 s | 1.90 s | 5-minute rollup, ~33% faster |

Measured on a Windows 11 laptop, PostgreSQL 16 in Docker Desktop
([`results/latency_benchmark.json`](results/latency_benchmark.json)).

### Validating AI-generated code

This project was built with AI coding assistants. Every change was tested and reviewed;
[`AI_USAGE.md`](AI_USAGE.md) logs 21 defects caught before merge, including a read-only bypass
that let a `DELETE` succeed, an eval design flaw that would have let the agent read the
answers from incident tickets, and an automatic grader that overstated accuracy by up to 17 points.

## Architecture

```
              Claude Desktop / Claude Code            HTTP clients
                        │ MCP (stdio or HTTP)               │ REST
                  mcp_server.py                          api.py ── /ask ──▶ agent.py ◀──▶ Claude API
                        └──────────────┬───────────────────┘                   │
                                 toolkit.py  ◀────────────── tool calls ───────┘
                 6 tools · Pydantic validation · allowlist · size limits · clear errors
                        ┌──────────────┴───────────────┐
              tools/sql_tools.py               tools/doc_search.py
                        └──────────────┬───────────────┘
           read-only role · read-only transactions · statement timeout · always rollback
                                       │
              PostgreSQL 16 + pgvector: readings (3.46M) · events · incidents · doc_chunks
```

## Run it locally

Requirements: Python 3.12+, Docker Desktop. An Anthropic API key for the agent.

```bash
git clone https://github.com/Haripratapvarma/telemetry-copilot && cd telemetry-copilot
python -m venv .venv && .venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
copy .env.example .env                                 # macOS/Linux: cp; then add ANTHROPIC_API_KEY

docker compose up -d db                  # Postgres + pgvector, creates the read-only role
python -m telemetry_copilot.load         # ~1 min: 3.46M readings
python -m telemetry_copilot.rag.index    # document index (no download needed)
pytest                                   # 155 tests, no API key needed
```

Ask the agent:

```bash
uvicorn telemetry_copilot.api:app        # then open http://localhost:8000/docs → POST /ask
```

Run the evals (needs `ANTHROPIC_API_KEY`; about $2 in total):

```bash
python scripts/eval_agent.py --models claude-haiku-5-5,claude-sonnet-5-5
python scripts/eval_injection.py
python scripts/eval_retrieval.py                       # add ".[rag]" first for MiniLM/BGE
python scripts/eval_anomalies.py
```

### Use it from Claude Desktop or Claude Code (MCP)

Claude Desktop: add this to `claude_desktop_config.json` (Settings → Developer → Edit Config),
using the full path to the project's Python, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "telemetry-copilot": {
      "command": "C:\\Projects\\telemetry-copilot\\.venv\\Scripts\\python.exe",
      "args": ["-m", "telemetry_copilot.mcp_server"]
    }
  }
}
```

Claude Code:

```bash
claude mcp add telemetry-copilot -- C:\Projects\telemetry-copilot\.venv\Scripts\python.exe -m telemetry_copilot.mcp_server
```

The server finds the project's `.env` by itself and connects with the read-only role.

## Project layout

```
src/telemetry_copilot/
  agent.py          Claude tool-calling loop, budgets, citations, cost accounting
  llm.py            Anthropic client wrapper, model prices
  toolkit.py        the 6 tools: schemas, validation, errors, size limits
  mcp_server.py     MCP server (tools, document resources, prompt)
  api.py            FastAPI service
  agent_eval.py     deterministic grading of agent answers
  injection.py      poisoned documents and attack cases
  tools/            sql_tools.py (SQL analytics), doc_search.py (hybrid retrieval)
  rag/              corpus loader, chunkers, embedders, index builder, retrieval scoring
  simulator.py, load.py, db.py, models.py, evaluation.py   data layer (Phase 1)
docs/corpus/        25 maintenance documents
evals/              agent questions, retrieval questions (dev + held-out)
scripts/            eval_agent.py, eval_injection.py, eval_retrieval.py, eval_anomalies.py, benchmark_queries.py
tests/              155 tests; fake_llm.py is the scripted model used in CI
results/            measured outputs referenced above
```

## Design decisions

- **One toolkit, three front ends.** The agent, the MCP server and the API call the same validated tools, so a guardrail added once protects all three.
- **Errors are answers, not exceptions.** Bad arguments come back as short messages ("start: Input should have timezone info"), so the model can correct itself in the next step.
- **Containment over trust.** The system prompt tells Claude to ignore instructions inside documents, but safety doesn't depend on it: no write tool exists, and the database role can only read.
- **Deterministic eval grading.** Rule-based checks instead of an LLM judge, so scores are reproducible and cost nothing to re-grade.
- **Hybrid retrieval.** Keyword search nails exact codes and part names ("E900", "R-410A"); vectors catch paraphrases; Reciprocal Rank Fusion needs no score calibration.
- **Exact vector search.** About 120 chunks scan in milliseconds; an approximate index only pays off around 10k+ chunks.
- **Timezone-aware everything.** Naive datetimes are rejected at the tool boundary; ranges are half-open `[start, end)`.

## Known limitations

- The simulated plant and documents were written by the author with AI help; real operator questions would be messier.
- Some simulated fault signatures contradict the manuals (a seal leak that recovers by itself), which caps diagnosis scores; fixing the simulator and re-running is the next step.
- 30 eval questions give a rough score: at 83% the standard error is about ±7 points, and one question more or fewer moves the score by 3 points.
- The manual review was done by the author; a second reviewer or a validated LLM judge would make the diagnosis score more robust.
- Gradual faults (PUMP-03's vibration rising over two days) don't show up as anomalies, because the seasonal baseline adapts; the agent has to spot them from trends and alarms.
- Retrieval hit@1 is ~40% on the dev set: the right passage is usually in the top 5 but not first. A reranker is the next step.

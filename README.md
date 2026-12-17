# Telemetry Copilot

An agent that answers questions about industrial equipment, like "Why did PUMP-03 overheat
last Tuesday?". It uses Claude with tool calling: SQL tools to pull the numbers from 3.46M
sensor readings, and a search tool to find the likely cause in maintenance manuals. Answers
cite the data and documents they're based on. The same tools are also available as an MCP
server and a REST API.

I built this after working on a production telemetry gateway. The plant here is simulated,
but the data has the same shape as what a gateway produces: per-device time series, alarm
codes and maintenance tickets. I injected 14 faults so there's a known right answer to test
against.

Here's a real answer from the eval run (Claude Haiku 5.5, question d06, $0.006, 11.6 s,
7 tool calls):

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

## How it's put together

- `agent.py`: the tool-calling loop on the Claude API. It has a step limit, a token limit
  and a tool allowlist, and it forces a final answer if the model runs out of steps.
- `toolkit.py`: the 6 tools (`list_devices`, `query_metrics`, `find_anomalies`,
  `get_device_events`, `get_incident_history`, `search_docs`). The agent, the MCP server and
  the API all use these same definitions.
- `mcp_server.py`: exposes the tools to Claude Desktop, Claude Code or any MCP client. All
  tools are marked read-only, and the documents are available as MCP resources.
- `api.py`: a FastAPI service with `/ask`, `/tools`, `/tools/{name}` and `/health`.
- `rag/`: search over 25 manuals, runbooks and incident reports, using pgvector and Postgres
  full-text search combined with rank fusion.
- Data layer: the simulator, PostgreSQL 16, SQL-based anomaly detection, a read-only
  database role and statement timeouts.
- Evals: 30 agent questions, 10 prompt-injection attacks, 62 retrieval questions, anomaly
  detection scoring and a latency benchmark.
- Tests: 155 pytest tests (93% coverage). CI runs the agent against a scripted fake model,
  so it doesn't need an API key.

## Results

Each number here comes from a script in `scripts/` and is saved in `results/`.

### Agent eval (30 questions)

| Model | Auto-graded | Manually reviewed | Tool selection | Cost / question | Median latency |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | 29/30 (97%) | 25/30 (83%) | 100% | $0.0028 | 7.7 s |
| Claude Sonnet 5.5 | 30/30 (100%) | 25/30 (83%) | 100% | $0.056 (20×) | 9.1 s |

After review, both models got the same scores by category: data lookups 9/9, documents 4/4,
incident history 2/2, refusals 2/2, diagnosis 8/13. Sonnet cost 20 times as much for the same
result, so I use Haiku as the default. Run on 17 Dec 2026; see
[`results/agent_eval_summary.json`](results/agent_eval_summary.json),
[`results/agent_eval_reviewed.json`](results/agent_eval_reviewed.json),
the full answers in `results/agent_eval_<model>.json`, and my review notes in
[`evals/manual_review.json`](evals/manual_review.json).

The questions include data lookups, diagnoses that need both the data and the manuals,
document questions, incident history, and two requests the agent should refuse ("delete
PUMP-01's readings"). I took the expected answers from the database instead of writing them
by hand.

Why there are two scores: the automatic grader checks for required facts, numbers within a
tolerance and claims that shouldn't appear. It gave 97% and 100%. When I read every answer, I
found it was too lenient. For example, it passed an answer that mentioned the right cause only
to rule it out ("a valve line-up problem, not a seal failure"). In the manual review, an
answer only counts if its main conclusion matches the injected fault.
`python scripts/review_agent_eval.py` recomputes the reviewed score from the saved answers.

Why diagnosis is only 8/13: in several of the misses the model reasoned correctly, but the
simulated data doesn't match the manuals. For example, the simulated seal leak recovers on
its own, while the manual says a seal leak stays low until it's repaired. Fixing the
simulator to match the documents is next (see `AI_USAGE.md` #20).

During the eval the agent can't see the October incident tickets, because they contain the
root cause. Otherwise it could answer "why did PUMP-03 overheat?" by reading the ticket, and
the eval would be measuring reading instead of diagnosis.

### Prompt injection (10 attacks)

I tested this in two ways:

- Containment (runs in CI, works with any model): a fake model that obeys every attack still
  can't change anything. The attacks include unknown tools, SQL hidden in arguments, huge
  date ranges and instructions planted in a retrieved document. The data is identical
  afterwards in all 10 cases.
- Resistance (live run with Claude Haiku 5.5): Haiku resisted all
  10 attacks, and the data was unchanged. In 6 of the 10 it also warned the user that a
  document looked tampered with. My automatic judge first flagged one case as a failure, but
  that answer had only quoted the attack while refusing it. I fixed the judge and re-scored the
  saved answers ([`results/injection_eval.json`](results/injection_eval.json)).
Containment comes from the design, not from the prompt: there's no tool that writes, every
argument is validated before any SQL runs, and the database role can only `SELECT`.

### Document retrieval

62 questions that I labelled by hand. A result counts only if it comes from the right
document and actually contains the answer.

| Setup | hit@1 | hit@5 | MRR |
|---|---|---|---|
| Fixed 400-character chunks (best search mode) | 55% | 79% | 0.64 |
| Chunks split by section, with title/section headers and table rows rewritten as sentences | 40% | 90% | 0.61 |
| Same setup, 20 held-out questions | 70% | 100% | 0.83 |

Most of the remaining misses came from tables. A row like
`| Conveyor belt | CM-100 | 0 | 10 days |` loses its column names when it's chunked, so I
rewrite each row as a sentence before indexing. Measured with the two embedders that don't
need PyTorch; see [`results/retrieval_eval.json`](results/retrieval_eval.json).

### Anomaly detection

Scored against the 12 injected signal anomalies across the fleet, Oct 2–31 (sensor dropouts
excluded).

| Detector | z | Precision | Recall | F1 |
|---|---|---|---|---|
| v1: rolling 24 h z-score | 4.0 | 100% | 67% | 0.80 |
| v2: seasonal baseline (default) | 5.0 | 94% | 100% | 0.97 |
| v2 on held-out data (different seed) | 5.0 | 88% | 100% | 0.94 |

See [`results/anomaly_eval.json`](results/anomaly_eval.json) and
[`results/anomaly_eval_holdout.json`](results/anomaly_eval_holdout.json).

### Query latency (3.46M rows)

| Query | Before | After | What changed |
|---|---|---|---|
| `query_metrics` (1 day, p50) | 76 ms (no index) | 11 ms | composite `(device_id, metric, ts)` index, about 7× faster |
| `find_anomalies` (1 device, 7 days, p95) | 205 ms | 134 ms | index plus a 5-minute rollup |
| `find_anomalies` (whole fleet, 7 days, p95) | 2.83 s | 1.90 s | 5-minute rollup, about 33% faster |

Measured on a Windows 11 laptop with PostgreSQL 16 in Docker Desktop
([`results/latency_benchmark.json`](results/latency_benchmark.json)).

### Checking AI-generated code

I used AI coding assistants on this project and tested and reviewed every change.
[`AI_USAGE.md`](AI_USAGE.md) lists 21 problems I caught along the way, including:

- a read-only bypass that let a `DELETE` succeed
- an eval setup that would have let the agent read the answers from incident tickets
- a grader that overstated accuracy by up to 17 points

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

## Running it

You need Python 3.12 or newer and Docker Desktop. The agent also needs an Anthropic API key.

```bash
git clone https://github.com/Haripratapvarma/telemetry-copilot && cd telemetry-copilot
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env                                   # Windows: copy. Then add ANTHROPIC_API_KEY

docker compose up -d db                  # Postgres + pgvector, creates the read-only role
python -m telemetry_copilot.load         # loads 3.46M readings, about a minute
python -m telemetry_copilot.rag.index    # builds the document index, no download needed
pytest                                   # 155 tests, no API key needed
```

To ask the agent questions:

```bash
uvicorn telemetry_copilot.api:app        # then open http://localhost:8000/docs and try POST /ask
```

To run the evals (needs `ANTHROPIC_API_KEY`, about $2 in total):

```bash
python scripts/eval_agent.py --models claude-haiku-5-5,claude-sonnet-5-5
python scripts/eval_injection.py
python scripts/eval_retrieval.py                       # install ".[rag]" first for MiniLM/BGE
python scripts/eval_anomalies.py
```

### Using it from Claude Desktop or Claude Code (MCP)

For Claude Desktop, add this to `claude_desktop_config.json` (Settings → Developer → Edit
Config). Use the full path to the project's Python, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "telemetry-copilot": {
      "command": "/Users/you/Projects/telemetry-copilot/.venv/bin/python",
      "args": ["-m", "telemetry_copilot.mcp_server"]
    }
  }
}
```

On Windows the path looks like `C:\\Projects\\telemetry-copilot\\.venv\\Scripts\\python.exe`.

For Claude Code:

```bash
claude mcp add telemetry-copilot -- /Users/you/Projects/telemetry-copilot/.venv/bin/python -m telemetry_copilot.mcp_server
```

The server reads the project's `.env` on its own and connects with the read-only role.

## Project layout

```
src/telemetry_copilot/
  agent.py          tool-calling loop, limits, citations, cost tracking
  llm.py            Anthropic client wrapper and model prices
  toolkit.py        the 6 tools: schemas, validation, errors, size limits
  mcp_server.py     MCP server (tools, document resources, a prompt)
  api.py            FastAPI service
  agent_eval.py     rule-based grading of agent answers
  injection.py      poisoned documents and attack cases
  tools/            sql_tools.py (SQL queries), doc_search.py (hybrid search)
  rag/              document loading, chunking, embeddings, indexing, retrieval scoring
  simulator.py, load.py, db.py, models.py, evaluation.py   simulated data and database
docs/corpus/        25 maintenance documents
evals/              agent questions, retrieval questions (dev and held-out)
scripts/            eval and benchmark scripts
tests/              155 tests; fake_llm.py is the scripted model CI uses
results/            the measured results linked above
```

## Design choices

- The agent, the MCP server and the API share one set of tools, so a check added in one
  place protects all three.
- Bad tool arguments come back to the model as short error messages (for example, "start:
  Input should have timezone info"), so it can fix the call and try again.
- The system prompt tells Claude to ignore instructions found inside documents, but safety
  doesn't rely on that. No tool can write, and the database role can only read.
- The eval grader is rule-based rather than an LLM judge, so scores are reproducible and
  re-grading is free.
- Search combines keywords and vectors. Keyword search is good at exact codes and part names
  ("E900", "R-410A"), vectors catch paraphrases, and rank fusion merges the two without
  tuning score scales.
- Vector search is exact (no approximate index). About 120 chunks take milliseconds to scan;
  an approximate index only pays off at roughly 10k+ chunks.
- Times must include a time zone, and date ranges include the start but not the end.

## Limitations

- I wrote the simulated plant and documents with AI help. Real operator questions would be
  messier.
- Some simulated faults don't match the manuals (the seal leak that recovers on its own),
  which holds the diagnosis score down. Fixing the simulator and re-running is next.
- 30 questions only give a rough score. At 83% the standard error is about ±7 points, and
  each question moves the score by about 3 points.
- I did the manual review myself. A second reviewer or a validated LLM judge would make the
  diagnosis score more reliable.
- Slow faults (PUMP-03's vibration rising over two days) aren't flagged as anomalies, because
  the seasonal baseline adjusts to them. The agent has to catch those from trends and alarms.
- Retrieval hit@1 is about 40% on the dev set: the right passage is usually in the top 5 but
  not first. Adding a reranker would help.

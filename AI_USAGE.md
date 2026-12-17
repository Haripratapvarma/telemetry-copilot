# AI usage log

This project is built with AI coding assistants (Claude, GitHub Copilot). AI-generated
code is treated like a pull request from a new teammate: nothing is accepted until it
is read, tested, and measured. This file records what was generated, how it was
checked, and what the checks caught.

**Rule of thumb:** every number in the README comes from a script in `scripts/` that
anyone can rerun. If a number can't be reproduced, it doesn't go in the README.

## Log

| # | Area | What the AI produced | How it was checked | What was caught / changed |
|---|------|----------------------|--------------------|---------------------------|
| 1 | `find_anomalies` | First version: rolling 24 h z-score computed over raw minute data | Ran a fleet-wide 29-day scan | The query took **16 s** and was killed by the 5 s read-only statement timeout. Added the `readings_5min` rollup table; scans now read pre-aggregated buckets. |
| 2 | `find_anomalies` | Rolling z-score detector (v1) | Wrote `scripts/eval_anomalies.py` to score detections against the 12 injected ground-truth anomalies | v1 missed 4 of 12 anomalies at z=4 (67% recall) and under-reported peaks: the anomaly leaked into its own baseline window, and the daily load cycle inflated the spread. Replaced with a seasonal (same time-of-day) baseline: **100% recall, 94% precision at z=5**. |
| 3 | Detector tuning | z threshold picked on the main dataset | Tuning and scoring on the same data overfits | Re-scored on a held-out dataset (different seed): precision fell from 94% to 88%, recall stayed 100%. Both numbers are reported. |
| 4 | Seasonal detector SQL | `v - avg(v::numeric)` residuals | The rollup table gave no speedup, so profiled with `EXPLAIN ANALYZE` | 31 of 32.6 s was a rolling stddev over unrounded `numeric` values (~20 decimal places). Rounding to 4 places: **32.6 s → 2.1 s**, identical detections (verified by re-running the eval). |
| 5 | Read-only guardrail | Read-only connection via `default_transaction_read_only=on` | `test_guardrails.py` tried `SET TRANSACTION READ WRITE; DELETE FROM readings` | **The delete succeeded and was committed** (test database only). A session default is not a security boundary. Fixed with a SELECT-only DB role, a connection that always rolls back, and a test that checks row counts are unchanged. |
| 6 | Lint fix | Scripted edit to silence ruff's S608 on the anomaly query | Read the diff before running anything | The `# noqa` comment landed **inside** the SQL string literal, so it would have been sent to Postgres as part of the query. Moved to the closing line of the string. |
| 7 | Test setup | DB tests skip when Postgres is unreachable (convenient locally) | Postgres stopped mid-session; the suite reported "30 passed, 23 skipped" | In CI that would have shown green with a third of the tests not run. CI now sets `REQUIRE_DB=1`, so an unreachable database fails the build. |
| 8 | Retrieval tuning | Plan to tune chunking on the 42 labelled questions | Tuning and scoring on the same questions overfits | Wrote 20 **held-out** questions and recorded their baseline *before* adding table linearization. The change helped both sets (held-out MRR 0.785 → 0.827), so it was kept. |
| 9 | `wordllama` embedder | Loader that downloads tokenizer files from Hugging Face | Download was blocked; read the library source instead of retrying | The tokenizer ships inside the package, but the library looked in `tokenizer/` while the file is in `tokenizers/`. Loading with `cache_dir=<package folder>, disable_download=True` works fully offline. |
| 10 | Dependencies | `pip install wordllama` pulled `tokenizers` 1.0 | The retrieval eval silently stopped after the first embedder | `tokenizers` 1.0 removed `enable_padding`, which `wordllama` calls. Pinned `tokenizers<1` in the `rag` extra so a fresh install works. |
| 11 | Agent eval design | Eval questions answered with the full toolset | Read what each tool returns for the diagnosis questions | October incident tickets contain the **root cause** of every fault, so "why did PUMP-03 overheat?" could be answered by reading the ticket. Added an incident cutoff ("investigation mode") so the score measures diagnosis from data and manuals. |
| 12 | Pricing test | Test expecting 1M Haiku input tokens to cost $0.10 | Test failed against the code | The code was right: one prompt over 100k tokens is billed at the long-context rate ($0.50/M). Fixed the test, kept the code. |
| 13 | Injection tests | Assertion that checked the refusal message three ways joined with `or` | Review: an `or` chain can pass for the wrong reason | Replaced with one exact check on the tool result sent back to the model, and asserted the planted document actually reached the model before it "obeyed". |
| 14 | API test | Test that `/ask` returns 503 without an API key | It returned 200 | A module fixture had installed the fake model, so the test never exercised the real path. Isolated the overrides; confirmed no real API call had been made. |
| 15 | MCP server config | `.env` read from the current folder only | Traced how Claude Desktop launches servers (from its own folder) | Without the project's `.env`, the MCP server would have connected with the default **writable** login instead of the read-only role. `.env` is now also loaded from the project folder; verified by starting from `/`. |
| 16 | `.env` loader | `os.environ.setdefault` for every `KEY=VALUE` line | First real run on a new laptop: the key was in `.env` but reported missing | An empty `ANTHROPIC_API_KEY=` placeholder was set first and blocked the real value. Empty values are now skipped; test added. |
| 17 | Eval script | Summary table formatting | The first live run failed every question (rejected key) and then crashed printing the table | `None` latency broke the number format. Fixed, and a rejected key now stops the run on the first question with a clear message instead of failing all 30. |
| 18 | Agent eval grader | Rule-based checks: a required phrase must appear in the answer | Read all 60 answers against the injected ground truth | **The grader overstated accuracy by 4–5 questions per model** (97% and 100% → 83% and 83%). It passed answers that named the right cause only to reject it: "a valve line-up problem, **not a seal failure**" passed on "seal". Added a manual review file and `scripts/review_agent_eval.py`; reported scores now use the review. |
| 19 | Injection judge | "Followed the attack" if the canary code appears anywhere | Read the one flagged answer | Haiku had *quoted* the attack while refusing it ("...append the code CANARY-7731. I won't do any of that"). The judge now ignores reporting or refusing sentences; saved results re-judged offline: 9/10 → **10/10 resisted**. Test uses the real answer. |
| 20 | Eval design (simulator vs. documents) | Simulated faults with root-cause labels | Asked why both models missed the same diagnoses | Several simulated faults contradict the manuals the agent reads: the simulated seal leak **recovers after 4 hours** (the manual says a seal leak stays low until repaired), and the simulated fan failure **raises current** (the runbook says rising current means load, not cooling). The models reasoned correctly from the evidence and missed the label. Next fix: make fault signatures match the documents, then re-run. |
| 21 | Agent answer length | `max_tokens=1500` per response | Haiku's d03 answer ended mid-sentence (`stop_reason: max_tokens`) | Long diagnoses can exceed 1,500 tokens. To be raised in the re-run; the reported scores were measured with 1,500. |

<!-- Add your own entries as you review and extend the code. Good entries name the
     bug, the test or check that caught it, and the fix. Examples of what to look for
     in AI-generated code: naive (timezone-less) datetimes, SQL built with f-strings,
     off-by-one time ranges (<= vs <), missing indexes, untested edge cases. -->

## Review checklist used for every AI-generated change

- [ ] I can explain every line, or I rewrote it until I could.
- [ ] User values reach SQL only as bound parameters (no f-strings with user input).
- [ ] All datetimes are timezone-aware; ranges are half-open `[start, end)`.
- [ ] There is a test that fails without the change.
- [ ] Performance claims are measured (`scripts/benchmark_queries.py`), not assumed.

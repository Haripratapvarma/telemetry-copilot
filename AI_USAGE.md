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

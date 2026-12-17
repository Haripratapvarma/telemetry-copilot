"""Compare document-retrieval setups on the labelled question set.

For each chunker x embedder it builds an index, then scores keyword, vector and hybrid
search, each with and without the device-model metadata filter.

Usage:
    python scripts/eval_retrieval.py                                  # all embedders
    python scripts/eval_retrieval.py --embedders hashing,wordllama    # no PyTorch needed
    python scripts/eval_retrieval.py --queries evals/retrieval_queries_holdout.json \\
        --out results/retrieval_eval_holdout.json
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from telemetry_copilot.db import Database
from telemetry_copilot.rag.evaluate import QUERIES_PATH, first_relevant_rank, load_queries, score
from telemetry_copilot.rag.index import build_index
from telemetry_copilot.tools.doc_search import DocSearchTool

K = 10


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedders", default="hashing,wordllama,minilm,bge-small")
    ap.add_argument("--chunkers", default="fixed,heading")
    ap.add_argument("--queries", type=Path, default=QUERIES_PATH,
                    help="evals/retrieval_queries_holdout.json for the held-out set")
    ap.add_argument("--out", type=Path, default=Path("results/retrieval_eval.json"))
    args = ap.parse_args()

    db = Database()
    tool = DocSearchTool(db)
    queries = load_queries(args.queries)
    print(f"{len(queries)} labelled questions\n")
    header = (f"{'chunker':8} {'embedder':10} {'mode':8} {'filter':6} "
              f"{'hit@1':>6} {'hit@5':>6} {'MRR':>5}  {'ms/q':>5}")
    print(header)
    print("-" * len(header))

    rows = []
    for chunker in args.chunkers.split(","):
        keyword_done = False
        for embedder in args.embedders.split(","):
            index = f"eval-{chunker}-{embedder}"
            try:
                n_chunks = build_index(db, index, embedder, chunker, verbose=False)
            except RuntimeError as exc:  # optional dependency missing
                print(f"skip {embedder}: {exc}")
                continue
            modes = ["vector", "hybrid"] + ([] if keyword_done else ["keyword"])
            keyword_done = True
            for mode in modes:
                for use_filter in (False, True):
                    ranks, t0 = {}, time.perf_counter()
                    for q in queries:
                        hits = tool.search_docs(dict(
                            query=q.query, index_name=index, mode=mode, k=K,
                            device_model=q.device_model if use_filter else None))
                        ranks[q.qid] = first_relevant_rank(hits, q)
                    ms = (time.perf_counter() - t0) * 1000 / len(queries)
                    s = score(ranks)
                    shown = "-" if mode == "keyword" else embedder
                    rows.append(dict(chunker=chunker, embedder=shown, mode=mode,
                                     filter=use_filter, chunks=n_chunks,
                                     hit_at_1=round(s.hit_at_1, 3), hit_at_5=round(s.hit_at_5, 3),
                                     mrr=round(s.mrr, 3), ms_per_query=round(ms, 1),
                                     misses_at_5=s.misses_at_5))
                    print(f"{chunker:8} {shown:10} {mode:8} {'on' if use_filter else 'off':6} "
                          f"{s.hit_at_1:6.0%} {s.hit_at_5:6.0%} {s.mrr:5.2f}  {ms:5.0f}")

    best = max(rows, key=lambda r: (r["hit_at_5"], r["mrr"]))
    print(f"\nbest: {best['chunker']} / {best['embedder']} / {best['mode']} / "
          f"filter {'on' if best['filter'] else 'off'}: hit@5 {best['hit_at_5']:.0%}, "
          f"MRR {best['mrr']:.2f}; misses: {', '.join(best['misses_at_5']) or 'none'}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "queries": args.queries.name, "n_queries": len(queries), "k": K, "rows": rows}, indent=2))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()

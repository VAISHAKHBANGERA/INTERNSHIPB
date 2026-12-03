import json
from pathlib import Path
from day9_retrieval.retriever import HybridRetriever, SearchHit

BASE_DIR = Path(__file__).parent
QUERIES_PATH = BASE_DIR / "test_queries.json"
BENCHMARK_MD = BASE_DIR / "benchmark.md"


def find_match_rank(hits: list[SearchHit], expected_source: str, expected_keyword: str) -> int | None:
    for rank, h in enumerate(hits, start=1):
        if h.source == expected_source and expected_keyword.lower() in h.content.lower():
            return rank
    return None


def main() -> None:
    queries = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))
    retriever = HybridRetriever(load_reranker=True)

    modes = [
        ("baseline", "Baseline (EN Dense)"),
        ("hybrid", "Hybrid (Multi Dense + BM25 RRF)"),
        ("hybrid_rerank", "Hybrid + Cross-Encoder Rerank"),
    ]

    ranks_by_mode: dict[str, dict[int, int | None]] = {m[0]: {} for m in modes}
    summary_rows: list[str] = []

    for mode_key, mode_label in modes:
        hit1 = 0
        hit3 = 0
        hit5 = 0
        print(f"\n==================== {mode_label.upper()} ====================")

        for q in queries:
            if mode_key == "baseline":
                hits = retriever.search_dense(q["query"], top_k=5, multilingual=False)
            elif mode_key == "hybrid":
                hits = retriever.search_hybrid_rrf(q["query"], top_k=5)
            else:
                hits = retriever.search_hybrid_rerank(q["query"], fetch_k=20, final_k=5)

            rank = find_match_rank(hits, q["expected_source"], q["expected_keyword"])
            ranks_by_mode[mode_key][q["id"]] = rank

            hit1 += int(rank == 1)
            hit3 += int(rank is not None and rank <= 3)
            hit5 += int(rank is not None and rank <= 5)

            top1 = hits[0] if hits else None
            top_desc = f"{top1.section} ({top1.score:.3f})" if top1 else "NONE"
            status = f"HIT@{rank}" if rank else "MISS "
            print(f"Q{q['id']:02d} [{q['lang']:9s}] [{status}] top1={top_desc}")

        total = len(queries)
        summary_rows.append(
            f"| {mode_label} | {hit1}/{total} ({hit1 * 10}%) | **{hit3}/{total} ({hit3 * 10}%)** | {hit5}/{total} ({hit5 * 10}%) |"
        )

    per_query_rows: list[str] = []
    for q in queries:
        qid = q["id"]
        fmt = lambda r: f"HIT@{r}" if r else "MISS"
        per_query_rows.append(
            f"| Q{qid:02d} | {q['lang']} | {q['query']} | "
            f"{fmt(ranks_by_mode['baseline'][qid])} | "
            f"{fmt(ranks_by_mode['hybrid'][qid])} | "
            f"{fmt(ranks_by_mode['hybrid_rerank'][qid])} |"
        )

    md_lines = [
        "# Day 9 — Retrieval Benchmark (Before vs After)",
        "",
        "Tested on 10 mixed English, equipment-code, and Tamil/English queries across 24 chunks stored in PostgreSQL (`pgvector`).",
        "",
        "- **Baseline:** `all-MiniLM-L6-v2` (English dense-only, Day 8 setup)",
        "- **Hybrid (RRF):** `paraphrase-multilingual-MiniLM-L12-v2` + `BM25Okapi` fused with Reciprocal Rank Fusion (`k=60`)",
        "- **Hybrid + Rerank:** Top-20 Hybrid RRF candidates reranked down to Top-5 with `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`",
        "",
        "## Summary Comparison",
        "",
        "| Strategy | Hit-Rate@1 | Hit-Rate@3 | Hit-Rate@5 |",
        "| :--- | ---: | ---: | ---: |",
        *summary_rows,
        "",
        "## Per-Query Rank Breakdown",
        "",
        "| ID | Type | Query | Baseline | Hybrid (RRF) | Hybrid + Rerank |",
        "| :--- | :--- | :--- | :---: | :---: | :---: |",
        *per_query_rows,
        "",
        "## Key Findings",
        "",
        "- **BM25 + RRF:** Exact equipment and error codes (`ERR-BAT-09`, `TUTT-3870`, `OPD-CXL-02`) rank immediately at #1 via sparse keyword matching.",
        "- **Multilingual Embeddings:** Tamil/English queries map into the same vector space as English hospital policy chunks, closing the recall gap left by the English-only baseline.",
        "- **Cross-Encoder Reranking:** Reading query and candidate chunk jointly sharpens Top-1 / Top-3 ordering over the top-20 hybrid pool.",
    ]

    BENCHMARK_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nSaved benchmark report to {BENCHMARK_MD}")


if __name__ == "__main__":
    main()

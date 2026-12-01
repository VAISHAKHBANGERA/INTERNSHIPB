import json
from pathlib import Path
import psycopg
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

from day8_ingest.ingest.store import MODEL_NAME, get_db_url

BASE_DIR = Path(__file__).parent
QUERIES_PATH = BASE_DIR / "test_queries.json"
COMPARISON_MD = BASE_DIR / "comparison.md"


def search_strategy(
    conn: psycopg.Connection,
    model: SentenceTransformer,
    strategy: str,
    query: str,
    top_k: int = 3,
) -> list[tuple[str, int, str, str, float]]:
    q_vec = model.encode(query, normalize_embeddings=True)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT source, page, section, content, 1 - (embedding <=> %s) AS similarity
            FROM doc_chunks
            WHERE strategy = %s
            ORDER BY embedding <=> %s
            LIMIT %s;
            """,
            (q_vec, strategy, q_vec, top_k),
        )
        return cur.fetchall()


def strategy_stats(conn: psycopg.Connection, strategy: str) -> tuple[int, float, float]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*), AVG(char_count), AVG(word_count)
            FROM doc_chunks
            WHERE strategy = %s;
            """,
            (strategy,),
        )
        count, avg_chars, avg_words = cur.fetchone()
        return int(count or 0), float(avg_chars or 0.0), float(avg_words or 0.0)


def main() -> None:
    queries = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))
    model = SentenceTransformer(MODEL_NAME)
    strategies = ["fixed", "heading"]
    summary: list[dict[str, object]] = []
    per_query_rows: list[str] = []

    with psycopg.connect(get_db_url()) as conn:
        register_vector(conn)

        hits_by_strategy: dict[str, dict[int, bool]] = {s: {} for s in strategies}

        for strat in strategies:
            chunk_count, avg_chars, avg_words = strategy_stats(conn, strat)
            hits_at_1 = 0
            hits_at_3 = 0

            print(f"\n==================== STRATEGY: {strat.upper()} ====================")
            for q in queries:
                results = search_strategy(conn, model, strat, q["query"], top_k=3)
                matched_rank = None
                for rank, (src, page, sec, content, sim) in enumerate(results, start=1):
                    if src == q["expected_source"] and q["expected_keyword"].lower() in content.lower():
                        matched_rank = rank
                        break

                is_hit3 = matched_rank is not None
                hits_at_3 += int(is_hit3)
                hits_at_1 += int(matched_rank == 1)
                hits_by_strategy[strat][q["id"]] = is_hit3

                top_src, top_pg, top_sec, _, top_sim = results[0]
                status = f"HIT@{matched_rank}" if is_hit3 else "MISS "
                print(
                    f"Q{q['id']:02d} [{status}] top1=({top_src} p.{top_pg} | {top_sec} | sim={top_sim:.3f})"
                )

            summary.append({
                "strategy": strat,
                "chunks": chunk_count,
                "avg_chars": round(avg_chars, 1),
                "avg_words": round(avg_words, 1),
                "hit1": f"{hits_at_1}/{len(queries)} ({hits_at_1 * 10}%)",
                "hit3": f"{hits_at_3}/{len(queries)} ({hits_at_3 * 10}%)",
            })

        for q in queries:
            f_res = "PASS" if hits_by_strategy["fixed"][q["id"]] else "FAIL"
            h_res = "PASS" if hits_by_strategy["heading"][q["id"]] else "FAIL"
            per_query_rows.append(
                f"| Q{q['id']:02d} | {q['query']} | `{q['expected_source']}` | {f_res} | {h_res} |"
            )

    md_lines = [
        "# Day 8 — Chunking Strategy Comparison",
        "",
        "Evaluated on 3 multi-page PDF manuals (`carevoice_opd_policy.pdf`, `opspilot_equipment_sop.pdf`, `hospital_billing_tpa_guide.pdf`) using `all-MiniLM-L6-v2` + `pgvector` cosine similarity.",
        "",
        "## Summary Table",
        "",
        "| Strategy | Total Chunks | Avg Chunk Size (chars) | Avg Chunk Size (words) | Hit-Rate@1 | Hit-Rate@3 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summary:
        md_lines.append(
            f"| `{s['strategy']}` | {s['chunks']} | {s['avg_chars']} | {s['avg_words']} | {s['hit1']} | **{s['hit3']}** |"
        )

    md_lines.extend([
        "",
        "## Per-Query Breakdown (Hit@3)",
        "",
        "| ID | Query | Expected Source | Fixed | Heading |",
        "| :--- | :--- | :--- | :---: | :---: |",
        *per_query_rows,
        "",
        "## Key Takeaways",
        "",
        "- **Metadata readiness:** Every stored chunk preserves `source`, `page`, and `section`, enabling verifiable page-level citations in Day 9 RAG.",
        "- **Tables & boundaries:** Heading-based chunking keeps section headings paired with their Markdown tables, whereas fixed-size windows can split tables or mix adjacent sections.",
    ])

    COMPARISON_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nWrote comparison table to {COMPARISON_MD}")


if __name__ == "__main__":
    main()
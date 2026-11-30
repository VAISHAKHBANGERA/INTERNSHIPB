import argparse
import json
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

load_dotenv()

MODEL_NAME = "all-MiniLM-L6-v2"
QUERIES_PATH = Path(__file__).parent / "test_queries.json"
DB_URL = os.getenv("VECTOR_DATABASE_URL")

if not DB_URL:
    sys.exit("Error: VECTOR_DATABASE_URL is missing from your .env file.")


def search_faqs(
    conn: psycopg.Connection,
    model: SentenceTransformer,
    query: str,
    top_k: int = 3,
) -> list[tuple[int, str, str, float]]:
    """Return top_k (id, question, answer, cosine_similarity) rows from pgvector."""
    query_vec = model.encode(query, normalize_embeddings=True)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                id,
                question,
                answer,
                1 - (embedding <=> %s) AS similarity
            FROM faqs
            ORDER BY embedding <=> %s
            LIMIT %s;
            """,
            (query_vec, query_vec, top_k),
        )
        return cur.fetchall()


def run_evaluation(conn: psycopg.Connection, model: SentenceTransformer, top_k: int = 3) -> None:
    test_queries = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))
    hits = 0

    print(f"\n=== Running {len(test_queries)} Test Queries (Top-{top_k}) ===\n")
    for item in test_queries:
        qid = item["id"]
        query = item["query"]
        expected_id = item["expected_id"]

        results = search_faqs(conn, model, query, top_k=top_k)
        returned_ids = [row[0] for row in results]
        is_hit = expected_id in returned_ids
        hits += int(is_hit)

        status = "HIT " if is_hit else "MISS"
        print(f"Q{qid:02d} [{status}] {query}")
        print(f"    Expected FAQ #{expected_id} | Returned IDs: {returned_ids}")
        for rank, (fid, question, _, score) in enumerate(results, start=1):
            marker = "<-- MATCH" if fid == expected_id else ""
            print(f"      {rank}. [#{fid:02d} | sim={score:.4f}] {question} {marker}")
        print()

    total = len(test_queries)
    pct = (hits / total) * 100
    print("=" * 55)
    print(f"Hit-Rate@{top_k}: {hits}/{total} ({pct:.1f}%)")
    print("=" * 55)


def main() -> None:
    parser = argparse.ArgumentParser(description="CareVoice FAQ Vector Search (pgvector)")
    parser.add_argument("query", nargs="?", help="Optional single query to search interactively")
    parser.add_argument("-k", "--top-k", type=int, default=3, help="Number of results to return (default: 3)")
    args = parser.parse_args()

    model = SentenceTransformer(MODEL_NAME)

    with psycopg.connect(DB_URL) as conn:
        register_vector(conn)

        if args.query:
            results = search_faqs(conn, model, args.query, top_k=args.top_k)
            print(f"\nQuery: {args.query}\n")
            for rank, (fid, question, answer, score) in enumerate(results, start=1):
                print(f"{rank}. [FAQ #{fid} | similarity={score:.4f}] {question}")
                print(f"   Answer: {answer}\n")
        else:
            run_evaluation(conn, model, top_k=args.top_k)


if __name__ == "__main__":
    main()
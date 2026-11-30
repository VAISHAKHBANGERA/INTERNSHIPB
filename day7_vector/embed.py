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
FAQS_PATH = Path(__file__).parent / "faqs.json"
DB_URL = os.getenv("VECTOR_DATABASE_URL")

if not DB_URL:
    sys.exit("Error: VECTOR_DATABASE_URL is missing from your .env file.")


def main() -> None:
    faqs = json.loads(FAQS_PATH.read_text(encoding="utf-8"))
    print(f"Loaded {len(faqs)} FAQs from {FAQS_PATH.name}")

    print(f"Loading embedding model '{MODEL_NAME}'...")
    model = SentenceTransformer(MODEL_NAME)

    # Combine question + answer so embeddings capture full context
    texts = [f"{item['question']} {item['answer']}" for item in faqs]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=True)
    dim = embeddings.shape[1]
    print(f"Computed embeddings with shape {embeddings.shape}")

    with psycopg.connect(DB_URL) as conn:
        # 1. Enable pgvector extension BEFORE calling register_vector(conn)
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.commit()

        register_vector(conn)

        # 2. Create table with a 384-dim vector column and HNSW cosine index
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS faqs;")
            cur.execute(
                f"""
                CREATE TABLE faqs (
                    id INTEGER PRIMARY KEY,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    embedding VECTOR({dim}) NOT NULL
                );
                """
            )

            # 3. Insert all 50 FAQs and their embedding vectors
            for item, emb in zip(faqs, embeddings):
                cur.execute(
                    "INSERT INTO faqs (id, question, answer, embedding) VALUES (%s, %s, %s, %s);",
                    (item["id"], item["question"], item["answer"], emb),
                )

            cur.execute(
                """
                CREATE INDEX idx_faqs_embedding_cosine
                ON faqs USING hnsw (embedding vector_cosine_ops);
                """
            )
            cur.execute("SELECT COUNT(*) FROM faqs;")
            count = cur.fetchone()[0]

        conn.commit()

    print(f"Stored {count} FAQ embeddings in PostgreSQL (pgvector) successfully.")


if __name__ == "__main__":
    main()
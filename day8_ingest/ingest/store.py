import os
import sys
import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

from day8_ingest.ingest.chunker import Chunk

load_dotenv()

MODEL_NAME = "all-MiniLM-L6-v2"


def get_db_url() -> str:
    url = os.getenv("VECTOR_DATABASE_URL")
    if not url:
        sys.exit("Error: VECTOR_DATABASE_URL is missing from your .env file.")
    return url


def ensure_schema(conn: psycopg.Connection, dim: int = 384) -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    conn.commit()
    register_vector(conn)

    with conn.cursor() as cur:
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS doc_chunks (
                id SERIAL PRIMARY KEY,
                strategy TEXT NOT NULL,
                source TEXT NOT NULL,
                page INTEGER NOT NULL,
                section TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                word_count INTEGER NOT NULL,
                embedding VECTOR({dim}) NOT NULL
            );
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_doc_chunks_embedding_cosine
            ON doc_chunks USING hnsw (embedding vector_cosine_ops);
            """
        )
    conn.commit()


def store_chunks(chunks: list[Chunk], strategy: str) -> None:
    if not chunks:
        print("No chunks to store.")
        return

    model = SentenceTransformer(MODEL_NAME)
    # Prefixing source + section into the embedded text strengthens retrieval context
    texts = [f"[{c.source} | {c.section}]\n{c.content}" for c in chunks]
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    dim = embeddings.shape[1]

    with psycopg.connect(get_db_url()) as conn:
        ensure_schema(conn, dim=dim)
        with conn.cursor() as cur:
            # Replace only this strategy's chunks so fixed & heading coexist side by side
            cur.execute("DELETE FROM doc_chunks WHERE strategy = %s;", (strategy,))
            for chunk, emb in zip(chunks, embeddings):
                cur.execute(
                    """
                    INSERT INTO doc_chunks
                        (strategy, source, page, section, chunk_index, content, char_count, word_count, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (
                        chunk.strategy,
                        chunk.source,
                        chunk.page,
                        chunk.section,
                        chunk.chunk_index,
                        chunk.content,
                        chunk.char_count,
                        chunk.word_count,
                        emb,
                    ),
                )
        conn.commit()

    avg_chars = sum(c.char_count for c in chunks) / len(chunks)
    avg_words = sum(c.word_count for c in chunks) / len(chunks)
    print(
        f"Stored {len(chunks)} chunks for strategy='{strategy}' "
        f"(avg {avg_chars:.0f} chars / {avg_words:.0f} words)."
    )
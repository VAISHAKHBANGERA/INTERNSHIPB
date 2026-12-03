import argparse
from dataclasses import dataclass
import re
import psycopg
from pgvector.psycopg import register_vector
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

from day9_retrieval.ingest_multilingual import BASELINE_MODEL, MULTILINGUAL_MODEL, get_db_url

RERANKER_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


@dataclass
class SearchHit:
    chunk_id: int
    source: str
    page: int
    section: str
    content: str
    score: float


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[\u0B80-\u0BFF]+|[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        if "-" in tok:
            expanded.extend(tok.split("-"))
    return expanded


class HybridRetriever:
    def __init__(self, load_reranker: bool = True) -> None:
        self.db_url = get_db_url()
        self.en_model = SentenceTransformer(BASELINE_MODEL)
        self.multi_model = SentenceTransformer(MULTILINGUAL_MODEL)
        self.reranker = CrossEncoder(RERANKER_MODEL) if load_reranker else None
        self.docs = self._load_all_chunks()
        self.doc_by_id = {d["id"]: d for d in self.docs}

    def _load_all_chunks(self) -> list[dict[str, object]]:
        with psycopg.connect(self.db_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, source, page, section, content FROM retrieval_chunks ORDER BY id;"
                )
                rows = cur.fetchall()
        if not rows:
            raise RuntimeError("retrieval_chunks table is empty. Run ingest_multilingual.py first.")
        return [
            {"id": r[0], "source": r[1], "page": r[2], "section": r[3], "content": r[4]}
            for r in rows
        ]

    def search_dense(
        self,
        query: str,
        top_k: int = 20,
        multilingual: bool = False,
        source_filter: str | None = None,
    ) -> list[SearchHit]:
        model = self.multi_model if multilingual else self.en_model
        col = "embedding_multi" if multilingual else "embedding_en"
        q_vec = model.encode(query, normalize_embeddings=True)

        with psycopg.connect(self.db_url) as conn:
            register_vector(conn)
            with conn.cursor() as cur:
                if source_filter:
                    cur.execute(
                        f"""
                        SELECT id, source, page, section, content, 1 - ({col} <=> %s) AS sim
                        FROM retrieval_chunks
                        WHERE source = %s
                        ORDER BY {col} <=> %s
                        LIMIT %s;
                        """,
                        (q_vec, source_filter, q_vec, top_k),
                    )
                else:
                    cur.execute(
                        f"""
                        SELECT id, source, page, section, content, 1 - ({col} <=> %s) AS sim
                        FROM retrieval_chunks
                        ORDER BY {col} <=> %s
                        LIMIT %s;
                        """,
                        (q_vec, q_vec, top_k),
                    )
                rows = cur.fetchall()

        return [
            SearchHit(chunk_id=r[0], source=r[1], page=r[2], section=r[3], content=r[4], score=float(r[5]))
            for r in rows
        ]

    def search_bm25(
        self,
        query: str,
        top_k: int = 20,
        source_filter: str | None = None,
    ) -> list[SearchHit]:
        pool = [d for d in self.docs if (source_filter is None or d["source"] == source_filter)]
        if not pool:
            return []

        tokenized_corpus = [tokenize(f"{d['section']} {d['content']}") for d in pool]
        bm25 = BM25Okapi(tokenized_corpus)
        scores = bm25.get_scores(tokenize(query))

        ranked = sorted(zip(pool, scores), key=lambda pair: pair[1], reverse=True)
        # Keep only positive keyword matches so zero-score docs don't add noise to RRF
        hits = [
            SearchHit(
                chunk_id=int(d["id"]),
                source=str(d["source"]),
                page=int(d["page"]),
                section=str(d["section"]),
                content=str(d["content"]),
                score=float(s),
            )
            for d, s in ranked[:top_k]
            if s > 0.0
        ]
        return hits

    def search_hybrid_rrf(
        self,
        query: str,
        top_k: int = 20,
        rrf_k: int = 60,
        source_filter: str | None = None,
    ) -> list[SearchHit]:
        """Step 3: Reciprocal Rank Fusion combining Multilingual Dense + BM25."""
        dense_hits = self.search_dense(
            query, top_k=top_k, multilingual=True, source_filter=source_filter
        )
        bm25_hits = self.search_bm25(query, top_k=top_k, source_filter=source_filter)

        rrf_scores: dict[int, float] = {}
        hit_lookup: dict[int, SearchHit] = {}

        for rank, hit in enumerate(dense_hits, start=1):
            rrf_scores[hit.chunk_id] = rrf_scores.get(hit.chunk_id, 0.0) + 1.0 / (rrf_k + rank)
            hit_lookup[hit.chunk_id] = hit

        for rank, hit in enumerate(bm25_hits, start=1):
            rrf_scores[hit.chunk_id] = rrf_scores.get(hit.chunk_id, 0.0) + 1.0 / (rrf_k + rank)
            hit_lookup[hit.chunk_id] = hit

        ordered_ids = sorted(rrf_scores, key=lambda cid: rrf_scores[cid], reverse=True)[:top_k]
        return [
            SearchHit(
                chunk_id=cid,
                source=hit_lookup[cid].source,
                page=hit_lookup[cid].page,
                section=hit_lookup[cid].section,
                content=hit_lookup[cid].content,
                score=rrf_scores[cid],
            )
            for cid in ordered_ids
        ]

    def search_hybrid_rerank(
        self,
        query: str,
        fetch_k: int = 20,
        final_k: int = 5,
        source_filter: str | None = None,
    ) -> list[SearchHit]:
        """Step 4: Retrieve top-20 via Hybrid RRF, then cross-encoder rerank down to top-5."""
        if self.reranker is None:
            raise RuntimeError("Reranker was not initialized.")

        candidates = self.search_hybrid_rrf(query, top_k=fetch_k, source_filter=source_filter)
        if not candidates:
            return []

        pairs = [(query, f"{c.section}: {c.content}") for c in candidates]
        ce_scores = self.reranker.predict(pairs)

        rescored = [
            SearchHit(
                chunk_id=c.chunk_id,
                source=c.source,
                page=c.page,
                section=c.section,
                content=c.content,
                score=float(score),
            )
            for c, score in zip(candidates, ce_scores)
        ]
        rescored.sort(key=lambda h: h.score, reverse=True)
        return rescored[:final_k]


def main() -> None:
    parser = argparse.ArgumentParser(description="Hybrid Retriever CLI (Dense + BM25 + RRF + Rerank)")
    parser.add_argument("query", help="Search query (English or Tamil)")
    parser.add_argument(
        "--mode",
        choices=["baseline", "bm25", "hybrid", "hybrid_rerank"],
        default="hybrid_rerank",
    )
    parser.add_argument("--source", default=None, help="Optional metadata filter by source PDF filename")
    parser.add_argument("-k", "--top-k", type=int, default=5, help="Results to display (default: 5)")
    args = parser.parse_args()

    retriever = HybridRetriever(load_reranker=(args.mode == "hybrid_rerank"))

    if args.mode == "baseline":
        hits = retriever.search_dense(args.query, top_k=args.top_k, multilingual=False, source_filter=args.source)
    elif args.mode == "bm25":
        hits = retriever.search_bm25(args.query, top_k=args.top_k, source_filter=args.source)
    elif args.mode == "hybrid":
        hits = retriever.search_hybrid_rrf(args.query, top_k=args.top_k, source_filter=args.source)
    else:
        hits = retriever.search_hybrid_rerank(args.query, fetch_k=20, final_k=args.top_k, source_filter=args.source)

    print(f"\nMode: {args.mode} | Source filter: {args.source or 'ALL'} | Query: {args.query}\n")
    for rank, h in enumerate(hits, start=1):
        print(f"{rank}. [score={h.score:.4f}] {h.source} p.{h.page} | {h.section}")
        print(f"   {h.content}\n")


if __name__ == "__main__":
    main()

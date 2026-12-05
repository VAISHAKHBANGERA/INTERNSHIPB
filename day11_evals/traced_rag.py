import argparse
import os
import sys
import time
from dataclasses import dataclass

from dotenv import load_dotenv
from groq import Groq
from langfuse import Langfuse

from day9_retrieval.retriever import HybridRetriever, SearchHit
from day10_rag.pii import mask_pii
from day10_rag.rag import DEFAULT_THRESHOLD, MODEL_NAME, REFUSAL_MESSAGE, SYSTEM_PROMPT, format_context

load_dotenv()


@dataclass
class TracedRAGResult:
    question: str
    masked_query: str
    answer: str
    contexts: list[str]
    top_score: float
    refused: bool
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int


class TracedGroundedRAG:
    """Day 10 Grounded RAG instrumented with Langfuse spans (v2 & v3 compatible) + context pruning."""

    def __init__(
        self,
        threshold: float = DEFAULT_THRESHOLD,
        top_k: int = 5,
        min_context_score: float = -999.0,
        tag: str = "baseline",
    ) -> None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            sys.exit("Error: GROQ_API_KEY is missing from your .env file.")

        self.client = Groq(api_key=api_key)
        self.retriever = HybridRetriever(load_reranker=True)
        self.threshold = threshold
        self.top_k = top_k
        self.min_context_score = min_context_score
        self.tag = tag

        # Initialize Langfuse when credentials exist in .env
        self.langfuse: Langfuse | None = None
        if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
            self.langfuse = Langfuse()
        else:
            print("Warning: LANGFUSE_PUBLIC_KEY/SECRET_KEY not set. Running without remote Langfuse upload.")

    def _run_core(self, raw_query: str, source_filter: str | None = None) -> tuple[TracedRAGResult, list[SearchHit]]:
        t0 = time.perf_counter()
        pii_res = mask_pii(raw_query)
        masked_q = pii_res.masked_text

        raw_hits = self.retriever.search_hybrid_rerank(
            masked_q, fetch_k=20, final_k=self.top_k, source_filter=source_filter
        )
        top_score = raw_hits[0].score if raw_hits else -999.0

        # Prune weak secondary chunks when min_context_score is configured (always keep rank #1 if above threshold)
        if raw_hits and self.min_context_score > -999.0:
            hits = [raw_hits[0]] + [h for h in raw_hits[1:] if h.score >= self.min_context_score]
        else:
            hits = raw_hits

        contexts = [f"[{h.source}, page {h.page}] {h.section}: {h.content}" for h in hits]

        if not hits or top_score < self.threshold:
            latency_ms = (time.perf_counter() - t0) * 1000
            return (
                TracedRAGResult(
                    question=raw_query,
                    masked_query=masked_q,
                    answer=REFUSAL_MESSAGE,
                    contexts=contexts,
                    top_score=top_score,
                    refused=True,
                    latency_ms=latency_ms,
                    prompt_tokens=0,
                    completion_tokens=0,
                ),
                hits,
            )

        user_payload = (
            f"<context>\n{format_context(hits)}\n</context>\n\n"
            f"<user_question>\n{masked_q}\n</user_question>\n\n"
            "Answer strictly from <context> with [source, page X] citations, "
            "or say you don't know if the context does not answer the question."
        )

        completion = self.client.chat.completions.create(
            model=MODEL_NAME,
            temperature=0.0,
            max_tokens=350,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_payload},
            ],
        )
        answer = (completion.choices[0].message.content or "").strip()
        usage = completion.usage
        p_tok = usage.prompt_tokens if usage else 0
        c_tok = usage.completion_tokens if usage else 0
        latency_ms = (time.perf_counter() - t0) * 1000

        return (
            TracedRAGResult(
                question=raw_query,
                masked_query=masked_q,
                answer=answer,
                contexts=contexts,
                top_score=top_score,
                refused="i don't know" in answer.lower(),
                latency_ms=latency_ms,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
            ),
            hits,
        )

    def _log_to_langfuse(self, result: TracedRAGResult, hits: list[SearchHit]) -> None:
        if self.langfuse is None:
            return

        hit_meta = [
            {"source": h.source, "page": h.page, "section": h.section, "score": round(h.score, 4)}
            for h in hits
        ]

        # Support both Langfuse v3+ (OTel spans) and Langfuse v2 (trace/span/generation)
        if hasattr(self.langfuse, "start_as_current_observation"):
            with self.langfuse.start_as_current_observation(
                as_type="span",
                name=f"carevoice-rag-{self.tag}",
                input={"query": result.masked_query},
                metadata={"tag": self.tag, "top_k": self.top_k, "min_context_score": self.min_context_score},
            ) as root:
                with self.langfuse.start_as_current_observation(
                    as_type="span",
                    name="hybrid_retrieve_rerank",
                    input={"query": result.masked_query},
                    output={"hits": hit_meta},
                ):
                    pass
                with self.langfuse.start_as_current_observation(
                    as_type="generation",
                    name="groq_grounded_answer",
                    model=MODEL_NAME,
                    input={"query": result.masked_query, "num_contexts": len(result.contexts)},
                    output={"answer": result.answer},
                    usage_details={
                        "input": result.prompt_tokens,
                        "output": result.completion_tokens,
                    },
                ):
                    pass
                root.update(
                    output={"answer": result.answer, "refused": result.refused, "top_score": result.top_score}
                )
        elif hasattr(self.langfuse, "trace"):
            trace = self.langfuse.trace(
                name=f"carevoice-rag-{self.tag}",
                input={"query": result.masked_query},
                output={"answer": result.answer, "refused": result.refused},
                tags=[self.tag],
                metadata={"top_k": self.top_k, "min_context_score": self.min_context_score},
            )
            trace.span(name="hybrid_retrieve_rerank", input=result.masked_query, output=hit_meta)
            trace.generation(
                name="groq_grounded_answer",
                model=MODEL_NAME,
                input=result.masked_query,
                output=result.answer,
                usage={"input": result.prompt_tokens, "output": result.completion_tokens},
            )

    def ask(self, raw_query: str, source_filter: str | None = None) -> TracedRAGResult:
        result, hits = self._run_core(raw_query, source_filter=source_filter)
        self._log_to_langfuse(result, hits)
        return result

    def flush(self) -> None:
        if self.langfuse is not None:
            self.langfuse.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description="CareVoice Traced RAG CLI (Demo Friday Bot)")
    parser.add_argument("query", nargs="?", help="Single question (omit for interactive Demo Friday CLI)")
    parser.add_argument("--top-k", type=int, default=3, help="Number of chunks to pass to LLM (default: 3)")
    parser.add_argument(
        "--min-context-score",
        type=float,
        default=0.5,
        help="Prune secondary chunks below this reranker score (default: 0.5)",
    )
    args = parser.parse_args()

    bot = TracedGroundedRAG(
        top_k=args.top_k,
        min_context_score=args.min_context_score,
        tag="demo-bot",
    )

    def handle(q: str) -> None:
        res = bot.ask(q)
        bot.flush()
        print(
            f"[contexts={len(res.contexts)} | top_score={res.top_score:.2f} | "
            f"tokens={res.prompt_tokens}+{res.completion_tokens} | {res.latency_ms:.0f}ms]"
        )
        print(f"\n{res.answer}\n")

    if args.query:
        handle(args.query)
        return

    print("CareVoice Traced Knowledge Bot (type 'exit' to quit)\n")
    while True:
        try:
            q = input("Ask> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        handle(q)


if __name__ == "__main__":
    main()
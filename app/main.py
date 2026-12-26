import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
import logging
import re
import time
from typing import Protocol
import uuid

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, status

from app.auth import verify_api_key
from app.schemas import AskRequest, AskResponse, HealthResponse
from day11_evals.traced_rag import TracedGroundedRAG, TracedRAGResult

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("carevoice.api")

CITATION_PATTERN = re.compile(r"\[[^\[\]]+?,\s*page\s*\d+\]", re.IGNORECASE)


class RAGServiceProtocol(Protocol):
    def ask(self, raw_query: str, source_filter: str | None = None) -> TracedRAGResult: ...
    def flush(self) -> None: ...


@lru_cache(maxsize=1)
def get_rag_service() -> RAGServiceProtocol:
    """Initialize TracedGroundedRAG once and reuse across requests (overridable in tests)."""
    logger.info("Initializing CareVoice TracedGroundedRAG (top_k=3, min_context_score=0.5)...")
    return TracedGroundedRAG(top_k=3, min_context_score=0.5, tag="fastapi")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    logger.info("CareVoice RAG API starting up.")
    yield
    if get_rag_service.cache_info().currsize > 0:
        logger.info("Flushing Langfuse traces before shutdown.")
        get_rag_service().flush()


app = FastAPI(
    title="CareVoice RAG API",
    description="Grounded hospital policy, billing, and biomedical equipment assistant with hybrid retrieval, PII masking, and citations.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log method, path, status code, and latency without logging raw request bodies (DPDP-safe)."""
    request_id = uuid.uuid4().hex[:8]
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "req_id=%s method=%s path=%s status=%d duration_ms=%.2f",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


def extract_citations(answer: str, contexts: list[str], refused: bool) -> list[str]:
    if refused:
        return []
    inline = sorted(set(CITATION_PATTERN.findall(answer)))
    if inline:
        return inline
    # Fallback to retrieved chunk headers if LLM omitted exact bracket format
    fallback: list[str] = []
    for ctx in contexts:
        match = CITATION_PATTERN.search(ctx)
        if match and match.group(0) not in fallback:
            fallback.append(match.group(0))
    return fallback


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health() -> HealthResponse:
    """Lightweight liveness check — intentionally does NOT call the LLM or vector DB."""
    return HealthResponse(status="ok", service="carevoice-rag-api", version="1.0.0")


@app.post(
    "/ask",
    response_model=AskResponse,
    tags=["RAG"],
    dependencies=[Depends(verify_api_key)],
)
async def ask(
    payload: AskRequest,
    rag: RAGServiceProtocol = Depends(get_rag_service),
) -> AskResponse:
    """Run PII-masked hybrid retrieval + grounded LLM answer with inline citations."""
    try:
        # Offload blocking retrieval + Groq SDK call off the async event loop
        result = await asyncio.to_thread(rag.ask, payload.question, payload.source_filter)
    except Exception as exc:
        logger.exception("RAG pipeline error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAG backend temporarily unavailable. Please try again.",
        ) from exc

    citations = extract_citations(result.answer, result.contexts, result.refused)
    return AskResponse(
        answer=result.answer,
        citations=citations,
        refused=result.refused,
        top_score=round(result.top_score, 4),
        contexts_used=len(result.contexts),
        latency_ms=round(result.latency_ms, 2),
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
    )

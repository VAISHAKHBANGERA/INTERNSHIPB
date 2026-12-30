import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import time
from typing import Protocol
import uuid

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from app.auth import verify_api_key
from app.cost import CostTracker, log_cost_to_langfuse
from app.schemas import (
    AskRequest,
    AskResponse,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
)
from day10_rag.pii import mask_pii
from day11_evals.traced_rag import TracedGroundedRAG, TracedRAGResult

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("carevoice.api")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FEEDBACK_LOG_PATH = Path(__file__).resolve().parent / "feedback_log.jsonl"

CITATION_PATTERN = re.compile(r"\[([^\[\],]+?),\s*page\s*(\d+)\]", re.IGNORECASE)


class RAGServiceProtocol(Protocol):
    def ask(self, raw_query: str, source_filter: str | None = None) -> TracedRAGResult: ...
    def flush(self) -> None: ...


@lru_cache(maxsize=1)
def get_rag_service() -> RAGServiceProtocol:
    """Initialize TracedGroundedRAG once and reuse across requests (overridable in tests)."""
    logger.info("Initializing CareVoice TracedGroundedRAG (top_k=3, min_context_score=0.5)...")
    return TracedGroundedRAG(top_k=3, min_context_score=0.5, tag="fastapi")


def get_feedback_log_path() -> Path:
    """Overridable in pytest so tests never pollute real feedback logs."""
    return FEEDBACK_LOG_PATH


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    logger.info("CareVoice RAG API starting up.")
    yield
    if get_rag_service.cache_info().currsize > 0:
        logger.info("Flushing Langfuse traces before shutdown.")
        get_rag_service().flush()


app = FastAPI(
    title="CareVoice RAG API",
    description="Grounded hospital policy, billing, and biomedical equipment assistant with streaming SSE, citations, and feedback.",
    version="1.1.0",
    lifespan=lifespan,
)
cost_tracker = CostTracker()

# Fix browser CORS errors for local Next.js dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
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
    inline = sorted({m.group(0) for m in CITATION_PATTERN.finditer(answer)})
    if inline:
        return inline
    fallback: list[str] = []
    for ctx in contexts:
        match = CITATION_PATTERN.search(ctx)
        if match and match.group(0) not in fallback:
            fallback.append(match.group(0))
    return fallback


def build_citation_details(citations: list[str], contexts: list[str]) -> list[dict]:
    """Attach structured source, page, snippet, and PDF viewer URL to each citation chip."""
    details: list[dict] = []
    for label in citations:
        m = CITATION_PATTERN.search(label)
        if not m:
            continue
        source = m.group(1).strip()
        page = int(m.group(2))
        snippet = ""
        for ctx in contexts:
            if source.lower() in ctx.lower() and f"page {page}" in ctx.lower():
                snippet = ctx[:280].strip()
                break
        if not snippet and contexts:
            snippet = contexts[0][:280].strip()
        details.append(
            {
                "label": label,
                "source": source,
                "page": page,
                "snippet": snippet,
                "url": f"/sources/view?source={source}#page={page}",
            }
        )
    return details


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health() -> HealthResponse:
    """Lightweight liveness check — intentionally does NOT call the LLM or vector DB."""
    return HealthResponse(status="ok", service="carevoice-rag-api", version="1.1.0")


@app.post(
    "/ask",
    response_model=AskResponse,
    tags=["RAG"],
    dependencies=[Depends(verify_api_key)],
)
async def ask(
    payload: AskRequest,
    stream: bool = Query(default=False, description="Set true to receive Server-Sent Events (SSE) token stream."),
    rag: RAGServiceProtocol = Depends(get_rag_service),
):
    """Run PII-masked hybrid retrieval + grounded LLM answer (JSON by default, SSE when stream=true)."""
    if stream:
        async def event_generator() -> AsyncIterator[str]:
            message_id = f"msg-{uuid.uuid4().hex[:10]}"
            yield _sse_event("status", {"stage": "retrieving", "message": "Searching hospital manuals..."})

            try:
                result = await asyncio.to_thread(rag.ask, payload.question, payload.source_filter)
            except Exception as exc:
                logger.exception("Streaming RAG error: %s", exc)
                yield _sse_event("error", {"detail": "RAG backend temporarily unavailable. Check Docker and Groq key."})
                return

            citations = extract_citations(result.answer, result.contexts, result.refused)
            citation_details = build_citation_details(citations, result.contexts)

            req_cost = cost_tracker.calculate(result.prompt_tokens, result.completion_tokens)
            cost_tracker.record(req_cost)
            await asyncio.to_thread(
                log_cost_to_langfuse,
                result.masked_query,
                result.answer,
                req_cost,
                result.latency_ms,
                result.refused,
            )
            logger.info(
                "ask_cost model=%s prompt_tok=%d comp_tok=%d cost_usd=%.6f cost_inr=%.4f",
                req_cost.model,
                req_cost.prompt_tokens,
                req_cost.completion_tokens,
                req_cost.total_cost_usd,
                req_cost.total_cost_inr,
            )

            # Stream words progressively over SSE while preserving full Langfuse tracing & PII masking
            tokens = re.findall(r"\S+\s*", result.answer)
            for token in tokens:
                yield _sse_event("token", {"token": token})
                await asyncio.sleep(0.02)

            yield _sse_event(
                "metadata",
                {
                    "message_id": message_id,
                    "citations": citations,
                    "citation_details": citation_details,
                    "refused": result.refused,
                    "top_score": round(result.top_score, 4),
                    "contexts_used": len(result.contexts),
                    "latency_ms": round(result.latency_ms, 2),
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "cost_usd": req_cost.total_cost_usd,
                },
            )
            yield _sse_event("done", {"ok": True})

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    try:
        result = await asyncio.to_thread(rag.ask, payload.question, payload.source_filter)
    except Exception as exc:
        logger.exception("RAG pipeline error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAG backend temporarily unavailable. Please try again.",
        ) from exc

    citations = extract_citations(result.answer, result.contexts, result.refused)
    req_cost = cost_tracker.calculate(result.prompt_tokens, result.completion_tokens)
    cost_tracker.record(req_cost)
    await asyncio.to_thread(
        log_cost_to_langfuse,
        result.masked_query,
        result.answer,
        req_cost,
        result.latency_ms,
        result.refused,
    )
    logger.info(
        "ask_cost model=%s prompt_tok=%d comp_tok=%d cost_usd=%.6f cost_inr=%.4f",
        req_cost.model,
        req_cost.prompt_tokens,
        req_cost.completion_tokens,
        req_cost.total_cost_usd,
        req_cost.total_cost_inr,
    )
    return AskResponse(
        answer=result.answer,
        citations=citations,
        refused=result.refused,
        top_score=round(result.top_score, 4),
        contexts_used=len(result.contexts),
        latency_ms=round(result.latency_ms, 2),
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        cost_usd=req_cost.total_cost_usd,
    )


@app.get("/sources/view", tags=["RAG"])
async def view_source_pdf(source: str = Query(..., description="PDF filename from a citation chip")):
    """Safely serve a hospital manual PDF so citation chips can open directly at #page=X."""
    safe_name = Path(source).name
    if not safe_name.lower().endswith(".pdf") or safe_name != source.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PDF filename.")

    for match in PROJECT_ROOT.rglob(safe_name):
        if match.is_file() and "node_modules" not in match.parts and ".venv" not in match.parts:
            return FileResponse(match, media_type="application/pdf", filename=safe_name)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Source PDF '{safe_name}' not found.")


@app.post(
    "/feedback",
    response_model=FeedbackResponse,
    tags=["Feedback"],
    dependencies=[Depends(verify_api_key)],
)
async def submit_feedback(
    payload: FeedbackRequest,
    log_path: Path = Depends(get_feedback_log_path),
) -> FeedbackResponse:
    """Persist thumbs-up / thumbs-down ratings to JSONL with DPDP PII masking."""
    feedback_id = f"fb-{uuid.uuid4().hex[:8]}"
    record = {
        "feedback_id": feedback_id,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "message_id": payload.message_id,
        "rating": payload.rating,
        "question": mask_pii(payload.question).masked_text,
        "answer": payload.answer,
        "citations": payload.citations,
        "comment": mask_pii(payload.comment).masked_text if payload.comment else None,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    total = sum(1 for _ in log_path.open("r", encoding="utf-8"))
    logger.info("Saved feedback %s (rating=%s, message_id=%s)", feedback_id, payload.rating, payload.message_id)
    return FeedbackResponse(
        status="saved",
        feedback_id=feedback_id,
        rating=payload.rating,
        total_logged=total,
    )


@app.get(
    "/feedback",
    tags=["Feedback"],
    dependencies=[Depends(verify_api_key)],
)
async def list_feedback(log_path: Path = Depends(get_feedback_log_path)) -> dict:
    """Inspect stored user feedback records."""
    if not log_path.exists():
        return {"count": 0, "items": []}
    items = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {"count": len(items), "items": items}


@app.get(
    "/metrics/cost",
    tags=["System"],
    dependencies=[Depends(verify_api_key)],
)
async def get_cost_metrics() -> dict:
    """Return cumulative and average cost per request for governance dashboards."""
    return cost_tracker.summary()

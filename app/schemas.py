from typing import Literal
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    service: str = Field(..., examples=["carevoice-rag-api"])
    version: str = Field(..., examples=["1.0.0"])


class AskRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=3,
        max_length=1000,
        description="Hospital policy, billing, or biomedical equipment question (English or Tamil).",
        examples=["What fee do I pay if I cancel my appointment 2 hours early?"],
    )
    source_filter: str | None = Field(
        default=None,
        description="Optional PDF filename filter (e.g., 'carevoice_opd_policy.pdf').",
        examples=[None],
    )


class AskResponse(BaseModel):
    answer: str = Field(..., description="Grounded answer with inline [source, page] citations.")
    citations: list[str] = Field(default_factory=list, description="Unique [source, page] references used.")
    refused: bool = Field(..., description="True when evidence was weak or off-topic.")
    top_score: float = Field(..., description="Top cross-encoder relevance logit.")
    contexts_used: int = Field(..., description="Number of pruned chunks sent to the LLM.")
    latency_ms: float = Field(..., description="End-to-end RAG latency in milliseconds.")
    prompt_tokens: int = Field(..., description="LLM input tokens consumed.")
    completion_tokens: int = Field(..., description="LLM output tokens generated.")
    cost_usd: float = Field(default=0.0, description="Estimated LLM cost for this request in USD.")


class FeedbackRequest(BaseModel):
    message_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=1, max_length=1000)
    answer: str = Field(..., min_length=1, max_length=8000)
    rating: Literal["up", "down"]
    citations: list[str] = Field(default_factory=list)
    comment: str | None = Field(default=None, max_length=500)


class FeedbackResponse(BaseModel):
    status: str = Field(..., examples=["saved"])
    feedback_id: str
    rating: Literal["up", "down"]
    total_logged: int

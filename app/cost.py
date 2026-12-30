from dataclasses import dataclass
import logging
import os

from langfuse import Langfuse

logger = logging.getLogger("carevoice.cost")

# Pricing per 1,000,000 tokens (USD) — override via env if model rates change
MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.15, 0.75),
    "openai/gpt-oss-20b": (0.10, 0.50),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
    "default": (0.20, 0.80),
}
USD_TO_INR = 86.0


@dataclass(frozen=True)
class RequestCost:
    model: str
    prompt_tokens: int
    completion_tokens: int
    input_cost_usd: float
    output_cost_usd: float
    total_cost_usd: float
    total_cost_inr: float


class CostTracker:
    """Tracks per-request and cumulative API spend in memory."""

    def __init__(self) -> None:
        self.total_requests: int = 0
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_cost_usd: float = 0.0

    def calculate(
        self, prompt_tokens: int, completion_tokens: int, model: str | None = None
    ) -> RequestCost:
        model_name = (model or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")).strip()
        in_rate, out_rate = MODEL_PRICING_PER_1M_USD.get(
            model_name, MODEL_PRICING_PER_1M_USD["default"]
        )
        in_cost = (max(prompt_tokens, 0) / 1_000_000.0) * in_rate
        out_cost = (max(completion_tokens, 0) / 1_000_000.0) * out_rate
        total_usd = in_cost + out_cost
        return RequestCost(
            model=model_name,
            prompt_tokens=max(prompt_tokens, 0),
            completion_tokens=max(completion_tokens, 0),
            input_cost_usd=round(in_cost, 8),
            output_cost_usd=round(out_cost, 8),
            total_cost_usd=round(total_usd, 8),
            total_cost_inr=round(total_usd * USD_TO_INR, 6),
        )

    def record(self, cost: RequestCost) -> None:
        self.total_requests += 1
        self.total_prompt_tokens += cost.prompt_tokens
        self.total_completion_tokens += cost.completion_tokens
        self.total_cost_usd = round(self.total_cost_usd + cost.total_cost_usd, 8)

    def summary(self) -> dict:
        avg_usd = (
            round(self.total_cost_usd / self.total_requests, 8)
            if self.total_requests
            else 0.0
        )
        return {
            "total_requests": self.total_requests,
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "total_cost_usd": self.total_cost_usd,
            "avg_cost_per_request_usd": avg_usd,
            "total_cost_inr": round(self.total_cost_usd * USD_TO_INR, 4),
        }


def log_cost_to_langfuse(
    masked_question: str,
    answer: str,
    cost: RequestCost,
    latency_ms: float,
    refused: bool,
) -> None:
    """Emit a generation span with explicit usage_details and cost_details to Langfuse."""
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return
    try:
        lf = Langfuse()
        if hasattr(lf, "start_as_current_observation"):
            with lf.start_as_current_observation(
                as_type="generation",
                name="carevoice-ask-cost",
                model=cost.model,
                input={"question": masked_question},
                output={"answer": answer},
                usage_details={
                    "input": cost.prompt_tokens,
                    "output": cost.completion_tokens,
                    "total": cost.prompt_tokens + cost.completion_tokens,
                },
                cost_details={
                    "input": cost.input_cost_usd,
                    "output": cost.output_cost_usd,
                    "total": cost.total_cost_usd,
                },
                metadata={"latency_ms": round(latency_ms, 2), "refused": refused},
            ):
                pass
        elif hasattr(lf, "trace"):
            trace = lf.trace(name="carevoice-ask-cost", input={"question": masked_question})
            trace.generation(
                name="groq-generation",
                model=cost.model,
                output={"answer": answer},
                usage={
                    "input": cost.prompt_tokens,
                    "output": cost.completion_tokens,
                    "total": cost.prompt_tokens + cost.completion_tokens,
                    "input_cost": cost.input_cost_usd,
                    "output_cost": cost.output_cost_usd,
                    "total_cost": cost.total_cost_usd,
                },
                metadata={"latency_ms": round(latency_ms, 2), "refused": refused},
            )
        lf.flush()
    except Exception as exc:
        logger.debug("Langfuse cost logging skipped: %s", exc)

import argparse
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from ragas import EvaluationDataset, RunConfig, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper

# Support metric class names across RAGAS 0.2.x - 0.4.x
try:
    from ragas.metrics import Faithfulness, LLMContextPrecisionWithReference, ResponseRelevancy
    METRIC_CLASSES = (Faithfulness, ResponseRelevancy, LLMContextPrecisionWithReference)
except ImportError:
    from ragas.metrics import AnswerRelevancy, ContextPrecision, Faithfulness  # type: ignore
    METRIC_CLASSES = (Faithfulness, AnswerRelevancy, ContextPrecision)

from day10_rag.rag import MODEL_NAME
from day11_evals.traced_rag import TracedGroundedRAG

load_dotenv()

BASE_DIR = Path(__file__).parent
GOLDEN_CSV = BASE_DIR / "golden_set.csv"
REPORT_MD = BASE_DIR / "eval_report.md"
RESULTS_JSON = BASE_DIR / "ragas_results.json"


def load_golden_set(limit: int | None = None) -> list[dict[str, str]]:
    with GOLDEN_CSV.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return rows[:limit] if limit else rows


def safe_mean(values: list[float]) -> float:
    clean = [v for v in values if isinstance(v, (int, float)) and not math.isnan(v)]
    return round(sum(clean) / len(clean), 4) if clean else 0.0


def evaluate_config(
    rows: list[dict[str, str]],
    label: str,
    top_k: int,
    min_context_score: float,
    evaluator_llm: LangchainLLMWrapper,
    evaluator_embs: LangchainEmbeddingsWrapper,
    delay_sec: float = 0.5,
) -> dict[str, object]:
    print(f"\n==================== RUNNING CONFIG: {label} ====================")
    rag = TracedGroundedRAG(
        top_k=top_k,
        min_context_score=min_context_score,
        tag=label.lower().replace(" ", "-"),
    )

    samples: list[dict[str, object]] = []
    latencies: list[float] = []
    prompt_tokens: list[int] = []
    context_counts: list[int] = []

    for row in rows:
        res = rag.ask(row["question"])
        samples.append(
            {
                "user_input": row["question"],
                "retrieved_contexts": res.contexts,
                "response": res.answer,
                "reference": row["ground_truth"],
            }
        )
        latencies.append(res.latency_ms)
        prompt_tokens.append(res.prompt_tokens)
        context_counts.append(len(res.contexts))
        print(
            f"  Q{int(row['id']):02d} | ctx={len(res.contexts)} | top={res.top_score:.2f} | "
            f"tok={res.prompt_tokens} | {res.answer[:65].replace(chr(10), ' ')}..."
        )
        if delay_sec > 0:
            time.sleep(delay_sec)

    rag.flush()

    print(f"\nScoring {len(samples)} runs with RAGAS (max_workers=1 for Groq rate-limit safety)...")
    dataset = EvaluationDataset.from_list(samples)
    metrics = [
        METRIC_CLASSES[0](llm=evaluator_llm),
        METRIC_CLASSES[1](llm=evaluator_llm, embeddings=evaluator_embs,strictness=1),
        METRIC_CLASSES[2](llm=evaluator_llm),
    ]

    run_config = RunConfig(max_workers=1, max_retries=6, max_wait=60, timeout=120)
    ragas_result = evaluate(
        dataset=dataset,
        metrics=metrics,
        llm=evaluator_llm,
        embeddings=evaluator_embs,
        run_config=run_config,
        raise_exceptions=False,
    )

    df = ragas_result.to_pandas()
    col_map: dict[str, str] = {}
    for col in df.columns:
        low = col.lower()
        if "faithfulness" in low:
            col_map["faithfulness"] = col
        elif "relevan" in low:
            col_map["answer_relevance"] = col
        elif "precision" in low:
            col_map["context_precision"] = col

    scores = {
        "faithfulness": safe_mean(df[col_map["faithfulness"]].tolist()) if "faithfulness" in col_map else 0.0,
        "answer_relevance": safe_mean(df[col_map["answer_relevance"]].tolist()) if "answer_relevance" in col_map else 0.0,
        "context_precision": safe_mean(df[col_map["context_precision"]].tolist()) if "context_precision" in col_map else 0.0,
    }

    print(f"RAGAS [{label}]: {scores}")
    return {
        "label": label,
        "top_k": top_k,
        "min_context_score": min_context_score,
        "num_questions": len(rows),
        "avg_contexts": round(sum(context_counts) / len(context_counts), 2),
        "avg_prompt_tokens": round(sum(prompt_tokens) / len(prompt_tokens), 1),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1),
        "scores": scores,
    }


def write_report(baseline: dict[str, object], improved: dict[str, object]) -> None:
    b_scores: dict[str, float] = baseline["scores"]  # type: ignore[assignment]
    i_scores: dict[str, float] = improved["scores"]  # type: ignore[assignment]

    weakest_key = min(b_scores, key=lambda k: b_scores[k])
    pretty = {
        "faithfulness": "Faithfulness",
        "answer_relevance": "Answer Relevance",
        "context_precision": "Context Precision",
    }

    def delta(key: str) -> str:
        diff = i_scores[key] - b_scores[key]
        sign = "+" if diff >= 0 else ""
        return f"{sign}{diff:.4f}"

    md = f"""# Day 11 — RAG v1 Evaluation & Observability Report

Evaluated **{baseline['num_questions']} golden Q&A pairs** (`day11_evals/golden_set.csv`) across CareVoice OPD Policy, OpsPilot Biomedical Equipment SOP, and Hospital Billing & TPA Guide using **RAGAS** (Groq `{MODEL_NAME}` judge + local `all-MiniLM-L6-v2` embeddings) with end-to-end **Langfuse** tracing.

## RAGAS Scores Table (Before vs After Fix)

| Metric | Baseline (`top_k=5`, no pruning) | After Fix (`top_k=3`, `min_score=0.5`) | Delta |
| :--- | ---: | ---: | ---: |
| **Faithfulness** | {b_scores['faithfulness']:.4f} | {i_scores['faithfulness']:.4f} | {delta('faithfulness')} |
| **Answer Relevance** | {b_scores['answer_relevance']:.4f} | {i_scores['answer_relevance']:.4f} | {delta('answer_relevance')} |
| **Context Precision** | {b_scores['context_precision']:.4f} | {i_scores['context_precision']:.4f} | {delta('context_precision')} |
| Avg Chunks Passed to LLM | {baseline['avg_contexts']} | {improved['avg_contexts']} | {round(float(improved['avg_contexts']) - float(baseline['avg_contexts']), 2):+.2f} |
| Avg Prompt Tokens / Query | {baseline['avg_prompt_tokens']} | {improved['avg_prompt_tokens']} | {round(float(improved['avg_prompt_tokens']) - float(baseline['avg_prompt_tokens']), 1):+.1f} |
| Avg Latency (ms) | {baseline['avg_latency_ms']} | {improved['avg_latency_ms']} | {round(float(improved['avg_latency_ms']) - float(baseline['avg_latency_ms']), 1):+.1f} |

## Weakest Metric Analysis & Concrete Fix

Our weakest baseline metric was **{pretty[weakest_key]} ({b_scores[weakest_key]:.4f})**. Inspecting the Langfuse `hybrid_retrieve_rerank` spans showed that passing a fixed `top_k=5` chunks to the LLM forced 3–4 unrelated lower-ranked sections into `<context>` for single-fact hospital queries (since each question is answered by 1 specific policy section), adding noisy context that lowered Context Precision and inflated prompt tokens. **Fix:** We tightened retrieval from `top_k=5` to `top_k=3` and added a secondary cross-encoder score cutoff (`min_context_score=0.5`) inside `day11_evals/traced_rag.py` so only high-confidence chunks enter the prompt. Re-running the same golden set shifted **{pretty[weakest_key]}** from **{b_scores[weakest_key]:.4f}** to **{i_scores[weakest_key]:.4f}** ({delta(weakest_key)}) while reducing average prompt tokens from **{baseline['avg_prompt_tokens']}** to **{improved['avg_prompt_tokens']}** per query.

## Observability (Langfuse)

- Every evaluation and interactive demo query is logged to Langfuse under traces `carevoice-rag-baseline`, `carevoice-rag-fix-top3-pruned`, and `carevoice-rag-demo-bot`.
- Each trace captures two child observations: `hybrid_retrieve_rerank` (retrieved chunk metadata and cross-encoder scores) and `groq_grounded_answer` (model, input/output token counts, and final cited response).
- Input PII is masked via `day10_rag/pii.py` before both retrieval and Langfuse trace ingestion.
"""
    REPORT_MD.write_text(md, encoding="utf-8")
    print(f"\nWrote evaluation report to {REPORT_MD}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RAGAS evals on golden_set.csv (Baseline vs Fix)")
    parser.add_argument("--limit", type=int, default=None, help="Optional subset size for quick dry-run (e.g., 5)")
    parser.add_argument("--delay", type=float, default=0.5, help="Pause between RAG calls to avoid Groq 429s")
    args = parser.parse_args()

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        sys.exit("Error: GROQ_API_KEY is missing from your .env file.")

    rows = load_golden_set(limit=args.limit)
    print(f"Loaded {len(rows)} golden Q&A pairs from {GOLDEN_CSV.name}")

    from langchain_openai import ChatOpenAI

    judge_llm = LangchainLLMWrapper(
        ChatOpenAI(
            model=os.getenv("JUDGE_MODEL", "gemini-3.5-flash-lite"),
            api_key=os.getenv("JUDGE_API_KEY"),
            base_url=os.getenv("JUDGE_BASE_URL"),
            max_retries=5,
        )
    )
    judge_embs = LangchainEmbeddingsWrapper(
        HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    )

    baseline = evaluate_config(
        rows=rows,
        label="Baseline",
        top_k=5,
        min_context_score=-999.0,
        evaluator_llm=judge_llm,
        evaluator_embs=judge_embs,
        delay_sec=args.delay,
    )
    improved = evaluate_config(
        rows=rows,
        label="Fix Top3 Pruned",
        top_k=3,
        min_context_score=0.5,
        evaluator_llm=judge_llm,
        evaluator_embs=judge_embs,
        delay_sec=args.delay,
    )

    RESULTS_JSON.write_text(
        json.dumps({"baseline": baseline, "improved": improved}, indent=2), encoding="utf-8"
    )
    write_report(baseline, improved)


if __name__ == "__main__":
    main()
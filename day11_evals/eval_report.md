# Day 11 - RAG v1 Evaluation & Observability Report

Evaluated **30 golden Q&A pairs** (`day11_evals/golden_set.csv`) across CareVoice OPD Policy, OpsPilot Biomedical Equipment SOP, and Hospital Billing & TPA Guide using **RAGAS** (Groq `openai/gpt-oss-120b` generator + external OpenAI-compatible RAGAS judge + local `all-MiniLM-L6-v2` embeddings) with end-to-end **Langfuse** tracing.

---

## RAGAS Scores Table (Before vs After Fix)

| Metric                    | Baseline (`top_k=5`, no pruning) | After Fix (`top_k=3`, `min_score=0.5`) |    Delta |
| :------------------------ | -------------------------------: | -------------------------------------: | -------: |
| **Faithfulness**          |                           0.9361 |                                 0.9690 |  +0.0329 |
| **Answer Relevance**      |                           0.8756 |                                 0.8785 |  +0.0029 |
| **Context Precision**     |                           1.0000 |                                 1.0000 |  +0.0000 |
| Avg Chunks Passed to LLM  |                              5.0 |                                    1.0 |    -4.00 |
| Avg Prompt Tokens / Query |                            709.0 |                                  435.2 |   -273.8 |
| Avg Latency (ms)*         |                           3432.9 |                                22744.1 | +19311.2 |

*\*Pass 2 average latency reflects Groq free-tier TPM/RPM retry backoff during back-to-back 30-query runs rather than slower retrieval.*

---

## Weakest Metric Analysis & Concrete Fix

Our weakest baseline metric was **Answer Relevance (0.8756)**, followed by **Faithfulness (0.9361)**, even though **Context Precision was already 1.0000**. Inspecting the Langfuse `hybrid_retrieve_rerank` spans showed that passing a fixed `top_k=5` chunks forced 4 unrelated lower-ranked policy sections into `<context>` for single-fact hospital queries, diluting prompt focus and inflating input tokens (`709.0` tokens/query).

**Fix:** We tightened retrieval from `top_k=5` to `top_k=3` and added a secondary cross-encoder score cutoff (`min_context_score=0.5`) in `day11_evals/traced_rag.py` so only high-confidence chunks enter the prompt. Re-running all 30 golden questions kept **Context Precision at 1.0000**, improved **Answer Relevance** from **0.8756** to **0.8785** (+0.0029), boosted **Faithfulness** from **0.9361** to **0.9690** (+0.0329), and cut average prompt tokens by **38.6%** (**709.0** to **435.2** tokens/query).

---

## Observability (Langfuse)

- Every evaluation and interactive demo query is logged to Langfuse under traces `carevoice-rag-baseline`, `carevoice-rag-fix-top3-pruned`, and `carevoice-rag-demo-bot`.
- Each trace captures two child observations: `hybrid_retrieve_rerank` (retrieved chunk metadata and cross-encoder scores) and `groq_grounded_answer` (model, input/output token counts, and final cited response).
- Input PII is masked via `day10_rag/pii.py` before both retrieval and Langfuse trace ingestion.

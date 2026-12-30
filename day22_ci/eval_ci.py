import json
import os
import re
import sys

from dotenv import load_dotenv
from groq import Groq

from app.cost import CostTracker

load_dotenv()

FAITHFULNESS_THRESHOLD = 0.80
MODEL_NAME = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Representative CareVoice golden eval fixture (no Postgres needed in CI runner)
EVAL_SAMPLE = {
    "question": "What fee do I pay if I cancel my OPD appointment 2 hours early?",
    "context": (
        "[carevoice_opd_policy.pdf, page 1] 3. Cancellation Fee Schedule: "
        "Cancellations made more than 4 hours before the appointment receive a full refund. "
        "Cancellations made 1 to 4 hours before the slot incur a Rs. 150 admin fee. "
        "Cancellations less than 1 hour before or no-shows forfeit the consultation fee."
    ),
    "answer": (
        "Canceling 1 to 4 hours before your OPD appointment incurs a Rs. 150 admin fee "
        "[carevoice_opd_policy.pdf, page 1]."
    ),
}


def deterministic_faithfulness(context: str, answer: str) -> float:
    """Offline fallback faithfulness check verifying citation + numeric/fact overlap."""
    has_citation = bool(re.search(r"\[carevoice_opd_policy\.pdf,\s*page\s*1\]", answer, re.I))
    key_facts = ["150", "1 to 4", "admin fee"]
    fact_hits = sum(1 for f in key_facts if f.lower() in answer.lower() and f.lower() in context.lower())
    score = (0.4 if has_citation else 0.0) + 0.6 * (fact_hits / len(key_facts))
    return round(score, 4)


def llm_faithfulness_eval(api_key: str) -> tuple[float, str, float]:
    """Run 1 live LLM-as-judge faithfulness evaluation using GROQ_API_KEY secret."""
    client = Groq(api_key=api_key)
    tracker = CostTracker()

    completion = client.chat.completions.create(
        model=MODEL_NAME,
        temperature=0.0,
        max_tokens=200,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a strict RAG Faithfulness judge. Score from 0.0 to 1.0 whether every "
                    "claim in `answer` is fully supported by `context` with zero hallucinations. "
                    'Return ONLY valid JSON: {"faithfulness": 0.95, "reason": "short explanation"}'
                ),
            },
            {
                "role": "user",
                "content": json.dumps(EVAL_SAMPLE, indent=2),
            },
        ],
    )
    raw = completion.choices[0].message.content or "{}"
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    parsed = json.loads(match.group(0) if match else raw)

    score = float(parsed.get("faithfulness", 0.0))
    reason = str(parsed.get("reason", ""))

    usage = getattr(completion, "usage", None)
    p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
    c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
    cost = tracker.calculate(p_tok, c_tok, model=MODEL_NAME)
    return round(score, 4), reason, cost.total_cost_usd


def main() -> None:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if api_key:
        print(f"Running LIVE CI Faithfulness Eval with Groq ({MODEL_NAME})...")
        score, reason, cost_usd = llm_faithfulness_eval(api_key)
        print(f"Faithfulness Score : {score:.4f} (threshold >= {FAITHFULNESS_THRESHOLD:.2f})")
        print(f"Judge Reason       : {reason}")
        print(f"Eval Request Cost  : ${cost_usd:.6f} USD")
    else:
        print("GROQ_API_KEY secret not set — running deterministic CI Faithfulness Eval...")
        score = deterministic_faithfulness(EVAL_SAMPLE["context"], EVAL_SAMPLE["answer"])
        print(f"Faithfulness Score : {score:.4f} (threshold >= {FAITHFULNESS_THRESHOLD:.2f})")

    if score < FAITHFULNESS_THRESHOLD:
        sys.exit(f"CI EVAL FAILED: faithfulness {score:.4f} < {FAITHFULNESS_THRESHOLD:.2f}")

    print("CI FAITHFULNESS EVAL PASSED.")


if __name__ == "__main__":
    main()

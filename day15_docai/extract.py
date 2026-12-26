import argparse
import base64
import csv
import json
import os
from pathlib import Path
import re
import sys
import time

from dotenv import load_dotenv
import fitz  # PyMuPDF
from groq import Groq
import httpx

from day15_docai.schemas import InvoiceData
from day15_docai.validator import APPROVAL_THRESHOLD, validate_invoice

load_dotenv()

BASE_DIR = Path(__file__).parent
INVOICES_DIR = BASE_DIR / "invoices"
EXTRACTED_DIR = BASE_DIR / "extracted"
GROUND_TRUTH_PATH = BASE_DIR / "ground_truth.json"
ACCURACY_CSV = BASE_DIR / "accuracy.csv"
APPROVAL_QUEUE_JSON = BASE_DIR / "approval_queue.json"

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

EXTRACTION_SYSTEM_PROMPT = """You are a strict Indian GST invoice extraction engine.
Extract the EXACT values printed on the invoice — do NOT correct vendor math mistakes.
Return ONLY valid JSON matching this exact schema:
{
  "invoice_number": "string",
  "invoice_date": "YYYY-MM-DD",
  "vendor_name": "string",
  "vendor_gstin": "15-char GSTIN",
  "buyer_name": "string",
  "buyer_gstin": "15-char GSTIN",
  "line_items": [
    {"description": "string", "hsn_sac": "string", "quantity": 0.0, "unit_price": 0.0, "line_total": 0.0}
  ],
  "taxable_value": 0.0,
  "gst_rate_pct": 0.0,
  "cgst": 0.0,
  "sgst": 0.0,
  "igst": 0.0,
  "grand_total": 0.0,
  "model_confidence": 0.95
}"""

EVAL_FIELDS = [
    "invoice_number",
    "invoice_date",
    "vendor_name",
    "vendor_gstin",
    "buyer_gstin",
    "taxable_value",
    "gst_rate_pct",
    "cgst",
    "sgst",
    "igst",
    "grand_total",
    "line_items_count",
]


def _clean_json_text(raw: str) -> str:
    text = raw.strip()
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    return match.group(0) if match else text


def extract_pdf_text(pdf_path: Path) -> str:
    with fitz.open(pdf_path) as doc:
        return "\n".join(page.get_text("text") for page in doc).strip()


def render_pdf_first_page_b64(pdf_path: Path) -> str:
    with fitz.open(pdf_path) as doc:
        pix = doc[0].get_pixmap(dpi=150)
        return base64.b64encode(pix.tobytes("png")).decode("ascii")


def extract_via_groq_text(client: Groq, invoice_text: str) -> InvoiceData:
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        temperature=0.0,
        max_tokens=900,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {"role": "user", "content": f"Extract fields from this invoice text:\n\n{invoice_text}"},
        ],
    )
    raw = completion.choices[0].message.content or "{}"
    return InvoiceData.model_validate_json(_clean_json_text(raw))


def extract_via_vision_api(pdf_path: Path) -> InvoiceData:
    """Call an OpenAI-compatible Vision LLM (e.g., Google AI Studio gemini-3.5-flash-lite)."""
    api_key = os.getenv("VISION_API_KEY") or os.getenv("JUDGE_API_KEY")
    base_url = (
        os.getenv("VISION_BASE_URL")
        or os.getenv("JUDGE_BASE_URL")
        or "https://generativelanguage.googleapis.com/v1beta/openai/"
    ).rstrip("/")
    model = os.getenv("VISION_MODEL") or os.getenv("JUDGE_MODEL") or "gemini-3.5-flash-lite"

    if not api_key:
        raise RuntimeError("VISION_API_KEY (or JUDGE_API_KEY) is not configured for Vision mode.")

    b64_png = render_pdf_first_page_b64(pdf_path)
    payload = {
        "model": model,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract all GST invoice fields from this scanned invoice image."},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_png}"}},
                ],
            },
        ],
    }
    resp = httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=60.0,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    return InvoiceData.model_validate_json(_clean_json_text(content))


def _field_matches(field: str, extracted: dict | None, truth: dict) -> bool:
    if extracted is None:
        return False
    if field == "line_items_count":
        return len(extracted.get("line_items", [])) == len(truth.get("line_items", []))
    ev = extracted.get(field)
    tv = truth.get(field)
    if isinstance(tv, (int, float)):
        try:
            return abs(float(ev) - float(tv)) <= 0.01
        except (TypeError, ValueError):
            return False
    return str(ev or "").strip().lower() == str(tv or "").strip().lower()


def write_accuracy_csv(
    extracted_map: dict[str, dict | None], ground_truth: dict[str, dict]
) -> float:
    total_invoices = len(ground_truth)
    rows = []
    total_hits = 0
    total_cells = total_invoices * len(EVAL_FIELDS)

    for field in EVAL_FIELDS:
        hits = sum(
            1
            for inv_id, truth in ground_truth.items()
            if _field_matches(field, extracted_map.get(inv_id), truth)
        )
        total_hits += hits
        acc = round((hits / total_invoices) * 100, 2) if total_invoices else 0.0
        rows.append({"field": field, "correct": hits, "total": total_invoices, "accuracy_pct": acc})

    overall_pct = round((total_hits / total_cells) * 100, 2) if total_cells else 0.0
    rows.append({"field": "OVERALL", "correct": total_hits, "total": total_cells, "accuracy_pct": overall_pct})

    with ACCURACY_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["field", "correct", "total", "accuracy_pct"])
        writer.writeheader()
        writer.writerows(rows)

    return overall_pct


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract 15 GST invoices, validate math, and queue low-confidence bills.")
    parser.add_argument(
        "--mode",
        choices=["text", "vision"],
        default="text",
        help="'text' = PyMuPDF text layer + Groq (routes image-only scans to human queue); 'vision' = Vision LLM on rendered PNGs.",
    )
    parser.add_argument("--delay", type=float, default=0.8, help="Seconds between API calls.")
    args = parser.parse_args()

    api_key = os.getenv("GROQ_API_KEY")
    if args.mode == "text" and not api_key:
        sys.exit("Error: GROQ_API_KEY is missing from your .env file.")

    if not GROUND_TRUTH_PATH.exists():
        sys.exit("Error: ground_truth.json missing. Run `uv run python -m day15_docai.generate_invoices` first.")

    EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    ground_truth: dict[str, dict] = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    groq_client = Groq(api_key=api_key) if api_key else None

    extracted_map: dict[str, dict | None] = {}
    approval_queue: list[dict] = []

    pdf_files = sorted(INVOICES_DIR.glob("*.pdf"))
    print(f"Processing {len(pdf_files)} invoices in mode='{args.mode}' (threshold={APPROVAL_THRESHOLD})...\n")

    for pdf_path in pdf_files:
        inv_id = pdf_path.stem
        out_json = EXTRACTED_DIR / f"{inv_id}.json"

        try:
            if args.mode == "vision":
                invoice = extract_via_vision_api(pdf_path)
                method = "vision_llm"
            else:
                text = extract_pdf_text(pdf_path)
                if len(text) < 40:
                    # Image-only / handwritten scan — cannot be read by plain PDF text extraction
                    record = {
                        "file": pdf_path.name,
                        "extraction_method": "pymupdf_text_failed",
                        "extracted": None,
                        "validation": {
                            "final_confidence": 0.0,
                            "needs_approval": True,
                            "errors": [
                                "Scanned/handwritten image-only PDF has no extractable text layer. "
                                "Route to human review or re-run with `--mode vision`."
                            ],
                        },
                    }
                    out_json.write_text(json.dumps(record, indent=2), encoding="utf-8")
                    extracted_map[inv_id] = None
                    approval_queue.append(
                        {
                            "invoice_id": inv_id,
                            "file": pdf_path.name,
                            "final_confidence": 0.0,
                            "model_confidence": 0.0,
                            "reasons": record["validation"]["errors"],
                            "extracted_summary": None,
                        }
                    )
                    print(f"  {inv_id} | SCAN/NO-TEXT | conf=0.00 | -> APPROVAL QUEUE (image-only PDF)")
                    continue

                assert groq_client is not None
                invoice = extract_via_groq_text(groq_client, text)
                method = f"pymupdf_text+{GROQ_MODEL}"

            validation = validate_invoice(invoice)
            extracted_dict = invoice.model_dump()
            extracted_map[inv_id] = extracted_dict

            full_payload = {
                "file": pdf_path.name,
                "extraction_method": method,
                "extracted": extracted_dict,
                "validation": validation.model_dump(),
            }
            out_json.write_text(json.dumps(full_payload, indent=2), encoding="utf-8")

            status = "APPROVAL QUEUE" if validation.needs_approval else "AUTO-APPROVED"
            print(
                f"  {inv_id} | model_conf={validation.model_confidence:.2f} | "
                f"final_conf={validation.final_confidence:.2f} | "
                f"errors={len(validation.errors)} | -> {status}"
            )

            if validation.needs_approval:
                approval_queue.append(
                    {
                        "invoice_id": inv_id,
                        "file": pdf_path.name,
                        "final_confidence": validation.final_confidence,
                        "model_confidence": validation.model_confidence,
                        "reasons": validation.errors or [f"Confidence below {APPROVAL_THRESHOLD}"],
                        "extracted_summary": {
                            "vendor_name": invoice.vendor_name,
                            "vendor_gstin": invoice.vendor_gstin,
                            "taxable_value": invoice.taxable_value,
                            "cgst": invoice.cgst,
                            "sgst": invoice.sgst,
                            "igst": invoice.igst,
                            "grand_total": invoice.grand_total,
                        },
                    }
                )
        except Exception as exc:
            extracted_map[inv_id] = None
            approval_queue.append(
                {
                    "invoice_id": inv_id,
                    "file": pdf_path.name,
                    "final_confidence": 0.0,
                    "model_confidence": 0.0,
                    "reasons": [f"Extraction exception: {exc}"],
                    "extracted_summary": None,
                }
            )
            print(f"  {inv_id} | ERROR: {exc} | -> APPROVAL QUEUE")

        if args.delay > 0:
            time.sleep(args.delay)

    APPROVAL_QUEUE_JSON.write_text(json.dumps(approval_queue, indent=2), encoding="utf-8")
    overall_acc = write_accuracy_csv(extracted_map, ground_truth)

    print(f"\nDone! Overall field accuracy: {overall_acc:.2f}% (saved to {ACCURACY_CSV.name})")
    print(f"Invoices routed to human approval: {len(approval_queue)}/{len(pdf_files)} (saved to {APPROVAL_QUEUE_JSON.name})")


if __name__ == "__main__":
    main()

import re
from dataclasses import dataclass

# Order matters: match 12-digit Aadhaar BEFORE 10-digit Indian phone numbers
PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("PATIENT_ID", re.compile(r"\b(?:MRN|UHID|PAT)[-\s]?\d{4,10}\b", re.IGNORECASE)),
    ("PHONE", re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")),
]


@dataclass
class PIIMaskResult:
    masked_text: str
    detected_types: list[str]


def mask_pii(text: str) -> PIIMaskResult:
    """Redact Indian & hospital PII before embedding, logging, or sending to an LLM."""
    masked = text
    detected: list[str] = []

    for label, pattern in PII_PATTERNS:
        if pattern.search(masked):
            detected.append(label)
            masked = pattern.sub(f"[{label}]", masked)

    return PIIMaskResult(masked_text=masked, detected_types=detected)


if __name__ == "__main__":
    sample = (
        "Patient MRN-884210 (Aadhaar 2345 6789 0123, PAN ABCDE1234F, "
        "phone +91 9876543210, email ravi@example.com) asked about Rs. 7,500 room tariff."
    )
    res = mask_pii(sample)
    print("Detected:", res.detected_types)
    print("Masked:  ", res.masked_text)

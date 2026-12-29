import argparse
import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time
from typing import Any

from dotenv import load_dotenv
import edge_tts
from groq import Groq

from day10_rag.pii import mask_pii

load_dotenv()

BASE_DIR = Path(__file__).parent
CLIPS_DIR = BASE_DIR / "clips"
OUTPUTS_DIR = BASE_DIR / "outputs"
MANIFEST_PATH = BASE_DIR / "clips_manifest.json"
LATENCY_MD = BASE_DIR / "latency.md"

STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")
LLM_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

EN_VOICE = "en-IN-NeerjaNeural"
TA_VOICE = "ta-IN-PallaviNeural"

TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")
CODE_TOKEN_RE = re.compile(r"\b[A-Z]{2,}-\w+(?:-\w+)*\b")

MEDIVOICE_SYSTEM_PROMPT = """You are MediVoice, a concise spoken hospital phone assistant for CareVoice Hospitals.

Verified hospital facts:
- OPD hours: Monday to Saturday 8:00 AM to 8:00 PM. Sunday OPD: 9:00 AM to 1:00 PM (General Medicine only).
- Cancellation fee: More than 4 hours early is free. 1 to 4 hours before slot is Rs. 150. Under 1 hour or no-show forfeits the fee.
- Equipment SOP: ZOLL-R3 defibrillator ERR-BAT-09 requires swapping to backup battery and has a 2-hour resolution SLA. BBR-400 blood bank fridge above 8C requires transfer to BBR-401 within 10 minutes.

Voice & slot-filling rules:
1. Reply in 1 to 2 short spoken sentences (aim for under 30 words) so TTS stays fast and natural.
2. Output plain spoken text only — NO markdown, NO bullet lists, NO asterisks, NO brackets.
3. For appointment bookings, check the required slots (department, date, preferred time). If any slot is missing, ask one short follow-up question for the missing slot(s) instead of pretending it is booked.
4. Reply in English for English input; reply in clear simple English or brief Tamil+English for Tamil/code-mixed input (no long translations)."""


@dataclass
class ClipRunResult:
    clip_id: str
    file: str
    language_type: str
    expected_transcript: str
    actual_transcript: str
    detected_language: str
    llm_reply: str
    tts_voice: str
    tts_output_file: str
    stt_ms: float
    llm_ms: float
    tts_ms: float
    total_ms: float
    wer: float | None
    error_note: str


def normalize_for_wer(text: str) -> list[str]:
    """Preserve ASCII letters/digits/hyphens and Tamil Unicode code points (incl. vowel signs)."""
    cleaned = re.sub(r"[^a-zA-Z0-9\u0B80-\u0BFF\s-]", " ", text.lower())
    return [tok for tok in cleaned.split() if tok]


def compute_wer(reference: str, hypothesis: str) -> float:
    """Word Error Rate via standard Levenshtein distance (0.0 = exact match)."""
    ref = normalize_for_wer(reference)
    hyp = normalize_for_wer(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0

    dp = list(range(len(hyp) + 1))
    for i, r_tok in enumerate(ref, 1):
        prev = dp[0]
        dp[0] = i
        for j, h_tok in enumerate(hyp, 1):
            cur = dp[j]
            cost = 0 if r_tok == h_tok else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return round(dp[-1] / len(ref), 3)


def analyze_transcript_errors(expected: str, actual: str, lang_type: str, wer: float | None) -> str:
    if not expected:
        return "Custom clip (no reference transcript)."

    notes: list[str] = []
    if wer is not None and wer == 0.0:
        return "Exact match."
    if lang_type == "mixed":
        notes.append("Code-mixed Tamil/English drift")
    elif lang_type == "ta" and not TAMIL_CHAR_RE.search(actual):
        notes.append("Tamil output transliterated/translated into Latin script")

    for code in CODE_TOKEN_RE.findall(expected):
        if code.lower() not in actual.lower():
            notes.append(f"Missed/mangled code '{code}'")

    if wer is not None and wer >= 0.5:
        notes.append("High WER — consider language hint or Indian-speech STT (e.g., Sarvam AI)")
    elif not notes:
        notes.append("Minor punctuation/wording difference")
    return "; ".join(notes)


def transcribe_audio(
    client: Groq, audio_path: Path, language_hint: str | None = None
) -> tuple[str, str, float]:
    """Step 1: STT via Groq Whisper, returning (transcript, detected_language, stt_ms)."""
    audio_bytes = audio_path.read_bytes()
    kwargs: dict[str, Any] = {
        "file": (audio_path.name, audio_bytes),
        "model": STT_MODEL,
        "temperature": 0.0,
        "response_format": "verbose_json",
    }
    if language_hint:
        kwargs["language"] = language_hint

    t0 = time.perf_counter()
    resp = client.audio.transcriptions.create(**kwargs)
    stt_ms = (time.perf_counter() - t0) * 1000.0

    text = str(getattr(resp, "text", "")).strip()
    detected = str(getattr(resp, "language", language_hint or "auto"))
    return text, detected, round(stt_ms, 1)


def generate_spoken_reply(client: Groq, transcript: str) -> tuple[str, float]:
    """Step 2: Short spoken LLM response (with DPDP PII masking + slot filling)."""
    masked_text = mask_pii(transcript).masked_text
    kwargs: dict[str, Any] = {
        "model": LLM_MODEL,
        "temperature": 0.0,
        "max_tokens": 400,  # Leave room for reasoning tokens on gpt-oss models; prompt enforces <=30 words
        "messages": [
            {"role": "system", "content": MEDIVOICE_SYSTEM_PROMPT},
            {"role": "user", "content": masked_text},
        ],
    }
    if "gpt-oss" in LLM_MODEL.lower():
        kwargs["reasoning_effort"] = "low"

    t0 = time.perf_counter()
    completion = client.chat.completions.create(**kwargs)
    llm_ms = (time.perf_counter() - t0) * 1000.0
    reply = (completion.choices[0].message.content or "").strip()
    # Strip stray markdown symbols so TTS doesn't read "asterisk"
    reply = re.sub(r"[*_`#]+", "", reply).strip()
    if not reply:
        reply = "Sorry, I could not catch that clearly. Could you please repeat?"
    return reply, round(llm_ms, 1)


async def synthesize_speech(text: str, out_path: Path) -> tuple[str, float]:
    """Step 3: TTS via edge-tts, picking Tamil voice if reply includes Tamil script."""
    voice = TA_VOICE if TAMIL_CHAR_RE.search(text) else EN_VOICE
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    for attempt in range(2):
        try:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(out_path))
            break
        except Exception:
            if attempt == 1:
                raise
            await asyncio.sleep(0.5)
    tts_ms = (time.perf_counter() - t0) * 1000.0
    return voice, round(tts_ms, 1)


async def run_single_clip(
    client: Groq,
    clip_path: Path,
    clip_id: str,
    lang_type: str = "custom",
    expected: str = "",
    language_hint: str | None = None,
    stt_only: bool = False,
    play: bool = False,
) -> ClipRunResult:
    actual, detected_lang, stt_ms = transcribe_audio(client, clip_path, language_hint=language_hint)
    print(f"  [STT] {stt_ms:7.1f} ms | lang={detected_lang} | \"{actual}\"")

    if stt_only:
        return ClipRunResult(
            clip_id=clip_id,
            file=clip_path.name,
            language_type=lang_type,
            expected_transcript=expected,
            actual_transcript=actual,
            detected_language=detected_lang,
            llm_reply="",
            tts_voice="",
            tts_output_file="",
            stt_ms=stt_ms,
            llm_ms=0.0,
            tts_ms=0.0,
            total_ms=stt_ms,
            wer=compute_wer(expected, actual) if expected else None,
            error_note="",
        )

    reply, llm_ms = generate_spoken_reply(client, actual)
    print(f"  [LLM] {llm_ms:7.1f} ms | \"{reply}\"")

    out_mp3 = OUTPUTS_DIR / f"{clip_path.stem}_reply.mp3"
    voice, tts_ms = await synthesize_speech(reply, out_mp3)
    total_ms = round(stt_ms + llm_ms + tts_ms, 1)
    print(f"  [TTS] {tts_ms:7.1f} ms | voice={voice} -> {out_mp3.name} | TOTAL={total_ms:.1f} ms")

    if play and sys.platform == "win32":
        os.startfile(str(out_mp3))  # type: ignore[attr-defined]

    wer = compute_wer(expected, actual) if expected else None
    note = analyze_transcript_errors(expected, actual, lang_type, wer)
    return ClipRunResult(
        clip_id=clip_id,
        file=clip_path.name,
        language_type=lang_type,
        expected_transcript=expected,
        actual_transcript=actual,
        detected_language=detected_lang,
        llm_reply=reply,
        tts_voice=voice,
        tts_output_file=out_mp3.name,
        stt_ms=stt_ms,
        llm_ms=llm_ms,
        tts_ms=tts_ms,
        total_ms=total_ms,
        wer=wer,
        error_note=note,
    )


def dominant_stage(r: ClipRunResult) -> str:
    pairs = [("STT", r.stt_ms), ("LLM", r.llm_ms), ("TTS", r.tts_ms)]
    return max(pairs, key=lambda p: p[1])[0]


def _format_md_table(headers: list[str], alignments: list[str], rows: list[list[str]]) -> list[str]:
    """Render a cleanly padded Markdown table with vertical pipe alignment."""
    safe_rows = [[c.replace("|", "/") for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in safe_rows), 3) for i, h in enumerate(headers)]

    def pad(text: str, width: int, align: str) -> str:
        if align == "right":
            return text.rjust(width)
        if align == "center":
            return text.center(width)
        return text.ljust(width)

    def sep_cell(width: int, align: str) -> str:
        if align == "right":
            return "-" * (width - 1) + ":"
        if align == "center":
            return ":" + "-" * (width - 2) + ":"
        return ":" + "-" * (width - 1)

    header_line = "| " + " | ".join(pad(h, widths[i], alignments[i]) for i, h in enumerate(headers)) + " |"
    sep_line = "| " + " | ".join(sep_cell(widths[i], alignments[i]) for i in range(len(headers))) + " |"
    body_lines = [
        "| " + " | ".join(pad(r[i], widths[i], alignments[i]) for i in range(len(headers))) + " |"
        for r in safe_rows
    ]
    return [header_line, sep_line, *body_lines]


def write_latency_report(results: list[ClipRunResult], used_hints: bool) -> None:
    med_stt = statistics.median(r.stt_ms for r in results)
    med_llm = statistics.median(r.llm_ms for r in results)
    med_tts = statistics.median(r.tts_ms for r in results)
    med_total = statistics.median(r.total_ms for r in results)
    stage_sum = max(med_stt + med_llm + med_tts, 1.0)

    per_clip_table = _format_md_table(
        headers=["Clip", "Type", "Detected Lang", "STT (ms)", "LLM (ms)", "TTS (ms)", "Total (ms)", "Dominant", "WER"],
        alignments=["left", "center", "center", "right", "right", "right", "right", "center", "right"],
        rows=[
            [
                f"`{r.file}`",
                r.language_type,
                f"`{r.detected_language}`",
                f"{r.stt_ms:.1f}",
                f"{r.llm_ms:.1f}",
                f"{r.tts_ms:.1f}",
                f"**{r.total_ms:.1f}**",
                dominant_stage(r),
                f"{r.wer:.2f}" if r.wer is not None else "n/a",
            ]
            for r in results
        ],
    )

    budget_table = _format_md_table(
        headers=["Stage", "Median (ms)", "Median (s)", "Share of Turn"],
        alignments=["left", "right", "right", "right"],
        rows=[
            ["**STT**", f"{med_stt:.1f}", f"{med_stt / 1000:.2f}", f"{med_stt / stage_sum * 100:.1f}%"],
            ["**LLM**", f"{med_llm:.1f}", f"{med_llm / 1000:.2f}", f"{med_llm / stage_sum * 100:.1f}%"],
            ["**TTS**", f"{med_tts:.1f}", f"{med_tts / 1000:.2f}", f"{med_tts / stage_sum * 100:.1f}%"],
            ["**Total (end-to-end)**", f"**{med_total:.1f}**", f"**{med_total / 1000:.2f}**", "100.0%"],
        ],
    )

    lines = [
        "# Day 21 - MediVoice Voice Pipeline Latency & Error Report",
        "",
        f"- **STT:** Groq `{STT_MODEL}` (`language_hints={'on' if used_hints else 'auto-detect'}`)",
        f"- **LLM:** Groq `{LLM_MODEL}` (`max_tokens=400`, `reasoning_effort=low`, short spoken reply + slot filling + DPDP PII masking)",
        f"- **TTS:** `edge-tts` (`{EN_VOICE}` / `{TA_VOICE}`)",
        f"- **Clips Tested:** {len(results)} (English, Tamil, and Tamil-English code-mixed)",
        "",
        "## Per-Clip Latency Table",
        "",
        *per_clip_table,
        "",
        "## Median Latency Budget Breakdown",
        "",
        *budget_table,
        "",
        "## Tamil & Code-Mixed Transcript Error Notes",
        "",
    ]

    for r in results:
        lines.append(f"### `{r.clip_id}` ({r.language_type})")
        if r.expected_transcript:
            lines.append(f"- **Expected:** {r.expected_transcript}")
        lines.append(f"- **STT Got:** {r.actual_transcript}")
        lines.append(f"- **MediVoice Reply:** {r.llm_reply}")
        lines.append(f"- **Output Audio:** `day21_voice/outputs/{r.tts_output_file}` (`{r.tts_voice}`)")
        lines.append(f"- **Error Note:** {r.error_note}")
        lines.append("")

    LATENCY_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSaved latency table & error notes to {LATENCY_MD}")
    print(
        f"Median turn latency: {med_total / 1000:.2f}s "
        f"(STT {med_stt:.0f}ms | LLM {med_llm:.0f}ms | TTS {med_tts:.0f}ms)"
    )


async def async_main() -> None:
    parser = argparse.ArgumentParser(description="MediVoice STT -> LLM -> TTS loop with per-stage timing")
    parser.add_argument("--clip", help="Run on a single audio file (e.g., day21_voice/clips/01_en_opd_hours.mp3)")
    parser.add_argument("--stt-only", action="store_true", help="Step 1 check: transcribe only, skip LLM & TTS")
    parser.add_argument("--lang", default=None, help="Optional ISO language hint for --clip (e.g., en or ta)")
    parser.add_argument("--use-hints", action="store_true", help="Pass language_hint from manifest during 5-clip run")
    parser.add_argument("--play", action="store_true", help="Open generated reply audio with default player on Windows")
    args = parser.parse_args()

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        sys.exit("Error: GROQ_API_KEY is missing from your .env file.")
    client = Groq(api_key=api_key)

    if args.clip:
        clip_path = Path(args.clip)
        if not clip_path.exists():
            sys.exit(f"Audio file not found: {clip_path}")
        print(f"=== Running single clip: {clip_path.name} ===")
        await run_single_clip(
            client=client,
            clip_path=clip_path,
            clip_id=clip_path.stem,
            language_hint=args.lang,
            stt_only=args.stt_only,
            play=args.play,
        )
        return

    if not MANIFEST_PATH.exists():
        sys.exit(
            "Error: clips_manifest.json not found. Run `uv run python -m day21_voice.generate_clips` first."
        )

    specs = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    results: list[ClipRunResult] = []

    print(f"=== Running {len(specs)}-Clip MediVoice Benchmark (hints={'on' if args.use_hints else 'auto'}) ===")
    for spec in specs:
        clip_path = CLIPS_DIR / spec["file"]
        print(f"\n[{spec['clip_id']}] ({spec['language_type']})")
        hint = spec.get("language_hint") if args.use_hints else None
        res = await run_single_clip(
            client=client,
            clip_path=clip_path,
            clip_id=spec["clip_id"],
            lang_type=spec["language_type"],
            expected=spec.get("expected_transcript", ""),
            language_hint=hint,
        )
        results.append(res)
        await asyncio.sleep(0.5)

    write_latency_report(results, used_hints=args.use_hints)


if __name__ == "__main__":
    asyncio.run(async_main())

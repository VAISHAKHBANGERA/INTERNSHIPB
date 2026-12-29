import asyncio
import json
from pathlib import Path

import edge_tts

BASE_DIR = Path(__file__).parent
CLIPS_DIR = BASE_DIR / "clips"
MANIFEST_PATH = BASE_DIR / "clips_manifest.json"

CLIP_SPECS = [
    {
        "clip_id": "01_en_opd_hours",
        "file": "01_en_opd_hours.mp3",
        "language_type": "en",
        "language_hint": "en",
        "voice": "en-IN-NeerjaNeural",
        "expected_transcript": "What are the Sunday OPD timings and which department is open?",
        "notes": "Clean Indian English baseline query.",
    },
    {
        "clip_id": "02_en_slot_missing",
        "file": "02_en_slot_missing.mp3",
        "language_type": "en",
        "language_hint": "en",
        "voice": "en-IN-PrabhatNeural",
        "expected_transcript": "I want to book a doctor appointment for cardiology.",
        "notes": "Slot-filling test: department provided, date and time missing.",
    },
    {
        "clip_id": "03_ta_cancel_fee",
        "file": "03_ta_cancel_fee.mp3",
        "language_type": "ta",
        "language_hint": "ta",
        "voice": "ta-IN-PallaviNeural",
        "expected_transcript": "இரண்டு மணி நேரத்திற்கு முன் அப்பாயின்ட்மென்ட் ரத்து செய்தால் கட்டணம் எவ்வளவு?",
        "notes": "Pure Tamil policy question (2-hour cancellation fee = Rs. 150).",
    },
    {
        "clip_id": "04_mixed_ta_en_booking",
        "file": "04_mixed_ta_en_booking.mp3",
        "language_type": "mixed",
        "language_hint": "ta",
        "voice": "ta-IN-ValluvarNeural",
        "expected_transcript": "எனக்கு General Medicine-ல நாளைக்கு morning appointment book பண்ணனும்.",
        "notes": "Code-mixed Tamil + English booking query (missing time slot).",
    },
    {
        "clip_id": "05_mixed_ta_en_code",
        "file": "05_mixed_ta_en_code.mp3",
        "language_type": "mixed",
        "language_hint": "ta",
        "voice": "ta-IN-PallaviNeural",
        "expected_transcript": "ZOLL-R3 defibrillator-ல ERR-BAT-09 error காட்டுது, resolution SLA எவ்வளவு நேரம்?",
        "notes": "Hard code-mixed clip with hyphenated biomedical device & error codes.",
    },
]


async def synthesize_all() -> None:
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    for spec in CLIP_SPECS:
        out_path = CLIPS_DIR / spec["file"]
        print(f"Generating {out_path.name} ({spec['voice']})...")
        communicate = edge_tts.Communicate(spec["expected_transcript"], spec["voice"])
        await communicate.save(str(out_path))
        await asyncio.sleep(0.4)

    MANIFEST_PATH.write_text(json.dumps(CLIP_SPECS, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved {len(CLIP_SPECS)} test clips to {CLIPS_DIR}")
    print(f"Saved manifest to {MANIFEST_PATH}")


def main() -> None:
    try:
        asyncio.run(synthesize_all())
    except Exception as exc:
        raise SystemExit(
            f"Clip generation failed ({exc}). Check internet access for edge-tts "
            "or place your own .mp3/.wav/.m4a recordings in day21_voice/clips/."
        ) from exc


if __name__ == "__main__":
    main()

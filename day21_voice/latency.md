# Day 21 - MediVoice Voice Pipeline Latency & Error Report

- **STT:** Groq `whisper-large-v3-turbo` (`language_hints=auto-detect`)
- **LLM:** Groq `openai/gpt-oss-120b` (`max_tokens=400`, `reasoning_effort=low`, short spoken reply + slot filling + DPDP PII masking)
- **TTS:** `edge-tts` (`en-IN-NeerjaNeural` / `ta-IN-PallaviNeural`)
- **Clips Tested:** 5 (English, Tamil, and Tamil-English code-mixed)

## Per-Clip Latency Table

| Clip                         |  Type | Detected Lang | STT (ms) | LLM (ms) | TTS (ms) | Total (ms) | Dominant |  WER |
| :--------------------------- | :---: | :-----------: | -------: | -------: | -------: | ---------: | :------: | ---: |
| `01_en_opd_hours.mp3`        |   en  |   `English`   |    581.0 |    280.2 |   1062.3 | **1923.5** |   TTS    | 0.00 |
| `02_en_slot_missing.mp3`     |   en  |   `English`   |    224.7 |    266.6 |   1433.4 | **1924.7** |   TTS    | 0.00 |
| `03_ta_cancel_fee.mp3`       |   ta  |    `Tamil`    |    240.9 |    532.4 |   2593.6 | **3366.9** |   TTS    | 0.56 |
| `04_mixed_ta_en_booking.mp3` | mixed |    `Tamil`    |    225.9 |    419.2 |   2072.3 | **2717.4** |   TTS    | 0.38 |
| `05_mixed_ta_en_code.mp3`    | mixed |    `Tamil`    |    371.0 |    460.2 |   1732.9 | **2564.1** |   TTS    | 1.22 |

## Median Latency Budget Breakdown

| Stage                  | Median (ms) | Median (s) | Share of Turn |
| :--------------------- | ----------: | ---------: | ------------: |
| **STT**                |       240.9 |       0.24 |         10.1% |
| **LLM**                |       419.2 |       0.42 |         17.5% |
| **TTS**                |      1732.9 |       1.73 |         72.4% |
| **Total (end-to-end)** |  **2564.1** |   **2.56** |        100.0% |

## Tamil & Code-Mixed Transcript Error Notes

### `01_en_opd_hours` (en)
- **Expected:** What are the Sunday OPD timings and which department is open?
- **STT Got:** What are the Sunday OPD timings and which department is open?
- **MediVoice Reply:** Sunday OPD runs from 9 AM to 1 PM, and only General Medicine is open.
- **Output Audio:** `day21_voice/outputs/01_en_opd_hours_reply.mp3` (`en-IN-NeerjaNeural`)
- **Error Note:** Exact match.

### `02_en_slot_missing` (en)
- **Expected:** I want to book a doctor appointment for cardiology.
- **STT Got:** I want to book a doctor appointment for cardiology.
- **MediVoice Reply:** Sure, which date and preferred time would you like for the cardiology appointment?
- **Output Audio:** `day21_voice/outputs/02_en_slot_missing_reply.mp3` (`en-IN-NeerjaNeural`)
- **Error Note:** Exact match.

### `03_ta_cancel_fee` (ta)
- **Expected:** இரண்டு மணி நேரத்திற்கு முன் அப்பாயின்ட்மென்ட் ரத்து செய்தால் கட்டணம் எவ்வளவு?
- **STT Got:** இருந்து மனி நெருத்துக்கும் ஒன் அப்பாயின்ட்மென்ட் ரத்து செய்தால் கட்டனம் எவ்வளவு?
- **MediVoice Reply:** If you cancel more than 4 hours before the slot it’s free; 1‑4 hours prior costs Rs 150; under 1 hour or no‑show you lose the fee.
- **Output Audio:** `day21_voice/outputs/03_ta_cancel_fee_reply.mp3` (`en-IN-NeerjaNeural`)
- **Error Note:** High WER — consider language hint or Indian-speech STT (e.g., Sarvam AI)

### `04_mixed_ta_en_booking` (mixed)
- **Expected:** எனக்கு General Medicine-ல நாளைக்கு morning appointment book பண்ணனும்.
- **STT Got:** எனக்கு ஜெனிரல்ல நாளைக்கு morning appointment book பண்ணனம்
- **MediVoice Reply:** Which department would you like the morning appointment for tomorrow?
- **Output Audio:** `day21_voice/outputs/04_mixed_ta_en_booking_reply.mp3` (`en-IN-NeerjaNeural`)
- **Error Note:** Code-mixed Tamil/English drift

### `05_mixed_ta_en_code` (mixed)
- **Expected:** ZOLL-R3 defibrillator-ல ERR-BAT-09 error காட்டுது, resolution SLA எவ்வளவு நேரம்?
- **STT Got:** ஜேடோ ஏலேலார் மூன்றுல்ல ஏயார் ஏடி பூற்றிய மன்பது ஏறர் காட்தது ரெஜிலியுஸ் ஏல்லை எவ்வளவு நேரம்
- **MediVoice Reply:** மன்னிக்கவும், உங்கள் கேள்வியை தெளிவாக சொல்ல முடியுமா? Please clarify what you need.
- **Output Audio:** `day21_voice/outputs/05_mixed_ta_en_code_reply.mp3` (`ta-IN-PallaviNeural`)
- **Error Note:** Code-mixed Tamil/English drift; Missed/mangled code 'ZOLL-R3'; Missed/mangled code 'ERR-BAT-09'; High WER — consider language hint or Indian-speech STT (e.g., Sarvam AI)

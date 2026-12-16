"""Run synthetic Sarvam TTS -> STT round-trip on the 15 Hinglish test sentences.

Note: This evaluates synthetic TTS->STT round-trip consistency only, NOT real human speech accuracy.
Requires SARVAM_API_KEY in environment / .env. Never prints or logs API keys.
"""

import asyncio
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings, has_sarvam_api_key
from app.speech import synthesize_with_sarvam, transcribe_with_sarvam


async def run_synthetic_eval() -> None:
    if not has_sarvam_api_key():
        print("SARVAM_API_KEY is not configured. Skipping synthetic TTS->STT round-trip.")
        return

    base = get_settings()
    # Force provider='sarvam' for the evaluation script regardless of SPEECH_PROVIDER default.
    settings = type(base)(
        gemini_api_key=base.gemini_api_key,
        gemini_model=base.gemini_model,
        gemini_timeout_seconds=base.gemini_timeout_seconds,
        system_prompt_path=base.system_prompt_path,
        db_path=base.db_path,
        sarvam_api_key=base.sarvam_api_key,
        speech_provider="sarvam",
        sarvam_stt_model=base.sarvam_stt_model,
        sarvam_tts_model=base.sarvam_tts_model,
        sarvam_timeout_seconds=base.sarvam_timeout_seconds,
        sarvam_max_audio_seconds=base.sarvam_max_audio_seconds,
    )

    cases = json.loads((PROJECT_ROOT / "tests" / "hinglish_stt_cases.json").read_text(encoding="utf-8"))
    print("SYNTHETIC ROUND-TRIP TEST (Sarvam TTS -> Sarvam STT; NOT human speech accuracy)\n")

    mismatches = 0
    for case in cases:
        mp3_bytes = await synthesize_with_sarvam(case["text"], case["language_code"], settings)
        stt_res = await transcribe_with_sarvam(
            mp3_bytes,
            f"{case['id']}.mp3",
            "audio/mpeg",
            case["language_code"],
            settings,
        )
        raw_transcript = stt_res.transcript or ""
        matched = raw_transcript.strip().lower() == case["text"].strip().lower()
        if not matched:
            mismatches += 1
        print(f"[{case['id']}] match={matched}")
        print(f"  expected: {case['text']}")
        print(f"  raw_stt : {raw_transcript}\n")

    print(f"Completed {len(cases)} synthetic cases. Mismatches: {mismatches}")


if __name__ == "__main__":
    asyncio.run(run_synthetic_eval())

# SiteSaathi

Voice-first Daily Progress Report (DPR) assistant for construction site supervisors (Hindi, English, and Hinglish).

> Status: **Stage 4** (Sarvam AI `saaras:v4` STT & `bulbul:v4-flash` TTS behind `SPEECH_PROVIDER` switch with automatic browser Web Speech fallback).

## Stack
- Python 3.11+ / FastAPI / Uvicorn
- SQLite (`sqlite3`)
- Gemini API (`gemini-3.1-flash-lite` via `google-genai`)
- Sarvam AI REST API (`httpx.AsyncClient`: `saaras:v4` STT in `codemix` mode, `bulbul:v4-flash` MP3 TTS) with browser Web Speech API fallback
- Plain HTML, CSS, JavaScript (`static/`)
- `reportlab` (PDF export, Stage 5)
- `pytest`

## Run locally
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and configure `GEMINI_API_KEY` (plus `SARVAM_API_KEY` and `SPEECH_PROVIDER=sarvam` when enabling Sarvam speech). By default `SPEECH_PROVIDER=browser`.

Then visit `http://127.0.0.1:8000/`.

## Run tests
```bash
pytest -q
```

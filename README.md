# SiteSaathi

Voice-first Daily Progress Report (DPR) assistant for construction site supervisors (Hindi, English, and Hinglish).

> Status: **Stage 5** (Saved DPR list & detail pages, ReportLab Platypus PDF export with Unicode/Devanagari font support, and WhatsApp plain-text copy).

## Stack
- Python 3.11+ / FastAPI / Uvicorn
- SQLite (`sqlite3`)
- Gemini API (`gemini-3.1-flash-lite` via `google-genai`)
- Sarvam AI REST API (`httpx.AsyncClient`: `saaras:v4` STT in `codemix` mode, `bulbul:v4-flash` MP3 TTS) with browser Web Speech API fallback
- Plain HTML, CSS, JavaScript (`static/`)
- `reportlab` (PDF export) & `pypdf` (PDF verification tests)
- `pytest`

## Run locally
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and configure `GEMINI_API_KEY` (plus `SARVAM_API_KEY` and `SPEECH_PROVIDER=sarvam` when enabling Sarvam speech). By default `SPEECH_PROVIDER=browser`.

- Voice assistant UI: `http://127.0.0.1:8000/`
- Saved reports list: `http://127.0.0.1:8000/reports`

## Run tests
```bash
pytest -q
```

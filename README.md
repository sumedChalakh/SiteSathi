# SiteSaathi

Voice-first Daily Progress Report (DPR) assistant for construction site supervisors (Hindi, English, and Hinglish).

> Status: **Stage 7** (Render Free Web Service configuration, OFL Noto font setup for Linux PDF export, idempotent demo seeding, and `smoke_test.py`).
> Live Deployment URL: *[Pending Render deploy — push `main` to GitHub, deploy via `render.yaml` or Render Dashboard, then record live URL here]*

## Stack
- Python 3.11 (`.python-version`) / FastAPI / Uvicorn (`--workers 1`)
- SQLite (`sqlite3`)
- Gemini API (`gemini-3.1-flash-lite` via `google-genai`)
- Sarvam AI REST API (`httpx.AsyncClient`: `saaras:v4` STT in `codemix` mode, `bulbul:v4-flash` MP3 TTS) with automatic browser Web Speech API fallback (`SPEECH_PROVIDER=sarvam` when `SARVAM_API_KEY` is configured)
- Plain HTML, CSS, JavaScript (`static/`)
- `reportlab` (PDF export with SIL OFL Noto Sans + Noto Sans Devanagari fonts) & `pypdf` (PDF tests)
- `pytest`

## Run locally
```bash
pip install -r requirements.txt
python scripts/fetch_pdf_font.py
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and configure your keys locally (`.env` is git-ignored; local `.env` and Render Dashboard environment variables are configured independently):
- `GEMINI_API_KEY` and `GEMINI_MODEL=gemini-3.1-flash-lite`
- `SPEECH_PROVIDER=sarvam` and `SARVAM_API_KEY` (if `SARVAM_API_KEY` is missing, SiteSaathi automatically falls back to browser speech)
- `SARVAM_STT_MODEL=saaras:v4`, `SARVAM_TTS_MODEL=bulbul:v4-flash`, `SARVAM_TIMEOUT_SECONDS=15`

- Voice assistant UI: `http://127.0.0.1:8000/`
- Saved reports list: `http://127.0.0.1:8000/reports`

## Deploy on Render (Free Web Service)
1. Push this repository to GitHub (`git push -u origin main`).
2. In Render Dashboard, create a **New Web Service** (or **Blueprint** using [render.yaml](render.yaml)) connected to your GitHub repo:
   - **Runtime**: Python `3.11` (from `.python-version`)
   - **Plan**: Free
   - **Build Command**: `pip install -r requirements.txt && python scripts/fetch_pdf_font.py`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
   - **Health Check Path**: `/health`
3. Set Environment Variables independently in Render Dashboard (never commit secrets):
   - `GEMINI_API_KEY` = *(your secret Gemini key)*
   - `GEMINI_MODEL` = `gemini-3.1-flash-lite`
   - `SPEECH_PROVIDER` = `sarvam` *(falls back automatically to browser speech if `SARVAM_API_KEY` is unset)*
   - `SARVAM_API_KEY` = *(your secret Sarvam key)*
   - `SARVAM_STT_MODEL` = `saaras:v4`
   - `SARVAM_TTS_MODEL` = `bulbul:v4-flash`
   - `SARVAM_TIMEOUT_SECONDS` = `15.0`
   - `DB_PATH` = `/tmp/sitesaathi.db`
   - `SEED_DEMO_ON_EMPTY` = `true` *(seeds one clearly labeled `[DEMO]` sample report on empty cold start)*
   - `PDF_FONT_PATH` = `.fonts/NotoSans-Regular.ttf`
4. Verify Sarvam activation by opening `GET /api/speech/config` (`{"speech_provider": "sarvam", "sarvam_available": true, "max_audio_seconds": 28}`) and checking the header shows `Speech: sarvam`.
4. Once live (HTTPS is provided automatically by Render, which is required for mobile microphone access), run the smoke test from your machine:
   ```bash
   python smoke_test.py https://your-service.onrender.com
   ```

## Seed demo data manually (optional)
```bash
python -m app.seed
```
This inserts one idempotent `[DEMO - Illustrative Sample]` report only if the `reports` table is empty.

## Run tests
```bash
pytest -q
```

## Known Limitations (Render Free Tier)
- **Cold starts**: Render Free spins down after inactivity; the first request after idle takes ~30–60s to wake up. Wake the service a couple minutes before any live demo.
- **Ephemeral SQLite filesystem**: `/tmp/sitesaathi.db` is wiped on redeploy, restart, or spin-down. (`SEED_DEMO_ON_EMPTY=true` ensures `/reports` still shows one clearly labeled `[DEMO]` sample after a wipe.)
- **Single Uvicorn worker (`--workers 1`)**: Intentional so the in-memory `client_turn_id` duplicate-chat cache and per-session locks stay process-consistent.
- **Browser speech fallback**: `SPEECH_PROVIDER=browser` relies on the user's browser `SpeechRecognition` / `SpeechSynthesis` and requires HTTPS on mobile browsers.

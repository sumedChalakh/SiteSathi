# Build Log

One entry per work session, newest last.

Format:
```text
## YYYY-MM-DD HH:MM | Stage N | X min
Goal: ...
Done: ...
Decisions: ...
Broke: ...
Next: ...
```

## 2026-12-17 01:35 | Stage 0 | 12 min
Goal: repository scaffold, documentation templates, and `/health` endpoint
Done: created folder tree (`app/`, `static/`, `tests/`, `docs/`), `AGENTS.md`, `README.md`, `.env.example`, `.gitignore`, `requirements.txt`, `pytest.ini`, `GET /health` returning `{"status": "ok"}`, verified with `pytest -q` (1 passed) and live `uvicorn` request
Decisions: added `pytest.ini` (`pythonpath = .`) so `pytest -q` resolves `app`; ignored `*.docx` and `.env` in `.gitignore`
Broke: see FAILURES F1, F2
Next: Stage 1 (text-only agent core)

## 2026-12-17 01:44 | Stage 1 | 15 min
Goal: text-only agent core (schemas, runtime prompt, Gemini JSON mode, state machine, CLI, mocked unit tests T1-T8)
Done: implemented `app/config.py`, `app/schemas.py`, `app/state.py`, `app/agent.py`, `app/cli.py`, updated `docs/prompts/system_prompt.md`, installed `google-genai`, added `tests/test_state.py` and `tests/test_agent_cases.py` (18 passed in `pytest -q`), verified `python -m app.cli` fallback & `/confirm` conflict guard
Decisions: D6 (`google-genai` + `python-dotenv`, `gemini-3.8-flash` default), D7 (`FieldStatus` enums for manpower/materials), D8 (separate `ExtractedReport` vs `DailyReport`)
Broke: see FAILURES F3 (real-model manual test not run because `GEMINI_API_KEY` is not set)
Next: Stage 2 (API and SQLite persistence) upon approval

## 2026-12-17 01:51 | Stage 2 | 15 min
Goal: FastAPI endpoints (`POST /api/session`, `/api/chat`, `/api/confirm`, `GET /api/reports`, `/api/reports/{id}`, `/api/reports/{id}/pdf`, `/health`) and SQLite persistence (`sessions`, `turns`, `reports`)
Done: added `db_path` config, API Pydantic schemas with backend `VERIFICATION_NOTE`, separated `validate_can_confirm`/`build_saved_report` in `app/state.py`, built `app/db.py` with `BEGIN IMMEDIATE` transactions and idempotent `confirm_and_save_report`, built `create_app` factory and all routes in `app/main.py`, added `tests/test_api.py` (23 passed in `pytest -q`), and proved report persistence across live `uvicorn` stop/restart using a temp `DB_PATH`
Decisions: D9 (`create_app` factory), D10 (`BEGIN IMMEDIATE` + `UNIQUE(session_id)`), D11 (`501` PDF stub until Stage 5)
Broke: see FAILURES F4 (`executescript` implicit commit inside `BEGIN IMMEDIATE` fixed)
Next: Stage 3 (frontend with browser speech) upon approval

## 2026-12-17 02:02 | Stage 3 | 15 min
Goal: single-page frontend in `static/` (`index.html`, `style.css`, `app.js`) with tap-to-talk Web Speech, text fallback, review card (`Not stated` / `None reported`), `Confirm`/`Correct` gating, and safe network retry
Done: wired `/static` mount, `GET /`, and `GET /api/session/{session_id}` in `app/main.py`; built `static/index.html`, `static/style.css`, and `static/app.js`; added static/session route tests in `tests/test_api.py` (24 passed in `pytest -q`)
Decisions: tap-to-start/tap-to-stop with `interimResults` preview; `GET /api/session/{session_id}` turn-count check before replaying failed `POST /api/chat`
Broke: see FAILURES F5 (automated Chrome DevTools MCP inspection could not connect; live browser & physical mic/phone checks remain manual)
Next: Stage 4 (Sarvam speech integration) upon approval

## 2026-12-17 02:23 | Stage 1-3 Diagnosis | 15 min
Goal: diagnose Gemini fallback and `Voice error (network)` during Stage 3 manual testing without touching `.env` or starting Stage 4
Done: confirmed `GEMINI_API_KEY` loads cleanly; identified `.env` `GEMINI_MODEL=your_configured_supported_model` (`404 NOT_FOUND`) and `gemini-3.8-flash` upstream `503`/`504` instability; verified `gemini-3.1-flash-lite` completes the 3-turn DPR flow in `2.35s`/turn via `POST /api/chat`; improved `agent.py` error category logging, raised default timeout to `25.0s`, and clarified `SpeechRecognition` `network` error banner in `static/app.js`
Decisions: kept `DEFAULT_GEMINI_MODEL` unchanged pending user approval after reporting findings
Broke: see FAILURES F6, F7, F8
Next: await user decision on `GEMINI_MODEL` / `.env` and approval for any follow-up fix or Stage 4

## 2026-12-17 02:29 | Stage 1-3 Revalidation (New Key) | 8 min
Goal: revalidate Gemini access and 3-turn `POST /api/chat` conversation with the newly generated `GEMINI_API_KEY` in `.env`
Done: confirmed `has_gemini_api_key() == True`; verified `gemini-3.1-flash-lite` (`2.46s`) and `gemini-3.8-flash` (`13.76s`) both respond on the new key; ran live 3-turn `POST /api/chat` + `POST /api/confirm` on `gemini-3.1-flash-lite` (`5.81s`, `2.44s`, `7.26s`, `0.02s` confirm, zero API errors, all fields extracted and preserved)
Decisions: noted `.env` still has `GEMINI_MODEL=your_configured_supported_model` (unmodified); kept Stage 4 paused
Broke: see FAILURES F6, F7, F9
Next: user updates `.env` `GEMINI_MODEL` and approves any prompt/readback polish or Stage 4

## 2026-12-17 02:35 | Stage 3 Gemini Hardening & F9 Fix | 12 min
Goal: benchmark `gemini-3.5-flash-lite` vs `gemini-3.1-flash-lite`, fix `F9` (one question per turn, deterministic backend readback, no optional questions in `confirming`), add regression tests, and verify live flow
Done: benchmarked 4-turn conversation (`3.5-flash-lite` 5.88s avg vs `3.1-flash-lite` 3.13s avg, both 4/4 valid); retained `gemini-3.1-flash-lite` as `DEFAULT_GEMINI_MODEL`; tightened `docs/prompts/system_prompt.md`; added `build_confirmation_readback` and `enforce_single_question` in `app/state.py`; added regression tests in `test_state.py`, `test_agent_cases.py`, `test_api.py` (27 passed in `pytest -q`); verified live 4-turn + confirm run on `gemini-3.1-flash-lite`
Decisions: D13 (`gemini-3.1-flash-lite` retained on latency), D14 (deterministic backend confirmation readback + single-question guard)
Broke: F7 and F9 fixed (`F6` remains open until user updates `GEMINI_MODEL` in `.env`)
Next: Stage 4 (Sarvam speech integration) upon approval

## 2026-12-17 02:47 | Stage 4 | 15 min
Goal: add Sarvam AI STT (`saaras:v4`, `codemix`, keyterms) and TTS (`bulbul:v4-flash`, MP3) behind `SPEECH_PROVIDER` with bounded retry and automatic browser fallback, `MediaRecorder` 28s cap, and 15-sentence Hinglish test set
Done: verified `docs.sarvam.ai` specs; updated `.env.example`, `requirements.txt`, `app/config.py`, `app/schemas.py`; implemented `app/speech.py` (`httpx.AsyncClient`) and `/api/speech/config`, `/api/stt`, `/api/tts` in `app/main.py`; updated `static/index.html` and `static/app.js` with 28s `MediaRecorder`, transcript review-before-send, and browser `SpeechRecognition`/`SpeechSynthesis` fallback; added `tests/hinglish_stt_cases.json`, `tests/test_speech.py`, and manual human-voice checklist in `docs/TEST_PLAN.md`
Decisions: D15 (`httpx.AsyncClient`), D16 (`saaras:v4` + `bulbul:v4-flash` + `browser` default), D17 (review transcript before sending to `/api/chat`)
Broke: see FAILURES F10 (live Sarvam synthetic round-trip pending `SARVAM_API_KEY` in `.env`)
Next: Stage 5 (report output: list, detail, PDF, WhatsApp text) upon approval

## 2026-12-17 02:53 | Stage 5 | 15 min
Goal: build DPR outputs — `/reports` list & `/reports/{id}` detail pages, ReportLab Platypus PDF export (`GET /api/reports/{id}/pdf`) with Devanagari support and per-page footer, and `format_whatsapp_text` + clipboard copy
Done: installed `reportlab`, implemented `app/pdf.py` (shared display rules, `format_whatsapp_text`, `render_report_pdf` with XML escaping, Unicode font resolution, and multi-page footer), wired `/reports`, `/reports/{id}`, and `/api/reports/{id}/pdf` in `app/main.py`, created `static/reports.html` and `static/reports.js` (safe DOM `.textContent`, zero raw HTML injection), updated `static/index.html`, `static/app.js`, and `static/style.css` with Reports nav and View Report/PDF link, added `tests/test_pdf.py` and Stage 5 tests in `tests/test_api.py` (41 passed in `pytest -q`)
Decisions: D18 (`reportlab` + `pypdf`), D19 (system Unicode/Devanagari font resolution + `PDF_FONT_PATH`)
Broke: see FAILURES F11 (`Settings.pdf_font_path` missing default fixed)
Next: Stage 6 (hardening and failure handling) upon approval

## 2026-12-17 02:59 | Stage 6 | 15 min
Goal: harden external API failures, turn cap (20), session expiry, duplicate chat protection, unsupported/oversized audio, malformed records, PDF errors, and clean JSON error handling
Done: added fast-fail on non-retryable Gemini `4xx` in `app/agent.py`; added supported audio MIME/extension checks (`415`) in `app/speech.py`; added `SessionExpiredError`/`MalformedRecordError` + `created_at` expiry in `app/db.py`; added `PDFGenerationError` in `app/pdf.py`; added 20-turn cap (`409`), session expiry (`410`), per-session lock + `client_turn_id` deduplication, and clean JSON exception handlers in `app/main.py`; wired `clientTurnId` in `static/app.js`; added Stage 6 regression tests across `test_agent_cases.py`, `test_speech.py`, and `test_api.py` (49 passed in `pytest -q`)
Decisions: D20 (20-turn cap & 24h expiry), D21 (per-session lock + bounded `client_turn_id` cache), D22 (`415` audio validation + clean JSON error handlers)
Broke: see FAILURES F12 (`monkeypatch.delenv` reloaded `.env` in `load_dotenv(override=False)`)
Next: Stage 7 (Render deployment prep & `smoke_test.py`) upon approval

## 2026-12-17 03:06 | Stage 7 | 15 min
Goal: prepare Render Free deployment (`.python-version`, `render.yaml`, `--workers 1`, `/tmp/sitesaathi.db`, Linux Devanagari PDF font fetch, idempotent `[DEMO]` seed, `smoke_test.py`, deployment docs)
Done: created `.python-version` (`3.11`), `render.yaml`, `scripts/fetch_pdf_font.py`, `app/seed.py`, `smoke_test.py`, `tests/test_deploy.py`; updated `app/pdf.py` for dual-font Noto Latin + Devanagari rendering; wired `SEED_DEMO_ON_EMPTY` in `app/config.py` and `app/main.py`; updated `.gitignore`, `.env.example`, `README.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`; verified `pytest -q` (52 passed) and local `uvicorn --workers 1` + `smoke_test.py` against live `gemini-3.1-flash-lite`
Decisions: D23 (OFL Noto font fetch in Render build + Devanagari spans), D24 (`--workers 1` + `/tmp/sitesaathi.db` + `SEED_DEMO_ON_EMPTY=true`)
Broke: see FAILURES F13 (fixed Noto GitHub URL), F14 (live Render deploy URL & phone HTTPS mic test pending user GitHub push + Render Dashboard setup)
Next: push to GitHub, deploy on Render, run `python smoke_test.py <RENDER_URL>`, then Stage 8 upon approval

## 2026-12-17 03:50 | Hinglish STT Evaluator & Live Sarvam Verification | 12 min
Goal: upgrade `scripts/hinglish_stt_eval.py` to separate cross-script/number normalization from genuine critical-field mismatches, preserve raw transcripts and `H15` `"beam shutterin  ng"`, and run live 15-case synthetic Sarvam TTS->STT eval
Done: added `critical_fields` to `tests/hinglish_stt_cases.json`; implemented deterministic Devanagari-to-Roman transliteration, reviewed equivalences, number word normalization (`45`/`forty five`, `3`/`तीन`, `5`/`पाँच`, `8`/`आठ`), 5-tier classification, and separate metrics in `scripts/hinglish_stt_eval.py`; added `tests/test_hinglish_eval.py` (`59 passed` in `pytest -q`); ran live 15-case Sarvam TTS->STT eval (`0.0%` exact, `93.3%` normalized, `100.0%` semantic-or-better, `25/25` critical qty/unit, `0` semantic mismatches in final run; `H2` produced `"6 helper-s"` and `H14` produced `"forty five"`)
Decisions: kept `mode=codemix` unchanged; preserved earlier `H15` `"beam shutterin  ng"` glitch in `FAILURES.md` and unit tests
Broke: see FAILURES F10 (closed synthetic), F15 (surface quirks & intermittent `H15` glitch logged)
Next: Render deployment / Stage 8 human-voice testing upon user approval

## 2026-12-17 03:56 | Speech Provider Config Fix | 10 min
Goal: enable `SPEECH_PROVIDER=sarvam` in `render.yaml` and `.env.example` while safeguarding missing/invalid keys with browser fallback
Done: inspected `config.py`, `render.yaml`, `.env.example`, `speech.py`, `main.py`, and `test_speech.py`; verified local `get_settings()` resolves `speech_provider=sarvam`, `sarvam_key_configured=True`, `saaras:v4`, `bulbul:v4-flash`, `15.0s`; updated `render.yaml` (`SPEECH_PROVIDER=sarvam` + Sarvam model/timeout vars, `SARVAM_API_KEY` `sync: false`), `.env.example`, and warning logs in `app/config.py`; added tests for `sarvam`, `browser`, missing key, invalid provider, `/api/speech/config`, and STT/TTS selection in `tests/test_speech.py`; updated `README.md`, `DECISIONS.md`, `FAILURES.md`
Decisions: D25 (`SPEECH_PROVIDER=sarvam` in `render.yaml` & `.env.example` with automatic browser fallback)
Broke: see FAILURES F16
Next: push to GitHub, verify Render env vars, and proceed to Stage 8 upon approval

## 2026-12-17 04:08 | Sarvam MediaRecorder MIME Fix & Diagnostics | 12 min
Goal: diagnose why `POST /api/stt` triggered `"Sarvam voice unavailable"` on local and Render even with `SARVAM_API_KEY` configured
Done: verified `SPEECH_PROVIDER=sarvam` & `bulbul:v4-flash` TTS worked locally, isolated Sarvam STT `HTTP 400 Invalid file type: audio/webm;codecs=opus`; added `normalize_upload_content_type` in `app/speech.py` and base MIME stripping in `static/app.js`; added categorized sanitized error logging (`401`/`402`/`403`/`400`/`404`/`415`/`429`/`5xx`/timeout) and surfaced `data.reason` in UI; verified `pytest -q` (63 passed) and full live TTS -> STT (`audio/webm;codecs=opus`) -> Gemini -> TTS -> Confirm flow
Decisions: keep `saaras:v4` (`mode=codemix`) and `bulbul:v4-flash` unchanged
Broke: see FAILURES F17
Next: push `main` to GitHub, redeploy on Render, verify `/api/speech/config` and mic on live HTTPS URL, then Stage 8 upon approval

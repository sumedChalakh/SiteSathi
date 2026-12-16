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

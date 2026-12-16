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

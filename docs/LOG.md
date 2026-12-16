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

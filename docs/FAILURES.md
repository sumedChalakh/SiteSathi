# Failure Log

Add a row the moment something breaks, including our own mistakes.

| ID | Stage | What broke | How found | Root cause | Fix | Status |
| --- | --- | --- | --- | --- | --- | --- |
| F1 | 0 | `pytest -q` failed with `ModuleNotFoundError: No module named 'app'` | Running `pytest -q` | `pytest` executable did not include repository root on `sys.path` | Added `pytest.ini` with `pythonpath = .` | Fixed |
| F2 | 0 | `README.md` became mixed UTF-8/UTF-16LE and was treated as binary by Git | `read_file` and `git show` check after initial commit | PowerShell `>>` appended UTF-16LE text onto the UTF-8 `README.md` | Rewrote `README.md` cleanly in UTF-8 | Fixed |
| F3 | 1 | Real-model manual Gemini scenario test skipped | `has_gemini_api_key()` returned `False` | `GEMINI_API_KEY` not configured in environment / `.env` yet | Verified fallback + `GenerateContentConfig` schema; live call pending API key | Open |
| F4 | 2 | `init_db` failed with `sqlite3.OperationalError: cannot commit - no transaction is active` | Running `pytest -q` on Stage 2 API tests | `conn.executescript()` in Python `sqlite3` implicitly commits/ends any active `BEGIN IMMEDIATE` transaction | Replaced `executescript()` with separate `conn.execute()` DDL statements inside `_write_tx` | Fixed |
| F5 | 3 | Live Chrome DevTools UI inspection failed to connect | Invoking `browser` subagent against `127.0.0.1:8002` (both default and isolated `--remote-debugging-port=9222` profile) | `chrome_devtools` MCP expects `DevToolsActivePort` in the regular Chrome profile; left disabled per user preference | Stopped temp server and left live browser, mic, and phone checks for manual verification | Open |

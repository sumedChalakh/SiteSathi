# AGENTS.md

## Project
SiteSaathi: voice Daily Progress Report assistant for construction site supervisors (Hindi, English, Hinglish).

## Commands
- Install: `pip install -r requirements.txt`
- Run: `uvicorn app.main:app --reload`
- Test: `pytest -q`
- Smoke test: `python smoke_test.py BASE_URL`

## Hard rules
1. Never invent data. Unknown values are `null`.
2. The LLM never saves. Only `/api/confirm` saves, after explicit confirmation.
3. Reports are supervisor-reported and unverified. Say so in every output.
4. No secrets in git. No new dependencies without a note in `docs/DECISIONS.md`.
5. Simple readable code. Small functions. Comments explain why, not what.

## Definition of done for a stage
- Tests pass and were actually run.
- `docs/LOG.md` updated. `docs/FAILURES.md` updated with anything that broke.
- Git commit with a clear message.
- A plain-language explanation of every new file.

## Never do
Authentication, streaming audio, multi-site support, or edits to `.env`.

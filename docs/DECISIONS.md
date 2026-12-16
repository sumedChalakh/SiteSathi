# Architecture & Scope Decisions

Record every notable trade-off or new dependency here so it can be defended in review.

| ID | Stage | Decision | Why | Trade-off |
| --- | --- | --- | --- | --- |
| D1 | 0 | Push-to-talk instead of streaming audio | Simpler, fits free-tier audio limits | Slight pause between turns |
| D2 | 0 | SQLite (`sqlite3`) instead of Postgres | Zero setup, stdlib, fast to ship | Ephemeral on free Render tier |
| D3 | 0 | No authentication or multi-site accounts | Keeps focus on voice DPR flow in 4-6h time box | Single-site demo scope |
| D4 | 0 | Browser Web Speech API fallback alongside Sarvam | Resilience if API key missing, quota hit, or timeout | Browser speech quality varies by device |
| D5 | 0 | Plain HTML/CSS/JS static frontend (no build step) | Explainable line-by-line in a live screen share | Manual DOM updates |
| D6 | 1 | Use `google-genai` SDK and `python-dotenv` with `gemini-3.8-flash` default | Official Gemini Python SDK supports structured JSON schema output; `python-dotenv` loads `.env` cleanly without committing secrets | Extra SDK dependency |
| D7 | 1 | Status enums (`not_asked`, `reported`, `none`, `not_available`) for manpower and materials | Distinguishes "not asked yet" from "supervisor explicitly said none / not available" while keeping lists empty | Slightly more schema state to merge deterministically |
| D8 | 1 | Separate `ExtractedReport` schema for Gemini vs `DailyReport` on `Session` | Prevents the model from setting `supervisor_confirmed` or failing validation on nullable `report_date` | Small extra Pydantic model to maintain |
| D9 | 2 | FastAPI `create_app(db_path=None, agent_turn_fn=None)` factory with `lifespan` DB init | Lets `pytest` use isolated `tmp_path` SQLite DBs and mocked agents without touching `sitesaathi.db` on import | Slight boilerplate vs global module app |
| D10 | 2 | Explicit `BEGIN IMMEDIATE` transactions with `UNIQUE(session_id)` on `reports` | Makes `/api/confirm` atomic and idempotent across retries or duplicate clicks | Single-writer lock during write transactions (fine for single-site SQLite) |
| D11 | 2 | `GET /api/reports/{id}/pdf` returns `404` when missing and `501` until Stage 5 | Reserves the route in Stage 2 without pulling `reportlab` in before Stage 5 | Temporary `501` until Stage 5 |
| D12 | 3 | Added read-only `GET /api/session/{session_id}` for safe `POST /api/chat` retry recovery | Prevents duplicate turns if a network drop happens after the backend already persisted the turn | One extra GET before retrying a failed chat POST |
| D13 | 3 | Retained `gemini-3.1-flash-lite` as `DEFAULT_GEMINI_MODEL` instead of `gemini-3.5-flash-lite` or `gemini-3.8-flash` | In 4-turn head-to-head benchmarking, both `3.1-flash-lite` and `3.5-flash-lite` passed `4/4` turns, but `3.1-flash-lite` averaged `3.13s` (meeting the ~4s voice NFR) vs `5.88s` avg (`9.43s` peak) for `3.5-flash-lite` and `13.76s` for `3.8-flash` | Slightly lighter model; prompt/backend guards handle turn discipline |
| D14 | 3 | Backend generates confirmation summary deterministically (`build_confirmation_readback`) + `enforce_single_question` | Guarantees supervisors hear exact validated report values (never LLM prose) and suppresses optional questions once required fields are satisfied | Fixed readback phrasing instead of freeform LLM wording |
| D15 | 4 | Use existing `httpx.AsyncClient` directly instead of installing `sarvamai` SDK | Keeps dependencies minimal, explicit timeout/retry rules (`429`/`5xx`/transport only), and zero SDK abstraction overhead | Manual multipart/JSON request construction |
| D16 | 4 | Use `saaras:v4` (`codemix`, construction `keyterms`, 28s `MediaRecorder` cap) and `bulbul:v4-flash` (`mp3`, `language_code`) with `SPEECH_PROVIDER=browser` default | Matches `docs.sarvam.ai` current models and 30s REST audio limit; `browser` default keeps app working without a Sarvam key | Requires `SARVAM_API_KEY` and `SPEECH_PROVIDER=sarvam` to activate Sarvam |
| D17 | 4 | Display STT transcript in text input for review/edit instead of auto-sending to `/api/chat` | Prevents empty, rejected, or misheard Hinglish numbers from polluting the DPR without supervisor verification | One extra tap (`Send`) after voice recording |
| D18 | 5 | Add `reportlab` (Platypus PDF export) and `pypdf` (lightweight PDF text-extraction verification in `pytest`) | Required for multi-page printable DPR PDFs and automated verification of extracted Devanagari/footer text | Extra packages in `requirements.txt` |
| D19 | 5 | Resolve system Unicode/Devanagari fonts (`Nirmala.ttc` on Windows, Noto/FreeSans/DejaVu on Linux, or `PDF_FONT_PATH`) instead of committing font binaries | Supports Devanagari Hindi + Latin text without committing unlicensed font files to git | Linux hosts without Noto/DejaVu fall back to `Helvetica` unless `PDF_FONT_PATH` or `fonts-noto` is installed |

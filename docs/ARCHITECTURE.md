# Architecture

```text
Browser (MediaRecorder <=28s / Web Speech fallback, Audio / SpeechSynthesis, UI)
   | audio (POST /api/stt)           | text (POST /api/chat)
   v                                 v
speech.py --> Sarvam saaras:v4     agent.py --> Gemini (JSON mode)
(fallback: browser SpeechRecognition) |
                                      v
                             state.py (merge + state machine + deterministic readback)
                                      |
                 +--------------------+------------------+
                 v                                       v
             SQLite: sessions, turns             /api/confirm (only saver)
                                                         |
                                                         v
                                             SQLite: reports --> PDF / WhatsApp text

/api/tts --> speech.py --> Sarvam bulbul:v4-flash (MP3) (fallback: browser SpeechSynthesis)
/api/speech/config --> exposes active SPEECH_PROVIDER & max_audio_seconds (no keys)
```

## State machine

| From | To | Trigger |
| --- | --- | --- |
| `gathering` | `clarifying` | model lists missing items |
| `gathering` or `clarifying` | `confirming` | required fields filled and summary ready |
| `confirming` | `clarifying` | supervisor corrects something |
| `confirming` | `saved` | explicit confirm from the UI, enforced by the backend |

## SQLite tables
- `sessions(id, created_at, state, report_json)`
- `turns(id, session_id, role, text, state, created_at)`
- `reports(id, session_id UNIQUE, report_date, site_name, report_json, created_at)`

The `UNIQUE` constraint on `session_id` in `reports` makes saving idempotent.

## Key trade-offs (see `docs/DECISIONS.md`)
- Push-to-talk instead of streaming (simpler, fits the 30s audio limit).
- SQLite instead of Postgres (zero setup; ephemeral `/tmp/sitesaathi.db` on Render Free tier, paired with optional `[DEMO]` cold-start seed).
- Single Uvicorn worker (`--workers 1`) on Render so in-memory duplicate-chat cache and per-session locks stay consistent.
- No auth (out of scope for the time box).
- Browser speech fallback (resilience over purity; `SPEECH_PROVIDER=browser` default until Sarvam key is configured).
- Single static frontend with no build step (explainable line-by-line in a live session).
- OFL Noto Sans + Noto Sans Devanagari fonts fetched into `.fonts/` during Render build (no unlicensed font binaries committed to git).

# Architecture

```text
Browser (mic, speaker, UI)
   | audio                    | text
   v                          v
/api/stt  --> Sarvam STT    /api/chat
                               |
                               v
                         agent.py --> Gemini (JSON mode)
                               |
                               v
                      state.py (merge + state machine)
                               |
          +--------------------+------------------+
          v                                       v
      SQLite: sessions, turns             /api/confirm (only saver)
                                                  |
                                                  v
                                      SQLite: reports --> PDF / WhatsApp text

/api/tts --> Sarvam TTS (fallback: browser speech)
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
- Push-to-talk instead of streaming (simpler, fits audio length limits).
- SQLite instead of Postgres (zero setup, ephemeral on free hosting).
- No auth (out of scope for the time box).
- Browser speech fallback (resilience over purity).
- Single static frontend with no build step (explainable line-by-line in a live session).

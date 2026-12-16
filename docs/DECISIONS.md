# Architecture & Scope Decisions

Record every notable trade-off or new dependency here so it can be defended in review.

| ID | Stage | Decision | Why | Trade-off |
| --- | --- | --- | --- | --- |
| D1 | 0 | Push-to-talk instead of streaming audio | Simpler, fits free-tier audio limits | Slight pause between turns |
| D2 | 0 | SQLite (`sqlite3`) instead of Postgres | Zero setup, stdlib, fast to ship | Ephemeral on free Render tier |
| D3 | 0 | No authentication or multi-site accounts | Keeps focus on voice DPR flow in 4-6h time box | Single-site demo scope |
| D4 | 0 | Browser Web Speech API fallback alongside Sarvam | Resilience if API key missing, quota hit, or timeout | Browser speech quality varies by device |
| D5 | 0 | Plain HTML/CSS/JS static frontend (no build step) | Explainable line-by-line in a live screen share | Manual DOM updates |

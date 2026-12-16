# Requirements

## Users
Site supervisors and junior site engineers on Indian construction sites, often tired at end of day, working on a phone, speaking Hindi, Marathi-influenced Hinglish or English.

## Functional requirements
- **FR1**: Hold a spoken multi-turn conversation in Hindi, English or Hinglish.
- **FR2**: Extract work done, manpower, materials and blockers into a structured report.
- **FR3**: Ask one clarification question at a time for missing or unclear items.
- **FR4**: Never invent values. Missing values stay `null`.
- **FR5**: Read back a summary and require explicit confirmation before saving.
- **FR6**: Save confirmed reports in SQLite.
- **FR7**: View, download as PDF, and copy as WhatsApp text.
- **FR8**: Text input fallback when the microphone or speech service fails.

## Non-functional requirements
- A spoken reply within about 4 seconds on a normal connection.
- Graceful degradation on every external failure (timeout, one retry, fallback).
- No secrets in the repo.
- Usable one-handed mobile layout.

## Report fields (v1)

| Field | Type | Notes |
| --- | --- | --- |
| `report_date` | date | defaults to today, supervisor can correct |
| `site_name` | text or null | never guessed |
| `work_done` | list of `{activity, location, quantity, unit}` | `quantity` and `unit` may be `null` |
| `manpower` | list of `{trade, count}` | `count` may be `null` |
| `materials` | list of `{name, quantity, unit, movement}` | `movement` is `consumed`, `received` or `null` |
| `blockers` | list of text | may be empty |
| `supervisor_confirmed` | boolean | set by the backend only |

## Agent response fields
- `reply`: short spoken sentence (1-2 sentences)
- `state`: `gathering` | `clarifying` | `confirming` (never `saved`)
- `report`: partial slots matching the schema above
- `missing`: list of field names still unknown

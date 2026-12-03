# Bolo · Architecture

Bolo turns an application form into a phone call. This page explains how a call flows through the system and
where each part lives.

## The path of one answer

```
Caller speaks ──► Asterisk / browser ──► voice/ (Pipecat)
                                         Silero VAD: when the caller stops talking
                                         Whisper: speech to text, language detection
                                              │ HTTP stream (text in, reply text out)
                                              ▼
                                         backend/ (FastAPI)
                                         Agent + LLM router: decides the next step
                                         Tools: set_field, confirm_field, submit_form, ...
                                         Checks: date/number/email rules, Crustdata name lookup
                                              │ WebSocket events
                        ┌─────────────────────┼──────────────────────┐
                        ▼                     ▼                      ▼
                 frontend/ dashboard   frontend/ backstage     filler/ (Chrome)
                 live call, staff      pipeline per answer     types into the real form
                                              │
                                              ▼
                              Piper speaks the reply in a male voice
```

1. **Hearing.** Pipecat receives audio from Asterisk (SIP) or the browser (WebRTC). Silero detects the end of
   the caller's turn; Whisper (MLX on Mac, faster-whisper on CUDA) transcribes it, restricted to the line's
   languages and primed with the form's own words so options like "2BHK" come out right.
2. **Understanding.** The backend agent sends the form state and the last few turns to the LLM router. The
   model replies with tool calls: `set_field` saves an answer (validated: dates, phone numbers, emails, names),
   then the agent reads it back. Numbers, dates and emails are read back from code, never by the model.
3. **Confirming.** Only after the caller says yes does `confirm_field` mark the answer confirmed. Nothing
   unconfirmed is ever typed into a real form or submitted.
4. **Checking.** For college and company questions, Crustdata suggests the official name; the caller decides.
   Free-text answers the caller never said are rejected (grounding check).
5. **Typing.** The filler listens to the same event stream and types each confirmed answer into the original
   Tally or Google form, pressing Next and Back across pages. It submits only forms marked "allow submit".
6. **Finishing.** `submit_form` gives a reference number (spoken in the caller's language), renders a PDF, and
   sends the receipt by SMS and WhatsApp.

## Components

| Folder | What it is | Key files |
|---|---|---|
| `backend/bolo` | API, agent, forms, partners | `api.py`, `agent.py`, `llm.py` (router), `tools.py`, `session.py`, `schema.py`, `formimport.py`, `olostep.py`, `crustdata.py`, `notify.py`, `outputs.py`, `pdfdesign.py` |
| `voice` | Audio pipeline | `bot.py`, `brain.py` (streams to the backend), `stt.py`, `tts.py`, `asterisk/config` |
| `frontend/src` | Web pages | `app/page.tsx` (landing), `components/Dashboard.tsx`, `app/backstage/page.tsx`, `app/docs/page.tsx`, `lib/bolo.ts` |
| `filler` | Real-form typing | `filler/fill.py`, `filler/runner.py`, `filler/caption.py` |
| `forms` | Form definitions | one JSON per form, `forms/pdf/` blank PDFs |

## The LLM router

`LLM_PROVIDERS` lists providers in order (Gemini, Groq, OpenRouter, Claude, any OpenAI-compatible API, several
keys each). On a rate limit, an exhausted quota or an error, the router moves to the next provider mid-turn and
cools the failed one down. `GET /api/llm` shows the state. Only the final round of each turn is spoken, after a
filter removes stage directions, foreign-script sentences and invisible characters.

## Data and privacy

- SQLite (`backend/bolo.db`) holds call records; forms are JSON files.
- Caller audio is processed on the machine running `voice/`.
- Outside services: the chosen LLM provider (text of the conversation), Olostep (public organisation pages
  and, after a call, answers marked `verify_web`), Crustdata (organisation names only), SMS / WhatsApp
  providers (the receipt).
- Staff endpoints answer only localhost unless `BOLO_LAN_DASHBOARD=1`; CORS allows only the dashboard origin.

# Bolo — any form becomes a phone call

Homingo hackathon, track C2 (voice is the interface). A caller phones in, speaks in any language,
and Bolo fills a form by talking: it asks each question, reads answers back, submits, and sends an SMS receipt.
See [plan.md](plan.md) for the full plan.

```
phone ─ SIP trunk ─ Asterisk ─ SIP ─┐
browser ─ WebRTC ───────────────────┤
                         voice/ (Pipecat: Silero VAD → Whisper STT → BackendBrain → Piper/Sarvam TTS)
                                    │  HTTP stream
                         backend/ (FastAPI: LLM router + agent + form tools, SQLite, PDF, SMS)
                                    │  WebSocket events
                         frontend/ (Next.js live dashboard)
```

## Run it

### 1. Backend (any machine)
```bash
cd backend
cp .env.example .env          # add at least one LLM key, e.g. free GEMINI_API_KEY
uv run uvicorn bolo.api:app --host 0.0.0.0 --port 8000   # 0.0.0.0 so phones can open ID-photo links
uv run python -m bolo.cli     # optional: talk to the agent by keyboard, no audio
uv run pytest                 # tests run offline with fake LLMs
curl localhost:8000/api/llm   # which LLM providers are active / cooling down
```
LLM providers are tried in the order of `LLM_PROVIDERS` (Gemini, Groq, OpenRouter, Claude, or any
OpenAI-compatible API). If one runs out of credits or hits a rate limit, the call moves to the next one
and the failed provider is skipped for a cooldown.

### 2. Dashboard
```bash
cd frontend
cp .env.example .env.local
npm install && npm run dev    # http://localhost:3000
```
"+ Test call" lets you type as the caller, so you can demo without audio.

### 3. Voice bot
Mac (browser call, Whisper on Apple Silicon, Piper voice):
```bash
cd voice
cp .env.example .env          # set STT_ENGINE=mlx
uv run --extra mac bot.py     # open http://localhost:7860 and talk
```

Linux box with the RTX 3050 (CUDA Whisper + phone calls):
```bash
cd voice
cp .env.example .env          # STT_ENGINE=whisper, SIP_PASS = password in asterisk/config/pjsip.conf
uv sync --extra linux
uv run --extra linux bot.py   # browser test first: http://<box-ip>:7860
cd asterisk && docker compose up -d   # edit CHANGE_ME values in config/pjsip.conf first
./run_sip.sh                  # bot registers to Asterisk as extension "bolo"
```
Test without a phone number: install Linphone/Zoiper on your phone, register as `6001` to the box's IP, dial `100`.
For a real number, uncomment the trunk block in `voice/asterisk/config/pjsip.conf`.

## What it does

- **Any language, mixed too:** Hindi, Tamil, Telugu, Malayalam, English, Hinglish. Line greeting set on the
  dashboard, or "caller chooses" (say the language or press 1/2/3).
- **Exact read-back:** digits and dates are read back from code, and nothing is saved until the caller confirms.
  Free-text answers the caller never said are rejected.
- **ID check during the call:** after name and date of birth, Bolo sends a photo link (SMS + QR on screen),
  reads the ID with a vision model, and asks about any mismatch. The photo is deleted right away.
- **Hang up, call back, carry on:** an unfinished application resumes by caller number (SIP) or after the
  caller confirms their phone number.
- **Build a form by talking:** choose "New form by voice" as the phone line form, call, describe the form;
  it is published as a branded phone form with a printable PDF.
- **Officer controls:** "Ask again" on any field, officer messages relayed by the agent, supervisor grid.
- **Branching and corrections:** questions that do not apply are skipped; callers can fix any earlier answer.
- **Simple mode:** a confused caller ("kya? samjha nahi") gets shorter sentences and a slower voice.
- **Receipts and alerts:** SMS (own Android SIM) and WhatsApp, both at once with `RECEIPT_MODE=all`;
  staff alerts on new applications, handoffs and ID mismatches (`ALERT_TO`).
- **Missed call to apply:** dial 200 and hang up; Bolo calls back for free.

## Olostep (sponsor) integration

Set `OLOSTEP_API_KEY` in `backend/.env`. Several keys can be given, comma separated; when one is out of
credits, rejected or rate limited, Bolo moves to the next. The dashboard shows which key is in use.

Olostep is how Bolo learns about the organisation behind each form. It runs only before and after
calls, never while a caller waits. Set `OLOSTEP_API_KEY` in `backend/.env` (free trial: 500 requests);
the dashboard's Olostep panel shows credits used.

- **Paste a link, get a phone line:** paste a careers or admission page; `POST /v1/scrapes` with
  `llm_extract` returns the application questions, Bolo publishes a branded phone form and makes it live.
- **Grounded answers:** "Learn" crawls the organisation's site (`POST /v1/crawls`, up to 15 pages) into a
  local fact store. During calls the agent's `ask_org_info` tool searches it in milliseconds, so
  "salary kitna milega?" gets the website's answer, or "I don't know" plus an officer callback.
- **Openings watch:** press "Check" (or set `BOLO_WATCH_MINUTES` for a background check) and the
  openings page is read with `llm_extract`. The first check only records what is already listed.
  After that, new openings that match a submitted applicant's city or area go to them in one
  SMS/WhatsApp per check, and never twice for the same opening.
- **Checked online:** after submission, answers marked `verify_web` (for example the area) are searched
  with `POST /v1/searches`; the dashboard and PDF show found or not found.

Only use pages the organisation owns or is allowed to use. No caller data is sent to Olostep except
the `verify_web` values searched after the call.

## Demo script (5 minutes)

1. Dashboard: phone line form "SwiftDrop · Delivery Partner Application", greeting "Caller chooses". Judge mode on.
2. Judge calls (or browser call at :7860), picks a language, answers name, phone, date of birth.
3. ID step: judge scans the QR on screen, photographs the demo licence (`forms/pdf` or any ID).
   The screen shows match or mismatch; the agent asks about a mismatch.
4. Judge hangs up mid-form, calls again: "welcome back", carries on to submission. Receipt + staff alert.
5. Switch the line form to "New form by voice", call, build a 3-question form in Hinglish, publish,
   switch back and call the new form.

If phones are not on the laptop's Wi-Fi: `scripts/tunnel.sh` (needs `brew install cloudflared`) gives a
public link for the ID step. STT accuracy notes: `evals/stt_hints.md`.

## Layout
- `backend/` — FastAPI API, Claude agent, form engine, PDF + SMS receipt
- `voice/` — Pipecat voice pipeline, Asterisk config
- `frontend/` — live dashboard
- `forms/` — form schemas (JSON). Add a file here to add a new phone form.
- `evals/`, `docs/` — test calls and pitch material (Day 3)

# Bolo — any form becomes a phone call

Homingo Hack Days, track C2 (voice is the interface). A caller phones in and speaks in their own
language. Bolo asks each question, reads every answer back, fills the form (including real Tally and
Google forms, typed live in the browser), submits, and sends a receipt by SMS and WhatsApp.

- Landing page: `http://localhost:3000` · Dashboard: `/dashboard` · Backstage: `/backstage` · Docs: `/docs`
- Docs in this repo: [Architecture](docs/ARCHITECTURE.md) · [Live demo runbook](docs/DEMO.md) ·
  [Configuration](docs/CONFIGURATION.md) · [API](docs/API.md)

```
phone ─ SIP trunk ─ Asterisk ─ SIP ─┐
browser ─ WebRTC ───────────────────┤
                         voice/ (Pipecat: Silero VAD → Whisper STT → BackendBrain → Piper/Sarvam TTS)
                                    │  HTTP stream
                         backend/ (FastAPI: LLM router + agent + form tools, SQLite, PDF, SMS)
                                    │  WebSocket events
                         frontend/ (Next.js: landing, dashboard, backstage, docs)
                                    │  WebSocket events
                         filler/ (Playwright + Chrome: types confirmed answers into the real web form)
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
npm install && npm run dev    # http://localhost:3000 (landing), /dashboard, /backstage, /docs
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
Test without a phone number: install Linphone/Zoiper on your phone, register as `6001` to the box's IP, dial `9595`.
For a real number, uncomment the trunk block in `voice/asterisk/config/pjsip.conf`.

## For organisations and for applicants

- **Organisations** sign in at `/login` (Organisation tab) and see only their own forms and applicants on `/dashboard`.
  They set each application's status; the applicant gets an SMS in their language.
- **Applicants** need only a phone. The shared number can run a **menu** (pick an organisation by name or keypad).
  On any call they can ask for their status or say "mera data hata do". With a smartphone, `/me` shows the same.
- Public pages: `/apply` (who you can apply to, what to keep ready) and `/organisations`.
- Demo accounts (also on the sign-in page): staff `admin@swiftdrop.demo`, `admin@nesteasy.demo`,
  `admin@skillup.demo`, super-admin `super@bolo.demo`, password `bolo-demo`. Applicants `9000000001`,
  `9000000002`, code `123456` (never sent by SMS).
- Real sign-in codes need an SMS channel. Free: SMS Gateway for Android on a spare phone with your own SIM.
- The filler signs in as the demo super-admin by default (`BOLO_FILLER_EMAIL` / `BOLO_FILLER_PASSWORD` to change).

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

## Live form fill: phone + two laptops

Bolo can fill a real Tally or Google Forms form while the caller talks.

1. **Import the form.** On the dashboard, paste the form link into the Olostep box and press Create.
   Bolo reads every question, option, page and show-if rule straight from the page, and the form
   becomes the live phone line. Questions where you tick several options are listed as "left for the
   applicant".
2. **Allow Submit only on forms you own.** Tick "Let Bolo press Submit" for your own copy of a form.
   It is off by default, so Bolo never submits someone else's form.
3. **Laptop 1 (faces the judges): start the filler.**
   ```bash
   cd filler && uv sync && uv run python -m filler
   ```
   It opens Chrome. When a call starts on an imported form, the form opens full screen with a caption
   bar on top, and each answer is typed in the moment the caller confirms it. Set `BOLO_API_URL` if the
   backend runs on another machine.
4. **Laptop 2: backstage.** Open `http://<laptop1-ip>:3000/backstage`. It shows each answer moving
   through Heard, Understood, Checked (Crustdata), Read back and Typed into form. Start the backend on
   Laptop 1 with `BOLO_LAN_DASHBOARD=1` and `BOLO_CORS=http://localhost:3000,http://<laptop1-ip>:3000`,
   and the dashboard with `NEXT_PUBLIC_BOLO_API_URL=http://<laptop1-ip>:8000`. Use a private network
   only: these settings show live call data to every device on it.
5. **Call from a real phone, free.** Install Linphone or Zoiper on the phone, join the same Wi-Fi and
   add a SIP account for the Asterisk box (user `6001`, the password in
   `voice/asterisk/config/pjsip.conf`, domain = the Asterisk machine's IP). Dial `9595` and Bolo
   answers. No SIM card or paid number is needed. The browser call at `http://localhost:7860/client/`
   is the backup.

**Crustdata (sponsor).** Put `CRUSTDATA_API_KEY` in `backend/.env` (several keys, comma separated).
For college or company questions, Bolo looks up the official name ("IIT Madras" becomes "Indian
Institute of Technology Madras"), reads it back, and saves it only if the caller agrees. Only the
organisation name is sent.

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
- `backend/` — FastAPI API, LLM router and agent, form engine, form import, Olostep, Crustdata, PDF, receipts
- `voice/` — Pipecat voice pipeline (Whisper, Piper), Asterisk config
- `frontend/` — landing page, live dashboard, backstage, docs
- `filler/` — types confirmed answers into real Tally / Google forms in Chrome
- `forms/` — form schemas (JSON). Add a file here to add a new phone form.
- `evals/` — speech recognition measurements · `docs/` — architecture, demo runbook, configuration, API

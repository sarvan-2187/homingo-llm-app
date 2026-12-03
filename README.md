# Bolo · Any form becomes a phone call

**Homingo Hack Days 2026 · Track C2: voice is the interface.**

Bolo turns any application form into a phone call. An applicant with only a basic feature phone dials a
number and talks in their own language: Hindi, Hinglish, Tamil, Telugu, Kannada, Malayalam or English.
Bolo asks one question at a time, reads every answer back, fills the form (even a real Tally or Google
form, typed live in the browser), submits it and sends an SMS receipt. Organisations watch calls live,
set each application's status, and the applicant gets an SMS in their language.

- **Demo video:** _add your link here (YouTube, Loom or Google Drive)_
- **Live link:** _optional, add it here if you deploy_
- Docs: [Architecture](docs/ARCHITECTURE.md) · [Demo runbook](docs/DEMO.md) ·
  [Configuration](docs/CONFIGURATION.md) · [API](docs/API.md)

## What it does

### For applicants (no smartphone needed)
- **Dial 9595 and say what you want** ("delivery job", "ghar kiraye pe"). Bolo works out which form you
  mean, offers to continue an unfinished application, and asks about at most three close matches. It
  never reads out a long list.
- **Dial a form's own code** (for example 9502) to go straight to that form.
- **Consent first:** before any question, Bolo says who receives the answers and asks the caller to agree.
- **Exact read-back:** digits, dates and emails are read back by code, and nothing is saved until the
  caller confirms.
- **ID check:** Bolo texts a link to photograph an ID and checks the name and date of birth against the
  answers. The photo is deleted right away.
- **Hang up and continue later:** an unfinished application resumes from the same number.
- **Status and privacy by voice:** "mera application ka status?" or "mera data hata do" on any call
  (deletion is confirmed with an SMS code). Smartphone users can also use `/track` (status by
  reference number) and `/me` (sign in with phone number and code).
- **Every SMS** is in the caller's language and ends with "Bolo never asks for money or OTPs."

### For organisations
- **Sign in** at `/login` and see only your own forms, calls and applicants on `/dashboard`.
- **Forms page** (`/forms`): open or close many forms at once, set each form's phone code, and add
  several forms at once from Tally, Google Forms or website links.
- **Dial 4444** and describe a new form to Bolo; it is published as a phone form with a printable PDF.
- **Live calls:** transcript with English translation, answers turning green as callers confirm them,
  "ask again" on any field, and messages passed to the caller.
- **Application status:** received, under review, approved, needs a document or rejected. The
  applicant gets an SMS.
- **Live form fill:** Bolo types confirmed answers into a real Tally or Google form in Chrome
  (`filler/`), and presses Submit only on forms you own.

## AI tools, models and libraries

| Part | What we use |
|---|---|
| Conversation (the agent) | Google **Gemini** (Flash and Flash-Lite) first, then **Groq** (`openai/gpt-oss-120b`), OpenRouter and Anthropic **Claude** as automatic fallbacks (`LLM_PROVIDERS`) |
| Live English translation on the dashboard | Gemini Flash-Lite, Groq `openai/gpt-oss-20b` as fallback |
| Reading ID photos | The first vision-capable provider in the same list (Gemini) |
| Speech to text | **Whisper large-v3-turbo**: hosted on Groq (default), or locally with MLX on Apple Silicon or faster-whisper on an NVIDIA GPU; Sarvam as an option |
| Text to speech | **Microsoft Indian neural voices** (male, one per language) through `edge-tts`; Piper (local), Azure Speech and Sarvam Bulbul as options |
| Voice pipeline | **Pipecat**, Silero VAD, baresip SIP stack |
| Phone calls | **Asterisk** (Docker), Linphone/Zoiper softphones, any SIP trunk for a real number |
| Website reading | **Olostep** (sponsor): turn a careers page into a form, answer callers' questions from the site, openings alerts |
| Official names | **Crustdata** (sponsor): "IIT Madras" becomes the official institute name, confirmed by the caller |
| SMS and WhatsApp | Traccar SMS Gateway or SMS Gateway for Android (your own SIM), WhatsApp Cloud API, Twilio |
| Backend | Python, FastAPI, SQLite, Pydantic, httpx, ReportLab (PDFs) |
| Frontend | Next.js 16, React, Tailwind CSS 4, lucide-react icons, Geist and Funnel Display fonts |
| Live form fill | Playwright driving Chrome |
| Building the project | Claude Code (Anthropic) as a coding assistant |

## Install and run (Mac, about 10 minutes)

Needs Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 20+, and Docker Desktop for phone calls.

```bash
# 1. Backend
cd backend
cp .env.example .env          # add at least GEMINI_API_KEY (free) or GROQ_API_KEY
uv run uvicorn bolo.api:app --host 0.0.0.0 --port 8000

# 2. Website and dashboard (new terminal)
cd frontend
cp .env.example .env.local
npm install && npm run dev    # http://localhost:3000

# 3. Voice (new terminal): browser call
cd voice
cp .env.example .env          # STT_ENGINE=groq + GROQ_API_KEY, TTS_ENGINE=edge
uv run --extra mac bot.py     # talk at http://localhost:7860/client

# 4. Phone calls from a real phone (optional)
voice/asterisk/mac/up.sh      # Asterisk in Docker + two phone bots; prints softphone logins
```

On a phone on the same Wi-Fi, install Linphone, add the SIP account from
`voice/asterisk/mac/softphones.txt`, then dial **9595** (applicants), **4444** (organisations) or a
form's code. Run `up.sh` again after changing networks, and `up.sh stop` to stop.

**Demo accounts** (also shown on the sign-in page; they work only as demo accounts):
- Organisations: `admin@swiftdrop.demo`, `admin@nesteasy.demo`, `admin@skillup.demo`, super-admin
  `super@bolo.demo`. Password `bolo-demo`.
- Applicants: `9000000001` and `9000000002`, code `123456`. No real SMS is ever sent to them.

**Tests:** `cd backend && uv run pytest` · `cd voice && uv run pytest` · `cd filler && uv run pytest` ·
`cd frontend && npx tsc --noEmit && npm run lint`. All run offline with fake AI providers.

Linux with an NVIDIA GPU (local Whisper):
```bash
cd voice && uv sync --extra linux
uv run --extra linux bot.py                    # STT_ENGINE=whisper
cd asterisk && docker compose up -d && cd .. && ./run_sip.sh
```
For a real phone number, add a SIP trunk in `voice/asterisk/config/pjsip.conf`.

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

1. Sign in as SwiftDrop on `/login` and open `/dashboard`. Turn on Judge mode.
2. A judge dials **9595** and says "delivery job". Bolo asks for consent, then the questions, and reads
   each answer back.
3. ID step: the judge photographs the demo licence; the screen shows match or mismatch.
4. The judge hangs up mid-form and calls again: "welcome back", then submission, SMS receipt.
5. On the dashboard, set the status to Approved; the applicant gets an SMS. Show `/track` with the reference.
6. Dial **4444** and build a 3-question form by voice; it appears on `/forms` with its own code.

If phones are not on the laptop's Wi-Fi, `scripts/tunnel.sh` (needs `brew install cloudflared`) gives a
public link for the ID step.

## Layout
- `backend/`: FastAPI API, AI provider router and agent, form engine, sign-in, form import, Olostep,
  Crustdata, PDF, SMS
- `voice/`: Pipecat voice bot (speech to text, text to speech), Asterisk config and Mac phone setup
- `frontend/`: landing page, Apply, Organisations, Track, sign-in, My applications, dashboard, Forms,
  backstage, docs
- `filler/`: types confirmed answers into real Tally and Google forms in Chrome
- `forms/`: form definitions (JSON). Add a file here to add a phone form.
- `docs/`: architecture, demo runbook, configuration, API

<p align="center">
  <img src="docs/images/banner.svg" alt="Bolo: any form becomes a phone call" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Homingo%20Hack%20Days-2026-f97316?style=for-the-badge" alt="Homingo Hack Days 2026">
  <img src="https://img.shields.io/badge/Track%20C2-Voice%20is%20the%20interface-0f766e?style=for-the-badge" alt="Track C2">
  <img src="https://img.shields.io/badge/Works%20on-feature%20phones-2563eb?style=for-the-badge" alt="Works on feature phones">
</p>
<p align="center">
  <img src="https://img.shields.io/badge/Python-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white" alt="Next.js 16">
  <img src="https://img.shields.io/badge/Pipecat-voice-7c3aed" alt="Pipecat">
  <img src="https://img.shields.io/badge/Asterisk-SIP-f97316" alt="Asterisk">
  <img src="https://img.shields.io/badge/Gemini%20%C2%B7%20Groq%20%C2%B7%20Claude-AI-4285f4" alt="Gemini, Groq, Claude">
  <img src="https://img.shields.io/badge/Olostep-sponsor-0ea5e9" alt="Olostep">
  <img src="https://img.shields.io/badge/Crustdata-sponsor-8b5cf6" alt="Crustdata">
</p>

# Bolo · Any form becomes a phone call

**Homingo Hack Days 2026 · Track C2: voice is the interface.**

Bolo turns any application form into a phone call. An applicant with only a basic feature phone dials a
number and talks in their own language: Hindi, Hinglish, Tamil, Telugu, Kannada, Malayalam or English.
Bolo asks one question at a time, reads every answer back, fills the form (even a real Tally or Google
form, typed live in the browser), submits it and sends an SMS receipt. Organisations watch calls live,
set each application's status, and the applicant gets an SMS in their language.

| | |
|---|---|
| **Demo video** | [youtu.be/qOaGTNbRIOo](https://youtu.be/qOaGTNbRIOo) |
| **Live site** | [bolo-agent.vercel.app](https://bolo-agent.vercel.app) |
| **Demo organisation websites** | [bolo-farmer-org.vercel.app](https://bolo-farmer-org.vercel.app) · [bolo-demo-org.vercel.app](https://bolo-demo-org.vercel.app) |
| **Demo Tally forms** | [Seed subsidy (tally.so/r/o9Mg11)](https://tally.so/r/o9Mg11) · [Hackathon team (tally.so/r/Vp5DzJ)](https://tally.so/r/Vp5DzJ) |
| **Docs** | [Architecture](docs/ARCHITECTURE.md) · [Configuration](docs/CONFIGURATION.md) · [API](docs/API.md) · [Live demo runbook](docs/DEMO.md) |

## The two demos in the video

| Pasting the website and the Tally link | The farmer's call filling the form |
|---|---|
| <img src="docs/images/gifs/paste-links.gif" alt="Pasting the organisation's website and Tally link into Bolo Forms" width="100%"> | <img src="docs/images/gifs/farmer-call.gif" alt="A Hindi call from a keypad phone filling the seed-subsidy Tally form" width="100%"> |
| **Crustdata checking the seed company** | **The student's call filling the form** |
| <img src="docs/images/gifs/crustdata.gif" alt="Crustdata returning the seed company's official name during the call" width="100%"> | <img src="docs/images/gifs/student-call.gif" alt="A Hinglish call filling the hackathon registration form" width="100%"> |
| **The live dashboard** | **Tracking the application on the phone** |
| <img src="docs/images/gifs/live-dashboard.gif" alt="The organisation dashboard with the live call, English translation and answers turning green" width="100%"> | <img src="docs/images/gifs/track-on-phone.gif" alt="The student tracking the application by its reference number on a phone" width="100%"> |

| | A farmer on a feature phone | A student registering a team |
|---|---|---|
| Organisation (demo) | Hariyali Kisan Sahayata Samiti | Bolo Demo Org |
| Website Olostep reads | [bolo-farmer-org.vercel.app](https://bolo-farmer-org.vercel.app) | [bolo-demo-org.vercel.app](https://bolo-demo-org.vercel.app) |
| Tally form pasted into Bolo | [tally.so/r/o9Mg11](https://tally.so/r/o9Mg11) (seed subsidy, Kharif 2027) | [tally.so/r/Vp5DzJ](https://tally.so/r/Vp5DzJ) (hackathon team) |
| The call | Hindi. "बीज सहायता" finds the form; "अपनी / Own land" options match either language | Hinglish. Email spelled back letter by letter |
| Olostep | "बीज कब मिलेगा?" answered from the website | The prize question answered from the website |
| Crustdata | The seed company's official name, confirmed by the caller | The college's official name, confirmed by the caller |

To try them: sign in at `/login` with one of the demo organisation accounts listed there, press
**Learn** with the website, paste the Tally link under **Add forms from links**, open the form, then
call 9595 from Linphone (option C below).

### What is real, and what the video shows

The first video said "everything is real" while its calls were simulated. That was wrong. This is the
accurate list:

| Part | Status |
|---|---|
| Phone calls through Asterisk from Linphone, the voice bot, Whisper STT, Indian TTS voices | Real, on a laptop (options B and C). Not on the hosted site |
| The agent: consent, one question at a time, read-back, corrections, resume after a drop, AI provider failover | Real, in every call; covered by tests |
| Typing answers into a real Tally or Google form in Chrome | Real, on a laptop (option E) |
| Olostep website answers, Crustdata official names | Real API calls when the keys are set |
| SMS receipts | Real through your own SIM (Traccar); otherwise shown on screen |
| Calls in the first demo video | **Simulated**, with recorded voices. The next video shows uncut Linphone calls |
| A phone number anyone can dial | **Not yet.** Callers need Linphone on the same network as the laptop |
| Hosted site | Website, sign-in, dashboards, forms and tracking. No voice |
| Speed, success rate, time or money saved | See [Measured numbers](#measured-numbers): nothing is claimed beyond what is recorded there |

## Measured numbers

Every call records how long the caller waits on each turn, which AI provider answered, whether it
failed over, how the call ended and which answers were corrected. Staff see these on `/metrics`, each
with the number of calls or turns behind it.

Two more sources, both run by hand:

- **Call evaluation** (`evals/calls/run.py`): AI-played callers in Hindi, Hinglish, Tamil and English,
  including a correction, a vague answer and a refusal, against the real agent. The report gives the
  fields filled correctly, outcomes and latency. The callers are simulated, and audio mode uses clean
  TTS audio, so it is not a measure of real phone calls.
- **Phone vs typed study** ([evals/STUDY.md](evals/STUDY.md)): real people, the same form both ways.

No numbers are published yet: none of these has been run on enough calls. When they are, they go here
with the date, the number of calls and a link to the report in `evals/calls/reports/`.

<p align="center">
  <img src="docs/images/landing.jpg" alt="Bolo landing page" width="49%">
  <img src="docs/images/live-form-fill.jpg" alt="A call filling a Tally-style form live, with Olostep and Crustdata checks" width="49%">
</p>

## How a call flows

```mermaid
flowchart LR
    A["Caller<br/>any phone"]:::caller --> B["Asterisk<br/>9595 · 4444 · form code"]:::phone
    B --> C["Voice bot<br/>Pipecat · Whisper · Indian voices"]:::voice
    C --> D["Bolo agent<br/>consent · questions · read-back"]:::agent
    D --> E["Form filled<br/>PDF · real Tally/Google form"]:::form
    D --> F["SMS receipt<br/>in the caller's language"]:::sms
    D --> G["Organisation dashboard<br/>live call · status"]:::org
    D -. "website facts" .-> H["Olostep"]:::sponsor
    D -. "official names" .-> I["Crustdata"]:::sponsor
    classDef caller fill:#fde68a,stroke:#f59e0b,color:#1c1917
    classDef phone fill:#fed7aa,stroke:#f97316,color:#1c1917
    classDef voice fill:#ddd6fe,stroke:#7c3aed,color:#1c1917
    classDef agent fill:#99f6e4,stroke:#0f766e,color:#1c1917
    classDef form fill:#bbf7d0,stroke:#16a34a,color:#1c1917
    classDef sms fill:#bfdbfe,stroke:#2563eb,color:#1c1917
    classDef org fill:#fecaca,stroke:#dc2626,color:#1c1917
    classDef sponsor fill:#e0f2fe,stroke:#0ea5e9,color:#1c1917
```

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

<p align="center">
  <img src="docs/images/track.jpg" alt="Tracking an application by its reference number" width="70%">
</p>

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

<p align="center">
  <img src="docs/images/dashboard.jpg" alt="Organisation dashboard with a live call, transcript, receipt and status controls" width="100%">
</p>
<p align="center">
  <img src="docs/images/how-it-works.jpg" alt="How it works for organisations" width="49%">
  <img src="docs/images/forms.jpg" alt="Forms page: open or close forms, set each form's phone code, add forms from links" width="49%">
</p>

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

## Setup options

Pick the row that matches what you want to see. Each one builds on the row above it.

| Option | What you get | What you need |
|---|---|---|
| **A. Try it online** | Website, sign-in, dashboards, Forms, Apply, Track | A browser: [bolo-agent.vercel.app](https://bolo-agent.vercel.app) |
| **B. Run it locally, call in the browser** | Everything in A, plus a voice call from your laptop's mic | Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node 20+, one free AI key |
| **C. Call from a real phone** | Dial 9595 from a phone on the same Wi-Fi | B, plus Docker Desktop (Mac) or Docker (Linux), and Linphone or Zoiper on the phone |
| **D. Local speech on a GPU** | Whisper runs on your own NVIDIA GPU | B on Linux with an NVIDIA GPU |
| **E. Fill a real Tally or Google form live** | Chrome types each answer into the form during the call | B, plus Chrome |
| **F. Paper forms** | A scanned form becomes a phone form | B, plus a laptop with an NVIDIA GPU for the OCR service |
| **G. Put it online yourself** | Your own copy of A | Free Render and Vercel accounts |

### A. Try it online

Open [bolo-agent.vercel.app](https://bolo-agent.vercel.app). The sign-in page at `/login` lists the demo
organisation accounts; each one sees only its own demo organisation, and there is no public super-admin.
Calls don't run on the hosted site: they need option B or C.

### B. Run it locally, call in the browser (about 10 minutes)

```bash
# 1. Backend
cd backend
cp .env.example .env          # add at least GEMINI_API_KEY (free) or GROQ_API_KEY, and
                              # BOLO_SUPERADMIN_EMAIL + BOLO_SUPERADMIN_PASSWORD to change the phone line
uv run uvicorn bolo.api:app --host 0.0.0.0 --port 8000

# 2. Website and dashboard (new terminal)
cd frontend
npm install && npm run dev    # http://localhost:3000 (talks to localhost:8000 by default)

# 3. Voice (new terminal)
cd voice
cp .env.example .env          # set STT_ENGINE=groq, GROQ_API_KEY and TTS_ENGINE=edge
uv run --extra mac bot.py     # Mac; on Linux use --extra linux
```

Talk to Bolo at `http://localhost:7860/client`.

**Speech engines** (set in `voice/.env`):

| Setting | Choices | Key needed |
|---|---|---|
| `STT_ENGINE` (listening) | `groq`: hosted Whisper, fast, the easiest start · `mlx`: on an Apple Silicon Mac · `whisper`: on an NVIDIA GPU · `sarvam`: hosted | `GROQ_API_KEY` for groq, `SARVAM_API_KEY` for sarvam |
| `TTS_ENGINE` (speaking) | `edge`: Microsoft Indian voices, free · `azure`: the same voices with your own key · `sarvam`: hosted, all Indian languages · `piper`: offline, no Kannada voice | `AZURE_SPEECH_KEY` for azure, `SARVAM_API_KEY` for sarvam |

**AI providers** (set in `backend/.env`): Bolo tries `LLM_PROVIDERS` in order and skips any without a
key: Gemini, Groq, OpenRouter, then Claude. One free Gemini or Groq key is enough. Several keys can be
given, comma separated. Sponsor tools are optional: `OLOSTEP_API_KEY` for websites and form links,
`CRUSTDATA_API_KEY` for official college and company names. See [Configuration](docs/CONFIGURATION.md)
for every setting.

### C. Call from a real phone

On a Mac, after option B:

```bash
voice/asterisk/mac/up.sh      # Asterisk in Docker + two phone bots; prints softphone logins
```

On a phone on the same Wi-Fi, install Linphone, add the SIP account from
`voice/asterisk/mac/softphones.txt`, then dial **9595** (applicants), **4444** (organisations) or a
form's code. Run `up.sh` again after changing networks, and `up.sh stop` to stop.

For a real phone number, add a SIP trunk in `voice/asterisk/config/pjsip.conf`.

### D. Local speech on a GPU (Linux with NVIDIA)

```bash
cd voice && uv sync --extra linux
uv run --extra linux bot.py                    # STT_ENGINE=whisper
cd asterisk && docker compose up -d && cd .. && ./run_sip.sh
```

### E. Fill a real Tally or Google form live

See [Live form fill: phone + two laptops](#live-form-fill-phone--two-laptops) below.

### F. Paper forms

Run the OCR service from [ocr/README.md](ocr/README.md) on a laptop with an NVIDIA GPU, then set
`OCR_URL` and the same `OCR_TOKEN` in `backend/.env`. On the Forms page, choose "Upload a scanned blank
form" to turn a paper form into a phone form.

### G. Put it online yourself

See [Deploy](#deploy-free-render--vercel-no-card) below.

### Tests

`cd backend && uv run pytest` · `cd voice && uv run pytest` · `cd filler && uv run pytest` ·
`cd frontend && npx tsc --noEmit && npm run lint`. All run offline with fake AI providers.
Security and privacy rules: [docs/SECURITY.md](docs/SECURITY.md).

## Deploy (free: Render + Vercel, no card)

This puts the website, sign-in, dashboards, Forms, Apply and Track online. Phone and browser calls need
a server that can carry call audio (UDP); run calls from a laptop.

1. **Backend on Render.** Render → New → **Blueprint** → choose this repository. It reads `render.yaml`
   and creates `bolo-backend` (free, Singapore). Fill in the empty values:
   - Required: `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OLOSTEP_API_KEY`,
     `CRUSTDATA_API_KEY`. Optional: `ANTHROPIC_API_KEY`. Each can hold several keys, comma separated.
     The service refuses to start if a required key is missing and names the missing ones in its log.
   - `BOLO_PUBLIC_URL`: the service's address, e.g. `https://bolo-backend.onrender.com`
   - `BOLO_CORS`: your Vercel address from step 2 (add it after step 2, then redeploy)
   - `BOLO_SUPERADMIN_EMAIL` and `BOLO_SUPERADMIN_PASSWORD` if you want a super-admin (leave empty for none).
     `BOLO_SERVICE_TOKEN` is generated; give the same value to any voice bot or filler that talks to this
     backend.
2. **Website on Vercel.** Vercel → Add New → Project → this repository, **Root Directory `frontend`**.
   Environment variables:
   - `NEXT_PUBLIC_BOLO_API_URL` = the Render address
   - `NEXT_PUBLIC_BOLO_VOICE_URL` = empty (hides "Call in browser")
3. Open the Vercel address, sign in on `/login`, and check `/apply` and `/track`.

Notes: the free Render service sleeps after 15 minutes idle, so the first visit takes about a minute.
To keep it awake, add a free UptimeRobot HTTP(s) monitor for `<render address>/api/ping` every 5 minutes.
Its disk is reset on each deploy. SMS go out through your own SIM with Traccar's cloud service when
`TRACCAR_SMS_KEY` is set, capped at `SMS_DAILY_LIMIT` (20) a day for the whole site; after that, and
when no key is set, messages are shown on screen. It runs with `BOLO_HOSTED=1`, which needs sign-in on.

## Olostep (sponsor) integration

Set `OLOSTEP_API_KEY` in `backend/.env`. Several keys can be given, comma separated; when one is out of
credits, rejected or rate limited, Bolo moves to the next. The dashboard shows which key is in use.

Olostep is how Bolo learns about the organisation behind each form. It runs only before and after
calls, never while a caller waits (free trial: 500 requests); the dashboard's Olostep panel shows
credits used.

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

**ID photo links from phones off the laptop's Wi-Fi:** `scripts/tunnel.sh` (needs `brew install cloudflared`)
gives a public link for the ID step.

## Brand

| Asset | Use |
|---|---|
| <img src="docs/images/logo/bolo-mark.svg" width="48" alt="Bolo icon"> [`docs/images/logo/bolo-mark.svg`](docs/images/logo/bolo-mark.svg) ([png](docs/images/logo/bolo-mark.png)) | App icon, favicon, form logo |
| <img src="docs/images/logo/bolo-logo.svg" width="180" alt="Bolo logo"> [`docs/images/logo/bolo-logo.svg`](docs/images/logo/bolo-logo.svg) ([png](docs/images/logo/bolo-logo.png)) | Wordmark for slides, form covers, docs |

Colours: teal `#0f766e` / `#14b8a6`, orange `#fb923c`, ink `#1c1917`. The website uses the same icon (`frontend/src/components/BoloMark.tsx`, `frontend/src/app/icon.svg`).

## Layout
- `backend/`: FastAPI API, AI provider router and agent, form engine, sign-in, form import, Olostep,
  Crustdata, PDF, SMS
- `voice/`: Pipecat voice bot (speech to text, text to speech), Asterisk config and Mac phone setup
- `frontend/`: landing page, Apply, Organisations, Track, sign-in, My applications, dashboard, Forms,
  backstage, docs
- `filler/`: types confirmed answers into real Tally and Google forms in Chrome
- `forms/`: form definitions (JSON). Add a file here to add a phone form.
- `docs/`: architecture, configuration, API

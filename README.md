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
uv run uvicorn bolo.api:app --port 8000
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

## Layout
- `backend/` — FastAPI API, Claude agent, form engine, PDF + SMS receipt
- `voice/` — Pipecat voice pipeline, Asterisk config
- `frontend/` — live dashboard
- `forms/` — form schemas (JSON). Add a file here to add a new phone form.
- `evals/`, `docs/` — test calls and pitch material (Day 3)

# Bolo · Live demo runbook

Two laptops and a phone. Laptop 1 faces the judges and shows the real form filling itself; Laptop 2 shows
backstage; the presenter calls from a phone.

## Before the day

- [ ] Make your own copy of the form on Tally or Google Forms (never submit someone else's form).
- [ ] `backend/.env`: at least one AI key; `OLOSTEP_API_KEY`, `CRUSTDATA_API_KEY`; SMS / WhatsApp settings
      if you want receipts to arrive (see [Configuration](CONFIGURATION.md)).
- [ ] Send "hi" from the demo phone to your WhatsApp test number (opens the 24-hour window for the PDF).
- [ ] Pick a college or company name that Crustdata returns as "found" (check on backstage).
- [ ] `backend/.env`: `BOLO_SUPERADMIN_EMAIL` and `BOLO_SUPERADMIN_PASSWORD` (12+ characters). Only the
      super-admin can pick the phone line's form and language. Sign in with it on Laptop 1.
- [ ] If the voice bot or filler runs on another machine than the backend, set the same
      `BOLO_SERVICE_TOKEN` in all three `.env` files.
- [ ] Do one full rehearsal call with your own voice.

## Setup (Laptop 1)

```bash
# backend, open to Laptop 2 on a private network
cd backend
BOLO_LAN_DASHBOARD=1 BOLO_CORS=http://localhost:3000,http://<laptop1-ip>:3000 \
  uv run uvicorn bolo.api:app --host 0.0.0.0 --port 8000

# web pages
cd frontend && NEXT_PUBLIC_BOLO_API_URL=http://<laptop1-ip>:8000 npm run dev

# voice (Mac browser call as backup; Linux box for phone calls, see README)
cd voice && uv run --extra mac bot.py

# real-form typing
cd filler && uv run python -m filler
```

1. Open `http://localhost:3000/dashboard`, paste your form link, press Create. Check the message:
   "Answers will be typed into the real form".
2. Tick "Let Bolo press Submit" (your own form only).
3. Pick the greeting language, or "Caller chooses".

## Laptop 2

Open `http://<laptop1-ip>:3000/backstage` full screen.

## The phone

Free, no SIM: Linphone or Zoiper on the same Wi-Fi, SIP account user `6001`, password from
`voice/asterisk/config/pjsip.conf`, domain = the Asterisk machine's IP. Dial `9595`.
Backup: the browser call at `http://localhost:7860/client/` on Laptop 1.

## Script (about 5 minutes)

1. **Problem (30 s).** Hundreds of millions have a phone but cannot fill a web form.
2. **Paste a link (30 s).** Show the form imported with its questions and branches.
3. **The call (2.5 min).** Speak Hinglish. Judges watch the form fill on Laptop 1 and the pipeline on Laptop 2.
   Correct one answer mid-way to show the retype. Say a college name to show the Crustdata check.
4. **Finish (30 s).** Bolo reads the reference, the form is submitted, the SMS and WhatsApp PDF arrive.
5. **Under the hood (1 min).** Backstage: self-hosted voice, AI router failover, Olostep, Crustdata.

## Recording the demo video

The first video showed simulated calls and said everything was real. The next one must not.

- Record **real Linphone calls only**, uncut, with the phone's screen or audio and Laptop 1 in the same shot.
- Keep a clock on screen (the menu bar is enough) so cuts would show.
- Show `/metrics` at the end with the call you just made counted in it.
- If any part is staged or replayed, put "simulated" on screen while it plays.
- Say what does not work yet: no public phone number, no voice on the hosted site.

## If something goes wrong

| Symptom | Fix |
|---|---|
| Long pauses | Free AI tier rate limit; `curl localhost:8000/api/llm`, add a second key or provider |
| Form does not open on Laptop 1 | Is the filler running? It follows calls on imported forms only |
| A box shows "not found" | The caption says why (often a required question on the page is empty) |
| Phone cannot reach Asterisk | Same Wi-Fi? Correct IP in the softphone? Use the browser call |
| Receipt not on the phone | No SMS / WhatsApp settings: receipts show on the dashboard instead |

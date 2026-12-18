# Bolo upgrade plan (after Homingo Hack Days judging)

Status (2026-12-17): **approved in part.** Phases 1, 3 and 4 are built. Phase 2 (voice in the
browser) was dropped: the demo uses Linphone calls through Asterisk on a laptop, recorded uncut.

| Item | State |
|---|---|
| No public super-admin; tokens on call endpoints; nothing stored before consent; live-call cap | Done, tested (`backend/tests/test_security.py`) |
| Turn timing (voice bot and backend), outcomes, corrections, `/metrics` page | Done, tested |
| Call evaluation harness and nightly workflow | Done; **not yet run** (needs AI keys) |
| Phone vs typed study | Protocol written (`evals/STUDY.md`); needs real people |
| Real / local / simulated table, `docs/SECURITY.md`, runbook for an honest recording | Done |
| New demo video of real Linphone calls | To record |
| Nightly reset of demo organisation data | Not done (listed in SECURITY.md as a gap) |
| Public phone number, browser voice | Not planned for now |

## What the judges said

| Kept | To fix |
|---|---|
| Real SIP calling, provider failover, read-back, resume after drops | Video says "everything is real" but shows recorded simulations |
| Tally and Google forms filled in a browser; OCR for paper forms | Hosted demo has no voice; call success, latency and savings are not measured |
| Tests for failover, consent and form changes | Public super-admin login; call endpoints have no auth; caller data stored before consent |

## What the code shows (checked, not guessed)

- `backend/bolo/accounts.py:20` puts `super@bolo.demo` in `DEMO_STAFF`, and `GET /api/auth/demo` hands
  out its password (`bolo-demo`) to anyone. On the hosted site that account can change the shared line,
  see every organisation's calls and read backup status.
- `POST /api/calls`, `/greet`, `/turn`, `/end`, `/typed`, `/opened`, `/brief` take no token
  (`backend/bolo/api.py:1113-1440`). Anyone who can reach the backend can start calls (spending LLM
  credit), inject turns into a live call, or mark a form as submitted. Call ids leak through the
  public WebSocket events for the active form.
- `start_call` runs `state.store.add(s)` before the agent says a word: the caller's phone number,
  language and a snapshot go to SQLite (and then to the R2 backup) before consent. The tools are
  gated (`NEEDS_CONSENT`), the storage is not. Live transcripts are also published to the dashboard
  before consent.
- The frontend has no microphone code at all (`getUserMedia`, WebRTC, Web Speech: none). The hosted
  site can only show dashboards; `render.yaml` says so.
- There is no metrics table, no latency timing and no evaluation of whole calls. `evals/` holds one
  note about STT hints.

## Plan

Ordered by what costs the most credibility if left alone. Estimates are for one person.

### Phase 1. Security and consent (P0, about 2 days)

1. **No public super-admin.**
   - Remove `super@bolo.demo` from `DEMO_STAFF`. The super-admin comes only from
     `BOLO_SUPERADMIN_EMAIL` and `BOLO_SUPERADMIN_PASSWORD_HASH` (scrypt hash, set as a Render secret).
     No hash set: no super-admin exists.
   - `/api/auth/demo` never lists a super-admin and returns nothing when `BOLO_DEMO_ACCOUNTS=0`.
   - Demo organisation logins stay public (judges need them), but they can only see the demo
     organisations, their data is fake and reset every night, and they cannot set webhooks to outside
     hosts or change the shared line.
   - Rotate the demo password and remove it from the README; the login page shows it only when
     demo mode is on.
2. **Every call endpoint authenticated.**
   - Machine clients (voice bot, filler, OCR service) send `Authorization: Bearer $BOLO_SERVICE_TOKEN`.
     The backend refuses to start in hosted mode without it.
   - `POST /api/calls` returns a short-lived **call token** (HMAC over `call_id` and expiry). Only that
     token, a service token or staff of the form's organisation may call `/greet`, `/turn`, `/end`,
     `/typed` or open `/ws/calls/{id}`.
   - Rate limit `POST /api/calls` per IP and per caller number; cap concurrent calls.
   - Strip call ids from public WebSocket events.
3. **Nothing stored before consent.**
   - The session lives only in memory until the caller agrees. `store.add` moves to the consent step.
   - Refusal or hang-up before consent: the session is dropped; only an anonymous counter
     (form, language, "declined" or "dropped before consent", date) is kept for metrics.
   - The dashboard shows "waiting for consent" without the transcript until the caller agrees.
   - The resume lookup by caller number stays read-only before consent (it already imports nothing).
4. **Tests** for each: super-admin not creatable from demo, each call endpoint returns 401/403
   without the right token, a call refused at consent leaves no row in `calls` and nothing in the
   backup, transcript not broadcast before consent.

### Phase 2. Voice on the hosted site (P1, about 3 to 4 days)

Recommended: **"Call from your browser" over a WebSocket, through the same Pipecat pipeline as the
phone line.**

- The page records the microphone (`getUserMedia`, 16 kHz PCM) and streams it over WSS to a voice
  service that runs `voice/bot.py` with Pipecat's WebSocket transport instead of SIP. STT (Groq
  Whisper), the agent and TTS (edge-tts) are unchanged, so the judges hear the real pipeline, not a
  browser imitation.
- Works over TCP and HTTPS, so it runs on Render or Fly.io without UDP.
- A live transcript and the form filling in beside the call, as on the dashboard.

Rejected options, and why:
- **Browser Web Speech API** for STT and TTS: quick, but recognition is Chrome-only, weak for Tamil,
  Telugu, Kannada and Malayalam, and it would be a different system from the phone line. It would
  repeat the "demo is not the real thing" problem.
- **A real Indian phone number** (Exotel, Plivo, Twilio): the honest end goal, but Indian numbers need
  business KYC and take days to weeks. Keep it as a stretch item; start the KYC now if you want it.

Risks to settle before building:
- Render's free tier sleeps and cold-starts in about 50 seconds; a judge will give up first. Use a paid
  instance (about $7 a month) or Fly.io with one machine kept warm.
- Groq and Gemini free quotas will not survive many judges calling at once. Cap concurrent browser
  calls (for example 3) and show a queue message instead of failing mid-call.
- Echo: no echo cancellation on laptop speakers causes the bot to hear itself. Use the browser's
  `echoCancellation` constraint and push-to-talk as a fallback.

### Phase 3. Measure the claims (P1, about 3 days)

1. **Instrument every call.** A `metrics` table, one row per turn and one per call:
   end-of-speech to first audio byte, split into STT, LLM (first token) and TTS (first byte);
   provider used and failovers; fields asked, corrected, confirmed; outcome (submitted, abandoned,
   declined consent, handed to a human); call length.
2. **Metrics page** (`/dashboard/metrics`, staff of the organisation, super-admin for all): completion
   rate, p50 and p95 turn latency, failovers, top fields that need correcting, per language.
3. **Repeatable call evaluation** (`evals/calls/`): scripted caller personas (farmer in Hindi, student in
   Hinglish, one per other language, plus hard cases: noisy line, wrong answer then correction, hang-up
   and resume). Each persona's lines are turned into audio with TTS and fed through the real pipeline.
   The report compares the submitted form against the persona's true answers: field accuracy,
   completion rate, turns per field, latency. Run it in CI on a small set and nightly on the full set;
   commit the report.
4. **Savings: measure, do not claim.** We cannot measure money saved without a partner organisation.
   What we can measure honestly: cost per completed application (API usage per call, logged), and time
   to complete a form by phone against the same form typed on a website, with 5 to 10 real people.
   Publish the numbers whatever they are, with the sample size.

### Phase 4. Honest demo and docs (P0 for the next submission, about 1 day plus recording)

- Record a new video of **real calls only**: a Linphone or keypad-phone call through Asterisk, and a
  browser call on the hosted site, uncut, with the screen showing timestamps and the dashboard
  updating. Where something is simulated, a caption says so on screen.
- Replace "everything is real" with a table: real / real but local only / simulated.
- README: add the measured numbers from Phase 3 with dates and sample sizes; remove the demo password.
- `docs/SECURITY.md`: who can call what, the consent flow, data retention, how to report a problem.

## Order and timeline

| Week | Work |
|---|---|
| 1 | Phase 1 (security and consent) and its tests; Phase 3 step 1 (instrumentation) |
| 2 | Phase 2 (browser voice) and deploy on a warm instance; Phase 3 steps 2 and 3 |
| 3 | Phase 3 step 4 with real people; Phase 4 video and docs |

## Critique of this plan

- The browser call is the biggest risk: it is new real-time code, and a laggy browser demo is worse
  than none. If week 2 slips, ship Phase 1, 3 and 4 and say plainly that voice needs the local setup.
- The evaluation feeds synthetic TTS audio, which is cleaner than a real phone line. It measures the
  logic and latency, not real-world speech accuracy; the report must say that.
- "Works on feature phones" is still only true with a SIP trunk that nobody outside the team can dial.
  Until a real number exists, do not lead with that claim.
- Keeping public demo staff logins is a trade-off for judging. If judges are given logins privately,
  turn `BOLO_DEMO_ACCOUNTS` off on the hosted site.

## Decisions needed

1. Browser voice through the real Pipecat pipeline (recommended), or the quicker Web Speech API?
2. Keep public demo organisation logins (scoped and reset nightly), or hand judges private logins?
3. Hosting budget: a paid warm instance (about $7 a month) for the voice demo?
4. Start KYC for a real Indian phone number now?

# Bolo · Configuration

Copy `backend/.env.example` to `backend/.env` and `voice/.env.example` to `voice/.env`. Put real keys only in
`.env` files; they are git-ignored. Restart the backend after changes.

## Backend (`backend/.env`)

| Setting | Purpose |
|---|---|
| `LLM_PROVIDERS` | AI providers in order, e.g. `gemini,groq`. Entries can be `provider:model`. |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY` | AI keys; several per provider, comma separated. |
| `LLM_TRANSLATE_PROVIDERS` | Cheaper providers for the dashboard's English translation. |
| `OLOSTEP_API_KEY` | Website reading: paste a link, website knowledge, openings watch, online checks. Several keys rotate. |
| `CRUSTDATA_API_KEY` | Official college / company names. Several keys rotate. |
| `SMS_PROVIDERS` | Receipt channels in order: `android,whatsapp,twilio,log`. |
| `SMS_DAILY_LIMIT` | Most real messages per day for the whole site (India time); after that they are shown on screen. Unset = no cap. Use it on public deployments. |
| `TRACCAR_SMS_URL`, `TRACCAR_SMS_KEY` | Traccar SMS Gateway: local address and token, or `https://www.traccar.org/sms/` with the cloud token. |
| `RECEIPT_MODE` | `first` stops at the first channel that works; `all` sends SMS and WhatsApp. |
| `RECEIPT_PDF` | `1` (default) sends the filled form PDF on WhatsApp; `0` turns it off. |
| `ANDROID_SMS_URL`, `ANDROID_SMS_USER`, `ANDROID_SMS_PASS` | SMS Gateway for Android, local server mode. Real SMS from your own SIM, reaches feature phones. |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp Cloud API (a free Meta test number works). |
| `WHATSAPP_TEMPLATE`, `WHATSAPP_TEMPLATE_LANG` | Approved template for messages outside the 24-hour window. |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` | Twilio SMS. |
| `ALERT_TO`, `ALERT_CHANNELS` | Staff numbers alerted on new applications, handoffs and ID mismatches. |
| `BOLO_PUBLIC_URL` | Address phones use for ID-photo links (LAN IP or tunnel). |
| `BOLO_LAN_DASHBOARD` | `1` opens staff pages and APIs to other devices. Private networks only. |
| `BOLO_CORS` | Browser origins allowed to call the API (default: the local dashboard). |
| `BOLO_WATCH_MINUTES` | Background openings check; off unless set, minimum 30. |
| `BOLO_CALLBACK_TRUNK`, `BOLO_CALLBACK_MAP` | Missed-call callbacks through a paid trunk. |
| `BOLO_AUTH` | `1` (default) staff pages need sign-in; `0` treats every request as the super-admin (local testing only). |
| `BOLO_REQUIRE_CONSENT` | `1` (default) Bolo asks for spoken consent before the first question. Until the caller agrees the call lives only in memory: no number, transcript or answers go to the database or the backup, and staff see "waiting for the caller to agree". A refusal or hang-up keeps only an anonymous stub (form, language, date, `consent_outcome`). |
| `BOLO_SUPERADMIN_EMAIL`, `BOLO_SUPERADMIN_PASSWORD` | The only way to have a super-admin (password at least 12 characters, stored hashed; changing it signs the old sessions out). Not set: there is no super-admin. |
| `BOLO_SERVICE_TOKEN` | Shared secret for machine clients: the voice bot, the filler and `scripts/tunnel.sh` send it as a bearer token to run calls. Required whenever they reach the backend over a network. On a laptop (`BOLO_HOSTED` not set) requests from the same machine that did not come through a tunnel are trusted without it. |
| `BOLO_MAX_LIVE_CALLS` | Calls allowed at once (default `20`); more get HTTP 429. |
| `OCR_URL`, `OCR_TOKEN` | Paper forms. The address of `bolo-ocr` (PaddleOCR on a GPU laptop on the local network, see `ocr/README.md`), e.g. `http://192.168.1.20:8090`, and its shared secret. Unset or unreachable: the paper buttons are hidden and the paper API answers 503. |
| `BACKUP_URL`, `BACKUP_ENDPOINT`, `BACKUP_KEY_ID`, `BACKUP_SECRET` | Survive redeploys on a wiped disk (Render free). `BACKUP_URL=s3://bucket/prefix` (Cloudflare R2 or any S3 store; endpoint and keys from the R2 dashboard) or `file:///folder`. Every `BACKUP_INTERVAL_S` seconds (default 120) a snapshot of the database, the `forms/` folder and the SMS counter is uploaded if anything changed, and once more on shutdown. On boot it is restored only when the database is empty or demo-only. Status: `GET /api/backup` (super-admin). |
| `BOLO_RETENTION_DAYS` | Applications are wiped this many days after their last activity (end of call or last staff decision); only a "deleted" stub stays. Default `180`; `0` keeps everything. Every staff view, PDF download, status change and delete is recorded in the access log (`/api/access-log`, and "Opened by" on each application). |
| Send applications (no env needed) | Per form on the Forms page: **Send to** a webhook URL or a Google Sheet. Each submitted application is POSTed as JSON (answers by question, flags, duplicates), signed with `X-Bolo-Signature: sha256=<HMAC of the body>`, retried 3 times. Targets are kept in `forms/.webhooks.json` (git-ignored). On hosted servers only public `https://` addresses are accepted. |
| `BOLO_DEMO_ACCOUNTS` | `1` (default) demo staff, demo numbers and code `123456` work; set `0` on any real deployment. |
| `BOLO_DEMO_DATA` | `1` (default) adds sample applications for the demo applicant numbers on start. |
| `BOLO_PHONE` | The shared Bolo number shown on the Apply page. |
| `BOLO_HOSTED` | `1` on a host like Render: requests come through its proxy, so the network rule is off and sign-in protects staff pages (startup fails if `BOLO_AUTH=0`, or if any of `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OLOSTEP_API_KEY`, `CRUSTDATA_API_KEY` is missing; `ANTHROPIC_API_KEY` is optional). |
| `BOLO_APPLICANT_LINE`, `BOLO_ORG_LINE` | The applicant and organisation numbers (default `9595` and `4444`). |

## Voice (`voice/.env`)

| Setting | Purpose |
|---|---|
| `STT_ENGINE` | `groq` (hosted Whisper large-v3-turbo, fast), `mlx` (Mac, local), `whisper` (NVIDIA GPU), `sarvam`. `GROQ_API_KEY` for groq. |
| `TTS_ENGINE` | `edge` (Microsoft Indian male voices, no key), `piper` (local), `azure`, `sarvam`. |
| `BOLO_VAD_STOP_SECS` | Silence before Bolo replies (phone default 0.5 s, browser 0.2 s). |
| `TTS_ENGINE=azure`, `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` | Microsoft neural voices, Indian and male, one per language (`AZURE_VOICES` to override). |
| `BOLO_API_URL` | Backend address (default `http://localhost:8000`). |
| `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE` | Tune local Whisper (`mlx` or `whisper`). |
| `PIPER_VOICES` | Piper voices per language (male voices). |
| `SIP_DOMAIN`, `SIP_USER`, `SIP_PASS`, `SIP_TRANSPORT` | The bot's account on Asterisk. |
| `BOLO_GREETING_LANGUAGE`, `BOLO_DEFAULT_LANG` | Greeting language when the dashboard does not set one. |

## Filler and dashboard

- `filler`: `BOLO_API_URL` if the backend is on another machine.
- `frontend`: `NEXT_PUBLIC_BOLO_API_URL` when the dashboard is opened from another device.

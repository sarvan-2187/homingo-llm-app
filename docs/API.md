# Bolo · API

The backend serves JSON on port 8000. FastAPI's interactive reference is at `http://localhost:8000/docs`.
Staff endpoints answer only localhost unless `BOLO_LAN_DASHBOARD=1`; photo-upload pages (`/u/...`) are open
to phones on the network.

## Sign-in and applicants

| Endpoint | Who | Purpose |
|---|---|---|
| `POST /api/auth/staff/login` | anyone | `{email, password}` -> `{token, role, org_id, org_name}` |
| `POST /api/auth/applicant/code` | anyone | Send a one-time code by SMS (demo numbers: none sent). 503 if no SMS channel. |
| `POST /api/auth/applicant/login` | anyone | `{phone, code}` -> `{token, phone}` |
| `GET /api/auth/me`, `POST /api/auth/logout`, `GET /api/auth/demo` | | Current user, sign out, demo accounts |
| `GET /api/public/directory` | anyone | Organisations, open forms, each form's phone code, the applicant and organisation lines |
| `GET /api/me/applications`, `GET /api/me/applications/{id}/pdf` | applicant | Own applications only |
| `POST /api/me/delete` | applicant | Without `code`: sends a code. With `code`: deletes everywhere. |
| `PUT /api/calls/{id}/status` | staff | `{status, reason?}`; texts the applicant |
| `PUT /api/forms/{id}/listed` | staff | Open or close a form on the menu and Apply page |
| `PUT /api/forms/{id}/code` | staff | `{code}`: the 4-digit number callers dial for this form |
| `GET /api/public/track/{reference}` | anyone | Status by SMS reference: organisation, form, status, timeline. No answers |
| `GET /api/calls/{id}/brief` | voice bot, staff | form, status, language, pace (no answers) |

Staff routes take `Authorization: Bearer <token>`; WebSockets take `?token=`. Staff see only their organisation.
Changing the shared line (`PUT /api/active-form`, `/api/active-language`) is super-admin only.

**Running calls.** `POST /api/calls`, `/greet`, `/turn`, `/end`, `/brief` and `POST /api/builder/calls` take
either the service token (`Authorization: Bearer $BOLO_SERVICE_TOKEN`: the voice bot) or a staff token.
Staff start typed test calls only on their own organisation's forms, and any `caller` they send is
dropped. `/typed`, `/timing` and `/api/missed-call` take only the service token. On a laptop
(`BOLO_HOSTED` not set) a request from the same machine that did not come through a tunnel counts as
the service. More than `BOLO_MAX_LIVE_CALLS` live calls get 429.

## Calls

| Method and path | Body | What it does |
|---|---|---|
| `POST /api/calls` | `{form_id?, caller?, channel?, greeting_language?}` | Start a call; resumes an unfinished one for a known caller number (after the caller agrees). Until the caller agrees, the snapshot has `awaiting_consent: true`, no `caller` and no transcript, and nothing is written to the database. |
| `POST /api/calls/{id}/greet` | | Streams the greeting text. |
| `POST /api/calls/{id}/turn` | `{text, lang?}` | Streams the agent's reply to what the caller said. |
| `POST /api/calls/{id}/end` | | End the call. |
| `GET /api/calls` · `GET /api/calls/{id}` | | Call list / one call snapshot (fields, transcript, receipt, checks). |
| `GET /api/calls/{id}/pdf` | | Filled form as PDF (works for past calls too). |
| `POST /api/calls/{id}/officer` | `{action: "reverify", field_id}` or `{action: "say", text}` | Staff steer a live call. |
| `POST /api/calls/{id}/typed` | `{status, field_id?, detail?}` | The filler reports what it typed into the real form. |
| `POST /api/calls/{id}/timing` | `{stt_ms?, first_text_ms?, first_audio_ms?, kind?}` | The voice bot's timing of one turn, from the end of the caller's speech. |
| `GET /api/metrics?days=30` | | Staff: consent and completion rates, call outcomes, p50/p95 waits, failovers, by language, most corrected answers. Each with its sample size. |
| `DELETE /api/calls/{id}` | | Remove a call record. |

## Forms

| Method and path | What it does |
|---|---|
| `GET /api/forms` · `GET /api/forms/{id}` | Forms and their questions (imported forms include `target`). |
| `POST /api/forms/from-url` `{url, organisation?}` | Tally / Google link: import with live typing. Other pages: build a form with Olostep. |
| `PUT /api/forms/{id}/target` `{allow_submit}` | Allow or stop Submit on an imported real form. |
| `GET /api/forms/{id}/pdf` · `GET /api/forms/{id}/hints` | Blank PDF; speech-recognition hints. |
| `POST /api/forms/{id}/learn` `{urls?}` · `GET /api/forms/{id}/knowledge` | Website knowledge for caller questions. |
| `PUT /api/forms/{id}/watch` `{url}` · `POST /api/forms/{id}/watch/check` | Openings watch. |
| `GET/PUT /api/active-form` · `GET/PUT /api/active-language` | What the phone line asks, and in which language. |
| `POST /api/builder/calls` | Start a "build a form by talking" call. |

## Status and misc

| Method and path | What it does |
|---|---|
| `GET /api/health` | Backend up, number of live calls. |
| `GET /api/llm` | AI providers, models, cooldowns. |
| `GET /api/olostep` · `GET /api/crustdata` | Partner usage: requests, credits, keys in use (counts only). |
| `GET/POST /api/missed-call?number=` | Asterisk reports a missed call; schedules a callback. |
| `GET/PUT /api/public-url` | Address used in ID-photo links. |

## Events (WebSocket)

`/ws` streams every call's events; `/ws/calls/{id}` one call's. Each event is JSON with `type` and `call_id`:
`call_started`, `transcript`, `translation`, `language`, `field`, `lookup` (Crustdata), `typed` (filler),
`doc_link`, `doc_check`, `submitted`, `receipt`, `handoff`, `ended`, `llm`, `web_checks`, `org_info`, `error`.

## Phone lines

`POST /api/calls` takes `dialed`: `9595` (applicants: Bolo asks what they want), `4444` (organisations:
build a form by voice), or a form's code. Asterisk passes the dialled number to the bot in the
`X-Bolo-Dialed` header.

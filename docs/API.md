# API

The backend serves JSON on port 8000. FastAPI's interactive reference is at `http://localhost:8000/docs`.
Staff endpoints answer only localhost unless `BOLO_LAN_DASHBOARD=1`; photo-upload pages (`/u/...`) are open
to phones on the network.

## Calls

| Method and path | Body | What it does |
|---|---|---|
| `POST /api/calls` | `{form_id?, caller?, channel?, greeting_language?}` | Start a call; resumes an unfinished one for a known caller number. |
| `POST /api/calls/{id}/greet` | | Streams the greeting text. |
| `POST /api/calls/{id}/turn` | `{text, lang?}` | Streams the agent's reply to what the caller said. |
| `POST /api/calls/{id}/end` | | End the call. |
| `GET /api/calls` · `GET /api/calls/{id}` | | Call list / one call snapshot (fields, transcript, receipt, checks). |
| `GET /api/calls/{id}/pdf` | | Filled form as PDF (works for past calls too). |
| `POST /api/calls/{id}/officer` | `{action: "reverify", field_id}` or `{action: "say", text}` | Staff steer a live call. |
| `POST /api/calls/{id}/typed` | `{status, field_id?, detail?}` | The filler reports what it typed into the real form. |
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

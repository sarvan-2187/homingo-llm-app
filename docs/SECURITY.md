# Bolo · Security and privacy

What protects callers' data, who can do what, and what is still missing.

## Who can do what

| Who | How they prove it | What they can do |
|---|---|---|
| Anyone | nothing | Public pages: directory, Apply, Track by reference (status only, no answers), sign-in |
| Applicant | SMS one-time code | See and download their own applications, delete their data |
| Organisation staff | email and password | Their own organisation's forms, calls, applications, metrics and access log. Typed test calls on their own forms |
| Super-admin | `BOLO_SUPERADMIN_EMAIL` / `BOLO_SUPERADMIN_PASSWORD` | Everything, including the shared phone line and backup status. There is no demo super-admin |
| Voice bot, filler, tunnel script | `BOLO_SERVICE_TOKEN` (or, on a laptop, being on the same machine) | Start and run calls, report typed answers and turn timings, set the public address |

- Passwords are stored as salted scrypt hashes. Changing the super-admin password signs its sessions out;
  removing the setting removes the account.
- A database restored from a backup made before this change still contained the old public
  super-admin; it is deleted at start-up.
- Staff test calls never carry a caller number, so nobody can pick up a stranger's unfinished
  application by sending their number.
- On a laptop the backend answers only this machine, except the ID-photo pages and public pages
  (`BOLO_LAN_DASHBOARD=1` opens the dashboard to the local network). Requests that came through a
  tunnel are never treated as this machine.
- At most `BOLO_MAX_LIVE_CALLS` calls run at once, so a flood of calls cannot spend all the AI credit.

## Consent

1. Bolo first says who will receive the answers and asks the caller to agree.
2. Until they agree, the call exists only in the backend's memory. Nothing about it (number,
   transcript, answers) is written to the database, and so nothing reaches the backups. Staff see the
   call as "waiting for the caller to agree", without the number or the transcript.
3. If the caller says no, hangs up first, or only checks a status on the shared line, only an
   anonymous stub is kept: form, language, date and why (`consent_outcome`). It is what the metrics
   count.
4. An unfinished earlier application from the same number is offered back only after the caller agrees.

## Keeping and deleting data

- Applications are wiped `BOLO_RETENTION_DAYS` (180) days after their last activity.
- Callers can say "mera data hata do" on a call, or use `/me`; deletion is confirmed with an SMS code.
- ID photos are deleted as soon as the name and date of birth are checked.
- Every staff view, download, decision and deletion is in the access log.
- Metrics hold call ids and timings only: no numbers, words or answers.

## Known gaps

- Demo organisation logins are public on the hosted site, for judging. Their data is made up, but they
  are not reset automatically. Turn them off with `BOLO_DEMO_ACCOUNTS=0` on any real deployment.
- No rate limit per caller number yet, only the cap on calls at once.
- The local network mode (`BOLO_LAN_DASHBOARD=1`) shows live call data to every device on the network.
  Use it on a private network only.
- Asterisk's SIP accounts in `voice/asterisk/config/pjsip.conf` are for a local demo. Change the
  passwords before exposing Asterisk beyond your own Wi-Fi.

## Reporting a problem

Open a GitHub issue without the details and ask for a contact, or write to the maintainers privately.
Please do not test against the hosted site with real personal data.

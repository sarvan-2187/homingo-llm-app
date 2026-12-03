#!/usr/bin/env bash
# Phone calls on a Mac: Asterisk in Docker Desktop + the Bolo SIP bot on the Mac.
# Phones (Linphone/Zoiper) and this laptop must be on the same network, e.g. the SMS phone's hotspot.
#   voice/asterisk/mac/up.sh            # start (or restart after changing network)
#   voice/asterisk/mac/up.sh stop
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
AST="$HERE/.."
VOICE="$AST/.."

if [[ "${1:-}" == "stop" ]]; then
  pkill -f "bot.py -t sip" || true
  (cd "$AST" && docker compose -f docker-compose.yml -f docker-compose.mac.yml down)
  exit 0
fi

IP="${BOLO_LAN_IP:-$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)}"
[[ -n "$IP" ]] || { echo "No network address found. Join the hotspot first, or set BOLO_LAN_IP."; exit 1; }

# Passwords: generated once, kept in this gitignored file (softphone logins are listed there too).
SECRETS="$HERE/secrets.env"
if [[ ! -f "$SECRETS" ]]; then
  {
    echo "BOT_PASS=$(openssl rand -hex 8)"
    echo "PASS_6001=$(openssl rand -hex 6)"
    echo "PASS_6002=$(openssl rand -hex 6)"
  } > "$SECRETS"
  chmod 600 "$SECRETS"
fi
# shellcheck disable=SC1090
source "$SECRETS"

# pjsip.conf with real passwords and this laptop's address advertised (Docker hides the container's own).
awk -v b="$BOT_PASS" -v p1="$PASS_6001" -v p2="$PASS_6002" -v ip="$IP" '
  /^password=CHANGE_ME/ { n++; sub(/CHANGE_ME.*/, n==1 ? b : (n==2 ? p1 : p2)) }
  /^allow=ulaw,alaw,g722/ { print "allow=g722,ulaw,alaw  ; wideband first"; next }
  { print }
  /^bind=0\.0\.0\.0:5060/ { print "external_media_address=" ip; print "external_signaling_address=" ip }
  /^\[bolo\]\(aor-single\)/ { print "max_contacts=2       ; two bots, so one is always ready"; print "remove_existing=no" }
  /^\[bolo\]\(endpoint-basic\)/ { print "rewrite_contact=no  ; reach the bot at its real address, not Docker'"'"'s gateway" }
' "$AST/config/pjsip.conf" > "$HERE/pjsip.conf"

(cd "$AST" && docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d --force-recreate)

cat > "$HERE/softphones.txt" <<TXT
Linphone / Zoiper account (phone on the same network as this laptop)
  Server / domain: $IP   (UDP, port 5060)
  User 6001  password $PASS_6001   (shows as caller 9876543210)
  User 6002  password $PASS_6002   (shows as caller 9123456780)
Dial 9595 to apply (Bolo asks what for), 4444 as an organisation (build a form by voice),
a form's 4-digit code for that form directly (codes on the Apply page). Dial 200 for a missed-call callback.
TXT
echo "Asterisk up on $IP. Softphone logins: $HERE/softphones.txt"

# The SIP bot holds one call per process: restart it after every call.
pkill -f "bot.py -t sip" || true
cd "$VOICE"
# pipecat's runner reloads voice/.env over the environment, so the SIP lines are written there.
set_env() {  # set_env KEY VALUE: replace the line in voice/.env, or add it
  if grep -q "^$1=" .env 2>/dev/null; then
    awk -v k="$1" -v v="$2" 'index($0, k"=")==1 { print k"="v; next } { print }' .env > .env.tmp && mv .env.tmp .env
  else
    echo "$1=$2" >> .env
  fi
}
set_env SIP_DOMAIN "$IP"
set_env SIP_USER bolo
set_env SIP_PASS "$BOT_PASS"
set_env SIP_NET_INTERFACE "$IP"
set_env SIP_TRANSPORT udp
set_env SIP_STUN_SERVER off                       # local network: advertise the real address, not a STUN one
set_env SIP_AUDIO_CODECS "G722/16000/1,PCMU/8000/1"  # wideband first: clearer speech for Whisper
set_env SIP_JITTER_BUFFER "adaptive:60-200"        # smooth out late packets instead of dropping them
run_bot() {  # one call per process: restart after every call
  while true; do
    uv run --extra mac --extra sip bot.py -t sip -d || echo "bot $1 exited with $?"
    sleep 1
  done
}
run_bot 1 &
sleep 6     # let the first finish loading before the second starts
run_bot 2

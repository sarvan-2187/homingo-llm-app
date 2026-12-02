#!/usr/bin/env bash
# Keep a SIP bot registered to Asterisk. The direct SIP runner holds one call per
# process, so restart it after every call. Linux phone box only.
set -u
cd "$(dirname "$0")"
while true; do
  uv run --extra linux bot.py -t sip -d || echo "bot exited with $?"
  sleep 1
done

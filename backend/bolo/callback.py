"""Missed call to apply: the caller rings and hangs up (free for them); Bolo calls back.

Asterisk notifies us (CURL from the dialplan); we drop an Asterisk call file into its spool directory,
which makes Asterisk dial the caller and connect them to the bot (internal, extension 100).
Test numbers map to softphone endpoints (BOLO_CALLBACK_MAP). Calling real numbers through a trunk
costs money, so it only happens when BOLO_CALLBACK_TRUNK=1.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path

DEFAULT_SPOOL = Path(__file__).resolve().parents[2] / "voice" / "asterisk" / "spool"


class CallbackRefused(ValueError):
    pass


def _ten_digits(number: str) -> str:
    digits = "".join(ch for ch in number if ch.isdigit())
    return digits[-10:]


def endpoint_map() -> dict[str, str]:
    try:
        return json.loads(os.getenv("BOLO_CALLBACK_MAP", "{}"))
    except json.JSONDecodeError:
        return {}


def call_file(number: str, endpoints: dict[str, str]) -> str:
    """Asterisk call-file text that rings `number` and connects it to the bot."""
    n = _ten_digits(number)
    if len(n) != 10:
        raise CallbackRefused(f"'{number}' is not a phone number")
    if n in endpoints:
        channel = f"PJSIP/{endpoints[n]}"
    elif os.getenv("BOLO_CALLBACK_TRUNK") == "1":
        channel = f"PJSIP/+91{n}@trunk"
    else:
        raise CallbackRefused("unknown number and no paid trunk enabled (set BOLO_CALLBACK_TRUNK=1)")
    return "\n".join([
        f"Channel: {channel}",
        'CallerID: "Bolo" <100>',
        "MaxRetries: 1",
        "RetryTime: 30",
        "WaitTime: 30",
        "Context: internal",
        "Extension: 9595",
        "Priority: 1",
        f"Setvar: BOLO_CALLBACK_FOR={n}",
        "",
    ])


def forget(number: str) -> int:
    """Remove pending callbacks for this number (the applicant asked to delete their data)."""
    n = _ten_digits(number)
    spool = Path(os.getenv("ASTERISK_SPOOL_DIR") or DEFAULT_SPOOL)
    removed = 0
    if len(n) == 10 and spool.exists():
        for f in spool.glob("bolo-*.call"):
            try:
                if f"BOLO_CALLBACK_FOR={n}" in f.read_text():
                    f.unlink()
                    removed += 1
            except OSError:
                pass
    return removed


def schedule(number: str) -> Path:
    """Write the call file atomically: Asterisk reads every file in its spool, so the temp file is
    written next to it (same filesystem) and renamed in when complete."""
    spool = Path(os.getenv("ASTERISK_SPOOL_DIR") or DEFAULT_SPOOL)
    spool.mkdir(parents=True, exist_ok=True)
    staging = spool.parent / f"{spool.name}-staging"
    staging.mkdir(exist_ok=True)
    text = call_file(number, endpoint_map())
    name = f"bolo-{int(time.time())}-{secrets.token_hex(3)}"
    tmp = staging / f"{name}.tmp"
    tmp.write_text(text)
    final = spool / f"{name}.call"
    os.replace(tmp, final)
    return final

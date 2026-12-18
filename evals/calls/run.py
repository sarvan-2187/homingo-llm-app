"""Repeatable call evaluation: scripted callers talk to the real Bolo agent, and the filled form is
checked against what each caller meant to say.

Run from backend/ (needs the AI keys in backend/.env):
    uv run python ../evals/calls/run.py                 # every persona, text only
    uv run python ../evals/calls/run.py --audio         # caller lines go through TTS and Whisper STT
    uv run python ../evals/calls/run.py --only rental-tamil --repeat 3

The caller is played by an AI with the persona's facts and quirks (see personas.json). Text mode
tests the agent, the form logic and its latency. Audio mode adds a TTS -> STT round trip on every
caller line, which is cleaner than a real phone line: it is not a measure of accuracy on real calls.
A report is written to evals/calls/reports/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))  # the bolo package
OVER = ("submitted", "handoff", "declined", "ended", "deleted")

CALLER_PROMPT = """You are role-playing a person phoning Bolo, a voice service that fills an application form.
Speak only the words you would say on the phone: no stage directions, no quotes, no explanations.
Language: {language}.
Your details (use exactly these; dates are year-month-day, say them naturally): {facts}
{quirks}
Rules: answer only what Bolo just asked, in one short sentence. If Bolo reads an answer back correctly,
say yes. If it is wrong, say so and give the right one. {consent}
If Bolo says the application is submitted or says goodbye, say a short goodbye."""


# ---------------------------------------------------------------- scoring
def _canon(form, field_id: str, value: Any) -> str | None:
    from bolo.schema import ValidationError, normalise

    if value is None:
        return None
    try:
        v = normalise(form.field(field_id), value)
    except (ValidationError, KeyError):
        v = str(value)
    v = re.sub(r"\s+", " ", str(v).strip().lower())
    return re.sub(r"[^\w ]", "", v) if form.field(field_id).type == "text" else v


def score(form, facts: dict[str, Any], fields: list[dict]) -> dict[str, Any]:
    """Each fact the form needs: was the confirmed value the one the caller meant?"""
    got = {f["id"]: f.get("value") for f in fields if f.get("confirmed")}
    wanted = {k: v for k, v in facts.items() if k in {f.id for f in form.fields}}
    right = [k for k, v in wanted.items() if _canon(form, k, got.get(k)) == _canon(form, k, v)]
    wrong = {k: {"expected": v, "got": got.get(k)} for k, v in wanted.items() if k not in right}
    return {"fields": len(wanted), "right": len(right), "wrong": wrong,
            "accuracy": round(len(right) / len(wanted), 3) if wanted else None}


# ---------------------------------------------------------------- audio round trip
async def audio_round_trip(text: str, language_hint: str) -> tuple[str, float]:
    """Say the caller's line with edge-tts, transcribe it with Groq Whisper. Returns (heard, stt_ms)."""
    import httpx

    voice = {"ta": "ta-IN-ValluvarNeural", "en": "en-IN-PrabhatNeural"}.get(language_hint, "hi-IN-MadhurNeural")
    with tempfile.TemporaryDirectory() as d:
        mp3 = Path(d) / "line.mp3"
        subprocess.run(["uvx", "--from", "edge-tts", "edge-tts", "--voice", voice, "--text", text,
                        "--write-media", str(mp3)], check=True, capture_output=True)
        t0 = time.monotonic()
        async with httpx.AsyncClient(timeout=60) as http:
            key = os.environ["GROQ_API_KEY"].split(",")[0].strip()
            r = await http.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                headers={"Authorization": f"Bearer {key}"},
                                data={"model": "whisper-large-v3-turbo"},
                                files={"file": ("line.mp3", mp3.read_bytes(), "audio/mpeg")})
            r.raise_for_status()
        return r.json()["text"].strip(), (time.monotonic() - t0) * 1000


def _lang_hint(language: str) -> str:
    low = language.lower()
    return "ta" if "tamil" in low else "en" if low.startswith("indian english") else "hi"


# ---------------------------------------------------------------- one call
Caller = Callable[[str, list[dict]], Awaitable[str]]


def llm_caller(persona: dict, router) -> Caller:
    from bolo.llm import TextDelta

    consent = ("When asked to agree to share your answers, say yes." if persona.get("consent", True)
               else "When asked to agree to share your answers, say no.")
    system = CALLER_PROMPT.format(language=persona["language"], facts=json.dumps(persona["facts"], ensure_ascii=False),
                                  quirks="\n".join(persona.get("quirks", [])), consent=consent)

    async def say(agent_line: str, history: list[dict]) -> str:
        msgs = history + [{"role": "user", "content": agent_line}]
        out = []
        async for ev in router.stream(system, [], msgs, max_tokens=120):
            if isinstance(ev, TextDelta):
                out.append(ev.text)
        return "".join(out).strip() or "haan"

    return say


async def run_call(client, persona: dict, caller: Caller, audio: bool = False, max_turns: int = 40) -> dict:
    """client: an httpx.AsyncClient on the backend (signed in as a machine client)."""
    from bolo.schema import load_form

    form = load_form(persona["form_id"])
    r = await client.post("/api/calls", json={"form_id": form.form_id, "caller": persona["phone"], "channel": "eval"})
    r.raise_for_status()
    cid = r.json()["call_id"]
    t0 = time.monotonic()
    agent_line = (await client.post(f"/api/calls/{cid}/greet")).text
    history: list[dict] = []  # from the simulated caller's side: Bolo is "user", the caller "assistant"
    turns, stt_ms, misheard = 0, [], 0
    status = "active"
    for _ in range(max_turns):
        said = await caller(agent_line, history)
        history += [{"role": "user", "content": agent_line}, {"role": "assistant", "content": said}]
        sent = said
        if audio:
            sent, ms = await audio_round_trip(said, _lang_hint(persona["language"]))
            stt_ms.append(ms)
            misheard += int(re.sub(r"\W", "", sent.lower()) != re.sub(r"\W", "", said.lower()))
        agent_line = (await client.post(f"/api/calls/{cid}/turn", json={"text": sent})).text
        turns += 1
        status = (await client.get(f"/api/calls/{cid}/brief")).json()["status"]
        if status in OVER:
            break
    await client.post(f"/api/calls/{cid}/end")
    snap = (await client.get(f"/api/calls/{cid}")).json()
    expect_submit = persona.get("consent", True)
    return {
        "persona": persona["id"], "form_id": form.form_id, "call_id": cid, "status": snap["status"],
        "expected": "submitted" if expect_submit else "declined",
        "passed_outcome": snap["status"] == ("submitted" if expect_submit else "declined"),
        "turns": turns, "seconds": round(time.monotonic() - t0, 1),
        "score": score(form, persona["facts"], snap["fields"]) if expect_submit else None,
        "stored_caller_after_decline": snap.get("caller") if not expect_submit else None,
        "stt_ms": stt_ms, "lines_changed_by_stt": misheard if audio else None,
    }


# ---------------------------------------------------------------- report
def report(results: list[dict], latency: dict, audio: bool) -> str:
    n = len(results)
    outcome_ok = sum(r["passed_outcome"] for r in results)
    scored = [r["score"] for r in results if r["score"]]
    right = sum(s["right"] for s in scored)
    total = sum(s["fields"] for s in scored)
    lines = [f"# Call evaluation, {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"Mode: {'audio (TTS -> Whisper STT on every caller line)' if audio else 'text (no speech recognition)'}. "
             f"Calls: {n}. The caller is an AI playing each persona, so these are not real callers.", "",
             f"- Expected outcome reached: {outcome_ok}/{n}",
             f"- Fields right on calls meant to submit: {right}/{total}" + (f" ({right / total:.0%})" if total else ""),
             f"- Backend, first words of a reply: p50 {latency.get('p50')} ms, p95 {latency.get('p95')} ms "
             f"(n={latency.get('n')})",
             f"- AI provider failovers: {latency.get('failovers', 0)} of {latency.get('n', 0)} replies", "",
             "| Persona | Outcome | Fields right | Turns | Seconds | Wrong fields |", "|---|---|---|---|---|---|"]
    for r in results:
        s = r["score"]
        wrong = "; ".join(f"{k}: {v['got']!r} (wanted {v['expected']!r})" for k, v in (s or {}).get("wrong", {}).items())
        right = f"{s['right']}/{s['fields']}" if s else "–"
        lines.append(f"| {r['persona']} | {r['status']} (wanted {r['expected']}) | {right} | {r['turns']} | "
                     f"{r['seconds']} | {wrong or '–'} |")
    if audio:
        all_stt = [x for r in results for x in r["stt_ms"]]
        if all_stt:
            lines += ["", f"STT per line: median {statistics.median(all_stt):.0f} ms over {len(all_stt)} lines; "
                          f"lines the STT changed: {sum(r['lines_changed_by_stt'] or 0 for r in results)}."]
    return "\n".join(lines) + "\n"


def backend_latency(db_path: Path) -> dict:
    import sqlite3

    from bolo.metrics import percentile

    rows = sqlite3.connect(db_path).execute(
        "SELECT first_text_ms, failovers FROM turn_metrics WHERE source='backend'").fetchall()
    vals = [r[0] for r in rows if r[0] is not None]
    return {"n": len(rows), "p50": percentile(vals, 50), "p95": percentile(vals, 95),
            "failovers": sum(1 for r in rows if (r[1] or 0) > 0)}


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", action="append", help="persona id (repeatable)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--out", type=Path, default=HERE / "reports")
    args = ap.parse_args(argv)

    tmp = Path(tempfile.mkdtemp(prefix="bolo-eval-"))
    # In-process backend on a throwaway database; sign-in off (it reads the calls back), consent on.
    os.environ.update(BOLO_DB=str(tmp / "eval.db"), BOLO_DEMO_DATA="0", BOLO_REQUIRE_CONSENT="1",
                      BOLO_AUTH="0", BOLO_HOSTED="0",
                      BOLO_TRANSLATE="0", SMS_PROVIDERS="log", BOLO_MAX_LIVE_CALLS="1000")
    os.environ.pop("BACKUP_URL", None)
    import httpx

    from bolo import api
    from bolo.llm import router_from_env

    personas = json.loads((HERE / "personas.json").read_text())
    if args.only:
        personas = [p for p in personas if p["id"] in args.only]
    caller_router = router_from_env("EVAL_CALLER_PROVIDERS")
    results = []
    async with api.lifespan(api.app):
        transport = httpx.ASGITransport(app=api.app, client=("127.0.0.1", 9))  # this machine = the voice bot
        async with httpx.AsyncClient(transport=transport, base_url="http://bolo", timeout=120) as client:
            for _ in range(args.repeat):
                for p in personas:
                    print(f"calling as {p['id']}…", file=sys.stderr)
                    results.append(await run_call(client, p, llm_caller(p, caller_router), audio=args.audio))
    md = report(results, backend_latency(tmp / "eval.db"), args.audio)
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    (args.out / f"{stamp}.md").write_text(md)
    (args.out / f"{stamp}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(md)
    return 0 if all(r["passed_outcome"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

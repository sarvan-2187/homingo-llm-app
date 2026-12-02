"""Talk to the agent by keyboard. Same agent + tools as the phone line, no audio.

Usage:  uv run python -m bolo.cli [form_id] [greeting_language]
Needs ANTHROPIC_API_KEY (in backend/.env or the environment).
"""

from __future__ import annotations

import asyncio
import sys

from dotenv import load_dotenv

from .agent import Agent
from .outputs import receipt_text
from .schema import load_form
from .session import CallSession


async def main() -> None:
    load_dotenv()
    form_id = sys.argv[1] if len(sys.argv) > 1 else "scholarship_v1"
    lang = sys.argv[2] if len(sys.argv) > 2 else "Hindi"
    s = CallSession(load_form(form_id), channel="cli")
    agent = Agent(s, greeting_language=lang)

    async def speak(gen):
        print("\nBolo: ", end="", flush=True)
        async for chunk in gen:
            print(chunk, end="", flush=True)
        print()

    await speak(agent.greet())
    while s.status == "active":
        try:
            said = input("\nYou:  ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not said:
            continue
        if said == "/state":
            for f in s.snapshot()["fields"]:
                mark = "✓" if f["confirmed"] else ("·" if f["value"] else " ")
                print(f"  [{mark}] {f['id']:<15} {f['value'] or ''}")
            continue
        await speak(agent.respond(said))

    print(f"\n--- call {s.status}; reference={s.reference}; last provider={agent.provider}")
    if s.reference:
        print("SMS:", receipt_text(s))


if __name__ == "__main__":
    asyncio.run(main())

"""LLM-driven conversation for one call. Streams speakable text; runs tools silently.

The LLM comes from a Router, so the call keeps going when one provider runs out of credits.
"""

from __future__ import annotations

from datetime import date
from typing import Any, AsyncIterator

from .llm import AllProvidersFailed, Final, Router, TextDelta, router_from_env
from .prompts import build_system_prompt
from .session import CallSession
from .tools import TOOLS, run_tool

MAX_TOOL_ROUNDS = 8
KEEP_TURNS = 4  # caller turns kept in the prompt; older ones are summarised by the form state

# "Is that right?" in the languages we support. Used to catch read-backs of values never saved.
CONFIRM_PHRASES = ("सही है", "ठीक है?", "sahi hai", "theek hai?", "thik hai?", "correct hai", "sariya", "is that right", "is that correct", "correct?", "right?",
                   "சரியா", "சரிதானா", "సరైనదేనా", "సరేనా", "ಸರಿಯೇ", "ಸರಿನಾ", "बरोबर आहे")
UNGROUNDED_NOTE = ("\n\nCORRECTION: Your last reply asked the caller to confirm a value that was never saved "
                   "with set_field, so you may have invented it. Do not read back any value now. "
                   "Ask the caller for the next field in the form state, in one short question.")


def asks_confirmation(text: str) -> bool:
    t = text.lower()
    return any(p.lower() in t for p in CONFIRM_PHRASES)


# Said when every LLM provider is down, instead of dropping the call.
BUSY_LINES = {
    "hi": "माफ़ कीजिए, एक पल रुकिए और फिर से बोलिए।",
    "ta": "மன்னிக்கவும், ஒரு நிமிடம் கழித்து மீண்டும் சொல்லுங்கள்.",
    "te": "క్షమించండి, ఒక్క క్షణం తర్వాత మళ్ళీ చెప్పండి.",
    "kn": "ಕ್ಷಮಿಸಿ, ಒಂದು ಕ್ಷಣದ ನಂತರ ಮತ್ತೆ ಹೇಳಿ.",
    "en": "Sorry, give me a moment and please say that again.",
}
TRANSLATE_SYSTEM = ("Translate the user's text to plain English. Output only the translation. "
                    "If it is already English, repeat it.")


class Agent:
    def __init__(self, session: CallSession, router: Router | None = None,
                 greeting_language: str = "Hindi") -> None:
        self.session = session
        self.router = router or router_from_env()
        self.system = build_system_prompt(session.form, greeting_language)
        self.history: list[dict[str, Any]] = []
        self.provider: str | None = None
        self.greeting_lang = {"hindi": "hi", "tamil": "ta", "telugu": "te", "kannada": "kn",
                              "english": "en"}.get(greeting_language.lower(), "en")

    def _on_switch(self, provider: str, model: str, failed: str | None) -> None:
        if provider != self.provider or failed:
            self.provider = provider
            self.session.llm = {"provider": provider, "model": model, "failed": failed}
            self.session.emit("llm", **self.session.llm)

    async def greet(self) -> AsyncIterator[str]:
        """Agent speaks first when the call connects."""
        async for chunk in self.respond("(The call just connected. Greet the caller and ask the first question.)",
                                        record=False):
            yield chunk

    def _context(self) -> tuple[str, list[dict[str, Any]]]:
        """System prompt with live form state, and only the last few turns of history.

        Keeps every request small, so free-tier token-per-minute limits last much longer.
        """
        today = date.today()
        system = (self.system + f"\n\nToday is {today:%A %d %B %Y} ({today.isoformat()}). Use it for words like "
                  "'today', 'kal', 'parso', 'next Monday'."
                  + "\n\nCURRENT FORM STATE (trust this over older messages):\n"
                  + self.session.state_summary())
        user_turns = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        start = user_turns[-KEEP_TURNS] if len(user_turns) > KEEP_TURNS else 0
        return system, self.history[start:]

    def busy_line(self) -> str:
        lang = (self.session.language or self.greeting_lang).split("-")[0]
        return BUSY_LINES.get(lang, BUSY_LINES["en"])

    async def respond(self, caller_text: str, record: bool = True) -> AsyncIterator[str]:
        """Feed one caller utterance; yield the agent's spoken reply as text chunks.

        Text from rounds that end in tool calls is held back: models often say a line, call a
        tool, then say it again (or answer for the caller). Only the last round is spoken, after a
        filter drops bracketed stage directions. Replies are 1-2 sentences, so waiting for the
        round to finish costs little.
        """
        if record:
            self.session.add_line("caller", caller_text)
        self.history.append({"role": "user", "text": caller_text})

        held = ""
        spoken: list[str] = []
        saved_this_turn = False
        note = ""
        for _ in range(MAX_TOOL_ROUNDS):
            final = Final("")
            speech = SpeechFilter()
            round_text: list[str] = []
            system, context = self._context()
            system += note
            try:
                async for ev in self.router.stream(system, TOOLS, context, on_switch=self._on_switch):
                    if isinstance(ev, TextDelta):
                        round_text.append(ev.text)
                    else:
                        final = ev
            except AllProvidersFailed as exc:
                self.session.emit("error", error=str(exc)[:300])
                line = self.busy_line()
                spoken.append(line)
                yield line
                break
            self.history.append({"role": "assistant", "text": final.text, "tool_calls": final.tool_calls})
            if final.tool_calls:
                saved_this_turn |= any(tc.name == "set_field" for tc in final.tool_calls)
                held = "".join(round_text) or held
                self.history.append({"role": "tool", "results": [
                    {"id": tc.id, "name": tc.name, "content": run_tool(self.session, tc.name, tc.args)}
                    for tc in final.tool_calls
                ]})
                continue
            piece = " ".join(speech.feed("".join(round_text) or held).split())
            # Guard: a read-back question when nothing is waiting for confirmation means the model
            # made the value up (weaker fallback models do this). Ask it once more, with a correction.
            if (piece and not note and not saved_this_turn and not self.session.unconfirmed()
                    and self.session.missing() and asks_confirmation(piece)):
                self.session.emit("guard", reason="read-back of unsaved value", text=piece)
                self.history.pop()  # drop the bad reply from history
                note, held = UNGROUNDED_NOTE, ""
                continue
            if piece:
                spoken.append(piece)
                yield piece
            break

        text = "".join(spoken).strip()
        if text:
            self.session.add_line("agent", text, lang=self.session.language)


class SpeechFilter:
    """Removes text that must not be read aloud: (stage directions), [notes], markdown, '....'."""

    def __init__(self) -> None:
        self.depth = 0
        self.dots = 0

    def feed(self, text: str) -> str:
        out = []
        for ch in text:
            if ch in "([":
                self.depth += 1
                continue
            if ch in ")]":
                self.depth = max(0, self.depth - 1)
                continue
            if self.depth or ch in "*#_`~":
                continue
            if ch in ".…":
                self.dots += 1
                if self.dots > 1:
                    continue
            else:
                self.dots = 0
            out.append(ch)
        return "".join(out)


async def translate_to_english(router: Router, text: str) -> str:
    """Translation for the dashboard. Uses its own router so it can run on a cheaper provider."""
    return await router.complete(TRANSLATE_SYSTEM, text)

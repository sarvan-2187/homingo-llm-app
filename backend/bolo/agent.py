"""LLM-driven conversation for one call. Streams speakable text; runs tools silently.

The LLM comes from a Router, so the call keeps going when one provider runs out of credits.
"""

from __future__ import annotations

import re

from datetime import date
from typing import Any, AsyncIterator

from .lang import guess_language
from .pace import is_confused
from .llm import AllProvidersFailed, Final, Router, TextDelta, router_from_env
from .prompts import BREVITY_RULE, build_system_prompt, language_rule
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
SUBMITTED_LINES = {  # spoken by code when the model submits but forgets the reference
    "hi": "आपका फॉर्म जमा हो गया। संदर्भ संख्या है {ref}। SMS से रसीद आ रही है।",
    "ta": "உங்கள் படிவம் சமர்ப்பிக்கப்பட்டது. குறிப்பு எண் {ref}. SMS ரசீது வரும்.",
    "te": "మీ ఫారం సమర్పించబడింది. రిఫరెన్స్ నంబర్ {ref}. SMS రసీదు వస్తుంది.",
    "kn": "ನಿಮ್ಮ ಫಾರ್ಮ್ ಸಲ್ಲಿಕೆಯಾಗಿದೆ. ಉಲ್ಲೇಖ ಸಂಖ್ಯೆ {ref}. SMS ರಸೀದಿ ಬರುತ್ತದೆ.",
    "ml": "നിങ്ങളുടെ ഫോം സമർപ്പിച്ചു. റഫറൻസ് നമ്പർ {ref}. SMS രസീത് വരും.",
    "en": "Your form is submitted. Your reference number is {ref}. An SMS receipt is on its way.",
}
TRANSLATE_SYSTEM = ("Translate the user's text to plain English. Output only the translation. "
                    "If it is already English, repeat it.")


class Agent:
    def __init__(self, session: CallSession, router: Router | None = None,
                 greeting_language: str = "Hindi", *, tools: list[dict] | None = None,
                 tool_runner: Any = None, system: str | None = None, state_fn: Any = None) -> None:
        """tools/tool_runner/system/state_fn let other call types (the form builder) reuse the agent."""
        self.session = session
        self.router = router or router_from_env()
        self.system = system or build_system_prompt(session.form, greeting_language)
        self.tools = tools or TOOLS
        self.tool_runner = tool_runner or run_tool
        self.state_fn = state_fn
        self._calm_turns = 0          # turns without confusion while in simple mode
        self._last_next: str | None = None
        self._same_next = 0           # turns in a row stuck on the same question
        self.history: list[dict[str, Any]] = []
        self.provider: str | None = None
        self.rounds = 0     # AI requests made (each tool round is one), for metrics
        self.failovers = 0  # times a provider failed and the next took over
        g = (greeting_language or "hi").lower()
        self.greeting_lang = {"hindi": "hi", "tamil": "ta", "telugu": "te", "kannada": "kn", "english": "en",
                              "malayalam": "ml"}.get(g, g if len(g) == 2 else "hi")

    def _on_switch(self, provider: str, model: str, failed: str | None) -> None:
        if failed:
            self.failovers += 1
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
                  + (self.state_fn() if self.state_fn else self.session.state_summary())
                  + language_rule(self.session.language, self.session.language_locked) + BREVITY_RULE)
        if self.session.pace == "simple":
            system += ("\n\nSIMPLE MODE: the caller seems confused. Use very short sentences and the simplest words. "
                       "Repeat the question differently and give one small example of the kind of answer expected "
                       "(never a value they could mistake for their own).")
        # Notes stay for every round of this turn (a tool round must not swallow them), and new ones
        # added by tools mid-turn join. Small models follow the user message better than the system
        # prompt, so the notes ride along on the caller's latest message too (in this request only).
        self._turn_notes = getattr(self, "_turn_notes", []) + self.session.take_notes()
        notes = self._turn_notes
        user_turns = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        start = user_turns[-KEEP_TURNS] if len(user_turns) > KEEP_TURNS else 0
        context = list(self.history[start:])
        if notes:
            listed = "\n".join(f"- {n}" for n in notes)
            system += "\n\nNOTES FOR THIS TURN (act on them now):\n" + listed
            last = max((i for i, m in enumerate(context) if m["role"] == "user"), default=None)
            if last is not None:
                context[last] = {**context[last], "text": context[last]["text"]
                                 + "\n\n(Note from the office, not said by the caller. Act on it in this reply:\n"
                                 + listed + ")"}
        return system, context

    def _update_pace(self, caller_text: str) -> None:
        """Enter simple mode on confusion or when stuck on one question for 3 turns; leave after 2 calm turns."""
        nxt = self.session.next_field()
        self._same_next = self._same_next + 1 if nxt and nxt == self._last_next else 0
        self._last_next = nxt
        if is_confused(caller_text) or self._same_next >= 3:
            self._calm_turns = 0
            self.session.set_pace("simple")
        elif self.session.pace == "simple":
            self._calm_turns += 1
            if self._calm_turns >= 2:
                self.session.set_pace("normal")

    async def _add_lookups(self, calls, results) -> None:
        """Crustdata: official name for organisation answers, added to that set_field result."""
        from . import crustdata

        for tc, res in zip(calls, results):
            content = res["content"]
            ok = content.get("ok") if isinstance(content, dict) else '"ok": true' in str(content).lower()
            if tc.name != "set_field" or not ok:
                continue
            try:
                field = self.session.form.field(tc.args.get("field_id", ""))
            except KeyError:
                continue
            if field.lookup != "organisation":
                continue
            note = await crustdata.suggest(self.session, field.id, str(tc.args.get("value", "")))
            if note and isinstance(content, dict):
                content["crustdata"] = note
            elif note:
                res["content"] = f"{content}\n{note}"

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
            self._update_pace(caller_text)
            if self.session.language is None:  # the model often forgets set_language
                guess = guess_language(caller_text)
                if guess:
                    self.session.set_language(guess)
        self.history.append({"role": "user", "text": caller_text})

        was_submitted = self.session.status == "submitted"
        self._turn_notes = []
        held = ""
        spoken: list[str] = []
        saved_this_turn = False
        status_read = False  # statuses of other applications are spoken, never kept in this call's record
        note = ""
        for _ in range(MAX_TOOL_ROUNDS):
            final = Final("")
            speech = SpeechFilter()
            round_text: list[str] = []
            system, context = self._context()
            system += note
            self.rounds += 1
            try:
                async for ev in self.router.stream(system, self.tools, context, on_switch=self._on_switch):
                    if isinstance(ev, TextDelta):
                        round_text.append(ev.text)
                    else:
                        final = ev
            except AllProvidersFailed as exc:
                for n in getattr(self, "_turn_notes", []):  # not delivered: keep them for the next turn
                    self.session.add_note(n)
                self.session.emit("error", error=str(exc)[:300])
                line = self.busy_line()
                spoken.append(line)
                yield line
                break
            self.history.append({"role": "assistant", "text": final.text, "tool_calls": final.tool_calls})
            if final.tool_calls:
                saved_this_turn |= any(tc.name == "set_field" for tc in final.tool_calls)
                status_read |= any(tc.name == "check_status" for tc in final.tool_calls)
                held = "".join(round_text) or held
                results = [{"id": tc.id, "name": tc.name, "content": self.tool_runner(self.session, tc.name, tc.args)}
                           for tc in final.tool_calls]
                await self._add_lookups(final.tool_calls, results)
                self.history.append({"role": "tool", "results": results})
                continue
            piece = clean_speech(drop_foreign_sentences(" ".join(speech.feed("".join(round_text) or held).split())))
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

        ref = self.session.reference
        said = "".join(spoken)
        if (self.session.status == "submitted" and not was_submitted and ref and ref not in said
                and not _REF_WORDS.search(said)):  # the model may spell it out in words: then it was said
            lang = (self.session.language or self.greeting_lang).split("-")[0]
            line = SUBMITTED_LINES.get(lang, SUBMITTED_LINES["en"]).format(ref=ref)
            line = (" " if spoken else "") + line
            spoken.append(line)
            yield line

        text = "".join(spoken).strip()
        if text and status_read:
            text = "[Status of the caller's earlier applications read out; not kept in this record]"
        if text:
            self.session.add_line("agent", text, lang=self.session.language)


_REF_WORDS = re.compile(r"reference|रेफ़रेंस|रेफरेंस|संदर्भ|குறிப்பு|రిఫరెన్స్|ಉಲ್ಲೇಖ|റഫറൻസ്", re.I)
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\u2060\ufeff"), " ")


def clean_speech(text: str) -> str:
    """Drop invisible characters, tidy spacing, and skip a fragment like "Maine ." whose content got cut."""
    import re

    words = text.translate(_INVISIBLE).split()
    # A word mixing Latin letters with an Indian script ("kayded്") is a model glitch: drop it.
    text = " ".join(w for w in words if not (re.search(r"[A-Za-z]", w) and re.search(r"[\u0900-\u0DFF]", w)))
    if re.fullmatch(r"\w+\s+[.,!?।]+", text):
        return ""
    return re.sub(r"\s+([.,!?।])", r"\1", text)


_FOREIGN = [(0x1100, 0x11FF), (0x3040, 0x30FF), (0x3400, 0x9FFF), (0xAC00, 0xD7AF), (0xF900, 0xFAFF)]


def drop_foreign_sentences(text: str) -> str:
    """Remove sentences in scripts no caller uses (Korean, Chinese, Japanese): occasional model glitches."""
    import re

    parts = re.split(r"(?<=[.!?।。])\s*", text)
    keep = [p for p in parts if p and not any(lo <= ord(ch) <= hi for ch in p for lo, hi in _FOREIGN)]
    return " ".join(keep).strip()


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

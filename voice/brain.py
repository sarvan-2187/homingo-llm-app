"""BackendBrain: a Pipecat processor that sits where an LLM service would.

It takes each finished user turn from the context aggregator, sends the caller's
words to the Bolo backend (which runs Claude + form tools), and streams the
spoken reply on to TTS. Interruptions cancel the stream; the backend still
finishes the turn on its side so the Claude history stays valid.
"""

from __future__ import annotations

from typing import Awaitable, Callable

import os

import httpx
from loguru import logger

from pipecat.frames.frames import (
    Frame,
    InputDTMFFrame,
    InterruptionFrame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    STTUpdateSettingsFrame,
    TTSUpdateSettingsFrame,
    UserTurnResponseCancelFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


def last_user_text(messages: list) -> str | None:
    for m in reversed(messages):
        if m.get("role") != "user":
            continue
        content = m.get("content")
        if isinstance(content, str):
            return content.strip() or None
        if isinstance(content, list):
            text = " ".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
            return text.strip() or None
    return None


# Same digits as the backend's spoken menu (backend/bolo/prompts.py KEYPAD_LANGUAGES).
KEYPAD_LANGUAGES = {"1": ("hi", "Hindi"), "2": ("hi-Latn", "Hinglish"), "3": ("ta", "Tamil"), "4": ("ta-Latn", "Tanglish"),
                    "5": ("te", "Telugu"), "6": ("kn", "Kannada"), "7": ("ml", "Malayalam"), "8": ("en", "English")}


def keypad_language(digit: str) -> tuple[str, str] | None:
    """Keypad choice at the start of a call (1-8, see KEYPAD_LANGUAGES)."""
    return KEYPAD_LANGUAGES.get(digit)


# Hang up once Bolo has spoken its last line for these: the application is in (or the caller said no,
# asked for a person, or deleted their data). The goodbye audio plays before the call ends.
CALL_OVER = ("ended", "handoff", "declined", "submitted", "deleted")


class BackendBrain(FrameProcessor):
    def __init__(
        self,
        api_url: str,
        call_id: str | None,
        tts_settings_for: Callable[[str], object | None] | None = None,
        on_call_over: Callable[[str], Awaitable[None]] | None = None,
        http: httpx.AsyncClient | None = None,
        language_of_last_turn: Callable[[], str | None] | None = None,
        pace_settings_for: Callable[[str], object | None] | None = None,
        stt_settings_for: Callable[[str, bool], object | None] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._api = api_url.rstrip("/")
        self._call_id = call_id
        tok = (os.getenv("BOLO_SERVICE_TOKEN") or "").strip()  # backend on a server: prove we are the bot
        self._http = http or httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0),
                                               headers={"Authorization": f"Bearer {tok}"} if tok else None)
        self._task = None
        self._greeted = False
        self._language: str | None = None
        self._tts_settings_for = tts_settings_for
        self._on_call_over = on_call_over
        self._turn_language = language_of_last_turn
        self._pace_settings_for = pace_settings_for
        self._pace = "normal"
        self._forced_lang: str | None = None
        self._stt_settings_for = stt_settings_for
        self._stt_language: tuple[str, bool] | None = None  # (language, locked) the STT was last set to

    def set_call_id(self, call_id: str) -> None:
        self._call_id = call_id

    async def cleanup(self) -> None:
        await super().cleanup()
        await self._http.aclose()

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            if self._call_id is None:
                return  # caller not connected yet
            text = last_user_text(frame.context.get_messages())
            if text is None and self._greeted:
                return  # empty turn (noise); stay quiet
            await self._cancel()
            self._task = self.create_task(self._respond(text))
        elif isinstance(frame, InputDTMFFrame):
            choice = keypad_language(getattr(frame.button, "value", str(frame.button)))
            if choice and self._call_id:
                code, name = choice
                await self._cancel()
                self._forced_lang = code
                self._task = self.create_task(self._respond(f"(caller pressed {frame.button.value}: {name})"))
            await self.push_frame(frame, direction)
        elif isinstance(frame, (InterruptionFrame, UserTurnResponseCancelFrame)):
            await self._cancel()
            await self.push_frame(frame, direction)
        else:
            await self.push_frame(frame, direction)

    async def _cancel(self) -> None:
        if self._task:
            await self.cancel_task(self._task)
            self._task = None

    async def _respond(self, text: str | None) -> None:
        if text is None:
            url, body = f"{self._api}/api/calls/{self._call_id}/greet", None
            self._greeted = True
        else:
            url, body = f"{self._api}/api/calls/{self._call_id}/turn", {"text": text}
            forced = self._forced_lang
            lang = forced or (self._turn_language() if self._turn_language else None)
            self._forced_lang = None
            if lang:
                body["lang"] = lang  # language speech-to-text heard; the backend shows it live
            if lang and lang == forced:
                body["lang_source"] = "keypad"  # the caller's own choice, not a guess
            logger.info(f"caller: {text}")

        await self.push_frame(LLMFullResponseStartFrame())
        try:
            async with self._http.stream("POST", url, json=body) as r:
                r.raise_for_status()
                async for chunk in r.aiter_text():
                    if chunk:
                        await self.push_frame(LLMTextFrame(chunk))
        except httpx.HTTPError as exc:
            logger.error(f"backend error: {exc}")
            await self.push_frame(LLMTextFrame("Sorry, there is a problem on our side. Please try again."))
        finally:
            await self.push_frame(LLMFullResponseEndFrame())
        await self._after_turn()

    async def _after_turn(self) -> None:
        try:
            snap = (await self._http.get(f"{self._api}/api/calls/{self._call_id}/brief")).json()
        except httpx.HTTPError:
            return
        lang = snap.get("language")
        locked = bool(snap.get("language_locked"))
        if lang and (lang, locked) != self._stt_language and self._stt_settings_for:
            # Transcribe in the call's language from now on, so a few English words never flip the call.
            self._stt_language = (lang, locked)
            delta = self._stt_settings_for(lang, locked)
            if delta is not None:
                logger.info(f"speech recognition language -> {lang}{' (fixed)' if locked else ''}")
                await self.push_frame(STTUpdateSettingsFrame(delta=delta), FrameDirection.UPSTREAM)
        if lang and lang != self._language and self._tts_settings_for:
            settings = self._tts_settings_for(lang)
            if settings is not None:
                logger.info(f"switching TTS voice for language {lang}")
                await self.push_frame(TTSUpdateSettingsFrame(delta=settings))
            self._language = lang
        pace = snap.get("pace") or "normal"
        if pace != self._pace and self._pace_settings_for:
            settings = self._pace_settings_for(pace)
            if settings is not None:
                logger.info(f"speech pace -> {pace}")
                await self.push_frame(TTSUpdateSettingsFrame(delta=settings))
            self._pace = pace
        if snap.get("status") in CALL_OVER and self._on_call_over:
            await self._on_call_over(snap["status"])

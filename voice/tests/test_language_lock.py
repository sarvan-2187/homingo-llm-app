"""Voice side of the language lock: keypad menu, STT forced to the call's language, Groq never stuck on English."""

import json

import httpx
import pytest

from pipecat.frames.frames import STTUpdateSettingsFrame
from pipecat.processors.frame_processor import FrameDirection

from brain import KEYPAD_LANGUAGES, BackendBrain


def test_keypad_menu_matches_the_backend():
    """Same digits the backend's spoken menu reads out (backend/bolo/prompts.py KEYPAD_LANGUAGES)."""
    assert {k: v[0] for k, v in KEYPAD_LANGUAGES.items()} == {
        "1": "hi", "2": "hi-Latn", "3": "ta", "4": "ta-Latn", "5": "te", "6": "kn", "7": "ml", "8": "en"}


def test_groq_starts_in_the_default_language_not_english(monkeypatch):
    import bot

    monkeypatch.setattr(bot, "STT_ENGINE", "groq")
    monkeypatch.setattr(bot, "DEFAULT_LANG", "hi")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    assert bot.make_stt()._settings.language == "hi"  # stored as the service code


def test_groq_follows_the_call_language(monkeypatch):
    import bot

    monkeypatch.setattr(bot, "STT_ENGINE", "groq")
    delta = bot.make_stt_switcher(object())("kn", True)
    assert str(delta.language.value) == "kn"
    assert str(bot.make_stt_switcher(object())("hi-Latn", False).language.value) == "hi"  # Hinglish: Hindi STT


def test_local_whisper_is_locked_to_the_call_language(monkeypatch):
    import bot
    from stt import _BoloWhisperMixin

    class Fake(_BoloWhisperMixin):
        def _language_probs_sync(self, audio):
            return {"en": 0.9, "kn": 0.05}

        def _transcribe_sync(self, audio, language):
            return "text", language

    monkeypatch.setattr(bot, "STT_ENGINE", "whisper")
    stt = Fake()
    assert bot.make_stt_switcher(stt)("kn", True) is None  # set directly on the object, no frame needed
    assert stt._detect_and_transcribe(None) == ("text", "kn")  # English detection ignored while locked
    bot.make_stt_switcher(stt)("kn", False)
    assert stt._detect_and_transcribe(None) == ("text", "en")


def _backend(language, locked, seen):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path, req.content))
        if req.url.path.endswith("/brief"):
            return httpx.Response(200, json={"language": language, "language_locked": locked, "status": "active"})
        return httpx.Response(200, text="Theek hai.")
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_brain_pushes_stt_language_upstream_when_the_call_language_is_known():
    seen, pushed = [], []
    brain = BackendBrain("http://api", "abc", http=_backend("kn", True, seen),
                         stt_settings_for=lambda lang, locked: {"lang": lang, "locked": locked})

    async def capture(frame, direction=FrameDirection.DOWNSTREAM):
        pushed.append((frame, direction))
    brain.push_frame = capture
    await brain._after_turn()
    stt_frames = [(f, d) for f, d in pushed if isinstance(f, STTUpdateSettingsFrame)]
    assert len(stt_frames) == 1
    assert stt_frames[0][0].delta == {"lang": "kn", "locked": True}
    assert stt_frames[0][1] == FrameDirection.UPSTREAM
    await brain._after_turn()  # same language: nothing new pushed
    assert len([f for f, _ in pushed if isinstance(f, STTUpdateSettingsFrame)]) == 1


async def test_keypad_turn_is_marked_as_a_keypad_choice():
    seen = []
    brain = BackendBrain("http://api", "abc", http=_backend("hi", False, seen))
    brain._forced_lang = "kn"

    async def noop(frame, direction=FrameDirection.DOWNSTREAM):
        pass
    brain.push_frame = noop
    await brain._respond("(caller pressed 6: Kannada)")
    body = json.loads(seen[0][2])
    assert body["lang"] == "kn" and body["lang_source"] == "keypad"


@pytest.mark.parametrize("digit,code", [("6", "kn"), ("4", "ta-Latn"), ("8", "en")])
def test_keypad_digits(digit, code):
    from brain import keypad_language

    assert keypad_language(digit)[0] == code

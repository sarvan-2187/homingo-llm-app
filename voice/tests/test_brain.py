import json

import httpx

from pipecat.frames.frames import (
    InterruptionFrame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.tests.utils import run_test

from brain import BackendBrain


def fake_backend(language="hi", status="active"):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.content))
        if request.url.path.endswith("/greet"):
            return httpx.Response(200, text="Namaste! Aapka naam kya hai?")
        if request.url.path.endswith("/turn"):
            body = json.loads(request.content)
            return httpx.Response(200, text=f"Aapne kaha {body['text']}. Sahi hai?")
        return httpx.Response(200, json={"language": language, "status": status})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), seen


def ctx(*msgs):
    c = LLMContext()
    for role, text in msgs:
        c.add_message({"role": role, "content": text})
    return c


async def test_greets_then_answers_and_switches_voice():
    http, seen = fake_backend()
    brain = BackendBrain("http://api", "abc", http=http, tts_settings_for=lambda lang: {"voice": lang})
    down, _ = await run_test(
        brain,
        frames_to_send=[LLMContextFrame(ctx())],
        expected_down_frames=[LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame,
                              TTSUpdateSettingsFrame],
    )
    assert "Namaste" in down[1].text
    assert down[3].delta == {"voice": "hi"}
    assert seen[0][1] == "/api/calls/abc/greet"


async def test_turn_sends_last_user_text():
    http, seen = fake_backend()
    brain = BackendBrain("http://api", "abc", http=http)
    brain._greeted = True
    down, _ = await run_test(
        brain,
        frames_to_send=[LLMContextFrame(ctx(("assistant", "Naam?"), ("user", "Priya Kumari")))],
        expected_down_frames=[LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame],
    )
    assert json.loads(seen[0][2]) == {"text": "Priya Kumari"}
    assert "Priya Kumari" in down[1].text


async def test_call_over_triggers_hangup():
    http, _ = fake_backend(status="ended")
    over = []

    async def on_over(status):
        over.append(status)

    brain = BackendBrain("http://api", "abc", http=http, on_call_over=on_over)
    brain._greeted = True
    await run_test(
        brain,
        frames_to_send=[LLMContextFrame(ctx(("user", "bye")))],
        expected_down_frames=[LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame],
    )
    assert over == ["ended"]


async def test_interruption_passes_through():
    http, _ = fake_backend()
    brain = BackendBrain("http://api", "abc", http=http)
    await run_test(brain, frames_to_send=[InterruptionFrame()], expected_down_frames=[InterruptionFrame])


async def test_turn_sends_stt_language():
    http, seen = fake_backend()
    brain = BackendBrain("http://api", "abc", http=http, language_of_last_turn=lambda: "ta")
    brain._greeted = True
    await run_test(
        brain,
        frames_to_send=[LLMContextFrame(ctx(("user", "en peyar Kavitha")))],
        expected_down_frames=[LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame],
    )
    assert json.loads(seen[0][2]) == {"text": "en peyar Kavitha", "lang": "ta"}


import pytest  # noqa: E402


@pytest.mark.parametrize("data,expected", [
    ({"sipFrom": "sip:9876543210@10.0.0.2"}, "9876543210"),
    ({"sipFrom": '"Test" <sip:+919876543210@pbx.local>'}, "9876543210"),
    ({"sipFrom": "sip:6001@pbx", "sipHeaders": {"X-Bolo-Caller": "9123456780"}}, "9123456780"),
    ({"sipFrom": "sip:6001@pbx"}, None),
    ({}, None),
])
def test_caller_from_sip(data, expected):
    from bot import caller_from_sip

    assert caller_from_sip(data) == expected


async def test_brain_slows_tts_on_simple():
    http, _ = fake_backend()
    orig = http._transport.handler

    def handler(request):
        if request.url.path.endswith("/abc/brief"):
            return httpx.Response(200, json={"language": None, "status": "active", "pace": "simple"})
        return orig(request)

    http._transport.handler = handler
    brain = BackendBrain("http://api", "abc", http=http, pace_settings_for=lambda p: {"length_scale": 1.25})
    brain._greeted = True
    down, _ = await run_test(
        brain,
        frames_to_send=[LLMContextFrame(ctx(("user", "kya?")))],
        expected_down_frames=[LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame,
                              TTSUpdateSettingsFrame],
    )
    assert down[3].delta == {"length_scale": 1.25}


def test_keypad_digit_maps_to_language():
    from brain import keypad_language

    assert keypad_language("1") == ("hi", "Hindi") and keypad_language("2") == ("hi-Latn", "Hinglish")
    assert keypad_language("3") == ("ta", "Tamil") and keypad_language("4") == ("en", "English")
    assert keypad_language("9") is None


async def test_keypad_press_sends_language_turn():
    from pipecat.audio.dtmf.types import KeypadEntry
    from pipecat.frames.frames import InputDTMFFrame

    http, seen = fake_backend()
    brain = BackendBrain("http://api", "abc", http=http)
    brain._greeted = True
    await run_test(brain, frames_to_send=[InputDTMFFrame(button=KeypadEntry.THREE)],
                   expected_down_frames=[InputDTMFFrame, LLMFullResponseStartFrame, LLMTextFrame,
                                         LLMFullResponseEndFrame])
    body = json.loads(seen[0][2])
    assert body["lang"] == "ta" and "Tamil" in body["text"]


def test_phone_calls_wait_longer_before_ending_a_turn(monkeypatch):
    from bot import vad_stop_secs

    monkeypatch.delenv("BOLO_VAD_STOP_SECS", raising=False)
    assert vad_stop_secs("sip") == 0.5  # phone callers pause mid-sentence; 0.2 s split their words, 0.8 felt slow
    assert vad_stop_secs("web") == 0.2
    monkeypatch.setenv("BOLO_VAD_STOP_SECS", "1.0")
    assert vad_stop_secs("sip") == 1.0


def test_phone_bot_waits_for_calls_without_idle_restart():
    from bot import task_idle_kwargs

    assert task_idle_kwargs("sip") == {"idle_timeout_secs": None}  # a restart leaves the line dead for seconds
    assert task_idle_kwargs("web") == {}


def test_groq_stt_engine(monkeypatch):
    import bot

    monkeypatch.setattr(bot, "STT_ENGINE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    stt = bot.make_stt()
    assert type(stt).__name__ == "GroqSTTService"
    assert "turbo" in str(stt._settings.model)  # fast multilingual Whisper


@pytest.mark.parametrize("status", ["submitted", "deleted"])
async def test_hangs_up_after_submission_or_delete(status):
    http, _ = fake_backend(status=status)
    over = []

    async def on_over(s):
        over.append(s)

    brain = BackendBrain("http://api", "abc", http=http, on_call_over=on_over)
    brain._greeted = True
    await run_test(
        brain,
        frames_to_send=[LLMContextFrame(ctx(("user", "haan sahi hai")))],
        expected_down_frames=[LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame],
    )
    assert over == [status]


@pytest.mark.parametrize("data,expected", [
    ({"sipHeaders": {"X-Bolo-Dialed": "4444"}}, "4444"),
    ({"sipHeaders": {"x-bolo-dialed": " 9502 "}}, "9502"),
    ({"sipHeaders": {"X-Bolo-Dialed": "drop table"}}, None),
    ({"sipFrom": "sip:6001@pbx"}, None),
])
def test_dialed_from_sip(data, expected):
    from bot import dialed_from_sip

    assert dialed_from_sip(data) == expected


async def test_start_backend_call_sends_dialed(monkeypatch):
    import bot

    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"call_id": "c1"})

    real = httpx.AsyncClient
    monkeypatch.setattr(bot.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert await bot.start_backend_call("9876543210", "sip", dialed="9595") == "c1"
    assert seen["dialed"] == "9595" and seen["caller"] == "9876543210"


def test_sip_connection_exposes_bolo_headers():
    import inspect

    import bot  # noqa: F401 - importing the bot installs the wrapper
    from pipecat.transports.sip.connection import SIPConnection

    seen = {}

    def fake_init(self, *a, **kw):
        seen.update(kw)

    real = getattr(SIPConnection.__init__, "__wrapped__", None)
    assert real is not None, "bot must wrap SIPConnection.__init__"
    SIPConnection.__init__.__wrapped__ = fake_init
    try:
        SIPConnection.__init__(object.__new__(SIPConnection), user="bolo")
    finally:
        SIPConnection.__init__.__wrapped__ = real
    assert set(seen["expose_headers"]) == {"X-Bolo-Caller", "X-Bolo-Dialed"}
    assert inspect.isfunction(real)

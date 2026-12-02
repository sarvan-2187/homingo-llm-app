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
        if request.url.path.endswith("/abc"):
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

    assert keypad_language("1") == ("hi", "Hindi") and keypad_language("2") == ("ta", "Tamil")
    assert keypad_language("3") == ("en", "English") and keypad_language("9") is None


async def test_keypad_press_sends_language_turn():
    from pipecat.audio.dtmf.types import KeypadEntry
    from pipecat.frames.frames import InputDTMFFrame

    http, seen = fake_backend()
    brain = BackendBrain("http://api", "abc", http=http)
    brain._greeted = True
    await run_test(brain, frames_to_send=[InputDTMFFrame(button=KeypadEntry.TWO)],
                   expected_down_frames=[InputDTMFFrame, LLMFullResponseStartFrame, LLMTextFrame,
                                         LLMFullResponseEndFrame])
    body = json.loads(seen[0][2])
    assert body["lang"] == "ta" and "Tamil" in body["text"]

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

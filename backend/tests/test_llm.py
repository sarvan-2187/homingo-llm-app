from types import SimpleNamespace

import pytest

from bolo.llm import (
    AllProvidersFailed,
    Final,
    OpenAICompatProvider,
    Router,
    TextDelta,
    ToolCall,
    cooldown_for,
    provider_from_env,
    providers_from_env,
)


class Boom(Exception):
    def __init__(self, status=None, msg="boom"):
        super().__init__(msg)
        self.status_code = status


class ScriptedProvider:
    def __init__(self, name, fail=None, fail_after_text=False, reply="hello"):
        self.name, self.model = name, f"{name}-model"
        self.fail, self.fail_after_text, self.reply = fail, fail_after_text, reply
        self.calls = 0

    async def stream(self, system, tools, history, max_tokens):
        self.calls += 1
        if self.fail and not self.fail_after_text:
            raise self.fail
        yield TextDelta(self.reply)
        if self.fail:
            raise self.fail
        yield Final(self.reply)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


async def collect(router, **kw):
    return [ev async for ev in router.stream("sys", [], [{"role": "user", "text": "hi"}], **kw)]


async def test_fails_over_and_reports_switch():
    a = ScriptedProvider("gemini", fail=Boom(429, "rate limit"))
    b = ScriptedProvider("groq", reply="from groq")
    switches = []
    evs = await collect(Router([a, b]), on_switch=lambda p, m, f: switches.append((p, f)))
    assert evs[-1] == Final("from groq")
    assert switches == [("gemini", None), ("groq", "gemini")]


async def test_cooldown_skips_failed_provider_until_it_expires():
    clock = Clock()
    a = ScriptedProvider("gemini", fail=Boom(402, "insufficient credits"))
    b = ScriptedProvider("groq")
    r = Router([a, b], clock=clock)
    await collect(r)
    await collect(r)
    assert a.calls == 1 and b.calls == 2          # gemini skipped on 2nd turn
    assert r.status()[0]["cooldown_s"] == 3600
    clock.t = 3601
    a.fail = None
    await collect(r)
    assert a.calls == 2                            # back after cooldown


async def test_all_failed_raises():
    r = Router([ScriptedProvider("a", fail=Boom(500)), ScriptedProvider("b", fail=Boom(401))], max_wait=0)
    with pytest.raises(AllProvidersFailed, match="a: .*b: "):
        await collect(r)


async def test_waits_for_soonest_provider_when_all_busy():
    clock = Clock()
    slept = []

    async def sleep(s):
        slept.append(s)
        clock.t += s

    a = ScriptedProvider("a", fail=Boom(429, "try again in 3.2s"))
    r = Router([a], clock=clock, sleep=sleep, max_wait=20)
    with pytest.raises(AllProvidersFailed):   # keeps failing: gives up once waiting would pass max_wait
        await collect(r)
    assert slept and sum(slept) <= 20
    a.fail = None
    clock.t += 100
    assert (await collect(r))[-1] == Final("hello")


async def test_recovers_after_short_wait():
    clock = Clock()

    async def sleep(s):
        clock.t += s

    a = ScriptedProvider("a", fail=Boom(429, "try again in 2s"))
    r = Router([a], clock=clock, sleep=sleep, max_wait=20)
    calls = {"n": 0}
    orig = a.stream

    async def flaky(*args):
        calls["n"] += 1
        if calls["n"] == 2:
            a.fail = None
        async for ev in orig(*args):
            yield ev

    a.stream = flaky
    assert (await collect(r))[-1] == Final("hello")
    assert clock.t >= 2


async def test_mid_stream_failure_continues_with_next():
    a = ScriptedProvider("a", fail=Boom(500), fail_after_text=True, reply="Nam")
    b = ScriptedProvider("b", reply="Namaste")
    evs = await collect(Router([a, b]))
    texts = [e.text for e in evs if isinstance(e, TextDelta)]
    assert texts == ["Nam", " ", "Namaste"] and evs[-1] == Final("Namaste")


def test_cooldown_classification():
    assert cooldown_for(Boom(402)) == 3600
    assert cooldown_for(Boom(429)) == 30
    # Gemini per-minute quota: says "exceeded your current quota" but gives retryDelay -> short
    gem = Boom(429, "Error code: 429")
    gem.body = [{"error": {"message": "You exceeded your current quota. Quota exceeded for metric: "
                 "generate_content_free_tier_requests, quotaId: GenerateRequestsPerMinutePerProjectPerModel",
                 "details": [{"retryDelay": "23s"}]}}]
    assert cooldown_for(gem) == 23.5
    gem.body = [{"error": {"message": "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"}}]
    assert cooldown_for(gem) == 3600
    assert cooldown_for(Boom(429, "Limit 8000 tokens per minute (TPM). Please try again in 1m3.5s.")) == 64.0
    assert cooldown_for(Boom(429, "Rate limit reached on tokens per day (TPD)")) == 3600
    # Groq's per-minute message links to billing; that must NOT count as out of credits
    assert cooldown_for(Boom(429, "Rate limit reached on tokens per minute (TPM). Upgrade at /settings/billing")) == 30
    assert cooldown_for(Boom(503)) == 15


def test_provider_from_env():
    assert provider_from_env("gemini", {}) is None                       # no key -> disabled
    p = provider_from_env("gemini", {"GEMINI_API_KEY": "k"})
    assert p.model == "gemini-flash-lite-latest" and "googleapis" in str(p.client.base_url)
    assert p.extra_params == {"reasoning_effort": "low"} and p.placeholder_signature
    assert provider_from_env("groq", {"GROQ_API_KEY": "k"}).placeholder_signature is None
    p = provider_from_env("gemini", {"GEMINI_API_KEY": "k", "GEMINI_EXTRA": '{"reasoning_effort": "none"}'})
    assert p.extra_params == {"reasoning_effort": "none"}
    p = provider_from_env("groq", {"GROQ_API_KEY": "k", "GROQ_MODEL": "qwen-x"})
    assert p.model == "qwen-x"
    p = provider_from_env("mylocal", {"MYLOCAL_API_KEY": "k", "MYLOCAL_MODEL": "m",
                                      "MYLOCAL_BASE_URL": "http://x/v1"})
    assert isinstance(p, OpenAICompatProvider)
    assert provider_from_env("ollama", {}).model == "qwen2.5:3b"           # local, no key needed
    p = provider_from_env("groq:openai/gpt-oss-20b", {"GROQ_API_KEY": "k"})
    assert p.name == "groq:openai/gpt-oss-20b" and p.model == "openai/gpt-oss-20b"
    assert p.extra_params["reasoning_effort"] == "low" and "groq.com" in str(p.client.base_url)


# ---------- OpenAI-compatible adapter ----------
def chunk(content=None, tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=content, tool_calls=tool_calls))])


def tc(index, id=None, name=None, args=None, extra=None):
    return SimpleNamespace(index=index, id=id, function=SimpleNamespace(name=name, arguments=args),
                           extra_content=extra)


class FakeOpenAI:
    def __init__(self, chunks):
        self.kw = None

        async def create(**kw):
            self.kw = kw

            async def gen():
                for c in chunks:
                    yield c
            return gen()

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


async def test_openai_adapter_streams_text_and_assembles_tool_calls():
    fake = FakeOpenAI([
        chunk("Theek "), chunk("hai."),
        chunk(tool_calls=[tc(0, "c1", "set_field", '{"field_id": "full_',
                             extra={"google": {"thought_signature": "SIG"}})]),
        chunk(tool_calls=[tc(0, None, None, 'name", "value": "Priya", "confidence": 0.9}')]),
        chunk(tool_calls=[tc(1, None, "confirm_field", '{"field_id":"dob"}')]),  # no id: we make one
    ])
    p = OpenAICompatProvider("gemini", "g", client=fake)
    tools = [{"name": "set_field", "description": "d",
              "input_schema": {"type": "object", "properties": {"field_id": {"type": "string"}}}},
             {"name": "submit_form", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
    history = [
        {"role": "user", "text": "hi"},
        {"role": "assistant", "text": "", "tool_calls": [ToolCall("x1", "set_language", {"language": "hi"})]},
        {"role": "tool", "results": [{"id": "x1", "name": "set_language", "content": "{}"}]},
    ]
    evs = [e async for e in p.stream("SYS", tools, history, 100)]
    final = evs[-1]
    assert final.text == "Theek hai."
    assert final.tool_calls[0] == ToolCall("c1", "set_field", {"field_id": "full_name", "value": "Priya", "confidence": 0.9},
                                           {"google": {"thought_signature": "SIG"}})
    # signature is echoed back on the next request (Gemini rejects tool calls without it)
    again = OpenAICompatProvider.to_messages("S", [{"role": "assistant", "text": "", "tool_calls": final.tool_calls}])
    assert again[1]["tool_calls"][0]["extra_content"] == {"google": {"thought_signature": "SIG"}}
    assert "extra_content" not in again[1]["tool_calls"][1]
    # Gemini: calls from another provider get the documented placeholder signature
    filled = OpenAICompatProvider.to_messages("S", [{"role": "assistant", "text": "", "tool_calls": final.tool_calls}],
                                              "skip_thought_signature_validator")
    assert filled[1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "SIG"
    assert filled[1]["tool_calls"][1]["extra_content"]["google"]["thought_signature"] == "skip_thought_signature_validator"
    assert final.tool_calls[1].name == "confirm_field" and final.tool_calls[1].id.startswith("call_")
    msgs = fake.kw["messages"]
    assert msgs[0] == {"role": "system", "content": "SYS"}
    assert msgs[2]["tool_calls"][0]["function"]["name"] == "set_language"
    assert msgs[3] == {"role": "tool", "tool_call_id": "x1", "content": "{}"}
    assert "parameters" in fake.kw["tools"][0]["function"]
    assert "parameters" not in fake.kw["tools"][1]["function"]   # empty schema dropped for Gemini
    assert fake.kw["max_tokens"] == 1024                          # room for reasoning models


def test_multiple_keys_become_separate_entries():
    ps = providers_from_env("gemini", {"GEMINI_API_KEY": "k1, k2,k3"})
    assert [p.name for p in ps] == ["gemini", "gemini#2", "gemini#3"]
    assert [p.client.api_key for p in ps] == ["k1", "k2", "k3"]
    ps = providers_from_env("gemini:gemini-3.1-flash-lite", {"GEMINI_API_KEY": "k1,k2"})
    assert [p.name for p in ps] == ["gemini:gemini-3.1-flash-lite", "gemini:gemini-3.1-flash-lite#2"]
    assert providers_from_env("groq", {}) == []

"""Multi-provider LLM router with automatic failover.

Providers are tried in the order of LLM_PROVIDERS. When one fails (credits used up,
rate limit, bad key, outage), the router skips it for a cooldown and uses the next.

History format (provider-neutral), used by the agent:
  {"role": "user", "text": "..."}
  {"role": "assistant", "text": "...", "tool_calls": [ToolCall, ...]}
  {"role": "tool", "results": [{"id": ..., "name": ..., "content": "..."}]}

Tools use the Anthropic shape: {"name", "description", "input_schema"}.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable, Protocol

log = logging.getLogger("bolo.llm")


# ---------------------------------------------------------------- stream events
@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
    extra: dict[str, Any] | None = None  # provider data to echo back (Gemini thought_signature)


@dataclass
class TextDelta:
    text: str


@dataclass
class Final:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)


class Provider(Protocol):
    name: str
    model: str

    def stream(self, system: str, tools: list[dict], history: list[dict],
               max_tokens: int) -> AsyncIterator[TextDelta | Final]: ...


# ---------------------------------------------------------------- Anthropic
class AnthropicProvider:
    def __init__(self, name: str, model: str, client: Any = None, api_key: str | None = None) -> None:
        self.name, self.model = name, model
        if client is None:
            from anthropic import AsyncAnthropic

            client = AsyncAnthropic(api_key=api_key, max_retries=0)
        self.client = client

    @staticmethod
    def to_messages(history: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in history:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                content: list[dict] = []
                if m.get("text"):
                    content.append({"type": "text", "text": m["text"]})
                for tc in m.get("tool_calls", []):
                    content.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.args})
                out.append({"role": "assistant", "content": content or [{"type": "text", "text": "..."}]})
            elif m["role"] == "tool":
                out.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"]} for r in m["results"]
                ]})
        return out

    async def stream(self, system, tools, history, max_tokens):
        cached_tools = [*tools[:-1], {**tools[-1], "cache_control": {"type": "ephemeral"}}] if tools else []
        kwargs: dict[str, Any] = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=self.to_messages(history),
        )
        if cached_tools:
            kwargs["tools"] = cached_tools
        text: list[str] = []
        async with self.client.messages.stream(**kwargs) as s:
            async for t in s.text_stream:
                text.append(t)
                yield TextDelta(t)
            final = await s.get_final_message()
        calls = [ToolCall(b.id, b.name, dict(b.input or {})) for b in final.content if b.type == "tool_use"]
        yield Final("".join(text), calls)


# ---------------------------------------------------------------- OpenAI-compatible (Gemini, Groq, OpenRouter, Ollama, ...)
class OpenAICompatProvider:
    def __init__(self, name: str, model: str, base_url: str | None = None, api_key: str | None = None,
                 client: Any = None, extra_headers: dict | None = None, extra_params: dict | None = None,
                 min_tokens: int = 1024, placeholder_signature: str | None = None,
                 vision: bool = False) -> None:
        self.name, self.model = name, model
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(base_url=base_url, api_key=api_key or "none", max_retries=0,
                                 timeout=float(os.getenv("LLM_TIMEOUT", 20)))
        self.client = client
        self.extra_headers = extra_headers or {}
        self.extra_params = extra_params or {}   # e.g. {"reasoning_effort": "low"}
        self.min_tokens = min_tokens             # reasoning models spend tokens thinking before they answer
        # Gemini rejects tool calls in history that have no thought_signature (e.g. calls another
        # provider made before a failover). Google documents this placeholder for such history.
        self.placeholder_signature = placeholder_signature
        self.vision = vision  # can read images (used for the ID check)

    @staticmethod
    def to_messages(system: str, history: list[dict], placeholder_signature: str | None = None) -> list[dict]:
        def extra_for(tc: ToolCall) -> dict:
            if tc.extra:
                return {"extra_content": tc.extra}
            if placeholder_signature:
                return {"extra_content": {"google": {"thought_signature": placeholder_signature}}}
            return {}

        out: list[dict] = [{"role": "system", "content": system}]
        for m in history:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                msg: dict[str, Any] = {"role": "assistant", "content": m.get("text") or ""}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.name, "arguments": json.dumps(tc.args, ensure_ascii=False)},
                         **extra_for(tc)}
                        for tc in m["tool_calls"]
                    ]
                out.append(msg)
            elif m["role"] == "tool":
                for r in m["results"]:
                    out.append({"role": "tool", "tool_call_id": r["id"], "content": r["content"]})
        return out

    @staticmethod
    def to_tools(tools: list[dict]) -> list[dict]:
        out = []
        for t in tools:
            fn: dict[str, Any] = {"name": t["name"], "description": t["description"]}
            if t["input_schema"].get("properties"):  # Gemini rejects empty parameter objects
                fn["parameters"] = t["input_schema"]
            out.append({"type": "function", "function": fn})
        return out

    async def see(self, prompt: str, image: bytes, mime: str) -> str:
        """One vision request: text prompt + image, returns the reply text."""
        import base64

        data_url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        resp = await self.client.chat.completions.create(
            model=self.model,
            max_tokens=max(600, self.min_tokens),
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]}],
            **self.extra_params,
        )
        return resp.choices[0].message.content or ""

    async def stream(self, system, tools, history, max_tokens):
        kwargs: dict[str, Any] = dict(
            model=self.model,
            messages=self.to_messages(system, history, self.placeholder_signature),
            max_tokens=max(max_tokens, self.min_tokens),
            stream=True,
            **self.extra_params,
        )
        if tools:
            kwargs["tools"] = self.to_tools(tools)
        if self.extra_headers:
            kwargs["extra_headers"] = self.extra_headers
        resp = await self.client.chat.completions.create(**kwargs)
        text: list[str] = []
        parts: dict[int, dict[str, Any]] = {}  # tool-call fragments by index
        async for chunk in resp:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if getattr(delta, "content", None):
                text.append(delta.content)
                yield TextDelta(delta.content)
            for i, tc in enumerate(getattr(delta, "tool_calls", None) or []):
                idx = tc.index if getattr(tc, "index", None) is not None else len(parts) + i
                p = parts.setdefault(idx, {"id": None, "name": "", "args": "", "extra": None})
                if tc.id:
                    p["id"] = tc.id
                extra = getattr(tc, "extra_content", None) or (getattr(tc, "model_extra", None) or {}).get(
                    "extra_content")
                if extra:
                    p["extra"] = extra
                fn = tc.function
                if fn is not None:
                    if fn.name:
                        p["name"] = fn.name
                    if fn.arguments:
                        p["args"] += fn.arguments
        calls = []
        for _, p in sorted(parts.items()):
            try:
                args = json.loads(p["args"]) if p["args"].strip() else {}
            except json.JSONDecodeError:
                args = {}
                log.warning("%s sent bad tool args for %s: %r", self.name, p["name"], p["args"])
            calls.append(ToolCall(p["id"] or f"call_{secrets.token_hex(4)}", p["name"], args, p["extra"]))
        yield Final("".join(text), calls)


# ---------------------------------------------------------------- router
class AllProvidersFailed(RuntimeError):
    pass


# Quota that will not come back within minutes: daily caps, credits used up.
LONG_QUOTA_HINTS = ("perday", "per day", "per_day", "tokens per day", "requests per day", "daily",
                    "insufficient", "credit balance", "out of credits")


def _error_text(exc: Exception) -> str:
    return (str(exc) + " " + str(getattr(exc, "body", "") or "")).lower()


def retry_hint(exc: Exception) -> float | None:
    """Seconds the provider asked us to wait: Retry-After header, Gemini retryDelay, Groq 'try again in'."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        if headers.get("retry-after") is not None:
            return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        pass
    text = _error_text(exc)
    m = re.search(r"retrydelay['\"]?\s*:\s*['\"]?([\d.]+)s", text)
    if m:
        return float(m.group(1))
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", text)
    if m:
        return int(m.group(1) or 0) * 60 + float(m.group(2))
    return None


def cooldown_for(exc: Exception) -> float:
    """How long to skip a provider after this error."""
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    text = _error_text(exc)
    exhausted = float(os.getenv("LLM_COOLDOWN_EXHAUSTED", 3600))
    if status in (401, 402, 403):
        return exhausted                                          # bad key / no credits: skip for an hour
    if any(h in text for h in LONG_QUOTA_HINTS):
        return exhausted                                          # daily cap or credits used up
    if status == 429:                                             # per-minute limit: wait as told, or 30s
        hint = retry_hint(exc)
        return min(hint + 0.5, 120.0) if hint else float(os.getenv("LLM_COOLDOWN_RATELIMIT", 30))
    return float(os.getenv("LLM_COOLDOWN_ERROR", 15))             # outage, timeout, 5xx, provider-specific 400


OnSwitch = Callable[[str, str, str | None], None]  # (provider, model, failed_provider)


class Router:
    def __init__(self, providers: list[Provider], clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Any] = asyncio.sleep, max_wait: float | None = None) -> None:
        if not providers:
            raise AllProvidersFailed(
                "No LLM provider configured. Set LLM_PROVIDERS and at least one key, e.g. GEMINI_API_KEY.")
        self.providers = providers
        self.clock = clock
        self.sleep = sleep
        # When every provider is rate-limited, wait up to this long for the first one to come back.
        self.max_wait = float(os.getenv("LLM_MAX_WAIT", 20)) if max_wait is None else max_wait
        self.down_until: dict[str, float] = {}
        self.last_error: dict[str, str] = {}

    def ready(self) -> list[Provider]:
        now = self.clock()
        return [p for p in self.providers if self.down_until.get(p.name, 0) <= now]

    def status(self) -> list[dict]:
        now = self.clock()
        return [{"name": p.name, "model": p.model,
                 "cooldown_s": max(0, round(self.down_until.get(p.name, 0) - now)),
                 "last_error": self.last_error.get(p.name)} for p in self.providers]

    async def stream(self, system: str, tools: list[dict], history: list[dict], max_tokens: int = 400,
                     on_switch: OnSwitch | None = None) -> AsyncIterator[TextDelta | Final]:
        failed: str | None = None
        errors: list[str] = []
        waited = 0.0
        while True:
            ready = self.ready()
            if not ready:
                delay = min(self.down_until.get(p.name, 0) for p in self.providers) - self.clock()
                if waited + delay > self.max_wait:
                    raise AllProvidersFailed("All LLM providers failed: " + (" | ".join(errors) or str(self.status())))
                log.info("all LLM providers busy; waiting %.1fs for the first to recover", delay)
                await self.sleep(max(delay, 0.05))
                waited += max(delay, 0.05)
                continue
            for p in ready:
                spoke = False
                try:
                    if on_switch:
                        on_switch(p.name, p.model, failed)
                    async for ev in p.stream(system, tools, history, max_tokens):
                        if isinstance(ev, TextDelta):
                            spoke = True
                        yield ev
                    self.down_until.pop(p.name, None)
                    return
                except Exception as exc:  # noqa: BLE001 - any provider failure means "try the next one"
                    wait = cooldown_for(exc)
                    self.down_until[p.name] = self.clock() + wait
                    detail = getattr(exc, "body", None) or str(exc)
                    self.last_error[p.name] = f"{type(exc).__name__}: {str(detail)[:300]}"
                    errors.append(f"{p.name}: {self.last_error[p.name]}")
                    log.warning("LLM provider %s failed (%s); skipping it for %.0fs",
                                p.name, self.last_error[p.name][:160], wait)
                    failed = p.name
                    if spoke:
                        yield TextDelta(" ")  # next provider restarts the reply; keep words apart

    async def vision(self, prompt: str, image: bytes, mime: str) -> str:
        """Ask a vision-capable provider about an image, with the same failover and cooldowns."""
        errors = []
        candidates = [p for p in self.ready() if getattr(p, "vision", False)]
        for p in candidates:
            try:
                out = await p.see(prompt, image, mime)
                self.down_until.pop(p.name, None)
                return out
            except Exception as exc:  # noqa: BLE001
                self.down_until[p.name] = self.clock() + cooldown_for(exc)
                errors.append(f"{p.name}: {type(exc).__name__}: {str(exc)[:120]}")
        raise AllProvidersFailed("No vision provider worked: " + (" | ".join(errors) or "none configured"))

    async def complete(self, system: str, text: str, max_tokens: int = 300) -> str:
        out = ""
        async for ev in self.stream(system, [], [{"role": "user", "text": text}], max_tokens):
            if isinstance(ev, Final):
                out = ev.text
        return out.strip()


# ---------------------------------------------------------------- config from env
# Model names change often. Override with <NAME>_MODEL; list models with GET <base_url>/models.
PRESETS: dict[str, dict[str, Any]] = {
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
               "model": "gemini-flash-lite-latest", "extra": {"reasoning_effort": "low"},
               "placeholder_signature": "skip_thought_signature_validator", "vision": True},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "qwen/qwen3.8-27b",
             "extra": {"reasoning_effort": "low", "temperature": 0.3}},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "model": "meta-llama/llama-3.3-70b-instruct:free"},
    "cerebras": {"base_url": "https://api.cerebras.ai/v1", "model": "llama-3.3-70b"},
    "ollama": {"base_url": "http://localhost:11434/v1", "model": "qwen2.5:3b"},
    "anthropic": {"model": "claude-sonnet-5-5"},
}


def providers_from_env(name: str, env: dict[str, str] | None = None) -> list[Provider]:
    """Build providers from <NAME>_API_KEY / <NAME>_MODEL / <NAME>_BASE_URL.

    <NAME>_API_KEY may hold several comma-separated keys (e.g. two free accounts); each key becomes
    its own entry with its own quota and cooldown: "gemini", "gemini#2", ...
    """
    env = os.environ if env is None else env
    base = name.partition(":")[0].upper().replace("-", "_")
    keys = [k.strip() for k in (env.get(f"{base}_API_KEY") or "").split(",") if k.strip()]
    if len(keys) <= 1:
        p = provider_from_env(name, env)
        return [p] if p else []
    out = []
    for i, k in enumerate(keys, start=1):
        p = provider_from_env(name, {**env, f"{base}_API_KEY": k})
        if p:
            p.name = name if i == 1 else f"{name}#{i}"
            out.append(p)
    return out


def provider_from_env(name: str, env: dict[str, str] | None = None) -> Provider | None:
    """Build one provider from <NAME>_API_KEY / <NAME>_MODEL / <NAME>_BASE_URL. None if not configured."""
    env = os.environ if env is None else env
    # "groq:openai/gpt-oss-20b" = groq's key and URL with a different model. Each entry gets its own
    # cooldown, so several models on one free account give more requests per minute.
    base_name, _, model_override = name.partition(":")
    key_prefix = base_name.upper().replace("-", "_")
    preset = PRESETS.get(base_name, {})
    key = env.get(f"{key_prefix}_API_KEY")
    model = model_override or env.get(f"{key_prefix}_MODEL") or preset.get("model")
    base_url = env.get(f"{key_prefix}_BASE_URL") or preset.get("base_url")
    if base_name != "ollama" and not key:
        return None
    if not model:
        log.warning("Provider %s has no model; set %s_MODEL", name, key_prefix)
        return None
    if base_name == "anthropic":
        return AnthropicProvider(name, model, api_key=key)
    if not base_url:
        log.warning("Provider %s has no base URL; set %s_BASE_URL", name, key_prefix)
        return None
    headers = {"X-Title": "Bolo"} if base_name == "openrouter" else None
    extra = dict(preset.get("extra", {}))
    if env.get(f"{key_prefix}_EXTRA"):  # JSON merged into each request, e.g. {"reasoning_effort":"none"}
        extra.update(json.loads(env[f"{key_prefix}_EXTRA"]))
    return OpenAICompatProvider(name, model, base_url=base_url, api_key=key, extra_headers=headers,
                                extra_params=extra, placeholder_signature=preset.get("placeholder_signature"),
                                vision=bool(preset.get("vision")) or env.get(f"{key_prefix}_VISION") == "1")


DEFAULT_PROVIDERS = ("gemini,gemini:gemini-3.1-flash-lite,groq,groq:openai/gpt-oss-120b,openrouter,anthropic")


def router_from_env(var: str = "LLM_PROVIDERS", default: str = DEFAULT_PROVIDERS) -> Router:
    names = [n.strip() for n in os.getenv(var, os.getenv("LLM_PROVIDERS", default)).split(",") if n.strip()]
    providers = [p for n in names for p in providers_from_env(n)]
    log.info("%s: %s", var, [f"{p.name}:{p.model}" for p in providers] or "none configured")
    return Router(providers)

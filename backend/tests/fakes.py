"""Scripted stand-in for anthropic.AsyncAnthropic so tests run offline."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from anthropic.types import TextBlock, ToolUseBlock


def text(t: str) -> TextBlock:
    return TextBlock(type="text", text=t)


def tool(name: str, **inp: Any) -> ToolUseBlock:
    tool.n += 1
    return ToolUseBlock(type="tool_use", id=f"toolu_{tool.n}", name=name, input=inp)


tool.n = 0


class _Stream:
    def __init__(self, blocks: list, stop: str) -> None:
        self.blocks, self.stop = blocks, stop

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    @property
    def text_stream(self):
        async def gen():
            for b in self.blocks:
                if b.type == "text":
                    for word in b.text.split(" "):
                        yield word + " "
        return gen()

    async def get_final_message(self):
        return SimpleNamespace(content=self.blocks, stop_reason=self.stop)


class FakeMessages:
    def __init__(self, script: list[list]) -> None:
        """script: one list of blocks per model call. Tool-use stop reason is inferred."""
        self.script = list(script)
        self.calls: list[dict] = []

    def stream(self, **kw):
        self.calls.append(kw)
        blocks = self.script.pop(0) if self.script else [text("Okay.")]
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
        return _Stream(blocks, stop)

    async def create(self, **kw):
        return SimpleNamespace(content=[text("[en] " + kw["messages"][0]["content"])])


class FakeClient:
    def __init__(self, script: list[list] | None = None) -> None:
        self.messages = FakeMessages(script or [])


def fake_router(script: list[list] | None = None):
    """Router with one Anthropic-shaped fake provider."""
    from bolo.llm import AnthropicProvider, Router

    return Router([AnthropicProvider("fake", "fake-model", client=FakeClient(script))])


class FakeOlostep:
    """Stands in for bolo.olostep.Olostep in API tests."""

    def __init__(self, pages=None, json_content=None, markdown="", search=None, error=None):
        from bolo.olostep import OlostepError

        self.pages, self.json_content, self.markdown, self.results = pages or [], json_content, markdown, search or []
        self.error = OlostepError(error) if error else None
        self.configured, self.credits_used, self.requests_made, self.calls = True, 0.0, 0, []

    def status(self) -> dict:
        return {"configured": True, "credits_used": self.credits_used, "requests_made": self.requests_made,
                "keys": 1, "keys_usable": 1, "active_key": 1}

    async def scrape(self, url, formats=("markdown",), llm_schema=None):
        self.calls.append(("scrape", url))
        if self.error:
            raise self.error
        self.credits_used += 1
        return {"markdown_content": self.markdown, "json_content": self.json_content}

    async def crawl(self, start_url, max_pages=15, timeout_s=90):
        self.calls.append(("crawl", start_url))
        if self.error:
            raise self.error
        return self.pages

    async def search(self, query):
        self.calls.append(("search", query))
        if self.error:
            raise self.error
        return self.results

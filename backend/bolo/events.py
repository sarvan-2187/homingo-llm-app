"""In-process pub/sub so the dashboard can watch calls live."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

ALL = "*"


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, topic: str = ALL) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subs[topic].add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue, topic: str = ALL) -> None:
        self._subs[topic].discard(q)

    def publish(self, topic: str, event: dict[str, Any]) -> None:
        for key in (topic, ALL):
            for q in list(self._subs.get(key, ())):
                try:
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    pass  # slow dashboard client: drop rather than block the call


bus = EventBus()

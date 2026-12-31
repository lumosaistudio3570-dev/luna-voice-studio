from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from threading import RLock
from typing import Any, Callable


@dataclass(frozen=True)
class Event:
    topic: str
    payload: Any = None


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Callable[[Event], None]]] = defaultdict(list)
        self._lock = RLock()

    def subscribe(self, topic: str, handler: Callable[[Event], None]) -> Callable[[], None]:
        with self._lock:
            self._handlers[topic].append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._handlers.get(topic, [])
                if handler in handlers:
                    handlers.remove(handler)
                if not handlers:
                    self._handlers.pop(topic, None)
        return unsubscribe

    def subscriber_count(self) -> int:
        with self._lock:
            return sum(len(items) for items in self._handlers.values())

    def publish(self, topic: str, payload: Any = None) -> None:
        event = Event(topic=topic, payload=payload)
        with self._lock:
            direct = tuple(self._handlers.get(topic, ()))
            wildcard = tuple(self._handlers.get("*", ())) if topic != "*" else ()
        # Wildcard observers are intentionally read-only consumers such as
        # Activity History. Existing topic-specific semantics stay unchanged.
        for handler in (*direct, *wildcard):
            handler(event)

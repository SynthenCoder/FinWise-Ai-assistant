"""Tiny in-memory conversation memory so follow-ups like "and last month?" work."""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field

ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@dataclass
class ConversationState:
    last_intent: str | None = None
    last_category: str | None = None
    last_month: str | None = None
    history: list[tuple[str, str]] = field(default_factory=list)  # (role, text)
    touched: float = field(default_factory=time.time)

    def remember(self, role: str, text: str, limit: int = 8) -> None:
        self.history.append((role, text[:2000]))
        del self.history[:-limit]


class StateStore:
    """Bounded LRU with expiry; never grows without limit."""

    def __init__(self, max_items: int = 500, ttl_seconds: int = 2 * 3600):
        self._items: OrderedDict[str, ConversationState] = OrderedDict()
        self._lock = threading.Lock()
        self.max_items, self.ttl = max_items, ttl_seconds

    def get(self, conversation_id: str | None) -> ConversationState:
        if not conversation_id or not ID_RE.match(conversation_id):
            return ConversationState()  # anonymous: no memory
        now = time.time()
        with self._lock:
            state = self._items.get(conversation_id)
            if state is None or now - state.touched > self.ttl:
                state = ConversationState()
            state.touched = now
            self._items[conversation_id] = state
            self._items.move_to_end(conversation_id)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)
            return state

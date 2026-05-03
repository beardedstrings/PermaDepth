"""Scrollable message log.

Holds a long history (default 1000 entries) so the player can page back
through everything that's happened. Repeated identical messages stack
into a single entry with a counter, the way modern roguelikes do it.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass
class Message:
    text: str
    color: str = "white"
    count: int = 1


class MessageLog:
    def __init__(self, max_history: int = 1000) -> None:
        self.messages: deque[Message] = deque(maxlen=max_history)
        # 0 = pinned to bottom (most recent). Larger = scrolled further back.
        self.scroll_offset: int = 0

    def add(self, text: str, color: str = "white", *, stack: bool = True) -> None:
        if (
            stack
            and self.messages
            and self.messages[-1].text == text
            and self.messages[-1].color == color
        ):
            self.messages[-1].count += 1
        else:
            self.messages.append(Message(text=text, color=color))
        # Snap back to the bottom when something new happens.
        self.scroll_offset = 0

    def scroll(self, delta: int) -> None:
        """Positive delta = scroll back in time, negative = forward."""
        max_offset = max(0, len(self.messages) - 1)
        self.scroll_offset = max(0, min(self.scroll_offset + delta, max_offset))

    def visible(self, count: int) -> list[Message]:
        """Return up to `count` messages, accounting for scroll offset."""
        if not self.messages:
            return []
        total = len(self.messages)
        end = total - self.scroll_offset
        start = max(0, end - count)
        return list(self.messages)[start:end]

    def reset_scroll(self) -> None:
        self.scroll_offset = 0

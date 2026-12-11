from __future__ import annotations

from collections.abc import Iterable
from typing import SupportsIndex

MAX_MESSAGES = 500
# Rows under the HUD that show messages, and the marker a "more" page ends with.
MESSAGE_ROWS = 3
MORE_MARKER = "-- more --"


def collapsed_text(text: str, count: int) -> str:
    """Display form of a message repeated ``count`` times in a row."""
    return text if count <= 1 else f"{text} (x{count})"


class MessageLog(list[str]):
    """The game's message list: a ``list[str]`` that collapses repeats and caps its length.

    Appending the same text as the previous message replaces the last line with
    ``"<text> (xN)"`` instead of adding a line. The log keeps at most ``cap``
    lines, dropping the oldest. ``version`` counts appends (collapsed ones
    included), so callers can tell that something new was logged even when the
    length did not change. ``lines_added`` counts new lines only (a collapsed repeat
    adds none); it never goes down, so it marks what the player has read.
    """

    def __init__(self, messages: Iterable[str] = (), cap: int = MAX_MESSAGES) -> None:
        super().__init__()
        self.cap: int = cap
        self.version: int = 0
        self.lines_added: int = 0
        self._last_text: str | None = None
        self._last_count: int = 0
        for message in messages:
            self.append(message)

    def append(self, message: str) -> None:
        message = str(message)
        self.version += 1
        if self and message == self._last_text:
            self._last_count += 1
            self[-1] = collapsed_text(message, self._last_count)
            return
        super().append(message)
        self.lines_added += 1
        self._last_text = message
        self._last_count = 1
        overflow = len(self) - self.cap
        if overflow > 0:
            del self[:overflow]

    def extend(self, messages: Iterable[str]) -> None:
        for message in messages:
            self.append(message)

    def pop(self, index: SupportsIndex = -1) -> str:
        removed = super().pop(index)
        self._last_text = None
        self._last_count = 0
        return removed

    def clear(self) -> None:
        super().clear()
        self._last_text = None
        self._last_count = 0


def clamp_offset(offset: int, total: int, page: int) -> int:
    """Keep a scroll-back offset (lines up from the newest) inside the log."""
    return max(0, min(offset, total - page))


def log_window(total: int, page: int, offset: int) -> tuple[int, int]:
    """Slice bounds ``(start, end)`` of the lines shown when scrolled ``offset`` lines back."""
    page = max(1, page)
    offset = clamp_offset(offset, total, page)
    end = total - offset
    return max(0, end - page), end


def with_article(name: str) -> str:
    """``name`` with "a" or "an" in front ("an Arrow", "a Health Potion")."""
    return f"{'an' if name[:1].lower() in 'aeiou' else 'a'} {name}"


def plural(name: str, count: int) -> str:
    """``name`` in the plural when ``count`` is not 1 ("Arrows", "Crossbow Bolts")."""
    if count == 1:
        return name
    if name.endswith(('s', 'x', 'ch', 'sh')):
        return f"{name}es"
    return f"{name}s"


def unread_lines(log: MessageLog, read_mark: int) -> list[str]:
    """Lines added to ``log`` since ``lines_added`` was ``read_mark`` (those still kept)."""
    count = min(max(0, log.lines_added - read_mark), len(log))
    return [str(m) for m in log[len(log) - count:]] if count else []


def more_pages(lines: list[str], rows: int = MESSAGE_ROWS) -> list[list[str]]:
    """Split unread ``lines`` into "more" pages: each holds ``rows - 1`` lines and the
    ``MORE_MARKER``; the last ``rows`` lines are left for the normal message area, so
    no pages at all when they fit."""
    per_page = max(1, rows - 1)
    pages: list[list[str]] = []
    start = 0
    while len(lines) - start > rows:
        pages.append(lines[start:start + per_page] + [MORE_MARKER])
        start += per_page
    return pages

"""Drawing and keyboard input shared by the terminal and graphical displays."""
from __future__ import annotations

import curses
import os
from abc import ABC, abstractmethod
from collections.abc import Callable
from time import monotonic
from typing import TYPE_CHECKING, TypeAlias

from classes.map_view import snapshot_map

if TYPE_CHECKING:
    from classes.game import Game

NO_KEY = -1
CLOSE_WINDOW = -2
TEXT_INPUT_BASE = 0x110000
MIN_TERMINAL_ROWS = 10
MIN_TERMINAL_COLS = 40


class Display(ABC):
    label = "Terminal"
    min_rows = MIN_TERMINAL_ROWS
    min_cols = MIN_TERMINAL_COLS
    # Keys whose auto-repeat counts as fresh presses while a key is held (set by the main loop).
    repeat_keys: frozenset[int] = frozenset()

    @abstractmethod
    def getmaxyx(self) -> tuple[int, int]: ...

    @abstractmethod
    def clear(self) -> None: ...

    @abstractmethod
    def addstr(self, row: int, col: int, text: str, style: int = 0) -> None: ...

    @abstractmethod
    def refresh(self) -> None: ...

    @abstractmethod
    def colour_pair(self, pair: int) -> int: ...

    @abstractmethod
    def draw_map(self, game: Game) -> None: ...

    @abstractmethod
    def read_key(self, timeout: int = -1, *, text: bool = False) -> int: ...

    @abstractmethod
    def put_back(self, key: int) -> None: ...

    @abstractmethod
    def resize(self) -> None: ...

    def disturb(self) -> None:
        """Something needs the player's attention: drop keys typed or repeated ahead."""

    def interrupted(self, redraw: Callable[[], None], *, delay: int = 0, keep_key: bool = False) -> bool:
        """Poll an ongoing action, redrawing on resize and preserving a window close."""
        deadline = monotonic() + delay / 1000
        while (key := self.read_key(delay)) == curses.KEY_RESIZE:
            self.resize()
            redraw()
            if terminal_too_small(self):
                return True
            delay = max(0, round((deadline - monotonic()) * 1000))
        if key == NO_KEY:
            return False
        if keep_key or key == CLOSE_WINDOW:
            self.put_back(key)
        return True


class TerminalDisplay(Display):
    def __init__(self, window: curses.window) -> None:
        self.window = window

    def getmaxyx(self) -> tuple[int, int]:
        return self.window.getmaxyx()

    def clear(self) -> None:
        self.window.clear()

    def addstr(self, row: int, col: int, text: str, style: int = 0) -> None:
        self.window.addstr(row, col, text, style)

    def refresh(self) -> None:
        self.window.refresh()

    def colour_pair(self, pair: int) -> int:
        return curses.color_pair(pair)

    def draw_map(self, game: Game) -> None:
        rows, cols = self.getmaxyx()
        for cell in snapshot_map(game, cols, rows - 6).cells:
            appearance = cell.appearance
            if appearance.colour_pair is None:
                self.window.addch(cell.y, cell.x, appearance.glyph)
                continue
            attr = self.colour_pair(appearance.colour_pair)
            if appearance.dim:
                attr |= curses.A_DIM
            if appearance.bold:
                attr |= curses.A_BOLD
            if appearance.reverse:
                attr |= curses.A_REVERSE
            self.window.addch(cell.y, cell.x, appearance.glyph, attr)

    def read_key(self, timeout: int = -1, *, text: bool = False) -> int:
        self.window.timeout(timeout)
        try:
            if text:
                char = self.window.get_wch()
                if isinstance(char, str):
                    return TEXT_INPUT_BASE + ord(char) if char.isprintable() else ord(char)
                return char
            return self.window.getch()
        except curses.error:
            return NO_KEY
        finally:
            if timeout != -1:
                self.window.timeout(-1)

    def put_back(self, key: int) -> None:
        curses.ungetch(key)

    def disturb(self) -> None:
        # The terminal repeats a held key itself; flushing stops the keys it queued.
        try:
            curses.flushinp()
        except curses.error:
            pass

    def resize(self) -> None:
        try:
            if os.name == 'nt' and hasattr(curses, "resize_term"):
                curses.resize_term(0, 0)
            if hasattr(curses, "update_lines_cols"):
                curses.update_lines_cols()
        except curses.error:
            pass
        self.clear()


Screen: TypeAlias = Display | curses.window


def as_display(screen: Screen) -> Display:
    return screen if isinstance(screen, Display) else TerminalDisplay(screen)


def screen_colour(screen: Screen, pair: int) -> int:
    return screen.colour_pair(pair) if isinstance(screen, Display) else curses.color_pair(pair)


def terminal_too_small(screen: Screen) -> bool:
    height, width = screen.getmaxyx()
    if isinstance(screen, Display):
        return height < screen.min_rows or width < screen.min_cols
    return height < MIN_TERMINAL_ROWS or width < MIN_TERMINAL_COLS

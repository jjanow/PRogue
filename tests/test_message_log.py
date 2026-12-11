from __future__ import annotations

import curses
from unittest.mock import MagicMock, patch

from classes.game import Game
from classes.message_log import MAX_MESSAGES, MessageLog, clamp_offset, collapsed_text, log_window


class TestCollapse:
    def test_repeats_collapse_into_one_line(self) -> None:
        log = MessageLog()
        for _ in range(3):
            log.append("You hit the goblin.")
        assert list(log) == ["You hit the goblin. (x3)"]

    def test_only_consecutive_repeats_collapse(self) -> None:
        log = MessageLog(["a", "b", "a"])
        assert list(log) == ["a", "b", "a"]

    def test_collapse_restarts_after_a_different_message(self) -> None:
        log = MessageLog(["a", "a", "b", "a", "a"])
        assert list(log) == ["a (x2)", "b", "a (x2)"]

    def test_collapsed_text(self) -> None:
        assert collapsed_text("x", 1) == "x"
        assert collapsed_text("x", 4) == "x (x4)"

    def test_version_counts_collapsed_appends(self) -> None:
        log = MessageLog()
        log.append("a")
        log.append("a")
        assert log.version == 2
        assert len(log) == 1

    def test_pop_then_same_message_is_a_new_line(self) -> None:
        log = MessageLog(["a", "q"])
        log.pop()
        log.append("q")
        assert list(log) == ["a", "q"]

    def test_clear_resets_collapse(self) -> None:
        log = MessageLog(["a"])
        log.clear()
        log.append("a")
        assert list(log) == ["a"]

    def test_extend_collapses(self) -> None:
        log = MessageLog()
        log.extend(["a", "a"])
        assert list(log) == ["a (x2)"]


class TestCap:
    def test_default_cap_is_500(self) -> None:
        log = MessageLog(f"m{i}" for i in range(MAX_MESSAGES + 20))
        assert MAX_MESSAGES == 500
        assert len(log) == 500
        assert log[0] == "m20"
        assert log[-1] == f"m{MAX_MESSAGES + 19}"

    def test_custom_cap(self) -> None:
        log = MessageLog(["a", "b", "c", "d"], cap=2)
        assert list(log) == ["c", "d"]


class TestWindow:
    def test_newest_page_at_offset_zero(self) -> None:
        assert log_window(100, 10, 0) == (90, 100)

    def test_scrolled_back(self) -> None:
        assert log_window(100, 10, 25) == (65, 75)

    def test_offset_clamped_to_oldest_page(self) -> None:
        assert log_window(100, 10, 999) == (0, 10)

    def test_short_log(self) -> None:
        assert log_window(3, 10, 5) == (0, 3)

    def test_clamp_offset(self) -> None:
        assert clamp_offset(-4, 100, 10) == 0
        assert clamp_offset(95, 100, 10) == 90
        assert clamp_offset(5, 3, 10) == 0


class TestGameMessages:
    def test_assigning_a_list_wraps_it(self, minimal_game: Game) -> None:
        minimal_game.messages = ["a", "a"]
        assert isinstance(minimal_game.messages, MessageLog)
        assert list(minimal_game.messages) == ["a (x2)"]


class TestLogScreen:
    def _open(self, game: Game, count: int) -> None:
        game.messages = [f"m{i}" for i in range(count)]
        game.screen_height = 12  # page of 10 lines
        game.handle_input(ord('M'))

    def test_m_opens_and_esc_closes(self, minimal_game: Game) -> None:
        self._open(minimal_game, 5)
        assert minimal_game.message_log_mode
        minimal_game.handle_input(27)
        assert not minimal_game.message_log_mode

    def test_ctrl_p_opens(self, minimal_game: Game) -> None:
        minimal_game.handle_input(16)
        assert minimal_game.message_log_mode

    def test_opening_takes_no_turn(self, minimal_game: Game) -> None:
        turns = minimal_game.turn_count
        self._open(minimal_game, 5)
        assert minimal_game.turn_count == turns

    def test_paging_and_scrolling(self, minimal_game: Game) -> None:
        self._open(minimal_game, 40)
        minimal_game.handle_input(curses.KEY_PPAGE)
        assert minimal_game.message_log_offset == 10
        minimal_game.handle_input(curses.KEY_UP)
        assert minimal_game.message_log_offset == 11
        minimal_game.handle_input(curses.KEY_DOWN)
        minimal_game.handle_input(curses.KEY_NPAGE)
        assert minimal_game.message_log_offset == 0
        minimal_game.handle_input(curses.KEY_HOME)
        assert minimal_game.message_log_offset == 30
        minimal_game.handle_input(curses.KEY_END)
        assert minimal_game.message_log_offset == 0

    def test_log_keys_do_not_leak_to_game_commands(self, minimal_game: Game) -> None:
        self._open(minimal_game, 5)
        minimal_game.handle_input(ord('d'))
        minimal_game.handle_input(ord('i'))
        assert not minimal_game.drop_mode
        assert not minimal_game.inventory_mode
        assert minimal_game.message_log_mode

    def test_renderer_page_lines(self, minimal_game: Game) -> None:
        self._open(minimal_game, 40)
        minimal_game.message_log_offset = 10
        assert minimal_game.renderer.message_log_lines(10) == [f"m{i}" for i in range(20, 30)]

    def test_draw_message_log(self, minimal_game: Game) -> None:
        self._open(minimal_game, 40)
        screen = MagicMock()
        screen.getmaxyx.return_value = (12, 40)
        with patch('curses.color_pair', return_value=0):
            minimal_game.renderer.draw_message_log(screen)
        texts = [call.args[2] for call in screen.addstr.call_args_list]
        assert "m39" in texts
        assert texts[-1] == "Lines 31-40 of 40"
        assert all(len(t) <= 39 for t in texts)


def test_with_article_and_plural() -> None:
    from classes.message_log import plural, with_article
    assert with_article("Arrow") == "an Arrow"
    assert with_article("Health Potion") == "a Health Potion"
    assert plural("Arrow", 1) == "Arrow"
    assert plural("Arrow", 3) == "Arrows"
    assert plural("Torch", 2) == "Torches"


# --- the "more" prompt ------------------------------------------------------

from classes.message_log import MORE_MARKER, more_pages, unread_lines  # noqa: E402
from classes.options import Options  # noqa: E402


class TestMore:
    def test_lines_added_skips_collapsed_repeats(self) -> None:
        log = MessageLog(["a", "a", "b"])
        assert log.lines_added == 2

    def test_lines_added_keeps_counting_past_the_cap(self) -> None:
        log = MessageLog(cap=3)
        for i in range(5):
            log.append(str(i))
        assert log.lines_added == 5 and list(log) == ["2", "3", "4"]

    def test_unread_lines(self) -> None:
        log = MessageLog(["a", "b"])
        mark = log.lines_added
        log.extend(["c", "d"])
        assert unread_lines(log, mark) == ["c", "d"]
        assert unread_lines(log, log.lines_added) == []

    def test_unread_lines_only_returns_what_the_log_still_holds(self) -> None:
        log = MessageLog(cap=2)
        log.extend(["a", "b", "c"])
        assert unread_lines(log, 0) == ["b", "c"]

    def test_no_pages_when_the_lines_fit(self) -> None:
        assert more_pages(["a", "b", "c"]) == []
        assert more_pages([]) == []

    def test_pages_leave_the_last_three_for_the_message_area(self) -> None:
        pages = more_pages(["1", "2", "3", "4", "5", "6", "7"])
        assert pages == [["1", "2", MORE_MARKER], ["3", "4", MORE_MARKER]]
        # What is left ("5" "6" "7") is the normal three-line message area.

    def test_game_pages_unread_messages_once(self, minimal_game: Game) -> None:
        minimal_game.mark_messages_read()
        minimal_game.messages.extend(["1", "2", "3", "4", "5"])
        assert minimal_game.take_more_pages() == [["1", "2", MORE_MARKER]]
        assert minimal_game.take_more_pages() == []

    def test_option_off_or_borg_means_no_pages(self, minimal_game: Game) -> None:
        minimal_game.options = Options(more_prompt=False)
        minimal_game.messages.extend(["1", "2", "3", "4", "5"])
        assert minimal_game.take_more_pages() == []
        minimal_game.options = Options()
        minimal_game.borg = MagicMock()
        minimal_game.messages.extend(["1", "2", "3", "4", "5"])
        assert minimal_game.take_more_pages() == []

    def test_a_new_log_counts_as_read(self, minimal_game: Game) -> None:
        minimal_game.messages = ["a"] * 1 + ["b", "c", "d", "e", "f"]
        assert minimal_game.take_more_pages() == []

    def test_renderer_shows_the_page_while_waiting(self, minimal_game: Game) -> None:
        minimal_game.renderer.more_page = ["x", "y", MORE_MARKER]
        assert minimal_game.renderer.message_lines() == ["x", "y", MORE_MARKER]
        colours = minimal_game.renderer.message_line_colours()
        assert colours[2] == curses.A_REVERSE and colours[0] == 0

    def test_on_map_screen(self, minimal_game: Game) -> None:
        assert minimal_game.on_map_screen()
        minimal_game.inventory_mode = True
        assert not minimal_game.on_map_screen()

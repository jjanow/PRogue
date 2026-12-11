"""Tests for the crash handler and terminal resize handling in pRoguelike.py."""
from __future__ import annotations

import curses
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

import pRoguelike
from classes.game import Game
from classes.renderer import MIN_TERMINAL_COLS, MIN_TERMINAL_ROWS, draw_safely, terminal_too_small
from classes.save_manager import EMERGENCY_SLOT, SaveManager
from tests.conftest import _apply_minimal_map  # pyright: ignore[reportPrivateUsage]


def _screen(rows: int = 24, cols: int = 80) -> MagicMock:
    screen = MagicMock()
    screen.getmaxyx.return_value = (rows, cols)
    return screen


class CrashTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.save_dir = Path(self._tmp.name) / "saves"
        self.screen = _screen()
        self.game = Game.create_minimal(24, 80, self.screen)
        _apply_minimal_map(self.game)
        self.game.save_manager = SaveManager(save_dir=str(self.save_dir))

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestCrashHandler(CrashTestCase):
    def _crash(self) -> pRoguelike.GameCrashed:
        self.screen.getch.return_value = ord('x')
        with patch.object(self.game, 'handle_input', side_effect=RuntimeError("boom")):
            with self.assertRaises(pRoguelike.GameCrashed) as ctx:
                pRoguelike._run_main_loop(self.screen, self.game)  # pyright: ignore[reportPrivateUsage]
        return ctx.exception

    def test_forced_exception_leaves_loadable_save(self) -> None:
        self.game.player.name = "Crashy"
        self.game.player.x, self.game.player.y = 6, 5
        self.game.player.money = 123
        self.game.turn_count = 42
        self.game.dungeon_level = 3
        crash = self._crash()

        self.assertEqual(crash.save_path, self.save_dir / "crash_save.json")
        assert crash.save_path is not None
        self.assertTrue(crash.save_path.exists())
        self.assertIsInstance(crash.error, RuntimeError)

        data = json.loads(crash.save_path.read_text())
        self.assertEqual(data['seed'], self.game.seed)
        self.assertIsNotNone(data['rng_state'])

        loaded = Game.create_minimal(24, 80, _screen())
        SaveManager(save_dir=str(self.save_dir)).load_game(loaded, EMERGENCY_SLOT)
        self.assertEqual(loaded.player.name, "Crashy")
        self.assertEqual((loaded.player.x, loaded.player.y), (6, 5))
        self.assertEqual(loaded.player.money, 123)
        self.assertEqual(loaded.turn_count, 42)
        self.assertEqual(loaded.dungeon_level, 3)
        self.assertEqual(loaded.map, self.game.map)

    def test_traceback_log_written(self) -> None:
        crash = self._crash()
        assert crash.log_path is not None
        text = crash.log_path.read_text(encoding="utf-8")
        self.assertIn("RuntimeError: boom", text)
        self.assertIn("Traceback", text)
        self.assertIn(str(crash.save_path), text)
        report = crash.report()
        self.assertIn(str(crash.save_path), report)
        self.assertIn(str(crash.log_path), report)

    def test_player_slot_untouched(self) -> None:
        manager = self.game.save_manager
        manager.save_game(self.game, 1)
        before = manager.slot_path(1).read_text()
        self.game.player.name = "Later"
        self._crash()
        self.assertEqual(manager.slot_path(1).read_text(), before)

    def test_no_save_after_the_run_ended(self) -> None:
        self.game.game_over = True
        crash = self._crash()
        self.assertIsNone(crash.save_path)
        self.assertFalse((self.save_dir / "crash_save.json").exists())
        assert crash.log_path is not None
        self.assertIn("run was over", crash.log_path.read_text(encoding="utf-8"))
        self.assertIn("could not be saved", crash.report())

    def test_failed_emergency_save_still_logs(self) -> None:
        with patch.object(self.game.save_manager, 'save_game', side_effect=OSError("disk full")):
            crash = self._crash()
        self.assertIsNone(crash.save_path)
        assert crash.log_path is not None
        text = crash.log_path.read_text(encoding="utf-8")
        self.assertIn("disk full", text)
        self.assertIn("RuntimeError: boom", text)

    def test_end_run_deletes_crash_save_when_playing_it(self) -> None:
        manager = self.game.save_manager
        manager.save_game(self.game, EMERGENCY_SLOT)
        self.game.active_save_slot = EMERGENCY_SLOT
        self.game.end_run()
        self.assertFalse(manager.slot_path(EMERGENCY_SLOT).exists())

    def test_report_paths_are_absolute(self) -> None:
        cwd = os.getcwd()
        os.chdir(self._tmp.name)
        try:
            self.game.save_manager = SaveManager(save_dir="saves_relative_test")
            crash = self._crash()
        finally:
            os.chdir(cwd)
        assert crash.save_path is not None and crash.log_path is not None
        self.assertTrue(crash.save_path.is_absolute())
        self.assertTrue(crash.log_path.is_absolute())
        # resolve() both: macOS links /var to /private/var, Windows may give the temp folder a short 8.3 name.
        self.assertEqual(crash.save_path.parent.resolve(),
                         (Path(self._tmp.name) / "saves_relative_test").resolve())

    def test_saving_to_a_slot_retires_the_crash_save(self) -> None:
        manager = self.game.save_manager
        manager.save_game(self.game, EMERGENCY_SLOT)
        self.game.active_save_slot = EMERGENCY_SLOT
        self.game.save_mode = True
        handler = self.game.input_handler
        handler.handle_save_input(ord('2'))
        handler.handle_save_input(ord('y'))
        self.assertTrue(manager.slot_path(2).exists())
        self.assertFalse(manager.slot_path(EMERGENCY_SLOT).exists())
        self.assertEqual(self.game.active_save_slot, 2)


class TestDeletableSave(CrashTestCase):
    def test_c_names_the_crash_save_and_it_can_be_deleted(self) -> None:
        manager = self.game.save_manager
        manager.save_game(self.game, EMERGENCY_SLOT)
        chosen = pRoguelike.deletable_save(manager, 'C')
        assert chosen is not None
        self.assertEqual(chosen[0], EMERGENCY_SLOT)
        self.assertTrue(manager.delete_save(chosen[0]))
        self.assertFalse(manager.slot_path(EMERGENCY_SLOT).exists())
        self.assertIsNone(pRoguelike.deletable_save(manager, 'c'))

    def test_digits_name_existing_slots_only(self) -> None:
        manager = self.game.save_manager
        manager.save_game(self.game, 3)
        chosen = pRoguelike.deletable_save(manager, '3')
        assert chosen is not None
        self.assertEqual(chosen[0], 3)
        for key in ('2', '0', 'x', ''):
            self.assertIsNone(pRoguelike.deletable_save(manager, key))


class TestResize(CrashTestCase):
    def test_resize_key_is_not_passed_to_the_game(self) -> None:
        keys = [curses.KEY_RESIZE, ord('Q')]
        self.screen.getch.side_effect = keys
        seen: list[int] = []

        def handle(key: int) -> bool:
            seen.append(key)
            self.game.quit = True
            return False

        with patch.object(self.game, 'handle_input', side_effect=handle), \
                patch.object(self.game.renderer, 'draw'):
            pRoguelike._run_main_loop(self.screen, self.game)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(seen, [ord('Q')])
        self.screen.clear.assert_called()

    def test_quit_prompt_survives_a_resize(self) -> None:
        # Q asks, a resize redraws with the question still showing, n cancels; Q then y quits.
        self.screen.getch.side_effect = [ord('Q'), curses.KEY_RESIZE, ord('n'), ord('Q'), ord('y')]
        frames: list[bool] = []

        def draw(screen: object) -> None:
            frames.append(self.game.confirm_prompt is not None)

        with patch.object(self.game.renderer, 'draw', side_effect=draw):
            ended = pRoguelike._run_main_loop(self.screen, self.game)  # pyright: ignore[reportPrivateUsage]
        self.assertFalse(ended)
        self.assertTrue(self.game.quit)
        # frames: start, after Q (prompt), after resize (prompt redrawn), after n, after Q (prompt).
        self.assertEqual(frames[:5], [False, True, True, False, True])
        self.assertIn("Never mind.", self.game.messages)

    def test_resize_does_not_stop_the_borg(self) -> None:
        borg = MagicMock()
        self.game.borg = borg
        self.screen.getch.side_effect = [curses.KEY_RESIZE, ord('a')]

        def stop(message: str) -> None:
            self.game.borg = None
            self.game.quit = True

        with patch.object(self.game, 'stop_borg', side_effect=stop) as stop_borg, \
                patch.object(self.game, 'borg_turn') as borg_turn, \
                patch.object(self.game.renderer, 'draw'):
            pRoguelike._run_main_loop(self.screen, self.game)  # pyright: ignore[reportPrivateUsage]
        stop_borg.assert_called_once()
        borg_turn.assert_not_called()

    def test_keys_ignored_while_terminal_too_small(self) -> None:
        small, big = (5, 20), (24, 80)
        sizes = iter([small, small, small, big, big])
        self.screen.getmaxyx.side_effect = lambda: next(sizes, big)
        self.screen.getch.side_effect = [ord('h'), curses.KEY_RESIZE, ord('Q')]
        seen: list[int] = []

        def handle(key: int) -> bool:
            seen.append(key)
            self.game.quit = True
            return False

        with patch.object(self.game, 'handle_input', side_effect=handle), \
                patch.object(self.game.renderer, 'draw'):
            pRoguelike._run_main_loop(self.screen, self.game)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(seen, [ord('Q')])

    def test_map_draws_on_tiny_and_shrinking_terminals(self) -> None:
        for rows, cols in [(1, 1), (5, 20), (MIN_TERMINAL_ROWS, MIN_TERMINAL_COLS), (12, 45), (24, 80)]:
            screen = _screen(rows, cols)
            # A real curses window raises when text runs past its edge.
            screen.addstr.side_effect = lambda *a, r=rows, **k: _edge_check(r, a)  # pyright: ignore
            screen.addch.side_effect = lambda *a, r=rows, **k: _edge_check(r, a)  # pyright: ignore
            with patch('curses.color_pair', return_value=0):
                self.game.renderer.draw(screen)  # must not raise

    def test_too_small_notice(self) -> None:
        screen = _screen(MIN_TERMINAL_ROWS - 1, 80)
        self.assertTrue(terminal_too_small(screen))
        drawn = MagicMock()
        draw_safely(screen, drawn)
        drawn.assert_not_called()
        self.assertIn("Terminal too small", screen.addstr.call_args_list[0].args[2])
        self.assertFalse(terminal_too_small(_screen(MIN_TERMINAL_ROWS, MIN_TERMINAL_COLS)))

    def test_curses_error_in_a_screen_is_a_clipped_frame(self) -> None:
        screen = _screen()
        draw_safely(screen, MagicMock(side_effect=curses.error("edge")))
        screen.refresh.assert_called()


def _edge_check(rows: int, args: tuple[object, ...]) -> None:
    row = args[0]
    if isinstance(row, int) and not 0 <= row < rows:
        raise curses.error("addstr past the edge")


if __name__ == "__main__":
    unittest.main()

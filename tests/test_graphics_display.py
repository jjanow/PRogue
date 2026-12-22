"""Exercise the shared frontend through the pygame-ce event queue."""
from __future__ import annotations

import curses
import json
import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pRoguelike
from classes import rng
from classes.class_loader import CLASS_CONFIG, all_classes, free_pick_options
from classes.display import CLOSE_WINDOW, NO_KEY, TerminalDisplay
from classes.game import Game
from classes.options import Options
from classes.save_manager import SaveManager
from tests.conftest import _apply_minimal_map  # pyright: ignore[reportPrivateUsage]


@unittest.skipUnless(find_spec("pygame") is not None, "pygame-ce is optional")
class GraphicsDisplayTests(unittest.TestCase):
    def setUp(self) -> None:
        import pygame
        from classes.graphics_display import GraphicalDisplay

        self.pygame = pygame
        environment = patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(pygame.quit)
        self.display = GraphicalDisplay(40, None)
        pygame.event.clear()

    def keys(self, *keys: str | int) -> None:
        pygame = self.pygame
        for key in keys:
            if isinstance(key, str):
                event = pygame.event.Event(pygame.KEYDOWN, key=ord(key.lower()), unicode=key, mod=0)
            else:
                event = pygame.event.Event(pygame.KEYDOWN, key=key, unicode="", mod=0)
            pygame.event.post(event)
            pygame.event.post(pygame.event.Event(pygame.KEYUP, key=event.key, mod=0))

    def text(self, value: str) -> None:
        pygame = self.pygame
        pygame.event.post(pygame.event.Event(pygame.TEXTINPUT, text=value))
        self.keys(pygame.K_RETURN)

    def close_request(self) -> None:
        self.pygame.event.post(self.pygame.event.Event(self.pygame.QUIT))

    def run_entry(self, *args: str, flag: tuple[str, ...] = ("--graphics",)) -> None:
        """Use the real SDL event translation with a deadline for incomplete scripts."""
        read_key = self.display.read_key

        def scripted_key(timeout: int = -1, *, text: bool = False) -> int:
            key = read_key(1000 if timeout < 0 else timeout, text=text)
            if timeout < 0 and key == NO_KEY:
                raise AssertionError("The graphical entry point ran out of inputs")
            return key

        with patch.object(self.display, "read_key", side_effect=scripted_key), patch(
            "classes.graphics_display.GraphicalDisplay", return_value=self.display,
        ) as factory, patch("pRoguelike.paths.import_legacy_files", return_value=[]):
            pRoguelike.run_game([*flag, *args])
        size = int(args[args.index("--tile-size") + 1]) if "--tile-size" in args else 40
        factory.assert_called_once_with(size, None)

    def test_progue_with_no_options_opens_the_window(self) -> None:
        self.close_request()
        self.run_entry(flag=())

    def test_create_save_and_load_through_graphical_entry(self) -> None:
        pg = self.pygame
        self.keys("1")
        self.text("Iria Ă")
        self.text("traveler")
        self.keys("1", "1", "1", "b", "p", pg.K_RIGHT, pg.K_RETURN)
        picks = min(CLASS_CONFIG.free_skill_picks, len(free_pick_options(all_classes[0])))
        self.keys(*(chr(ord("a") + index) for index in range(picks)), pg.K_RETURN)
        self.keys("a", "f", pg.K_RETURN)  # two traits
        self.keys("6")
        self.text("4242")
        self.keys(pg.K_RETURN)
        self.keys("i", pg.K_ESCAPE, "x", pg.K_RETURN, pg.K_ESCAPE, "s", "1", "y")
        self.close_request()
        self.keys("y")
        self.run_entry()

        save = SaveManager().slot_path(1)
        first = json.loads(save.read_text(encoding="utf-8"))
        self.assertEqual(first["player"]["name"], "Iria Ă")
        self.assertEqual(first["seed"], 4242)
        self.assertEqual((first["player"]["background"], first["player"]["traits"]),
                         ("deserter", ["night_eyes", "bad_luck"]))

        from classes.graphics_display import GraphicalDisplay
        self.display = GraphicalDisplay(24, None)
        pg.event.clear()
        self.keys("2", "1", "5", pg.K_ESCAPE, "s", "y")
        self.close_request()
        self.keys("y")
        self.run_entry("--tile-size", "24")
        second = json.loads(save.read_text(encoding="utf-8"))
        self.assertEqual(second["player"]["name"], first["player"]["name"])
        self.assertEqual(second["game_state"]["turn_count"], first["game_state"]["turn_count"] + 1)

    def test_modded_run_saves_and_loads_through_graphical_entry(self) -> None:
        import shutil
        from classes import data_packs, paths
        pg = self.pygame
        example = Path(__file__).parent.parent / "examples" / "packs" / "ashen-wilds"
        shutil.copytree(example, Path(paths.DATA_DIR) / "mods" / "ashen-wilds")
        data_packs.save_settings(["example.ashen-wilds"])
        self.addCleanup(data_packs.activate_base)
        self.keys("1")
        self.text("Modder")
        self.text("traveler")
        self.keys("1", "1", "1", "b", "p", pg.K_RIGHT, pg.K_RETURN)
        picks = min(CLASS_CONFIG.free_skill_picks, len(free_pick_options(all_classes[0])))
        self.keys(*(chr(ord("a") + index) for index in range(picks)), pg.K_RETURN)
        self.keys("a", "f", pg.K_RETURN)  # two traits
        self.keys("6")
        self.text("777")
        self.keys(pg.K_RETURN)
        self.keys(pg.K_ESCAPE, "s", "1", "y")
        self.close_request()
        self.keys("y")
        self.run_entry()
        save = SaveManager().slot_path(1)
        first = json.loads(save.read_text(encoding="utf-8"))
        self.assertEqual(first["packs"], [{"id": "example.ashen-wilds", "version": "1.0.0"}])

        data_packs.activate_base()
        from classes.graphics_display import GraphicalDisplay
        self.display = GraphicalDisplay(40, None)
        pg.event.clear()
        self.keys("2", "1", "5", pg.K_ESCAPE, "s", "y")
        self.close_request()
        self.keys("y")
        self.run_entry()
        second = json.loads(save.read_text(encoding="utf-8"))
        self.assertEqual(second["packs"], first["packs"])
        self.assertEqual(second["seed"], 777)
        self.assertEqual(second["game_state"]["turn_count"], first["game_state"]["turn_count"] + 1)

    def test_quick_start_close_from_a_menu_and_return_to_it_on_cancel(self) -> None:
        pg = self.pygame
        self.keys("5", pg.K_RETURN, "i")
        self.close_request()
        self.keys("n", pg.K_ESCAPE)
        self.close_request()
        self.keys("y")
        with patch.object(pRoguelike, "generate_random_character",
                          wraps=pRoguelike.generate_random_character) as generate:
            self.run_entry()
        generate.assert_called_once()

    def test_resize_and_zoom_do_not_advance_the_game(self) -> None:
        pg = self.pygame
        game = Game(24, 80, self.display, seed=12)
        game.options = Options(tutorial_hints=False, more_prompt=False)
        original_size = self.display.getmaxyx()
        pg.display.set_mode((800, 570), pg.RESIZABLE)
        pg.event.post(pg.event.Event(pg.WINDOWRESIZED))
        self.keys(pg.K_F2, pg.K_F3, "Q", "y")
        expected_rng = rng.getstate()
        pRoguelike._run_main_loop(self.display, game)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(game.turn_count, 0)
        self.assertEqual(rng.getstate(), expected_rng)
        self.assertNotEqual(self.display.getmaxyx(), original_size)
        self.assertEqual((self.display.tile_size, self.display.zoom), (24, 2))

    def test_list_page_sizes_use_display_rows_and_reflow_after_resize(self) -> None:
        pg = self.pygame
        game = Game(24, 80, self.display, seed=12)
        pg.display.set_mode((800, 510), pg.RESIZABLE)
        self.display.resize()
        height, _ = self.display.getmaxyx()
        game.shop_page = game.backpack_page = 2
        game.resize_menus()
        self.assertEqual(game.shop_page_size, min(26, height - 4))
        self.assertEqual(game.pack_page_size, min(26, height - 3))
        self.assertEqual((game.shop_page, game.backpack_page), (0, 0))

    def press(self, key: int, times: int, unicode: str = "") -> None:
        """Hold a key: one press, then times - 1 auto-repeats with no release."""
        pygame = self.pygame
        for _ in range(times):
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=unicode, mod=0))

    def held(self, *keys: int) -> Any:
        pressed = set(keys)

        class Pressed:
            def __getitem__(self, key: int) -> bool:
                return key in pressed

        return patch.object(self.pygame.key, "get_pressed", return_value=Pressed())

    def test_shifted_symbols_reach_the_game(self) -> None:
        # SDL only shifts KEYDOWN's unicode ("?" for Shift+/) while text input is on.
        from classes.display import NO_KEY
        from classes.graphics_display import GraphicalDisplay

        pg = self.pygame
        with patch.object(pg.key, "start_text_input") as start, \
                patch.object(pg.key, "stop_text_input") as stop:
            GraphicalDisplay(40, None)
            self.display.read_key(0, text=True)
            self.display.read_key(0)
        start.assert_called()
        stop.assert_not_called()
        pg.event.clear()
        for key, char in ((pg.K_SLASH, "?"), (pg.K_2, "@")):
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, unicode=char, mod=pg.KMOD_LSHIFT))
            pg.event.post(pg.event.Event(pg.TEXTINPUT, text=char))
        self.assertEqual(self.display.read_key(0), ord("?"))
        self.assertEqual(self.display.read_key(0), ord("@"))
        self.assertEqual(self.display.read_key(0), NO_KEY)  # the TEXTINPUT copies are not keys

    def test_held_key_repeats_only_for_repeat_keys(self) -> None:
        pg = self.pygame
        self.display.repeat_keys = frozenset({curses.KEY_RIGHT})
        self.press(pg.K_RIGHT, 3)
        self.press(pg.K_i, 2, "i")
        with self.held(pg.K_RIGHT, pg.K_i):
            keys = [self.display.read_key(0) for _ in range(5)]
        self.assertEqual(keys, [curses.KEY_RIGHT] * 3 + [ord("i"), NO_KEY])

    def test_released_or_disturbed_key_stops_repeating(self) -> None:
        pg = self.pygame
        self.display.repeat_keys = frozenset({curses.KEY_RIGHT})
        self.press(pg.K_RIGHT, 3)
        with self.held():
            keys = [self.display.read_key(0) for _ in range(2)]
        self.assertEqual(keys, [curses.KEY_RIGHT, NO_KEY])
        pg.event.post(pg.event.Event(pg.KEYUP, key=pg.K_RIGHT, mod=0))
        self.press(pg.K_RIGHT, 2)
        with self.held(pg.K_RIGHT):
            self.assertEqual(self.display.read_key(0), curses.KEY_RIGHT)
            self.display.disturb()
            self.assertEqual(self.display.read_key(0), NO_KEY)
            pg.event.post(pg.event.Event(pg.KEYUP, key=pg.K_RIGHT, mod=0))
            self.press(pg.K_RIGHT, 1)
            self.assertEqual(self.display.read_key(0), curses.KEY_RIGHT)

    def test_holding_a_movement_key_walks_until_a_monster_appears(self) -> None:
        pg = self.pygame
        game = Game.create_minimal(24, 80, self.display)
        _apply_minimal_map(game)
        game.options = Options(tutorial_hints=False, more_prompt=False)
        game.allow_enemy_spawning = False
        start = game.player.x
        self.press(pg.K_RIGHT, 2)
        self.keys("Q", "y")
        with self.held(pg.K_RIGHT):
            pRoguelike._run_main_loop(self.display, game)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(game.player.x, start + 2)

        game.quit = False
        seen = iter([[], [game.player]])
        self.press(pg.K_RIGHT, 3)
        self.keys("Q", "y")
        with self.held(pg.K_RIGHT), patch.object(game, "seen_enemies", side_effect=lambda: next(seen, [game.player])):
            pRoguelike._run_main_loop(self.display, game)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(game.player.x, start + 3)

    def test_walk_keeps_interrupting_key_and_rest_keeps_window_close(self) -> None:
        game = Game.create_minimal(24, 80, self.display)
        _apply_minimal_map(game)
        game.options = Options(walk_speed=5)
        game.allow_enemy_spawning = False
        read_key = self.display.read_key

        def interrupt_after_step(timeout: int = -1, *, text: bool = False) -> int:
            if timeout > 0:
                self.keys("i")
            return read_key(timeout, text=text)

        with patch.object(self.display, "read_key", side_effect=interrupt_after_step):
            self.assertTrue(game.walk_to(9, 4, animate=True))
        self.assertEqual(game.turn_count, 1)
        self.assertEqual((game.player.x, game.player.y), (6, 4))
        self.assertEqual(self.display.read_key(0), ord("i"))
        game.player.health -= 10
        self.close_request()
        game.rest_until_healed()
        self.assertFalse(game.rest_mode)
        self.assertEqual(game.turn_count, 1)
        self.assertEqual(self.display.read_key(0), CLOSE_WINDOW)

    def test_seeded_turns_and_saves_match_in_both_displays(self) -> None:
        pg = self.pygame
        window = MagicMock()
        window.getmaxyx.return_value = (29, 80)
        window.getch.side_effect = [curses.KEY_RIGHT, ord("5"), ord("x"), 27, ord("Q"), ord("y")]
        self.keys(pg.K_RIGHT, "5", "x", pg.K_ESCAPE, "Q", "y")
        saves: list[dict[str, Any]] = []
        manager = SaveManager()
        for slot, display in enumerate((self.display, TerminalDisplay(window)), 1):
            game = Game(24, 80, display, seed=2026042)
            game.options = Options(tutorial_hints=False, more_prompt=False)
            with patch("curses.color_pair", return_value=0):
                pRoguelike._run_main_loop(display, game)  # pyright: ignore[reportPrivateUsage]
            self.assertGreaterEqual(game.turn_count, 1)
            manager.save_game(game, slot)
            saved = json.loads(Path(manager.slot_path(slot)).read_text(encoding="utf-8"))
            for volatile in ("timestamp", "playtime"):
                saved.pop(volatile, None)
            saves.append(saved)
        self.assertEqual(saves[0], saves[1])

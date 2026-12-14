"""Optional pygame-ce tests for the checkout-only graphical pilot."""
from __future__ import annotations

import curses
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch


@unittest.skipUnless(find_spec("pygame") is not None, "pygame-ce is optional")
class GraphicsPilotTests(unittest.TestCase):
    def test_default_and_compact_launch_sizes(self) -> None:
        from tools.graphics_pilot import main

        with patch("tools.graphics_pilot.run_window") as run_window:
            self.assertEqual(main([]), 0)
            run_window.assert_called_once_with(40, None)
            run_window.reset_mock()
            self.assertEqual(main(["--tile-size", "24", "--tileset", "mod.json"]), 0)
            run_window.assert_called_once_with(24, Path("mod.json"))

    def test_custom_tiles_override_builtins_and_keep_fallbacks(self) -> None:
        import pygame
        from classes.map_view import Appearance
        from classes.tileset import TileImage, load_tileset, load_underlays
        from tools.graphics_pilot import BACKGROUND, PilotView

        custom = Path("mod.json")
        creature = Path("creature.png")
        rat = Path("rat.png")
        missing = Path("missing.png")
        broken = Path("broken.png")
        load_image = pygame.image.load

        def read_manifest(path: Path) -> dict[int, dict[str, TileImage]]:
            if path != custom:
                return load_tileset(path)
            return {40: {
                "monster": TileImage(creature),
                "monster.giant_rat": TileImage(rat),
                "player": TileImage(missing),
                "item.potion": TileImage(broken, (2, 0)),
            }}

        def read_image(path: Path) -> pygame.Surface:
            if path == missing:
                raise FileNotFoundError(path)
            if path not in (creature, rat, broken):
                return load_image(path)
            image = pygame.Surface((40, 40))
            image.fill("magenta" if path == rat else "cyan")
            return image

        with patch.dict("os.environ", {"SDL_VIDEODRIVER": "dummy"}):
            pygame.display.init()
            self.addCleanup(pygame.quit)
            pygame.font.init()
            pygame.display.set_mode((926, 570))
        original = PilotView()
        def read_underlays(path: Path) -> dict[str, str]:
            return {} if path == custom else load_underlays(path)

        with patch("classes.graphics_display.load_tileset", side_effect=read_manifest), patch(
            "classes.graphics_display.load_underlays", side_effect=read_underlays,
        ), patch(
            "classes.graphics_display.pygame.image.load", side_effect=read_image,
        ) as image_loader:
            view = PilotView(custom)
        self.assertEqual(image_loader.call_count, 6)  # Two built-in atlases and four replacements.

        def draw(view: PilotView, appearance: Appearance) -> pygame.Surface:
            result = pygame.Surface((40, 40))
            result.fill(BACKGROUND)
            view.draw_cell(result, result.get_rect(), appearance, 40)
            return result

        self.assertEqual(draw(view, Appearance("monster", "r", 3, monster_name="Giant Rat")).get_at((0, 0)),
                         pygame.Color("magenta"))
        self.assertEqual(draw(view, Appearance("monster", "s", 3, monster_name="Skeleton")).get_at((0, 0)),
                         pygame.Color("cyan"))
        for appearance in (Appearance("player", "@"), Appearance("item.potion", "!"), Appearance("item.book", "?")):
            with self.subTest(tile=appearance.tile_id):
                expected = pygame.image.tobytes(draw(original, appearance), "RGB")
                self.assertEqual(pygame.image.tobytes(draw(view, appearance), "RGB"), expected)

    def test_translate_desktop_keys(self) -> None:
        import pygame
        from tools.graphics_pilot import translate_key

        cases = (
            (pygame.K_UP, 0, "", curses.KEY_UP),
            (pygame.K_LEFT, 0, "", curses.KEY_LEFT),
            (pygame.K_KP7, 0, "", ord("7")),
            (pygame.K_KP5, pygame.KMOD_NUM, "5", ord("5")),
            (pygame.K_TAB, 0, "\t", 9),
            (pygame.K_TAB, pygame.KMOD_SHIFT, "\t", curses.KEY_BTAB),
            (pygame.K_b, pygame.KMOD_CTRL, "", 2),
            (pygame.K_ESCAPE, 0, "", 27),
            (pygame.K_RETURN, 0, "\r", 10),
            (pygame.K_KP_ENTER, 0, "", 10),
            (pygame.K_q, pygame.KMOD_SHIFT, "Q", ord("Q")),
            (pygame.K_LSHIFT, pygame.KMOD_SHIFT, "", None),
        )
        for key, mod, text, expected in cases:
            with self.subTest(key=key, mod=mod):
                self.assertEqual(translate_key(key, mod, text), expected)

    def test_look_and_movement_use_normal_game_input(self) -> None:
        from tools.graphics_pilot import handle_key, sample_dungeon

        game = sample_dungeon()
        handle_key(game, ord("x"))
        target = game.targeting
        assert target is not None
        handle_key(game, curses.KEY_BTAB)
        self.assertEqual((target.x, target.y), (12, 8))
        handle_key(game, 9)
        self.assertEqual((target.x, target.y), (9, 5))
        handle_key(game, 10)
        self.assertIn("Giant Rat", str(game.messages[-2]))
        self.assertFalse(game.targeting_mode)
        self.assertEqual(game.turn_count, 0)

        handle_key(game, ord("x"))
        handle_key(game, 27)
        self.assertFalse(game.targeting_mode)
        self.assertFalse(game.quit)
        handle_key(game, curses.KEY_RIGHT)
        handle_key(game, ord("7"))
        self.assertEqual((game.player.x, game.player.y, game.turn_count), (5, 6, 2))

    def test_borg_controls_and_disposable_run(self) -> None:
        from tools.graphics_pilot import handle_key, sample_dungeon

        game = sample_dungeon()
        handle_key(game, 2)
        self.assertTrue(game.borg_confirm)
        handle_key(game, 2)
        self.assertIsNotNone(game.borg)
        handle_key(game, curses.KEY_RIGHT)
        self.assertIsNone(game.borg)
        self.assertEqual(game.turn_count, 0)
        with patch("classes.morgue.write_morgue") as write:
            game.end_run()
            write.assert_not_called()
        self.assertTrue(game.game_over)
        handle_key(game, 10)
        self.assertTrue(game.quit)

    def test_transparent_pixel_art_dims_and_scales(self) -> None:
        import pygame
        from classes import rng
        from classes.map_view import Appearance
        from tools.graphics_pilot import BACKGROUND, PilotView, TILE_SIZES, handle_key, sample_dungeon

        with patch.dict("os.environ", {"SDL_VIDEODRIVER": "dummy"}):
            pygame.display.init()
            self.addCleanup(pygame.quit)
            pygame.font.init()
            screen = pygame.display.set_mode((926, 570))
            view = PilotView()
            for size in TILE_SIZES:
                with self.subTest(size=size):
                    cell = pygame.Surface((size * 2, size * 2))
                    cell.fill(BACKGROUND)
                    view.draw_cell(cell, cell.get_rect(), Appearance("item.potion", "!"), size)
                    self.assertEqual(cell.get_at((0, 0))[:3], BACKGROUND)
                    lit = cell.get_at((size, size))
                    self.assertNotEqual(lit[:3], BACKGROUND)
                    self.assertEqual(lit, cell.get_at((size + 1, size + 1)))
                    cell.fill(BACKGROUND)
                    view.draw_cell(cell, cell.get_rect(), Appearance("item.potion", "!", dim=True), size)
                    self.assertLess(sum(cell.get_at((size, size))[:3]), sum(lit[:3]))

            game = sample_dungeon()
            handle_key(game, ord("x"))
            handle_key(game, 9)
            turn = game.turn_count
            state = rng.getstate()
            view.draw(screen, game, 24)
            view.draw(pygame.display.set_mode((360, 250)), game, 16, scale=2)
            self.assertEqual(game.turn_count, turn)
            self.assertEqual(rng.getstate(), state)

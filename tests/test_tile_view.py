"""Optional pygame-ce tests for the window's tile drawing and key translation."""
from __future__ import annotations

import curses
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch


@unittest.skipUnless(find_spec("pygame") is not None, "pygame-ce is optional")
class TileViewTests(unittest.TestCase):
    def test_custom_tiles_override_builtins_and_keep_fallbacks(self) -> None:
        import pygame
        from classes.map_view import Appearance
        from classes.tileset import TileImage, load_tileset, load_underlays
        from classes.graphics_display import BACKGROUND, TileView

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
        original = TileView()
        def read_underlays(path: Path) -> dict[str, str]:
            return {} if path == custom else load_underlays(path)

        with patch("classes.graphics_display.load_tileset", side_effect=read_manifest), patch(
            "classes.graphics_display.load_underlays", side_effect=read_underlays,
        ), patch(
            "classes.graphics_display.pygame.image.load", side_effect=read_image,
        ) as image_loader:
            view = TileView(custom)
        self.assertEqual(image_loader.call_count, 6)  # Two built-in atlases and four replacements.

        def draw(view: TileView, appearance: Appearance) -> pygame.Surface:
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
        from classes.graphics_display import translate_key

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

    def test_transparent_pixel_art_dims_and_scales(self) -> None:
        import pygame
        from classes.map_view import Appearance
        from classes.graphics_display import BACKGROUND, TILE_SIZES, TileView

        with patch.dict("os.environ", {"SDL_VIDEODRIVER": "dummy"}):
            pygame.display.init()
            self.addCleanup(pygame.quit)
            pygame.font.init()
            pygame.display.set_mode((926, 570))
            view = TileView()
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

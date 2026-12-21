"""Optional pygame-ce tests for the window's tile drawing and key translation."""
from __future__ import annotations

import curses
from dataclasses import replace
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

    def test_overworld_layers_come_from_the_cell_before_the_manifest(self) -> None:
        import json
        import tempfile

        import pygame
        from classes.graphics_display import TileView
        from classes.map_view import Appearance

        size = 8
        water, grass, snow, mod_water = (0, 0, 200), (0, 200, 0), (240, 240, 240), (0, 200, 200)
        shore, road, river, deck, figure = (250, 220, 0), (120, 80, 40), (0, 0, 250), (60, 30, 0), (250, 0, 0)
        whole, top, middle = (0, 0, 8, 8), (0, 0, 8, 2), (3, 3, 2, 2)
        built_in = {
            "world.water": (water, whole), "world.grass": (grass, whole), "world.snow": (snow, whole),
            "world.shore.n": (shore, top), "world.road": (road, middle), "world.river": (river, (2, 0, 4, 8)),
            "world.bridge": (deck, middle), "world.monster": (figure, middle),
        }
        replacement = {"world.water": (mod_water, whole), "world": (figure, whole)}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        def write(name: str, art: dict[str, tuple[tuple[int, int, int], tuple[int, int, int, int]]]) -> Path:
            images: dict[str, str] = {}
            for key, (colour, area) in art.items():
                image = pygame.Surface((size, size), pygame.SRCALPHA)
                image.fill(colour, area)
                images[key] = f"{name}-{key}.png"
                pygame.image.save(image, Path(folder.name) / images[key])
            manifest = Path(folder.name) / f"{name}.json"
            manifest.write_text(json.dumps({"version": 1, "sizes": {str(size): images},
                                            "underlays": {"world": "world.grass"}}), encoding="utf-8")
            return manifest

        with patch.dict("os.environ", {"SDL_VIDEODRIVER": "dummy"}):
            pygame.display.init()
            self.addCleanup(pygame.quit)
            pygame.font.init()
            pygame.display.set_mode((64, 64))
        with patch("classes.graphics_display.BUILTIN_TILESET", write("base", built_in)):
            view, modded = TileView(), TileView(write("mod", replacement))

        def pixels(tile: Appearance, view: TileView = view) -> tuple[tuple[int, ...], ...]:
            """The top edge, a corner of the bottom edge, and the centre."""
            surface = pygame.Surface((size, size))
            surface.fill((255, 0, 255))
            view.draw_cell(surface, surface.get_rect(), tile, size)
            return tuple(tuple(surface.get_at(at))[:3] for at in ((3, 0), (0, 7), (3, 3)))

        sea = Appearance("world.water.v1", "~", 9, overlays=("world.shore.n", "world.shore.e"))
        self.assertEqual(pixels(sea), (shore, water, water))  # The east shore has no art.
        # The bundled shore is not laid on another tileset's water, and "world" is no shore.
        self.assertEqual(pixels(sea, modded), (mod_water, mod_water, mod_water))
        path = Appearance("world.road.ns", ":", 6)
        self.assertEqual(pixels(path), (grass, grass, road))
        self.assertEqual(pixels(replace(path, ground=("world.snow",))), (snow, snow, road))
        self.assertEqual(pixels(replace(path, ground=("world.tundra",))), (grass, grass, road))
        bridge = Appearance("world.bridge.ew", "-", 6, ground=("world.snow", "world.river.ns"))
        self.assertEqual(pixels(bridge), (river, snow, deck))
        self.assertEqual(pixels(replace(bridge, ground=("world.water", "world.shore.n"))), (shore, water, deck))
        rat = Appearance("world.monster", "r", 3, monster_name="Giant Rat")
        self.assertEqual(pixels(rat), ((255, 0, 255), (255, 0, 255), figure))

        for tile in (sea, replace(path, ground=("world.snow",)), bridge):
            with self.subTest(tile=tile.tile_id):
                for lit, dim in zip(pixels(tile), pixels(replace(tile, dim=True))):
                    self.assertLess(sum(dim), sum(lit) * 0.6)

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

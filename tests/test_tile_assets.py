"""Optional checks of the packaged tile images (Pillow for the rebuild, pygame-ce for pixels)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from classes.tileset import load_tileset

ROOT = Path(__file__).resolve().parents[1]
TILESET = ROOT / "tiles" / "default"


@unittest.skipUnless(find_spec("PIL") is not None, "Pillow is a development tool")
class TileBuildTests(unittest.TestCase):
    def test_packaged_atlases_rebuild_from_the_masters(self) -> None:
        from tools.tiles.tilegen import build, load_briefs

        with tempfile.TemporaryDirectory() as folder, patch("builtins.print"):
            build(load_briefs(), Path(folder))
            for name in ("tileset.json", "tiles-24.png", "tiles-40.png"):
                with self.subTest(file=name):
                    self.assertEqual((Path(folder) / name).read_bytes(), (TILESET / name).read_bytes())

    def test_every_accepted_tile_records_its_generation(self) -> None:
        from tools.tiles.tilegen import MASTERS, assets, load_briefs

        briefs = load_briefs()
        self.assertTrue({"host", "workflow", "revision", "models"} <= set(briefs["generator"]))
        for asset in assets(briefs):
            with self.subTest(asset=asset["key"]):
                self.assertTrue(asset.get("accepted"))
                self.assertTrue(asset["prompt"] and isinstance(asset["seed"], int))
                self.assertTrue((MASTERS / f"{asset['key']}.png").is_file())


@unittest.skipUnless(find_spec("pygame") is not None, "pygame-ce is optional")
class TileTransparencyTests(unittest.TestCase):
    def test_terrain_is_opaque_and_sprites_have_transparent_corners(self) -> None:
        import pygame

        with patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}):
            pygame.display.init()
            self.addCleanup(pygame.quit)
            pygame.display.set_mode((8, 8))
        # Read the briefs directly: tilegen imports Pillow, which only the tile pipeline needs.
        briefs = json.loads((ROOT / "tools" / "tiles" / "briefs.json").read_text(encoding="utf-8"))
        kinds = {tile_id: asset["kind"] for batch in briefs["batches"] for asset in batch["assets"]
                 for tile_id in asset["ids"]}
        for size, entries in load_tileset(TILESET / "tileset.json").items():
            atlas = pygame.image.load(TILESET / f"tiles-{size}.png").convert_alpha()
            for tile_id, entry in entries.items():
                assert entry.cell is not None
                col, row = entry.cell
                tile = atlas.subsurface((col * size, row * size, size, size))
                opaque = pygame.mask.from_surface(tile, 254).count()
                with self.subTest(size=size, tile=tile_id):
                    if kinds[tile_id] == "terrain":
                        self.assertEqual(opaque, size * size)
                    else:
                        self.assertGreater(opaque, size * size // 10)
                        corners = ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1))
                        self.assertEqual([tile.get_at(corner).a for corner in corners], [0, 0, 0, 0])

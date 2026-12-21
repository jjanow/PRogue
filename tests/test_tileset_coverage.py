"""Check the packaged tileset: IDs, files, dimensions and fallback chains (no pygame needed)."""
from __future__ import annotations

import struct
import unittest
from pathlib import Path

from classes.dungeon_themes import THEME_CONFIG
from classes.map_view import tile_ids
from classes.monster_loader import all_monsters
from classes.tileset import fallback_keys, load_manifest
from classes.world_tiles import world_tile_ids

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tiles" / "default" / "tileset.json"
SIZES = (24, 40)
# IDs drawn by the window itself, or with no art in the first release: these keep their glyph.
DRAWN = {"target.path", "target.cursor", "unexplored"}
GLYPH_FALLBACKS = {
    "world.unknown", "town.unknown", "dungeon.unknown",  # Map characters the game never places.
    "dungeon.trap_marker",  # Legacy '^' tiles; saves older than 2.7 convert them to traps.
    "item.herb", "item.other", "item.equipment",
}


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as source:
        header = source.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a PNG")
    width, height = struct.unpack(">II", header[16:24])
    return width, height


class TilesetCoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sizes, self.underlays = load_manifest(MANIFEST)

    def test_both_release_sizes_have_the_same_ids(self) -> None:
        self.assertEqual(tuple(sorted(self.sizes)), SIZES)
        self.assertEqual(set(self.sizes[24]), set(self.sizes[40]))

    def test_images_exist_and_every_cell_fits_its_atlas(self) -> None:
        for size, entries in self.sizes.items():
            for tile_id, entry in entries.items():
                with self.subTest(size=size, tile=tile_id):
                    self.assertTrue(entry.path.is_file(), entry.path)
                    self.assertEqual(entry.path.parent, MANIFEST.parent)
                    width, height = png_size(entry.path)
                    self.assertEqual((width % size, height % size), (0, 0))
                    col, row = entry.cell or (0, 0)
                    self.assertLessEqual(((col + 1) * size, (row + 1) * size), (width, height))
                    if entry.cell is None:
                        self.assertEqual((width, height), (size, size))

    def test_every_key_is_an_id_the_game_can_draw(self) -> None:
        known = set(tile_ids())
        known |= {f"monster.{'_'.join(m.name.casefold().split())}" for m in all_monsters}
        known |= {f"monster.family.{m.archetype}" for m in all_monsters}
        known |= {f"world.{key}" for key in known if key.startswith("monster")}
        known |= world_tile_ids()
        known |= {f"dungeon.wall.{theme}" for theme in THEME_CONFIG.themes}
        known |= {"dungeon.door", "town.door"}  # Category fallbacks for the door states.
        for tile_id in self.sizes[40]:
            with self.subTest(tile=tile_id):
                self.assertIn(tile_id, known)

    def test_every_drawable_id_has_art_or_a_documented_glyph(self) -> None:
        for size in SIZES:
            entries = self.sizes[size]
            for tile_id in sorted(tile_ids() - DRAWN):
                with self.subTest(size=size, tile=tile_id):
                    has_art = any(key in entries for key in fallback_keys(tile_id))
                    self.assertNotEqual(has_art, tile_id in GLYPH_FALLBACKS)

    def test_every_monster_and_theme_wall_resolves(self) -> None:
        entries = self.sizes[40]
        for monster in all_monsters:
            keys = fallback_keys("monster", monster.name, monster.archetype)
            self.assertTrue(any(key in entries for key in keys), monster.name)
        for theme in THEME_CONFIG.themes:
            self.assertTrue(any(key in entries for key in fallback_keys(f"dungeon.wall.{theme}")), theme)

    def test_underlays_name_tiles_with_art(self) -> None:
        for key, below in self.underlays.items():
            with self.subTest(key=key):
                self.assertIn(below, self.sizes[40])

    def test_fallback_chains(self) -> None:
        self.assertEqual(fallback_keys("dungeon.door.locked"), ("dungeon.door.locked", "dungeon.door", "dungeon"))
        self.assertEqual(fallback_keys("monster", "Giant Rat", "animal"),
                         ("monster.giant_rat", "monster.family.animal", "monster"))
        self.assertEqual(fallback_keys("monster", "Odd Thing"), ("monster.odd_thing", "monster"))
        self.assertEqual(fallback_keys("player"), ("player",))

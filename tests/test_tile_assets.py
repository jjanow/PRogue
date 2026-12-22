"""Optional checks of the packaged tile images (needs Pillow)."""
from __future__ import annotations

import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from classes.dungeon_themes import THEME_CONFIG
from classes.tileset import load_tileset
from classes.world_tiles import CORNERS, GROUND, RAISED, SIDES, connections, world_tile_ids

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
        from tools.tiles.tilegen import assets, load_briefs

        briefs = load_briefs()
        self.assertTrue({"host", "workflow", "revision", "models"} <= set(briefs["generator"]))
        for asset in assets(briefs):
            with self.subTest(asset=asset["key"]):
                self.assertTrue(asset.get("accepted"))
                if "master" not in asset:  # otherwise it is recoloured from another asset's picture
                    self.assertTrue(asset["prompt"] and isinstance(asset["seed"], int))

    def test_every_master_belongs_to_an_asset(self) -> None:
        from tools.tiles.tilegen import MASTERS, assets, load_briefs, master_path

        self.assertEqual(set(MASTERS.glob("*.png")), {master_path(asset) for asset in assets(load_briefs())})


@unittest.skipUnless(find_spec("PIL") is not None, "Pillow is a development tool")
class TileStyleTests(unittest.TestCase):
    """Every packaged tile, read back as rows of RGBA cells on the coarse grid."""

    tiles: dict[int, dict[str, list[list[tuple[int, ...]]]]]

    @classmethod
    def setUpClass(cls) -> None:
        from PIL import Image

        from tools.tiles.process import GRIDS

        cls.tiles = {}
        for size, entries in load_tileset(TILESET / "tileset.json").items():
            atlas = Image.open(TILESET / f"tiles-{size}.png").convert("RGBA")
            data, step = atlas.tobytes(), size // GRIDS[size]
            found = cls.tiles[size] = {}
            for tile_id, entry in entries.items():
                assert entry.cell is not None
                left, top = entry.cell[0] * size, entry.cell[1] * size
                pixels = [[tuple(data[((top + y) * atlas.width + left + x) * 4:][:4]) for x in range(size)]
                          for y in range(size)]
                found[tile_id] = [row[::step] for row in pixels[::step]]
                blown_up = [[found[tile_id][y // step][x // step] for x in range(size)] for y in range(size)]
                if pixels != blown_up:
                    raise AssertionError(f"{tile_id} is off the {size} px tile's coarse grid")

    @staticmethod
    def edge(tile: list[list[tuple[int, ...]]], side: str) -> list[tuple[int, ...]]:
        return {"n": tile[0], "s": tile[-1], "w": [row[0] for row in tile], "e": [row[-1] for row in tile]}[side]

    def test_every_listed_world_tile_has_art_at_both_sizes(self) -> None:
        self.assertEqual(set(self.tiles), {40, 24})
        for tiles in self.tiles.values():
            self.assertLessEqual(world_tile_ids(), set(tiles))

    def test_figures_look_the_same_on_the_overworld_and_below(self) -> None:
        for tiles in self.tiles.values():
            self.assertEqual(tiles["player"], tiles["player.world"])
            for tile_id in tiles:
                if tile_id.startswith("world.monster"):
                    self.assertEqual(tiles[tile_id], tiles[tile_id.removeprefix("world.")], tile_id)

    def test_every_theme_has_its_own_wall(self) -> None:
        for tiles in self.tiles.values():
            walls = [tiles["dungeon.wall"], *(tiles[f"dungeon.wall.{theme}"] for theme in THEME_CONFIG.themes
                                              if theme != "halls")]
            for index, wall in enumerate(walls):
                self.assertNotIn(wall, walls[:index])

    def test_tiles_share_one_small_12_bit_palette(self) -> None:
        from tools.tiles.process import COLOURS

        palette = set(COLOURS.values())
        self.assertEqual(len(palette), len(COLOURS))
        self.assertLessEqual(len(palette), 32)
        self.assertTrue(all(channel % 17 == 0 for colour in palette for channel in colour))
        for size, tiles in self.tiles.items():
            for tile_id, tile in tiles.items():
                with self.subTest(size=size, tile=tile_id):
                    used = {cell for row in tile for cell in row}
                    self.assertLessEqual({cell[3] for cell in used}, {0, 255})
                    self.assertLessEqual({cell[:3] for cell in used if cell[3]}, palette)

    def test_ground_is_opaque_and_everything_else_is_not(self) -> None:
        ground = {f"world.{name}{variant}" for name in GROUND for variant in ("", ".v1", ".v2")}
        ground |= {"town.floor", "town.indoor_floor", "town.wall", "town.counter", "town.bridge", "town.water"}
        ground |= {"dungeon.floor", *(tile_id for tile_id in self.tiles[40] if tile_id.startswith("dungeon.wall"))}
        for size, tiles in self.tiles.items():
            for tile_id, tile in tiles.items():
                with self.subTest(size=size, tile=tile_id):
                    alphas = {cell[3] for row in tile for cell in row}
                    self.assertEqual(alphas, {255} if tile_id in ground else {0, 255})
        self.assertFalse(ground & {f"world.{name}" for name in RAISED})

    def test_roads_rivers_and_bridges_meet_at_every_edge(self) -> None:
        for size, tiles in self.tiles.items():
            for kind in ("road", "river"):
                crossing = self.edge(tiles[f"world.{kind}.nesw"], "n")
                self.assertTrue(any(cell[3] for cell in crossing) and not all(cell[3] for cell in crossing))
                for sides in ("", *connections()):
                    tile = tiles[f"world.{kind}" + (f".{sides}" if sides else "")]
                    for side in SIDES:
                        with self.subTest(size=size, tile=f"{kind}.{sides}", side=side):
                            edge = self.edge(tile, side)
                            if side in sides:
                                self.assertEqual(edge, crossing)
                            else:
                                self.assertFalse(any(cell[3] for cell in edge))
            for way, road, river in (("ew", "ew", "ns"), ("ns", "ns", "ew")):
                bridge = tiles[f"world.bridge.{way}"]
                for kind, sides in (("road", road), ("river", river)):
                    for side in sides:
                        with self.subTest(size=size, bridge=way, side=side):
                            self.assertEqual(self.edge(bridge, side), self.edge(tiles[f"world.{kind}.nesw"], side))

    def test_shores_join_along_a_coast_and_round_its_corners(self) -> None:
        for size, tiles in self.tiles.items():
            shore = {side: tiles[f"world.shore.{side}"] for side in (*SIDES, *CORNERS)}
            for side in SIDES:
                self.assertTrue(all(cell[3] for cell in self.edge(shore[side], side)))
                ends = "ew" if side in "ns" else "ns"
                self.assertEqual(self.edge(shore[side], ends[0]), self.edge(shore[side], ends[1]))
            for corner in CORNERS:
                # The coast turns: the beach goes on along the two water cells that share this corner's land.
                with self.subTest(size=size, corner=corner):
                    for side, other in (corner, corner[::-1]):
                        self.assertEqual(self.edge(shore[corner], side), self.edge(shore[other], {
                            "n": "s", "s": "n", "e": "w", "w": "e"}[side]))
                    side, other = corner
                    both = [(a, b) for rows in zip(shore[side], shore[other]) for a, b in zip(*rows) if a[3] and b[3]]
                    self.assertTrue(both)
                    self.assertTrue(all(a == b for a, b in both))

    def test_courses_of_blocks_go_on_across_the_tile_edge(self) -> None:
        from tools.tiles.tilegen import assets, load_briefs

        for asset in (asset for asset in assets(load_briefs()) if asset["kind"] == "blocks"):
            width, height = asset["block"]
            for size, cells in ((40, 20), (24, 24)):
                with self.subTest(asset=asset["key"], size=size):
                    self.assertEqual(cells % (width * cells // 20), 0)
                    self.assertEqual(cells % (2 * (height * cells // 20)), 0, "the stagger breaks at the edge")

    def test_motifs_crossing_an_edge_are_whole_in_every_variant(self) -> None:
        from PIL import Image

        from tools.tiles.process import CLEAR, COLOURS, GRIDS, ground_layers
        from tools.tiles.tilegen import assets, load_briefs, master_path

        crossing = [asset for asset in assets(load_briefs()) if asset.get("crossing")]
        self.assertTrue(crossing)
        for asset in crossing:
            master = Image.open(master_path(asset))
            for size, tiles in self.tiles.items():
                _, shared = ground_layers(master, GRIDS[size], asset, 0)
                expected = {(x, y): (*COLOURS[code], 255) for y, row in enumerate(shared)
                            for x, code in enumerate(row) if code != CLEAR}
                edge = GRIDS[size] - 1
                self.assertTrue({0, edge} <= {x for x, _ in expected} and {0, edge} <= {y for _, y in expected})
                for variant in ("", ".v1", ".v2"):
                    tile_id = asset["ids"][0] + variant
                    if variant and not tile_id.startswith("world."):
                        continue
                    with self.subTest(size=size, tile=tile_id):
                        tile = tiles[tile_id]
                        self.assertEqual({(x, y): tile[y][x] for x, y in expected}, expected)

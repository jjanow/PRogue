"""The shared list of overworld tile IDs."""
import unittest

from classes.world_tiles import connections, world_tile_ids


class TestWorldTiles(unittest.TestCase):
    def test_connections_name_every_set_of_sides_in_order(self) -> None:
        sides = connections()
        self.assertEqual(len(sides), 15)
        self.assertEqual(len(set(sides)), 15)
        self.assertIn('nesw', sides)
        self.assertTrue(all(name == ''.join(s for s in 'nesw' if s in name) for name in sides))

    def test_ids_cover_terrain_sites_and_shores(self) -> None:
        ids = world_tile_ids()
        for tile_id in ('world.peak', 'world.grass.v2', 'world.road.ns', 'world.river.esw', 'world.shore.ne',
                        'world.dungeon.primary', 'world.town.home', 'player.world'):
            self.assertIn(tile_id, ids)

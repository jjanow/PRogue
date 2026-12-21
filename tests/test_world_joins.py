"""Where rivers, roads and sites meet on the overworld."""
from __future__ import annotations

import unittest

from classes.map_view import Appearance, snapshot_map
from classes.game import Game


class TestWorldJoins(unittest.TestCase):
    def look(self, rows: list[str]) -> Appearance:
        """How the middle tile of a 3x3 patch is drawn."""
        game = Game(24, 80, None, seed=4)
        x, y = 30, 20
        for dy, row in enumerate(rows):
            for dx, glyph in enumerate(row):
                game.map[y + dy - 1][x + dx - 1] = glyph
                game.explored[y + dy - 1][x + dx - 1] = True
        game.player.x, game.player.y = x + 10, y
        view = snapshot_map(game, len(game.map[0]), len(game.map))
        return next(cell.appearance for cell in view.cells if (cell.x, cell.y) == (x, y))

    def test_a_corner_beside_a_river_mouth_has_no_sand(self) -> None:
        self.assertEqual(self.look(['WW.', 'WWW', 'WWW']).overlays, ('world.shore.ne',))
        self.assertEqual(self.look(['WR.', 'WWW', 'WWW']).overlays, ())

    def test_a_road_runs_on_under_the_site_it_reaches(self) -> None:
        ground = self.look(['...', ':O.', '.:.']).ground
        self.assertEqual(ground, ('world.grass', 'world.road.sw'))
        self.assertEqual(self.look(['...', '.O.', '...']).ground, ('world.grass',))


if __name__ == '__main__':
    unittest.main()

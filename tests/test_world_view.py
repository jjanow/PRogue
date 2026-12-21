"""The overworld's connected tiles, shores, ground and terminal look."""
from __future__ import annotations

import string
from dataclasses import replace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from classes import rng
from classes.entity import Entity
from classes.game import Game
from classes.map_view import _WORLD_TERRAIN  # pyright: ignore[reportPrivateUsage]
from classes.map_view import Appearance, snapshot_map, tile_ids
from classes.overworld import WORLD_BLOCKED, WORLD_WALKABLE
from classes.ranged import trace_flight
from classes.spell_system import SPELLS, cast
from classes.targeting import (
    BLOCKING_TILES, WORLD_BLOCKING_TILES, blocking_tiles, describe_tile, project_path, tile_name,
)
from classes.tileset import fallback_keys
from classes.world_tiles import world_tile_ids


def _world(*rows: str) -> Game:
    game = Game.create_minimal(len(rows), len(rows[0]), None)
    game.map = [list(row) for row in rows]
    game.explored = [[True] * len(rows[0]) for _ in rows]
    game.visible = [[True] * len(rows[0]) for _ in rows]
    game.in_overworld = True
    game.player.x = game.player.y = 0
    return game


def _terrain(game: Game) -> dict[tuple[int, int], Appearance]:
    width, height = len(game.map[0]), len(game.map)
    cells = snapshot_map(game, width, height).cells[:width * height]
    return {(cell.x, cell.y): cell.appearance for cell in cells}


def _tile(x: int, y: int, *rows: str) -> Appearance:
    return _terrain(_world(*rows))[x, y]


class TestConnections(TestCase):
    def test_roads_join_roads_bridges_and_sites(self) -> None:
        for expected, rows in {
            'world.road': ('...', '.:.', '...'),
            'world.road.ns': ('.:.', '.:.', '.:.'),
            'world.road.esw': ('...', '::M', '.-.'),
            'world.road.nw': ('.O.', '::.', '...'),
            'world.road.nesw': ('F:F', ':::', 'F:F'),
        }.items():
            with self.subTest(expected):
                self.assertEqual(_tile(1, 1, *rows).tile_id, expected)
        self.assertEqual(_tile(1, 1, ':.:', '.:.', ':.:').tile_id, 'world.road')  # Diagonals do not join.

    def test_rivers_join_rivers_bridges_and_open_water(self) -> None:
        for expected, rows in {
            'world.river': ('.:.', ':R:', '...'),
            'world.river.ns': ('.R.', '.R.', '.-.'),
            'world.river.ew': ('...', 'WR=', '...'),
        }.items():
            with self.subTest(expected):
                self.assertEqual(_tile(1, 1, *rows).tile_id, expected)

    def test_bridges_run_the_way_they_are_walked_over_what_they_cross(self) -> None:
        for expected, ground, rows in (
            ('ew', ('world.grass', 'world.river.ns'), ('.R.', ':-:', '.R.')),
            ('ns', ('world.sand', 'world.river.ew'), ('s:s', 'R-R', 's:s')),
            ('ew', ('world.grass', 'world.river.ns'), ('...', '.--', '...')),
            ('ew', ('world.water', 'world.shore.e', 'world.shore.w'), ('WWW', ':-:', 'WWW')),
            ('ns', ('world.deep_water', 'world.shore.n', 'world.shore.s'), ('=:=', '=-=', '=:=')),
            # Road and river both turn here.
            ('ew', ('world.grass', 'world.river.ne'), ('.R.', ':-R', '.:.')),
        ):
            with self.subTest(rows=rows):
                tile = _tile(1, 1, *rows)
                self.assertEqual((tile.tile_id, tile.ground), (f'world.bridge.{expected}', ground))

    def test_shores_face_land_and_corners_need_a_lone_diagonal(self) -> None:
        for expected, rows in {
            (): ('WWW', 'WW=', 'W=W'),
            ('n',): ('...', 'WWW', 'WWW'),
            ('ne',): ('WW.', 'WWW', 'WWW'),
            ('n', 'e', 'sw'): ('W.W', 'WW:', 'sWW'),
            ('n', 'e', 's', 'w'): ('...', '.W.', '...'),
        }.items():
            with self.subTest(rows=rows):
                overlays = tuple(f'world.shore.{side}' for side in expected)
                self.assertEqual(_tile(1, 1, *rows).overlays, overlays)
                self.assertEqual(_tile(1, 1, *(row[:1] + row[1:].replace('W', '=') for row in rows)).overlays, overlays)
        self.assertEqual(_tile(1, 1, 'R-R', '-WR', 'R-R').overlays, ())
        self.assertEqual(_tile(1, 1, '...', '...', '...').overlays, ())


class TestGround(TestCase):
    def test_raised_tiles_lie_on_the_commonest_dry_ground(self) -> None:
        for expected, rows in {
            'snow': ('***', '.#.', '***'),
            'sand': ('sWW', 'WTW', 'WWW'),
            'grass': ('###', '###', '###'),
            'hill': ('.nn', '.:n', '.nR'),
        }.items():
            with self.subTest(expected):
                self.assertEqual(_tile(1, 1, *rows).ground, (f'world.{expected}',))

    def test_a_draw_does_not_depend_on_which_side_is_which(self) -> None:
        self.assertEqual(_tile(1, 1, 'sss', ':::', '***').ground, _tile(1, 1, '***', ':::', 'sss').ground)

    def test_the_middle_of_a_range_takes_the_ground_around_it(self) -> None:
        rows = ['*' * 9] + ['*' + '#' * 7 + '*'] * 7 + ['*' * 9]
        self.assertEqual(_tile(4, 4, *rows).ground, ('world.snow',))
        rows = ['*' * 13] + ['*' + '#' * 11 + '*'] * 11 + ['*' * 13]
        self.assertEqual(_tile(6, 6, *rows).ground, ('world.grass',))

    def test_open_terrain_needs_no_ground(self) -> None:
        self.assertEqual(_tile(1, 1, '***', '*F*', '***').ground, ())


class TestSites(TestCase):
    def test_sites_name_the_home_town_the_main_dungeon_and_themes(self) -> None:
        game = _world('.....', '.M.O.', '.....', '.M.O.')
        world = game.world
        towns = [site for site in world.locations.values() if site.kind == 'town']
        home = next(site for site in towns if site.id == world.town_id)
        other = next(site for site in towns if site.id != world.town_id)
        primary = world.locations[world.primary_dungeon]
        caves = next(site for site in world.locations.values() if site.theme == 'caves')
        sites = ((home, (1, 1)), (other, (1, 3)), (primary, (3, 1)), (caves, (3, 3)))
        game.world = replace(world, locations={site.id: replace(site, position=at) for site, at in sites})
        terrain = _terrain(game)
        self.assertEqual([terrain[at].tile_id for _, at in sites],
                         ['world.town.home', 'world.town', 'world.dungeon.primary', 'world.dungeon.caves'])


class TestKnowledge(TestCase):
    def test_unexplored_neighbours_never_change_a_tile(self) -> None:
        source = rng.Random(53)
        glyphs = sorted(WORLD_WALKABLE | WORLD_BLOCKED)
        for _ in range(30):
            game = _world(*(''.join(source.choice(glyphs + list(':R-W=#') * 3) for _ in range(11)) for _ in range(11)))
            hidden = [(x, y) for y in range(11) for x in range(11) if source.random() < 0.4]
            for x, y in hidden:
                game.explored[y][x] = game.visible[y][x] = False
            before = snapshot_map(game, 11, 11)
            for x, y in hidden:
                game.map[y][x] = source.choice(glyphs)
            self.assertEqual(snapshot_map(game, 11, 11), before)

    def test_unexplored_land_is_neither_shore_nor_road(self) -> None:
        game = _world('.:.', '.:.', '.W.')
        game.explored[0] = [False] * 3
        game.explored[2][0] = False
        terrain = _terrain(game)
        self.assertEqual(terrain[1, 1].tile_id, 'world.road')
        self.assertEqual(terrain[1, 2].overlays, ('world.shore.n', 'world.shore.e'))
        self.assertEqual(terrain[0, 0], Appearance('unexplored', ' ', None))

    def test_neighbours_beyond_the_viewport_count(self) -> None:
        game = _world(*('.' * 9 for _ in range(3)), '::::RWWWW', *('.' * 9 for _ in range(3)))
        game.player.x, game.player.y = 4, 3
        whole = _terrain(game)
        view = snapshot_map(game, 3, 3)
        for cell in view.cells[:9]:
            at = (cell.x + view.viewport.map_x, cell.y + view.viewport.map_y)
            self.assertEqual(cell.appearance, whole[at])

    def test_remembered_terrain_keeps_its_look_but_dims(self) -> None:
        game = _world('.WW', '.W-', '.:.')
        lit = _terrain(game)
        game.visible = [[False] * 3 for _ in range(3)]
        self.assertEqual(_terrain(game), {at: replace(tile, dim=True) for at, tile in lit.items()})


class TestVariants(TestCase):
    def test_variants_are_rare_and_depend_on_the_place_alone(self) -> None:
        game = _world(*('.' * 60 for _ in range(60)))
        state = rng.getstate()
        ids = [tile.tile_id for tile in _terrain(game).values()]
        self.assertEqual(rng.getstate(), state)
        self.assertEqual(set(ids), {'world.grass', 'world.grass.v1', 'world.grass.v2'})
        self.assertTrue(0.65 < ids.count('world.grass') / len(ids) < 0.85)
        small = _world(*('.' * 60 for _ in range(60)))
        small.player.x = small.player.y = 30
        view = snapshot_map(small, 9, 9)
        for cell in view.cells[:81]:
            x, y = cell.x + view.viewport.map_x, cell.y + view.viewport.map_y
            self.assertEqual(cell.appearance.tile_id, ids[y * 60 + x])


class TestIds(TestCase):
    def test_every_emitted_id_is_listed(self) -> None:
        source = rng.Random(7)
        glyphs = sorted(WORLD_WALKABLE | WORLD_BLOCKED)
        listed, seen = world_tile_ids(), set[str]()
        self.assertLessEqual(listed, tile_ids())
        for _ in range(20):
            game = _world(*(''.join(source.choice(glyphs + list(':R-W') * 4) for _ in range(40)) for _ in range(40)))
            for tile in _terrain(game).values():
                seen.update((tile.tile_id, *tile.ground, *tile.overlays))
        self.assertLessEqual(seen, listed)
        # Bridges always have a direction; sites and the player have tests of their own.
        missing = {tile_id for tile_id in listed - seen if not tile_id.startswith(('world.town.', 'world.dungeon.'))}
        self.assertEqual(missing, {'player.world', 'world.bridge'})

    def test_overworld_figures_have_their_own_keys_first(self) -> None:
        game = _world('....', '....')
        rat = Entity(2, 1, 'r', 'Giant Rat', 5, 0, 0)
        game.enemies = [rat]
        figures = [cell.appearance for cell in snapshot_map(game, 4, 2).cells[8:]]
        self.assertEqual([figure.tile_id for figure in figures], ['world.monster', 'player.world'])
        self.assertEqual(fallback_keys('world.monster', figures[0].monster_name, figures[0].monster_family),
                         ('world.monster.giant_rat', 'world.monster.family.animal', 'world.monster',
                          'monster.giant_rat', 'monster.family.animal', 'monster'))
        self.assertEqual(fallback_keys('world.monster'), ('world.monster', 'monster'))
        self.assertEqual(fallback_keys('player.world'), ('player.world', 'player'))


class TestTerminal(TestCase):
    def test_every_terrain_has_a_readable_look_of_its_own(self) -> None:
        self.assertEqual(set(_WORLD_TERRAIN), WORLD_WALKABLE | WORLD_BLOCKED)
        same_colour = {8: 3, 9: 6}  # These pairs look alike in a terminal.
        looks = {(tile.glyph, same_colour.get(tile.colour_pair or 0, tile.colour_pair), tile.bold)
                 for tile in _WORLD_TERRAIN.values()}
        self.assertEqual(len(looks), len(_WORLD_TERRAIN))
        letters = {tile.glyph for tile in _WORLD_TERRAIN.values() if tile.glyph in string.ascii_letters}
        self.assertEqual(letters, {'M', 'O'})
        self.assertTrue(all(tile.glyph.isascii() and tile.glyph.isprintable() for tile in _WORLD_TERRAIN.values()))

    def test_a_cell_writes_one_glyph_whatever_its_art_stacks(self) -> None:
        game = _world('.WW.', ':--:', '.WW.')
        screen = MagicMock()
        screen.getmaxyx.return_value = (11, 40)

        def colour_pair(pair: int) -> int:
            return pair << 8

        with patch('curses.color_pair', side_effect=colour_pair):
            game.renderer.draw(screen)
        writes = [call.args[:3] for call in screen.addch.call_args_list]
        self.assertEqual(''.join(glyph for _, _, glyph in writes), '.~~.:--:.~~.@')


class TestContext(TestCase):
    def test_every_terrain_has_a_name(self) -> None:
        names = {tile: tile_name(tile, False, True) for tile in WORLD_WALKABLE | WORLD_BLOCKED}
        self.assertEqual(len(set(names.values())), len(names))
        self.assertFalse([tile for tile, name in names.items() if tile in name.split("'")])
        self.assertEqual((names['='], names['#'], names['N']), ('deep water', 'a mountain', 'a mountain peak'))
        self.assertEqual((tile_name('=', True), tile_name('#', False)), ('a counter', 'a wall'))

    def test_look_names_the_terrain(self) -> None:
        game = _world('.=R', '...')
        self.assertEqual(describe_tile(game, 1, 0), ['You see deep water.'])
        self.assertEqual(describe_tile(game, 2, 0), ['You see a river.'])

    def test_missiles_cross_deep_water_but_not_peaks_or_counters(self) -> None:
        self.assertEqual((blocking_tiles(True), blocking_tiles(False)), (WORLD_BLOCKING_TILES, BLOCKING_TILES))
        water = [list('.==..')]
        self.assertEqual(project_path(water, (0, 0), (4, 0), blocking_tiles(True)), [(1, 0), (2, 0), (3, 0), (4, 0)])
        self.assertEqual(project_path(water, (0, 0), (4, 0)), [])
        self.assertEqual(trace_flight(water, (0, 0), (1, 0), [], 3, blocking_tiles(True)).landing, (3, 0))
        self.assertEqual(project_path([list('..N..')], (0, 0), (4, 0), blocking_tiles(True)), [(1, 0)])

    def test_spells_cross_deep_water_but_not_a_counter(self) -> None:
        bolt = next(spell for spell in SPELLS.values() if spell.targeting == 'bolt' and spell.range >= 4)
        for in_overworld in (True, False):
            with self.subTest(in_overworld=in_overworld):
                game = _world('.==..')
                game.in_overworld = in_overworld
                rat = Entity(4, 0, 'r', 'Giant Rat', 5, 0, 0)
                game.player.mana = bolt.mana_cost
                result = cast(game.player, bolt, (4, 0), game.map, [game.player, rat], [], game.player, game=game)
                assert result is not None
                self.assertEqual(result.hits, [rat] if in_overworld else [])

    def test_the_targeting_path_follows_the_context(self) -> None:
        game = _world('.==..')
        game.start_targeting('Look', lambda x, y: None)
        state = game.targeting
        assert state is not None
        state.x = 4

        def steps() -> int:
            return sum(cell.appearance.tile_id == 'target.path' for cell in snapshot_map(game, 5, 1).cells)

        self.assertEqual(steps(), 3)
        game.in_overworld = False
        game.in_town = True
        self.assertEqual(steps(), 0)

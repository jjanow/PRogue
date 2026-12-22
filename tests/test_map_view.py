"""Shared viewport rules and the player-visible map layers."""
from __future__ import annotations

import curses
from unittest import TestCase
from unittest.mock import MagicMock, patch

from classes import rng
from classes.dungeon_themes import get_theme
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.map_view import Appearance, MapView, Viewport, snapshot_map, tile_ids
from classes.shop import Shop
from classes.town import Npc
from classes.traps import Trap


def _game(*rows: str) -> Game:
    game = Game.create_minimal(len(rows), len(rows[0]), None)
    game.map = [list(row) for row in rows]
    game.explored = [[True for _ in row] for row in rows]
    game.visible = [[True for _ in row] for row in rows]
    return game


def _layers(view: MapView, x: int, y: int) -> list[Appearance]:
    return [cell.appearance for cell in view.cells if (cell.x, cell.y) == (x, y)]


class TestMapView(TestCase):
    def test_camera_centres_small_axes_and_clamps_scrolling_axes(self) -> None:
        game = _game(*(['.' * 10] * 6))
        for player, expected in [((0, 0), (0, 0)), ((5, 3), (3, 2)), ((9, 5), (6, 3))]:
            with self.subTest(player=player):
                game.player.x, game.player.y = player
                view = snapshot_map(game, 4, 3)
                self.assertEqual(view.viewport, Viewport(*expected, 0, 0, 4, 3))
                self.assertIsNone(view.viewport.position(expected[0] - 1, expected[1]))
                self.assertIsNone(view.viewport.position(expected[0] + 4, expected[1]))
                player_cell = view.cells[-1]
                self.assertEqual(player_cell.appearance.tile_id, 'player')
                self.assertEqual((player_cell.x, player_cell.y), view.viewport.position(*player))

        view = snapshot_map(game, 15, 3)
        self.assertEqual(view.viewport, Viewport(0, 3, 2, 0, 10, 3))
        self.assertEqual((view.cells[-1].x, view.cells[-1].y), (11, 2))
        view = snapshot_map(game, 10, 11)
        self.assertEqual(view.viewport, Viewport(0, 0, 0, 2, 10, 6))
        self.assertFalse(snapshot_map(game, 0, 3).cells)

    def test_terrain_resolves_glyphs_in_context(self) -> None:
        game = _game('#~<>,+/Afb.WMO-', '...............')
        game.level_theme = 'caves'
        game.locked_doors.add((5, 0))

        def terrain() -> list[Appearance]:
            return [cell.appearance for cell in snapshot_map(game, 15, 2).cells if cell.y == 0]

        dungeon = terrain()
        self.assertEqual([tile.tile_id for tile in dungeon[:4]],
                         ['dungeon.wall.caves', 'dungeon.fountain', 'dungeon.stair.up', 'dungeon.stair.down'])
        self.assertEqual(dungeon[0].colour_pair, get_theme('caves').wall_pair)
        self.assertEqual(dungeon[5:7], [Appearance('dungeon.door.locked', '+', 4),
                                        Appearance('dungeon.door.open', '/', 6)])
        self.assertEqual([tile.tile_id for tile in dungeon[7:11]],
                         ['dungeon.altar', 'dungeon.forge', 'dungeon.herb_bush', 'dungeon.floor'])
        game.locked_doors.clear()
        game.map[0][1] = game.map[0][9] = '.'  # Used-up fountain and herb bush.
        spent = terrain()
        self.assertEqual(spent[1], spent[10])
        self.assertEqual(spent[9], spent[10])
        self.assertEqual(spent[5], Appearance('dungeon.door.closed', '+', 6))
        game.map[0][1] = '~'

        game.in_town = True
        town = terrain()
        self.assertEqual([tile.tile_id for tile in town[:4]],
                         ['town.wall', 'town.water', 'town.gate', 'town.dungeon_entrance'])
        self.assertEqual(town[0].colour_pair, get_theme('').wall_pair)
        self.assertEqual(town[4], Appearance('town.indoor_floor', '.'))
        self.assertEqual(town[-1], Appearance('town.bridge', '-', 6))

        game.in_town = False
        game.in_overworld = True
        world = terrain()
        self.assertEqual(world[0], Appearance('world.mountain', '#', ground=('world.grass',)))
        self.assertEqual(world[1], Appearance('world.unknown', '~'))
        self.assertEqual([(tile.tile_id.split('.')[1], tile.glyph) for tile in world[11:]],
                         [('water', '~'), ('town', 'M'), ('dungeon', 'O'), ('bridge', '-')])

    def test_shopkeepers_carry_their_shop_kind(self) -> None:
        game = _game('$$$.', '....')
        game.player.x, game.player.y = 3, 1
        game.shops = {(0, 0): Shop('armorer', 0, 0, 1, 1.0), (1, 0): Shop('temple', 1, 0, 1, 1.0)}

        def ids() -> list[str]:
            return [cell.appearance.tile_id for cell in snapshot_map(game, 4, 2).cells if cell.y == 0][:3]

        # A '$' with no shop behind it (a map edited by hand) keeps the plain keeper tile.
        self.assertEqual(ids(), ['dungeon.shopkeeper.armorer', 'dungeon.shopkeeper.temple', 'dungeon.shopkeeper'])
        game.in_town = True
        self.assertEqual(ids(), ['town.shopkeeper.armorer', 'town.shopkeeper.temple', 'town.shopkeeper'])
        self.assertLessEqual({'town.shopkeeper.bookshop', 'dungeon.shopkeeper.general_store'}, tile_ids())

    def test_layers_and_terminal_cursor_keep_the_topmost_glyph(self) -> None:
        game = _game('......', '......', '......')
        game.in_town = True
        game.player.x, game.player.y = 2, 1
        game.traps = [Trap(2, 1, 'dart', hidden=False)]
        potion = Item('Potion of Healing', None, material_type='potion')
        potion.x, potion.y = 2, 1
        game.items = [potion]
        game.town.npcs = [Npc('Villager', 'v', 2, 1)]
        goblin = Entity(2, 1, 'g', 'Goblin', 20, 0, 0)
        goblin.health = 3
        goblin.ai_state.state = 'asleep'
        game.enemies = [goblin]
        game.start_targeting('Look', lambda x, y: None)

        layer = _layers(snapshot_map(game, 6, 3), 2, 1)
        self.assertEqual([tile.tile_id for tile in layer],
                         ['town.floor', 'trap.found', 'item.potion', 'npc', 'monster', 'player', 'target.cursor'])
        self.assertEqual(layer[-3], Appearance('monster', 'g', 2, bold=True, reverse=True, monster_name='Goblin',
                                               monster_family='humanoid'))
        self.assertEqual(layer[-1], Appearance('target.cursor', '@', 2, reverse=True))

        screen = MagicMock()
        screen.getmaxyx.return_value = (11, 40)

        def colour_pair(pair: int) -> int:
            return pair << 8

        with patch('curses.color_pair', side_effect=colour_pair):
            game.renderer.draw(screen)
        writes = [call.args for call in screen.addch.call_args_list if call.args[:2] == (2, 19)]
        self.assertEqual([args[2] for args in writes], ['.', '^', '!', 'v', 'g', '@', '@'])
        self.assertEqual(writes[-1][3], (2 << 8) | curses.A_REVERSE)
        screen.inch.assert_not_called()

    def test_fog_remembers_terrain_and_seen_items_but_hides_occupants(self) -> None:
        game = _game('########', '........', '........')
        game.in_town = True
        game.player.x, game.player.y = 1, 1
        game.explored[1][2] = game.visible[1][2] = False
        game.visible[1][3] = False
        game.traps = [Trap(2, 1, 'dart', hidden=False), Trap(3, 1, 'dart', hidden=False), Trap(4, 1, 'dart')]
        for x, seen in ((2, True), (3, True), (3, False), (4, False)):
            item = Item('Potion of Healing', None, material_type='potion')
            item.x, item.y, item.seen = x, 1, seen
            game.items.append(item)
        game.town.npcs = [Npc('Villager', 'v', 3, 1), Npc('Farmer', 'f', 4, 1), Npc('Sister', 'M', 6, 1, trainer='healer')]
        remembered = Entity(3, 1, 'g', 'Goblin', 20, 0, 0)
        far = Entity(5, 1, 'i', 'Far invisible', 20, 0, 0)
        near = Entity(1, 2, 'i', 'Near invisible', 20, 0, 0)
        far.abilities.flags.add('invisible')
        near.abilities.flags.add('invisible')
        dead = Entity(6, 1, 'r', 'Rat', 5, 0, 0)
        dead.health = 0
        game.enemies = [remembered, far, near, dead]

        view = snapshot_map(game, 8, 3)
        self.assertEqual(_layers(view, 2, 1), [Appearance('unexplored', ' ', None)])
        self.assertEqual(_layers(view, 3, 1), [Appearance('town.floor', '.', dim=True),
                                              Appearance('trap.found', '^', 7, dim=True),
                                              Appearance('item.potion', '!', 4, dim=True)])
        self.assertEqual([tile.tile_id for tile in _layers(view, 4, 1)], ['town.floor', 'item.potion', 'npc'])
        self.assertEqual(_layers(view, 6, 1)[-1], Appearance('npc.trainer.healer', 'M', 6))
        monsters = [cell.appearance.monster_name for cell in view.cells if cell.appearance.tile_id == 'monster']
        self.assertEqual(monsters, ['Near invisible'])

    def test_targeting_is_clipped_and_cursor_on_unexplored_terrain_is_blank(self) -> None:
        game = _game('..+.....', '........')
        game.player.x = game.player.y = 0
        game.start_targeting('Look', lambda x, y: None)
        state = game.targeting
        assert state is not None
        state.x = 4
        game.explored[0][4] = game.visible[0][4] = False

        view = snapshot_map(game, 5, 2)
        self.assertEqual(_layers(view, 4, 0), [Appearance('unexplored', ' ', None),
                                              Appearance('target.cursor', ' ', 4, reverse=True)])
        self.assertFalse(any(cell.appearance.tile_id == 'target.path' for cell in view.cells))

        game.map[0][2] = '.'
        view = snapshot_map(game, 3, 2)
        self.assertEqual([(cell.x, cell.y) for cell in view.cells if cell.appearance.tile_id == 'target.path'],
                         [(1, 0), (2, 0)])
        self.assertFalse(any(cell.appearance.tile_id == 'target.cursor' for cell in view.cells))

    def test_hidden_item_properties_do_not_change_the_snapshot(self) -> None:
        game = _game('.....')
        one = Item('Potion of Healing', None, value=20, material_type='potion', effect_type='heal')
        two = Item('Potion of Haste', None, value=3, material_type='potion', effect_type='haste')
        ring = Equipment('Copper Ring', 'ring', 'finger', 1, material_type='Copper')
        magic_ring = Equipment('Mithril Ring', 'ring', 'finger', 3, material_type='Mithril')
        ring.enchant_known = ring.curse_known = magic_ring.enchant_known = magic_ring.curse_known = False
        magic_ring.enchantment, magic_ring.cursed = -3, True

        for first, second in ((one, two), (ring, magic_ring)):
            with self.subTest(slot=first.name):
                first.x = second.x = 0
                first.y = second.y = 0
                game.items = [first]
                before = snapshot_map(game, 5, 1)
                game.items = [second]
                self.assertEqual(snapshot_map(game, 5, 1), before)

    def test_seeded_snapshot_does_not_change_saved_state_or_targeting(self) -> None:
        game = Game(24, 80, None, seed=40)
        game.enter_dungeon()
        game.start_look()
        state = game.targeting
        assert state is not None
        cursor = (state.x, state.y, state.target_index, tuple(state.targets))
        before_rng = rng.getstate()

        with patch('classes.save_manager.write_json_atomic') as write:
            game.save_manager.save_game(game, 1)
            before = write.call_args.args[1]
            frame = snapshot_map(game, 40, 16)
            self.assertEqual(frame, snapshot_map(game, 40, 16))
            game.save_manager.save_game(game, 1)
            after = write.call_args.args[1]

        for data in (before, after):
            del data['timestamp'], data['playtime']
        self.assertEqual(before, after)
        self.assertEqual(before_rng, rng.getstate())
        self.assertIs(game.targeting, state)
        self.assertTrue(game.targeting_mode)
        self.assertEqual(cursor, (state.x, state.y, state.target_index, tuple(state.targets)))

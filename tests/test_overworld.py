"""World travel, location state and saves through the normal game entry points."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest.mock import patch

from classes.game import Game
from classes.item import Item
from classes.overworld import OVERWORLD_PATH, load_overworld
from classes.save_manager import SaveManager


class TestOverworld(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(24, 80, None, seed=91)
        self.game.world = replace(self.game.world, encounter_chances={})
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.saves = SaveManager(folder.name)

    def round_trip(self) -> Game:
        self.saves.save_game(self.game, 1)
        self.assertEqual(self.saves.get_save_info(1)['location'], self.game.location_name)
        loaded = Game.create_minimal(24, 80, None)
        loaded.world = self.game.world
        self.saves.load_game(loaded, 1)
        self.game = loaded
        return loaded

    def test_scrollable_map_registry_and_town_dungeon_loop(self) -> None:
        game = self.game
        town = game.world.town
        self.assertTrue(game.in_overworld)
        self.assertGreater(game.width, 80)
        self.assertGreater(game.height, 23)
        self.assertEqual((game.player.x, game.player.y), game.world.start)
        self.assertIn(town, game.known_destinations())
        self.assertEqual(game.turn_count, 0)
        game.place_on_floor(Item('Trail marker', None), *game.world.start)
        game = self.round_trip()

        game.player_move_or_attack(town.position[0] - game.player.x, town.position[1] - game.player.y)
        self.assertTrue(game.in_town)
        self.assertEqual(game.turn_count, 1)
        game = self.round_trip()
        assert game.town_gate is not None
        game.walk_to(*game.town_gate)
        self.assertTrue(game.in_overworld)
        self.assertEqual((game.player.x, game.player.y), town.position)
        self.assertIn('Trail marker', [item.name for item in game.items])
        game = self.round_trip()

        site = game.world.locations[game.world.primary_dungeon]
        game.walk_to(*site.position)
        self.assertEqual(game.dungeon_level, 1)
        self.assertEqual((game.width, game.height), (80, 23))
        game = self.round_trip()
        game.use_stairs('up')
        self.assertTrue(game.in_overworld)
        self.assertEqual((game.player.x, game.player.y), site.position)
        self.assertIn((site.id, 1), game.level_cache)

    def test_fast_travel_advances_turns_and_hunger(self) -> None:
        game = self.game
        site = game.world.locations[game.world.primary_dungeon]
        x, y = site.position
        game.explored[y][x] = True
        game.handle_input(ord('J'))
        self.assertTrue(game.overworld_travel_mode)
        self.assertIn(site.name, '\n'.join(game.renderer.travel_menu_lines()))
        game.handle_input(ord('b'))
        self.assertFalse(game.overworld_travel_mode)
        self.assertEqual(game.dungeon_level, 1)
        self.assertGreater(game.turn_count, 40)
        self.assertGreater(game.player.status_comp.hunger, 0)

    def test_fast_travel_interrupts_for_an_encounter_and_saves_it(self) -> None:
        game = self.game
        game.world = replace(game.world, encounter_chances={'.': 1, ':': 1, 'F': 1, 'n': 1},
                             encounter_monsters=('Giant Rat',))
        site = game.world.locations[game.world.primary_dungeon]
        game.explored[site.position[1]][site.position[0]] = True
        game.fast_travel(site)
        self.assertTrue(game.in_overworld)
        self.assertEqual(game.turn_count, 1)
        self.assertEqual([enemy.name for enemy in game.enemies], ['Giant Rat'])
        self.assertIn('Fast travel interrupted.', game.messages)
        game = self.round_trip()
        self.assertEqual([enemy.name for enemy in game.enemies], ['Giant Rat'])
        game.return_to_town()
        game = self.round_trip()
        game.leave_location()
        self.assertEqual([enemy.name for enemy in game.enemies], ['Giant Rat'])

    def test_encounter_spawns_behind_cover(self) -> None:
        game = self.game
        game.world = replace(game.world, encounter_chances={':': 1}, encounter_monsters=('Giant Rat',))
        game._roll_overworld_encounter()  # pyright: ignore[reportPrivateUsage]
        [enemy] = game.enemies
        self.assertFalse(game.has_line_of_sight(game.player.x, game.player.y, enemy.x, enemy.y))

    def test_second_data_defined_dungeon_keeps_its_own_levels(self) -> None:
        world_path = self.saves.save_dir / 'world.json'
        data = json.loads(OVERWORLD_PATH.read_text(encoding='utf-8'))
        data['locations']['millhaven']['map'] = str(OVERWORLD_PATH.parent / 'town.json')
        data['locations']['ruin'] = {'kind': 'dungeon', 'name': 'Lonely Ruin', 'final_depth': 2}
        data['legend']['R'] = {'tile': 'O', 'tag': 'location:ruin'}
        x, y = self.game.world.start
        row = data['tiles'][y]
        data['tiles'][y] = row[:x + 1] + 'R' + row[x + 2:]
        world_path.write_text(json.dumps(data), encoding='utf-8')
        world = load_overworld(world_path)
        with patch('classes.game.load_overworld', return_value=world):
            game = Game(24, 80, None, seed=91)
            self.game = game
            game.player_move_or_attack(1, 0)
            self.assertEqual((game.dungeon_id, game.final_depth, game.dungeon_level), ('ruin', 2, 1))
            assert game.stairs_up_x is not None and game.stairs_up_y is not None
            game.place_on_floor(Item('Ruin marker', None), game.stairs_up_x, game.stairs_up_y)
            game.use_stairs('up')
            game.enter_dungeon()
            self.assertNotIn('Ruin marker', [item.name for item in game.items])
            game.use_stairs('up')
            game = self.round_trip()
            self.assertIn(('ruin', 1), game.level_cache)
            self.assertIn((world.primary_dungeon, 1), game.level_cache)
            game.enter_dungeon('ruin')
            self.assertIn('Ruin marker', [item.name for item in game.items])

    def test_legacy_town_save_retains_items_bank_and_shop_state(self) -> None:
        game = self.game
        game.return_to_town()
        game.town.bank_gold = 315
        game.place_on_floor(Item('Legacy token', None), 0, 0)
        shop = next(iter(game.shops.values()))
        shop.stock.clear()
        self.saves.save_game(game, 1)
        path = self.saves.slot_path(1)
        data = json.loads(path.read_text())
        data['version'] = '2.14'
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, None)
        self.saves.load_game(loaded, 1)
        self.assertTrue(loaded.in_town)
        self.assertEqual(loaded.town.bank_gold, 315)
        self.assertIn('Legacy token', [item.name for item in loaded.items])
        self.assertEqual(next(s for s in loaded.shops.values() if s.kind_id == shop.kind_id).stock, [])
        assert loaded.town_gate is not None
        loaded.walk_to(*loaded.town_gate)
        self.assertTrue(loaded.in_overworld)

"""World travel, location state and saves through the normal game entry points."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest.mock import patch

from classes.game import Game
from classes.item import Item
from classes.overworld import MOUNTAIN_TILE, OVERWORLD_PATH, TREE_TILE, WATER_TILE, load_overworld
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
        self.assertTrue(game.travel_mode)
        self.assertIn(site.name, '\n'.join(game.renderer.travel_menu_lines()))
        game.handle_input(ord('b'))
        self.assertFalse(game.travel_mode)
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

    def test_all_world_terrain_except_mountains_is_walkable(self) -> None:
        game = self.game
        distances, _ = game.get_flow_field()
        self.assertEqual((game.width, game.height), (140, 40))
        for y, row in enumerate(game.map):
            for x, tile in enumerate(row):
                self.assertEqual(game.is_valid_move(x, y), tile != MOUNTAIN_TILE)
                if tile != MOUNTAIN_TILE:
                    self.assertIn((x, y), distances)
        for tile in (TREE_TILE, WATER_TILE):
            self.assertTrue(any(game.map[y][x] == tile for x, y in distances))
        towns = [site for site in game.world.locations.values() if site.kind == 'town']
        dungeons = [site for site in game.world.locations.values() if site.kind == 'dungeon']
        self.assertEqual((len(towns), len(dungeons)), (4, 5))
        for site in towns + dungeons:
            with self.subTest(site=site.id):
                self.assertIn(site.position, distances)
                self.assertIsNotNone(game.find_path(game.world.start, site.position, avoid_other_locations=True))

    def test_city_gate_services_and_independent_visits_survive_loading(self) -> None:
        game = self.game
        game.return_to_town()
        game.town.bank_gold = 40
        game.place_on_floor(Item('Millhaven marker', None), game.player.x, game.player.y)
        game.leave_location()
        for site in game.world.locations.values():
            if site.kind != 'town' or site == game.world.town:
                continue
            with self.subTest(site=site.id):
                game = self.game
                game.walk_to(*site.position)
                self.assertTrue(game.in_town)
                self.assertEqual(game.location_name, site.name)
                self.assertEqual(game.town.bank_gold, 40)
                self.assertFalse(game.items)
                self.assertIsNotNone(game.town_gate)
                origin = game.player.x, game.player.y
                for _, point in game.town_travel_destinations():
                    self.assertIsNotNone(game.find_path(origin, point))
                game.place_on_floor(Item(site.name, None), *origin)
                game = self.round_trip()
                self.assertEqual(game.town_id, site.id)
                self.assertEqual([item.name for item in game.items], [site.name])
                game.leave_location()
                self.assertEqual((game.player.x, game.player.y), site.position)
        game = self.round_trip()
        self.assertEqual(len(game.town_cache), 4)
        game.return_to_town()
        self.assertEqual([item.name for item in game.items], ['Millhaven marker'])

    def test_town_travel_reaches_services_and_discovered_world_sites(self) -> None:
        game = self.game
        crypt = game.world.locations[game.world.primary_dungeon]
        game.explored[crypt.position[1]][crypt.position[0]] = True
        game.return_to_town()
        game.town.npcs.clear()
        game.handle_input(ord('J'))
        self.assertTrue(game.travel_mode)
        towns = game.town_travel_destinations()
        index = next(i for i, (name, _) in enumerate(towns) if name == 'Valley Bank')
        if index >= 8:
            game.handle_input(ord('+'))
        game.handle_input(ord('a') + index % 8)
        self.assertFalse(game.travel_mode)
        self.assertIsNotNone(game.town_menu)
        self.assertGreater(game.turn_count, 0)
        game.handle_input(27)
        game.handle_input(ord('J'))
        game.handle_input(9)
        self.assertIn(crypt.name, '\n'.join(game.renderer.travel_menu_lines()))
        self.assertNotIn(game.world.locations['saltmere'].name, '\n'.join(game.renderer.travel_menu_lines()))
        game.handle_input(ord('a'))
        self.assertEqual((game.dungeon_level, game.dungeon_id), (1, crypt.id))

    def test_overworld_menu_pages_and_escapes_at_minimum_terminal_height(self) -> None:
        game = self.game
        for site in game.world.locations.values():
            game.explored[site.position[1]][site.position[0]] = True
        game.handle_input(ord('J'))
        self.assertEqual(len(game.renderer.travel_menu_lines()), 10)
        game.handle_input(ord('+'))
        self.assertIn('a) The Drowned Labyrinth', game.renderer.travel_menu_lines())
        game.handle_input(27)
        self.assertFalse(game.travel_mode)
        self.assertEqual(game.turn_count, 0)

    def test_side_dungeons_have_their_own_theme_and_stop_at_their_final_depth(self) -> None:
        game = self.game
        for site in game.world.locations.values():
            if site.kind != 'dungeon' or site.id == game.world.primary_dungeon:
                continue
            with self.subTest(site=site.id):
                game.walk_to(*site.position)
                self.assertEqual((game.dungeon_id, game.dungeon_level), (site.id, 1))
                self.assertEqual(game.level_theme, site.theme)
                game.debug_descend_to_final_depth()
                self.assertEqual(game.dungeon_level, site.final_depth)
                self.assertIsNone(game.stairs_x)
                self.assertFalse(any(enemy.guaranteed_loot for enemy in game.enemies))
                game.leave_location()
                self.assertEqual((game.player.x, game.player.y), site.position)

    def test_revised_map_migrates_legacy_exploration_and_relocates_buried_objects(self) -> None:
        game = self.game
        game.return_to_town()
        game.place_on_floor(Item('Old town marker', None), game.player.x, game.player.y)
        game.leave_location()
        game.player.x, game.player.y = 70, 3
        game.place_on_floor(Item('Old trail marker', None), game.player.x, game.player.y)
        self.saves.save_game(game, 1)
        path = self.saves.slot_path(1)
        data = json.loads(path.read_text())
        data['version'] = '2.17'
        del data['town_id']
        state = data['game_state']
        entry = state.pop('town_cache')[game.world.town_id]
        state['town_items'], state['town_explored'] = entry['items'], entry['explored']
        rows = state['map'].splitlines()
        rows[3] = rows[3][:70] + '.' + rows[3][71:]
        state['map'] = '\n'.join(rows)
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, None)
        self.assertTrue(self.saves.load_game(loaded, 1))
        self.assertEqual(loaded.map[3][70], MOUNTAIN_TILE)
        self.assertTrue(loaded.is_valid_move(loaded.player.x, loaded.player.y))
        [marker] = loaded.items
        assert marker.x is not None and marker.y is not None
        self.assertTrue(loaded.is_valid_move(marker.x, marker.y))
        loaded.return_to_town()
        self.assertEqual([item.name for item in loaded.items], ['Old town marker'])

    def test_encounter_spawns_behind_cover(self) -> None:
        game = self.game
        game.world = replace(game.world, encounter_chances={':': 1}, encounter_monsters=('Giant Rat',))
        game._roll_overworld_encounter()  # pyright: ignore[reportPrivateUsage]
        [enemy] = game.enemies
        self.assertFalse(game.has_line_of_sight(game.player.x, game.player.y, enemy.x, enemy.y))

    def test_second_data_defined_dungeon_keeps_its_own_levels(self) -> None:
        world_path = self.saves.save_dir / 'world.json'
        data = json.loads(OVERWORLD_PATH.read_text(encoding='utf-8'))
        for entry in data['locations'].values():
            if entry['kind'] == 'town':
                entry['map'] = str(OVERWORLD_PATH.parent / entry['map'])
        data['locations']['ruin'] = {'kind': 'dungeon', 'name': 'Lonely Ruin', 'final_depth': 2}
        data['legend']['U'] = {'tile': 'O', 'tag': 'location:ruin'}
        x, y = self.game.world.start
        row = data['tiles'][y]
        data['tiles'][y] = row[:x + 1] + 'U' + row[x + 2:]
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

"""World travel, location state and saves through the normal game entry points."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from classes import rng
from classes.game import Game
from classes.game_config import OverworldConfig, load_game_config
from classes.item import Item
from classes.item_loader import all_consumables, consumables_for_depth
from classes.overworld import (
    BRIDGE_TILE, DEEP_WATER_TILE, DUNGEON_TILE, HILL_TILE, ICE_TILE, MAX_SITE_WALK, MOUNTAIN_TILE, OVERWORLD_PATH,
    PEAK_TILE, RIVER_TILE, ROAD_TILE, SAND_TILE, SCRUB_TILE, SNOW_TILE, TAIGA_TILE, TOWN_TILE, TREE_TILE, TUNDRA_TILE,
    WATER_TILE, WORLD_BLOCKED, WORLD_WALKABLE, BADLANDS_TILE, Overworld, generate_overworld, load_overworld,
)
from classes.save_manager import SaveManager
from classes.shop import BOOKSHOP_ID, SHOPKEEPER_TILE, clone_item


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
        self.saves.load_game(loaded, 1)
        self.assertEqual(loaded.world, self.game.world)
        self.assertEqual(list(loaded.world.locations), list(self.game.world.locations))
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

    def test_every_town_has_a_reachable_bookseller_with_cheap_recall_scrolls(self) -> None:
        game = self.game
        for town in game.world.locations.values():
            if town.kind != 'town':
                continue
            with self.subTest(town=town.id):
                game.return_to_town(town.id)
                shop = next(shop for shop in game.shops.values() if shop.kind_id == BOOKSHOP_ID)
                recall_index = next(i for i, entry in enumerate(shop.stock) if entry.item.effect_type == 'recall')
                recall = shop.stock[recall_index]
                self.assertEqual(game.item_name(recall.item), 'Scroll of Recall')
                self.assertEqual(recall.count, 5)
                self.assertEqual(shop.price_of(recall, 10, 10), 10)
                self.assertTrue(any(entry.item.material_type == 'book' for entry in shop.stock))
                game.walk_to(shop.x, shop.y)
                self.assertIs(game.active_shop, shop)
                game.player.money = 100
                game.handle_input(ord('a') + recall_index)
                self.assertEqual(recall.count, 4)
                game.handle_input(27)
        self.assertEqual(sum(n for item, n in game.player.get_inventory_items() if item.effect_type == 'recall'), 4)
        self.assertFalse(any(item.effect_type == 'recall' for item in consumables_for_depth(1)))

    def test_recall_from_inventory_to_nearest_town_and_back_after_loading(self) -> None:
        game = self.game
        towns = [site for site in game.world.locations.values() if site.kind == 'town']
        pairs = [(site, min(towns, key=lambda town: (
            (site.position[0] - town.position[0]) ** 2 + (site.position[1] - town.position[1]) ** 2, town.id)))
                 for site in game.world.locations.values() if site.kind == 'dungeon'
                 and site.id != game.world.primary_dungeon]
        dungeon, town = next((site, town) for site, town in pairs if town.id != game.world.town_id)
        game.enter_dungeon(dungeon.id)
        game.next_level()
        arrival = game.stairs_up_x, game.stairs_up_y
        original_map = [row[:] for row in game.map]
        game.place_on_floor(Item('Recall marker', None), game.player.x, game.player.y)
        game.player.inventory.clear()
        scroll = clone_item(next(item for item in all_consumables if item.effect_type == 'recall'))
        game.player.add_item(scroll, 2)
        game.open_inventory()
        game.handle_input(ord('a'))
        self.assertFalse(game.inventory_mode)
        self.assertTrue(game.in_town)
        self.assertEqual(game.town_id, town.id)
        self.assertEqual(game.player.inventory[scroll], 1)

        game = self.round_trip()
        self.assertEqual(game.last_dungeon_visit, (dungeon.id, dungeon.first_depth + 1))
        game.open_inventory()
        game.handle_input(ord('a'))
        self.assertFalse(game.in_town or game.in_overworld)
        self.assertEqual(game.dungeon_id, dungeon.id)
        self.assertEqual(game.dungeon_level, dungeon.first_depth + 1)
        self.assertEqual((game.player.x, game.player.y), arrival)
        self.assertEqual(game.map, original_map)
        self.assertIn('Recall marker', [item.name for item in game.items])
        self.assertFalse(game.player.inventory)

    def test_recall_from_overworld_with_regeneration_keeps_last_dungeon(self) -> None:
        game = self.game
        game.options.regenerate_levels = True
        recall = clone_item(next(item for item in all_consumables if item.effect_type == 'recall'))
        game.player.add_item(recall)
        game.use_item(recall)
        self.assertTrue(game.in_overworld)
        self.assertIn(recall, game.player.inventory)
        self.assertIn("haven't visited a dungeon", game.messages[-1])

        side_dungeon = next(site for site in game.world.locations.values()
                            if site.kind == 'dungeon' and site.id != game.world.primary_dungeon)
        game.enter_dungeon(side_dungeon.id)
        game.leave_location()
        self.assertEqual(game.level_cache, {})
        self.assertTrue(game.in_overworld)
        game.use_item(recall)
        self.assertEqual(game.dungeon_id, side_dungeon.id)
        self.assertEqual(game.dungeon_level, side_dungeon.first_depth)
        self.assertNotIn(recall, game.player.inventory)

    def test_legacy_town_save_adds_bookseller_without_displacing_player_or_restocking(self) -> None:
        game = self.game
        game.enter_dungeon()
        game.next_level()
        game.process_turn()
        game.return_to_town()
        shop = next(shop for shop in game.shops.values() if shop.kind_id == BOOKSHOP_ID)
        position = shop.x, shop.y
        game.map[shop.y][shop.x] = '.'
        del game.shops[position]
        game.player.x, game.player.y = position
        existing = {point: keeper.to_dict() for point, keeper in game.shops.items()}
        self.saves.save_game(game, 1)
        path = self.saves.slot_path(1)
        save = json.loads(path.read_text())
        save['version'] = '2.20'
        del save['last_dungeon_visit']
        path.write_text(json.dumps(save))

        loaded = Game.create_minimal(24, 80, None)
        self.saves.load_game(loaded, 1)
        self.assertEqual(loaded.last_dungeon_visit, (game.world.primary_dungeon, 2))
        self.assertEqual((loaded.player.x, loaded.player.y), position)
        self.assertEqual({point: loaded.shops[point].to_dict() for point in existing}, existing)
        shop = next(shop for shop in loaded.shops.values() if shop.kind_id == BOOKSHOP_ID)
        self.assertNotEqual((shop.x, shop.y), position)
        self.assertEqual(loaded.map[shop.y][shop.x], SHOPKEEPER_TILE)
        self.assertIsNotNone(loaded.find_path(position, (shop.x, shop.y)))

    def test_fast_travel_advances_turns_and_hunger(self) -> None:
        game = self.game
        site = game.world.locations[game.world.primary_dungeon]
        x, y = site.position
        game.explored[y][x] = True
        game.handle_input(ord('J'))
        self.assertTrue(game.travel_mode)
        self.assertIn(site.name, '\n'.join(game.renderer.travel_menu_lines()))
        path = game.find_path(game.world.start, site.position, avoid_other_locations=True)
        assert path is not None
        game.handle_input(ord('b'))
        self.assertFalse(game.travel_mode)
        self.assertEqual(game.dungeon_level, 1)
        self.assertEqual(game.turn_count, len(path) - 1)
        self.assertGreater(game.player.status_comp.hunger, 0)

    def test_fast_travel_interrupts_for_an_encounter_and_saves_it(self) -> None:
        game = self.game
        game.world = replace(game.world, encounter_chances=dict.fromkeys(WORLD_WALKABLE, 1),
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

    def test_open_terrain_is_walkable_and_every_site_can_be_reached(self) -> None:
        game = self.game
        game.in_overworld = False  # the flow field covers the whole map only off the overworld
        with patch.object(Game, '_walkable_terrain', return_value=WORLD_WALKABLE):
            distances, _ = game.get_flow_field()
        game.in_overworld = True
        self.assertEqual((game.width, game.height), (140, 40))
        for y, row in enumerate(game.map):
            for x, tile in enumerate(row):
                self.assertEqual(game.is_valid_move(x, y), tile not in WORLD_BLOCKED)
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
        site = game.world.locations['drowned_labyrinth']
        label = f'a) The Drowned Labyrinth (depths {site.first_depth}-{site.final_depth})'
        self.assertIn(label, game.renderer.travel_menu_lines())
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
                self.assertEqual((game.dungeon_id, game.dungeon_level), (site.id, site.first_depth))
                self.assertEqual(game.level_theme, site.theme)
                game.debug_descend_to_final_depth()
                self.assertEqual(game.dungeon_level, site.final_depth)
                self.assertIsNone(game.stairs_x)
                self.assertFalse(any(enemy.guaranteed_loot for enemy in game.enemies))
                game.leave_location()
                self.assertEqual((game.player.x, game.player.y), site.position)

    def test_revised_map_migrates_legacy_exploration_and_relocates_buried_objects(self) -> None:
        with patch('classes.game.generate_overworld', return_value=load_overworld()):
            game = Game(24, 80, None, seed=91)
        game.return_to_town()
        game.place_on_floor(Item('Old town marker', None), game.player.x, game.player.y)
        game.leave_location()
        game.player.x, game.player.y = 70, 3
        game.place_on_floor(Item('Old trail marker', None), game.player.x, game.player.y)
        self.saves.save_game(game, 1)
        path = self.saves.slot_path(1)
        data = json.loads(path.read_text())
        data['version'] = '2.17'
        del data['world']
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
        x, y = load_overworld().start
        row = data['tiles'][y]
        data['tiles'][y] = row[:x + 1] + 'U' + row[x + 2:]
        world_path.write_text(json.dumps(data), encoding='utf-8')
        world = replace(load_overworld(world_path), encounter_chances={})
        config = replace(load_game_config(), overworld=OverworldConfig(dungeon_count=6))
        with (patch('classes.game.load_overworld', return_value=world),
              patch('classes.game.load_game_config', return_value=config)):
            game = Game(24, 80, None, seed=91)
            self.game = game
            game.walk_to(*game.world.locations['ruin'].position)
            ruin = game.world.locations['ruin']
            self.assertEqual((game.dungeon_id, game.final_depth, game.dungeon_level),
                             ('ruin', ruin.final_depth, ruin.first_depth))
            assert game.stairs_up_x is not None and game.stairs_up_y is not None
            game.place_on_floor(Item('Ruin marker', None), game.stairs_up_x, game.stairs_up_y)
            game.use_stairs('up')
            game.enter_dungeon()
            self.assertNotIn('Ruin marker', [item.name for item in game.items])
            game.use_stairs('up')
            game = self.round_trip()
            self.assertIn(('ruin', ruin.first_depth), game.level_cache)
            self.assertIn((world.primary_dungeon, 1), game.level_cache)
            game.enter_dungeon('ruin')
            self.assertIn('Ruin marker', [item.name for item in game.items])

    def test_legacy_town_save_retains_items_bank_and_shop_state(self) -> None:
        with patch('classes.game.generate_overworld', return_value=load_overworld()):
            game = Game(24, 80, None, seed=91)
        game.return_to_town()
        game.town.bank_gold = 315
        game.place_on_floor(Item('Legacy token', None), 0, 0)
        shop = next(iter(game.shops.values()))
        shop.stock.clear()
        self.saves.save_game(game, 1)
        path = self.saves.slot_path(1)
        data = json.loads(path.read_text())
        data['version'] = '2.14'
        del data['world']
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

    def test_generated_valleys_reproduce_without_using_gameplay_rng(self) -> None:
        config = OverworldConfig(width=175, height=87, town_count=7, dungeon_count=9)
        template = load_overworld()
        state = rng.getstate()
        valley = generate_overworld(54, config, template)
        self.assertEqual(rng.getstate(), state)
        self.assertEqual(valley, generate_overworld(54, config, template))
        other = generate_overworld(13, config, template)
        self.assertNotEqual(valley.tiles, other.tiles)
        self.assertNotEqual([site.position for site in valley.locations.values()],
                            [site.position for site in other.locations.values()])
        self.assertEqual(list(valley.locations), list(other.locations))
        for world in (valley, other, generate_overworld(1, OverworldConfig(4, 4, 2, 2), template)):
            game = self.game
            game.world = world
            game.generate_level()
            self.assertEqual((game.width, game.height), (len(world.tiles[0]), len(world.tiles)))
            sites = list(world.locations.values())
            self.assertEqual(len({site.position for site in sites}), len(sites))
            self.assertEqual((sum(site.kind == 'town' for site in sites),
                              sum(site.kind == 'dungeon' for site in sites)),
                             (2, 2) if game.width == 4 else (7, 9))
            for site in sites:
                with self.subTest(site=site.id, width=game.width):
                    self.assertIsNotNone(game.find_path(world.start, site.position, avoid_other_locations=True))

    def test_large_world_scrolls_and_revisits_a_generated_town_after_resize_and_load(self) -> None:
        config = replace(load_game_config(), overworld=OverworldConfig(256, 120, 8, 9))
        with patch('classes.game.load_game_config', return_value=config):
            self.game = Game(24, 80, None, seed=159)
        game = self.game
        game.world = replace(game.world, encounter_chances={})
        town = game.world.locations['generated-town-5']
        sx, sy = game.world.start
        tx, ty = town.position
        self.assertGreater(abs(tx - sx), 2 * 64)
        self.assertGreater(abs(ty - sy), 2 * 14)
        path = game.find_path((sx, sy), town.position, avoid_other_locations=True)
        assert path is not None
        screen = MagicMock()
        for index, size in enumerate(((20, 64), (15, 40), (27, 80))):
            with self.subTest(screen_size=size):
                x, y = path[(len(path) - 2) * index // 2]
                if (game.player.x, game.player.y) != (x, y):
                    game.walk_to(x, y)
                self.assertEqual((game.player.x, game.player.y), (x, y))
                height, width = size
                screen.getmaxyx.return_value = size
                screen.reset_mock()
                with patch('classes.renderer.curses.color_pair', return_value=0):
                    game.renderer.draw(screen)
                row, column = next(call.args[:2] for call in screen.addch.call_args_list if call.args[2] == '@')
                self.assertEqual(column, x - max(0, min(x - width // 2, game.width - width)))
                rows = height - 6
                self.assertEqual(row, y - max(0, min(y - rows // 2, game.height - rows)))

        game.walk_to(tx, ty)
        self.assertEqual(game.town_id, town.id)
        game.place_on_floor(Item('Town marker', None), game.player.x, game.player.y)
        game = self.round_trip()  # The loader now has the default dimensions from game.json.
        game.leave_location()
        self.assertEqual((game.player.x, game.player.y, game.width, game.height), (tx, ty, 256, 120))
        self.assertIn(game.world.town, game.known_destinations())
        game.fast_travel(game.world.town)
        self.assertEqual(game.town_id, game.world.town.id)
        game.leave_location()
        self.assertIn(town, game.known_destinations())
        game.walk_to(tx, ty)
        self.assertEqual(game.town_id, town.id)
        self.assertIn('Town marker', [item.name for item in game.items])

    def test_legacy_valley_replaces_generated_world_on_load(self) -> None:
        world = load_overworld()
        with patch('classes.game.generate_overworld', return_value=world):
            legacy_game = Game(24, 80, None, seed=91)
        site = world.locations['rootwater']
        x, y = site.position
        legacy_game.explored[y][x] = True
        legacy_game.enter_dungeon(site.id)
        self.saves.save_game(legacy_game, 1)
        path = self.saves.slot_path(1)
        data = json.loads(path.read_text())
        data['version'] = '2.19'
        del data['world']
        path.write_text(json.dumps(data))

        self.assertNotEqual(self.game.world, world)
        self.saves.load_game(self.game, 1)
        self.assertEqual(self.game.world, world)
        self.game.leave_location()
        self.assertEqual((self.game.player.x, self.game.player.y), site.position)
        self.assertIn(site, self.game.known_destinations())
        self.round_trip()


Cell = tuple[int, int]


def beside(cell: Cell) -> tuple[Cell, ...]:
    x, y = cell
    return (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)


class TestGeneratedGeography(unittest.TestCase):
    def generate(self, seed: int, width: int = 80, height: int = 60, towns: int = 4, **levels: int) -> Overworld:
        return generate_overworld(seed, OverworldConfig(width, height, towns, 5, **levels), load_overworld(), 20)

    def spread(self, world: Overworld, start: Cell, allowed: frozenset[str]) -> set[Cell]:
        """Cells joined to ``start`` side by side over ``allowed`` terrain."""
        cells = {(x, y) for y, row in enumerate(world.tiles) for x, tile in enumerate(row) if tile in allowed}
        reached, pending = {start}, [start]
        while pending:
            for near in beside(pending.pop()):
                if near in cells and near not in reached:
                    reached.add(near)
                    pending.append(near)
        return reached

    def check(self, world: Overworld, width: int, height: int) -> None:
        self.assertEqual((len(world.tiles[0]), len(world.tiles)), (width, height))
        self.assertLessEqual({tile for row in world.tiles for tile in row}, WORLD_WALKABLE | WORLD_BLOCKED)
        sites = list(world.locations.values())
        self.assertEqual(len({site.position for site in sites}), len(sites))
        self.assertEqual(len({site.name for site in sites}), len(sites))
        x, y = world.town.position
        self.assertEqual(world.start, (x - 1, y))
        ways = self.spread(world, world.start, WORLD_WALKABLE - {TOWN_TILE, DUNGEON_TILE})
        roads = self.spread(world, world.start, frozenset({ROAD_TILE, BRIDGE_TILE}))
        self.assertIn(world.tiles[y][x - 1], (ROAD_TILE, BRIDGE_TILE))
        for site in sites:
            sx, sy = site.position
            self.assertEqual(world.tiles[sy][sx], TOWN_TILE if site.kind == 'town' else DUNGEON_TILE)
            self.assertTrue(ways.intersection(beside(site.position)), site)
            self.assertTrue(roads.intersection(beside(site.position)), site)

    def test_worlds_are_valid_at_every_size_and_extreme(self) -> None:
        extremes: tuple[dict[str, int], ...] = (
            {}, {'sea_level': 2, 'ruggedness': 2}, {'sea_level': -2, 'rainfall': 2},
            {'temperature': 2, 'rainfall': -2}, {'temperature': -2, 'ruggedness': 2},
        )
        for width, height, seeds in ((4, 200, 1), (12, 9, 3), (16, 16, 3), (40, 40, 2), (140, 40, 1), (192, 128, 1)):
            for number, levels in enumerate(extremes):
                for seed in range(number * 10, number * 10 + seeds):
                    with self.subTest(size=(width, height), seed=seed, levels=levels):
                        self.check(self.generate(seed, width, height, **levels), width, height)

    def test_a_world_with_no_spare_room_still_fits_its_sites(self) -> None:
        for width, height, towns, dungeons in ((4, 4, 2, 2), (4, 4, 1, 1), (5, 5, 1, 3), (20, 10, 25, 25)):
            with self.subTest(size=(width, height)):
                config = OverworldConfig(width, height, towns, dungeons, sea_level=2, ruggedness=2)
                self.check(generate_overworld(3, config, load_overworld()), width, height)

    def test_settings_that_cannot_work_are_adjusted(self) -> None:
        self.check(generate_overworld(1, OverworldConfig(1, 2, 9, 0, sea_level=9), load_overworld()), 4, 4)

    def test_largest_world_keeps_its_sites_within_a_walk_of_home(self) -> None:
        world = self.generate(4, 512, 512, towns=8)
        self.check(world, 512, 512)
        reached, edge = {world.start}, [world.start]
        for _ in range(MAX_SITE_WALK):
            edge = [(x, y) for cx, cy in edge for x in (cx - 1, cx, cx + 1) for y in (cy - 1, cy, cy + 1)
                    if (x, y) not in reached and 0 <= x < 512 and 0 <= y < 512 and world.tiles[y][x] not in WORLD_BLOCKED
                    and not reached.add((x, y))]
        self.assertLessEqual({site.position for site in world.locations.values()}, reached)

    def test_main_dungeon_is_near_home(self) -> None:
        for seed in range(12):
            world = self.generate(seed, 140, 40, sea_level=seed % 3, ruggedness=seed % 3)
            (hx, hy), (x, y) = world.town.position, world.locations[world.primary_dungeon].position
            self.assertTrue(8 <= max(abs(x - hx), abs(y - hy)) <= 16, seed)

    def test_settings_change_the_world_and_repeat(self) -> None:
        first = self.generate(8, sea_level=1, rainfall=-1)
        self.assertEqual(first, self.generate(8, sea_level=1, rainfall=-1))
        self.assertNotEqual(first.tiles, self.generate(8).tiles)
        self.assertEqual(Overworld.from_dict(json.loads(json.dumps(first.to_dict()))), first)

    def test_each_setting_moves_its_share_of_the_terrain(self) -> None:
        sea = {WATER_TILE, DEEP_WATER_TILE}
        for setting, tiles, rises in (
            ('sea_level', sea, True),
            ('temperature', {ICE_TILE, SNOW_TILE, TUNDRA_TILE, TAIGA_TILE}, False),
            ('rainfall', {SAND_TILE, SCRUB_TILE, BADLANDS_TILE}, False),
            ('ruggedness', {HILL_TILE, MOUNTAIN_TILE, PEAK_TILE}, True),
        ):
            shares: list[float] = []
            for level in (-2, 0, 2):
                cells = [tile for seed in (1, 2) for row in self.generate(seed, 140, 60, **{setting: level}).tiles
                         for tile in row if tile not in sea or setting == 'sea_level']
                shares.append(sum(tile in tiles for tile in cells) / len(cells))
            with self.subTest(setting=setting, shares=shares):
                low, middle, high = shares if rises else shares[::-1]
                self.assertGreater(middle, low + 0.05)
                self.assertGreater(high, middle + 0.05)

    def test_rivers_run_into_water(self) -> None:
        rivers = 0
        for seed in range(4):
            world = self.generate(seed, 140, 60)
            left = {(x, y) for y, row in enumerate(world.tiles) for x, tile in enumerate(row) if tile == RIVER_TILE}
            while left:
                river = self.spread(world, left.pop(), frozenset({RIVER_TILE, BRIDGE_TILE}))
                left -= river
                rivers += 1
                self.assertTrue(any(world.tiles[y][x] == WATER_TILE for cell in river for x, y in beside(cell)
                                    if 0 <= x < 140 and 0 <= y < 60), river)
        self.assertGreater(rivers, 4)

    def test_a_large_world_has_every_terrain(self) -> None:
        world = self.generate(2, 192, 128, towns=6)
        self.assertEqual({tile for row in world.tiles for tile in row}, WORLD_WALKABLE | WORLD_BLOCKED)

    def test_extra_sites_get_place_names(self) -> None:
        template = load_overworld()
        config = OverworldConfig(192, 128, 60, 9)
        world = generate_overworld(6, config, template)
        self.check(world, 192, 128)
        extra = [site for site in world.locations.values() if site.id not in template.locations]
        self.assertEqual(len(extra), 60)
        plain = {name for names in template.extra_names.values() for name in names}
        self.assertGreater(sum(site.name in plain for site in extra), 40)
        self.assertFalse(any(char.isdigit() for site in extra for char in site.name))
        self.assertEqual({site_id: site.name for site_id, site in template.locations.items()},
                         {site_id: world.locations[site_id].name for site_id in template.locations})
        unnamed = generate_overworld(6, OverworldConfig(80, 60, 5, 5), replace(template, extra_names={}))
        self.assertEqual(unnamed.locations['generated-town-5'].name, 'Eldercross 5')

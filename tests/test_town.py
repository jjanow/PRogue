"""Town life: NPCs and rumours, the bank, the board and bank screens, saving (chunk 20)."""
from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from classes import town
from classes.game import Game
from classes.item import Item
from classes.item_loader import all_consumables, all_equipment, forge_equipment
from classes.monster_loader import all_monsters
from classes.save_manager import TOWN_SAVE_VERSION, SaveManager, migrate_town
from classes.static_map_loader import StaticMapLoader
from classes.town import (
    BANK_TILE,
    BOARD_TILE,
    BRIDGE_TILE,
    COUNTER_TILE,
    NPC_CONFIG,
    TOWN_MAP_PATH,
    Npc,
    TownMenu,
    make_rumour,
    parse_npc_config,
    wander_npcs,
)


def _stdscr() -> MagicMock:
    mock = MagicMock()
    mock.getmaxyx.return_value = (24, 80)
    return mock


def _town_game() -> Game:
    return Game(23, 80, _stdscr(), start_in_town=True)


def _potion() -> Item:
    t = all_consumables[0]
    return Item(t.name, t.effect, value=t.value, weight=t.weight, effect_type=t.effect_type,
                gold_value=t.gold_value, material_type=t.material_type)


def _tile_pos(game: Game, tile: str) -> tuple[int, int]:
    return next((x, y) for y, row in enumerate(game.map) for x, ch in enumerate(row) if ch == tile)


class TestTownSetup(unittest.TestCase):
    def test_board_bank_and_npcs_in_town(self) -> None:
        game = _town_game()
        self.assertEqual(sum(row.count(BOARD_TILE) for row in game.map), 1)
        self.assertEqual(sum(row.count(BANK_TILE) for row in game.map), 1)
        self.assertEqual(len(game.town.npcs), len(NPC_CONFIG.npcs))
        for npc in game.town.npcs:
            self.assertEqual(game.map[npc.y][npc.x], '.')
            self.assertNotEqual((npc.x, npc.y), (game.player.x, game.player.y))
        self.assertTrue(game.town.quests.offers)

    def test_board_and_bank_block_movement(self) -> None:
        game = _town_game()
        for tile in (BOARD_TILE, BANK_TILE):
            x, y = _tile_pos(game, tile)
            self.assertFalse(game.is_valid_move(x, y))

    def test_enclosed_shops_and_bank_are_reachable_through_doors(self) -> None:
        game = _town_game()
        _, _, spawns, _ = StaticMapLoader().load(TOWN_MAP_PATH)
        for tag, point in spawns.items():
            if tag == 'shop:bookshop':
                continue
            if not tag.startswith('shop:') and tag != 'bank':
                continue
            with self.subTest(service=tag):
                path = game.find_path(game.player, point)
                self.assertIsNotNone(path)
                assert path is not None
                self.assertIn('+', [game.map[y][x] for x, y in path])
                x, y = point
                self.assertIn(COUNTER_TILE, (game.map[y][x - 1], game.map[y][x + 1]))

    def test_board_and_gate_are_reachable_from_the_street(self) -> None:
        game = _town_game()
        _, _, spawns, _ = StaticMapLoader().load(TOWN_MAP_PATH)
        for tag in ('quest_board', 'town_gate'):
            with self.subTest(place=tag):
                path = game.find_path(game.player, spawns[tag])
                self.assertIsNotNone(path)
                assert path is not None
                self.assertNotIn('+', [game.map[y][x] for x, y in path])

    def test_stream_blocks_movement_and_bridge_is_in_flow_field(self) -> None:
        game = _town_game()
        water = _tile_pos(game, '~')
        bridge = _tile_pos(game, BRIDGE_TILE)
        distances, _ = game.get_flow_field()
        self.assertFalse(game.is_valid_move(*water))
        self.assertNotIn(water, distances)
        self.assertIsNone(game.find_path(game.player, water))
        self.assertTrue(game.is_valid_move(*bridge))
        self.assertIn(bridge, distances)

    def test_closed_shop_door_hides_keeper(self) -> None:
        game = _town_game()
        game.player.x, game.player.y = 10, 8
        game.update_fov()
        self.assertFalse(game.visible[4][10])
        game.open_door(0, -1)
        self.assertTrue(game.visible[4][10])


class TestNpcWandering(unittest.TestCase):
    def test_wandering_stays_on_free_floor(self) -> None:
        game = _town_game()
        rng = random.Random(3)
        blocked = {(game.stairs_x, game.stairs_y)} | set(game.shops)
        for _ in range(500):
            wander_npcs(game, rng)
            positions = [(n.x, n.y) for n in game.town.npcs]
            self.assertEqual(len(positions), len(set(positions)))
            for x, y in positions:
                self.assertTrue(0 <= x < game.width and 0 <= y < game.height)
                self.assertEqual(game.map[y][x], '.')
                self.assertNotIn((x, y), blocked)
                self.assertNotEqual((x, y), (game.player.x, game.player.y))

    def test_npcs_actually_move(self) -> None:
        game = _town_game()
        before = [(n.x, n.y) for n in game.town.npcs]
        rng = random.Random(1)
        for _ in range(20):
            wander_npcs(game, rng)
        self.assertNotEqual(before, [(n.x, n.y) for n in game.town.npcs])

    def test_process_turn_wanders_only_in_town(self) -> None:
        game = _town_game()
        game.town.npcs = [Npc("Tester", 't', 30, 10)]
        moved = False
        for _ in range(30):
            game.process_turn()
            moved = moved or (game.town.npcs[0].x, game.town.npcs[0].y) != (30, 10)
        self.assertTrue(moved)


class TestTalking(unittest.TestCase):
    def setUp(self) -> None:
        self.game = _town_game()
        self.game.player.x, self.game.player.y = 30, 10
        self.npc = Npc("Tester", 't', 31, 10, ('general',))
        self.game.town.npcs = [self.npc]

    def test_bump_talks_without_a_turn(self) -> None:
        turn = self.game.turn_count
        self.game.player_move_or_attack(1, 0)
        self.assertEqual((self.game.player.x, self.game.player.y), (30, 10))
        self.assertEqual(self.game.turn_count, turn)
        self.assertTrue(self.game.messages[-1].startswith('Tester says: "'))

    def test_second_bump_swaps_places(self) -> None:
        self.game.player_move_or_attack(1, 0)
        with patch('classes.town.wander_npcs'):  # the swap's turn must not move the NPC on
            self.game.player_move_or_attack(1, 0)
        self.assertEqual((self.game.player.x, self.game.player.y), (31, 10))
        self.assertEqual((self.npc.x, self.npc.y), (30, 10))

    def test_npc_is_not_attackable(self) -> None:
        self.assertNotIn(self.npc, self.game.enemies)

    def test_walk_to_gets_past_an_npc(self) -> None:
        # Auto-walk (and the borg) bump the NPC, then swap with it.
        for _ in range(3):
            self.game.walk_to(33, 10)
        self.assertEqual((self.game.player.x, self.game.player.y), (33, 10))


class TestRumours(unittest.TestCase):
    def test_placeholders_filled_for_every_topic(self) -> None:
        game = _town_game()
        rng = random.Random(0)
        for topic in town.RUMOUR_TOPICS:
            for _ in range(20):
                text = make_rumour(game, (topic,), rng)
                self.assertNotIn('{', text)
                self.assertTrue(text)

    def test_unique_rumours_skip_slain_and_final_boss(self) -> None:
        game = _town_game()
        uniques = [m for m in all_monsters if m.unique and not m.final_boss]
        game.slain_uniques = {m.name for m in uniques[1:]}
        bosses = {m.name for m in all_monsters if m.final_boss}
        rng = random.Random(0)
        for _ in range(30):
            text = make_rumour(game, ('unique',), rng)
            self.assertIn(uniques[0].name, text)
            for name in game.slain_uniques | bosses:
                self.assertNotIn(name, text)

    def test_no_uniques_left_falls_back(self) -> None:
        game = _town_game()
        game.slain_uniques = {m.name for m in all_monsters if m.unique}
        text = make_rumour(game, ('unique',), random.Random(0))
        self.assertNotIn('{', text)

    def test_config_rejects_unknown_topics(self) -> None:
        with self.assertRaises(ValueError):
            parse_npc_config({'rumours': {'gossip': ['x']}})
        with self.assertRaises(ValueError):
            parse_npc_config({'rumours': {'general': ['x']},
                              'npcs': [{'name': 'A', 'topics': ['trap']}]})


class TestBank(unittest.TestCase):
    def setUp(self) -> None:
        self.game = _town_game()

    def test_gold_in_and_out(self) -> None:
        self.game.player.money = 250
        town.deposit_gold(self.game)
        self.assertEqual((self.game.player.money, self.game.town.bank_gold), (0, 250))
        town.withdraw_gold(self.game)
        self.assertEqual((self.game.player.money, self.game.town.bank_gold), (250, 0))

    def test_items_move_as_stacks(self) -> None:
        potion = _potion()
        self.game.player.add_item(potion, 3)
        town.deposit_item(self.game, potion)
        self.assertNotIn(potion, self.game.player.inventory)
        self.assertEqual(self.game.town.bank_items[potion], 3)
        town.withdraw_item(self.game, potion)
        self.assertEqual(self.game.player.inventory[potion], 3)
        self.assertFalse(self.game.town.bank_items)

    def test_stash_survives_a_trip_below(self) -> None:
        sword = forge_equipment(all_equipment[0], enchant=False)
        self.game.player.add_item(sword)
        self.game.player.money = 100
        town.deposit_item(self.game, sword)
        town.deposit_gold(self.game)
        self.game.enter_dungeon()
        self.game._travel_to(2, 'down')  # pyright: ignore[reportPrivateUsage]
        self.game.return_to_town()
        self.assertIn(sword, self.game.town.bank_items)
        self.assertEqual(self.game.town.bank_gold, 100)

    def test_bump_opens_bank_and_keys_work(self) -> None:
        x, y = _tile_pos(self.game, BANK_TILE)
        self.game.player.x, self.game.player.y = x, y - 1
        self.game.town.npcs = []
        self.game.player_move_or_attack(0, 1)
        self.assertEqual(self.game.town_menu, TownMenu('bank'))
        self.game.player.money = 40
        self.game.handle_input(9)          # Tab: deposit
        self.game.handle_input(ord('$'))
        self.assertEqual(self.game.town.bank_gold, 40)
        self.game.handle_input(27)
        self.assertIsNone(self.game.town_menu)

    def test_menu_lines(self) -> None:
        self.game.town_menu = TownMenu('bank')
        header, lines, help_line = town.town_menu_lines(self.game)
        self.assertIn('Withdraw', header)
        self.assertEqual(lines, ["Nothing is stored here yet."])
        self.assertIn('$', help_line)


class TestTownSaves(unittest.TestCase):
    def _round_trip(self, game: Game) -> Game:
        with tempfile.TemporaryDirectory() as tmp:
            sm = SaveManager(tmp)
            sm.save_game(game, 1)
            loaded = Game.create_minimal(23, 80, _stdscr())
            sm.load_game(loaded, 1)
        return loaded

    def test_town_state_round_trips(self) -> None:
        game = _town_game()
        potion = _potion()
        game.town.bank_items[potion] = 2
        game.town.bank_gold = 77
        from classes import quests
        quests.accept(game, 0)
        loaded = self._round_trip(game)
        self.assertEqual(loaded.town.to_dict(), game.town.to_dict())
        self.assertEqual(loaded.town.bank_items[potion], 2)

    def test_stash_round_trips_from_the_dungeon(self) -> None:
        game = _town_game()
        game.town.bank_gold = 5
        game.enter_dungeon()
        loaded = self._round_trip(game)
        self.assertEqual(loaded.town.bank_gold, 5)
        self.assertFalse(loaded.in_town)

    def test_migrate_town(self) -> None:
        data: dict[str, Any] = {'version': '2.10'}
        migrate_town(data)
        self.assertIsNone(data['town'])
        current: dict[str, Any] = {'version': TOWN_SAVE_VERSION, 'town': {'bank_gold': 3}}
        migrate_town(current)
        self.assertEqual(current['town'], {'bank_gold': 3})

    def test_old_town_save_gets_board_bank_and_npcs(self) -> None:
        game = _town_game()
        with tempfile.TemporaryDirectory() as tmp:
            sm = SaveManager(tmp)
            sm.save_game(game, 1)
            path = Path(tmp) / 'save_1.json'
            data = json.loads(path.read_text())
            data['version'] = '2.10'
            del data['town']
            data['game_state']['map'] = (data['game_state']['map']
                                         .replace(BOARD_TILE, '.').replace(BANK_TILE, '.'))
            path.write_text(json.dumps(data))
            loaded = Game.create_minimal(23, 80, _stdscr())
            sm.load_game(loaded, 1)
        self.assertEqual(sum(row.count(BOARD_TILE) for row in loaded.map), 1)
        self.assertEqual(sum(row.count(BANK_TILE) for row in loaded.map), 1)
        self.assertTrue(loaded.town.npcs)
        self.assertTrue(loaded.town.quests.offers)
        self.assertEqual(loaded.town.bank_gold, 0)


if __name__ == '__main__':
    unittest.main()

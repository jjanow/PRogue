"""The quest board: offers, accepting, completion detection, rewards, dungeon hooks (chunk 20)."""
from __future__ import annotations

import random
import unittest
from unittest.mock import MagicMock

from classes import quests
from classes.game import Game
from classes.item import Equipment
from classes.monster_loader import all_monsters
from classes.quests import (
    QUEST_CONFIG,
    Quest,
    QuestLog,
    accept,
    abandon,
    claim_completed,
    generate_offers,
    is_complete,
    make_quest_item,
    on_new_level,
    parse_quest_config,
    unique_depth,
)
from classes.town import BOARD_TILE, TownMenu


def _stdscr() -> MagicMock:
    mock = MagicMock()
    mock.getmaxyx.return_value = (24, 80)
    return mock


def _first_unique() -> str:
    return next(m.name for m in all_monsters if m.unique and not m.final_boss)


class TestRules(unittest.TestCase):
    def test_unique_depth(self) -> None:
        self.assertEqual(unique_depth(2.0, 2.5), 1)
        self.assertEqual(unique_depth(4.0, 2.5), 5)
        self.assertEqual(unique_depth(9.0, 2.5), 15)

    def test_quest_round_trip(self) -> None:
        log = QuestLog([Quest('fetch', 'Thing', 3, 100, True, 'Bob', True)],
                       [Quest('slay', 'Foe', 2, 200)], 4)
        self.assertEqual(QuestLog.from_dict(log.to_dict()), log)

    def test_unknown_kind_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Quest.from_dict({'kind': 'escort', 'target': 'x', 'depth': 1, 'reward_gold': 1})

    def test_config_rejects_duplicate_items(self) -> None:
        with self.assertRaises(ValueError):
            parse_quest_config({'fetch': {'items': [{'name': 'A'}, {'name': 'A'}]}})


class TestOffers(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(23, 80, _stdscr(), start_in_town=True)

    def test_offers_are_distinct_and_valid(self) -> None:
        rng = random.Random(5)
        for depth in (0, 3, 8, 15):
            self.game.max_depth = depth
            offers = generate_offers(self.game, rng)
            self.assertEqual(len(offers), QUEST_CONFIG.offers)
            self.assertEqual(len({q.target for q in offers}), len(offers))
            for q in offers:
                self.assertGreaterEqual(q.depth, 1)
                self.assertLess(q.depth, self.game.final_depth)
                self.assertGreater(q.reward_gold, 0)

    def test_slay_offers_skip_slain_bosses_and_active(self) -> None:
        self.game.max_depth = 20
        uniques = [m.name for m in all_monsters if m.unique and not m.final_boss]
        self.game.slain_uniques = set(uniques[1:])
        self.game.town.quests.active = [Quest('slay', uniques[0], 1, 1)]
        for seed in range(20):
            for q in generate_offers(self.game, random.Random(seed)):
                self.assertEqual(q.kind, 'fetch')

    def test_accept_limit_and_abandon(self) -> None:
        log = self.game.town.quests
        log.offers = [Quest('fetch', f'Item {i}', 1, 10) for i in range(3)]
        for _ in range(QUEST_CONFIG.max_active):
            accept(self.game, 0)
        self.assertEqual(len(log.active), QUEST_CONFIG.max_active)
        message = accept(self.game, 0)
        self.assertIn('at most', message)
        self.assertEqual(len(log.active), QUEST_CONFIG.max_active)
        abandon(self.game, 0)
        self.assertEqual(len(log.active), QUEST_CONFIG.max_active - 1)

    def test_offers_refresh_on_return_to_town(self) -> None:
        self.game.town.quests.offers = []
        self.game.enter_dungeon()
        self.game.return_to_town()
        self.assertTrue(self.game.town.quests.offers)


class TestCompletion(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(23, 80, _stdscr(), start_in_town=True)
        self.log = self.game.town.quests

    def test_slay_completes_when_unique_dies(self) -> None:
        quest = Quest('slay', _first_unique(), 1, 150)
        self.log.active = [quest]
        self.assertFalse(is_complete(self.game, quest))
        self.game.slain_uniques.add(quest.target)
        self.assertTrue(is_complete(self.game, quest))

    def test_fetch_completes_when_carried(self) -> None:
        quest = Quest('fetch', "Pell's Lost Toolkit", 2, 90)
        self.assertFalse(is_complete(self.game, quest))
        self.game.player.add_item(make_quest_item("Some Other Thing"))
        self.assertFalse(is_complete(self.game, quest))
        self.game.player.add_item(make_quest_item(quest.target))
        self.assertTrue(is_complete(self.game, quest))

    def test_claim_pays_and_takes_the_item(self) -> None:
        fetch = Quest('fetch', "Pell's Lost Toolkit", 2, 90, reward_item=True)
        slay = Quest('slay', _first_unique(), 1, 150)
        self.log.active = [fetch, slay]
        self.game.player.add_item(make_quest_item(fetch.target))
        money = self.game.player.money
        messages = claim_completed(self.game, random.Random(0))
        self.assertEqual(len(messages), 1)
        self.assertEqual(self.game.player.money, money + 90)
        self.assertEqual(self.log.active, [slay])
        self.assertEqual(self.log.completed, 1)
        self.assertFalse(any(quests.is_quest_item(i) for i in self.game.player.inventory))
        rewards = [i for i in self.game.player.inventory if isinstance(i, Equipment) and i.enchantment > 0]
        self.assertTrue(rewards)
        self.assertTrue(all(i.enchant_known and not i.cursed for i in rewards))

    def test_bumping_the_board_claims_and_opens(self) -> None:
        quest = Quest('slay', _first_unique(), 1, 150)
        self.log.active = [quest]
        self.game.slain_uniques.add(quest.target)
        x, y = next((x, y) for y, row in enumerate(self.game.map) for x, ch in enumerate(row) if ch == BOARD_TILE)
        self.game.town.npcs = []
        self.game.player.x, self.game.player.y = x - 1, y
        money = self.game.player.money
        self.game.player_move_or_attack(1, 0)
        self.assertEqual(self.game.town_menu, TownMenu('board'))
        self.assertEqual(self.game.player.money, money + 150)
        self.assertEqual(self.log.active, [])

    def test_board_keys(self) -> None:
        self.log.offers = [Quest('fetch', 'A Thing', 1, 10)]
        self.game.town_menu = TownMenu('board')
        self.game.handle_input(ord('a'))
        self.assertEqual([q.target for q in self.log.active], ['A Thing'])
        self.game.handle_input(ord('A'))
        self.assertEqual(self.log.active, [])
        self.game.handle_input(27)
        self.assertIsNone(self.game.town_menu)


class TestDungeonHooks(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(23, 80, _stdscr(), start_in_town=True)
        self.log = self.game.town.quests

    def test_fetch_item_placed_on_its_depth(self) -> None:
        quest = Quest('fetch', "Pell's Lost Toolkit", 1, 50)
        self.log.active = [quest]
        self.game.enter_dungeon()
        self.assertTrue(quest.placed)
        self.assertTrue(any(i.name == quest.target for i in self.game.items))

    def test_fetch_item_goes_into_a_cached_level(self) -> None:
        self.game.enter_dungeon()
        self.game._travel_to(2, 'down')  # pyright: ignore[reportPrivateUsage]
        self.game.return_to_town()
        self.log.offers = [Quest('fetch', "Pell's Lost Toolkit", 1, 50)]
        accept(self.game, 0)
        quest = self.log.active[0]
        self.assertTrue(quest.placed)
        cached = self.game.level_cache[(self.game.world.primary_dungeon, 1)]
        self.assertTrue(any(i.name == quest.target for i in cached.items))

    def test_millhaven_fetch_item_stays_in_the_primary_dungeon(self) -> None:
        quest = Quest('fetch', "Pell's Lost Toolkit", 1, 50)
        self.game.enter_dungeon()
        self.log.active = [quest]
        self.game.dungeon_id = 'another_dungeon'
        on_new_level(self.game)
        self.assertFalse(quest.placed)
        self.assertFalse(any(item.name == quest.target for item in self.game.items))

    def test_hunted_unique_appears_at_its_depth(self) -> None:
        name = _first_unique()
        self.log.active = [Quest('slay', name, 1, 100)]
        self.game.enter_dungeon()
        self.assertEqual(sum(e.name == name for e in self.game.enemies), 1)
        # Not again while it lives on a cached level.
        self.game._travel_to(2, 'down')  # pyright: ignore[reportPrivateUsage]
        self.assertFalse(any(e.name == name for e in self.game.enemies))

    def test_on_new_level_skips_slain(self) -> None:
        name = _first_unique()
        self.log.active = [Quest('slay', name, 1, 100)]
        self.game.slain_uniques.add(name)
        self.game.enter_dungeon()
        self.game.enemies = [e for e in self.game.enemies if e.name != name]
        on_new_level(self.game)
        self.assertFalse(any(e.name == name for e in self.game.enemies))


if __name__ == '__main__':
    unittest.main()

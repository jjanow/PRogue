"""Tests for classes/shop.py: prices, stock, transactions, and the shops in the game."""
from __future__ import annotations

import dataclasses
import json
import random
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes import shop as shop_mod
from classes.entity import Entity
from classes.game import Game
from classes.identification import Identification
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, all_ammo, create_ammo, forge_equipment, create_artifact, all_artifacts
from classes.save_manager import SHOPS_SAVE_VERSION, SAVE_VERSION, SaveManager, migrate_shops
from classes.shop import (
    BOOKSHOP_ID,
    SHOP_CONFIG,
    SHOPKEEPER_TILE,
    Pricing,
    Shop,
    StockEntry,
    buy,
    buy_price,
    buy_service,
    appearance_factor,
    charisma_factor,
    price_factor,
    clone_item,
    generate_stock,
    item_value,
    load_shop_config,
    make_shop,
    sell,
    sell_offer,
    sell_price,
    shopkeeper_spot,
    stock_value_cap,
)

PRICING = Pricing()


def _potion(name: str = 'Health Potion') -> Item:
    return clone_item(next(c for c in all_consumables if c.name == name))


def _player(money: int = 0) -> Entity:
    player = Entity(1, 1, '@', 'Buyer', 100, 0, 0)
    player.money = money
    player.identification = Identification.generate(seed=1)
    return player


def _plain_equipment() -> Equipment:
    return forge_equipment(all_equipment[0], rng=random.Random(1), enchant=False)


class TestPrices(unittest.TestCase):
    def test_average_charisma_pays_list_price(self) -> None:
        self.assertEqual(charisma_factor(10, PRICING), 1.0)
        self.assertEqual(buy_price(100, 10, pricing=PRICING), 100)

    def test_charisma_lowers_and_raises_buy_prices(self) -> None:
        self.assertLess(buy_price(100, 16, pricing=PRICING), 100)
        self.assertGreater(buy_price(100, 4, pricing=PRICING), 100)
        self.assertEqual(buy_price(100, 15, pricing=PRICING), 85)

    def test_charisma_factor_is_clamped(self) -> None:
        self.assertEqual(charisma_factor(100, PRICING), PRICING.min_charisma_factor)
        self.assertEqual(charisma_factor(-100, PRICING), PRICING.max_charisma_factor)

    def test_markup_and_minimum_price(self) -> None:
        self.assertEqual(buy_price(100, 10, markup=1.5, pricing=PRICING), 150)
        self.assertEqual(buy_price(0, 10, pricing=PRICING), 1)

    def test_identified_sells_at_full_rate(self) -> None:
        self.assertEqual(sell_price(100, 10, identified=True, pricing=PRICING), 50)

    def test_unidentified_sells_at_a_discount(self) -> None:
        self.assertEqual(sell_price(100, 10, identified=False, pricing=PRICING), 25)

    def test_charisma_raises_sell_price(self) -> None:
        self.assertGreater(sell_price(100, 18, True, PRICING), sell_price(100, 10, True, PRICING))
        self.assertLess(sell_price(100, 3, True, PRICING), sell_price(100, 10, True, PRICING))

    def test_selling_never_beats_buying(self) -> None:
        for charisma in range(-5, 40):
            for value in (0, 1, 2, 7, 50, 333, 1000):
                self.assertLess(
                    sell_price(value, charisma, True, PRICING),
                    max(1, buy_price(value, charisma, pricing=PRICING)),
                    (charisma, value),
                )

    def test_appearance_gives_a_small_discount(self) -> None:
        self.assertEqual(appearance_factor(10, PRICING), 1.0)
        self.assertEqual(buy_price(100, 10, pricing=PRICING, appearance=15), 95)
        self.assertEqual(buy_price(100, 10, pricing=PRICING, appearance=5), 105)
        self.assertEqual(appearance_factor(100, PRICING), PRICING.min_appearance_factor)
        self.assertEqual(appearance_factor(-100, PRICING), PRICING.max_appearance_factor)
        self.assertAlmostEqual(price_factor(15, 15, PRICING), 0.85 * 0.95)
        self.assertEqual(price_factor(12, None, PRICING), charisma_factor(12, PRICING))

    def test_appearance_raises_sell_price_but_never_past_buying(self) -> None:
        self.assertGreater(sell_price(100, 10, True, PRICING, appearance=20),
                           sell_price(100, 10, True, PRICING))
        for charisma in (-5, 10, 40):
            for appearance in (-20, 3, 10, 18, 60):
                for value in (0, 1, 2, 7, 50, 333, 1000):
                    self.assertLess(
                        sell_price(value, charisma, True, PRICING, appearance),
                        max(1, buy_price(value, charisma, pricing=PRICING, appearance=appearance)),
                        (charisma, appearance, value),
                    )

    def test_worthless_goods_sell_for_nothing(self) -> None:
        self.assertEqual(sell_price(0, 18, True, PRICING), 0)

    def test_item_value_counts_known_enchantment(self) -> None:
        eq = _plain_equipment()
        base = item_value(eq)
        eq.enchantment = 2
        self.assertAlmostEqual(item_value(eq), base * 1.5)
        eq.enchant_known = False
        self.assertAlmostEqual(item_value(eq), base)
        self.assertAlmostEqual(item_value(_potion(), 3), 150)


class TestStock(unittest.TestCase):
    def test_value_cap_grows_with_depth(self) -> None:
        self.assertLess(stock_value_cap(1), stock_value_cap(10))
        self.assertEqual(stock_value_cap(0), SHOP_CONFIG.value_cap_base)

    def test_stock_respects_depth_cap(self) -> None:
        for kind_id in ('armorer', 'weaponsmith', 'alchemist', 'magic_shop', 'general_store'):
            kind = SHOP_CONFIG.kinds[kind_id]
            for seed in range(5):
                stock = generate_stock(kind, 1, random.Random(seed))
                _lo, hi = kind.stock_size
                self.assertTrue(stock)
                self.assertLessEqual(len(stock), hi)
                cap = stock_value_cap(1)
                for entry in stock:
                    self.assertLessEqual(entry.item.gold_value, cap, entry.item.name)

    def test_deeper_shops_carry_better_equipment(self) -> None:
        kind = SHOP_CONFIG.kinds['weaponsmith']

        def best(depth: int) -> float:
            values = [
                e.item.gold_value
                for seed in range(20)
                for e in generate_stock(kind, depth, random.Random(seed))
                if isinstance(e.item, Equipment)
            ]
            return max(values)

        self.assertGreater(best(15), best(1))

    def test_shop_equipment_is_plain_and_known(self) -> None:
        stock = generate_stock(SHOP_CONFIG.kinds['armorer'], 5, random.Random(3))
        for entry in stock:
            assert isinstance(entry.item, Equipment)
            self.assertEqual(entry.item.enchantment, 0)
            self.assertFalse(entry.item.cursed)
            self.assertTrue(entry.item.enchant_known and entry.item.curse_known)

    def test_plain_goods_stack(self) -> None:
        stock: list[StockEntry] = []
        shop_mod.add_to_stock(stock, _potion(), 2)
        shop_mod.add_to_stock(stock, _potion(), 1)
        self.assertEqual(len(stock), 1)
        self.assertEqual(stock[0].count, 3)
        shop_mod.add_to_stock(stock, _plain_equipment())
        shop_mod.add_to_stock(stock, _plain_equipment())
        self.assertEqual(len(stock), 3)

    def test_temple_has_services_and_no_stock(self) -> None:
        temple = SHOP_CONFIG.kinds['temple']
        self.assertTrue(temple.is_temple)
        self.assertEqual({s.effect for s in temple.services}, {'heal', 'cure_poison', 'remove_curse'})
        self.assertEqual(generate_stock(temple, 5), [])

    def test_restock_replaces_stock(self) -> None:
        shop = make_shop('alchemist', 1, 1, 1, rng=random.Random(1))
        shop.stock = []
        shop.restock(4, random.Random(2))
        self.assertTrue(shop.stock)
        self.assertEqual(shop.depth, 4)

    def test_shop_round_trips_through_dict(self) -> None:
        shop = make_shop('weaponsmith', 7, 8, 6, markup=1.5, rng=random.Random(4))
        copy = Shop.from_dict(json.loads(json.dumps(shop.to_dict())))
        self.assertEqual((copy.kind_id, copy.x, copy.y, copy.depth, copy.markup),
                         ('weaponsmith', 7, 8, 6, 1.5))
        self.assertEqual([(e.item.to_dict(), e.count) for e in copy.stock],
                         [(e.item.to_dict(), e.count) for e in shop.stock])


class TestConfig(unittest.TestCase):
    def _write(self, tmp: Path, data: dict[str, Any]) -> Path:
        path = tmp / 'shops.json'
        path.write_text(json.dumps(data))
        return path

    def test_every_town_shop_kind_is_defined(self) -> None:
        for kind_id in ('general_store', 'armorer', 'weaponsmith', 'alchemist', 'magic_shop', 'temple', BOOKSHOP_ID):
            self.assertIn(kind_id, SHOP_CONFIG.kinds)
        self.assertTrue(all(k in SHOP_CONFIG.kinds for k in SHOP_CONFIG.dungeon_kinds))

    def test_magic_shop_sells_spellbooks(self) -> None:
        rule = SHOP_CONFIG.kinds['magic_shop'].stock[0]
        self.assertIn('book', rule.material_types)

    def test_unknown_stock_kind_raises(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), {'shops': [{'id': 'x', 'name': 'X', 'stock': [{'kind': 'nope'}]}]})
            with self.assertRaises(ValueError):
                load_shop_config(path)

    def test_unknown_service_effect_raises(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), {'shops': [{'id': 'x', 'name': 'X', 'services': [
                {'id': 's', 'name': 'S', 'effect': 'resurrect', 'price': 5}]}]})
            with self.assertRaises(ValueError):
                load_shop_config(path)

    def test_unknown_dungeon_kind_raises(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), {'shops': [], 'dungeon_shop': {'kinds': ['ghost']}})
            with self.assertRaises(ValueError):
                load_shop_config(path)


class TestTransactions(unittest.TestCase):
    def setUp(self) -> None:
        self.shop = Shop('alchemist', 0, 0)
        self.shop.stock = [StockEntry(_potion(), 2)]
        self.player = _player(money=500)

    def test_buying_deducts_gold_and_adds_item(self) -> None:
        price = self.shop.price_of(self.shop.stock[0], self.player.charisma)
        message = buy(self.shop, 0, self.player)
        self.assertIn("You buy", message)
        self.assertEqual(self.player.money, 500 - price)
        self.assertEqual(self.player.inventory[_potion()], 1)
        self.assertEqual(self.shop.stock[0].count, 1)
        buy(self.shop, 0, self.player)
        self.assertEqual(self.shop.stock, [])

    def test_buying_uses_charisma(self) -> None:
        self.player.charisma = 18
        buy(self.shop, 0, self.player)
        self.assertEqual(self.player.money, 500 - buy_price(50, 18))

    def test_buying_uses_appearance(self) -> None:
        self.player.appearance = 15
        self.assertEqual(self.shop.price_of(self.shop.stock[0], 10, 15), buy_price(50, 10, appearance=15))
        buy(self.shop, 0, self.player)
        self.assertEqual(self.player.money, 500 - buy_price(50, 10, appearance=15))
        self.assertLess(buy_price(50, 10, appearance=15), buy_price(50, 10))

    def test_cannot_buy_without_gold(self) -> None:
        self.player.money = 10
        message = buy(self.shop, 0, self.player)
        self.assertIn("can't afford", message)
        self.assertEqual(self.player.money, 10)
        self.assertEqual(self.shop.stock[0].count, 2)
        self.assertEqual(len(self.player.inventory), 0)

    def test_bad_index(self) -> None:
        self.assertIn("nothing", buy(self.shop, 5, self.player))

    def test_buying_equipment_hands_over_that_piece(self) -> None:
        eq = _plain_equipment()
        self.shop.stock = [StockEntry(eq)]
        buy(self.shop, 0, self.player)
        self.assertIn(eq, self.player.inventory)
        self.assertEqual(self.shop.stock, [])

    def test_ammo_sells_in_bundles(self) -> None:
        arrow = next(a for a in all_ammo if a.name == 'Arrow')
        self.shop.stock = [StockEntry(create_ammo(arrow), 25)]
        buy(self.shop, 0, self.player)
        self.assertEqual(self.player.inventory[create_ammo(arrow)], SHOP_CONFIG.ammo_bundle)
        self.assertEqual(self.shop.stock[0].count, 25 - SHOP_CONFIG.ammo_bundle)

    def test_selling_identified_item_pays_full_rate(self) -> None:
        potion = _potion()
        assert self.player.identification is not None
        self.player.identification.identify(potion)
        self.player.add_item(potion)
        message = sell(self.shop, potion, self.player)
        self.assertIn("You sell", message)
        self.assertEqual(self.player.money, 500 + sell_price(50, 10, True))
        self.assertNotIn(potion, self.player.inventory)
        self.assertEqual(self.shop.stock[0].count, 3)

    def test_selling_unidentified_item_pays_less(self) -> None:
        potion = _potion()
        self.player.add_item(potion)
        unknown = sell_offer(potion, 1, self.player)
        assert self.player.identification is not None
        self.player.identification.identify(potion)
        known = sell_offer(potion, 1, self.player)
        self.assertLess(unknown, known)
        self.assertEqual(unknown, sell_price(50, 10, False))

    def test_unknown_enchantment_counts_as_unidentified(self) -> None:
        armour = next(e for e in all_equipment if e.slot == 'armor')  # no kind to identify
        eq = forge_equipment(armour, rng=random.Random(2))
        self.assertFalse(eq.enchant_known)
        self.player.add_item(eq)
        low = sell_offer(eq, 1, self.player)
        eq.enchantment = 0
        eq.enchant_known = eq.curse_known = True
        self.assertLess(low, sell_offer(eq, 1, self.player))

    def test_selling_one_of_a_stack(self) -> None:
        potion = _potion()
        self.player.add_item(potion, 3)
        sell(self.shop, potion, self.player)
        self.assertEqual(self.player.inventory[potion], 2)

    def test_selling_ammo_sells_the_stack(self) -> None:
        arrow = create_ammo(next(a for a in all_ammo if a.name == 'Arrow'))
        self.player.add_item(arrow, 12)
        sell(self.shop, arrow, self.player)
        self.assertNotIn(arrow, self.player.inventory)
        self.assertTrue(any(e.item.name == 'Arrow' and e.count == 12 for e in self.shop.stock))

    def test_artifacts_cannot_be_sold(self) -> None:
        if not all_artifacts:
            self.skipTest("no artifacts defined")
        artifact = create_artifact(all_artifacts[0].name)
        assert artifact is not None
        self.player.add_item(artifact)
        message = sell(self.shop, artifact, self.player)
        self.assertIn("won't take", message)
        self.assertIn(artifact, self.player.inventory)
        self.assertEqual(self.player.money, 500)

    def test_temple_does_not_buy_goods(self) -> None:
        temple = Shop('temple', 0, 0)
        potion = _potion()
        self.player.add_item(potion)
        self.assertIn("does not buy", sell(temple, potion, self.player))
        self.assertIn(potion, self.player.inventory)

    def test_cannot_sell_what_you_lack(self) -> None:
        self.assertIn("don't have", sell(self.shop, _potion(), self.player))


class TestTempleServices(unittest.TestCase):
    def setUp(self) -> None:
        self.temple = Shop('temple', 0, 0)
        self.player = _player(money=500)
        self.services = {s.effect: i for i, s in enumerate(self.temple.kind.services)}

    def _price(self, effect: str) -> int:
        return self.temple.service_price(self.temple.kind.services[self.services[effect]], 10)

    def test_healing(self) -> None:
        self.player.health = 10
        buy_service(self.temple, self.services['heal'], self.player)
        self.assertEqual(self.player.health, self.player.max_health)
        self.assertEqual(self.player.money, 500 - self._price('heal'))

    def test_no_charge_when_healthy(self) -> None:
        self.assertIn("not hurt", buy_service(self.temple, self.services['heal'], self.player))
        self.assertEqual(self.player.money, 500)

    def test_cure_poison(self) -> None:
        self.assertIn("not poisoned", buy_service(self.temple, self.services['cure_poison'], self.player))
        self.player.apply_poison(2, 10)
        buy_service(self.temple, self.services['cure_poison'], self.player)
        self.assertFalse(self.player.status_comp.poisoned)
        self.assertEqual(self.player.money, 500 - self._price('cure_poison'))

    def test_remove_curse(self) -> None:
        eq = _plain_equipment()
        self.player.equip_item(eq)
        eq.cursed = True
        eq.curse_known = False
        buy_service(self.temple, self.services['remove_curse'], self.player)
        self.assertFalse(eq.cursed)
        self.assertEqual(self.player.money, 500 - self._price('remove_curse'))

    def test_remove_curse_free_when_nothing_cursed(self) -> None:
        eq = _plain_equipment()
        self.player.equip_item(eq)
        eq.curse_known = False
        self.assertIn("no curse", buy_service(self.temple, self.services['remove_curse'], self.player))
        self.assertTrue(eq.curse_known)
        self.assertEqual(self.player.money, 500)

    def test_cannot_afford_service(self) -> None:
        self.player.health = 10
        self.player.money = 1
        self.assertIn("can't afford", buy_service(self.temple, self.services['heal'], self.player))
        self.assertEqual(self.player.health, 10)

    def test_bad_service_index(self) -> None:
        self.assertIn("no such", buy_service(self.temple, 9, self.player))


class TestShopkeeperSpot(unittest.TestCase):
    def test_spot_is_surrounded_by_floor(self) -> None:
        grid = [['#'] * 12 for _ in range(10)]
        for y in range(2, 7):
            for x in range(2, 9):
                grid[y][x] = '.'
        spot = shopkeeper_spot((2, 2, 7, 5), grid)
        self.assertEqual(spot, (5, 4))

    def test_no_spot_in_a_tiny_room(self) -> None:
        grid = [['.'] * 3 for _ in range(2)]
        self.assertIsNone(shopkeeper_spot((0, 0, 3, 2), grid))


# ----------------------------------------------------------------------
# Shops in the game
# ----------------------------------------------------------------------

@pytest.fixture
def town_game(mock_stdscr: MagicMock) -> Game:
    return Game(23, 80, mock_stdscr, start_in_town=True)


def _town_shop(game: Game, kind_id: str) -> Shop:
    return next(s for s in game.shops.values() if s.kind_id == kind_id)


def test_town_has_every_shop_on_a_keeper_tile(town_game: Game) -> None:
    kinds = {s.kind_id for s in town_game.shops.values()}
    assert kinds == {'general_store', 'armorer', 'weaponsmith', 'alchemist', 'magic_shop', 'temple', BOOKSHOP_ID}
    for (x, y), shop in town_game.shops.items():
        assert town_game.map[y][x] == SHOPKEEPER_TILE
        assert (shop.x, shop.y) == (x, y)
        assert not town_game.is_valid_move(x, y)
        assert any(town_game.is_valid_move(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))


def test_town_stock_uses_max_depth(town_game: Game) -> None:
    assert all(s.depth == 1 for s in town_game.shops.values())
    town_game.max_depth = 7
    town_game.enter_dungeon()
    town_game.return_to_town()
    assert all(s.depth == 7 for s in town_game.shops.values())


def test_town_restocks_on_return(town_game: Game) -> None:
    alchemist = _town_shop(town_game, 'alchemist')
    alchemist.stock = []
    town_game.enter_dungeon()
    assert all(s.kind_id != 'temple' for s in town_game.shops.values())
    town_game.return_to_town()
    assert _town_shop(town_game, 'alchemist').stock


def test_walking_into_a_shopkeeper_opens_the_shop(town_game: Game) -> None:
    shop = _town_shop(town_game, 'general_store')
    town_game.player.x, town_game.player.y = shop.x, shop.y + 1
    turn = town_game.turn_count
    town_game.player_move_or_attack(0, -1)
    assert town_game.shop_mode and town_game.active_shop is shop
    assert (town_game.player.x, town_game.player.y) == (shop.x, shop.y + 1)
    assert town_game.turn_count == turn


def test_shop_input_buy_sell_and_leave(town_game: Game) -> None:
    shop = _town_shop(town_game, 'alchemist')
    shop.stock = [StockEntry(_potion(), 1)]
    town_game.player.money = 1000
    town_game.open_shop(shop)
    town_game.handle_input(ord('a'))
    assert town_game.player.money < 1000
    assert shop.stock == []
    town_game.handle_input(9)  # Tab: sell
    assert town_game.shop_selling
    header, lines, _help = town_game.renderer.shop_screen_lines()
    assert 'Sell' in header and lines
    money = town_game.player.money
    town_game.handle_input(ord('a'))
    assert town_game.player.money > money
    town_game.handle_input(27)
    assert not town_game.shop_mode and town_game.active_shop is None


def test_shop_keys_do_not_leak_to_the_game(town_game: Game) -> None:
    town_game.open_shop(_town_shop(town_game, 'armorer'))
    town_game.handle_input(ord('i'))
    town_game.handle_input(ord('Q'))
    assert not town_game.inventory_mode and not town_game.quit and town_game.shop_mode


def test_temple_screen_lists_services(town_game: Game) -> None:
    town_game.open_shop(_town_shop(town_game, 'temple'))
    header, lines, _help = town_game.renderer.shop_screen_lines()
    assert 'Temple' in header and len(lines) == 3
    town_game.handle_input(9)
    assert not town_game.shop_selling


def test_shop_screen_pages(town_game: Game) -> None:
    shop = _town_shop(town_game, 'general_store')
    shop.stock = [StockEntry(_plain_equipment()) for _ in range(30)]
    town_game.open_shop(shop)
    _h, lines, _help = town_game.renderer.shop_screen_lines()
    assert len(lines) == town_game.screen_height - 4 == 20
    town_game.handle_input(ord('+'))
    _h, lines, _help = town_game.renderer.shop_screen_lines()
    assert len(lines) == 10 and town_game.shop_page == 1
    town_game.player.money = 10_000
    town_game.handle_input(ord('a'))
    assert len(shop.stock) == 29


def _force_dungeon_shops() -> Any:
    return patch('classes.game.SHOP_CONFIG', dataclasses.replace(SHOP_CONFIG, dungeon_chance=1.0))


def test_dungeon_shop_room_gets_a_keeper(minimal_game: Game) -> None:
    minimal_game.dungeon_level = 4
    with _force_dungeon_shops():
        minimal_game._spawn_shop((2, 2, 10, 5))  # pyright: ignore[reportPrivateUsage]
    assert len(minimal_game.shops) == 1
    (x, y), shop = next(iter(minimal_game.shops.items()))
    assert minimal_game.map[y][x] == SHOPKEEPER_TILE
    assert shop.depth == 4 and shop.markup == SHOP_CONFIG.dungeon_markup
    assert shop.kind_id in SHOP_CONFIG.dungeon_kinds


def test_missiles_stop_before_a_shopkeeper() -> None:
    from classes.targeting import project_path
    grid = [list('.....'), list('..$..'), list('.....')]
    assert project_path(grid, (0, 1), (4, 1)) == [(1, 1)]


def test_dungeon_shop_is_rare(minimal_game: Game) -> None:
    with patch('classes.game.SHOP_CONFIG', dataclasses.replace(SHOP_CONFIG, dungeon_chance=0.0)):
        minimal_game._spawn_shop((2, 2, 10, 5))  # pyright: ignore[reportPrivateUsage]
    assert minimal_game.shops == {}


def test_dungeon_shop_survives_leaving_the_level(minimal_game: Game) -> None:
    minimal_game.dungeon_level = 3
    with _force_dungeon_shops():
        minimal_game._spawn_shop((2, 2, 10, 5))  # pyright: ignore[reportPrivateUsage]
    shop = next(iter(minimal_game.shops.values()))
    minimal_game._cache_current_level()  # pyright: ignore[reportPrivateUsage]
    minimal_game.shops = {}
    assert minimal_game._restore_cached_level('down')  # pyright: ignore[reportPrivateUsage]
    assert minimal_game.shops == {(shop.x, shop.y): shop}


def test_new_dungeon_level_has_no_stale_shops(town_game: Game) -> None:
    town_game.enter_dungeon()
    assert all(town_game.map[y][x] == SHOPKEEPER_TILE for (x, y) in town_game.shops)
    assert all(s.markup == SHOP_CONFIG.dungeon_markup for s in town_game.shops.values())


# ----------------------------------------------------------------------
# Saving
# ----------------------------------------------------------------------

def test_save_version_includes_shops() -> None:
    assert SHOPS_SAVE_VERSION == '2.5'
    assert tuple(map(int, SAVE_VERSION.split('.'))) >= (2, 5)


def test_town_shops_round_trip(town_game: Game, tmp_path: Path, mock_stdscr: MagicMock) -> None:
    sm = SaveManager(str(tmp_path))
    alchemist = _town_shop(town_game, 'alchemist')
    alchemist.stock = [StockEntry(_potion(), 4), StockEntry(_plain_equipment())]
    sm.save_game(town_game, 1)
    loaded = Game.create_minimal(23, 80, mock_stdscr)
    sm.load_game(loaded, 1)
    assert {pos: s.to_dict() for pos, s in loaded.shops.items()} == \
        {pos: s.to_dict() for pos, s in town_game.shops.items()}


def test_cached_dungeon_shop_round_trips(minimal_game: Game, tmp_path: Path, mock_stdscr: MagicMock) -> None:
    minimal_game.dungeon_level = 2
    with _force_dungeon_shops():
        minimal_game._spawn_shop((2, 2, 10, 5))  # pyright: ignore[reportPrivateUsage]
    shop = next(iter(minimal_game.shops.values()))
    minimal_game._cache_current_level()  # pyright: ignore[reportPrivateUsage]
    minimal_game.shops = {}
    sm = SaveManager(str(tmp_path))
    sm.save_game(minimal_game, 1)
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    sm.load_game(loaded, 1)
    assert loaded.shops == {}
    assert [s.to_dict() for s in loaded.level_cache[(loaded.dungeon_id, 2)].shops] == [shop.to_dict()]


def test_migrate_shops_marks_old_saves() -> None:
    data: dict[str, Any] = {'version': '2.4'}
    migrate_shops(data)
    assert data['shops'] is None
    current: dict[str, Any] = {'version': '2.5', 'shops': []}
    migrate_shops(current)
    assert current['shops'] == []


def test_old_town_save_gets_shopkeepers(town_game: Game, tmp_path: Path, mock_stdscr: MagicMock) -> None:
    sm = SaveManager(str(tmp_path))
    sm.save_game(town_game, 1)
    path = tmp_path / 'save_1.json'
    data = json.loads(path.read_text())
    data['version'] = '2.4'
    del data['shops']
    data['game_state']['map'] = data['game_state']['map'].replace(SHOPKEEPER_TILE, '.')
    path.write_text(json.dumps(data))
    loaded = Game.create_minimal(23, 80, mock_stdscr)
    sm.load_game(loaded, 1)
    assert len(loaded.shops) == 7
    for x, y in loaded.shops:
        assert loaded.map[y][x] == SHOPKEEPER_TILE


def test_old_dungeon_save_loads_without_shops(minimal_game: Game, tmp_path: Path, mock_stdscr: MagicMock) -> None:
    minimal_game.dungeon_level = 2
    minimal_game._cache_current_level()  # pyright: ignore[reportPrivateUsage]
    minimal_game.dungeon_level = 3
    sm = SaveManager(str(tmp_path))
    sm.save_game(minimal_game, 1)
    path = tmp_path / 'save_1.json'
    data = json.loads(path.read_text())
    data['version'] = '2.4'
    del data['shops']
    for entry in data['level_cache']:
        del entry['shops']
    path.write_text(json.dumps(data))
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    sm.load_game(loaded, 1)
    assert loaded.shops == {}
    assert loaded.level_cache[(loaded.dungeon_id, 2)].shops == []

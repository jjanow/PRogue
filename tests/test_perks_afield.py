"""What the perks of Perception, Bartering, Item Lore, Tracking and Survival say they do, in numbers."""
# pyright: reportPrivateUsage=false
from __future__ import annotations

from dataclasses import replace
from unittest.mock import patch

import pytest

from classes import effects, perks, rng, skill_system, training
from classes.borg import Borg
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, forge_equipment
from classes.perks import PERKS
from classes.shop import SHOP_CONFIG, Shop, StockEntry, buy, buy_service, item_value, make_shop, sell, sell_offer
from classes.systems.ai_system import AISystem
from classes.traps import Trap, passive_detect
from tests.perk_field import creature, ring, supply
from tests.test_perks import game, give, texts  # pyright: ignore[reportUnusedImport]  # noqa: F401


def set_skill(g: Game, name: str, value: int) -> None:
    g.player.skills.values[name] = value


def counter(*goods: Item) -> Shop:
    return Shop('alchemist', 1, 1, stock=[StockEntry(i, 50) for i in goods])


# ----------------------------------------------------------------------
# Perception
# ----------------------------------------------------------------------

def test_sharp_ears_hear_everything_and_give_a_guard(game: Game) -> None:
    give(game, 'sharp_ears')
    p = game.player
    set_skill(game, 'Perception', 250)
    defense = p.defense
    with patch('classes.rng.random', return_value=0.999):
        game._hear_arrival(creature(game, 'Wolf', 30, 5))
    perks.settle(game)
    assert 'You hear a Wolf to the east' in texts(game) and p.defense == defense + 3
    assert p.status_comp.turns('on_guard') == 30 and perks.damage_taken(p, 100, perks.Moment('spell')) == 90


@pytest.mark.parametrize('distance, found', [(8, True), (9, False)])
def test_trap_wise_eyes_reach_eight_tiles(game: Game, distance: int, found: bool) -> None:
    game.traps = [Trap(5 + distance, 5, 'dart')]
    with patch('classes.rng.random', return_value=0.0):
        assert passive_detect(game) == []
        give(game, 'trap_wise')
        assert bool(passive_detect(game)) == found


def test_foresight_halves_only_the_first_blow(game: Game) -> None:
    give(game, 'foresight')
    foe, p = creature(game, 'Wolf'), game.player
    losses: list[float] = []
    with patch('classes.rng.random', return_value=0.0), patch('classes.rng.randint', return_value=0):
        for turns in (0, 0, 10):
            for _ in range(turns):
                effects.tick_timed(p, [], True)
            before = p.health
            AISystem().run_action(foe, game)  # type: ignore[arg-type]
            perks.settle(game)
            losses.append(before - p.health)
    assert losses[0] == losses[2] and abs(losses[0] - losses[1] / 2) <= 0.5


# ----------------------------------------------------------------------
# Bartering
# ----------------------------------------------------------------------

def test_a_haggler_pays_less_for_everything(game: Game) -> None:
    p = game.player
    p.money, p.charisma, p.appearance = 10_000, 10, 10
    set_skill(game, 'Bartering', 1000)
    set_skill(game, 'Swords', 0)
    potion = supply('Major Health Potion')
    temple = make_shop('temple', 1, 1, 1)

    def prices() -> list[int]:
        paid: list[int] = []
        p.health = 1
        for deal in (lambda: buy(counter(potion), 0, p), lambda: buy_service(temple, 0, p),
                     lambda: training.train(p, 'Swords')):
            before = p.money
            deal()
            paid.append(before - p.money)
        set_skill(game, 'Swords', 0)
        return paid
    before = prices()
    give(game, 'haggler')
    for old, new in zip(before, prices(), strict=True):
        assert abs(new - old * 0.9) <= 1.1


def test_a_good_salesman_gets_more_most_of_all_for_the_unknown(game: Game) -> None:
    p = game.player
    p.charisma, p.appearance = 10, 10
    set_skill(game, 'Bartering', 250)
    piece = ring()
    piece.gold_value = 1000
    piece.affixes = ()
    game.identification.identify_fully(piece)

    def offers() -> list[int]:
        found: list[int] = []
        for piece.enchant_known in (True, False):
            found.append(sell_offer(piece, 1, p))
        return found
    before, unknown = offers()
    assert unknown == before // 2
    assert perks.choose(p, 'good_salesman')
    assert all(abs(offer - before * share) <= 1 for offer, share in zip(offers(), (1.1, 0.825), strict=True))


BARTERING = [perk.id for perk in PERKS.values() if perk.skill == 'Bartering']


@pytest.mark.parametrize('charisma', [3, 10, 15, 17, 18, 20, 30])
@pytest.mark.parametrize('skill', [250, 700, 1000])
def test_no_goods_can_be_sold_for_what_they_cost(game: Game, charisma: int, skill: int) -> None:
    """Bought with a drink of Charisma and sold without one, or the other way round, with every perk at once."""
    p = game.player
    p.charisma, p.appearance, p.perks.chosen = charisma, 30, list(BARTERING)
    set_skill(game, 'Bartering', skill)
    drink = max(float(c.value or 0) for c in all_consumables if c.effect_type == 'boost_charisma')
    goods: list[Item] = [supply(c.name) for c in all_consumables]
    goods += [forge_equipment(t, depth=5, enchant=False) for t in all_equipment]
    paid, offered = [0] * len(goods), [0] * len(goods)
    for boosted in (True, False):
        if boosted:
            effects.apply(p, effects.boost_id('charisma'), 20, drink)
        else:
            effects.remove(p, effects.boost_id('charisma'))
        for i, item in enumerate(goods):
            price = Shop('alchemist', 1, 1).price_of(
                StockEntry(item), p.get_stat('charisma'), p.get_stat('appearance'), perks.bargain(p))
            paid[i] = min(paid[i] or price, price)
            for known in (True, False):
                game.identification.known.discard(item.name)
                if known:
                    game.identification.identify_fully(item)
                offered[i] = max(offered[i], sell_offer(item, 1, p))
    assert all(offer < cost for offer, cost in zip(offered, paid, strict=True))


def test_trading_back_and_forth_only_costs_money(game: Game) -> None:
    p = game.player
    p.charisma = p.appearance = 30
    p.money, p.perks.chosen = 5000, list(BARTERING)
    set_skill(game, 'Bartering', 1000)
    shop = make_shop('magic_shop', 1, 1, 10, customer=p)
    for _ in range(30):
        before = p.money
        item = shop.stock[0].item
        buy(shop, 0, p)
        sell(shop, next(i for i in p.inventory if i.name == item.name), p)
        assert p.money < before


def test_the_back_room_holds_four_more_and_dearer_goods(game: Game) -> None:
    def stock() -> list[StockEntry]:
        rng.seed(9)
        return [e for _ in range(30) for e in make_shop('armorer', 1, 1, 1, customer=game.player).stock]
    plain = stock()
    give(game, 'back_room')
    more = stock()
    cap = SHOP_CONFIG.value_cap_base + SHOP_CONFIG.value_cap_per_depth
    lo, hi = SHOP_CONFIG.kinds['armorer'].stock_size
    assert lo * 30 <= len(plain) <= hi * 30 and (lo + 4) * 30 <= len(more) <= (hi + 4) * 30
    assert max(item_value(e.item) for e in plain) <= cap < max(item_value(e.item) for e in more) <= cap * 1.5


def test_a_debt_has_a_limit_and_new_gold_pays_it(game: Game) -> None:
    p = game.player
    p.money, p.charisma, p.appearance = 0, 10, 10
    potion = supply('Health Potion')
    assert "can't afford" in buy(counter(potion), 0, p)
    give(game, 'on_the_slate')
    while "can't afford" not in buy(counter(potion), 0, p):
        pass
    assert -500 <= p.money < -450
    assert "can't afford" in training.train(p, 'Swords')
    debt = p.money
    game.gain_gold(600)
    assert p.money == debt + 600


def test_a_bribe_buys_a_fighter(game: Game) -> None:
    give(game, 'buy_off')
    p = game.player
    p.level, p.money = 10, 59
    foe, other = creature(game, 'Orc Warrior', 8, 5), creature(game, 'Wolf', 9, 5)
    assert not perks.use(game, PERKS['buy_off'], (8, 5)) and 'You need 60 gold' in texts(game)
    p.money = 100
    foe.abilities.resistances['mind'] = 1.0
    assert not perks.use(game, PERKS['buy_off'], (8, 5)) and "can't be bought" in texts(game) and p.money == 100
    foe.abilities.resistances.clear()
    assert perks.use(game, PERKS['buy_off'], (8, 5))
    assert p.money == 40 and foe.has_effect('charm')
    with patch('classes.rng.random', return_value=0.0):
        game.process_turn()
    assert other.health < 400 or foe.health < 400


def _after(g: Game, roll: float) -> object:
    """The state of the run's generator after a shop room was made on ``roll``."""
    rng.seed(4)
    with patch('classes.rng.random', return_value=roll):
        g._spawn_shop((1, 1, 38, 18))
    return rng.state_to_json()


def test_stolen_gold_comes_back_as_it_was(game: Game) -> None:
    give(game, 'spoils_of_war')
    p, thief = game.player, creature(game, 'Wolf')
    p.money, thief.gold_reward, thief.money = 0, 150, 50
    game.credit_kill(thief)
    assert p.money == 50 + 130


def test_the_well_connected_find_traders_at_town_prices(game: Game) -> None:
    def shops(roll: float) -> list[Shop]:
        game.shops = {}
        with patch('classes.rng.random', return_value=roll):
            game._spawn_shop((1, 1, 38, 18))
        return list(game.shops.values())
    chance = SHOP_CONFIG.dungeon_chance
    assert [s.markup for s in shops(chance - 0.01)] == [1.5] and shops(chance * 2 - 0.01) == []
    level = [(chance - 0.01, _after(game, chance - 0.01)), (chance + 0.01, _after(game, chance + 0.01))]
    game.player.perks.chosen = ['well_connected', 'back_room']
    assert [(roll, _after(game, roll)) for roll, _ in level] == level  # the rest of a seeded level stays as it was
    assert [s.markup for s in shops(chance * 2 - 0.01)] == [1.0] and shops(chance * 2 + 0.01) == []


def test_a_house_call_opens_a_shop_anywhere_and_the_borg_shops_there(game: Game) -> None:
    give(game, 'house_call')
    p, turn = game.player, game.turn_count
    assert perks.use(game, PERKS['house_call'])
    shop = game.active_shop
    assert shop is not None and (shop.kind_id, shop.markup, game.turn_count) == ('alchemist', 1.5, turn)
    assert game.renderer.shop_screen_lines()[1]
    game.handle_input(27)
    assert game.active_shop is None and p.perks.cooldowns == {'house_call': 800}
    p.perks.cooldowns.clear()
    p.money, p.health = 5000, 200
    p.inventory.clear()
    assert Borg(game, knows_all=True, takes_perks=False).use_perk('recover', [])
    assert game.active_shop is None and not game.shop_mode and p.money < 5000 and p.inventory


# ----------------------------------------------------------------------
# Item Lore
# ----------------------------------------------------------------------

@pytest.mark.parametrize('distance, skill, known', [(8, 1000, True), (9, 1000, False), (8, 250, False)])
def test_at_a_glance_knows_what_the_skill_could_tell(game: Game, distance: int, skill: int, known: bool) -> None:
    give(game, 'at_a_glance')
    set_skill(game, 'Item Lore', skill)
    piece = ring()
    piece.gold_value, piece.x, piece.y = 1000, 5 + distance, 5  # 1000 gold takes a skill of 480
    game.items = [piece]
    game.process_turn()
    assert game.identification.is_fully_known(piece) == known


def test_a_loose_grip_takes_cursed_gear_off(game: Game) -> None:
    p = game.player
    for perk in ('', 'loose_grip'):
        if perk:
            give(game, perk)
        set_skill(game, 'Item Lore', 0)
        for old in [s for s in p.equipment.values() if s['name'].startswith('ring')]:
            old['item'] = None
        piece = ring(cursed=True)
        piece.x, piece.y = 5, 5
        game.items = [piece]
        game._take_from_floor(piece)
        assert piece.curse_known == bool(perk)
        game.equip_item(piece)
        p.unequip_item(next(key for key, s in p.equipment.items() if s['item'] is piece))
        assert (piece in p.inventory) == bool(perk)


def test_nothing_wasted_spares_one_in_five_but_no_food(game: Game) -> None:
    give(game, 'nothing_wasted')
    p = game.player
    for name, roll, left in (('Health Potion', 0.19, 1), ('Health Potion', 0.21, 0), ('Food Ration', 0.0, 0),
                             ('Cure Light Wounds', 0.19, 1)):
        p.inventory.clear()
        item = supply(name)
        p.add_item(item)
        with patch('classes.rng.random', return_value=roll):
            game.use_item(item)
        assert p.inventory.get(item, 0) == left, (name, roll)


def test_a_volatile_mix_takes_the_cheapest_potion(game: Game) -> None:
    give(game, 'volatile_mix')
    p = game.player
    p.level = 10
    p.inventory.clear()
    foe, near = creature(game, 'Wolf', 9, 5), creature(game, 'Wolf', 9, 6)
    assert not perks.use(game, PERKS['volatile_mix'], (9, 5)) and 'You need a potion' in texts(game)
    dear, cheap = supply('Major Health Potion'), supply('Minor Health Potion')
    p.add_item(dear)
    p.add_item(cheap)
    assert perks.use(game, PERKS['volatile_mix'], (9, 5))
    assert (foe.health, near.health) == (380, 390)
    assert dear in p.inventory and cheap not in p.inventory


def test_treasure_sense_works_on_arrival(game: Game) -> None:
    give(game, 'treasure_sense')
    game.enter_dungeon()
    assert 'magical item' in texts(game)
    magic = [i for i in game.items if isinstance(i, Equipment) and i.enchantment]
    assert all(i.seen for i in magic)


def test_a_quick_draught_drinks_the_best_known_healing(game: Game) -> None:
    give(game, 'quick_draught')
    p = game.player
    p.inventory.clear()
    best, known = supply('Major Health Potion'), supply('Health Potion')
    p.add_item(best)
    p.add_item(known)
    game.identification.known.discard(best.name)
    game.identification.identify(known)
    p.health = 100
    perks.settle(game)
    assert p.health == 135 and known not in p.inventory and best in p.inventory
    p.add_item(known)
    p.perks.cooldowns.clear()
    game.identification.identify(best)
    p.health = 100
    perks.settle(game)
    assert p.health == 200 and best not in p.inventory


# ----------------------------------------------------------------------
# Tracking
# ----------------------------------------------------------------------

def test_reading_the_ground_shows_a_new_level_for_forty_turns(game: Game) -> None:
    give(game, 'read_the_ground')
    game.enter_dungeon()
    p = game.player
    reach = dict(skill_system.sensing_sources(p))
    assert reach['Read the Ground'] == 30 and p.status_comp.turns('reading_ground') == 40
    effects.remove(p, 'reading_ground')
    assert 'Read the Ground' not in dict(skill_system.sensing_sources(p))


def test_creatures_are_known_by_kind_and_size(game: Game) -> None:
    p = game.player
    p.max_health = 500

    def dealt(name: str, size: float) -> float:
        foe = Entity(6, 5, 'x', name, size, 1, 0)
        return round(perks.modify(p, 'damage', 100, perks.Moment('melee', target=foe)))
    give(game, 'hunter', 'grave_lore')
    assert [dealt(n, 10) for n in ('Wolf', 'Orc Warrior', 'Zombie', 'Iron Golem', 'Chaos Spawn')] == [115, 115, 110, 110, 100]
    give(game, 'big_game')
    big, small = (perks.Moment('melee', target=Entity(6, 5, 'x', 'Chaos Spawn', h, 1, 0)) for h in (375, 374))
    assert [dealt('Chaos Spawn', h) for h in (375, 374)] == [115, 100]
    assert [perks.damage_taken(p, 100, m) for m in (big, small)] == [90, 100]


# ----------------------------------------------------------------------
# Survival
# ----------------------------------------------------------------------

def test_a_full_rest_refreshes_and_a_short_one_does_not(game: Game) -> None:
    give(game, 'good_nights_sleep')
    p = game.player
    speed = p.get_stat('speed')
    game.stdscr = None
    p.health = p.max_health - 1
    game.rest_until_healed()
    assert not p.has_effect('refreshed')
    p.health = p.max_health - 60
    game.rest_until_healed()
    assert p.get_stat('speed') == speed + 8 and p.status_comp.turns('refreshed') == 200


def test_a_quiet_camp_and_a_good_provider(game: Game) -> None:
    p = game.player
    set_skill(game, 'Survival', 250)
    game.allow_enemy_spawning = game.rest_mode = True

    def visited(roll: float) -> bool:
        game.last_spawn_turn = -1000
        with patch.object(Game, 'spawn_from_stairs') as came, patch('classes.rng.random', return_value=roll):
            game.turn_system.process(game)  # type: ignore[arg-type]
        return came.called

    def berries(roll: float) -> int:
        p.inventory.clear()
        with patch('classes.rng.random', return_value=roll):
            game._live_off_the_land()
        return len(p.inventory)
    game.world = replace(game.world, encounter_chances={game.map[p.y][p.x]: 0.5})
    chance, forage = 0.4 * skill_system.camp_safety(p), skill_system.forage_chance(p)
    assert visited(chance - 0.01) and berries(forage * 1.1) == 0
    p.perks.chosen = ['quiet_camp', 'good_provider']
    assert not visited(chance * 0.41) and visited(chance * 0.39)
    assert berries(forage * 2.9) == 1 and berries(forage * 3.1) == 0
    p.hunger = 400
    p.satiate(100)
    assert p.hunger == 250


def test_a_hot_meal_heals_once_in_a_hundred_turns(game: Game) -> None:
    give(game, 'hot_meal')
    p = game.player
    ration = supply('Food Ration')
    p.add_item(ration, 2)
    p.health = 100
    game.use_item(ration)
    perks.settle(game)
    active = p.status_comp.effects['regenerate']
    assert (active.turns, active.magnitude) == (12, 4) and p.perks.cooldowns == {'hot_meal': 100}
    effects.remove(p, 'regenerate')
    game.use_item(ration)
    perks.settle(game)
    assert not p.has_effect('regenerate')


# ----------------------------------------------------------------------
# Characters without them
# ----------------------------------------------------------------------

def test_without_perks_nothing_draws_a_random_number_more(game: Game) -> None:
    """The places these perks hook into, with the draws counted."""
    p = game.player
    potion = supply('Health Potion')
    p.add_item(potion)
    piece = ring()
    state = rng.state_to_json()
    game.use_item(potion)
    game._appraise()
    sell_offer(piece, 1, p)
    perks.emit(p, 'arrive')
    perks.settle(game)
    assert rng.state_to_json() == state

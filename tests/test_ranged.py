"""Tests for ranged combat and throwing (chunk 7)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_ammo, all_consumables, create_ammo
from classes.ranged import MIN_RANGE_FACTOR, range_factor, trace_flight


def _grid() -> list[list[str]]:
    grid = [['.'] * 12 for _ in range(5)]
    grid[2][9] = '#'
    return grid


def _monster(x: int, y: int, health: int = 10) -> Entity:
    return Entity(x, y, 'g', 'goblin', health, 0, 0)


def _bow() -> Equipment:
    bow = Equipment("Hunting Bow", "missile weapon", "hands", 0, damage={'min': 1, 'max': 2})
    bow.launches = 'arrow'
    bow.range = 8
    return bow


def _arrow() -> Item:
    return next(a for a in all_ammo if a.ammo_type == 'arrow')


# --- pure helpers -------------------------------------------------------

def test_range_factor_falls_off_and_has_a_floor() -> None:
    assert range_factor(1) == 1.0
    assert range_factor(2) > range_factor(5) > range_factor(9)
    assert range_factor(100) == MIN_RANGE_FACTOR


def test_flight_stops_at_first_monster() -> None:
    near, far = _monster(4, 2), _monster(6, 2)
    flight = trace_flight(_grid(), (1, 2), (6, 2), [far, near], 10)
    assert flight.target is near
    assert flight.landing == (4, 2)


def test_flight_stops_before_wall() -> None:
    flight = trace_flight(_grid(), (1, 2), (11, 2), [], 20)
    assert flight.target is None
    assert flight.landing == (8, 2)


def test_flight_continues_past_aim_until_range() -> None:
    flight = trace_flight(_grid(), (1, 2), (2, 2), [], 4)
    assert flight.landing == (5, 2)


def test_flight_ignores_dead_monsters() -> None:
    dead = _monster(3, 2, health=0)
    flight = trace_flight(_grid(), (1, 2), (5, 2), [dead], 4)
    assert flight.target is None


def test_ammo_data_loaded() -> None:
    assert {a.ammo_type for a in all_ammo} == {'arrow', 'bolt', 'stone'}
    stack = create_ammo(_arrow(), 12)
    assert stack.quantity == 12 and stack.is_ammo and stack.effect is None


# --- in the game --------------------------------------------------------

@pytest.fixture
def archer(minimal_game: Game) -> Game:
    game = minimal_game
    game.player.equipment['b']['item'] = _bow()
    game.player.add_item(create_ammo(_arrow()), 5)
    game.enemies = []
    game.items = []
    return game


def test_fire_without_bow_says_so(minimal_game: Game) -> None:
    minimal_game.start_fire()
    assert "no missile weapon" in minimal_game.messages[-1]
    assert not minimal_game.targeting_mode


def test_fire_uses_ammo_and_kills(archer: Game) -> None:
    goblin = _monster(9, 4, health=1)
    archer.enemies.append(goblin)
    # Always hit; the arrow never breaks.
    with patch('classes.rng.random', return_value=0.0), patch('classes.ranged.BREAK_CHANCE_HIT', 0.0), \
         patch.object(archer, 'emit_noise', wraps=archer.emit_noise) as noise:
        archer._fire_at(9, 4)  # pyright: ignore[reportPrivateUsage]
    assert archer.quiver() == (create_ammo(_arrow()), 4)
    assert goblin not in archer.enemies
    # The arrow survived and lies where the goblin stood.
    assert [(i.name, i.x, i.y) for i in archer.items if i.is_ammo] == [("Arrow", 9, 4)]
    assert noise.called  # ranged attacks make noise


def test_ammo_can_break_on_hit(archer: Game) -> None:
    goblin = _monster(9, 4, health=50)
    archer.enemies.append(goblin)
    with patch('classes.rng.random', return_value=0.0):
        archer._fire_at(9, 4)  # pyright: ignore[reportPrivateUsage]
    assert not [i for i in archer.items if i.is_ammo]
    assert any("breaks" in m for m in archer.messages)


def test_recovered_arrow_stacks_back_into_quiver(archer: Game) -> None:
    with patch('classes.rng.random', return_value=0.99):
        archer._fire_at(archer.player.x + 3, archer.player.y)  # pyright: ignore[reportPrivateUsage]
    landed = next(i for i in archer.items if i.is_ammo)
    archer.player.x, archer.player.y = landed.x or 0, landed.y or 0
    archer.pickup_item()
    assert archer.quiver() is not None and archer.quiver()[1] == 5  # type: ignore[index]


def test_thrown_potion_applies_effect_to_monster(archer: Game) -> None:
    potion = next(c for c in all_consumables if c.effect_type == 'heal')
    archer.player.add_item(potion)
    goblin = _monster(8, 4, health=10)
    goblin.max_health = 100
    archer.enemies.append(goblin)
    archer._throw_at(potion, 8, 4)  # pyright: ignore[reportPrivateUsage]
    assert goblin.health > 10
    assert potion not in archer.player.inventory
    assert any("shatters" in m for m in archer.messages)
    assert not archer.items


def test_throw_mode_picks_item_and_opens_cursor(archer: Game) -> None:
    archer.start_throw()
    assert archer.throw_mode
    archer.handle_input(ord('a'))
    assert not archer.throw_mode and archer.targeting_mode


def test_ranged_fields_survive_save_round_trip() -> None:
    bow = Equipment.from_dict(_bow().to_dict())
    assert (bow.launches, bow.range) == ('arrow', 8)
    arrow = Item.from_dict(create_ammo(_arrow()).to_dict())
    assert arrow.ammo_type == 'arrow' and arrow.ammo_damage


# --- play-test fixes ----------------------------------------------------

def test_forged_missile_weapon_keeps_ammo_type_and_range() -> None:
    from classes.item_loader import all_equipment, forge_equipment
    template = next(e for e in all_equipment if e.slot == 'missile weapon')
    bow = forge_equipment(template)
    assert bow.launches == template.launches and bow.range == template.range > 0
    assert bow.name.endswith(template.name)


def test_debug_missile_weapon_comes_with_its_ammo(minimal_game: Game) -> None:
    minimal_game.player.inventory.clear()
    minimal_game.input_handler.handle_debug_input(ord('b'))
    items = minimal_game.player.get_inventory_items()
    launcher = next(i for i, _ in items if isinstance(i, Equipment))
    assert launcher.slot == 'missile weapon' and launcher.launches
    ammo, count = next((i, c) for i, c in items if i.is_ammo)
    assert ammo.ammo_type == launcher.launches and count == ammo.stack_range[1]


def test_landing_ammo_joins_a_pile_on_the_same_tile(archer: Game) -> None:
    archer.place_on_floor(create_ammo(_arrow(), 2), 5, 5)
    archer.place_on_floor(create_ammo(_arrow(), 3), 5, 5)
    archer.place_on_floor(create_ammo(_arrow(), 1), 6, 5)
    assert sorted((i.x, i.quantity) for i in archer.items) == [(5, 5), (6, 1)]


def test_dropping_ammo_drops_the_whole_stack_without_duplicating(archer: Game) -> None:
    archer.player.inventory.clear()
    archer.place_on_floor(create_ammo(_arrow(), 10), archer.player.x, archer.player.y)
    archer.pickup_item()
    assert archer.messages[-1] == "You picked up 10 Arrows."
    archer.handle_input(ord('d'))
    archer.handle_input(ord('a'))
    assert not archer.player.inventory
    assert [i.quantity for i in archer.items] == [10]
    archer.pickup_item()
    assert archer.player.get_inventory_items()[0][1] == 10


def test_thrown_weapon_on_floor_is_not_the_pack_entry(archer: Game) -> None:
    dagger = Equipment("Dagger", "weapon", "hands", 0, damage={'min': 1, 'max': 4})
    archer.player.add_item(dagger, 2)
    with patch('classes.rng.random', return_value=0.99):
        archer._throw_at(dagger, archer.player.x + 2, archer.player.y)  # pyright: ignore[reportPrivateUsage]
    landed = next(i for i in archer.items if i.name == "Dagger")
    assert landed is not dagger
    assert archer.player.inventory[dagger] == 1


def test_thrown_potion_describes_the_monster_not_you(archer: Game) -> None:
    potion = next(c for c in all_consumables if c.effect_type == 'heal')
    archer.player.add_item(potion)
    goblin = _monster(8, 4, health=10)
    goblin.max_health = 100
    archer.enemies.append(goblin)
    archer._throw_at(potion, 8, 4)  # pyright: ignore[reportPrivateUsage]
    assert "goblin looks healthier." in archer.messages
    assert not any(m.startswith("You ") and "throw" not in m for m in archer.messages[-3:])


def test_throw_menu_pages(archer: Game) -> None:
    archer.player.inventory.clear()
    for n in range(archer.items_per_page + 2):
        archer.player.add_item(Item(f"Rock {n}", None))
    archer.start_throw()
    archer.handle_input(ord('+'))
    assert archer.backpack_page == 1 and archer.throw_mode
    archer.handle_input(ord('+'))
    assert archer.backpack_page == 1
    archer.handle_input(ord('-'))
    assert archer.backpack_page == 0


def test_ammo_has_its_own_map_icon(archer: Game) -> None:
    from classes.renderer import AMMO_ICON
    assert archer.renderer._icon_for(create_ammo(_arrow())) == AMMO_ICON  # pyright: ignore[reportPrivateUsage]

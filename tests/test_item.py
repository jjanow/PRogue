"""Tests for Item and Equipment classes in classes/item.py."""
from __future__ import annotations
from typing import Callable

from classes.entity import Entity
from unittest.mock import patch

from classes import game_config
from classes.game_config import GAME_CONFIG, GameConfig
from classes.item import Equipment, Item


def _make_item(name: str = 'Health Potion', effect_type: str = 'heal', value: float = 20) -> Item:
    fn: Callable[[Entity], str] = lambda e: e.heal(value)
    return Item(
        name=name,
        effect=fn,
        duration=None,
        value=value,
        weight=1,
        effect_type=effect_type,
        gold_value=50,
        material_type='potion',
    )


def _make_weapon(name: str = 'Iron Dagger', stat_boost: float = 5) -> Equipment:
    return Equipment(
        name=name,
        slot='weapon',
        body_part='hands',
        stat_boost=stat_boost,
        damage={'min': 1, 'max': 4},
        ac=0,
        accuracy_bonus=2,
        weight=1,
        material_type='Iron',
        gold_value=100,
    )


def _make_armor(name: str = 'Iron Breastplate', stat_boost: float = 4, ac: int = 3) -> Equipment:
    return Equipment(
        name=name,
        slot='armor',
        body_part='torso',
        stat_boost=stat_boost,
        damage=None,
        ac=ac,
        accuracy_bonus=0,
        weight=5,
        material_type='Iron',
        gold_value=150,
    )


class TestItemEquality:
    def test_items_equal_by_name(self) -> None:
        a = _make_item('Health Potion')
        b = _make_item('Health Potion')
        assert a == b

    def test_items_unequal_different_name(self) -> None:
        a = _make_item('Health Potion')
        b = _make_item('Mana Potion')
        assert a != b

    def test_hash_consistent_with_name(self) -> None:
        a = _make_item('Health Potion')
        b = _make_item('Health Potion')
        assert hash(a) == hash(b)

    def test_inequality_with_non_item(self) -> None:
        item = _make_item()
        assert item != 'Health Potion'
        assert item != 42


class TestItemAttributes:
    def test_default_position_is_none(self) -> None:
        item = _make_item()
        assert item.x is None
        assert item.y is None

    def test_default_quantity_is_one(self) -> None:
        item = _make_item()
        assert item.quantity == 1

    def test_default_seen_is_false(self) -> None:
        item = _make_item()
        assert item.seen is False

    def test_stores_all_fields(self) -> None:
        item = _make_item('Elixir', 'heal', 50)
        assert item.name == 'Elixir'
        assert item.value == 50
        assert item.weight == 1
        assert item.effect_type == 'heal'
        assert item.gold_value == 50
        assert item.material_type == 'potion'


class TestItemSerialization:
    def test_to_dict_contains_expected_keys(self) -> None:
        item = _make_item()
        d = item.to_dict()
        for key in ('name', 'duration', 'value', 'weight', 'effect_type',
                    'gold_value', 'material_type', 'x', 'y', 'quantity', 'seen'):
            assert key in d, f"Missing key: {key}"

    def test_to_dict_name(self) -> None:
        item = _make_item('Super Potion')
        assert item.to_dict()['name'] == 'Super Potion'

    def test_to_dict_preserves_position(self) -> None:
        item = _make_item()
        item.x, item.y = 10, 15
        d = item.to_dict()
        assert d['x'] == 10
        assert d['y'] == 15

    def test_to_dict_preserves_seen(self) -> None:
        item = _make_item()
        item.seen = True
        assert item.to_dict()['seen'] is True

    def test_from_dict_round_trip(self) -> None:
        item = _make_item('Round Potion', 'heal', 30)
        item.x, item.y = 7, 3
        item.seen = True
        d = item.to_dict()
        restored = Item.from_dict(d)
        assert restored.name == item.name
        assert restored.value == item.value
        assert restored.x == item.x
        assert restored.y == item.y
        assert restored.seen is True

    def test_from_dict_effect_type_produces_callable(self) -> None:
        item = _make_item('Healable', 'heal', 20)
        d = item.to_dict()
        restored = Item.from_dict(d)
        assert callable(restored.effect)

    def test_from_dict_fills_missing_duration_from_template(self) -> None:
        # Older saves stored floor and shop elixirs with duration None; drinking one crashed.
        d = Item('Minor Strength Elixir', None, None, value=2, effect_type='boost_strength').to_dict()
        restored = Item.from_dict(d)
        assert restored.duration == 30
        player = Entity(5, 5, '@', 'Hero', 100, 0, 0)
        restored.effect(player)
        assert player.status_comp.boosts['strength']['duration'] == 30


class TestEquipmentSlotBonuses:
    def test_weapon_slot_damage_bonus_equals_stat_boost(self) -> None:
        w = _make_weapon(stat_boost=7)
        assert w.damage_bonus == 7
        assert w.defense_bonus == 0

    def test_missile_weapon_slot_also_damage_bonus(self) -> None:
        bow = Equipment('Iron Bow', 'missile weapon', 'hands', 6, damage={'min': 1, 'max': 6})
        assert bow.damage_bonus == 6
        assert bow.defense_bonus == 0

    def test_armor_slot_defense_bonus_is_the_slot_share_of_stat_boost(self) -> None:
        a = _make_armor(stat_boost=4)
        assert a.defense_bonus == round(4 * GAME_CONFIG.armour_weight('armor'), 1)
        assert a.damage_bonus == 0

    def test_helmet_slot_defense_bonus(self) -> None:
        helm = Equipment('Iron Helm', 'helmet', 'head', 3, ac=1)
        assert helm.defense_bonus == round(3 * GAME_CONFIG.armour_weight('helmet'), 1)
        assert helm.damage_bonus == 0

    def test_slot_weights_shrink_small_pieces_and_jewelry(self) -> None:
        """Chunk 21 part 3: body armour counts most, small pieces and jewelry a fraction."""
        assert GAME_CONFIG.armour_weight('armor') > GAME_CONFIG.armour_weight('shield')
        assert GAME_CONFIG.armour_weight('shield') > GAME_CONFIG.armour_weight('helmet')
        assert GAME_CONFIG.armour_weight('ring') < 0.5

    def test_enchantment_counts_in_full(self) -> None:
        with patch.object(game_config, 'GAME_CONFIG', GameConfig(armour_slot_weights={'helmet': 0.25})):
            helm = Equipment('Iron Helm', 'helmet', 'head', 8, ac=1)
            assert helm.defense_bonus == 2
            helm.enchantment = 3
            assert helm.defense_bonus == 5
            ring = Equipment('Gold Ring', 'ring', 'finger', 8)
            assert ring.defense_bonus == 8  # a slot without a weight counts in full

    def test_ac_stored_correctly(self) -> None:
        a = _make_armor(ac=5)
        assert a.ac == 5

    def test_ac_defaults_to_zero_when_none(self) -> None:
        w = Equipment('Iron Sword', 'weapon', 'hands', 4, ac=None)
        assert w.ac == 0

    def test_accuracy_bonus_stored(self) -> None:
        w = _make_weapon()
        assert w.accuracy_bonus == 2


class TestEquipmentSerialization:
    def test_to_dict_includes_equipment_fields(self) -> None:
        w = _make_weapon()
        d = w.to_dict()
        for key in ('slot', 'body_part', 'damage', 'ac', 'stat_boost',
                    'damage_bonus', 'defense_bonus', 'accuracy_bonus'):
            assert key in d, f"Missing key: {key}"

    def test_to_dict_round_trip_weapon(self) -> None:
        w = _make_weapon('Crude Dagger', stat_boost=1)
        w.x, w.y = 3, 8
        d = w.to_dict()
        restored = Equipment.from_dict(d)
        assert restored.name == w.name
        assert restored.slot == w.slot
        assert restored.stat_boost == w.stat_boost
        assert restored.damage_bonus == w.damage_bonus
        assert restored.defense_bonus == w.defense_bonus
        assert restored.accuracy_bonus == w.accuracy_bonus
        assert restored.x == w.x
        assert restored.y == w.y

    def test_to_dict_round_trip_armor(self) -> None:
        a = _make_armor('Steel Plate', stat_boost=8, ac=4)
        d = a.to_dict()
        restored = Equipment.from_dict(d)
        assert restored.slot == 'armor'
        assert restored.ac == 4
        assert restored.defense_bonus == a.defense_bonus
        assert restored.stat_boost == 8
        assert restored.damage_bonus == 0

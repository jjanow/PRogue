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
    def test_items_compare_and_hash_by_name(self) -> None:
        a = _make_item('Health Potion')
        b = _make_item('Health Potion')
        assert a == b and hash(a) == hash(b)
        assert a != _make_item('Mana Potion')
        assert a != 'Health Potion'


class TestItemSerialization:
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

    def test_from_dict_fills_missing_duration_from_template(self) -> None:
        # Older saves stored floor and shop elixirs with duration None; drinking one crashed.
        d = Item('Minor Strength Elixir', None, None, value=2, effect_type='boost_strength').to_dict()
        restored = Item.from_dict(d)
        assert restored.duration == 30
        player = Entity(5, 5, '@', 'Hero', 100, 0, 0)
        assert restored.effect is not None
        restored.effect(player)
        assert player.status_comp.boosts['strength']['duration'] == 30


class TestEquipmentSlotBonuses:
    def test_weapon_slots_give_damage_and_no_defense(self) -> None:
        for slot in ('weapon', 'missile weapon'):
            weapon = Equipment('Test', slot, 'hands', 7, damage={'min': 1, 'max': 6})
            assert (weapon.damage_bonus, weapon.defense_bonus) == (7, 0), slot

    def test_armour_slots_give_their_share_of_defense_and_no_damage(self) -> None:
        for slot in ('armor', 'helmet'):
            piece = Equipment('Test', slot, 'body', 4, ac=1)
            assert piece.defense_bonus == round(4 * GAME_CONFIG.armour_weight(slot), 1), slot
            assert piece.damage_bonus == 0, slot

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

    def test_ac_defaults_to_zero_when_none(self) -> None:
        w = Equipment('Iron Sword', 'weapon', 'hands', 4, ac=None)
        assert w.ac == 0


class TestEquipmentSerialization:
    def test_round_trip(self) -> None:
        for piece in (_make_weapon('Crude Dagger', stat_boost=1), _make_armor('Steel Plate', stat_boost=8, ac=4)):
            piece.x, piece.y = 3, 8
            restored = Equipment.from_dict(piece.to_dict())
            for field in ('name', 'slot', 'stat_boost', 'ac', 'damage_bonus', 'defense_bonus', 'accuracy_bonus',
                          'x', 'y'):
                assert getattr(restored, field) == getattr(piece, field), (piece.name, field)

"""Tests for Entity — combat properties, inventory, equipment, progression, status."""
from __future__ import annotations
from classes import rng as run_rng
from fractions import Fraction
from typing import Callable

from classes.ecs import STAT_NAMES
from classes.entity import Entity
from classes.game_config import GAME_CONFIG
from classes.item import Equipment, Item


def make_entity(x: int = 0, y: int = 0, char: str = '@', name: str = 'Hero',
                health: float = 100, damage: float = 0, defense: float = 0) -> Entity:
    return Entity(x, y, char, name, float(health), float(damage), float(defense))


def make_weapon(name: str = 'Iron Sword', slot: str = 'weapon', stat_boost: float = 5,
                damage: dict[str, int] | int | None = None, ac: int = 0, accuracy: float = 0) -> Equipment:
    if damage is None:
        damage = {'min': 2, 'max': 6}
    return Equipment(name, slot, 'hands', stat_boost,
                     damage=damage, ac=ac, accuracy_bonus=accuracy)


def make_armor(name: str = 'Iron Breastplate', slot: str = 'armor', stat_boost: float = 4, ac: int = 3) -> Equipment:
    return Equipment(name, slot, 'torso', stat_boost, damage=None, ac=ac)


def make_potion(name: str = 'Test Potion', heal_amount: float = 20) -> Item:
    fn: Callable[[Entity], str] = lambda e: e.heal(heal_amount)
    return Item(name, fn, value=heal_amount, effect_type='heal')


class TestDamageProperty:
    def test_weapon_damage_bonus_added(self) -> None:
        e = make_entity()
        e.strength = 10
        e.level = 1
        e.base_damage = 0.0
        weapon = make_weapon(stat_boost=10)
        e.equip_item(weapon)
        assert e.damage == 15.5

    def test_strength_scales_damage(self) -> None:
        e = make_entity()
        e.strength = 20
        e.level = 1
        e.base_damage = 0.0
        assert e.damage == 10.5


class TestDefenseProperty:
    def test_armor_defense_bonus_added(self) -> None:
        e = make_entity()
        e.dexterity = 10
        e.constitution = 10
        e.level = 1
        e.base_defense = 0.0
        armor = make_armor(stat_boost=6)
        e.equip_item(armor)
        assert e.defense == 5.5 + armor.defense_bonus
        assert armor.defense_bonus > 0

    def test_level_bonus_adds_half_per_level(self) -> None:
        e = make_entity()
        e.dexterity = 0
        e.constitution = 0
        e.base_defense = 0.0
        e.level = 4
        assert e.defense == 2.0


class TestArmorProperty:
    def test_multiple_armor_pieces_summed(self) -> None:
        e = make_entity()
        helm = Equipment('Helm', 'helmet', 'head', 2, ac=1)
        boots = Equipment('Boots', 'boots', 'feet', 1, ac=1)
        e.equip_item(helm)
        e.equip_item(boots)
        assert e.armor == 2


class TestHeal:
    def test_heals_by_amount(self) -> None:
        e = make_entity(health=100)
        e.health = 60.0
        result = e.heal(20)
        assert e.health == 80.0
        assert '20' in result

    def test_capped_at_max_health(self) -> None:
        e = make_entity(health=100)
        e.health = 90.0
        e.heal(50)
        assert e.health == 100.0


class TestTakeDamage:
    def test_clamps_to_zero(self) -> None:
        e = make_entity(health=100)
        e.health = 10.0
        e.take_damage(999)
        assert e.health == 0.0


class TestRestoreMana:
    def test_restores_mana(self) -> None:
        e = make_entity()
        e.mana = 3.0
        e.max_mana = 10.0
        e.restore_mana(5)
        assert e.mana == 8.0

    def test_capped_at_max_mana(self) -> None:
        e = make_entity()
        e.mana = 8.0
        e.max_mana = 10.0
        e.restore_mana(100)
        assert e.mana == 10.0


class TestAddItem:
    def test_stacks_same_name(self) -> None:
        e = make_entity()
        p1 = make_potion('Potion')
        p2 = make_potion('Potion')
        e.add_item(p1)
        e.add_item(p2)
        key = next(i for i in e.inventory if i.name == 'Potion')
        assert e.inventory[key] == 2

    def test_different_names_separate_stacks(self) -> None:
        e = make_entity()
        e.add_item(make_potion('A'))
        e.add_item(make_potion('B'))
        assert len(e.inventory) == 2


class TestRemoveItem:
    def test_takes_one_at_a_time_and_drops_an_empty_stack(self) -> None:
        e = make_entity()
        potion = make_potion()
        e.add_item(potion, 2)
        assert e.remove_item(potion) is True
        assert e.inventory[potion] == 1
        assert e.remove_item(potion) is True
        assert potion not in e.inventory

    def test_returns_false_when_not_present(self) -> None:
        e = make_entity()
        potion = make_potion()
        assert e.remove_item(potion) is False


class TestEquipMethod:
    def test_equip_moves_item_from_pack_to_slot(self) -> None:
        e = make_entity()
        w = make_weapon()
        e.add_item(w)
        result = e.equip(w, 'a')
        assert 'Equipped' in result
        assert e.equipment['a']['item'] is w
        assert w not in e.inventory

    def test_equip_returns_old_item_to_inventory(self) -> None:
        e = make_entity()
        w1 = make_weapon('Old Sword')
        w2 = make_weapon('New Sword')
        e.add_item(w1)
        e.equip(w1, 'a')
        e.add_item(w2)
        e.equip(w2, 'a')
        assert any(i.name == 'Old Sword' for i in e.inventory)

    def test_equip_wrong_slot_fails(self) -> None:
        e = make_entity()
        w = make_weapon(slot='weapon')
        e.add_item(w)
        result = e.equip(w, 'f')
        assert 'Cannot' in result
        assert e.equipment['f']['item'] is None


class TestEquipItemMethod:
    def test_swaps_with_existing(self) -> None:
        e = make_entity()
        a1 = make_armor('Old Armor')
        a2 = make_armor('New Armor')
        e.add_item(a1)
        e.equip_item(a1)
        e.add_item(a2)
        e.equip_item(a2)
        assert e.equipment['f']['item'] is not None
        assert e.equipment['f']['item'].name == 'New Armor'
        assert any(i.name == 'Old Armor' for i in e.inventory)


class TestUnequipItem:
    def test_moves_item_to_inventory(self) -> None:
        e = make_entity()
        w = make_weapon()
        e.equip_item(w)
        e.unequip_item('a')
        assert e.equipment['a']['item'] is None
        assert any(i.name == w.name for i in e.inventory)

    def test_empty_slot_returns_message(self) -> None:
        e = make_entity()
        result = e.unequip_item('a')
        assert 'No item' in result


class TestGetEquippedItems:
    def test_returns_only_occupied_slots(self) -> None:
        e = make_entity()
        w = make_weapon()
        e.equip_item(w)
        assert e.get_equipped_items() == {'a': w}


class TestGainXP:
    def test_level_up_at_threshold(self) -> None:
        e = make_entity()
        e.gain_xp(e.xp_to_next_level)
        assert e.level == 2

    def test_multiple_levels_at_once(self) -> None:
        run_rng.seed(42)
        e = make_entity()
        e.gain_xp(e.xp_to_next_level + GAME_CONFIG.xp.needed(2))
        assert e.level == 3

    def test_xp_carries_over_after_level_up(self) -> None:
        run_rng.seed(42)
        e = make_entity()
        e.gain_xp(e.xp_to_next_level + 50)
        assert e.xp == 50

    def test_monster_xp_scales_by_level(self) -> None:
        e = make_entity()
        e.level = 6
        assert e.gain_xp(30, source_level=1) == 5
        assert e.gain_xp(30, source_level=6) == 30
        assert e.gain_xp(30, source_level=9) == 45
        assert e.xp == 80

    def test_monster_xp_carries_exact_fraction_across_kills(self) -> None:
        e = make_entity()
        e.level = 3
        assert e.gain_xp(1, source_level=1) == 0
        assert e.gain_xp(1, source_level=1) == 0
        assert e.stats.xp_remainder == Fraction(2, 3)
        assert e.gain_xp(1, source_level=1) == 1
        assert e.stats.xp_remainder == 0


class TestLevelUp:
    def test_max_health_increase_uses_constitution(self) -> None:
        run_rng.seed(42)
        e = make_entity()
        e.constitution = 15
        old_max = e.max_health
        e.level_up()
        rules = GAME_CONFIG.level_up
        assert e.max_health == old_max + rules.base_hp + 15 // rules.constitution_per_hp

    def test_level_up_keeps_existing_health_deficit(self) -> None:
        run_rng.seed(42)
        e = make_entity()
        e.health = 50.0
        e.level_up()
        assert e.max_health - e.health == 50

    def test_player_chooses_two_distinct_stats_per_level(self) -> None:
        e = make_entity()
        e.skills.learns = True
        old_stats = {s: getattr(e, s) for s in STAT_NAMES}
        assert not e.choose_level_stat('strength')
        e.level_up()
        assert not e.choose_level_stat('health')
        assert e.choose_level_stat('strength')
        assert not e.choose_level_stat('strength')
        assert e.choose_level_stat('dexterity')
        assert not e.choose_level_stat('constitution')
        for stat, old_val in old_stats.items():
            assert getattr(e, stat) == old_val + int(stat in ('strength', 'dexterity'))

    def test_multiple_level_ups_queue_separate_pairs(self) -> None:
        e = make_entity()
        e.skills.learns = True
        e.gain_xp(e.xp_to_next_level + GAME_CONFIG.xp.needed(2))
        assert e.stats.pending_stat_levels == 2
        assert e.choose_level_stat('strength')
        assert e.choose_level_stat('dexterity')
        assert e.choose_level_stat('strength')
        assert e.choose_level_stat('dexterity')
        assert e.stats.pending_stat_levels == 0
        assert e.stats.first_stat_pick is None

    def test_intelligence_pick_raises_max_mana(self) -> None:
        e = make_entity()
        e.skills.learns = True
        e.level_up()
        mana = e.max_mana
        assert e.choose_level_stat('intelligence')
        assert e.max_mana == mana + 1

    def test_speed_increases_at_configured_interval(self) -> None:
        e = make_entity()
        old_speed = e.speed
        e.level_up()
        assert e.speed == old_speed
        e.level = GAME_CONFIG.level_up.speed_interval - 1
        e.level_up()
        assert e.speed == old_speed + 1


class TestTemporaryBoosts:
    def test_get_stat_returns_base_plus_boost(self) -> None:
        e = make_entity()
        e.strength = 10
        e.apply_temporary_boost('strength', 4, 5)
        assert e.get_stat('strength') == 14


class TestSatiate:
    def test_hunger_floors_at_zero(self) -> None:
        e = make_entity()
        e.hunger = 5
        e.satiate(100)
        assert e.hunger == 0


class TestInitializePlayer:
    def test_starting_kit(self) -> None:
        e = make_entity()
        e.initialize_player()
        hp = next((i for i in e.inventory if i.name == 'Health Potion'), None)
        assert hp is not None
        assert e.inventory[hp] == 2
        weapon, robe = e.equipment['a']['item'], e.equipment['f']['item']
        assert weapon is not None and 'Dagger' in weapon.name
        assert robe is not None and 'Robe' in robe.name
        assert weapon.stat_boost == 1  # lowest material


def test_rings_fill_both_ring_slots_then_swap() -> None:
    player = Entity(0, 0, '@', 'p', 10, 0, 0)
    rings = [Equipment(f"Ring {n}", "ring", "finger", 1) for n in range(3)]
    for ring in rings:
        player.add_item(ring)
    assert "ring (right)" in player.equip_item(rings[0])
    assert "ring (left)" in player.equip_item(rings[1])
    player.equip_item(rings[2])
    worn = {slot['item'].name for slot in player.equipment.values() if slot['item'] is not None}
    assert worn == {"Ring 1", "Ring 2"} or worn == {"Ring 0", "Ring 2"}
    assert len(player.inventory) == 1


def test_misc_trophies_load_as_plain_items() -> None:
    from classes.item_loader import all_equipment, all_misc
    assert all(e.slot != 'misc' for e in all_equipment)
    wing = next(i for i in all_misc if i.name == "Bat Wing")
    assert not isinstance(wing, Equipment)

"""Tests for item_loader.py — material/item loading and every effect type."""
from __future__ import annotations

from classes import rng as run_rng

import pytest

from classes.game import Game

from classes.entity import Entity
from classes.item_loader import (
    Material,
    create_effect,
    load_items,
    load_materials,
)


@pytest.fixture
def player() -> Entity:
    e = Entity(0, 0, '@', 'TestPlayer', 100, 0, 0)
    e.mana = 5.0
    e.max_mana = 20.0
    e.hunger = 80
    e.poisoned = True
    return e


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

class TestLoadMaterials:
    def test_returns_non_empty_list(self) -> None:
        mats = load_materials()
        assert len(mats) > 0

    def test_all_items_are_material_instances(self) -> None:
        mats = load_materials()
        assert all(isinstance(m, Material) for m in mats)

    def test_each_material_has_name_and_power(self) -> None:
        for m in load_materials():
            assert isinstance(m.name, str) and m.name
            assert isinstance(m.power, (int, float)) and m.power > 0

    def test_value_multiplier_equals_power(self) -> None:
        for m in load_materials():
            assert m.value_multiplier == m.power

    def test_materials_span_power_range(self) -> None:
        powers = [m.power for m in load_materials()]
        assert min(powers) >= 1
        assert max(powers) >= 10


class TestMaterialClass:
    def test_constructor(self) -> None:
        m = Material('Adamantine', 18)
        assert m.name == 'Adamantine'
        assert m.power == 18
        assert m.value_multiplier == 18


# ---------------------------------------------------------------------------
# Item loading
# ---------------------------------------------------------------------------

class TestLoadItems:
    def test_returns_five_element_tuple(self) -> None:
        result = load_items()
        assert len(result) == 5

    def test_consumables_non_empty(self) -> None:
        consumables, *_ = load_items()
        assert len(consumables) > 0

    def test_equipment_non_empty(self) -> None:
        _, equipment, *_ = load_items()
        assert len(equipment) > 0

    def test_all_items_non_empty(self) -> None:
        *_, all_items = load_items()
        assert len(all_items) > 0

    def test_all_items_is_union(self) -> None:
        consumables, equipment, _misc, _, all_items = load_items()
        assert len(all_items) >= len(consumables) + len(equipment)

    def test_consumables_have_effect_callable(self) -> None:
        consumables, *_ = load_items()
        for item in consumables:
            assert callable(item.effect), f"{item.name} missing callable effect"

    def test_equipment_has_slot(self) -> None:
        _, equipment, *_ = load_items()
        for item in equipment:
            assert item.slot, f"{item.name} missing slot"


# ---------------------------------------------------------------------------
# create_effect — one test per supported effect type
# ---------------------------------------------------------------------------

class TestCreateEffectHeal:
    def test_heals_entity(self, player: Entity) -> None:
        player.health = 50.0
        player.max_health = 100.0
        effect = create_effect('heal', 30, None)
        effect(player)
        assert player.health == 80.0

    def test_does_not_exceed_max_health(self, player: Entity) -> None:
        player.health = 90.0
        player.max_health = 100.0
        effect = create_effect('heal', 50, None)
        effect(player)
        assert player.health == 100.0


class TestCreateEffectRestoreMana:
    def test_restores_mana(self, player: Entity) -> None:
        effect = create_effect('restore_mana', 8, None)
        effect(player)
        assert player.mana == min(13.0, player.max_mana)

    def test_does_not_exceed_max_mana(self, player: Entity) -> None:
        player.mana = 18.0
        effect = create_effect('restore_mana', 10, None)
        effect(player)
        assert player.mana == player.max_mana


class TestCreateEffectBoostStrength:
    def test_adds_strength_boost(self, player: Entity) -> None:
        effect = create_effect('boost_strength', 5, 10)
        effect(player)
        assert 'strength' in player.status_comp.boosts
        assert player.status_comp.boosts['strength']['value'] == 5
        assert player.status_comp.boosts['strength']['duration'] == 10

    def test_get_stat_includes_boost(self, player: Entity) -> None:
        base = player.strength
        effect = create_effect('boost_strength', 4, 5)
        effect(player)
        assert player.get_stat('strength') == base + 4


class TestCreateEffectBoostDexterity:
    def test_adds_dexterity_boost(self, player: Entity) -> None:
        effect = create_effect('boost_dexterity', 3, 8)
        effect(player)
        assert player.status_comp.boosts['dexterity']['value'] == 3


class TestCreateEffectBoostConstitution:
    def test_adds_constitution_boost(self, player: Entity) -> None:
        effect = create_effect('boost_constitution', 2, 5)
        effect(player)
        assert 'constitution' in player.status_comp.boosts


class TestCreateEffectBoostIntelligence:
    def test_adds_intelligence_boost(self, player: Entity) -> None:
        effect = create_effect('boost_intelligence', 6, 12)
        effect(player)
        assert 'intelligence' in player.status_comp.boosts


class TestCreateEffectBoostSpeed:
    def test_adds_speed_boost(self, player: Entity) -> None:
        effect = create_effect('boost_speed', 10, 5)
        effect(player)
        assert 'speed' in player.status_comp.boosts


class TestCreateEffectBoostCharisma:
    def test_adds_charisma_boost(self, player: Entity) -> None:
        effect = create_effect('boost_charisma', 3, 6)
        effect(player)
        assert 'charisma' in player.status_comp.boosts


class TestCreateEffectCurePoison:
    def test_clears_poisoned_flag(self, player: Entity) -> None:
        assert player.poisoned is True
        effect = create_effect('cure_poison', None, None)
        effect(player)
        assert player.poisoned is False

    def test_message_when_not_poisoned(self, player: Entity) -> None:
        player.poisoned = False
        effect = create_effect('cure_poison', None, None)
        result = effect(player)
        assert 'not poisoned' in result.lower()


class TestCreateEffectSatiate:
    def test_reduces_hunger(self, player: Entity) -> None:
        player.hunger = 80
        effect = create_effect('satiate', 30, None)
        effect(player)
        assert player.hunger == 50

    def test_hunger_floor_is_zero(self, player: Entity) -> None:
        player.hunger = 10
        effect = create_effect('satiate', 50, None)
        effect(player)
        assert player.hunger == 0


class TestCreateEffectIdentify:
    def test_returns_string(self, player: Entity) -> None:
        effect = create_effect('identify', None, None)
        result = effect(player)
        assert isinstance(result, str)


class TestCreateEffectDetectMagic:
    def test_returns_string(self, player: Entity) -> None:
        effect = create_effect('detect_magic', None, None)
        result = effect(player)
        assert isinstance(result, str)


class TestCreateEffectLight:
    def test_returns_string(self, player: Entity) -> None:
        effect = create_effect('light', None, None)
        result = effect(player)
        assert isinstance(result, str)


class TestCreateEffectPoison:
    def test_reduces_health(self, player: Entity) -> None:
        player.health = 80.0
        effect = create_effect('poison', 15, None)
        effect(player)
        assert player.health == 65.0

    def test_health_floors_at_zero(self, player: Entity) -> None:
        player.health = 5.0
        effect = create_effect('poison', 100, None)
        effect(player)
        assert player.health == 0.0


class TestCreateEffectDamage:
    def test_reduces_health(self, player: Entity) -> None:
        player.health = 100.0
        effect = create_effect('damage', 25, None)
        effect(player)
        assert player.health == 75.0


class TestCreateEffectUnknown:
    def test_returns_error_string(self, player: Entity) -> None:
        effect = create_effect('nonexistent_effect', 10, 5)
        result = effect(player)
        assert isinstance(result, str)
        assert 'nonexistent_effect' in result


# ---------------------------------------------------------------------------
# Materials by depth (chunk 21 part 3)
# ---------------------------------------------------------------------------

def test_power_range_follows_depth() -> None:
    from classes.game_config import LootMaterials
    w = LootMaterials(power_per_depth=1.0, below=4, above=1, lucky_chance=0.0, lucky_bonus=4)
    assert w.power_range(1) == (1, 2)
    assert w.power_range(0) == (1, 2)  # the town counts as depth 1
    assert w.power_range(10) == (6, 11)
    assert w.power_range(10, lucky=True) == (6, 15)


def test_material_for_depth_stays_in_the_window() -> None:
    import random
    from classes.game_config import LootMaterials
    from classes.item_loader import material_for_depth
    window = LootMaterials(power_per_depth=1.0, below=4, above=1, lucky_chance=0.0, lucky_bonus=4)
    rng = random.Random(4)
    for depth in (1, 5, 12, 20):
        low, high = window.power_range(depth)
        powers = {material_for_depth(depth, rng, window=window).power for _ in range(200)}
        assert all(low <= p <= high for p in powers), (depth, powers)
    shallow = [material_for_depth(1, rng, window=window).power for _ in range(200)]
    assert max(shallow) <= 2


def test_material_for_depth_lucky_roll_reaches_higher() -> None:
    import random
    from classes.game_config import LootMaterials
    from classes.item_loader import material_for_depth
    window = LootMaterials(power_per_depth=1.0, below=4, above=1, lucky_chance=1.0, lucky_bonus=4)
    rng = random.Random(2)
    powers = {material_for_depth(1, rng, window=window).power for _ in range(300)}
    assert max(powers) == 6 and min(powers) == 1


def test_material_for_depth_past_the_top_uses_the_strongest() -> None:
    import random
    from classes.game_config import LootMaterials
    from classes.item_loader import all_materials, material_for_depth
    window = LootMaterials(power_per_depth=1.0, below=0, above=0, lucky_chance=0.0, lucky_bonus=0)
    best = max(m.power for m in all_materials)
    assert material_for_depth(100, random.Random(1), window=window).power == best


def test_material_for_depth_without_a_window_draws_any() -> None:
    import random
    from classes.item_loader import all_materials, material_for_depth
    rng = random.Random(3)
    from classes.game_config import GameConfig
    from unittest.mock import patch
    from classes import game_config
    with patch.object(game_config, 'GAME_CONFIG', GameConfig()):
        powers = {material_for_depth(1, rng).power for _ in range(400)}
    assert powers == {m.power for m in all_materials}


def test_forge_equipment_with_depth_uses_the_window() -> None:
    import random
    from classes.game_config import GAME_CONFIG
    from classes.item_loader import all_equipment, forge_equipment
    assert GAME_CONFIG.loot_materials is not None
    _, high = GAME_CONFIG.loot_materials.power_range(1, lucky=True)
    run_rng.seed(9)
    items = [forge_equipment(all_equipment[0], depth=1) for _ in range(100)]
    assert all(i.stat_boost <= high for i in items)


def test_game_drops_follow_the_level(minimal_game: Game) -> None:
    import random
    from classes.item import Equipment
    from classes.game_config import GAME_CONFIG
    assert GAME_CONFIG.loot_materials is not None
    minimal_game.dungeon_level = 1
    _, high = GAME_CONFIG.loot_materials.power_range(1, lucky=True)
    run_rng.seed(11)
    found = [minimal_game.create_random_item() for _ in range(300)]
    gear = [i for i in found if isinstance(i, Equipment)]
    assert gear and all(i.stat_boost <= high for i in gear)

"""Tests for item_loader.py — the effect types and materials by depth."""
from __future__ import annotations

from classes import rng as run_rng

import pytest

from classes.game import Game

from classes.entity import Entity
from classes.item_loader import LIGHT_DURATION, LIGHT_SIGHT_BONUS, create_effect


@pytest.fixture
def player() -> Entity:
    e = Entity(0, 0, '@', 'TestPlayer', 100, 0, 0)
    e.mana = 5.0
    e.max_mana = 20.0
    e.hunger = 80
    e.poisoned = True
    return e


# ---------------------------------------------------------------------------
# create_effect
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("effect,value,attr,before,after", [
    ('heal', 30, 'health', 50.0, 80.0),
    ('heal', 50, 'health', 90.0, 100.0),  # capped at max_health
    ('restore_mana', 8, 'mana', 5.0, 13.0),
    ('restore_mana', 10, 'mana', 18.0, 20.0),  # capped at max_mana
    ('satiate', 30, 'hunger', 80, 50),
    ('satiate', 50, 'hunger', 10, 0),
    ('poison', 15, 'health', 80.0, 65.0),
    ('poison', 100, 'health', 5.0, 0.0),
    ('damage', 25, 'health', 100.0, 75.0),
])
def test_effect_changes_a_gauge(
        player: Entity, effect: str, value: int, attr: str, before: float, after: float) -> None:
    setattr(player, attr, before)
    create_effect(effect, value, None)(player)
    assert getattr(player, attr) == after


@pytest.mark.parametrize("stat", [
    'strength', 'dexterity', 'constitution', 'intelligence', 'speed', 'charisma',
])
def test_boost_effect_boosts_its_own_stat(player: Entity, stat: str) -> None:
    create_effect(f'boost_{stat}', 5, 10)(player)
    assert list(player.status_comp.boosts) == [stat]
    boost = player.status_comp.boosts[stat]
    assert (boost['value'], boost['duration']) == (5, 10)


def test_get_stat_includes_boost(player: Entity) -> None:
    base = player.strength
    create_effect('boost_strength', 4, 5)(player)
    assert player.get_stat('strength') == base + 4


def test_cure_poison_effect(player: Entity) -> None:
    assert player.poisoned is True
    create_effect('cure_poison', None, None)(player)
    assert player.poisoned is False


def test_light_effect_uses_its_default_bonus_and_duration(player: Entity) -> None:
    create_effect('light', None, None)(player)
    boost = player.status_comp.boosts['light']
    assert (boost['value'], boost['duration']) == (LIGHT_SIGHT_BONUS, LIGHT_DURATION)


def test_unknown_effect_names_itself(player: Entity) -> None:
    assert 'nonexistent_effect' in create_effect('nonexistent_effect', 10, 5)(player)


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


def test_game_drops_follow_the_level(minimal_game: Game) -> None:
    from classes.item import Equipment
    from classes.game_config import GAME_CONFIG
    assert GAME_CONFIG.loot_materials is not None
    minimal_game.dungeon_level = 1
    _, high = GAME_CONFIG.loot_materials.power_range(1, lucky=True)
    run_rng.seed(11)
    found = [minimal_game.create_random_item() for _ in range(300)]
    gear = [i for i in found if isinstance(i, Equipment)]
    assert gear and all(i.stat_boost <= high for i in gear)

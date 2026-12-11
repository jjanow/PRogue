"""Tests for monster_loader.py — template loading and loot creation."""
import json
from pathlib import Path

from classes import rng as run_rng

import pytest

from classes.game import Game
from classes.item import Equipment, Item
from classes.monster_loader import MonsterTemplate, load_monsters


@pytest.fixture(autouse=True)
def seed_random():
    run_rng.seed(42)


class TestLoadMonsters:
    def test_returns_non_empty_list(self):
        monsters = load_monsters()
        assert len(monsters) > 0

    def test_all_items_are_monster_templates(self):
        monsters = load_monsters()
        assert all(isinstance(m, MonsterTemplate) for m in monsters)

    def test_each_template_has_required_fields(self):
        for m in load_monsters():
            assert isinstance(m.name, str) and m.name, f"Missing name: {m}"
            assert isinstance(m.xp, (int, float)), f"Bad xp: {m.name}"
            assert isinstance(m.gold, (int, float)), f"Bad gold: {m.name}"
            assert isinstance(m.item_names, list), f"Bad items: {m.name}"
            assert isinstance(m.challenge_rating, (int, float)), f"Bad CR: {m.name}"
            assert isinstance(m.archetype, str), f"Bad archetype: {m.name}"

    def test_challenge_ratings_are_positive(self):
        for m in load_monsters():
            assert m.challenge_rating > 0, f"{m.name} has non-positive CR"

    def test_xp_rewards_are_non_negative(self):
        for m in load_monsters():
            assert m.xp >= 0, f"{m.name} has negative XP"

    def test_archetypes_are_known_strings(self):
        known = {'humanoid', 'animal', 'undead', 'construct', 'abomination',
                 'unknown'}
        for m in load_monsters():
            assert m.archetype in known, f"Unexpected archetype: {m.archetype}"


class TestMonsterTemplateLoot:
    def test_create_loot_returns_list(self):
        monsters = load_monsters()
        for m in monsters:
            loot = m.create_loot()
            assert isinstance(loot, list), f"{m.name}.create_loot() not a list"

    def test_no_items_produces_empty_loot(self):
        template = MonsterTemplate('Ghost', 50, 0, [], 1.0, 'undead')
        assert template.create_loot() == []

    def test_equipment_loot_gets_material_applied(self):
        # Use a monster whose loot list contains a known equipment item name.
        # If any loaded monster has an equipment item in loot, verify material name.
        monsters = [m for m in load_monsters() if m.item_names]
        if not monsters:
            pytest.skip("No monsters with loot defined")

        run_rng.seed(0)
        for m in monsters:
            loot = m.create_loot()
            for item in loot:
                if isinstance(item, Equipment):
                    # Equipment should have a material name prepended
                    assert ' ' in item.name, f"No material in name: {item.name}"
                    assert item.material_type is not None
                    break
            else:
                continue
            break

    def test_consumable_loot_is_item_not_equipment(self):
        monsters = load_monsters()
        for m in monsters:
            loot = m.create_loot()
            for item in loot:
                if not isinstance(item, Equipment):
                    # Non-equipment loot should be an Item
                    assert isinstance(item, Item)
                    break

    def test_unknown_item_name_produces_placeholder(self):
        template = MonsterTemplate('Ghost', 0, 0, ['NonexistentItem999'], 1.0, 'undead')
        loot = template.create_loot()
        assert len(loot) == 1
        assert loot[0].name == 'NonexistentItem999'


class TestCasterMana:
    def _load_one(self, tmp_path: Path, entry: dict[str, object]) -> MonsterTemplate:
        (tmp_path / 'm.json').write_text(json.dumps([entry]))
        return load_monsters(str(tmp_path))[0]

    def test_mana_field_is_loaded(self, tmp_path: Path) -> None:
        t = self._load_one(tmp_path, {'name': 'Hexer', 'challenge_rating': 2, 'archetype': 'humanoid',
                                      'spells': ['magic_missile'], 'mana': 12})
        assert t.mana == 12

    def test_mana_defaults_to_none(self, tmp_path: Path) -> None:
        t = self._load_one(tmp_path, {'name': 'Hexer', 'challenge_rating': 2, 'archetype': 'humanoid',
                                      'spells': ['magic_missile']})
        assert t.mana is None

    def test_spawned_caster_uses_fixed_mana(self, minimal_game: Game) -> None:
        t = MonsterTemplate('Hexer', 0, 0, [], 3.0, 'humanoid', mana=9)
        t.abilities.spells = ['magic_missile']
        enemy = minimal_game._make_enemy_from_template(t, 5, 5)  # pyright: ignore[reportPrivateUsage]
        assert enemy.max_mana == enemy.mana == 9
        assert enemy.intelligence == 8 + enemy.level  # Int (spell power) still follows the level

    def test_lich_has_a_small_pool_and_no_frost_ray(self) -> None:
        # Chunk 21: frost ray (a beam at any range) and a 41-mana pool made the Lich deal ~60 damage per fight
        lich = next(m for m in load_monsters() if m.name == 'Lich')
        assert lich.mana == 20
        assert 'frost_ray' not in lich.abilities.spells

    def test_arcane_sentinel_has_no_frost_ray_and_a_small_pool(self) -> None:
        # Chunk 21: a level 4 beam was too strong for a CR 3.5 monster met at depths 6-8, and its
        # default 32-mana pool let Magic Missile alone deal ~35 damage per fight
        sentinel = next(m for m in load_monsters() if m.name == 'Arcane Sentinel')
        assert sentinel.abilities.spells == ['magic_missile']
        assert sentinel.mana == 6

    def test_mind_flayer_spawns_with_magic_missile_and_limited_mana(self, minimal_game: Game) -> None:
        template = next(m for m in load_monsters() if m.name == 'Mind Flayer')
        enemy = minimal_game._make_enemy_from_template(template, 5, 5)  # pyright: ignore[reportPrivateUsage]
        assert enemy.abilities.spells == ['magic_missile']
        assert enemy.max_mana == enemy.mana == 12

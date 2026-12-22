"""Tests for monster_loader.py — template loading and loot creation."""
import json
from pathlib import Path

from classes import rng as run_rng

import pytest

from classes.game import Game
from classes.item import Equipment
from classes.monster_loader import MonsterTemplate, load_monsters


@pytest.fixture(autouse=True)
def seed_random():
    run_rng.seed(42)


class TestLoadMonsters:
    def test_shipped_monsters_have_usable_ratings_rewards_and_archetypes(self):
        known = {'humanoid', 'animal', 'undead', 'construct', 'abomination', 'unknown'}
        monsters = load_monsters()
        assert monsters
        for m in monsters:
            assert m.name
            assert m.challenge_rating > 0, f"{m.name} has non-positive CR"
            assert m.xp >= 0, f"{m.name} has negative XP"
            assert m.archetype in known, f"{m.name}: unexpected archetype {m.archetype}"


class TestMonsterTemplateLoot:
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

    def test_spawned_caster_uses_fixed_mana(self, minimal_game: Game) -> None:
        t = MonsterTemplate('Hexer', 0, 0, [], 3.0, 'humanoid', mana=9)
        t.abilities.spells = ['magic_missile']
        enemy = minimal_game._make_enemy_from_template(t, 5, 5)  # pyright: ignore[reportPrivateUsage]
        assert enemy.max_mana == enemy.mana == 9
        assert enemy.intelligence == 8 + enemy.level  # Int (spell power) still follows the level

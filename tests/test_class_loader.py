"""Tests for classes/class_loader.py: loading data/classes.json and applying a class to a new player."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from classes import class_loader as cl
from classes import morgue
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment
from classes.race_loader import all_races
from classes.save_manager import SaveManager, migrate_class
from classes.skill_system import SETTINGS as SKILL_SETTINGS, SKILL_CONFIG
from classes.spell_system import SPELLS, max_mana_for
from classes.systems.status_system import STATUS_CONFIG


def _write(tmp_path: Path, data: dict[str, Any]) -> str:
    path = tmp_path / "classes.json"
    path.write_text(json.dumps(data))
    return str(path)


def _one_class(**overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": "Tester", "description": "d", "kit": ["Crude Dagger", {"name": "Health Potion", "count": 2}],
        "skills": {"Daggers": 1}, "aptitudes": {"Daggers": 0.5}, "spells": ["magic_missile"],
        "bonuses": {"strength": 1}, "gold": 5,
    }
    entry.update(overrides)
    return {"free_skill_picks": 2, "classes": [entry]}


def _new_player(cls: cl.CharacterClass, race_spells: list[str] | None = None,
                free: list[str] | None = None, intelligence: int = 10) -> Entity:
    player = Entity(5, 5, '@', 'Hero', 100, 0, 0)
    player.initialize_player(seed=7)
    player.intelligence = intelligence
    cl.apply_class(player, cls, race_spells or [], free or [])
    return player


def _cls(name: str) -> cl.CharacterClass:
    found = cl.get_class(name)
    assert found is not None
    return found


def _equipped(player: Entity) -> dict[str, Equipment]:
    return {slot['name']: slot['item'] for slot in player.equipment.values() if slot['item'] is not None}


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------

class TestLoader:
    def test_valid_file(self, tmp_path: Path) -> None:
        config = cl.load_class_config(_write(tmp_path, _one_class()))
        assert config.free_skill_picks == 2
        tester = config.get("Tester")
        assert tester is not None
        assert tester.kit == (cl.KitEntry("Crude Dagger"), cl.KitEntry("Health Potion", 2))
        assert tester.skill_values == {"Daggers": 100}  # "skills" gives ranks
        assert tester.aptitudes == {"Daggers": 0.5}
        assert tester.spells == ("magic_missile",)
        assert tester.bonuses == {"strength": 1}
        assert tester.gold == 5
        assert tester.mana_regen_bonus == 0
        assert config.get("Nobody") is None

    @pytest.mark.parametrize("override", [
        {"skills": {"Fire Magic": 1}},
        {"aptitudes": {"Pickpocket": 0.5}},
        {"skills": {"Swords": 0}},
        {"skills": {"Swords": 99}},
        {"aptitudes": {"Swords": 0}},
        {"spells": ["no_such_spell"]},
        {"kit": ["Crude Lightsaber"]},
        {"kit": ["Mithril Potato"]},
        {"kit": [{"name": "Arrow", "count": 0}]},
        {"bonuses": {"luck": 2}},
        {"mana_regen_bonus": -0.1},
        {"skills": {"Daggers": 11}},
        {"skill_values": {"Daggers": 100}},  # also in "skills"
        {"skill_values": {"Swords": 1001}},
        {"mana_regen_bonus": "NaN"},
    ])
    def test_validation_errors(self, tmp_path: Path, override: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            cl.load_class_config(_write(tmp_path, _one_class(**override)))

    def test_duplicate_and_empty(self, tmp_path: Path) -> None:
        data = _one_class()
        data["classes"].append(dict(data["classes"][0]))
        with pytest.raises(ValueError):
            cl.load_class_config(_write(tmp_path, data))
        with pytest.raises(ValueError):
            cl.load_class_config(_write(tmp_path, {"classes": []}))
        with pytest.raises(ValueError):
            cl.load_class_config(_write(tmp_path, {**_one_class(), "free_skill_picks": -1}))

    def test_skill_values_beside_ranks(self, tmp_path: Path) -> None:
        tester = cl.load_class_config(_write(tmp_path, _one_class(skill_values={"Swords": 150}))).get("Tester")
        assert tester is not None and tester.skill_values == {"Swords": 150, "Daggers": 100}


class TestKitItems:
    def test_material_and_bare_template_names(self) -> None:
        (sword, _), = cl.make_kit_items(cl.KitEntry("Dark Iron Arming Sword"))
        assert isinstance(sword, Equipment) and sword.name == "Dark Iron Arming Sword"
        (bare, _), = cl.make_kit_items(cl.KitEntry("Dagger"))
        assert bare.name == f"{cl.starter_material().name} Dagger"
        assert not cl.kit_item_exists("Dark Iron")

    def test_equipment_is_plain_and_known(self) -> None:
        pieces = cl.make_kit_items(cl.KitEntry("Crude Dagger", 3))
        assert len(pieces) == 3 and len({id(p) for p, _ in pieces}) == 3
        for piece, count in pieces:
            assert isinstance(piece, Equipment) and count == 1
            assert piece.enchantment == 0 and not piece.cursed
            assert piece.enchant_known and piece.curse_known

    def test_consumables_and_ammo(self) -> None:
        (potion, n), = cl.make_kit_items(cl.KitEntry("Health Potion", 2))
        assert potion.name == "Health Potion" and n == 2
        (arrows, k), = cl.make_kit_items(cl.KitEntry("Arrow", 30))
        assert arrows.is_ammo and arrows.quantity == 30 and k == 30
        with pytest.raises(ValueError):
            cl.make_kit_items(cl.KitEntry("Nothing"))


# ----------------------------------------------------------------------
# Applying a class
# ----------------------------------------------------------------------

class TestApplyClass:
    @pytest.mark.parametrize("cls", cl.all_classes, ids=lambda c: c.name)
    def test_every_class(self, cls: cl.CharacterClass) -> None:
        player = _new_player(cls)
        assert player.player_class == cls.name
        assert player.money == cls.gold
        for skill, value in cls.skill_values.items():
            assert player.skills.values[skill] == value
        assert player.skills.aptitudes == cls.aptitudes
        assert player.known_spells == list(cls.spells)
        # Every kit piece is carried or worn, and every carried kind is known.
        names = [p.name for p in _equipped(player).values()] + [i.name for i in player.inventory]
        for entry in cls.kit:
            assert entry.name in names
        ident = player.identification
        assert ident is not None
        for item in player.inventory:
            assert ident.is_fully_known(item)
        for piece in _equipped(player).values():
            assert piece.enchantment == 0 and not piece.cursed and ident.is_fully_known(piece)
        food = {name: player.inventory.get(next(i for i in player.inventory if i.name == name), 0)
                for name in STATUS_CONFIG.starting_food}
        assert food == dict(STATUS_CONFIG.starting_food)

    def test_default_kit_replaced(self) -> None:
        player = _new_player(_cls("Cleric"))
        assert "Health Potion" not in {i.name for i in player.inventory}
        ident = player.identification
        assert ident is not None
        potion = next(i for i in player.inventory if i.name == "Minor Mana Potion")
        assert ident.is_kind_known(potion)
        assert len(ident.known) == 2  # Cure Light Wounds and Minor Mana Potion only

    def test_ranger_quiver(self, minimal_game: Game) -> None:
        player = minimal_game.player
        player.initialize_player(seed=3)
        cl.apply_class(player, _cls("Ranger"))
        launcher = minimal_game.missile_weapon()
        assert launcher is not None and launcher.launches == "arrow"
        quiver = minimal_game.quiver()
        assert quiver is not None
        ammo, count = quiver
        assert ammo.ammo_type == launcher.launches and count == 40

    def test_rogue_dual_wields(self) -> None:
        player = _new_player(_cls("Rogue"))
        eq = _equipped(player)
        assert eq['weapon'].skill == "Daggers" and eq['shield'].skill == "Daggers"
        assert player.offhand_weapon is eq['shield']
        for skill in ("Stealth", "Backstab", "Lockpicking"):
            assert player.skills.values[skill] >= 200

    def test_mage_can_cast_from_turn_one(self) -> None:
        player = _new_player(_cls("Mage"), intelligence=1)
        assert player.max_mana == max_mana_for(1, 1)
        cheapest = min(SPELLS[s].mana_cost for s in player.known_spells)
        assert player.mana >= 2 * cheapest
        assert player.skills.aptitudes["Evocation"] < 1 < player.skills.aptitudes["Swords"]

    def test_race_and_class_spells_union(self) -> None:
        elf = next(r for r in all_races if r.name == "Elf")
        player = _new_player(_cls("Mage"), race_spells=elf.spells)
        assert player.known_spells == ["magic_missile", "blink", "mage_armour"]
        gnome = next(r for r in all_races if r.name == "Gnome")
        player = _new_player(_cls("Cleric"), race_spells=gnome.spells)
        assert player.known_spells == ["minor_healing"]
        player = _new_player(_cls("Warrior"), race_spells=gnome.spells)
        assert player.known_spells == ["minor_healing"]

    def test_free_picks(self) -> None:
        mage = _cls("Mage")
        player = _new_player(mage, free=["First Aid", "Evocation"])
        assert player.skills.values["First Aid"] == SKILL_SETTINGS.starting_value
        assert player.skills.values["Evocation"] == mage.skill_values["Evocation"]
        assert player.skills.learns

    def test_free_pick_options_and_random(self) -> None:
        rogue = _cls("Rogue")
        options = cl.free_pick_options(rogue)
        assert not set(options) & set(rogue.skill_values)
        assert len(options) == len(SKILL_CONFIG.skills) - len(rogue.skill_values)
        picks = cl.random_free_picks(rogue, random.Random(4))
        assert len(picks) == cl.CLASS_CONFIG.free_skill_picks and set(picks) <= set(options)

    def test_bonuses(self) -> None:
        mage = _cls("Mage")
        stats = {"intelligence": 10, "willpower": 1, "strength": 1}
        assert cl.apply_class_bonuses(stats, mage) == {"intelligence": 12, "willpower": 2, "strength": 1}
        assert cl.apply_class_bonuses({"strength": 1}, cl.CharacterClass("X", bonuses={"strength": -3})) == {"strength": 1}


# ----------------------------------------------------------------------
# Saves and run records
# ----------------------------------------------------------------------

class TestClassSaves:
    def test_round_trip(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        cl.apply_class(minimal_game.player, _cls("Rogue"))
        SaveManager(save_dir=str(tmp_path)).save_game(minimal_game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.player.player_class == "Rogue"
        assert loaded.player.skills == minimal_game.player.skills

    def test_migrate(self) -> None:
        data: dict[str, Any] = {'version': '2.8', 'player': {'skills': {'points': 2}}}
        migrate_class(data)
        assert data['player'] == {'skills': {'points': 2}, 'player_class': ''}
        current: dict[str, Any] = {'version': '2.9', 'player': {'player_class': 'Mage'}}
        migrate_class(current)
        assert current['player'] == {'player_class': 'Mage'}

    def test_old_save_loads(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        minimal_game.player.skills.values = {"Swords": 200}
        SaveManager(save_dir=str(tmp_path)).save_game(minimal_game, 1)
        path = tmp_path / "save_1.json"
        data = json.loads(path.read_text())
        data['version'] = '2.8'
        del data['player']['player_class']
        skills = data['player']['skills']
        skills['ranks'] = {name: value // 100 for name, value in skills.pop('values').items()}
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.player.player_class == ""
        assert loaded.player.skills.values == {"Swords": 200}

    def test_end_run_records_class(self, minimal_game: Game) -> None:
        minimal_game.player.player_class = "Cleric"
        minimal_game.end_run(victory=False)
        assert minimal_game.morgue_path
        assert "Class:     Cleric" in Path(minimal_game.morgue_path).read_text(encoding="utf-8")
        rows = json.loads(Path(morgue.SCORES_PATH).read_text(encoding="utf-8"))
        assert rows[0]["class"] == "Cleric"

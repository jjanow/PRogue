"""Skills (classes/skill_system.py): data, rank gain, points and every hook's numbers."""
from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from classes import skill_system as sk
from classes.combat_system import CombatSystem
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment
from classes.item_loader import all_equipment, forge_equipment, all_materials, weapon_skill_for
from classes.keybindings_loader import load_keybindings
from classes.save_manager import SAVE_VERSION, SKILLS_SAVE_VERSION, SaveManager, migrate_skills
from classes.spell_system import SPELLS, get_spell, learn_fail_chance, learn_spell, spell_power
from classes.traps import disarm_chance

def approx(expected: object) -> Any:
    """``pytest.approx`` with a known type (pyright strict)."""
    return cast(Any, pytest).approx(expected)


_DATA = os.path.join(os.path.dirname(__file__), '..', 'data')


def _learner(**ranks: int) -> Entity:
    e = Entity(5, 5, '@', 'Hero', 100, 0, 0)
    e.skills.learns = True
    for name, r in ranks.items():
        e.skills.ranks[name.replace('_', ' ')] = r
    return e


def _weapon(name: str = "Dagger") -> Equipment:
    template = next(t for t in all_equipment if t.name == name)
    return forge_equipment(template, all_materials[0], enchant=False)


class _FixedRandom:
    """Stands in for the ``random`` module in combat: ``random()`` gives ``value`` (0 always
    hits), ``randint`` the low end."""

    def __init__(self, value: float = 0.0) -> None:
        self.value = value

    def random(self) -> float:
        return self.value

    def randint(self, a: int, b: int) -> int:
        return a


# ----------------------------------------------------------------------
# Data
# ----------------------------------------------------------------------

class TestSkillData:
    def test_only_wired_skills(self) -> None:
        names = set(sk.skill_names())
        assert sk.REQUIRED_SKILLS <= names
        assert {"Daggers", "Swords", "Axes", "Blunt Weapons", "Polearms"} <= names
        assert "Pickpocket" not in names and "Fire Magic" not in names

    def test_every_spell_school_has_a_skill(self) -> None:
        for spell in SPELLS.values():
            assert sk.school_skill(spell.school) is not None, spell.school
        assert sk.school_skill("EVOCATION") == "Evocation"

    def test_every_weapon_names_an_existing_skill(self) -> None:
        names = set(sk.skill_names())
        for fname in ('weapons.json', 'missile_weapons.json'):
            with open(os.path.join(_DATA, 'items', fname)) as f:
                for entry in json.load(f):
                    assert entry.get('skill') in names, entry['name']

    def test_weapons_carry_their_skill(self) -> None:
        assert _weapon("Dagger").skill == "Daggers"
        assert _weapon("Javelin").skill == "Thrown Weapons"
        bow = next(t for t in all_equipment if t.launches == 'arrow')
        assert forge_equipment(bow).skill == "Archery"

    def test_skill_survives_dict_round_trip_and_old_dicts_infer_it(self) -> None:
        spear = _weapon("Long Spear")
        data = spear.to_dict()
        assert Equipment.from_dict(data).skill == "Polearms"
        del data['skill']
        assert Equipment.from_dict(data).skill == "Polearms"
        assert weapon_skill_for("Iron Long Spear") == "Polearms"
        assert weapon_skill_for("Nothing Like It") is None

    def test_unknown_setting_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "skills.json"
        skills = [{"name": n} for n in sk.REQUIRED_SKILLS]
        path.write_text(json.dumps({"settings": {"bogus": 1}, "skills": skills}))
        with pytest.raises(ValueError):
            sk.load_skill_config(str(path))
        path.write_text(json.dumps({"settings": {}, "skills": skills[:-1]}))
        with pytest.raises(ValueError):
            sk.load_skill_config(str(path))


# ----------------------------------------------------------------------
# Ranks, practice and points
# ----------------------------------------------------------------------

class TestRanks:
    def test_progress_needed_scales_with_rank_and_multiplier(self) -> None:
        e = _learner()
        base = sk.SETTINGS.progress_per_rank
        assert sk.progress_needed(e, "Swords") == base * 1 * 1.0
        e.skills.ranks["Swords"] = 3
        assert sk.progress_needed(e, "Swords") == base * 4 * 1.0
        e.skills.aptitudes["Swords"] = 0.5
        assert sk.progress_needed(e, "Swords") == base * 4 * 0.5

    def test_practice_raises_rank_with_message(self) -> None:
        e = _learner()
        need = sk.progress_needed(e, "Swords")
        messages: list[str] = []
        for _ in range(int(math.ceil(need / sk.SETTINGS.gains['weapon_hit']))):
            messages += sk.practice(e, "Swords", 'weapon_hit')
        assert sk.rank(e, "Swords") == 1
        assert messages == ["Your Swords skill rises to 1!"]
        assert e.skills.progress["Swords"] == approx(0.0)

    def test_non_learner_and_unknown_skill_gain_nothing(self) -> None:
        monster = Entity(1, 1, 'o', 'Orc', 10, 1, 0)
        assert sk.practice(monster, "Swords", 'weapon_hit') == []
        assert monster.skills.progress == {}
        assert sk.practice(_learner(), "Juggling", 'weapon_hit') == []
        assert sk.practice(_learner(), None, 'weapon_hit') == []

    def test_max_rank_stops_gain(self) -> None:
        e = _learner()
        e.skills.ranks["Stealth"] = sk.SETTINGS.max_rank
        assert sk.practice(e, "Stealth", 'sneak_step') == []
        assert sk.rank(e, "Stealth") == sk.SETTINGS.max_rank

    def test_point_cost_and_spending(self) -> None:
        e = _learner()
        assert sk.point_cost(e, "Swords") == 1
        e.skills.ranks["Swords"] = 3
        assert sk.point_cost(e, "Swords") == 2  # ceil(4 * 1.0 / 2)
        e.skills.aptitudes["Swords"] = 1.5
        assert sk.point_cost(e, "Swords") == 3  # ceil(4 * 1.5 / 2)
        ok, message = sk.spend_points(e, "Swords")
        assert not ok and "costs 3" in message
        e.skills.points = 5
        ok, message = sk.spend_points(e, "Swords")
        assert ok and sk.rank(e, "Swords") == 4 and e.skills.points == 2
        assert message == "Your Swords skill rises to 4!"

    def test_spending_at_max_rank_refused(self) -> None:
        e = _learner()
        e.skills.points = 99
        e.skills.ranks["Axes"] = sk.SETTINGS.max_rank
        ok, _ = sk.spend_points(e, "Axes")
        assert not ok and e.skills.points == 99

    def test_level_up_grants_points_to_learners_only(self) -> None:
        hero = _learner()
        hero.level_up()
        assert hero.skills.points == sk.SETTINGS.points_per_level
        monster = Entity(1, 1, 'o', 'Orc', 10, 1, 0)
        monster.level_up()
        assert monster.skills.points == 0

    def test_starting_skills(self) -> None:
        e = Entity(0, 0, '@', 'Hero', 10, 0, 0)
        sk.apply_starting_skills(e, ["Stealth", "Archery", "Not A Skill"])
        assert e.skills.learns
        assert e.skills.ranks == {"Stealth": sk.SETTINGS.starting_rank, "Archery": sk.SETTINGS.starting_rank}

    def test_dict_round_trip_drops_unknown_skills(self) -> None:
        e = _learner(Swords=3)
        e.skills.progress["Swords"] = 4.5
        e.skills.points = 2
        e.skills.aptitudes["Evocation"] = 0.7
        data = sk.skills_to_dict(e)
        data['ranks']["Fire Magic"] = 2
        other = Entity(0, 0, '@', 'Copy', 10, 0, 0)
        sk.skills_from_dict(other, data)
        assert other.skills == e.skills


# ----------------------------------------------------------------------
# Hooks
# ----------------------------------------------------------------------

class TestHooks:
    def test_stealth_footsteps(self) -> None:
        assert sk.footstep_noise(_learner(), 2.0) == 2.0
        assert sk.footstep_noise(_learner(Stealth=5), 2.0) == approx(2.0 * 0.65)
        assert sk.footstep_noise(_learner(Stealth=10), 2.0) == approx(2.0 * 0.3)

    def test_backstab_multiplier(self) -> None:
        target = Entity(1, 1, 'o', 'Orc', 10, 1, 0)
        target.ai_state.state = 'asleep'
        assert sk.backstab_multiplier(_learner(), target) == 1.0
        assert sk.backstab_multiplier(_learner(Backstab=4), target) == approx(2.0)
        target.ai_state.state = 'idle'
        assert sk.backstab_multiplier(_learner(Backstab=4), target) == approx(2.0)
        target.ai_state.state = 'alert'
        assert sk.backstab_multiplier(_learner(Backstab=4), target) == 1.0

    def test_weapon_skill_bonuses(self) -> None:
        dagger = _weapon("Dagger")
        assert sk.weapon_bonuses(_learner(Daggers=4), dagger) == (4.0, 1.0)
        assert sk.weapon_bonuses(_learner(Swords=4), dagger) == (0.0, 0.0)
        assert sk.weapon_bonuses(_learner(Daggers=4), None) == (0.0, 0.0)

    def test_ranged_bonuses(self) -> None:
        e = _learner(Archery=3, Thrown_Weapons=2)
        assert sk.ranged_bonuses(e, fired=True) == approx((3.0, 0.9))
        assert sk.ranged_bonuses(e, fired=False) == approx((2.0, 0.6))
        assert sk.ranged_bonuses(_learner(), fired=True) == (0.0, 0.0)

    def test_magic_school_lowers_learn_fail_and_raises_power(self) -> None:
        spell = next(s for s in SPELLS.values() if s.school == 'evocation')
        novice, adept = _learner(), _learner(Evocation=5)
        assert sk.learn_fail_reduction(adept, 'evocation') == approx(0.2)
        assert sk.spell_power_bonus(adept, 'evocation') == 7
        assert sk.spell_power_bonus(adept, 'restoration') == 0
        assert sk.spell_power_bonus(_learner(Restoration=5), 'restoration') == 2
        assert learn_fail_chance(10, 3) == approx(0.35)
        assert learn_fail_chance(10, 3, sk.learn_fail_reduction(adept, 'evocation')) == approx(0.15)
        rng_a, rng_b = random.Random(7), random.Random(7)
        assert spell_power(spell, adept, rng_a) == spell_power(spell, novice, rng_b) + 7

    def test_learn_spell_uses_school_rank(self) -> None:
        spell = get_spell(next(iter(SPELLS)))
        assert spell is not None
        reader = _learner(**{sk.school_skill(spell.school) or "": 10})
        novice_chance = learn_fail_chance(reader.intelligence, spell.level)
        adept_chance = learn_fail_chance(reader.intelligence, spell.level, sk.learn_fail_reduction(reader, spell.school))
        assert adept_chance < novice_chance

        class _Roll(random.Random):
            def random(self) -> float:
                return (adept_chance + novice_chance) / 2

        ok, _ = learn_spell(reader, spell, _Roll())
        assert ok  # a novice would have failed this roll

    def test_lockpicking_drives_disarm(self) -> None:
        assert disarm_chance(10, 10, sk.disarm_rank(_learner(Lockpicking=3))) > disarm_chance(10, 10, 0)

    def test_shields_add_defense_only_with_a_shield(self) -> None:
        e = _learner(Shields=4)
        before = e.defense
        shield_template = next(t for t in all_equipment if t.slot == 'shield')
        shield = forge_equipment(shield_template, all_materials[0], enchant=False)
        e.equipment['e']['item'] = shield
        assert e.defense == approx(before + shield.defense_bonus + 2.0)
        assert ("Shields skill", 2.0) in e.defense_breakdown()
        e.equipment['e']['item'] = _weapon("Dagger")
        assert sk.shield_defense(e) == 0.0

    def test_offhand_modifiers(self) -> None:
        assert sk.offhand_modifiers(_learner(Dual_Wielding=1)) == approx((-5.5, 0.44))
        assert sk.offhand_modifiers(_learner(Dual_Wielding=10)) == approx((-1.0, 0.8))

    def test_constitution_shortens_regen_interval(self) -> None:
        tough = _learner()
        tough.constitution = 18
        assert sk.regen_interval(tough) == 8
        tough.constitution = 30
        assert sk.regen_interval(tough) == 7  # the Constitution cut stops at 3
        medic = _learner(First_Aid=10)
        medic.constitution = 22
        assert sk.regen_interval(medic) == 4  # never below the minimum

    def test_first_aid_regen_interval(self) -> None:
        assert sk.regen_interval(_learner()) == 10
        assert sk.regen_interval(_learner(First_Aid=1)) == 9
        assert sk.regen_interval(_learner(First_Aid=5)) == 7
        assert sk.regen_interval(_learner(First_Aid=10)) == 4

    def test_lockpick_and_bash_chances(self) -> None:
        e = _learner(Lockpicking=2)
        assert sk.lockpick_chance(e, depth=5) == approx(0.3 + 0.16 - 0.05)
        weak = _learner()
        weak.strength = 1
        assert sk.bash_chance(weak) == sk.SETTINGS.locks.bash_min > 0
        strong = _learner()
        strong.strength = 20
        assert sk.bash_chance(strong) == approx(0.45)


# ----------------------------------------------------------------------
# Melee integration (CombatSystem.combat)
# ----------------------------------------------------------------------

class TestMeleeSkills:
    def _fight(self, monkeypatch: pytest.MonkeyPatch, attacker: Entity, target: Entity,
               offhand: bool = False) -> tuple[float, list[str]]:
        monkeypatch.setattr('classes.combat_system.random', _FixedRandom())
        messages: list[str] = []
        before = target.health
        CombatSystem.combat(attacker, target, messages, offhand=offhand)
        return before - target.health, messages

    def test_backstab_multiplies_damage_on_sleepers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Unarmed low rolls: 1 + Str 10 * 0.5 + level 1 * 0.5 - 2 = 4.5 raw damage.
        plain, _ = self._fight(monkeypatch, _learner(), self._orc('asleep'))
        stab, messages = self._fight(monkeypatch, _learner(Backstab=4), self._orc('asleep'))
        assert plain == int(4.5)
        assert stab == int(4.5 * 2.0)
        assert any("sneak attack" in m for m in messages)
        awake, _ = self._fight(monkeypatch, _learner(Backstab=4), self._orc('alert'))
        assert awake == plain

    def test_weapon_skill_adds_damage_and_trains(self, monkeypatch: pytest.MonkeyPatch) -> None:
        novice, master = _learner(), _learner(Daggers=4)
        for e in (novice, master):
            e.equipment['a']['item'] = _weapon("Dagger")
        plain, _ = self._fight(monkeypatch, novice, self._orc('alert'))
        skilled, _ = self._fight(monkeypatch, master, self._orc('alert'))
        assert skilled == plain + 1  # +0.25 damage per rank
        assert novice.skills.progress["Daggers"] == sk.SETTINGS.gains['weapon_hit']

    def test_weapon_skill_adds_accuracy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        novice, master = _with_dagger(_learner()), _with_dagger(_learner(Daggers=4))
        target = self._orc('alert')
        weapon = novice.melee_weapon
        assert weapon is not None
        diff = novice.damage + weapon.accuracy_bonus - target.defense
        low = 1 / (1 + math.exp(-diff / 5))
        high = 1 / (1 + math.exp(-(diff + 4.0) / 5))
        roll = (low + high) / 2
        monkeypatch.setattr('classes.combat_system.random', _FixedRandom(roll))
        messages: list[str] = []
        CombatSystem.combat(novice, target, messages)
        CombatSystem.combat(master, target, messages)
        assert "misses" in messages[0] and "hits" in messages[1]

    def test_hit_on_unaware_trains_backstab(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = _learner()
        self._fight(monkeypatch, hero, self._orc('asleep'))
        assert hero.skills.progress["Backstab"] == sk.SETTINGS.gains['backstab_hit']

    def test_offhand_attack_uses_offhand_weapon_and_share(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = _learner(Dual_Wielding=9)
        hero.level = 2  # whole-number raw damage
        hero.equipment['e']['item'] = _weapon("Dagger")
        assert hero.offhand_weapon is not None
        dealt, messages = self._fight(monkeypatch, hero, self._orc('alert'), offhand=True)
        plain = _with_dagger(_learner())
        plain.level = 2
        main, _ = self._fight(monkeypatch, plain, self._orc('alert'))
        assert dealt == max(1, int(main * 0.76))
        assert any("off hand" in m for m in messages)
        assert hero.skills.progress["Dual Wielding"] == sk.SETTINGS.gains['offhand_hit']

    def _shielded_hero(self) -> Entity:
        hero = _learner()
        shield_template = next(t for t in all_equipment if t.slot == 'shield')
        hero.equipment['e']['item'] = forge_equipment(shield_template, all_materials[0], enchant=False)
        return hero

    def test_shield_wearer_trains_shields_on_a_blocked_attack(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = self._shielded_hero()
        monkeypatch.setattr('classes.combat_system.random', _FixedRandom(1.0))  # always misses
        CombatSystem.combat(self._orc('alert'), hero, [])
        assert hero.skills.progress["Shields"] == sk.SETTINGS.gains['shield_block']

    def test_a_hit_does_not_train_shields(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = self._shielded_hero()
        self._fight(monkeypatch, self._orc('alert'), hero)
        assert hero.skills.progress.get("Shields", 0) == 0

    def test_monsters_never_backstab(self, monkeypatch: pytest.MonkeyPatch) -> None:
        orc = self._orc('alert')
        hero = _learner()
        assert hero.ai_state.state == 'idle'
        _, messages = self._fight(monkeypatch, orc, hero)
        assert not any("sneak attack" in m for m in messages)

    @staticmethod
    def _orc(state: str) -> Entity:
        orc = Entity(6, 5, 'o', 'Orc', 500, 1, 0)
        orc.ai_state.state = state
        return orc


def _with_dagger(e: Entity) -> Entity:
    e.equipment['a']['item'] = _weapon("Dagger")
    return e


# ----------------------------------------------------------------------
# Dual Wielding equip rules
# ----------------------------------------------------------------------

class TestDualWieldEquip:
    def test_second_light_weapon_goes_to_offhand_with_the_skill(self) -> None:
        hero = _with_dagger(_learner(Dual_Wielding=1))
        second = _weapon("Stiletto")
        hero.add_item(second)
        hero.equip_item(second)
        assert hero.offhand_weapon is second
        assert hero.melee_weapon is not None and hero.melee_weapon is not second

    def test_without_the_skill_it_replaces_the_main_weapon(self) -> None:
        hero = _with_dagger(_learner())
        second = _weapon("Stiletto")
        hero.add_item(second)
        hero.equip_item(second)
        assert hero.melee_weapon is second and hero.offhand_weapon is None
        assert "Cannot equip" in hero.equip(_weapon("Dirk"), 'e')

    def test_heavy_weapons_stay_out_of_the_off_hand(self) -> None:
        hero = _with_dagger(_learner(Dual_Wielding=5))
        claymore = _weapon("Claymore")
        assert not sk.is_one_handed(claymore)
        hero.add_item(claymore)
        hero.equip_item(claymore)
        assert hero.offhand_weapon is None and hero.melee_weapon is claymore

    def test_explicit_offhand_equip(self) -> None:
        hero = _with_dagger(_learner(Dual_Wielding=1))
        dirk = _weapon("Dirk")
        hero.add_item(dirk)
        assert "shield slot" in hero.equip(dirk, 'e')
        assert hero.offhand_weapon is dirk


# ----------------------------------------------------------------------
# Game integration
# ----------------------------------------------------------------------

class TestGameSkills:
    def test_stealth_lowers_footstep_noise(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        game.player.skills.ranks["Stealth"] = 5
        game.noise_events = []
        captured: list[tuple[int, int, float]] = []
        game.emit_noise = lambda x, y, level: captured.append((x, y, level))  # type: ignore[method-assign]
        game.player_move_or_attack(1, 0)
        assert captured[0][2] == approx(2.0 * 0.65)

    def test_sneaking_past_a_sleeper_trains_stealth(self, minimal_game: Game) -> None:
        game = minimal_game
        game.player.skills.learns = True
        orc = Entity(10, 5, 'o', 'Orc', 10, 1, 0)
        orc.ai_state.state = 'asleep'
        orc.stats.perception = 0
        game.enemies = [orc]
        game.update_fov()
        game.visible[5][10] = True
        game.player_move_or_attack(1, 0)
        assert orc.ai_state.state == 'asleep'  # Perception 0 hears nothing
        assert game.player.skills.progress.get("Stealth", 0) == sk.SETTINGS.gains['sneak_step']

    def test_offhand_swing_in_game_combat(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        hero.skills.ranks["Dual Wielding"] = 3
        hero.equipment['e']['item'] = _weapon("Dirk")
        orc = Entity(6, 4, 'o', 'Orc', 500, 1, 0)
        orc.ai_state.state = 'alert'
        game.enemies = [orc]
        monkeypatch.setattr('classes.combat_system.random', _FixedRandom())
        game.combat(hero, orc)
        assert any("off hand" in m for m in game.messages)

    def _fake_ranged(self, game: Game, monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
        seen: dict[str, float] = {}

        def fake(attacker: Entity, defender: Entity, damage: dict[str, int], distance: int,
                 messages: list[str], projectile: str, accuracy_bonus: float = 0,
                 damage_bonus: float = 0, skill_damage: float = 0,
                 weapon: Equipment | None = None) -> tuple[bool, bool]:
            seen['acc'], seen['dmg'], seen['skill_dmg'] = accuracy_bonus, damage_bonus, skill_damage
            return True, False

        monkeypatch.setattr(game.combat_system, 'ranged_attack', fake)
        game.enemies = [Entity(8, 4, 'o', 'Orc', 500, 1, 0)]
        return seen

    def test_firing_uses_and_trains_archery(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        from classes.item_loader import all_ammo, create_ammo
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        bow = forge_equipment(next(t for t in all_equipment if t.launches == 'arrow'), all_materials[0], enchant=False)
        hero.equipment['b']['item'] = bow
        arrows = create_ammo(next(a for a in all_ammo if a.ammo_type == 'arrow'))
        hero.add_item(arrows, 5)
        seen = self._fake_ranged(game, monkeypatch)
        game._fire_at(8, 4)  # pyright: ignore[reportPrivateUsage]
        plain = dict(seen)
        hero.skills.ranks["Archery"] = 3
        game._fire_at(8, 4)  # pyright: ignore[reportPrivateUsage]
        assert seen['acc'] == approx(plain['acc'] + 3.0)
        assert seen['dmg'] == plain['dmg']  # the launcher's bonus, unchanged
        assert (plain['skill_dmg'], seen['skill_dmg']) == (0, approx(0.9))
        assert hero.skills.progress["Archery"] == 2 * sk.SETTINGS.gains['ranged_hit']  # two hits

    def test_throwing_uses_and_trains_thrown_weapons(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        hero.skills.ranks["Thrown Weapons"] = 2
        seen = self._fake_ranged(game, monkeypatch)
        javelin = _weapon("Javelin")
        hero.add_item(javelin)
        game._throw_at(javelin, 8, 4)  # pyright: ignore[reportPrivateUsage]
        assert seen == {'acc': 2.0 + javelin.attack_accuracy, 'dmg': javelin.damage_bonus,
                        'skill_dmg': approx(0.6)}
        assert hero.skills.progress["Thrown Weapons"] == sk.SETTINGS.gains['thrown_hit']

    def test_disarm_uses_and_trains_lockpicking(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        from classes.traps import TRAP_CONFIG, Trap, attempt_disarm, trap_type
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        kind = TRAP_CONFIG.default_type
        difficulty = trap_type(kind).difficulty
        dex = hero.get_stat('dexterity')
        novice, adept = disarm_chance(dex, difficulty, 0), disarm_chance(dex, difficulty, 3)
        assert adept > novice
        monkeypatch.setattr('classes.traps.random.random', lambda: (novice + adept) / 2)
        trap = Trap(6, 4, kind, hidden=False)
        game.traps = [trap]
        hero.skills.ranks["Lockpicking"] = 3
        assert attempt_disarm(game, trap)
        assert hero.skills.progress["Lockpicking"] == sk.SETTINGS.gains['disarm_attempt']
        hero.skills.ranks["Lockpicking"] = 0
        game.traps = [trap]
        assert not attempt_disarm(game, trap)

    def test_first_aid_heals_sooner(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        hero = game.player
        hero.skills.learns = True
        hero.health = hero.max_health - 5
        game.turn_count = 8
        game.process_turn()  # turn 9: nothing at rank 0
        assert hero.health == hero.max_health - 5
        hero.skills.ranks["First Aid"] = 1
        game.turn_count = 8
        game.process_turn()  # turn 9: every 9 turns at rank 1
        assert hero.health == hero.max_health - 4
        assert hero.skills.progress["First Aid"] == sk.SETTINGS.gains['first_aid_heal']

    def test_casting_trains_the_school(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        hero = game.player
        hero.skills.learns = True
        spell = get_spell('minor_healing')
        assert spell is not None
        hero.mana = hero.max_mana = 50
        game.cast_spell(spell, (hero.x, hero.y))
        assert hero.skills.progress["Restoration"] == sk.SETTINGS.gains['spell_cast']

    def test_strong_lockpicker_bashes_when_picking_is_hopeless(self, minimal_game: Game) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.ranks["Lockpicking"] = 1
        hero.dexterity, hero.strength = 1, 20
        game.dungeon_level = 20
        game.map[4][6] = '+'
        game.locked_doors = {(6, 4)}
        game.try_locked_door(6, 4)
        assert any("throw your weight" in m for m in game.messages)

    def test_skill_screen_spends_points(self, minimal_game: Game) -> None:
        game = minimal_game
        game.player.skills.points = 1
        game.open_skill_screen()
        index = sk.skill_names().index("Stealth")
        game.handle_input(ord('a') + index)
        assert game.skills_mode
        assert sk.rank(game.player, "Stealth") == 1 and game.player.skills.points == 0
        header, lines = game.renderer.skill_screen_lines()
        assert "Unspent points: 0" in header
        assert lines[index].startswith(f"{chr(97 + index)}) Stealth") and "rank  1" in lines[index]
        game.handle_input(27)
        assert not game.skills_mode

    def test_skills_key_is_bound(self) -> None:
        assert ord('S') in load_keybindings().skills


# ----------------------------------------------------------------------
# Saves
# ----------------------------------------------------------------------

class TestSkillSaves:
    def test_version(self) -> None:
        assert SKILLS_SAVE_VERSION == '2.8'
        assert tuple(map(int, SAVE_VERSION.split('.'))) >= (2, 8)

    def test_round_trip(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = minimal_game
        game.player.skills.ranks = {"Stealth": 3, "Swords": 1}
        game.player.skills.progress = {"Stealth": 5.5}
        game.player.skills.points = 4
        game.player.skills.aptitudes = {"Evocation": 0.8}
        SaveManager(save_dir=str(tmp_path)).save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.player.skills == game.player.skills

    def test_migrate_old_save(self) -> None:
        data: dict[str, Any] = {
            'version': '2.7', 'player': {'level': 4}, 'game_state': {},
            'level_cache': [{'depth': 1}],
        }
        migrate_skills(data)
        skills = data['player']['skills']
        assert skills['ranks'] == {} and skills['learns'] is True
        assert skills['points'] == 3 * sk.SETTINGS.points_per_level
        assert data['game_state']['locked_doors'] == []
        assert data['level_cache'][0]['locked_doors'] == []

    def test_current_save_not_migrated(self) -> None:
        data: dict[str, Any] = {'version': '2.8', 'player': {'skills': {'points': 7}}, 'game_state': {}}
        migrate_skills(data)
        assert data['player']['skills'] == {'points': 7}

    def test_old_save_loads(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = minimal_game
        game.player.level = 3
        SaveManager(save_dir=str(tmp_path)).save_game(game, 1)
        path = tmp_path / "save_1.json"
        data = json.loads(path.read_text())
        data['version'] = '2.7'
        del data['player']['skills']
        del data['game_state']['locked_doors']
        for slot in data['player']['equipment'].values():
            if slot.get('item'):
                slot['item'].pop('skill', None)
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.player.skills.ranks == {}
        assert loaded.player.skills.points == 2 * sk.SETTINGS.points_per_level
        assert loaded.locked_doors == set()
        weapon = loaded.player.melee_weapon
        if weapon is not None:
            assert weapon.skill == weapon_skill_for(weapon.name)

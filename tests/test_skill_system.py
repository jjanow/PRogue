"""Skills (classes/skill_system.py): data, practice, points and every hook's numbers."""
from __future__ import annotations

import json
import math
import os
import random
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest

from classes.bonuses import total
from classes.character_values import defense_sources, ranged_attack_sources, ranged_damage_sources
from classes import skill_system as sk
from classes.combat_system import CombatSystem
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, forge_equipment, all_materials, weapon_skill_for
from classes.save_manager import SaveManager, migrate_skill_values, migrate_skills
from classes.spell_system import SPELLS, get_spell, learn_fail_chance, learn_spell, spell_power
from classes.traps import disarm_chance, disarm_skill_bonus


def approx(expected: object) -> Any:
    """``pytest.approx`` with a known type (pyright strict)."""
    return cast(Any, pytest).approx(expected)


_DATA = os.path.join(os.path.dirname(__file__), '..', 'data')


def _learner(**ranks: int) -> Entity:
    """A learner with the given skills in full ranks (100 points each)."""
    e = Entity(5, 5, '@', 'Hero', 100, 0, 0)
    e.skills.learns = True
    for name, r in ranks.items():
        e.skills.values[name.replace('_', ' ')] = r * sk.RANK_POINTS
    return e


def _practised(e: Entity, name: str) -> float:
    """Practice put into the current rank of ``name``: its points so far and what is left over."""
    return sk.value(e, name) % sk.RANK_POINTS * sk.progress_needed(e, name) + e.skills.progress.get(name, 0.0)


def _even(points: float, difficulty: float) -> float:
    return 1.0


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
# Values, practice and points
# ----------------------------------------------------------------------

class TestValues:
    @pytest.mark.parametrize("aptitude", [0.6, 0.7, 0.8, 1.0, 1.2, 1.5])
    @pytest.mark.parametrize("event", ['weapon_hit', 'backstab_hit', 'sneak_step', 'shield_block', 'first_aid_heal'])
    def test_practice_reaches_every_hundred_at_its_cost(self, aptitude: float, event: str) -> None:
        """Rank r + 1 takes progress_per_rank * (r + 1) * aptitude: that many uses bring each multiple of 100, never a
        point short, however many small gains add up."""
        def exact(x: float) -> Fraction:
            return Fraction(str(x))
        e = _learner()
        e.skills.aptitudes["Swords"] = aptitude
        gain, total, uses = exact(sk.SETTINGS.gains[event]), Fraction(0), 0
        for hundred in range(1, 11):
            total += exact(sk.SETTINGS.progress_per_rank) * hundred * exact(aptitude)
            needed = math.ceil(total / gain)
            while uses < needed - 1:
                sk.practice(e, "Swords", event)
                assert 0 <= e.skills.progress["Swords"] < sk.progress_needed(e, "Swords")
                uses += 1
            assert sk.value(e, "Swords") < 100 * hundred
            sk.practice(e, "Swords", event)
            uses += 1
            assert sk.value(e, "Swords") // 100 == hundred

    @pytest.mark.parametrize("aptitude", [0.8, 1.0, 1.2])
    def test_a_ranks_practice_in_one_gain_or_point_by_point_gives_100(
            self, aptitude: float, monkeypatch: pytest.MonkeyPatch) -> None:
        for band in range(10):
            whole, single = _learner(Swords=band), _learner(Swords=band)
            for e in (whole, single):
                e.skills.aptitudes["Swords"] = aptitude
            need = sk.progress_needed(whole, "Swords")
            monkeypatch.setitem(sk.SETTINGS.gains, 'weapon_hit', sk.SETTINGS.progress_per_rank * (band + 1) * aptitude)
            sk.practice(whole, "Swords", 'weapon_hit')
            monkeypatch.setitem(sk.SETTINGS.gains, 'weapon_hit', need)
            for _ in range(100):
                sk.practice(single, "Swords", 'weapon_hit')
            assert sk.value(whole, "Swords") == sk.value(single, "Swords") == 100 * (band + 1)

    def test_a_gain_carries_into_the_next_rank_at_its_price(self, monkeypatch: pytest.MonkeyPatch) -> None:
        e = _learner()
        monkeypatch.setitem(sk.SETTINGS.gains, 'weapon_hit', 2 * sk.SETTINGS.progress_per_rank)
        assert sk.practice(e, "Swords", 'weapon_hit') == ["Your Swords skill rises to 150!"]

    def test_messages_at_tens_and_titles_only(self) -> None:
        e = _learner()
        e.skills.values["Swords"] = 188
        said: dict[int, list[str]] = {}
        while sk.value(e, "Swords") < 201:
            messages = sk.practice(e, "Swords", 'shield_block')
            if messages:
                said[sk.value(e, "Swords")] = messages
        assert said == {190: ["Your Swords skill rises to 190!"],
                        200: ["Your Swords skill rises to 200: Apprentice!"]}

    def test_titles(self) -> None:
        e = _learner()
        for value, name, share in [(0, "Novice", 0), (199, "Novice", 0.995), (200, "Apprentice", 0), (450, "Journeyman", 0.25),
                                   (600, "Adept", 0), (800, "Expert", 0), (999, "Master", 0.99), (1000, "Grandmaster", 1)]:
            e.skills.values["Swords"] = value
            assert sk.title(e, "Swords") == name
            assert sk.title_progress(e, "Swords") == approx(share)

    def test_non_learner_and_unknown_skill_gain_nothing(self) -> None:
        monster = Entity(1, 1, 'o', 'Orc', 10, 1, 0)
        assert sk.practice(monster, "Swords", 'weapon_hit') == []
        assert monster.skills.progress == {}
        assert sk.practice(_learner(), "Juggling", 'weapon_hit') == []
        assert sk.practice(_learner(), None, 'weapon_hit') == []

    def test_practice_stops_at_1000(self) -> None:
        e = _learner(Stealth=10)
        assert sk.practice(e, "Stealth", 'sneak_step') == []
        assert sk.value(e, "Stealth") == 1000 and e.skills.progress["Stealth"] == 0

    @pytest.mark.parametrize("aptitude", [0.6, 0.8, 1.0, 1.2, 1.5])
    def test_a_hundred_points_cost_ten_steps(self, aptitude: float) -> None:
        for band in range(10):
            e = _learner(Swords=band)
            e.skills.aptitudes["Swords"] = aptitude
            e.skills.points = budget = 1000
            while sk.value(e, "Swords") < 100 * (band + 1):
                assert sk.spend_points(e, "Swords")[0]
            assert budget - e.skills.points == 10 * max(1, math.ceil(round((band + 1) * aptitude * sk.SETTINGS.point_cost_per_rank, 6)))
            assert sk.value(e, "Swords") == 100 * (band + 1)

    def test_spending(self) -> None:
        e = _learner(Swords=3)
        e.skills.aptitudes["Swords"] = 1.5
        e.skills.progress["Swords"] = 1.25
        ok, message = sk.spend_points(e, "Swords")
        assert not ok and "costs 12" in message
        e.skills.points = 14
        ok, message = sk.spend_points(e, "Swords")
        assert ok and sk.value(e, "Swords") == 310 and e.skills.points == 2
        assert e.skills.progress["Swords"] == 1.25  # practice toward the next point is kept
        assert message == "Your Swords skill rises to 310!"

    def test_spending_stops_at_1000(self) -> None:
        e = _learner()
        e.skills.points = 99
        e.skills.values["Axes"], e.skills.progress["Axes"] = 995, 2.0
        assert sk.spend_points(e, "Axes") == (True, "Your Axes skill rises to 1000: Grandmaster!")
        assert e.skills.progress["Axes"] == 0
        left = e.skills.points
        ok, _ = sk.spend_points(e, "Axes")
        assert not ok and e.skills.points == left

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
        assert e.skills.values == {"Stealth": sk.SETTINGS.starting_value, "Archery": sk.SETTINGS.starting_value}

    def test_dict_round_trip_drops_unknown_skills(self) -> None:
        e = _learner(Swords=3)
        e.skills.progress["Swords"] = 4.5
        e.skills.points = 2
        e.skills.aptitudes["Evocation"] = 0.7
        data = sk.skills_to_dict(e)
        data['values']["Fire Magic"] = 200
        other = Entity(0, 0, '@', 'Copy', 10, 0, 0)
        sk.skills_from_dict(other, data)
        assert other.skills == e.skills


class TestChallenge:
    def test_factor_is_best_at_the_own_value(self) -> None:
        rules = sk.SETTINGS.challenge
        for gap, share in [(-rules.easy - 50, 0), (-rules.easy, 0), (-rules.easy / 2, 0.5), (0, 1), (rules.hard, 1),
                           (rules.hopeless, rules.hopeless_share), (900, rules.hopeless_share)]:
            assert sk.challenge_factor(500, 500 + gap) == approx(share)

    def test_difficulty_grows_from_first_floor_to_the_bottom(self) -> None:
        assert sk.depth_difficulty(0) == 100 and sk.depth_difficulty(20) == 700
        assert sk.creature_difficulty(Entity(1, 1, 'o', 'Orc', 10, 1, 0)) == sk.depth_difficulty(1)
        assert sk.spell_difficulty(6, 700) == (580 + 700) / 2

    def test_a_trivial_monster_teaches_nothing_in_500_blows(self) -> None:
        hero = _learner(**{name.replace(' ', '_'): 4 for name in sk.skill_names()})
        hero.equipment['a']['item'] = hero.equipment['e']['item'] = _weapon("Dirk")
        rat = Entity(6, 5, 'r', 'Rat', 10 ** 9, 1, 0)
        rat.ai_state.state = 'asleep'
        before = dict(hero.skills.values)
        for i in range(500):
            CombatSystem.combat(hero, rat, [], offhand=i % 2 == 1)
            CombatSystem.combat(rat, hero, [])
            hero.health = hero.max_health
        assert hero.skills.values == before and not any(hero.skills.progress.values())

    def test_the_same_target_or_lock_teaches_less_each_time(self) -> None:
        orc = Entity(6, 5, 'o', 'Orc', 10, 1, 0)
        for source in (orc, sk.place('dungeon', 3, 4, 5)):
            hero = _learner()
            gained: list[float] = []
            for _ in range(500):
                hero.skills.values["Swords"], hero.skills.progress["Swords"] = 100, 0.0
                sk.practice(hero, "Swords", 'thrown_hit', 100, source)
                gained.append(_practised(hero, "Swords"))
            assert gained == sorted(gained, reverse=True) and gained[1] < gained[0]
            assert sum(gained) < 15 * sk.SETTINGS.gains['thrown_hit']

    def test_failure_teaches_a_share(self) -> None:
        won, lost = _learner(), _learner()
        sk.practice(won, "Archery", 'ranged_hit', 0, None, True)
        sk.practice(lost, "Archery", 'ranged_hit', 0, None, False)
        assert _practised(won, "Archery") > 0
        assert _practised(lost, "Archery") == approx(_practised(won, "Archery") * sk.SETTINGS.challenge.failure)


# ----------------------------------------------------------------------
# Hooks
# ----------------------------------------------------------------------

class TestHooks:
    def test_every_hook_at_each_hundred_equals_the_old_rank(self) -> None:
        """The numbers ranks 0-10 gave (save 2.25), exactly."""
        sleeper = Entity(1, 1, 'o', 'Orc', 10, 1, 0)
        sleeper.ai_state.state = 'asleep'
        dagger = _weapon("Dagger")
        shield = forge_equipment(next(t for t in all_equipment if t.slot == 'shield'), all_materials[0], enchant=False)
        for r in range(11):
            e = _learner(**{name.replace(' ', '_'): r for name in sk.skill_names()})
            e.equipment['e']['item'] = shield
            assert sk.footstep_noise(e, 2.0) == 2.0 * max(0.3, 1.0 - 0.07 * r)
            assert sk.backstab_multiplier(e, sleeper) == 1.0 + 0.25 * r
            assert sk.weapon_bonuses(e, dagger) == (1.0 * r, 0.25 * r)
            assert sk.ranged_bonuses(e, True) == sk.ranged_bonuses(e, False) == (1.0 * r, 0.3 * r)
            assert sk.learn_fail_reduction(e, 'evocation') == 0.04 * r
            assert sk.spell_power_bonus(e, 'evocation') == int(1.5 * r)
            assert sk.spell_power_bonus(e, 'restoration') == sk.spell_power_bonus(e, 'conjuration') == int(0.5 * r)
            assert disarm_skill_bonus(sk.disarm_rank(e)) == 2 * r
            assert sk.shield_defense(e) == 0.5 * r
            assert sk.can_dual_wield(e) == (r >= 1)
            assert sk.offhand_modifiers(e) == (-max(0.0, 6.0 - 0.5 * r), 0.4 + 0.04 * r)
            assert sk.regen_interval(e) == max(4, 10 - round(0.6 * r))
            assert sk.lockpick_chance(e, 5) == min(0.95, max(0.05, 0.3 + r * 0.08 - 5 * 0.01))

    def test_points_between_hundreds_count(self) -> None:
        e = _learner()
        e.skills.values = {"Daggers": 150, "Evocation": 134, "Dual Wielding": 99, "First Aid": 84}
        assert sk.weapon_bonuses(e, _weapon("Dagger")) == approx((1.5, 0.375))
        assert sk.spell_power_bonus(e, 'evocation') == 2  # 2.01, rounded down
        assert not sk.can_dual_wield(e)
        assert sk.regen_interval(e) == 9  # 0.504 turns, rounded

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

    def test_shields_add_defense_only_with_a_shield(self) -> None:
        e = _learner(Shields=4)
        before = e.defense
        shield_template = next(t for t in all_equipment if t.slot == 'shield')
        shield = forge_equipment(shield_template, all_materials[0], enchant=False)
        e.equipment['e']['item'] = shield
        assert e.defense == approx(before + shield.defense_bonus + 2.0)
        assert ("Shields", 2.0) in defense_sources(e)
        e.equipment['e']['item'] = _weapon("Dagger")
        assert sk.shield_defense(e) == 0.0

    def test_offhand_modifiers(self) -> None:
        assert sk.offhand_modifiers(_learner(Dual_Wielding=1)) == approx((-5.5, 0.44))
        assert sk.offhand_modifiers(_learner(Dual_Wielding=10)) == approx((-1.0, 0.8))

    @pytest.mark.parametrize("constitution,first_aid,turns", [
        (10, 0, 10), (10, 1, 9), (10, 5, 7), (10, 10, 4),
        (18, 0, 8),
        (30, 0, 7),   # the Constitution cut stops at 3
        (22, 10, 4),  # never below the minimum
    ])
    def test_regen_interval(self, constitution: int, first_aid: int, turns: int) -> None:
        hero = _learner(First_Aid=first_aid)
        hero.constitution = constitution
        assert sk.regen_interval(hero) == turns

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
    @pytest.fixture(autouse=True)
    def even_match(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every attempt suits the hero: these tests are about what trains, not how much."""
        monkeypatch.setattr(sk, 'challenge_factor', _even)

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
        assert _practised(novice, "Daggers") == approx(sk.SETTINGS.gains['weapon_hit'])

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
        assert _practised(hero, "Backstab") == approx(sk.SETTINGS.gains['backstab_hit'])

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
        assert _practised(hero, "Dual Wielding") == approx(sk.SETTINGS.gains['offhand_hit'])

    def _shielded_hero(self) -> Entity:
        hero = _learner()
        shield_template = next(t for t in all_equipment if t.slot == 'shield')
        hero.equipment['e']['item'] = forge_equipment(shield_template, all_materials[0], enchant=False)
        return hero

    def test_shield_wearer_trains_shields_on_a_blocked_attack(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = self._shielded_hero()
        monkeypatch.setattr('classes.combat_system.random', _FixedRandom(1.0))  # always misses
        CombatSystem.combat(self._orc('alert'), hero, [])
        assert _practised(hero, "Shields") == approx(sk.SETTINGS.gains['shield_block'])

    def test_a_hit_trains_shields_a_little(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = self._shielded_hero()
        self._fight(monkeypatch, self._orc('alert'), hero)
        assert _practised(hero, "Shields") == approx(sk.SETTINGS.gains['shield_hit'])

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
    @pytest.fixture(autouse=True)
    def even_match(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every attempt suits the hero: these tests are about what trains, not how much."""
        monkeypatch.setattr(sk, 'challenge_factor', _even)

    def test_stealth_lowers_footstep_noise(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        game.player.skills.values["Stealth"] = 500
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
        assert _practised(game.player, "Stealth") == approx(sk.SETTINGS.gains['sneak_step'])

    def test_offhand_swing_in_game_combat(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        hero.skills.values["Dual Wielding"] = 300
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
                 messages: list[str], projectile: str, weapon: Equipment | None = None,
                 fired: bool = True) -> tuple[bool, bool]:
            seen['hit'] = total(ranged_attack_sources(attacker, weapon, fired))
            seen['damage'] = total(ranged_damage_sources(attacker, weapon, fired))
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
        assert _practised(hero, "Archery") == approx(sk.SETTINGS.gains['ranged_hit'])
        hero.skills.values["Archery"] = 300
        game._fire_at(8, 4)  # pyright: ignore[reportPrivateUsage]
        assert seen == {'hit': approx(plain['hit'] + 3.0), 'damage': approx(plain['damage'] + 0.9)}

    def test_throwing_uses_and_trains_thrown_weapons(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        hero.skills.values["Thrown Weapons"] = 200
        seen = self._fake_ranged(game, monkeypatch)
        javelin = _weapon("Javelin")
        hero.add_item(javelin)
        game._throw_at(javelin, 8, 4)  # pyright: ignore[reportPrivateUsage]
        assert seen == {
            'hit': approx(hero.base_attack + javelin.damage_bonus + javelin.attack_accuracy + 2.0),
            'damage': approx(hero.get_stat('dexterity') * 0.5 + javelin.damage_bonus + 0.6)}
        assert _practised(hero, "Thrown Weapons") == approx(sk.SETTINGS.gains['thrown_hit'])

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
        hero.skills.values["Lockpicking"] = 300
        assert attempt_disarm(game, trap)
        assert _practised(hero, "Lockpicking") == approx(sk.SETTINGS.gains['disarm_attempt'])
        hero.skills.values["Lockpicking"] = 0
        game.traps = [trap]
        assert not attempt_disarm(game, trap)

    def test_first_aid_heals_sooner(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        hero = game.player
        hero.skills.learns = True
        hero.health = hero.max_health - 5
        game.turn_count = 8
        game.process_turn()  # turn 9: nothing at 0
        assert hero.health == hero.max_health - 5
        hero.skills.values["First Aid"] = 100
        game.turn_count = 8
        game.process_turn()  # turn 9: every 9 turns at 100
        assert hero.health == hero.max_health - 4
        assert _practised(hero, "First Aid") == approx(sk.SETTINGS.gains['first_aid_heal'])

    def test_casting_trains_the_school(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        hero = game.player
        hero.skills.learns = True
        spell = get_spell('minor_healing')
        assert spell is not None
        hero.mana = hero.max_mana = 50
        game.cast_spell(spell, (hero.x, hero.y))
        assert _practised(hero, "Restoration") == 0  # nothing to heal
        hero.health -= 5
        game.cast_spell(spell, (hero.x, hero.y))
        assert _practised(hero, "Restoration") == approx(sk.SETTINGS.gains['spell_heal'])

    def test_a_ward_needs_a_foe_that_has_noticed(self, minimal_game: Game) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.learns = True
        spell = get_spell('mage_armour')
        assert spell is not None
        orc = Entity(8, 4, 'o', 'Orc', 500, 1, 0)
        orc.speed = 0
        orc.ai_state.state = 'idle'
        game.enemies = [orc]
        game.visible[4][8] = True
        hero.mana = hero.max_mana = 50
        assert game._cast_challenge(spell) is None  # pyright: ignore[reportPrivateUsage]
        orc.ai_state.state = 'alert'
        game.cast_spell(spell, (hero.x, hero.y))
        assert _practised(hero, "Conjuration") == approx(sk.SETTINGS.gains['spell_ward'])

    def test_a_spell_that_hits_nothing_teaches_nothing(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        hero = game.player
        hero.skills.learns = True
        spell = get_spell('magic_missile')
        assert spell is not None
        hero.mana = hero.max_mana = 50
        game.cast_spell(spell, (8, 4))
        assert hero.mana < 50 and _practised(hero, "Evocation") == 0

    def test_summoned_monsters_teach_nothing(self, minimal_game: Game) -> None:
        game = minimal_game
        game.enemies = []
        orc = Entity(1, 1, 'o', 'Orc', 10, 1, 0)
        game._make_enemy = lambda x, y: orc  # type: ignore[method-assign]
        game.monster_spawn_tiles = lambda candidates=None: [(1, 1)]  # type: ignore[method-assign]
        assert game.summon_monsters(1) == 1
        hero = _learner(Swords=1)
        sk.practice(hero, "Swords", 'weapon_hit', 100, orc)
        assert hero.skills.progress["Swords"] == 0

    def test_strong_lockpicker_bashes_when_picking_is_hopeless(self, minimal_game: Game) -> None:
        game = minimal_game
        hero = game.player
        hero.skills.values["Lockpicking"] = 100
        hero.dexterity, hero.strength = 1, 20
        game.dungeon_level = 20
        game.map[4][6] = '+'
        game.locked_doors = {(6, 4)}
        game.try_locked_door(6, 4)
        assert any("throw your weight" in m for m in game.messages)

    def test_skill_screen_turns_pages_on_a_small_terminal(self, minimal_game: Game, mock_stdscr: MagicMock) -> None:
        game = minimal_game
        mock_stdscr.getmaxyx.return_value = (14, 80)  # ten skills a page
        game.stdscr = mock_stdscr
        names = sk.skill_names()
        game.handle_input(ord('S'))
        game.handle_input(ord('+'))
        game.player.skills.points = 380
        header, lines = game.renderer.skill_screen_lines()
        assert "page (2 of" in header and len(header) < 80
        assert len(lines) == min(10, len(names) - 10) and lines[1].startswith(f"b) {names[11]}")
        game.handle_input(ord('b'))
        assert sk.value(game.player, names[11]) == 10
        for _ in names:
            game.handle_input(ord('+'))
        assert game.renderer.skill_screen_lines()[1]  # it stops at the last page
        for _ in names:
            game.handle_input(ord('-'))
        assert game.skills_page == 0

    def test_skill_screen_spends_points(self, minimal_game: Game) -> None:
        game = minimal_game
        game.player.skills.points = 2
        game.handle_input(ord('S'))
        assert game.skills_mode
        index = sk.skill_names().index("Stealth")
        game.handle_input(ord('a') + index)
        assert game.skills_mode
        assert sk.value(game.player, "Stealth") == 10 and game.player.skills.points == 0
        game.player.skills.values["Stealth"] = 301
        header, lines = game.renderer.skill_screen_lines()
        assert "Unspent points: 0" in header
        assert lines[index].startswith(f"{chr(97 + index)}* Stealth")  # a perk to choose
        assert " 301 Apprentice  [####----] cost 8 " in lines[index]
        assert "noise -21%" in lines[index]
        # Every line keeps its effect in an 80-column terminal, at any value.
        for value in (0, 99, 199, 1000):
            game.player.skills.values = dict.fromkeys(sk.skill_names(), value)
            assert max(map(len, game.renderer.skill_screen_lines()[1])) <= 79
        game.handle_input(27)
        assert not game.skills_mode


# ----------------------------------------------------------------------
# Saves
# ----------------------------------------------------------------------

class TestSkillSaves:
    def test_round_trip(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = minimal_game
        game.player.skills.values = {"Stealth": 312, "Swords": 100}
        game.player.skills.progress = {"Stealth": 0.5}
        game.player.skills.points = 4
        game.player.skills.aptitudes = {"Evocation": 0.8}
        SaveManager(save_dir=str(tmp_path)).save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.player.skills == game.player.skills

    def test_lessons_survive_a_save_and_old_saves_have_none(
            self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = minimal_game
        orc, ghost = Entity(8, 4, 'o', 'Orc', 500, 1, 0), Entity(9, 4, 'G', 'Ghost', 9, 1, 0)
        ghost.skills.teaches = False
        game.enemies = [orc, ghost]
        game.player.skills.learns = True
        for source in (orc, sk.place('dungeon', 2, 3, 4)):
            sk.practice(game.player, "Swords", 'weapon_hit', 100, source)
        manager = SaveManager(save_dir=str(tmp_path))
        manager.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        manager.load_game(loaded, 1)
        assert loaded.player.skills == game.player.skills and loaded.player.skills.lessons
        assert [e.skills for e in loaded.enemies] == [orc.skills, ghost.skills]
        path = tmp_path / "save_1.json"
        data = json.loads(path.read_text())
        data['version'] = '2.26'
        del data['player']['skills']['lessons']
        for enemy in data['game_state']['enemies']:
            del enemy['lessons'], enemy['teaches']
        data['game_state']['overworld_enemies'] = data['game_state']['enemies']
        path.write_text(json.dumps(data))
        manager.load_game(loaded, 1)
        assert loaded.player.skills.lessons == {}
        assert all(e.skills.lessons == {} and e.skills.teaches for e in loaded.enemies)

    def test_migrate_old_save(self) -> None:
        data: dict[str, Any] = {
            'version': '2.7', 'player': {'level': 4}, 'game_state': {},
            'level_cache': [{'depth': 1}],
        }
        migrate_skills(data)
        skills = data['player']['skills']
        assert skills['ranks'] == {} and skills['learns'] is True
        assert skills['points'] == 3 * 2  # on the scale of ranks
        assert data['game_state']['locked_doors'] == []
        assert data['level_cache'][0]['locked_doors'] == []

    def test_ranks_become_values(self) -> None:
        skills: dict[str, Any] = {
            'ranks': {'Swords': 3, 'Evocation': 10, 'Stealth': 2, 'Daggers': 1, 'Axes': 1},
            # 35 * 4 * 0.7 = 98 for the next rank of Swords; First Aid and Daggers cost 0.8.
            'progress': {'Swords': 50.0, 'Evocation': 3.0, 'First Aid': 14.0, 'Daggers': 14.0, 'Axes': 71.0},
            'points': 3, 'aptitudes': {'Swords': 0.7}, 'learns': True,
        }
        data: dict[str, Any] = {'version': '2.25', 'player': {'skills': skills}}
        migrate_skill_values(data)
        assert skills['values'] == {'Swords': 351, 'Evocation': 1000, 'Stealth': 200, 'Daggers': 125,
                                    'Axes': 199, 'First Aid': 50}
        assert skills['progress']['Swords'] == approx(50 - 51 * 0.98)
        assert skills['progress']['Evocation'] == 0
        assert skills['points'] == 30 and 'ranks' not in skills
        current: dict[str, Any] = {'version': '2.26', 'player': {'skills': {'values': {'Axes': 5}, 'points': 3}}}
        migrate_skill_values(current)
        assert current['player']['skills'] == {'values': {'Axes': 5}, 'points': 3}

    def test_save_with_ranks_loads(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        manager = SaveManager(save_dir=str(tmp_path))
        manager.save_game(minimal_game, 1)
        path = tmp_path / "save_1.json"
        data = json.loads(path.read_text())
        data['version'] = '2.25'
        # As a Rogue's 2.25 save had them after 1500 turns.
        data['player']['skills'] = {'ranks': {'Stealth': 5, 'Daggers': 1}, 'progress': {'Stealth': 8.0, 'Daggers': 35.0},
                                    'points': 3, 'aptitudes': {'Stealth': 0.6, 'Daggers': 0.6}, 'learns': True}
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        manager.load_game(loaded, 1)
        hero = loaded.player
        assert hero.skills.values == {'Stealth': 506, 'Daggers': 183} and hero.skills.points == 30
        # Practice left over is on the scale of 2.25: 35 per rank, 0.35 * 6 * 0.6 a point.
        assert hero.skills.progress == {'Stealth': approx(8.0 - 6 * 1.26), 'Daggers': approx(35.0 - 83 * 0.42)}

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
        assert loaded.player.skills.values == {}
        assert loaded.player.skills.points == 2 * 20
        assert loaded.locked_doors == set()
        weapon = loaded.player.melee_weapon
        if weapon is not None:
            assert weapon.skill == weapon_skill_for(weapon.name)


# ----------------------------------------------------------------------
# Skills of travel, defense and trade
# ----------------------------------------------------------------------

def _armoured(weight: int, **ranks: int) -> Entity:
    hero = _learner(**ranks)
    template = next(t for t in all_equipment if t.slot == 'armor')
    armour = forge_equipment(template, all_materials[0], enchant=False)
    armour.weight = weight
    hero.equipment['f']['item'] = armour
    return hero


class TestNewSkills:
    def test_every_effect_is_neutral_at_0_and_draws_nothing(self, minimal_game: Game) -> None:
        for weight in (3, 40):
            hero = _armoured(weight)
            assert (sk.light_armour_defense(hero), sk.heavy_armour_absorption(hero), sk.dodge_defense(hero)) == (0, 0, 0)
        assert sk.weapon_bonuses(hero, None) == (0, 0)
        assert (sk.perception_bonus(hero), sk.ambush_hearing(hero), sk.meditation_mana(hero), sk.tracking_radius(hero),
                sk.forage_chance(hero)) == (0, 0, 0, 0, 0)
        assert sk.bargain_factor(hero) == sk.camp_safety(hero) == 1
        assert not any(sk.spares_hunger(hero, turn) for turn in range(100))
        assert not sk.recognises(hero, Item('Pebble', None))
        game = minimal_game
        game.world = replace(game.world, encounter_chances={game.map[game.player.y][game.player.x]: 0.5})
        with patch('classes.game.random.random', side_effect=AssertionError):
            game._live_off_the_land()  # pyright: ignore[reportPrivateUsage]
            game._hear_arrival(Entity(9, 4, 'o', 'Orc', 5, 1, 0))  # pyright: ignore[reportPrivateUsage]

    def test_armour_by_weight(self) -> None:
        light, heavy = _armoured(12, Light_Armour=4, Heavy_Armour=4, Dodging=4), _armoured(13, Light_Armour=4,
                                                                                          Heavy_Armour=4, Dodging=4)
        assert (sk.light_armour_defense(light), sk.dodge_defense(light), sk.heavy_armour_absorption(light)) == (1, 1, 0)
        assert (sk.light_armour_defense(heavy), sk.dodge_defense(heavy), sk.heavy_armour_absorption(heavy)) == (0, 0, 1)
        plain = _armoured(12)
        assert light.defense == approx(plain.defense + 2) and heavy.armor == plain.armor + 1
        assert ("Dodging", 1) in defense_sources(light)

    def test_attacks_train_what_is_worn(self) -> None:
        orc = Entity(6, 5, 'o', 'Orc', 10, 1, 0)
        for weight, trained in ((3, {"Light Armour", "Dodging"}), (40, {"Heavy Armour"})):
            hero = _armoured(weight)
            sk.practice_defending(hero, orc, hit=False)
            assert set(hero.skills.progress) == trained
        bare = _learner()
        sk.practice_defending(bare, orc, hit=True)
        assert set(bare.skills.progress) == {"Dodging"}

    def test_bare_hands_use_and_train_unarmed(self) -> None:
        hero = _learner(Unarmed=3)
        assert sk.weapon_bonuses(hero, None) == (3, 3)
        orc = Entity(6, 5, 'o', 'Orc', 10 ** 6, 1, 0)
        orc.level = 7
        CombatSystem.combat(hero, orc, [])
        assert _practised(hero, "Unarmed") > 0

    def test_perception_finds_traps_and_learns_from_them(self, minimal_game: Game) -> None:
        from classes.traps import TRAP_CONFIG, Trap, passive_detect, trigger_trap
        game, hero = minimal_game, minimal_game.player
        hero.skills.learns = True
        hero.perception = 1
        trap = Trap(6, 4, TRAP_CONFIG.default_type)
        game.traps, game.in_town = [trap], False
        game.visible[4][6] = True
        with patch('classes.traps.random.random', return_value=0.2):
            assert passive_detect(game) == []
            hero.skills.values["Perception"] = 1000
            assert passive_detect(game) == [trap]
        for hidden, gain in ((True, sk.SETTINGS.challenge.failure), (False, 0)):  # the hard way teaches half
            hero.skills.values["Perception"], hero.skills.progress["Perception"] = 0, 0.0
            hero.skills.lessons.clear()
            trap.hidden = hidden
            trigger_trap(game, trap)
            factor = sk.challenge_factor(0, sk.depth_difficulty(game.dungeon_level))
            assert _practised(hero, "Perception") == approx(sk.SETTINGS.gains['trap_found'] * gain * factor)

    def test_arrivals_are_heard(self, minimal_game: Game) -> None:
        game = minimal_game
        game.player.skills.values["Perception"] = 500
        with patch('classes.game.random.random', return_value=0.4):
            game._hear_arrival(Entity(game.player.x + 9, game.player.y, 'o', 'Orc', 5, 1, 0))  # pyright: ignore[reportPrivateUsage]
        assert "You hear an Orc to the east." in game.messages

    def test_meditation_adds_mana_and_learns_less_on_the_same_level(self, minimal_game: Game) -> None:
        game, hero = minimal_game, minimal_game.player
        game.enemies, game.allow_enemy_spawning = [], False
        hero.skills.learns = True
        hero.max_mana, hero.mana = 99, 0
        game.process_turn()
        plain = hero.mana
        hero.skills.values["Meditation"], hero.mana = 100, 0
        game.process_turn()
        assert hero.mana == approx(plain + 0.02)
        hero.mana = 0.999
        game.process_turn()
        assert hero.skills.lessons[f"Meditation@{sk.whole_level(game.dungeon_id, game.dungeon_level)}"] == 1

    def test_bartering_moves_prices_and_never_makes_money(self) -> None:
        from classes.shop import Shop, StockEntry, buy, sell
        shop = Shop('general_store', 1, 1)
        hero = _learner()
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        plain = shop.price_of(StockEntry(potion, 1), 10)
        hero.skills.values["Bartering"] = 1000
        assert shop.price_of(StockEntry(potion, 1), 10, None, sk.bargain_factor(hero)) == math.ceil(plain * 0.8 - 1e-9)
        hero.charisma, hero.appearance, hero.money = 30, 30, 10000
        shop.stock = [StockEntry(potion, 1)]
        hero.skills.values["Bartering"] = 100
        buy(shop, 0, hero)
        assert _practised(hero, "Bartering") > 0
        for value in (100, 1000):
            hero.skills.values["Bartering"] = value
            for _ in range(3):
                money = hero.money
                sell(shop, next(iter(hero.inventory)), hero)
                buy(shop, 0, hero)
                assert hero.money < money

    def test_item_lore_knows_what_it_handles(self, minimal_game: Game) -> None:
        game, hero = minimal_game, minimal_game.player
        hero.skills.learns = True
        ring = forge_equipment(next(t for t in all_equipment if t.slot == 'ring'), all_materials[0], enchant=False)
        ring.enchant_known = ring.curse_known = False
        game._handle_unknown(ring)  # pyright: ignore[reportPrivateUsage]
        assert not game.identification.is_fully_known(ring)
        assert _practised(hero, "Item Lore") > 0
        hero.skills.values["Item Lore"] = math.ceil(sk.worth_difficulty(sk.full_worth(ring)))
        game._handle_unknown(ring)  # pyright: ignore[reportPrivateUsage]
        assert game.identification.is_fully_known(ring)
        lessons = dict(hero.skills.lessons)
        game._handle_unknown(ring)  # pyright: ignore[reportPrivateUsage]
        assert hero.skills.lessons == lessons  # nothing left to learn from a known item

    def test_tracking_shows_and_names_what_is_out_of_sight(self, minimal_game: Game) -> None:
        from classes.map_view import snapshot_map
        from classes.targeting import describe_tile
        game, hero = minimal_game, minimal_game.player
        orc = Entity(hero.x + 5, hero.y, 'o', 'Orc', 10, 1, 0)
        game.enemies = [orc]
        game.visible = [[False] * len(row) for row in game.map]
        game.explored = [[False] * len(row) for row in game.map]
        assert game.tracked_enemies() == [] and describe_tile(game, orc.x, orc.y) == ["You don't know what is there."]
        hero.skills.values["Tracking"] = 250  # five tiles
        assert game.tracked_enemies() == [orc]
        assert describe_tile(game, orc.x, orc.y) == ["You track an Orc here."]
        assert any(c.appearance.monster_name == 'Orc' and c.appearance.dim for c in snapshot_map(game, 80, 24).cells)
        game.visible[orc.y][orc.x] = True
        assert game.tracked_enemies() == []
        orc.abilities.flags |= {'invisible'}
        assert game.tracked_enemies() == []
        orc.abilities.flags -= {'invisible'}
        hero.skills.learns = True
        for _ in range(2):  # only the first sight teaches
            game._note_creatures()  # pyright: ignore[reportPrivateUsage]
        assert orc.skills.lessons == {"Tracking": 1}

    def test_survival_saves_food_and_finds_some(self, minimal_game: Game) -> None:
        hero = _learner(Survival=10)
        assert sum(sk.spares_hunger(hero, turn) for turn in range(100)) == 50
        assert sk.camp_safety(hero) == 0.5
        game = minimal_game
        game.player.skills.values["Survival"] = 1000
        game.player.inventory.clear()
        game.world = replace(game.world, encounter_chances={game.map[game.player.y][game.player.x]: 0.5})
        with patch('classes.game.random.random', return_value=0.0):
            for _ in range(5):
                game._live_off_the_land()  # pyright: ignore[reportPrivateUsage]
        assert [(i.name, n) for i, n in game.player.get_inventory_items()] == [('Wild Berries', 2)]

    def test_a_night_in_a_dungeon_trains_survival(self, minimal_game: Game) -> None:
        game, hero = minimal_game, minimal_game.player
        game.enemies, game.allow_enemy_spawning, game.in_town = [], False, False
        hero.skills.learns = True
        game.stdscr = None
        hero.health = hero.max_health - 1
        game.rest_until_healed()
        assert _practised(hero, "Survival") == 0  # a short rest
        hero.health = hero.max_health - 20
        game.rest_until_healed()
        assert _practised(hero, "Survival") > 0

    def test_effect_text_covers_every_skill_within_its_column(self) -> None:
        for value in (0, 1000):
            hero = _learner(**{name.replace(' ', '_'): value // 100 for name in sk.skill_names()})
            texts = {name: sk.effect_text(hero, name) for name in sk.skill_names()}
            assert max(map(len, texts.values())) <= 25, texts

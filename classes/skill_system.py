"""Skills: ranks gained by practice and skill points, and what each rank does.

``data/skills.json`` lists the skills (``name``, ``cost_multiplier``, ``description``, a
``school`` for magic skills) and a ``settings`` object with every tuning number. Ranks live
in ``Entity.skills`` (``SkillsComponent``). Only an entity whose skills ``learns`` (the
player) gains practice; monsters have rank 0 everywhere, which makes every hook neutral.

Rank formula: going from rank ``r`` to ``r + 1`` takes ``progress_per_rank * (r + 1) *
cost_multiplier`` practice, or ``ceil((r + 1) * cost_multiplier / 2)`` skill points. The
multiplier is the entity's own aptitude when it has one (``SkillsComponent.aptitudes``),
otherwise the skill's ``cost_multiplier``. Every hook returns the plain (pre-skill) value
at rank 0 and draws no random number.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any, Optional

from classes.stat_effects import constitution_regen_cut

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.item import Equipment

_SKILLS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'skills.json')

# Skill names the code refers to (each must exist in data/skills.json).
STEALTH = "Stealth"
BACKSTAB = "Backstab"
LOCKPICKING = "Lockpicking"
ARCHERY = "Archery"
THROWN = "Thrown Weapons"
DUAL_WIELDING = "Dual Wielding"
SHIELDS = "Shields"
FIRST_AID = "First Aid"
REQUIRED_SKILLS = frozenset({STEALTH, BACKSTAB, LOCKPICKING, ARCHERY, THROWN, DUAL_WIELDING, SHIELDS, FIRST_AID})

# Practice events and what earns them (the amounts are ``settings.gains``).
GAIN_EVENTS = frozenset({
    'weapon_hit', 'offhand_hit', 'backstab_hit', 'ranged_hit', 'thrown_hit', 'sneak_step',
    'spell_cast', 'disarm_attempt', 'lock_attempt', 'lock_opened', 'shield_block', 'first_aid_heal',
})

# AI states in which a monster is unaware of the player (Backstab applies).
UNAWARE_STATES = frozenset({'asleep', 'idle'})


@dataclass(frozen=True)
class Skill:
    name: str
    cost_multiplier: float
    description: str
    school: Optional[str] = None


@dataclass(frozen=True)
class LockSettings:
    chance: float = 0.6
    max_entries: int = 2
    pick_base: float = 0.3
    pick_per_dex: float = 0.03
    pick_per_rank: float = 0.08
    pick_per_depth: float = 0.01
    pick_min: float = 0.05
    pick_max: float = 0.95
    bash_base: float = 0.15
    bash_per_str: float = 0.03
    bash_min: float = 0.05
    bash_max: float = 0.6
    pick_fail_noise: float = 3.0
    bash_noise: float = 12.0


def _default_gains() -> dict[str, float]:
    return {event: 1.0 for event in GAIN_EVENTS}


@dataclass(frozen=True)
class SkillSettings:
    max_rank: int = 10
    progress_per_rank: float = 12.0
    points_per_level: int = 2
    starting_rank: int = 1
    gains: dict[str, float] = field(default_factory=_default_gains)
    stealth_noise_per_rank: float = 0.07
    stealth_min_noise_factor: float = 0.3
    sneak_radius: int = 6
    backstab_per_rank: float = 0.25
    weapon_accuracy_per_rank: float = 1.0
    weapon_damage_per_rank: float = 0.25
    archery_accuracy_per_rank: float = 1.0
    archery_damage_per_rank: float = 0.3
    thrown_accuracy_per_rank: float = 1.0
    thrown_damage_per_rank: float = 0.3
    magic_learn_per_rank: float = 0.04
    magic_power_per_rank: float = 0.5
    evocation_power_per_rank: float = 1.5
    lockpick_disarm_per_rank: float = 2.0
    shield_defense_per_rank: float = 0.5
    offhand_max_weight: int = 3
    offhand_accuracy_penalty: float = 6.0
    offhand_penalty_per_rank: float = 0.5
    offhand_damage_base: float = 0.4
    offhand_damage_per_rank: float = 0.04
    regen_interval: int = 10
    first_aid_interval_per_rank: float = 0.6
    first_aid_min_interval: int = 4
    locks: LockSettings = field(default_factory=LockSettings)


@dataclass(frozen=True)
class SkillConfig:
    skills: dict[str, Skill]
    settings: SkillSettings


def _build_settings(raw: dict[str, Any]) -> SkillSettings:
    known = {f.name for f in fields(SkillSettings)}
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"skills.json: unknown settings {sorted(unknown)}")
    kwargs: dict[str, Any] = {}
    for f in fields(SkillSettings):
        if f.name not in raw:
            continue
        value = raw[f.name]
        if f.name == 'gains':
            gains = _default_gains()
            for event, amount in dict(value).items():
                if event not in GAIN_EVENTS:
                    raise ValueError(f"skills.json: unknown gain event {event!r}")
                gains[str(event)] = float(amount)
            kwargs['gains'] = gains
        elif f.name == 'locks':
            lock_known = {lf.name for lf in fields(LockSettings)}
            lock_unknown = set(value) - lock_known
            if lock_unknown:
                raise ValueError(f"skills.json: unknown lock settings {sorted(lock_unknown)}")
            lock_kwargs: dict[str, Any] = {
                str(k): (int(v) if k == 'max_entries' else float(v)) for k, v in dict(value).items()
            }
            kwargs['locks'] = LockSettings(**lock_kwargs)
        elif f.name in ('max_rank', 'points_per_level', 'starting_rank', 'sneak_radius',
                        'offhand_max_weight', 'regen_interval', 'first_aid_min_interval'):
            kwargs[f.name] = int(value)
        else:
            kwargs[f.name] = float(value)
    return SkillSettings(**kwargs)


def load_skill_config(path: str = _SKILLS_PATH) -> SkillConfig:
    """Read ``data/skills.json``. Raises ``ValueError`` for unknown settings or a missing core skill."""
    with open(path, 'r') as f:
        raw: dict[str, Any] = json.load(f)
    skills: dict[str, Skill] = {}
    for entry in raw.get('skills', []):
        name = str(entry['name'])
        school = entry.get('school')
        skills[name] = Skill(
            name=name,
            cost_multiplier=float(entry.get('cost_multiplier', 1.0)),
            description=str(entry.get('description', '')),
            school=str(school).lower() if school else None,
        )
    missing = REQUIRED_SKILLS - set(skills)
    if missing:
        raise ValueError(f"skills.json: missing skills {sorted(missing)}")
    return SkillConfig(skills=skills, settings=_build_settings(raw.get('settings', {})))


SKILL_CONFIG = load_skill_config()
SETTINGS = SKILL_CONFIG.settings


def skill_names() -> list[str]:
    """Every skill, in data order."""
    return list(SKILL_CONFIG.skills)


def school_skill(school: str) -> Optional[str]:
    """The skill for a spell school (case-insensitive), or ``None``."""
    wanted = school.lower()
    return next((s.name for s in SKILL_CONFIG.skills.values() if s.school == wanted), None)


# ----------------------------------------------------------------------
# Ranks, practice and points
# ----------------------------------------------------------------------

def rank(entity: Entity, name: Optional[str]) -> int:
    """``entity``'s rank in skill ``name`` (0 when untrained or ``name`` is None)."""
    if name is None:
        return 0
    return entity.skills.ranks.get(name, 0)


def cost_multiplier(entity: Entity, name: str) -> float:
    """The entity's aptitude for ``name`` if it has one, else the skill's ``cost_multiplier``."""
    if name in entity.skills.aptitudes:
        return entity.skills.aptitudes[name]
    skill = SKILL_CONFIG.skills.get(name)
    return skill.cost_multiplier if skill is not None else 1.0


def progress_needed(entity: Entity, name: str) -> float:
    """Practice needed to go from the current rank to the next."""
    return SETTINGS.progress_per_rank * (rank(entity, name) + 1) * cost_multiplier(entity, name)


def _rank_up(entity: Entity, name: str) -> str:
    entity.skills.ranks[name] = rank(entity, name) + 1
    return f"Your {name} skill rises to {entity.skills.ranks[name]}!"


def practice(entity: Entity, name: Optional[str], event: str) -> list[str]:
    """Add ``settings.gains[event]`` practice to ``name``; returns rank-up messages.

    Nothing happens for an entity that does not learn, an unknown skill or a maxed one.
    """
    if name is None or not entity.skills.learns or name not in SKILL_CONFIG.skills:
        return []
    messages: list[str] = []
    progress = entity.skills.progress.get(name, 0.0) + SETTINGS.gains.get(event, 0.0)
    while rank(entity, name) < SETTINGS.max_rank and progress >= progress_needed(entity, name):
        progress -= progress_needed(entity, name)
        messages.append(_rank_up(entity, name))
    if rank(entity, name) >= SETTINGS.max_rank:
        progress = 0.0
    entity.skills.progress[name] = progress
    return messages


def point_cost(entity: Entity, name: str) -> int:
    """Skill points to buy the next rank of ``name``: ``ceil((rank + 1) * multiplier / 2)``, at least 1."""
    return max(1, math.ceil((rank(entity, name) + 1) * cost_multiplier(entity, name) / 2))


def spend_points(entity: Entity, name: str) -> tuple[bool, str]:
    """Buy the next rank of ``name`` with skill points; returns (bought, message)."""
    if name not in SKILL_CONFIG.skills:
        return False, "There is no such skill."
    if rank(entity, name) >= SETTINGS.max_rank:
        return False, f"Your {name} skill is already at its peak."
    cost = point_cost(entity, name)
    if entity.skills.points < cost:
        return False, f"Raising {name} costs {cost} skill points; you have {entity.skills.points}."
    entity.skills.points -= cost
    message = _rank_up(entity, name)
    # Practice toward the old rank carries over, but never past the new one's need.
    entity.skills.progress[name] = min(entity.skills.progress.get(name, 0.0), progress_needed(entity, name) - 1)
    entity.skills.progress[name] = max(0.0, entity.skills.progress[name])
    return True, message


def grant_level_points(entity: Entity) -> None:
    """A level gained: ``points_per_level`` skill points for an entity that learns."""
    if entity.skills.learns:
        entity.skills.points += SETTINGS.points_per_level


def apply_starting_skills(entity: Entity, names: list[str]) -> None:
    """A new character: it learns from now on, and each named skill starts at ``starting_rank``.

    Unknown names are ignored. Used for a character's free skill picks (``class_loader.apply_class``).
    """
    entity.skills.learns = True
    for name in names:
        if name in SKILL_CONFIG.skills:
            entity.skills.ranks[name] = max(rank(entity, name), SETTINGS.starting_rank)


def skills_to_dict(entity: Entity) -> dict[str, Any]:
    s = entity.skills
    return {
        'ranks': dict(s.ranks),
        'progress': dict(s.progress),
        'points': s.points,
        'aptitudes': dict(s.aptitudes),
        'learns': s.learns,
    }


def skills_from_dict(entity: Entity, data: dict[str, Any]) -> None:
    """Restore ``entity.skills`` from ``skills_to_dict`` output; unknown skills are dropped."""
    known = SKILL_CONFIG.skills
    s = entity.skills
    s.ranks = {str(k): int(v) for k, v in dict(data.get('ranks', {})).items() if k in known}
    s.progress = {str(k): float(v) for k, v in dict(data.get('progress', {})).items() if k in known}
    s.points = int(data.get('points', 0))
    s.aptitudes = {str(k): float(v) for k, v in dict(data.get('aptitudes', {})).items() if k in known}
    s.learns = bool(data.get('learns', True))


# ----------------------------------------------------------------------
# Hooks (each is neutral at rank 0)
# ----------------------------------------------------------------------

def footstep_noise(entity: Entity, base: float) -> float:
    """Footstep noise after Stealth: ``base`` × (1 − 0.07 × rank), never below 30 % of it."""
    factor = max(SETTINGS.stealth_min_noise_factor, 1.0 - SETTINGS.stealth_noise_per_rank * rank(entity, STEALTH))
    return base * factor


def is_unaware(target: Entity) -> bool:
    """A monster that is asleep or idle has not noticed the attacker."""
    return target.ai_state.state in UNAWARE_STATES or target.has_effect('sleep')


def backstab_multiplier(attacker: Entity, target: Entity) -> float:
    """Melee damage multiplier on an unaware target: 1 + 0.25 × Backstab rank (1.0 otherwise)."""
    if not is_unaware(target):
        return 1.0
    return 1.0 + SETTINGS.backstab_per_rank * rank(attacker, BACKSTAB)


def weapon_skill(weapon: Optional[Equipment]) -> Optional[str]:
    """The skill a weapon trains (``None`` unarmed)."""
    return weapon.skill if weapon is not None else None


def weapon_bonuses(entity: Entity, weapon: Optional[Equipment]) -> tuple[float, float]:
    """(accuracy, damage) from the wielded weapon's skill: +1.0 and +0.25 per rank."""
    r = rank(entity, weapon_skill(weapon))
    return SETTINGS.weapon_accuracy_per_rank * r, SETTINGS.weapon_damage_per_rank * r


def ranged_bonuses(entity: Entity, fired: bool) -> tuple[float, float]:
    """(accuracy, damage) for a shot (Archery) or a throw (Thrown Weapons)."""
    if fired:
        r = rank(entity, ARCHERY)
        return SETTINGS.archery_accuracy_per_rank * r, SETTINGS.archery_damage_per_rank * r
    r = rank(entity, THROWN)
    return SETTINGS.thrown_accuracy_per_rank * r, SETTINGS.thrown_damage_per_rank * r


def school_rank(entity: Entity, school: str) -> int:
    """The entity's rank in the skill for spell ``school``."""
    return rank(entity, school_skill(school))


def learn_fail_reduction(entity: Entity, school: str) -> float:
    """How much the school's rank lowers a spellbook's fail chance (0.04 per rank)."""
    return SETTINGS.magic_learn_per_rank * school_rank(entity, school)


def spell_power_bonus(entity: Entity, school: str) -> int:
    """Extra spell power from the school's rank, rounded down."""
    per_rank = SETTINGS.evocation_power_per_rank if school.lower() == 'evocation' else SETTINGS.magic_power_per_rank
    return int(per_rank * school_rank(entity, school))


def disarm_rank(entity: Entity) -> int:
    """The Lockpicking rank used for trap disarming."""
    return rank(entity, LOCKPICKING)


def shield_defense(entity: Entity) -> float:
    """Defense from Shields: 0.5 per rank, only while a shield is worn."""
    if entity.worn_shield is None:
        return 0.0
    return SETTINGS.shield_defense_per_rank * rank(entity, SHIELDS)


def is_one_handed(item: Equipment) -> bool:
    """A melee weapon light enough to wield in the off hand (weight ≤ ``offhand_max_weight``)."""
    return item.slot == 'weapon' and item.launches is None and item.weight <= SETTINGS.offhand_max_weight


def can_dual_wield(entity: Entity) -> bool:
    """Dual Wielding rank 1 or more lets a one-handed weapon go in the shield slot."""
    return rank(entity, DUAL_WIELDING) >= 1


def offhand_modifiers(entity: Entity) -> tuple[float, float]:
    """(accuracy modifier, damage multiplier) of the off-hand attack.

    Accuracy −6 + 0.5 per rank (never a bonus); damage × (0.4 + 0.04 per rank).
    """
    r = rank(entity, DUAL_WIELDING)
    accuracy = -max(0.0, SETTINGS.offhand_accuracy_penalty - SETTINGS.offhand_penalty_per_rank * r)
    return accuracy, SETTINGS.offhand_damage_base + SETTINGS.offhand_damage_per_rank * r


def regen_interval(entity: Entity) -> int:
    """Turns per point of natural healing: 10, minus round(0.6 × First Aid rank), minus the
    Constitution cut (``stat_effects.constitution_regen_cut``), at least 4."""
    cut = int(round(SETTINGS.first_aid_interval_per_rank * rank(entity, FIRST_AID)))
    cut += constitution_regen_cut(entity.get_stat('constitution'))
    return max(SETTINGS.first_aid_min_interval, SETTINGS.regen_interval - cut)


def lockpick_chance(entity: Entity, depth: int, locks: LockSettings = SETTINGS.locks) -> float:
    """Chance to pick a lock: 0.3 + 0.03 per Dex over 10 + 0.08 per Lockpicking rank − 0.01 per depth."""
    chance = (
        locks.pick_base
        + (entity.get_stat('dexterity') - 10) * locks.pick_per_dex
        + rank(entity, LOCKPICKING) * locks.pick_per_rank
        - depth * locks.pick_per_depth
    )
    return min(locks.pick_max, max(locks.pick_min, chance))


def bash_chance(entity: Entity, locks: LockSettings = SETTINGS.locks) -> float:
    """Chance to bash a locked door open: 0.15 + 0.03 per Str over 10, between 5 % and 60 %."""
    chance = locks.bash_base + (entity.get_stat('strength') - 10) * locks.bash_per_str
    return min(locks.bash_max, max(locks.bash_min, chance))

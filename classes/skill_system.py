"""Skills: values from 0 to 1000, raised by practice and skill points, and what they do.

``data/skills.json`` lists the skills (``name``, ``cost_multiplier``, ``description``, a
``school`` for magic skills) and a ``settings`` object with every tuning number. Values live
in ``Entity.skills`` (``SkillsComponent``). Only an entity whose skills ``learns`` (the
player) gains practice; monsters have 0 everywhere, which makes every hook neutral.

``RANK_POINTS`` (100) points are one rank, the unit of every ``*_per_rank`` setting: ``rank``
gives ``value / 100`` as a fraction, so every point counts. One point takes ``progress_per_rank
/ 100 * (value // 100 + 1) * cost_multiplier`` practice, and ``purchase_step`` (10) points cost
``ceil((value // 100 + 1) * cost_multiplier * point_cost_per_rank)`` skill points. The multiplier is the entity's
own aptitude when it has one (``SkillsComponent.aptitudes``), otherwise the skill's
``cost_multiplier``. Every hook returns the plain (pre-skill) value at 0 and draws no random
number.

Practice is an attempt at something of a ``difficulty`` from 0 to 1000 (``creature_difficulty``,
``depth_difficulty``, ``spell_difficulty``). What an event teaches (``settings.gains``) is
multiplied by ``challenge_factor`` (most near the entity's own value, nothing when far too easy),
by ``failure`` when it failed, and by ``repeat`` for every earlier lesson from the same source.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any, Iterable, Optional

from classes.bonuses import Source, at_least, extra_sources, share_sources, total
from classes.stat_effects import constitution_regen_cut

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.item import Equipment, Item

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
UNARMED = "Unarmed"
LIGHT_ARMOUR = "Light Armour"
HEAVY_ARMOUR = "Heavy Armour"
DODGING = "Dodging"
PERCEPTION = "Perception"
MEDITATION = "Meditation"
BARTERING = "Bartering"
ITEM_LORE = "Item Lore"
TRACKING = "Tracking"
SURVIVAL = "Survival"
REQUIRED_SKILLS = frozenset({
    STEALTH, BACKSTAB, LOCKPICKING, ARCHERY, THROWN, DUAL_WIELDING, SHIELDS, FIRST_AID, UNARMED, LIGHT_ARMOUR,
    HEAVY_ARMOUR, DODGING, PERCEPTION, MEDITATION, BARTERING, ITEM_LORE, TRACKING, SURVIVAL,
})

# The least of the usual footstep noise anyone makes.
WHISPER = 0.05
# Points of a skill in one rank, the unit of the ``*_per_rank`` settings.
RANK_POINTS = 100
# A gain is reported whenever it passes a multiple of this.
MESSAGE_STEP = 10
# Practice this close to a point (as a fraction of it) counts as the point: float rounding only.
_POINT_EPSILON = 1e-9

# Practice events and what earns them (the amounts are ``settings.gains``).
GAIN_EVENTS = frozenset({
    'weapon_hit', 'offhand_hit', 'backstab_hit', 'ranged_hit', 'thrown_hit', 'sneak_step',
    'spell_cast', 'spell_ward', 'spell_heal', 'disarm_attempt', 'lock_attempt', 'lock_opened', 'shield_block', 'shield_hit',
    'first_aid_heal', 'armoured_attack', 'dodge', 'trap_found', 'ambush_heard', 'mana_recovered', 'bargain',
    'item_handled', 'creature_met', 'travel_step', 'forage', 'camp',
})

# AI states in which a monster is unaware of the player (Backstab applies).
UNAWARE_STATES = frozenset({'asleep', 'idle'})
OFF_GUARD = 'off_guard'
UNAWARE_EFFECTS = ('sleep', OFF_GUARD)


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


@dataclass(frozen=True)
class ChallengeSettings:
    """How much an attempt teaches by its difficulty (see ``challenge_factor``)."""
    base: float = 100.0
    per_level: float = 30.0
    spell_base: float = 100.0
    spell_per_level: float = 80.0
    easy: float = 120.0
    hard: float = 100.0
    hopeless: float = 400.0
    hopeless_share: float = 0.15
    failure: float = 0.5
    repeat: float = 0.93


@dataclass(frozen=True)
class TrainingSettings:
    """What trainers teach and charge (``classes/training.py``)."""
    max_value: int = 400
    lesson: int = 20
    point_base: float = 2.5
    point_growth: float = 1.75
    per_town: int = 2


def _default_gains() -> dict[str, float]:
    return {event: 1.0 for event in GAIN_EVENTS}


@dataclass(frozen=True)
class SkillTitle:
    """What a skill of at least ``value`` is called."""
    value: int
    name: str


@dataclass(frozen=True)
class SkillSettings:
    max_value: int = 1000
    progress_per_rank: float = 40.0
    points_per_level: int = 20
    purchase_step: int = 10
    point_cost_per_rank: float = 2.0
    starting_value: int = 100
    titles: tuple[SkillTitle, ...] = (SkillTitle(0, "Novice"),)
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
    unarmed_accuracy_per_rank: float = 1.0
    unarmed_damage_per_rank: float = 1.0
    light_armour_max_weight: int = 12
    light_armour_defense_per_rank: float = 0.25
    heavy_armour_absorb_per_rank: float = 0.25
    dodge_defense_per_rank: float = 0.25
    perception_per_rank: float = 2.0
    ambush_hearing_per_rank: float = 0.1
    meditation_mana_per_rank: float = 0.02
    bargain_per_rank: float = 0.02
    worth_difficulty: float = 12.0
    tracking_radius_per_rank: float = 2.0
    survival_hunger_per_rank: float = 0.05
    survival_forage_per_rank: float = 0.003
    survival_camp_per_rank: float = 0.05
    locks: LockSettings = field(default_factory=LockSettings)
    challenge: ChallengeSettings = field(default_factory=ChallengeSettings)
    training: TrainingSettings = field(default_factory=TrainingSettings)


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
        elif f.name == 'challenge':
            challenge_unknown = set(value) - {cf.name for cf in fields(ChallengeSettings)}
            if challenge_unknown:
                raise ValueError(f"skills.json: unknown challenge settings {sorted(challenge_unknown)}")
            kwargs['challenge'] = ChallengeSettings(**{str(k): float(v) for k, v in dict(value).items()})
        elif f.name == 'training':
            training_unknown = set(value) - {tf.name for tf in fields(TrainingSettings)}
            if training_unknown:
                raise ValueError(f"skills.json: unknown training settings {sorted(training_unknown)}")
            training_kwargs: dict[str, Any] = {
                str(k): (float(v) if str(k).startswith('point_') else int(v)) for k, v in dict(value).items()
            }
            kwargs['training'] = TrainingSettings(**training_kwargs)
        elif f.name == 'titles':
            titles = tuple(sorted((SkillTitle(int(t['value']), str(t['name'])) for t in value),
                                  key=lambda t: t.value))
            if not titles or titles[0].value != 0:
                raise ValueError("skills.json: titles must start at value 0")
            kwargs['titles'] = titles
        elif f.name in ('max_value', 'points_per_level', 'purchase_step', 'starting_value', 'sneak_radius',
                        'offhand_max_weight', 'light_armour_max_weight', 'regen_interval', 'first_aid_min_interval'):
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
# Values, practice and points
# ----------------------------------------------------------------------

def value(entity: Entity, name: Optional[str]) -> int:
    """``entity``'s value in skill ``name`` (0 when untrained or ``name`` is None)."""
    if name is None:
        return 0
    return entity.skills.values.get(name, 0)


def rank(entity: Entity, name: Optional[str]) -> float:
    """``value`` in ranks of ``RANK_POINTS``, as a fraction: what every effect multiplies."""
    return value(entity, name) / RANK_POINTS


def has_rank(entity: Entity, name: str) -> bool:
    """At least one full rank: enough to pick locks or fight with two weapons."""
    return value(entity, name) >= RANK_POINTS


def _title(points: int) -> SkillTitle:
    return next(t for t in reversed(SETTINGS.titles) if points >= t.value)


def title(entity: Entity, name: str) -> str:
    """The title for the entity's value in ``name`` (Novice, Apprentice, ...)."""
    return _title(value(entity, name)).name


def title_progress(entity: Entity, name: str) -> float:
    """How far (0 to 1) the value is from its title to the next one; 1 at the last title."""
    points = value(entity, name)
    low = _title(points).value
    high = next((t.value for t in SETTINGS.titles if t.value > points), None)
    return 1.0 if high is None else (points - low) / (high - low)


def cost_multiplier(entity: Entity, name: str) -> float:
    """The entity's aptitude for ``name`` if it has one, else the skill's ``cost_multiplier``."""
    if name in entity.skills.aptitudes:
        return entity.skills.aptitudes[name]
    skill = SKILL_CONFIG.skills.get(name)
    return skill.cost_multiplier if skill is not None else 1.0


def _next_rank(entity: Entity, name: str) -> int:
    return value(entity, name) // RANK_POINTS + 1


def progress_needed(entity: Entity, name: str) -> float:
    """Practice needed for the next point: a hundredth of the rank it belongs to."""
    return SETTINGS.progress_per_rank * _next_rank(entity, name) * cost_multiplier(entity, name) / RANK_POINTS


def _rise_message(name: str, before: int, after: int) -> list[str]:
    """What the player reads after a gain: only when it passed a title or a multiple of ``MESSAGE_STEP``."""
    if _title(after) != _title(before):
        return [f"Your {name} skill rises to {after}: {_title(after).name}!"]
    if after // MESSAGE_STEP > before // MESSAGE_STEP:
        return [f"Your {name} skill rises to {after}!"]
    return []


def depth_difficulty(depth: int) -> float:
    """The difficulty of a lock, trap or wound at ``depth``: that of the creatures found there."""
    rules = SETTINGS.challenge
    return rules.base + rules.per_level * max(0, depth)


def creature_difficulty(creature: Entity) -> float:
    """The difficulty of fighting ``creature``, by its level (twice its challenge rating)."""
    return depth_difficulty(creature.level)


def worth_difficulty(gold: float) -> float:
    """The difficulty of judging or haggling over goods worth ``gold``."""
    return SETTINGS.challenge.base + SETTINGS.worth_difficulty * math.sqrt(max(0.0, gold))


def spell_difficulty(spell_level: int, against: float) -> float:
    """The difficulty of a cast: halfway between the spell's own and what it is cast ``against``
    (a creature's difficulty, or the depth's for healing)."""
    rules = SETTINGS.challenge
    return (rules.spell_base + rules.spell_per_level * spell_level + against) / 2


def challenge_factor(points: float, difficulty: float) -> float:
    """How much of its practice an attempt gives at skill value ``points``.

    1 from the value up to ``hard`` above it. Below, it falls to 0 at ``easy`` under the value;
    above, to ``hopeless_share`` at ``hopeless`` over it.
    """
    rules = SETTINGS.challenge
    gap = difficulty - points
    if gap < 0:
        return max(0.0, 1.0 + gap / rules.easy)
    if gap <= rules.hard:
        return 1.0
    over = min(1.0, (gap - rules.hard) / (rules.hopeless - rules.hard))
    return 1.0 - over * (1.0 - rules.hopeless_share)


def place(dungeon: str, depth: int, x: int, y: int) -> str:
    """The ``source`` of a lesson from a lock or trap: its spot."""
    return f"{whole_level(dungeon, depth)}:{x},{y}"


def whole_level(dungeon: str, depth: int) -> str:
    """The ``source`` of a lesson that comes from a whole level (resting there)."""
    return f"{dungeon}:{depth}"


def best_teacher(creatures: Iterable[Entity]) -> Entity:
    """The creature of several that an attempt on all of them counts for: the toughest that teaches."""
    return max(creatures, key=lambda c: (c.skills.teaches, c.level))


def _repeat_factor(entity: Entity, name: str, source: Entity | str | None) -> float:
    """What earlier lessons from ``source`` leave of this one, which is counted."""
    if source is None:
        return 1.0
    if isinstance(source, str):
        lessons, key = entity.skills.lessons, f"{name}@{source}"
    elif source.skills.teaches:
        lessons, key = source.skills.lessons, name
    else:
        return 0.0
    earlier = lessons.get(key, 0)
    lessons[key] = earlier + 1
    return SETTINGS.challenge.repeat ** earlier


def practice(entity: Entity, name: Optional[str], event: str, difficulty: Optional[float] = None,
             source: Entity | str | None = None, success: bool = True) -> list[str]:
    """An attempt with ``name`` at something of ``difficulty`` (``None``: as hard as suits the
    entity): adds its practice and returns the message to show, if any.

    ``source`` is the creature or ``place`` it was tried on, which teaches less each time.
    Nothing happens for an entity that does not learn, an unknown skill or a maxed one.
    """
    if name is None or not entity.skills.learns or name not in SKILL_CONFIG.skills:
        return []
    before = value(entity, name)
    gain = SETTINGS.gains.get(event, 0.0) * total(share_sources(entity, 'practice'))
    if difficulty is not None:
        gain *= challenge_factor(before, difficulty)
    if not success:
        gain *= SETTINGS.challenge.failure
    if gain <= 0:
        return []
    progress = entity.skills.progress.get(name, 0.0) + gain * _repeat_factor(entity, name, source)
    while (points := value(entity, name)) < SETTINGS.max_value:
        # All of this rank's points at once, so rounding can't build up point by point.
        needed = progress_needed(entity, name)
        room = min(RANK_POINTS - points % RANK_POINTS, SETTINGS.max_value - points)
        gained = min(room, math.floor(progress / needed + _POINT_EPSILON))
        if gained <= 0:
            break
        progress = max(0.0, progress - gained * needed)
        entity.skills.values[name] = points + gained
    else:
        progress = 0.0
    entity.skills.progress[name] = progress
    return _rise_message(name, before, value(entity, name))


def raise_value(entity: Entity, name: str, points: int) -> int:
    """Raise ``name`` by up to ``points`` without practice (a lesson, a book); returns the points
    gained. Practice toward the next point is kept, except at the maximum."""
    before = value(entity, name)
    after = max(before, min(SETTINGS.max_value, before + points))
    entity.skills.values[name] = after
    if after >= SETTINGS.max_value:
        entity.skills.progress[name] = 0.0
    return after - before


def point_cost(entity: Entity, name: str) -> int:
    """Skill points to buy ``purchase_step`` more of ``name``: ``ceil(next rank * multiplier *
    point_cost_per_rank)``, at least 1."""
    price = _next_rank(entity, name) * cost_multiplier(entity, name) * SETTINGS.point_cost_per_rank
    return max(1, math.ceil(price - _POINT_EPSILON))


def spend_points(entity: Entity, name: str) -> tuple[bool, str]:
    """Buy ``purchase_step`` more of ``name`` with skill points; returns (bought, message).

    Practice toward the next point is kept: it is less than one point, and points never get cheaper.
    """
    if name not in SKILL_CONFIG.skills:
        return False, "There is no such skill."
    before = value(entity, name)
    if before >= SETTINGS.max_value:
        return False, f"Your {name} skill is already at its peak."
    cost = point_cost(entity, name)
    if entity.skills.points < cost:
        return False, f"Raising {name} costs {cost} skill points; you have {entity.skills.points}."
    entity.skills.points -= cost
    after = min(SETTINGS.max_value, before + SETTINGS.purchase_step)
    entity.skills.values[name] = after
    if after >= SETTINGS.max_value:
        entity.skills.progress[name] = 0.0
    message = _rise_message(name, before, after)
    return True, message[0] if message else f"Your {name} skill rises to {after}!"


def grant_level_points(entity: Entity) -> None:
    """A level gained: ``points_per_level`` skill points for an entity that learns."""
    if entity.skills.learns:
        entity.skills.points += int(total(level_point_sources(entity)))


def level_point_sources(entity: Entity) -> list[Source]:
    """The skill points a new level brings."""
    return [("Base", SETTINGS.points_per_level), *extra_sources(entity, 'level_points')]


def apply_starting_skills(entity: Entity, names: list[str]) -> None:
    """A new character: it learns from now on, and each named skill starts at ``starting_value``.

    Unknown names are ignored. Used for a character's free skill picks (``class_loader.apply_class``).
    """
    entity.skills.learns = True
    for name in names:
        if name in SKILL_CONFIG.skills:
            entity.skills.values[name] = max(value(entity, name), SETTINGS.starting_value)


def skills_to_dict(entity: Entity) -> dict[str, Any]:
    s = entity.skills
    return {
        'values': dict(s.values),
        'progress': dict(s.progress),
        'points': s.points,
        'aptitudes': dict(s.aptitudes),
        'learns': s.learns,
        'lessons': dict(s.lessons),
        'books_read': sorted(s.books_read),
    }


def skills_from_dict(entity: Entity, data: dict[str, Any]) -> None:
    """Restore ``entity.skills`` from ``skills_to_dict`` output; unknown skills are dropped."""
    known = SKILL_CONFIG.skills
    s = entity.skills
    s.values = {str(k): int(v) for k, v in dict(data.get('values', {})).items() if k in known}
    s.progress = {str(k): float(v) for k, v in dict(data.get('progress', {})).items() if k in known}
    s.points = int(data.get('points', 0))
    s.aptitudes = {str(k): float(v) for k, v in dict(data.get('aptitudes', {})).items() if k in known}
    s.learns = bool(data.get('learns', True))
    s.lessons = {str(k): int(v) for k, v in dict(data.get('lessons', {})).items()}
    s.books_read = {str(name) for name in data.get('books_read', [])}


# ----------------------------------------------------------------------
# Hooks (each is neutral at 0; "rank" is ``rank``, a fraction)
# ----------------------------------------------------------------------

def footstep_noise(entity: Entity, base: float) -> float:
    """Footstep noise after Stealth: ``base`` × (1 − 0.07 × rank), never below 30 % of it."""
    return base * total(noise_sources(entity))


def noise_sources(entity: Entity) -> list[Source]:
    """The share of the usual footstep noise the entity makes. Skill alone stops at
    ``stealth_min_noise_factor``; traits and perks can go on to a whisper."""
    skilled = at_least(SETTINGS.stealth_min_noise_factor, [
        ("Base", 1.0), (STEALTH, -SETTINGS.stealth_noise_per_rank * rank(entity, STEALTH))])
    return at_least(WHISPER, [*skilled, *extra_sources(entity, 'noise')])


def is_unaware(target: Entity) -> bool:
    """A monster that is asleep or idle has not noticed the attacker; one off guard doesn't see the blow coming."""
    return target.ai_state.state in UNAWARE_STATES or any(
        target.has_effect(effect) for effect in UNAWARE_EFFECTS)


def backstab_multiplier(attacker: Entity, target: Entity) -> float:
    """Melee damage multiplier on an unaware target: 1 + 0.25 × Backstab rank (1.0 otherwise)."""
    if not is_unaware(target):
        return 1.0
    return 1.0 + SETTINGS.backstab_per_rank * rank(attacker, BACKSTAB)


def weapon_skill(weapon: Optional[Equipment]) -> Optional[str]:
    """The skill a weapon trains; Unarmed without one."""
    return weapon.skill if weapon is not None else UNARMED


def weapon_bonuses(entity: Entity, weapon: Optional[Equipment]) -> tuple[float, float]:
    """(accuracy, damage) from the wielded weapon's skill: +1.0 and +0.25 per rank; bare hands
    get +1.0 damage per rank from Unarmed."""
    r = rank(entity, weapon_skill(weapon))
    if weapon is None:
        return SETTINGS.unarmed_accuracy_per_rank * r, SETTINGS.unarmed_damage_per_rank * r
    return SETTINGS.weapon_accuracy_per_rank * r, SETTINGS.weapon_damage_per_rank * r


def ranged_bonuses(entity: Entity, fired: bool) -> tuple[float, float]:
    """(accuracy, damage) for a shot (Archery) or a throw (Thrown Weapons)."""
    if fired:
        r = rank(entity, ARCHERY)
        return SETTINGS.archery_accuracy_per_rank * r, SETTINGS.archery_damage_per_rank * r
    r = rank(entity, THROWN)
    return SETTINGS.thrown_accuracy_per_rank * r, SETTINGS.thrown_damage_per_rank * r


def school_rank(entity: Entity, school: str) -> float:
    """The entity's rank in the skill for spell ``school``."""
    return rank(entity, school_skill(school))


def learn_fail_reduction(entity: Entity, school: str) -> float:
    """How much the school's rank lowers a spellbook's fail chance (0.04 per rank)."""
    return SETTINGS.magic_learn_per_rank * school_rank(entity, school)


def spell_power_bonus(entity: Entity, school: str) -> int:
    """Extra spell power from the school's rank, rounded down."""
    per_rank = SETTINGS.evocation_power_per_rank if school.lower() == 'evocation' else SETTINGS.magic_power_per_rank
    return int(per_rank * school_rank(entity, school))


def disarm_rank(entity: Entity) -> float:
    """The Lockpicking rank used for trap disarming."""
    return rank(entity, LOCKPICKING)


def shield_defense(entity: Entity) -> float:
    """Defense from Shields: 0.5 per rank, only while a shield is worn."""
    if entity.worn_shield is None:
        return 0.0
    return SETTINGS.shield_defense_per_rank * rank(entity, SHIELDS)


def armour_skill(entity: Entity) -> Optional[str]:
    """Light or Heavy Armour by the weight of the body armour worn; ``None`` without any."""
    worn = next((slot['item'] for slot in entity.equipment.values() if slot['name'] == 'armor'), None)
    if worn is None:
        return None
    return LIGHT_ARMOUR if worn.weight <= SETTINGS.light_armour_max_weight else HEAVY_ARMOUR


def light_armour_defense(entity: Entity) -> float:
    """Defense from Light Armour: 0.25 per rank while light body armour is worn."""
    if value(entity, LIGHT_ARMOUR) == 0 or armour_skill(entity) != LIGHT_ARMOUR:
        return 0.0
    return SETTINGS.light_armour_defense_per_rank * rank(entity, LIGHT_ARMOUR)


def heavy_armour_absorption(entity: Entity) -> int:
    """Damage taken off each hit by Heavy Armour: 0.25 per rank, rounded down, while heavy body armour is worn."""
    if value(entity, HEAVY_ARMOUR) == 0 or armour_skill(entity) != HEAVY_ARMOUR:
        return 0
    return int(SETTINGS.heavy_armour_absorb_per_rank * rank(entity, HEAVY_ARMOUR))


def dodge_defense(entity: Entity) -> float:
    """Defense from Dodging: 0.25 per rank, none in heavy body armour."""
    if value(entity, DODGING) == 0 or armour_skill(entity) == HEAVY_ARMOUR:
        return 0.0
    return SETTINGS.dodge_defense_per_rank * rank(entity, DODGING)


def practice_defending(defender: Entity, attacker: Entity, hit: bool) -> list[str]:
    """A melee attack on ``defender`` trains the shield and body armour worn, and Dodging out of heavy
    armour; an attack that misses is a success."""
    if not defender.skills.learns:
        return []
    against = creature_difficulty(attacker)
    messages: list[str] = []
    if defender.worn_shield is not None:
        messages += practice(defender, SHIELDS, 'shield_hit' if hit else 'shield_block', against, attacker)
    worn = armour_skill(defender)
    messages += practice(defender, worn, 'armoured_attack', against, attacker, not hit)
    if worn != HEAVY_ARMOUR:
        messages += practice(defender, DODGING, 'dodge', against, attacker, not hit)
    return messages


def perception_bonus(entity: Entity) -> float:
    """Points of the Perception stat the skill adds when looking for traps: 2 per rank."""
    return SETTINGS.perception_per_rank * rank(entity, PERCEPTION)


def ambush_hearing(entity: Entity) -> float:
    """Chance to hear where a monster arrives out of sight: 0.1 per rank of Perception."""
    return SETTINGS.ambush_hearing_per_rank * rank(entity, PERCEPTION)


def meditation_mana(entity: Entity) -> float:
    """Mana recovered per turn on top of Willpower's: 0.02 per rank of Meditation."""
    return SETTINGS.meditation_mana_per_rank * rank(entity, MEDITATION)


def bargain_factor(entity: Entity) -> float:
    """Multiplier on what the entity pays: 1 minus 0.02 per rank of Bartering."""
    return 1.0 - SETTINGS.bargain_per_rank * rank(entity, BARTERING)


def full_worth(item: Item) -> float:
    """What an item is really worth, with everything about it known: base, enchantment and affixes."""
    affixes = getattr(item, 'affixes', ())
    return item.gold_value * (1 + 0.25 * abs(getattr(item, 'enchantment', 0))) + sum(a.value for a in affixes)


def recognises(entity: Entity, item: Item) -> bool:
    """Item Lore high enough to know ``item`` by handling it."""
    return value(entity, ITEM_LORE) >= worth_difficulty(full_worth(item))


def tracking_radius(entity: Entity) -> int:
    """How far off the player knows of creatures out of sight: 2 tiles per rank of Tracking."""
    return int(SETTINGS.tracking_radius_per_rank * rank(entity, TRACKING))


def sensing_sources(entity: Entity) -> list[Source]:
    """How far off the player senses creatures out of sight: ``tracking_radius`` and what traits add.
    Only ``tracking_radius`` counts for practice, so a gift doesn't train the skill."""
    return [(TRACKING, tracking_radius(entity)), *extra_sources(entity, 'sensing')]


def spares_hunger(entity: Entity, turn: int) -> bool:
    """Survival: whether a travel step on ``turn`` costs no hunger (5 % of steps per rank, spread evenly)."""
    share = int(100 * SETTINGS.survival_hunger_per_rank * rank(entity, SURVIVAL))
    return turn * share % 100 < share


def forage_chance(entity: Entity) -> float:
    """Survival: chance to find something to eat on a travel step, 0.003 per rank."""
    return SETTINGS.survival_forage_per_rank * rank(entity, SURVIVAL)


def camp_safety(entity: Entity) -> float:
    """Survival: multiplier on the chance that a wandering monster comes while resting."""
    return max(0.0, 1.0 - SETTINGS.survival_camp_per_rank * rank(entity, SURVIVAL))


def is_one_handed(item: Equipment) -> bool:
    """A melee weapon light enough to wield in the off hand (weight ≤ ``offhand_max_weight``)."""
    return item.slot == 'weapon' and item.launches is None and item.weight <= SETTINGS.offhand_max_weight


def can_dual_wield(entity: Entity) -> bool:
    """A full rank of Dual Wielding lets a one-handed weapon go in the shield slot."""
    return has_rank(entity, DUAL_WIELDING)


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
    return int(total(regen_sources(entity)))


def regen_sources(entity: Entity) -> list[Source]:
    return at_least(SETTINGS.first_aid_min_interval, [
        ("Base", SETTINGS.regen_interval),
        (FIRST_AID, -int(round(SETTINGS.first_aid_interval_per_rank * rank(entity, FIRST_AID)))),
        ("Constitution", -constitution_regen_cut(entity.get_stat('constitution'))),
        *extra_sources(entity, 'healing_interval')])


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


def effect_text(entity: Entity, name: str) -> str:
    """What the entity's value in ``name`` does now, in a few words for the skill screen."""
    r = rank(entity, name)
    if name == STEALTH:
        return f"noise -{100 - footstep_noise(entity, 100):.0f}%"
    if name == BACKSTAB:
        return f"unaware foes +{100 * SETTINGS.backstab_per_rank * r:.0f}%"
    if name == LOCKPICKING:
        if not has_rank(entity, name):
            return f"disarm +{SETTINGS.lockpick_disarm_per_rank * r:.1f}, pick at {RANK_POINTS}"
        return f"disarm +{SETTINGS.lockpick_disarm_per_rank * r:.1f}, pick +{100 * SETTINGS.locks.pick_per_rank * r:.0f}%"
    if name == DUAL_WIELDING:
        if not has_rank(entity, name):
            return f"off hand at {RANK_POINTS}"
        accuracy, share = offhand_modifiers(entity)
        return f"hit {accuracy:.1f}, dmg {100 * share:.0f}%"
    if name == SHIELDS:
        return f"defense +{SETTINGS.shield_defense_per_rank * r:.2f}"
    if name == FIRST_AID:
        return f"heal every {regen_interval(entity)} turns"
    if name == LIGHT_ARMOUR:
        return f"defense +{SETTINGS.light_armour_defense_per_rank * r:.2f}"
    if name == HEAVY_ARMOUR:
        return f"absorbs {int(SETTINGS.heavy_armour_absorb_per_rank * r)} more"
    if name == DODGING:
        return f"defense +{SETTINGS.dodge_defense_per_rank * r:.2f}"
    if name == PERCEPTION:
        return f"traps +{perception_bonus(entity):.1f}, hear {100 * ambush_hearing(entity):.0f}%"
    if name == MEDITATION:
        return f"mana +{meditation_mana(entity):.2f} a turn"
    if name == BARTERING:
        return f"prices -{100 * (1 - bargain_factor(entity)):.0f}%"
    if name == ITEM_LORE:
        worth = max(0.0, value(entity, name) - SETTINGS.challenge.base) / SETTINGS.worth_difficulty
        return f"knows up to {worth * worth:.0f} gold"
    if name == TRACKING:
        return f"senses {tracking_radius(entity)} tiles away"
    if name == SURVIVAL:
        return (f"hunger -{100 * SETTINGS.survival_hunger_per_rank * r:.0f}%, "
                f"camp -{100 * (1 - camp_safety(entity)):.0f}%")
    if name == UNARMED:
        return f"hit +{SETTINGS.unarmed_accuracy_per_rank * r:.2f}, dmg +{SETTINGS.unarmed_damage_per_rank * r:.2f}"
    school = SKILL_CONFIG.skills[name].school
    if school is not None:
        return f"power +{spell_power_bonus(entity, school)}, fail -{100 * learn_fail_reduction(entity, school):.0f}%"
    if name in (ARCHERY, THROWN):
        accuracy, damage = ranged_bonuses(entity, fired=name == ARCHERY)
    else:
        accuracy, damage = SETTINGS.weapon_accuracy_per_rank * r, SETTINGS.weapon_damage_per_rank * r
    return f"hit +{accuracy:.2f}, dmg +{damage:.2f}"

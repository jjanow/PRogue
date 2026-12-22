"""Magic: spells loaded from ``data/spells.json``, learning them from spellbooks, and casting.

The player and monsters cast through the same ``cast`` function. Area resolution
(``bolt_hits``, ``beam_hits``, ``ball_hits``) is pure so it can be tested without a game:
a bolt stops at the first creature, a beam passes through every creature on its line,
and a ball flies like a bolt and bursts at the landing point, reaching every creature
within its radius that the burst has a clear line to (the caster included).
"""
from __future__ import annotations

import json
import os
from classes import effects, perks
from classes import rng as random
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from classes.ranged import trace_flight
from classes.targeting import BLOCKING_TILES, blocking_tiles, chebyshev, project_path
from classes.skill_system import is_unaware, learn_fail_reduction, school_skill, spell_power_bonus

if TYPE_CHECKING:
    from classes.entity import Entity

SPELLS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'spells.json')

TARGETING_KINDS = ('self', 'bolt', 'ball', 'beam')
EFFECT_KINDS = ('damage', 'heal', 'poison', 'teleport', 'ward', 'status')

# The temporary boost a ward spell sets (read by ``Entity.defense``).
WARD_BOOST = 'defense'

# Learning a spell: the chance to fail at margin 0 (Int equal to 2 x level + 6),
# how much each point of margin moves it, and its bounds.
LEARN_BASE_FAIL = 0.25
LEARN_FAIL_PER_POINT = 0.05
LEARN_MIN_FAIL = 0.05
LEARN_MAX_FAIL = 0.95

# Mana regeneration per turn: a base plus a share of willpower.
MANA_REGEN_BASE = 0.02
MANA_REGEN_PER_WIL = 0.005

# Tiles a creature can stand on (open doors included).
_WALKABLE = ('.', '/')


@dataclass(frozen=True)
class Spell:
    id: str
    name: str
    school: str
    level: int
    mana_cost: int
    range: int
    targeting: str
    effect: str
    power_min: int
    power_max: int
    power_scaling: float
    radius: int = 0
    damage_type: str = 'magic'
    duration: int = 0
    description: str = ''
    # The status effect a ``status`` spell puts on its targets (``data/effects.json``).
    status: str = ''


def _parse_spell(data: dict[str, Any], scripted: Collection[str] = ()) -> Spell:
    targeting = str(data['targeting'])
    effect = str(data['effect'])
    if targeting not in TARGETING_KINDS:
        raise ValueError(f"Spell '{data.get('id')}': unknown targeting '{targeting}'")
    if effect not in EFFECT_KINDS and effect not in scripted:
        raise ValueError(f"Spell '{data.get('id')}': unknown effect '{effect}'")
    if (effect == 'status') != bool(data.get('status')):
        raise ValueError(f"Spell '{data.get('id')}': a 'status' spell, and only that, needs a 'status' effect ID")
    power: dict[str, Any] = data.get('power', {})
    return Spell(
        id=str(data['id']),
        name=str(data['name']),
        school=str(data.get('school', 'evocation')),
        level=int(data.get('level', 1)),
        mana_cost=int(data['mana_cost']),
        range=int(data.get('range', 0)),
        targeting=targeting,
        effect=effect,
        power_min=int(power.get('min', 0)),
        power_max=int(power.get('max', power.get('min', 0))),
        power_scaling=float(data.get('power_scaling', 0.0)),
        radius=int(data.get('radius', 0)),
        damage_type=str(data.get('damage_type', 'magic')),
        duration=int(data.get('duration', 0)),
        description=str(data.get('description', '')),
        status=str(data.get('status', '')),
    )


def load_spells(path: str = SPELLS_PATH) -> dict[str, Spell]:
    with open(path, 'r') as f:
        raw: list[dict[str, Any]] = json.load(f)
    return spells_from_records(raw)


def parse_spell(data: dict[str, Any], scripted: Collection[str] = ()) -> Spell:
    """One spell from its JSON record (``ValueError`` for unknown targeting or effects; effect
    names in ``scripted`` are registered by pack scripts)."""
    return _parse_spell(data, scripted)


def spells_from_records(raw: list[dict[str, Any]], scripted: Collection[str] = ()) -> dict[str, Spell]:
    spells: dict[str, Spell] = {}
    for entry in raw:
        spell = _parse_spell(entry, scripted)
        if spell.id in spells:
            raise ValueError(f"Duplicate spell id '{spell.id}'")
        spells[spell.id] = spell
    return spells


SPELLS: dict[str, Spell] = load_spells()


def install_spells(spells: dict[str, Spell]) -> None:
    """Replace the loaded spells in place, so modules that imported ``SPELLS`` see them."""
    SPELLS.clear()
    SPELLS.update(spells)


def get_spell(spell_id: str) -> Optional[Spell]:
    return SPELLS.get(spell_id)


# ----------------------------------------------------------------------
# Stats
# ----------------------------------------------------------------------

def max_mana_for(intelligence: int, level: int) -> int:
    """Maximum mana: Int plus two per character level past the first."""
    return 5 + intelligence + 2 * max(0, level - 1)


def mana_regen_per_turn(willpower: float) -> float:
    return MANA_REGEN_BASE + MANA_REGEN_PER_WIL * max(0.0, willpower)


def regenerate_mana(entity: Entity, bonus: float = 0.0, multiplier: float = 1.0) -> None:
    """One turn of mana regeneration from Willpower and any class bonus, times ``multiplier``
    (the rest multiplier while resting)."""
    if entity.mana < entity.max_mana:
        recovered = (mana_regen_per_turn(entity.get_stat('willpower')) + bonus) * multiplier
        entity.mana = min(entity.max_mana, entity.mana + recovered)


def spell_power(spell: Spell, caster: Entity, rng: random.Random | None = None) -> int:
    """The spell's rolled power plus its share of the caster's intelligence."""
    r = rng or random
    roll = r.randint(spell.power_min, max(spell.power_min, spell.power_max))
    skill_bonus = spell_power_bonus(caster, spell.school)
    return max(0, roll + int(caster.get_stat('intelligence') * spell.power_scaling) + skill_bonus)


def apply_starting_magic(entity: Entity, spells: Sequence[str]) -> None:
    """A new character: full mana sized by Int and level, and the starting spells (known ids only)."""
    entity.max_mana = max_mana_for(entity.intelligence, entity.level)
    entity.mana = entity.max_mana
    entity.known_spells = [s for s in spells if s in SPELLS]


# ----------------------------------------------------------------------
# Learning
# ----------------------------------------------------------------------

def learn_fail_chance(intelligence: float, spell_level: int, skill_reduction: float = 0.0) -> float:
    """Chance that studying a spellbook fails: higher for spells above the reader's Int,
    lower by ``skill_reduction`` (the school skill's ``learn_fail_reduction``)."""
    margin = intelligence - (2 * spell_level + 6)
    chance = LEARN_BASE_FAIL - LEARN_FAIL_PER_POINT * margin - skill_reduction
    return min(LEARN_MAX_FAIL, max(LEARN_MIN_FAIL, chance))


def learn_spell(entity: Entity, spell: Spell, rng: random.Random | None = None) -> tuple[bool, str]:
    """Study ``spell``; returns (learned, message). Knowing it already is not a failure roll."""
    if spell.id in entity.known_spells:
        return False, f"You already know {spell.name}."
    r = rng or random
    reduction = learn_fail_reduction(entity, spell.school)
    if r.random() < learn_fail_chance(entity.get_stat('intelligence'), spell.level, reduction):
        return False, "You fail to grasp the spell, and the book crumbles to dust."
    entity.known_spells.append(spell.id)
    return True, f"You learn {spell.name}!"


# ----------------------------------------------------------------------
# Area resolution
# ----------------------------------------------------------------------

def _living_at(creatures: Sequence[Entity], point: tuple[int, int]) -> Optional[Entity]:
    return next((c for c in creatures if c.health > 0 and (c.x, c.y) == point), None)


def _extended_path(
    grid: Sequence[Sequence[str]], start: tuple[int, int], aim: tuple[int, int], max_range: int,
    blocking: frozenset[str] = BLOCKING_TILES,
) -> list[tuple[int, int]]:
    """Tiles from ``start`` along the line through ``aim`` up to ``max_range``, stopping at walls."""
    if aim == start:
        return []
    dx, dy = aim[0] - start[0], aim[1] - start[1]
    steps = max(abs(dx), abs(dy))
    scale = max(1, -(-max_range // steps))
    far = (start[0] + dx * scale, start[1] + dy * scale)
    return [p for p in project_path(grid, start, far, blocking) if chebyshev(start, p) <= max_range]


def bolt_hits(
    grid: Sequence[Sequence[str]], start: tuple[int, int], aim: tuple[int, int],
    creatures: Sequence[Entity], max_range: int,
    blocking: frozenset[str] = BLOCKING_TILES,
) -> tuple[list[tuple[int, int]], list[Entity]]:
    """A bolt: the path it flies and the first living creature on it (if any)."""
    flight = trace_flight(grid, start, aim, creatures, max_range, blocking)
    return flight.path, ([flight.target] if flight.target is not None else [])


def beam_hits(
    grid: Sequence[Sequence[str]], start: tuple[int, int], aim: tuple[int, int],
    creatures: Sequence[Entity], max_range: int,
    blocking: frozenset[str] = BLOCKING_TILES,
) -> tuple[list[tuple[int, int]], list[Entity]]:
    """A beam: every living creature on the line up to the first wall or max range."""
    path = _extended_path(grid, start, aim, max_range, blocking)
    hits: list[Entity] = []
    for point in path:
        found = _living_at(creatures, point)
        if found is not None:
            hits.append(found)
    return path, hits


def burst_tiles(
    grid: Sequence[Sequence[str]], center: tuple[int, int], radius: int,
    blocking: frozenset[str] = BLOCKING_TILES,
) -> list[tuple[int, int]]:
    """Tiles within ``radius`` (Chebyshev) of ``center`` that the burst reaches without crossing a wall."""
    tiles = [center]
    cx, cy = center
    for y in range(cy - radius, cy + radius + 1):
        for x in range(cx - radius, cx + radius + 1):
            if (x, y) == center or not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
                continue
            if grid[y][x] in blocking:
                continue
            path = project_path(grid, center, (x, y), blocking)
            if path and path[-1] == (x, y):
                tiles.append((x, y))
    return tiles


def ball_hits(
    grid: Sequence[Sequence[str]], start: tuple[int, int], aim: tuple[int, int],
    creatures: Sequence[Entity], max_range: int, radius: int,
    blocking: frozenset[str] = BLOCKING_TILES,
) -> tuple[tuple[int, int], list[Entity]]:
    """A ball: where it bursts (the aimed tile, or the first creature or wall before it)
    and every living creature the burst reaches, nearest the centre first."""
    # Unlike a missile, the ball does not fly on past the aimed tile.
    flight = trace_flight(grid, start, aim, creatures, min(max_range, chebyshev(start, aim)), blocking)
    center = flight.landing
    reach = set(burst_tiles(grid, center, radius, blocking))
    hits = [c for c in creatures if c.health > 0 and (c.x, c.y) in reach]
    hits.sort(key=lambda c: chebyshev(center, (c.x, c.y)))
    return center, hits


# ----------------------------------------------------------------------
# Casting
# ----------------------------------------------------------------------

def _empty_entities() -> list[Entity]:
    return []


@dataclass
class CastResult:
    """What a cast did: the creatures it reached and those it killed."""

    hits: list[Entity] = field(default_factory=_empty_entities)
    killed: list[Entity] = field(default_factory=_empty_entities)
    center: Optional[tuple[int, int]] = None


def _teleport(
    caster: Entity, spell: Spell, grid: Sequence[Sequence[str]],
    creatures: Sequence[Entity], rng: random.Random | Any,
    ground: Collection[tuple[int, int]] | None = None,
) -> bool:
    """Blink to a free walkable tile in range; ``ground`` replaces the floor test (the overworld,
    where a blink over water or a ridge could strand the caster)."""
    occupied = {(c.x, c.y) for c in creatures if c.health > 0}
    spots = [
        (x, y)
        for y in range(caster.y - spell.range, caster.y + spell.range + 1)
        for x in range(caster.x - spell.range, caster.x + spell.range + 1)
        if 0 <= y < len(grid) and 0 <= x < len(grid[y])
        and (grid[y][x] in _WALKABLE if ground is None else (x, y) in ground) and (x, y) not in occupied
        and chebyshev((x, y), (caster.x, caster.y)) >= 2
    ]
    if not spots:
        return False
    caster.x, caster.y = rng.choice(spots)
    effects.remove(caster, effects.ROOT)
    return True


def apply_spell(
    spell: Spell, caster: Entity, target: Entity, power: int,
    messages: list[str], player: Optional[Entity], game: Any = None,
) -> list[Entity]:
    """Apply ``spell`` to ``target``; returns other creatures a scripted effect killed."""
    you = target is player
    if spell.effect not in EFFECT_KINDS:
        from classes import scripting
        if spell.effect not in scripting.active().spell_effects:
            messages.append(f"The {spell.name.lower()} fizzles.")
            return []
        ctx = scripting.run_spell_effect(game, spell.effect, spell.id, caster, target, power, messages)
        return [e for e in ctx.killed if e is not target]
    if spell.effect == 'damage':
        dealt = target.resisted(spell.damage_type, power) if power > 0 else 0
        dealt = perks.damage_taken(target, dealt, perks.Moment('spell', target=caster, spell=spell))
        target.health -= dealt
        if dealt <= 0:
            messages.append(f"{'You are' if you else target.name + ' is'} unharmed.")
        else:
            messages.append(f"The {spell.name.lower()} hits {'you' if you else target.name} for {dealt} damage.")
    elif spell.effect == 'heal':
        before = target.health
        target.health = min(target.max_health, target.health + perks.healed(target, power))
        gained = int(target.health - before)
        if you:
            messages.append(f"You feel better. (+{gained} HP)" if gained else "You are already at full health.")
        elif gained:
            messages.append(f"{target.name} looks healthier.")
    elif spell.effect == 'poison':
        if power <= 0 or not target.resisted('poison', power):
            messages.append(f"{'You resist' if you else target.name + ' resists'} the poison.")
        else:
            # Keep the raw potency; each poison tick applies the target's resistance.
            target.apply_poison(power, max(1, spell.duration))
            messages.append("You are poisoned!" if you else f"{target.name} is poisoned!")
    elif spell.effect == 'status':
        effects.inflict(target, spell.status, messages, spell.duration or None, power or None, source=caster.name)
    elif spell.effect == 'ward':
        target.apply_temporary_boost(WARD_BOOST, power, max(1, spell.duration))
        if you:
            messages.append(f"A shell of force surrounds you. (+{power} defense for {max(1, spell.duration)} turns)")
        else:
            messages.append(f"A shell of force surrounds {target.name}.")
    return []


def cast(
    caster: Entity,
    spell: Spell,
    aim: tuple[int, int],
    grid: Sequence[Sequence[str]],
    creatures: Sequence[Entity],
    messages: list[str],
    player: Optional[Entity] = None,
    rng: random.Random | None = None,
    game: Any = None,
) -> Optional[CastResult]:
    """Cast ``spell`` from ``caster`` at ``aim``: pay its mana, resolve its area, apply its effect.

    ``creatures`` are every creature that can be hit (the player and monsters,
    the caster included). ``player`` only changes how messages are worded.
    Returns ``None`` (nothing spent) when the caster lacks the mana. ``game`` gives scripted
    effects and ``spell_cast`` hooks (``classes/scripting.py``) the run; creatures they kill
    are added to the result's hits and kills.
    """
    r: Any = rng or random
    if caster.mana < spell.mana_cost:
        if caster is player:
            messages.append(f"You don't have enough mana to cast {spell.name}.")
        return None
    caster.mana -= spell.mana_cost
    origin = (caster.x, caster.y)
    messages.append(
        f"You cast {spell.name}." if caster is player else f"The {caster.name} casts {spell.name}."
    )
    result = CastResult()
    blocking = blocking_tiles(game is not None and game.in_overworld)
    if spell.targeting == 'self':
        if spell.effect == 'teleport':
            ground: set[tuple[int, int]] | None = (
                game.overworld_ground() if game is not None and game.in_overworld else None)
            if not _teleport(caster, spell, grid, creatures, r, ground):
                messages.append("The spell fizzles: there is nowhere to go.")
            else:
                if caster is player:
                    messages.append("You blink to a new spot.")
                perks.emit(caster, 'cast', perks.Moment('spell', school_skill(spell.school) or '', spell=spell))
            _record_script_kills(result, _notify_cast(game, caster, spell, messages), messages, player)
            return result
        result.hits = [caster]
    elif spell.targeting == 'bolt':
        _, result.hits = bolt_hits(grid, origin, aim, creatures, spell.range, blocking)
    elif spell.targeting == 'beam':
        _, result.hits = beam_hits(grid, origin, aim, creatures, spell.range, blocking)
    else:
        result.center, result.hits = ball_hits(grid, origin, aim, creatures, spell.range, spell.radius, blocking)
        messages.append(f"The {spell.name.lower()} bursts!")
    if not result.hits and spell.targeting in ('bolt', 'beam'):
        messages.append(f"The {spell.name.lower()} hits nothing.")
    power = spell_power(spell, caster, r)
    skill = school_skill(spell.school) or ''
    extra: list[Entity] = []
    for target in list(result.hits):
        was_alive = target.health > 0
        reach = chebyshev(origin, (target.x, target.y))
        moment = perks.Moment('spell', skill, target, reach, is_unaware(target), spell=spell)
        tuned = round(perks.modify(caster, 'spell_power', power, moment)) if power > 0 else power
        extra.extend(apply_spell(spell, caster, target, tuned, messages, player, game))
        if target is not caster:
            moment.killed = target.health <= 0
            perks.emit(caster, 'hit', moment)
            perks.emit(target, 'struck', perks.Moment('spell', target=caster, distance=reach, spell=spell))
        if was_alive and target.health <= 0:
            result.killed.append(target)
            if target is not player:
                messages.append(f"{target.name} is defeated!")
    extra.extend(_notify_cast(game, caster, spell, messages))
    _record_script_kills(result, extra, messages, player)
    perks.emit(caster, 'cast', perks.Moment('spell', skill, spell=spell, power=power,
                                            targets=[t for t in result.hits if t is not caster]))
    return result


def _notify_cast(game: Any, caster: Entity, spell: Spell, messages: list[str]) -> list[Entity]:
    """Run the packs' ``spell_cast`` hooks; returns the creatures they killed."""
    from classes import scripting
    return scripting.notify(game, 'spell_cast', user=caster, spell_id=spell.id, effect=spell.effect,
                            messages=messages)


def _record_script_kills(result: CastResult, killed: Sequence[Entity], messages: list[str],
                         player: Optional[Entity]) -> None:
    """Add creatures pack scripts killed to the cast's hits and kills, so callers credit them."""
    for victim in killed:
        if victim not in result.killed:
            result.killed.append(victim)
            if victim not in result.hits:
                result.hits.append(victim)
            if victim is not player:
                messages.append(f"{victim.name} is defeated!")

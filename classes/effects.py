"""Timed status effects for the player and monsters: one engine, one set of rules.

An effect is a record in ``data/effects.json`` (packs add or replace records in their own
``effects.json``); an entity carries at most one ``ActiveEffect`` per effect ID in
``entity.status_comp.effects``. Callers use effect IDs only:

- ``apply(target, id, turns, magnitude, source)`` returns whether it took; ``inflict`` also logs it
- ``entity.has_effect(id)``, ``status_comp.turns(id)`` / ``.magnitude(id)``, ``blocker(entity, action)``
- ``remove(entity, id)``
- ``tick_timed`` / ``tick_periodic``: one turn (``StatusSystem`` calls them); ``elapse``: many turns off level

**Loss of control** (``control`` records): stun, sleep, fear, charm, confuse, root, blind. Partial
resistance shortens it, a boss takes it for half as long, and when it ends on a boss or the player
they are ``steadfast`` for a few turns: no new loss of control takes hold, nor does one while
another lasts. So nobody can be held forever.
"""
from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from classes import rng as random
from classes.bonuses import Source, total
from classes.ecs import ActiveEffect, BoostEffect

if TYPE_CHECKING:
    from classes.entity import Entity

EFFECTS_PATH = Path(__file__).parent.parent / 'data' / 'effects.json'

POISON = 'poison'
BURN = 'burn'
CHILL = 'chill'
SLEEP = 'sleep'
ROOT = 'root'
STEADFAST = 'steadfast'

STACKING_RULES = frozenset({'max', 'replace', 'add'})
# ``cast`` is any spell, ``harm`` one aimed at others.
ACTIONS = frozenset({'act', 'move', 'melee', 'shoot', 'cast', 'harm', 'see'})
BEHAVIORS = frozenset({'', 'flee', 'serve', 'stumble'})
_TEXTS = frozenset({'start', 'start_other', 'tick', 'tick_other', 'end', 'end_other', 'refuse'})
_KEYS = frozenset({
    'id', 'label', 'turns', 'magnitude', 'stacking', 'resist', 'damage', 'heals', 'stat', 'stats', 'speed_factor',
    'control', 'blocks_control', 'prevents', 'behavior', 'invisible', 'ends_when_hurt', 'clears_when_away', 'text',
})

# Loss of control lasts this share of its turns on a boss.
BOSS_CONTROL_SHARE = 0.5
# Chance per action that a confused creature goes in a random direction.
STUMBLE_CHANCE = 0.5
_DIRECTIONS = ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1))


def _no_stats() -> dict[str, float]:
    return {}


def _no_text() -> dict[str, str]:
    return {}


@dataclass(frozen=True)
class EffectType:
    """One record of ``data/effects.json``.

    ``stacking`` on a second application: ``max`` keeps the longer turns and the greater
    magnitude (each on its own), ``replace`` takes the new values, ``add`` adds the magnitude and
    keeps the longer turns. ``resist`` is the damage type whose immunity stops the effect
    (``damage``, else the effect's own ID, when omitted). ``damage`` / ``heals``: ``magnitude`` HP lost / regained each turn.
    ``stat``: ``magnitude`` is added to it; ``stats``: fixed changes. ``speed_factor`` multiplies
    the rate at which its owner acts.
    """
    id: str
    label: str
    turns: int = 10
    magnitude: float = 1.0
    stacking: str = 'max'
    resist: str = ''
    damage: str = ''
    heals: bool = False
    stat: str = ''
    stats: dict[str, float] = field(default_factory=_no_stats)
    speed_factor: float = 1.0
    control: bool = False
    blocks_control: bool = False
    prevents: frozenset[str] = frozenset()
    behavior: str = ''
    invisible: bool = False
    ends_when_hurt: bool = False
    clears_when_away: bool = False
    text: dict[str, str] = field(default_factory=_no_text)

    @property
    def periodic(self) -> bool:
        return bool(self.damage) or self.heals


def parse_effect(data: dict[str, Any]) -> EffectType:
    """One effect from its JSON record; ``ValueError`` for an unknown key, rule, action or behavior."""
    effect_id = str(data['id'])
    text: dict[str, str] = {str(k): str(v) for k, v in data.get('text', {}).items()}
    effect = EffectType(
        id=effect_id,
        label=str(data.get('label', effect_id.replace('_', ' ').capitalize())),
        turns=int(data.get('turns', 10)),
        magnitude=float(data.get('magnitude', 1)),
        stacking=str(data.get('stacking', 'max')),
        resist=str(data.get('resist', data.get('damage', effect_id))),
        damage=str(data.get('damage', '')),
        heals=bool(data.get('heals', False)),
        stat=str(data.get('stat', '')),
        stats=dict(data.get('stats', {})),
        speed_factor=float(data.get('speed_factor', 1)),
        control=bool(data.get('control', False)),
        blocks_control=bool(data.get('blocks_control', False)),
        prevents=frozenset(data.get('prevents', [])),
        behavior=str(data.get('behavior', '')),
        invisible=bool(data.get('invisible', False)),
        ends_when_hurt=bool(data.get('ends_when_hurt', False)),
        clears_when_away=bool(data.get('clears_when_away', False)),
        text=text,
    )
    problems = [f"unknown keys {sorted(set(data) - _KEYS)}"] if set(data) - _KEYS else []
    if effect.stacking not in STACKING_RULES:
        problems.append(f"stacking must be one of {sorted(STACKING_RULES)}")
    if effect.prevents - ACTIONS:
        problems.append(f"prevents may only list {sorted(ACTIONS)}")
    if effect.behavior not in BEHAVIORS:
        problems.append(f"behavior must be one of {sorted(BEHAVIORS - {''})}")
    if effect.turns < 1 or effect.speed_factor <= 0:
        problems.append("turns must be at least 1 and speed_factor above 0")
    if set(text) - _TEXTS:
        problems.append(f"text may only hold {sorted(_TEXTS)}")
    if problems:
        raise ValueError(f"Effect {effect_id!r}: {'; '.join(problems)}")
    return effect


def effects_from_records(raw: Sequence[dict[str, Any]]) -> dict[str, EffectType]:
    effects = {str(entry['id']): parse_effect(entry) for entry in raw}
    if len(effects) != len(raw):
        raise ValueError("an effect ID is used twice")
    return effects


def load_effects(path: Path = EFFECTS_PATH) -> dict[str, EffectType]:
    with open(path, 'r', encoding='utf-8') as f:
        return effects_from_records(json.load(f))


EFFECTS: dict[str, EffectType] = load_effects()
# The effect that raises each boostable stat (``stat`` records).
_BY_STAT: dict[str, str] = {}


def install_effects(effects: dict[str, EffectType]) -> None:
    """Replace the effects in use, in place (data packs)."""
    if effects is not EFFECTS:
        EFFECTS.clear()
        EFFECTS.update(effects)
    _BY_STAT.clear()
    for effect in EFFECTS.values():
        if effect.stat:
            _BY_STAT.setdefault(effect.stat, effect.id)


install_effects(EFFECTS)


# ----------------------------------------------------------------------
# Applying and removing
# ----------------------------------------------------------------------

def is_player(entity: Entity) -> bool:
    return entity.skills.learns


def is_boss(entity: Entity) -> bool:
    """A unique monster, or one with the ``boss`` flag."""
    from classes.monster_loader import find_template
    if entity.has_flag('boss'):
        return True
    template = None if is_player(entity) else find_template(entity.name)
    return template is not None and template.unique


def _steadies(entity: Entity) -> bool:
    """Bosses and the player can't be held by one loss of control after another."""
    return is_player(entity) or is_boss(entity)


def apply(target: Entity, effect_id: str, turns: Optional[int] = None, magnitude: Optional[float] = None,
          source: str = '') -> bool:
    """Put an effect on ``target``; returns whether it took. Omitted values come from the record.
    ``source`` names who or what caused it. Never draws a random number."""
    effect = EFFECTS[effect_id]
    turns = effect.turns if turns is None else int(turns)
    magnitude = effect.magnitude if magnitude is None else magnitude
    resistance = target.resistance(effect.resist) if effect.resist else 0.0
    if resistance >= 1.0:
        return False
    active = target.status_comp.effects
    if effect.damage and target.perks.chosen:
        from classes import perks
        turns = max(1, round(perks.modify(target, 'affliction', turns)))
    if effect.control:
        if any(EFFECTS[e].blocks_control for e in active):
            return False
        turns = max(1, round(turns * (1.0 - resistance)))
        if target.perks.chosen:
            from classes import perks
            turns = max(1, round(perks.modify(target, 'control', turns)))
        if _steadies(target):
            if any(EFFECTS[e].control for e in active):
                return False
            if not is_player(target):
                turns = max(1, int(turns * BOSS_CONTROL_SHARE))
    old = active.get(effect_id)
    if old is None:
        # Fresh loss of control costs the player whole turns: the turn it came in is not one.
        active[effect_id] = ActiveEffect(effect_id, turns, magnitude, source,
                                         fresh=effect.control and is_player(target))
    elif effect.stacking == 'replace':
        old.turns, old.magnitude, old.source = turns, magnitude, source
    else:
        old.turns = max(old.turns, turns)
        old.magnitude = old.magnitude + magnitude if effect.stacking == 'add' else max(old.magnitude, magnitude)
        old.source = source or old.source
    return True


def inflict(target: Entity, effect_id: str, messages: list[str], turns: Optional[int] = None,
            magnitude: Optional[float] = None, source: str = '') -> bool:
    """``apply`` with a message: the effect's ``start`` text, or that it had no hold."""
    took = apply(target, effect_id, turns, magnitude, source)
    if took:
        _say(messages, target, effect_id, 'start', is_player(target))
    else:
        messages.append("You are unaffected." if is_player(target) else f"{target.name} is unaffected.")
    return took


def remove(entity: Entity, effect_id: str) -> bool:
    """End an effect now (cured, dispelled, broken); returns whether it was active. Silent."""
    ended = entity.status_comp.effects.pop(effect_id, None)
    if ended is None:
        return False
    if EFFECTS[effect_id].control and _steadies(entity):
        apply(entity, STEADFAST)
    return True


def note_hurt(entity: Entity) -> None:
    """Damage of any kind ends sleep and charm (called by ``Entity.health``). The text waits in
    ``status_comp.broken`` for the next tick, which has the message log."""
    for effect_id in list(entity.status_comp.effects):
        if EFFECTS[effect_id].ends_when_hurt:
            remove(entity, effect_id)
            entity.status_comp.broken.append(effect_id)


# ----------------------------------------------------------------------
# What the active effects do
# ----------------------------------------------------------------------

def blocker(entity: Entity, action: str) -> Optional[EffectType]:
    """The active effect that keeps ``entity`` from ``action`` (one of ``ACTIONS``), if any."""
    for effect_id in entity.status_comp.effects:
        if action in EFFECTS[effect_id].prevents:
            return EFFECTS[effect_id]
    return None


def behaves(entity: Entity, behavior: str) -> bool:
    return any(EFFECTS[e].behavior == behavior for e in entity.status_comp.effects)


def is_invisible(entity: Entity) -> bool:
    return entity.has_flag('invisible') or any(EFFECTS[e].invisible for e in entity.status_comp.effects)


def stumble(entity: Entity) -> Optional[tuple[int, int]]:
    """The random direction a confused creature goes this time, or ``None``."""
    if not behaves(entity, 'stumble') or random.random() >= STUMBLE_CHANCE:
        return None
    return random.choice(_DIRECTIONS)


def stat_bonus(entity: Entity, stat: str) -> float:
    """What the active effects add to ``stat``."""
    return total(stat_sources(entity, stat))


def stat_sources(entity: Entity, stat: str) -> list[Source]:
    """What each active effect adds to ``stat``."""
    sources: list[Source] = []
    for active in entity.status_comp.effects.values():
        effect = EFFECTS[active.id]
        if effect.stat == stat:
            sources.append((effect_name(effect), active.magnitude))
        if stat in effect.stats:
            sources.append((effect_name(effect), effect.stats[stat]))
    return sources


def effect_name(effect: EffectType) -> str:
    """The effect's label without its number ("Str boost" for a ``Str {amount}`` one)."""
    return effect.label.replace('{amount}', 'boost')


def speed_factor(entity: Entity) -> float:
    """The strongest slowing on ``entity`` (1 without one)."""
    return min((EFFECTS[e].speed_factor for e in entity.status_comp.effects), default=1.0)


def monster_energy(monster: Entity) -> float:
    """Energy a monster gains per tick: its speed (haste included), a slowed one's rounded half up."""
    speed, factor = monster.get_stat('speed'), speed_factor(monster)
    return speed if factor == 1.0 else math.floor(speed * factor + 0.5)


def monster_time_scale(player: Entity) -> float:
    """How much monsters do while the player takes one turn: less when hasted, more when slowed."""
    scale, factor = player.speed / max(1, player.get_stat('speed')), speed_factor(player)
    return scale if factor == 1.0 else scale / factor


def boost_id(stat: str) -> str:
    """The effect that raises ``stat``."""
    return _BY_STAT[stat]


def boosts(entity: Entity) -> dict[str, BoostEffect]:
    """The active stat boosts by stat (a copy)."""
    return {EFFECTS[a.id].stat: {'value': a.magnitude, 'duration': a.turns}
            for a in entity.status_comp.effects.values() if EFFECTS[a.id].stat}


def labels(entity: Entity) -> list[str]:
    """Short names of the active effects for the status bar, in ``EFFECTS`` order."""
    active = entity.status_comp.effects
    return [e.label.format(amount=f"{active[e.id].magnitude:+g}") for e in EFFECTS.values() if e.id in active]


# ----------------------------------------------------------------------
# Time
# ----------------------------------------------------------------------

def _say(messages: list[str], entity: Entity, effect_id: str, moment: str, you: bool, amount: float = 0) -> None:
    text = EFFECTS[effect_id].text.get(moment if you else f'{moment}_other', '')
    if text:
        messages.append(text.format(name=entity.name, amount=f"{amount:g}"))


def _finish(entity: Entity, effect_id: str, messages: list[str], you: bool) -> None:
    remove(entity, effect_id)
    if entity.health > 0:
        _say(messages, entity, effect_id, 'end', you)


def tick_timed(entity: Entity, messages: list[str], you: bool) -> None:
    """One turn of every effect without periodic damage or healing, in the order they began.
    ``you`` picks the player's wording."""
    status = entity.status_comp
    broken, status.broken = status.broken, []
    for effect_id in broken:
        if effect_id not in status.effects:
            _say(messages, entity, effect_id, 'end', you)
    for active in list(status.effects.values()):
        if EFFECTS[active.id].periodic:
            continue
        if active.fresh:
            active.fresh = False
            continue
        active.turns -= 1
        if active.turns <= 0:
            _finish(entity, active.id, messages, you)


def tick_periodic(entity: Entity, messages: list[str], you: bool,
                  amount_of: Callable[[Entity, ActiveEffect], float]) -> tuple[float, str]:
    """One turn of periodic damage and healing in ``EFFECTS`` order; ``amount_of`` gives the HP.
    Returns the damage dealt and its last type (the cause of a death)."""
    status = entity.status_comp
    total, cause = 0.0, ''
    if not status.effects:
        return total, cause
    for effect in list(EFFECTS.values()):
        active = status.effects.get(effect.id)
        if active is None or not effect.periodic:
            continue
        if entity.health <= 0 and effect.id != POISON:
            break
        amount = amount_of(entity, active)
        if effect.heals:
            entity.health = min(entity.max_health, entity.health + amount)
        else:
            entity.health = max(0.0, entity.health - amount)
            if amount > 0:
                total, cause = total + amount, effect.damage
                _say(messages, entity, effect.id, 'tick', you, amount)
        active.turns -= 1
        if active.turns <= 0:
            _finish(entity, effect.id, messages, you)
    return total, cause


def elapse(entity: Entity, turns: int) -> None:
    """``turns`` turns at once for a creature off the current level: its periodic damage never
    kills it, and a ``clears_when_away`` effect is over however long it had left."""
    status = entity.status_comp
    for effect in list(EFFECTS.values()):
        active = status.effects.get(effect.id)
        if active is None or not effect.periodic:
            continue
        ticks = min(active.turns, turns)
        if effect.heals:
            entity.health = min(entity.max_health, entity.health + active.magnitude * ticks)
        else:
            entity.health = max(1, entity.health - entity.resisted(effect.damage, active.magnitude) * ticks)
        active.turns -= ticks
        if active.turns <= 0 or effect.clears_when_away:
            remove(entity, effect.id)
    for active in list(status.effects.values()):
        if EFFECTS[active.id].periodic:
            continue
        spare = turns - active.turns
        active.turns -= turns
        if active.turns <= 0:
            remove(entity, active.id)
            steadfast = status.effects.get(STEADFAST)
            if steadfast is not None and EFFECTS[active.id].control:
                steadfast.turns -= spare
                if steadfast.turns <= 0:
                    remove(entity, STEADFAST)
    status.broken.clear()

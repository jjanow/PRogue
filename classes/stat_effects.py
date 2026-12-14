"""What the mental and social stats do outside combat: pure rules, no game state.

Perception sets corridor sight and how far away the player can tell that a monster is
asleep; Intelligence gives a chance to sense what an unknown potion or scroll does when
it is picked up; Willpower gives a chance to resist stat drain; Constitution shortens the
time between points of natural healing. Every rule gives the
plain (pre-chunk-15) behaviour, and draws no random number, for a stat of 10, except the
sleep range, which is new. Charisma and Appearance prices live in ``classes/shop.py``,
trap detection in ``classes/traps.py``, spell power, max mana and mana regeneration in
``classes/spell_system.py``.
"""
from __future__ import annotations

from classes import rng as random
import zlib
from typing import Optional

STAT_BASE = 10

# Perception: sight radius outside lit rooms (and, one less, how far down a corridor the
# player sees from a room doorway). One tile per CORRIDOR_SIGHT_STEP points from 10.
CORRIDOR_SIGHT_BASE = 3
CORRIDOR_SIGHT_STEP = 4
CORRIDOR_SIGHT_MIN = 2
CORRIDOR_SIGHT_MAX = 5

# Perception: the distance (Chebyshev) at which the player can tell a seen monster is asleep.
SLEEP_NOTICE_BASE = 6
SLEEP_NOTICE_STEP = 2
SLEEP_NOTICE_MIN = 2

# Willpower: chance to shrug off a stat drain (monster hits, altar curses).
DRAIN_RESIST_PER_POINT = 0.04
DRAIN_RESIST_MAX = 0.6

# Constitution: one turn off the natural healing interval per CON_REGEN_STEP points over 10,
# at most CON_REGEN_MAX turns (Con 14: 9 turns per HP, Con 18: 8, Con 22+: 7).
CON_REGEN_STEP = 4
CON_REGEN_MAX = 3
# Intelligence: chance, on picking up a potion or scroll of an unknown kind, to sense its effect.
HINT_CHANCE_PER_POINT = 0.08
HINT_CHANCE_MAX = 0.9

# What the player senses about an unknown consumable, by its effect.
EFFECT_HINTS: dict[str, str] = {
    'heal': "healing",
    'restore_mana': "a restorative for the mind",
    'boost_strength': "a strengthening magic",
    'boost_dexterity': "a strengthening magic",
    'boost_constitution': "a strengthening magic",
    'boost_intelligence': "a strengthening magic",
    'boost_charisma': "a strengthening magic",
    'boost_speed': "a quickening magic",
    'cure_poison': "a cure",
    'inflict_poison': "something harmful",
    'identify': "a revealing magic",
    'detect_magic': "a revealing magic",
    'light': "light",
    'remove_curse': "a cleansing magic",
}


def corridor_sight_radius(perception: float) -> int:
    """Tiles the player sees outside a lit room: 3 at Perception 10, one more per 4 points."""
    steps = int((perception - STAT_BASE) // CORRIDOR_SIGHT_STEP)
    return max(CORRIDOR_SIGHT_MIN, min(CORRIDOR_SIGHT_MAX, CORRIDOR_SIGHT_BASE + steps))


def doorway_sight(perception: float) -> int:
    """Corridor tiles seen from inside a room (2 at Perception 10)."""
    return corridor_sight_radius(perception) - 1


def sleep_notice_range(perception: float) -> int:
    """How far away (Chebyshev) the player can tell a monster is asleep: 6 at Perception 10."""
    steps = int((perception - STAT_BASE) // SLEEP_NOTICE_STEP)
    return max(SLEEP_NOTICE_MIN, SLEEP_NOTICE_BASE + steps)


def notices_sleep(perception: float, distance: int) -> bool:
    """True if a sleeping monster ``distance`` tiles away is seen to be asleep."""
    return distance <= sleep_notice_range(perception)


def constitution_regen_cut(constitution: float) -> int:
    """Turns taken off the natural healing interval by Constitution (none at 10 or below)."""
    return max(0, min(CON_REGEN_MAX, int((constitution - STAT_BASE) // CON_REGEN_STEP)))


def drain_resist_chance(willpower: float) -> float:
    """Chance to resist a stat drain: 0 at Willpower 10, +4 % a point, at most 60 %."""
    return max(0.0, min(DRAIN_RESIST_MAX, (willpower - STAT_BASE) * DRAIN_RESIST_PER_POINT))


def resists_drain(willpower: float, rng: Optional[random.Random] = None) -> bool:
    """Roll against ``drain_resist_chance``; no roll at all when the chance is 0."""
    chance = drain_resist_chance(willpower)
    if chance <= 0:
        return False
    r = rng if rng is not None else random
    return r.random() < chance


def hint_chance(intelligence: float) -> float:
    """Chance to sense an unknown consumable's effect: 0 at Int 10, +8 % a point, at most 90 %."""
    return max(0.0, min(HINT_CHANCE_MAX, (intelligence - STAT_BASE) * HINT_CHANCE_PER_POINT))


def effect_hint(effect_type: Optional[str]) -> Optional[str]:
    """The sensed nature of a consumable effect, or ``None`` for one with no hint."""
    if effect_type is None:
        return None
    return EFFECT_HINTS.get(effect_type)


def senses_kind(intelligence: float, seed: int, kind: str) -> bool:
    """Whether the player senses an unknown ``kind``'s effect.

    The roll is fixed per game (``seed``, the identification seed) and kind, so dropping and
    picking the item up again doesn't reroll it; a higher Intelligence can still pass it later.
    """
    chance = hint_chance(intelligence)
    if chance <= 0:
        return False
    roll = zlib.crc32(f"{seed}:{kind}".encode()) / 2 ** 32
    return roll < chance

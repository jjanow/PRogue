"""What adds to a character's numbers: (source, amount) pairs whose sum is the value the game uses.

``PROVIDERS`` are functions ``(entity, key) -> pairs`` for things that change numbers beyond stats, gear,
skills and status effects (traits today). To add a kind of source, append one function; the values in
``classes/character_values.py`` and the character sheet then include it. A provider returns ``()`` at once
for an entity it has nothing for: combat asks for these values all the time, for monsters too.

``MODIFIERS`` are the keys records may change, each with how to say it and whether more of it is good.
``resist_<damage type>`` is a key too. Keys with ``share`` hold a fraction (0.25 is +25 %); ``whole``
ones take whole numbers only.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.item import Item

# What a bonus comes from (its name, or the worn item, named only when shown) and how much it gives.
Source = tuple[Union[str, 'Item'], float]
Provider = Callable[['Entity', str], Iterable[Source]]

RESIST = 'resist_'


@dataclass(frozen=True)
class Modifier:
    label: str
    share: bool = False
    whole: bool = True
    more_is_good: bool = True


MODIFIERS: dict[str, Modifier] = {
    **{stat: Modifier(stat.capitalize()) for stat in (
        'strength', 'dexterity', 'constitution', 'intelligence', 'willpower', 'charisma', 'appearance', 'perception',
        'speed')},
    'attack': Modifier("to hit in melee", whole=False),
    'damage': Modifier("melee damage", whole=False),
    'ranged_attack': Modifier("to hit with missiles", whole=False),
    'ranged_damage': Modifier("missile damage", whole=False),
    'defense': Modifier("defense", whole=False),
    'armor': Modifier("damage absorbed"),
    'dark_sight': Modifier("tiles of sight in the dark"),
    'sensing': Modifier("tiles of sensing creatures out of sight"),
    'trap_sense': Modifier("to finding traps", whole=False),
    'healing_interval': Modifier("turns per HP healed", more_is_good=False),
    'mana': Modifier("mana a turn", whole=False),
    'noise': Modifier("footstep noise", share=True, more_is_good=False),
    'practice': Modifier("skill practice", share=True),
    'kill_xp': Modifier("experience from kills", share=True),
    'food': Modifier("nourishment from food", share=True),
    'level_points': Modifier("skill points a level"),
}

PROVIDERS: list[Provider] = []


def modifier(key: str) -> Modifier:
    """The modifier ``key`` names; ``ValueError`` when there is none."""
    if key.startswith(RESIST) and len(key) > len(RESIST):
        return Modifier(f"{key[len(RESIST):]} resistance", share=True)
    if key not in MODIFIERS:
        raise ValueError(f"unknown modifier {key!r}")
    return MODIFIERS[key]


def describe(key: str, amount: float) -> str:
    """``amount`` of ``key`` in words: "+2 defense", "-20% physical resistance"."""
    kind = modifier(key)
    return f"{100 * amount:+g}% {kind.label}" if kind.share else f"{amount:+g} {kind.label}"


def describe_all(modifiers: Mapping[str, float]) -> tuple[str, str]:
    """(benefits, drawbacks) of a record's ``modifiers``, in words."""
    good = [describe(k, v) for k, v in modifiers.items() if (v > 0) == modifier(k).more_is_good]
    bad = [describe(k, v) for k, v in modifiers.items() if (v > 0) != modifier(k).more_is_good]
    return ', '.join(good), ', '.join(bad)


def extra_sources(entity: Entity, key: str) -> list[Source]:
    """What the providers add to ``key`` for ``entity``."""
    return [source for provider in PROVIDERS for source in provider(entity, key)]


def share_sources(entity: Entity, key: str) -> list[Source]:
    """A plain multiplier: 1 unless a provider changes it, never below 0."""
    return at_least(0.0, [("Base", 1.0), *extra_sources(entity, key)])


def total(sources: Sequence[Source]) -> float:
    amount: float = 0
    for _, part in sources:
        amount += part
    return amount


def at_least(low: float, sources: list[Source]) -> list[Source]:
    """``sources`` with a "Limit" entry that lifts a total under ``low`` to it."""
    short = low - total(sources)
    return [*sources, ("Limit", short)] if short > 0 else sources

"""Masteries: from level 10 one choice, for good, that joins two skills.

``data/masteries.json`` holds them (packs add or replace them in their own ``masteries.json``). Each
of a mastery's two sides is a skill or several, of which the best counts. Each of its abilities is a
perk record (``classes/perks.py``) with ``at`` instead of a skill and milestone: the value both sides
need for it. The lowest ``at`` is what choosing the mastery takes.

An ability that opens is added to ``entity.perks.chosen`` like a perk the player picked, so numbers,
events, cooldowns, the abilities menu, the borg and saves treat both alike, and a character without
either still costs nothing. ``perks.MASTERED`` lists the abilities apart from ``PERKS``: no skill
offers them. Nothing here draws a random number.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from classes import perks
from classes.perks import Perk
from classes.skill_system import SKILL_CONFIG, value

if TYPE_CHECKING:
    from classes.entity import Entity

MASTERIES_PATH = Path(__file__).parent.parent / 'data' / 'masteries.json'
LEVEL = 10
# What ``announced`` (saved) holds once the choice, or that no mastery is in reach yet, was reported.
OPEN, CLOSED = 'mastery:open', 'mastery:closed'


@dataclass(frozen=True)
class Mastery:
    id: str
    name: str
    skills: tuple[tuple[str, ...], tuple[str, ...]]
    description: str
    abilities: tuple[Perk, ...]  # lowest ``at`` first

    @property
    def needs(self) -> int:
        """The value both sides need before it can be chosen."""
        return self.abilities[0].milestone


def parse_mastery(data: dict[str, Any], statuses: Optional[set[str]] = None) -> Mastery:
    """One mastery from its JSON record; ``ValueError`` for anything unknown or missing."""
    mastery_id = str(data['id'])
    where = f"Mastery {mastery_id!r}"
    unknown = sorted(set(data) - {'id', 'name', 'skills', 'description', 'abilities'})
    if unknown:
        raise ValueError(f"{where}: unknown keys {unknown}")
    sides = [(side,) if isinstance(side, str) else tuple(side) for side in data['skills']]
    if len(sides) != 2 or not all(sides):
        raise ValueError(f"{where}: 'skills' must have two sides, each a skill or a list of skills")
    for skill in (*sides[0], *sides[1]):
        if skill not in SKILL_CONFIG.skills:
            raise ValueError(f"{where}: unknown skill {skill!r}")
    abilities = perks.perks_from_records(data['abilities'], statuses, mastery_id)
    if not abilities:
        raise ValueError(f"{where}: needs at least one ability")
    return Mastery(mastery_id, str(data['name']), (sides[0], sides[1]), str(data['description']),
                   tuple(sorted(abilities.values(), key=lambda a: a.milestone)))


def masteries_from_records(raw: Sequence[dict[str, Any]], statuses: Optional[set[str]] = None) -> dict[str, Mastery]:
    """Masteries by ID in data order."""
    found: dict[str, Mastery] = {}
    abilities: set[str] = set()
    for entry in raw:
        mastery = parse_mastery(entry, statuses)
        ids = {ability.id for ability in mastery.abilities}
        if mastery.id in found or ids & abilities:
            raise ValueError(f"Mastery {mastery.id!r}: its ID or an ability's is used twice")
        found[mastery.id] = mastery
        abilities |= ids
    return found


def of(entity: Entity) -> Optional[Mastery]:
    """The mastery the entity chose."""
    return MASTERIES.get(entity.perks.mastery)


def best(entity: Entity, side: Sequence[str]) -> str:
    """The skill that counts for a side: the one with the highest value, the first of equals."""
    return max(side, key=lambda skill: value(entity, skill))


def side_values(entity: Entity, mastery: Mastery) -> tuple[int, int]:
    first, second = (value(entity, best(entity, side)) for side in mastery.skills)
    return first, second


def in_reach(entity: Entity, mastery: Mastery) -> bool:
    """True if both skills are good enough for it, whatever the character's level."""
    return min(side_values(entity, mastery)) >= mastery.needs


def options(entity: Entity) -> list[Mastery]:
    """The masteries the entity may choose now, in data order; none once it has one."""
    if not entity.skills.learns or entity.level < LEVEL or of(entity) is not None:
        return []
    return [m for m in MASTERIES.values() if in_reach(entity, m)]


def choose(entity: Entity, mastery_id: str) -> bool:
    """Take a mastery for good, with the abilities its skills allow; False unless it is on offer."""
    if mastery_id not in (m.id for m in options(entity)):
        return False
    entity.perks.mastery = mastery_id
    unlock(entity)
    return True


def unlock(entity: Entity) -> list[Perk]:
    """Give the entity the abilities its two skills have reached; returns the new ones."""
    mastery = of(entity)
    if mastery is None:
        return []
    chosen = entity.perks.chosen
    closed = [ability for ability in mastery.abilities if ability.id not in chosen]
    if not closed:
        return []
    reached = min(side_values(entity, mastery))
    new = [ability for ability in closed if ability.milestone <= reached]
    chosen.extend(ability.id for ability in new)
    return new


def announce(entity: Entity, messages: list[str], key: str) -> None:
    """One line when the choice opens, one if at level 10 no mastery is in reach yet, and one for
    each ability that opens later (``key`` opens the skill screen). Called every turn."""
    for ability in unlock(entity):
        messages.append(f"Your mastery grows: you learn {ability.name}.")
    told = entity.perks.announced
    if entity.level < LEVEL or OPEN in told or not entity.skills.learns or of(entity) is not None:
        return
    if options(entity):
        told.append(OPEN)
        messages.append(f"You can choose a mastery, one for good: on the skill screen ({key}), press *.")
    elif CLOSED not in told and MASTERIES:
        told.append(CLOSED)
        messages.append(f"You could choose a mastery, but its two skills must be better: see the skill screen ({key}), then *.")


# ----------------------------------------------------------------------
# The borg
# ----------------------------------------------------------------------

def borg_choice(entity: Entity) -> Optional[Mastery]:
    """The mastery on offer whose lesser skill is best (it opens the abilities), then the better one,
    then the first."""
    return max(options(entity), key=lambda m: sorted(side_values(entity, m)), default=None)


def skill_to_raise(entity: Entity) -> str:
    """From level 10 without a mastery in reach: the skill to buy for the nearest one, else ''."""
    if entity.level < LEVEL or not entity.skills.learns or of(entity) is not None or options(entity) or not MASTERIES:
        return ''
    nearest = min(MASTERIES.values(), key=lambda m: sum(max(0, m.needs - v) for v in side_values(entity, m)))
    return min((best(entity, side) for side in nearest.skills), key=lambda skill: value(entity, skill))


# ----------------------------------------------------------------------
# The records in use
# ----------------------------------------------------------------------

def install_masteries(masteries: dict[str, Mastery]) -> None:
    """Replace the masteries in use, in place (data packs)."""
    MASTERIES.clear()
    MASTERIES.update(masteries)
    perks.MASTERED.clear()
    perks.MASTERED.update({ability.id: ability for m in masteries.values() for ability in m.abilities})


def load_masteries(path: Path = MASTERIES_PATH) -> dict[str, Mastery]:
    with open(path, 'r', encoding='utf-8') as f:
        return masteries_from_records(json.load(f))


MASTERIES: dict[str, Mastery] = {}
install_masteries(load_masteries())

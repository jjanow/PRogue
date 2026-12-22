"""Backgrounds and traits: what a character was before, and what sets them apart.

``data/backgrounds.json`` lists the backgrounds (``BACKGROUNDS``) and ``data/traits.json`` the traits
(``TRAITS``); data packs may add or replace both by ID. A background adds ``skills`` points on top of
the class's, ``items`` to the pack, and has a ``contact``: one of the townsfolk of ``data/npcs.json``, who
gives something the first time the character talks to them. A trait is a set of ``modifiers``
(``bonuses.MODIFIERS``); what it says of itself is made from them (``bonuses.describe_all``). A new character has at most one background and
``MAX_TRAITS`` traits. IDs live in ``CharacterInfoComponent``; monsters and older characters have none.
"""
from __future__ import annotations

import json
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from classes import bonuses, rng, skill_system
from classes.class_loader import KitEntry, make_kit_items

if TYPE_CHECKING:
    from classes.entity import Entity

_DATA = Path(__file__).parent.parent / 'data'
BACKGROUNDS_PATH = _DATA / 'backgrounds.json'
TRAITS_PATH = _DATA / 'traits.json'
MAX_TRAITS = 2

_BACKGROUND_KEYS = frozenset({'id', 'name', 'description', 'skills', 'items', 'contact'})
_CONTACT_KEYS = frozenset({'npc', 'greeting', 'items', 'gold'})
_TRAIT_KEYS = frozenset({'id', 'name', 'description', 'modifiers'})


@dataclass(frozen=True)
class Contact:
    npc: str
    greeting: str
    items: tuple[KitEntry, ...] = ()
    gold: int = 0


@dataclass(frozen=True)
class Background:
    id: str
    name: str
    description: str
    skills: dict[str, int]
    items: tuple[KitEntry, ...]
    contact: Optional[Contact]

    def summary(self) -> str:
        """What it starts with, in a line: skills, then items."""
        gains = [f"{skill} +{points}" for skill, points in self.skills.items()]
        return ', '.join(gains + [_entry_text(entry) for entry in self.items])


@dataclass(frozen=True)
class Trait:
    id: str
    name: str
    description: str
    modifiers: dict[str, float]


def _entry_text(entry: KitEntry) -> str:
    return entry.name if entry.count == 1 else f"{entry.name} x{entry.count}"


def _entries(raw: Iterable[Any]) -> tuple[KitEntry, ...]:
    entries = tuple(KitEntry(e) if isinstance(e, str) else KitEntry(str(e['name']), int(e.get('count', 1))) for e in raw)
    if any(entry.count < 1 for entry in entries):
        raise ValueError("an item's count must be at least 1")
    return entries


def _reject_unknown(data: dict[str, Any], known: frozenset[str], where: str) -> None:
    if set(data) - known:
        raise ValueError(f"{where}: unknown keys {sorted(set(data) - known)}")


def parse_background(data: dict[str, Any]) -> Background:
    """One background from its JSON record; ``ValueError`` for an unknown key or skill or a bad amount."""
    where = f"Background {data['id']!r}"
    _reject_unknown(data, _BACKGROUND_KEYS, where)
    skills = {str(k): int(v) for k, v in dict(data.get('skills', {})).items()}
    for skill, points in skills.items():
        if skill not in skill_system.SKILL_CONFIG.skills:
            raise ValueError(f"{where}: unknown skill {skill!r}")
        if not 0 < points <= skill_system.SETTINGS.max_value:
            raise ValueError(f"{where}: {points} points of {skill} is out of range")
    contact = None
    if data.get('contact') is not None:
        raw = dict(data['contact'])
        _reject_unknown(raw, _CONTACT_KEYS, f"{where} contact")
        contact = Contact(str(raw['npc']), str(raw['greeting']), _entries(raw.get('items', ())), int(raw.get('gold', 0)))
        if contact.gold < 0 or not (contact.gold or contact.items):
            raise ValueError(f"{where}: the contact gives nothing")
    return Background(str(data['id']), str(data['name']), str(data.get('description', '')), skills,
                      _entries(data.get('items', ())), contact)


def parse_trait(data: dict[str, Any]) -> Trait:
    """One trait from its JSON record; ``ValueError`` for an unknown key or modifier or a bad amount."""
    where = f"Trait {data['id']!r}"
    _reject_unknown(data, _TRAIT_KEYS, where)
    modifiers = {str(k): v for k, v in dict(data['modifiers']).items()}
    for key, amount in modifiers.items():
        kind = bonuses.modifier(key)
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or not amount:
            raise ValueError(f"{where}: {key} needs a number other than 0")
        if kind.share and not key.startswith(bonuses.RESIST) and amount <= -1:
            raise ValueError(f"{where}: {key} is a share and must stay above -1")
        if not kind.share and kind.whole and amount != int(amount):
            raise ValueError(f"{where}: {key} needs a whole number")
    if not modifiers:
        raise ValueError(f"{where}: modifiers are missing")
    return Trait(str(data['id']), str(data['name']), str(data.get('description', '')), modifiers)


def backgrounds_from_records(raw: Sequence[dict[str, Any]]) -> dict[str, Background]:
    return {str(entry['id']): parse_background(entry) for entry in raw}


def traits_from_records(raw: Sequence[dict[str, Any]]) -> dict[str, Trait]:
    return {str(entry['id']): parse_trait(entry) for entry in raw}


def _records(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding='utf-8') as f:
        return json.load(f)


BACKGROUNDS: dict[str, Background] = backgrounds_from_records(_records(BACKGROUNDS_PATH))
TRAITS: dict[str, Trait] = traits_from_records(_records(TRAITS_PATH))


def install(backgrounds: dict[str, Background], traits: dict[str, Trait]) -> None:
    """Replace the backgrounds and traits in use, in place (data packs)."""
    BACKGROUNDS.clear()
    BACKGROUNDS.update(backgrounds)
    TRAITS.clear()
    TRAITS.update(traits)


# ----------------------------------------------------------------------
# A character's own
# ----------------------------------------------------------------------

def of(entity: Entity) -> Optional[Background]:
    return BACKGROUNDS.get(entity.char_info.background)


def traits_of(entity: Entity) -> list[Trait]:
    return [TRAITS[t] for t in entity.char_info.traits if t in TRAITS]


def trait_sources(entity: Entity, key: str) -> Iterable[bonuses.Source]:
    """What the entity's traits add to ``key`` (a ``bonuses`` provider)."""
    if not entity.char_info.traits:
        return ()
    return [(trait.name, trait.modifiers[key]) for trait in traits_of(entity) if key in trait.modifiers]


bonuses.PROVIDERS.append(trait_sources)


def _give(entity: Entity, entries: Iterable[KitEntry]) -> list[str]:
    """Put familiar items in the pack; returns their names with counts."""
    for entry in entries:
        for item, count in make_kit_items(entry):
            entity.add_item(item, count)
            if entity.identification is not None:
                entity.identification.identify(item)
    return [_entry_text(entry) for entry in entries]


def apply_background(entity: Entity, background_id: str) -> None:
    """Give a new character its background, after its class; ``''`` and unknown IDs do nothing."""
    background = BACKGROUNDS.get(background_id)
    if background is None:
        return
    entity.char_info.background = background.id
    for skill, points in background.skills.items():
        skill_system.raise_value(entity, skill, points)
    _give(entity, background.items)


def apply_traits(entity: Entity, trait_ids: Iterable[str]) -> None:
    """Give a new character its traits: known ones, each once, at most ``MAX_TRAITS``."""
    entity.char_info.traits = [t for t in dict.fromkeys(trait_ids) if t in TRAITS][:MAX_TRAITS]


def quick_background(character: str) -> str:
    """A background ID for a quick-start character, drawn from what else was rolled for it
    (``character``), so no other random draw moves."""
    return rng.Random(f"background:{character}").choice(sorted(BACKGROUNDS))


# ----------------------------------------------------------------------
# The contact in town
# ----------------------------------------------------------------------

def waiting_contact(entity: Entity) -> Optional[Contact]:
    """The townsperson who still has something for ``entity``, if any."""
    background = of(entity)
    return None if background is None or entity.char_info.contact_met else background.contact


def meet_contact(entity: Entity, npc_name: str) -> list[str]:
    """Talking to ``npc_name``: if it is the contact, they hand over their gift, once. Returns what to
    say, empty for anyone else."""
    contact = waiting_contact(entity)
    if contact is None or contact.npc != npc_name:
        return []
    entity.char_info.contact_met = True
    entity.money += contact.gold
    gifts = _give(entity, contact.items) + ([f"{contact.gold} gold"] if contact.gold else [])
    return [f"{npc_name} says: \"{contact.greeting}\"", f"{npc_name} gives you: {', '.join(gifts)}."]

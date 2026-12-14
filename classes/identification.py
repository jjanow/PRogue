"""Item identification: per-game random appearances, known item kinds, enchantment and curses.

Potions and scrolls are identified by name ("Health Potion"); rings and amulets by
slot and material ("ring:Mithril"), since the material sets their power. Until a
kind is known, items of that kind show an appearance from ``data/items/appearances.json``
("murky potion", "scroll labelled XOTH", "opal signet"), assigned by a shuffle that
is deterministic per seed. Equipment additionally hides its enchantment and curse
until it is identified or worn for ``ENCHANT_REVEAL_TURNS`` turns.
"""
from __future__ import annotations

import json
import os
from classes import rng as random
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Optional

from classes.item import Equipment, Item

APPEARANCES_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'items', 'appearances.json'
)

# Item categories whose kind is hidden behind an appearance.
CONSUMABLE_CATEGORIES = ('potion', 'scroll')
EQUIPMENT_CATEGORIES = ('ring', 'amulet')

# Turns an item must be worn before its enchantment (and curse) become known.
ENCHANT_REVEAL_TURNS = 50
# Generated equipment: chance of a positive enchantment, and of being cursed
# (cursed items always carry a negative enchantment).
ENCHANT_CHANCE = 0.015
CURSE_CHANCE = 0.10
MAX_ENCHANTMENT = 3


@dataclass(frozen=True)
class AppearanceCategory:
    """How unidentified items of one category are named: ``format`` takes ``{desc}`` and ``{noun}``."""
    format: str
    descriptions: tuple[str, ...]


def load_appearances(path: str = APPEARANCES_PATH) -> dict[str, AppearanceCategory]:
    with open(path, 'r') as f:
        raw: dict[str, dict[str, Any]] = json.load(f)
    table: dict[str, AppearanceCategory] = {}
    for category, entry in raw.items():
        descriptions = tuple(str(d) for d in entry['descriptions'])
        if len(set(descriptions)) != len(descriptions):
            raise ValueError(f"Duplicate appearance in category '{category}'")
        table[category] = AppearanceCategory(str(entry['format']), descriptions)
    return table


APPEARANCES: dict[str, AppearanceCategory] = load_appearances()


def kind_of(item: Item) -> Optional[tuple[str, str]]:
    """``(category, kind key)`` for an item whose kind can be unknown, else ``None``."""
    if isinstance(item, Equipment):
        from classes.item_loader import is_artifact
        if is_artifact(item):
            return None
        if item.slot in EQUIPMENT_CATEGORIES and item.material_type:
            return item.slot, f"{item.slot}:{item.material_type}"
        return None
    if item.material_type in CONSUMABLE_CATEGORIES and not item.is_ammo and item.effect_type != 'recall':
        return item.material_type, item.name
    return None


def base_noun(item: Item) -> str:
    """The item's name without its material, lower case ("Mithril Signet" -> "signet")."""
    name = item.name
    material = item.material_type
    if material and name.startswith(material + ' '):
        name = name[len(material) + 1:]
    return name.lower()


def identifiable_kinds() -> dict[str, list[str]]:
    """Every kind key in the loaded item data, by category."""
    from classes.item_loader import all_consumables, all_equipment, all_materials
    kinds: dict[str, set[str]] = {c: set() for c in CONSUMABLE_CATEGORIES + EQUIPMENT_CATEGORIES}
    for item in all_consumables:
        kind = kind_of(item)
        if kind is not None:
            kinds[kind[0]].add(kind[1])
    slots = {e.slot for e in all_equipment}
    for category in EQUIPMENT_CATEGORIES:
        if category in slots:
            for material in all_materials:
                kinds[category].add(f"{category}:{material.name}")
    return {c: sorted(keys) for c, keys in kinds.items()}


def roll_enchantment(rng: random.Random | None = None, chance: float = ENCHANT_CHANCE) -> tuple[int, bool]:
    """``(enchantment, cursed)`` for a newly generated piece of equipment."""
    rand = rng.random if rng is not None else random.random
    randint = rng.randint if rng is not None else random.randint
    roll = rand()
    if roll < CURSE_CHANCE:
        return -randint(1, MAX_ENCHANTMENT), True
    if roll < CURSE_CHANCE + chance:
        # +1 is most common, +3 rare.
        return (1, 1, 1, 2, 2, 3)[randint(0, 5)], False
    return 0, False


def true_name(item: Item) -> str:
    """The item's full real name: enchantment, and "(cursed)" when cursed."""
    if not isinstance(item, Equipment):
        return item.name
    name = equipment_name(item, item.name, reveal=True)
    return f"{name} (cursed)" if item.cursed else name


def equipment_name(item: Equipment, name: str, reveal: bool) -> str:
    """The visible modifications and, once learned, the item's enchantments."""
    mods = [affix.name for affix in item.affixes if affix.kind == 'mod']
    magic = [affix.name for affix in item.affixes if affix.kind == 'enchantment']
    if mods:
        name = f"{', '.join(mods)} {name}"
    if reveal:
        if magic:
            name = f"{name} of {' and '.join(magic)}"
        name = f'{item.enchantment:+d} {name}'
    return name


class Identification:
    """What the player knows about item kinds, plus this game's appearance table."""

    def __init__(
        self,
        appearances: dict[str, str],
        known: Iterable[str] = (),
        seed: Optional[int] = None,
    ) -> None:
        # kind key -> appearance description ("murky", "XOTH", "opal")
        self.appearances: dict[str, str] = dict(appearances)
        self.known: set[str] = set(known)
        self.seed = seed

    @classmethod
    def generate(
        cls,
        seed: Optional[int] = None,
        kinds: Optional[dict[str, list[str]]] = None,
        table: Optional[dict[str, AppearanceCategory]] = None,
    ) -> Identification:
        """A fresh table: each category's descriptions shuffled by ``random.Random(seed)``.

        The same seed and data always give the same table. A random seed is picked
        (and kept in ``seed``) when none is given.
        """
        if seed is None:
            seed = random.randrange(2 ** 32)
        kinds = kinds if kinds is not None else identifiable_kinds()
        table = table if table is not None else APPEARANCES
        rng = random.Random(seed)
        appearances: dict[str, str] = {}
        for category in sorted(kinds):
            keys = sorted(kinds[category])
            if not keys:
                continue
            if category not in table:
                raise ValueError(f"No appearances defined for category '{category}'")
            descriptions = list(table[category].descriptions)
            if len(descriptions) < len(keys):
                raise ValueError(
                    f"Category '{category}' has {len(keys)} kinds but only "
                    f"{len(descriptions)} appearances"
                )
            rng.shuffle(descriptions)
            appearances.update(zip(keys, descriptions))
        return cls(appearances, seed=seed)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def extend_appearances(self) -> None:
        """Assign appearances to kinds the table lacks (new materials, or potions and scrolls a
        newer data pack adds) while preserving all existing assignments."""
        rng = random.Random(self.seed if self.seed is not None else 0)
        kinds = identifiable_kinds()
        # Equipment first: older saves migrated with that order keep their tables.
        for category in EQUIPMENT_CATEGORIES + CONSUMABLE_CATEGORIES:
            new_keys = [key for key in kinds[category] if key not in self.appearances]
            if category in EQUIPMENT_CATEGORIES:
                used = {desc for key, desc in self.appearances.items() if key.startswith(f'{category}:')}
            else:
                # Consumable keys are item names; potion and scroll descriptions never overlap.
                own = set(APPEARANCES[category].descriptions)
                used = {desc for key, desc in self.appearances.items() if ':' not in key and desc in own}
            free = [desc for desc in APPEARANCES[category].descriptions if desc not in used]
            rng.shuffle(free)
            self.appearances.update(zip(new_keys, free))

    def is_kind_known(self, item: Item) -> bool:
        kind = kind_of(item)
        return kind is None or kind[1] in self.known or kind[1] not in self.appearances

    def is_fully_known(self, item: Item) -> bool:
        """Kind known and, for equipment, enchantment and curse status known."""
        if not self.is_kind_known(item):
            return False
        if isinstance(item, Equipment):
            return item.enchant_known and item.curse_known
        return True

    def appearance_name(self, item: Item) -> Optional[str]:
        """The unidentified name of ``item`` ("murky potion"), or ``None`` if its kind has none."""
        kind = kind_of(item)
        if kind is None or kind[1] not in self.appearances:
            return None
        category = APPEARANCES.get(kind[0])
        desc = self.appearances[kind[1]]
        if category is None:
            return f"{desc} {base_noun(item)}"
        return category.format.format(desc=desc, noun=base_noun(item))

    def display_name(self, item: Item) -> str:
        """The name the player sees: appearance until the kind is known, plus what is known of
        the enchantment and curse."""
        name = item.name
        if not self.is_kind_known(item):
            name = self.appearance_name(item) or name
        if isinstance(item, Equipment):
            name = equipment_name(item, name, reveal=item.enchant_known)
            if item.curse_known and item.cursed:
                name = f"cursed {name}"
        return name

    # ------------------------------------------------------------------
    # Learning
    # ------------------------------------------------------------------

    def identify(self, item: Item) -> bool:
        """Learn ``item``'s kind. True if it was not known before."""
        kind = kind_of(item)
        if kind is None or kind[1] in self.known:
            return False
        self.known.add(kind[1])
        return kind[1] in self.appearances

    def identify_fully(self, item: Item) -> bool:
        """Learn the kind and, for equipment, enchantment and curse. True if anything was new."""
        changed = self.identify(item)
        if isinstance(item, Equipment):
            changed = changed or not (item.enchant_known and item.curse_known)
            item.enchant_known = True
            item.curse_known = True
        return changed

    def reveal_all(self) -> None:
        """Know every kind (debug)."""
        self.known.update(self.appearances)

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            'seed': self.seed,
            'appearances': dict(sorted(self.appearances.items())),
            'known': sorted(self.known),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Identification:
        return cls(
            {str(k): str(v) for k, v in data.get('appearances', {}).items()},
            known=[str(k) for k in data.get('known', [])],
            seed=data.get('seed'),
        )

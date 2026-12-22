"""Character classes: ``data/classes.json`` loaded into ``CharacterClass``es, and applying one to a new player.

A class gives a starting kit (item names: equipment as ``"<Material> <Template>"`` or a bare
template name in the starter material, consumables and ammo by name, each with a ``count``),
starting skill values, per-skill aptitudes (``cost_multiplier`` overrides kept in
``SkillsComponent.aptitudes``), starting spell ids, small stat bonuses and starting gold.
A class can also grant a per-turn mana recovery bonus.
``free_skill_picks`` (top level) is how many extra skills a new character picks at
``starting_value`` besides the class skills. Unknown skills, spells, items or stats raise
``ValueError``.
"""
from __future__ import annotations

import json
import math
import os
from classes import rng as random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from classes.item import Equipment, Item
from classes.item_loader import (
    Material,
    all_ammo,
    all_consumables,
    all_equipment,
    all_materials,
    create_ammo,
    forge_equipment,
)
from classes.skill_system import (
    RANK_POINTS,
    SETTINGS as SKILL_SETTINGS,
    SKILL_CONFIG,
    apply_starting_skills,
    skill_names,
)
from classes.spell_system import SPELLS, apply_starting_magic
from classes.systems.status_system import STATUS_CONFIG

if TYPE_CHECKING:
    from classes.entity import Entity

_CLASSES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'classes.json')

STATS = frozenset({
    'strength', 'dexterity', 'constitution', 'intelligence',
    'willpower', 'charisma', 'appearance', 'perception',
})


@dataclass(frozen=True)
class KitEntry:
    name: str
    count: int = 1


@dataclass(frozen=True)
class CharacterClass:
    name: str
    description: str = ""
    kit: tuple[KitEntry, ...] = ()
    skill_values: dict[str, int] = field(default_factory=lambda: dict[str, int]())
    aptitudes: dict[str, float] = field(default_factory=lambda: dict[str, float]())
    spells: tuple[str, ...] = ()
    bonuses: dict[str, int] = field(default_factory=lambda: dict[str, int]())
    gold: int = 0
    mana_regen_bonus: float = 0.0


@dataclass(frozen=True)
class ClassConfig:
    classes: list[CharacterClass]
    free_skill_picks: int = 1

    def get(self, name: str) -> Optional[CharacterClass]:
        return next((c for c in self.classes if c.name == name), None)


# ----------------------------------------------------------------------
# Kit item resolution
# ----------------------------------------------------------------------

def starter_material() -> Material:
    """The material of bare template names in a kit (the weakest, power 1)."""
    return next((m for m in all_materials if m.power == 1), all_materials[0])


def _split_equipment_name(name: str) -> Optional[tuple[Equipment, Material]]:
    """``"Crude Arming Sword"`` -> (Arming Sword template, Crude); a bare template name gets
    the starter material. ``None`` when ``name`` is no equipment."""
    templates = [t for t in all_equipment if t.name == name]
    if templates:
        return templates[0], starter_material()
    for material in all_materials:
        prefix = material.name + ' '
        if name.startswith(prefix):
            rest = name[len(prefix):]
            template = next((t for t in all_equipment if t.name == rest), None)
            if template is not None:
                return template, material
    return None


def kit_item_exists(name: str) -> bool:
    """True if ``name`` resolves to a consumable, ammo or (material +) equipment template."""
    return (
        any(c.name == name for c in all_consumables)
        or any(a.name == name for a in all_ammo)
        or _split_equipment_name(name) is not None
    )


def make_kit_items(entry: KitEntry) -> list[tuple[Item, int]]:
    """The items for one kit entry as (item, pack count) pairs: one fresh plain +0 known piece
    per equipment count, the consumable template once with its count, or one ammo stack."""
    consumable = next((c for c in all_consumables if c.name == entry.name), None)
    if consumable is not None:
        return [(consumable, entry.count)]
    ammo = next((a for a in all_ammo if a.name == entry.name), None)
    if ammo is not None:
        return [(create_ammo(ammo, entry.count), entry.count)]
    split = _split_equipment_name(entry.name)
    if split is None:
        raise ValueError(f"Unknown kit item {entry.name!r}")
    template, material = split
    pieces: list[tuple[Item, int]] = []
    for _ in range(entry.count):
        piece = forge_equipment(template, material, enchant=False)
        piece.enchantment = 0
        piece.cursed = False
        piece.enchant_known = True
        piece.curse_known = True
        pieces.append((piece, 1))
    return pieces


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------

def _parse_kit(class_name: str, raw: list[Any]) -> tuple[KitEntry, ...]:
    entries: list[KitEntry] = []
    for item in raw:
        if isinstance(item, str):
            entry = KitEntry(item)
        else:
            data = dict(item)
            entry = KitEntry(str(data['name']), int(data.get('count', 1)))
        if entry.count < 1:
            raise ValueError(f"classes.json: {class_name} kit item {entry.name!r} needs a count of at least 1")
        if not kit_item_exists(entry.name):
            raise ValueError(f"classes.json: {class_name} kit item {entry.name!r} is unknown")
        entries.append(entry)
    return tuple(entries)


def _parse_skill_values(class_name: str, raw: dict[str, Any]) -> dict[str, int]:
    """Starting values from ``skill_values``, and from ``skills``: ranks from before skills had
    values, each worth ``RANK_POINTS``."""
    values = {str(k): int(v) for k, v in dict(raw.get('skill_values', {})).items()}
    for skill, rank in dict(raw.get('skills', {})).items():
        if skill in values:
            raise ValueError(f"classes.json: {class_name} gives {skill} in both skill_values and skills")
        if not 0 < int(rank) * RANK_POINTS <= SKILL_SETTINGS.max_value:
            raise ValueError(f"classes.json: {class_name} rank {rank} for {skill} is out of range")
        values[str(skill)] = int(rank) * RANK_POINTS
    for skill, value in values.items():
        if not 0 < value <= SKILL_SETTINGS.max_value:
            raise ValueError(f"classes.json: {class_name} value {value} for {skill} is out of range")
    return values


def _parse_class(raw: dict[str, Any]) -> CharacterClass:
    name = str(raw['name'])
    skill_values = _parse_skill_values(name, raw)
    aptitudes = {str(k): float(v) for k, v in dict(raw.get('aptitudes', {})).items()}
    for skill in list(skill_values) + list(aptitudes):
        if skill not in SKILL_CONFIG.skills:
            raise ValueError(f"classes.json: {name} names unknown skill {skill!r}")
    for skill, mult in aptitudes.items():
        if mult <= 0:
            raise ValueError(f"classes.json: {name} aptitude for {skill} must be positive")
    spells = tuple(str(s) for s in raw.get('spells', []))
    for spell in spells:
        if spell not in SPELLS:
            raise ValueError(f"classes.json: {name} names unknown spell {spell!r}")
    bonuses = {str(k): int(v) for k, v in dict(raw.get('bonuses', {})).items()}
    for stat in bonuses:
        if stat not in STATS:
            raise ValueError(f"classes.json: {name} bonus to unknown stat {stat!r}")
    mana_regen_bonus = float(raw.get('mana_regen_bonus', 0.0))
    if not math.isfinite(mana_regen_bonus) or mana_regen_bonus < 0:
        raise ValueError(f"classes.json: {name} mana regeneration bonus must be finite and nonnegative")
    return CharacterClass(
        name=name,
        description=str(raw.get('description', '')),
        kit=_parse_kit(name, list(raw.get('kit', []))),
        skill_values=skill_values,
        aptitudes=aptitudes,
        spells=spells,
        bonuses=bonuses,
        gold=int(raw.get('gold', 0)),
        mana_regen_bonus=mana_regen_bonus,
    )


def load_class_config(path: str = _CLASSES_PATH) -> ClassConfig:
    """Read ``data/classes.json``. Raises ``ValueError`` for unknown names or duplicate classes."""
    with open(path, 'r') as f:
        raw: dict[str, Any] = json.load(f)
    classes = [_parse_class(dict(entry)) for entry in raw.get('classes', [])]
    if not classes:
        raise ValueError("classes.json: no classes")
    names = [c.name for c in classes]
    if len(set(names)) != len(names):
        raise ValueError("classes.json: duplicate class names")
    picks = int(raw.get('free_skill_picks', 1))
    if picks < 0:
        raise ValueError("classes.json: free_skill_picks must not be negative")
    return ClassConfig(classes=classes, free_skill_picks=picks)


CLASS_CONFIG = load_class_config()
all_classes: list[CharacterClass] = CLASS_CONFIG.classes


def get_class(name: str) -> Optional[CharacterClass]:
    return CLASS_CONFIG.get(name)


# ----------------------------------------------------------------------
# Character creation
# ----------------------------------------------------------------------

def free_pick_options(cls: CharacterClass) -> list[str]:
    """Skills a character of ``cls`` may take as a free pick (those the class does not start with)."""
    return [s for s in skill_names() if s not in cls.skill_values]


def random_free_picks(cls: CharacterClass, rng: Optional[random.Random] = None) -> list[str]:
    """``free_skill_picks`` distinct random free picks (the quick-start character)."""
    r = rng if rng is not None else random
    options = free_pick_options(cls)
    return r.sample(options, min(CLASS_CONFIG.free_skill_picks, len(options)))


def starting_spells(race_spells: Sequence[str], cls: Optional[CharacterClass]) -> list[str]:
    """Race spells then class spells, in order, without duplicates."""
    spells: list[str] = []
    for spell in list(race_spells) + list(cls.spells if cls is not None else ()):
        if spell not in spells:
            spells.append(spell)
    return spells


def apply_class_bonuses(stats: dict[str, int], cls: CharacterClass) -> dict[str, int]:
    """``stats`` with the class's stat bonuses added (never below 1)."""
    return {stat: max(1, value + cls.bonuses.get(stat, 0)) for stat, value in stats.items()}


def give_class_kit(entity: Entity, cls: CharacterClass) -> None:
    """Replace the default starting kit with the class's: the pack keeps only the starting food,
    the slots are emptied, then the kit is equipped where it fits (the rest goes in the pack),
    and the kit's potion and scroll kinds are the only ones known."""
    for slot in entity.equipment.values():
        slot['item'] = None
    entity.inventory.clear()
    if entity.identification is not None:
        entity.identification.known.clear()
    for food_name, count in STATUS_CONFIG.starting_food.items():
        food = next((item for item in all_consumables if item.name == food_name), None)
        if food is not None:
            entity.add_item(food, count)
    for entry in cls.kit:
        for item, count in make_kit_items(entry):
            entity.add_item(item, count)
            if entity.identification is not None:
                entity.identification.identify(item)
            if isinstance(item, Equipment):
                entity.equip_item(item)


def apply_class(
    entity: Entity,
    cls: CharacterClass,
    race_spells: Sequence[str] = (),
    free_picks: Sequence[str] = (),
) -> None:
    """Make ``entity`` (a new player, stats already set) a ``cls``: class name, skill values and
    aptitudes, free picks at ``starting_value``, kit, gold, mana and race + class spells.

    Class stat bonuses are not applied here (``apply_class_bonuses`` at creation), so the
    stats shown during creation are the final ones.
    """
    entity.player_class = cls.name
    apply_starting_skills(entity, [s for s in free_picks if s not in cls.skill_values])
    for skill, value in cls.skill_values.items():
        entity.skills.values[skill] = max(entity.skills.values.get(skill, 0), value)
    entity.skills.aptitudes.update(cls.aptitudes)
    # Skills first: the Rogue's second dagger needs Dual Wielding to go in the off hand.
    give_class_kit(entity, cls)
    entity.money += cls.gold
    apply_starting_magic(entity, starting_spells(race_spells, cls))

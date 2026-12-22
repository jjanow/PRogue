from __future__ import annotations
import json
from dataclasses import dataclass
from classes import rng as random
import os
from typing import Any, Callable, Optional, TYPE_CHECKING
from classes.item import Item, Equipment
from classes.equipment_affixes import AFFIXES
from classes.identification import ENCHANT_CHANCE, roll_enchantment
from classes import game_config

if TYPE_CHECKING:
    from classes.entity import Entity


ARTIFACTS_FILENAME = 'artifacts.json'
# Not item lists: the identification appearance table (classes/identification.py).
APPEARANCES_FILENAME = 'appearances.json'
DETECT_MAGIC_RADIUS = 8
LIGHT_SIGHT_BONUS = 3
LIGHT_DURATION = 30
SKILL_BOOK_EFFECT = 'teach_skill'
MATERIAL_GROUPS = {
    'missile weapon': 'wood', 'cloak': 'cloth', 'boots': 'cloth', 'girdle': 'cloth',
    'ring': 'jewel', 'amulet': 'jewel',
}
_ARTIFACTS_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'items', ARTIFACTS_FILENAME
)


# Spellbook name -> the spell id it teaches (consumables with ``"effect": "learn_spell"``).
spellbook_spells: dict[str, str] = {}
consumable_min_depths: dict[str, int] = {}


@dataclass(frozen=True)
class SkillBook:
    """What a skill book teaches: ``points`` in ``skill`` to a reader whose value is ``lowest``..``highest``."""
    skill: str
    points: int
    lowest: int
    highest: int


# Skill book name -> what it teaches (consumables with ``"effect": "teach_skill"``).
skill_books: dict[str, SkillBook] = {}
# Consumables never in the random floor, loot and shop pools (``shop_only`` ones and skill books).
shop_only_consumables: set[str] = set()


class Material:
    def __init__(self, name: str, power: float, groups: frozenset[str] = frozenset()) -> None:
        self.name = name
        self.power = power
        self.groups = groups
        # Higher tier materials are worth more
        self.value_multiplier: float = power


def load_materials() -> list[Material]:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    materials_path = os.path.join(script_dir, '..', 'data', 'materials', 'materials.json')
    with open(materials_path, 'r') as f:
        material_data: list[dict[str, Any]] = json.load(f)
    return materials_from_records(material_data)


def materials_from_records(material_data: list[dict[str, Any]]) -> list[Material]:
    return [Material(m['name'], m['power'], frozenset(m.get('groups', []))) for m in material_data]


def read_item_records(items_dir: str | None = None) -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]
]:
    """The base consumable, gear and artifact records from ``data/items`` (gear files in sorted order)."""
    if items_dir is None:
        items_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'items')
    with open(os.path.join(items_dir, 'consumables.json'), 'r') as file:
        consumable_data: list[dict[str, Any]] = json.load(file)
    gear_data: list[dict[str, Any]] = []
    for fname in sorted(os.listdir(items_dir)):  # sorted: the same order on every machine
        if not fname.endswith('.json') or fname in (
            'consumables.json', ARTIFACTS_FILENAME, APPEARANCES_FILENAME, 'affixes.json',
        ):
            continue
        with open(os.path.join(items_dir, fname), 'r') as file:
            gear_data.extend(json.load(file))
    artifact_path = os.path.join(items_dir, ARTIFACTS_FILENAME)
    artifact_data: list[dict[str, Any]] = []
    if os.path.exists(artifact_path):
        with open(artifact_path, 'r') as file:
            artifact_data = json.load(file)
    return consumable_data, gear_data, artifact_data


def load_items() -> tuple[
    list[Item],
    list[Equipment],
    list[Item],
    list[Material],
    list[Item | Equipment],
]:
    consumable_data, gear_data, _ = read_item_records()
    return items_from_records(consumable_data, gear_data, None)


@dataclass
class ItemSet:
    """Item templates built from records, with the side tables the consumables fill."""
    consumables: list[Item]
    equipment: list[Equipment]
    misc: list[Item]
    materials: list[Material]
    spellbooks: dict[str, str]
    min_depths: dict[str, int]
    shop_only: set[str]
    skill_books: dict[str, SkillBook]

    @property
    def items(self) -> list[Item | Equipment]:
        return [*self.consumables, *self.equipment, *self.misc]


def build_consumable(item_data: dict[str, Any]) -> Item:
    """One consumable template from its record."""
    effect = create_effect(item_data['effect'], item_data['value'], item_data.get('duration', None))
    return Item(
        item_data['name'],
        effect,
        item_data.get('duration', None),
        value=item_data.get('value'),
        weight=item_data.get('weight', 1),
        effect_type=item_data.get('effect'),
        gold_value=item_data.get('gold', 10),
        material_type=item_data.get('material_type'),
    )


def build_skill_book(item_data: dict[str, Any]) -> SkillBook:
    """What a ``teach_skill`` record teaches; ``ValueError`` when its numbers make no sense."""
    points, lowest, highest = item_data['value'], item_data.get('from', 0), item_data['up_to']
    if any(isinstance(n, bool) or not isinstance(n, int) for n in (points, lowest, highest)) \
            or points < 1 or not 0 <= lowest <= highest:
        raise ValueError("a skill book needs whole numbers: value of 1 or more, and from no higher than up_to")
    return SkillBook(str(item_data['skill']), points, lowest, highest)


def build_gear(item_data: dict[str, Any]) -> Item:
    """One equipment template (a record with a slot or type other than ``misc``) or misc item."""
    accuracy: float = item_data.get('accuracy', 0)
    material_type: Optional[str] = item_data.get('material_type')
    # Check for either 'slot' or 'type' field to determine if it's equipment
    slot: Optional[str] = item_data.get('slot') or item_data.get('type')
    if slot and slot != 'misc':
        eq = Equipment(
            item_data['name'],
            slot,
            item_data.get('body_part', 'unknown'),
            0,
            damage=item_data.get('damage'),
            ac=item_data.get('ac'),
            accuracy_bonus=accuracy,
            weight=item_data.get('weight', 1),
            material_type=material_type,
            gold_value=item_data.get('gold', 50),
        )
        eq.launches = item_data.get('ammo_type')
        eq.range = item_data.get('range', 0)
        eq.skill = item_data.get('skill')
        eq.material_group = item_data.get('material_group', MATERIAL_GROUPS.get(slot, 'metal'))
        for affix_id in item_data.get('affixes', ()):
            if not eq.add_affix(AFFIXES[affix_id]):
                raise ValueError(f'Invalid affix {affix_id!r} on {eq.name}')
        return eq
    else:
        effect_type = item_data.get('effect')
        power = item_data.get('power')
        duration = item_data.get('duration')
        misc = Item(
            item_data['name'],
            create_effect(effect_type, power, duration) if effect_type else None,
            duration=duration,
            value=power,
            weight=item_data.get('weight', 1),
            effect_type=effect_type,
            gold_value=item_data.get('gold', item_data.get('value', 0)),
            material_type=material_type,
        )
        if item_data.get('ammo_type'):
            misc.effect = None
            misc.ammo_type = item_data['ammo_type']
            misc.ammo_damage = item_data.get('damage', {'min': 1, 'max': 2})
            lo, hi = item_data.get('stack', [1, 1])
            misc.stack_range = (lo, hi)
        return misc



def build_item_set(
    consumable_data: list[dict[str, Any]],
    gear_data: list[dict[str, Any]],
    materials: list[Material],
) -> ItemSet:
    """Build every item template without touching the loaded content."""
    result = ItemSet([], [], [], materials, {}, {}, set(), {})
    for item_data in consumable_data:
        if item_data.get('spell'):
            result.spellbooks[item_data['name']] = str(item_data['spell'])
        if 'min_depth' in item_data:
            result.min_depths[item_data['name']] = int(item_data['min_depth'])
        if item_data.get('effect') == SKILL_BOOK_EFFECT:
            result.skill_books[item_data['name']] = build_skill_book(item_data)
        if item_data.get('shop_only') or item_data.get('effect') == SKILL_BOOK_EFFECT:
            result.shop_only.add(item_data['name'])
        result.consumables.append(build_consumable(item_data))
    for item_data in gear_data:
        item = build_gear(item_data)
        if isinstance(item, Equipment):
            result.equipment.append(item)
        else:
            result.misc.append(item)
    return result


def items_from_records(
    consumable_data: list[dict[str, Any]],
    gear_data: list[dict[str, Any]],
    material_data: list[dict[str, Any]] | None,
) -> tuple[
    list[Item],
    list[Equipment],
    list[Item],
    list[Material],
    list[Item | Equipment],
]:
    """Build item templates from records and fill the consumable side tables;
    ``material_data`` ``None`` reads the base materials."""
    all_mats = load_materials() if material_data is None else materials_from_records(material_data)
    built = build_item_set(consumable_data, gear_data, all_mats)
    spellbook_spells.clear()
    spellbook_spells.update(built.spellbooks)
    consumable_min_depths.clear()
    consumable_min_depths.update(built.min_depths)
    shop_only_consumables.clear()
    shop_only_consumables.update(built.shop_only)
    skill_books.clear()
    skill_books.update(built.skill_books)
    return built.consumables, built.equipment, built.misc, all_mats, built.items


@dataclass(frozen=True)
class ArtifactCache:
    name: str
    min_depth: int
    dungeon: str | None


def load_artifacts(path: str = _ARTIFACTS_PATH, *, caches: list[ArtifactCache] | None = None
                   ) -> tuple[list[Item], set[str]]:
    """Load unique artifacts (never part of random loot) and the names of quest artifacts."""
    if not os.path.exists(path):
        return [], set()
    with open(path, 'r') as file:
        artifact_data: list[dict[str, Any]] = json.load(file)
    return artifacts_from_records(artifact_data, caches=caches)


def artifacts_from_records(artifact_data: list[dict[str, Any]], *, caches: list[ArtifactCache] | None = None,
                           equipment: list[Equipment] | None = None, materials: list[Material] | None = None,
                           ) -> tuple[list[Item], set[str]]:
    """Artifacts from records; gear artifacts are built on ``equipment`` and ``materials``
    (by default the loaded ones)."""
    equipment = all_equipment if equipment is None else equipment
    materials = all_materials if materials is None else materials
    artifacts: list[Item] = []
    quest_names: set[str] = set()
    for item_data in artifact_data:
        name = item_data['name']
        if 'base_item' in item_data:
            base = next(item for item in equipment if item.name == item_data['base_item'])
            material = next(mat for mat in materials if mat.name == item_data['material_type'])
            gear = forge_equipment(base, material, enchant=False)
            gear.name = name
            gear.gold_value = item_data.get('gold', gear.gold_value)
            gear.enchantment = int(item_data.get('enchantment', 0))
            for affix_id in item_data.get('affixes', []):
                if not gear.add_affix(AFFIXES[affix_id]):
                    raise ValueError(f'Invalid affix {affix_id!r} on {name}')
            artifacts.append(gear)
        else:
            artifacts.append(Item(name, None, weight=item_data.get('weight', 1),
                                  gold_value=item_data.get('gold', 0), material_type=item_data.get('material_type')))
        if item_data.get('quest', False):
            quest_names.add(name)
        if caches is not None and 'min_depth' in item_data:
            caches.append(ArtifactCache(name, int(item_data['min_depth']), item_data.get('dungeon')))
    return artifacts, quest_names


def is_artifact(item: Item) -> bool:
    return item.name in _artifacts_by_name


def create_artifact(name: str) -> Item | None:
    """Return a fresh copy of the named artifact, or ``None`` if it is not defined."""
    from copy import copy
    template = _artifacts_by_name.get(name)
    return copy(template) if template is not None else None


def template_duration(name: str) -> int | None:
    """The duration of the consumable template called ``name``, or None."""
    template = next((c for c in all_items if c.name == name), None)
    return template.duration if template is not None else None


def consumables_for_depth(depth: int | None) -> list[Item]:
    """Consumables in the random floor and monster loot pools at this depth."""
    return [item for item in all_consumables
            if item.name not in shop_only_consumables
            and consumable_min_depths.get(item.name, 1) <= max(1, depth or 1)]


# Effects ``create_effect`` knows; a pack script may register more (``classes/scripting.py``).
CONSUMABLE_EFFECTS = (
    'heal', 'restore_mana', 'boost_strength', 'boost_dexterity', 'boost_constitution', 'boost_intelligence',
    'boost_speed', 'boost_charisma', 'cure_poison', 'inflict_poison', 'satiate', 'identify', 'remove_curse',
    'detect_magic', 'recall', 'light', 'learn_spell', 'poison', 'damage',
    'teach_skill',
)


def create_effect(
    effect_type: str,
    value: Any,
    duration: Any,
) -> Callable[[Entity], Any]:
    fn: Callable[[Entity], Any]
    if effect_type == 'heal':
        fn = lambda e: e.heal(value)
    elif effect_type == 'restore_mana':
        fn = lambda e: e.restore_mana(value)
    elif effect_type == 'boost_strength':
        fn = lambda e: e.apply_temporary_boost('strength', value, duration)
    elif effect_type == 'boost_dexterity':
        fn = lambda e: e.apply_temporary_boost('dexterity', value, duration)
    elif effect_type == 'boost_constitution':
        fn = lambda e: e.apply_temporary_boost('constitution', value, duration)
    elif effect_type == 'boost_intelligence':
        fn = lambda e: e.apply_temporary_boost('intelligence', value, duration)
    elif effect_type == 'boost_speed':
        fn = lambda e: e.apply_temporary_boost('speed', value, duration)
    elif effect_type == 'boost_charisma':
        fn = lambda e: e.apply_temporary_boost('charisma', value, duration)
    elif effect_type == 'cure_poison':
        fn = lambda e: e.cure_poison()
    elif effect_type == 'inflict_poison':
        fn = lambda e: e.apply_poison(value, duration)
    elif effect_type == 'satiate':
        fn = lambda e: e.satiate(value)
    elif effect_type == 'identify':
        fn = lambda e: e.identify_item()
    elif effect_type == 'remove_curse':
        fn = lambda e: e.remove_curse()
    elif effect_type == 'detect_magic':
        # Game.use_item resolves detection because it needs the map and floor items.
        fn = lambda e: "No magic is detected."
    elif effect_type == 'recall':
        # Game.use_item resolves recall because it changes locations.
        fn = lambda e: "The scroll tugs at you."
    elif effect_type == 'light':
        fn = lambda e: e.apply_temporary_boost('light', value or LIGHT_SIGHT_BONUS, duration or LIGHT_DURATION)
    elif effect_type == 'learn_spell':
        # Game.use_item handles spellbooks (learning needs the fail roll and messages).
        fn = lambda e: "You leaf through the book."
    elif effect_type == SKILL_BOOK_EFFECT:
        # Game.use_item handles skill books (they may be refused).
        fn = lambda e: "You leaf through the book."
    elif effect_type in ('poison', 'damage'):
        fn = lambda e: e.take_damage(value)
    else:
        # Game.use_item resolves pack-script effects before calling this.
        fn = lambda e: f"Unknown effect: {effect_type}"
    return fn


(
    all_consumables,
    all_equipment,
    all_misc,
    all_materials,
    all_items,
) = load_items()

all_ammo: list[Item] = [item for item in all_misc if item.is_ammo]


def create_ammo(template: Item, quantity: int = 1) -> Item:
    """A fresh ammo item copied from ``template``, ``quantity`` pieces in the stack."""
    ammo = Item(template.name, None, weight=template.weight, gold_value=template.gold_value)
    ammo.ammo_type = template.ammo_type
    ammo.ammo_damage = template.ammo_damage
    ammo.stack_range = template.stack_range
    ammo.quantity = quantity
    return ammo


def weapon_skill_for(name: str) -> Optional[str]:
    """The skill of the weapon template ``name`` is made from ("Steel Long Spear" -> the
    "Long Spear" template, the longest matching name), or ``None``."""
    matches = [
        t for t in all_equipment
        if t.is_weapon and (name == t.name or name.endswith(' ' + t.name))
    ]
    if not matches:
        return None
    return max(matches, key=lambda t: len(t.name)).skill


def material_for_depth(
    depth: int,
    rng: Optional[random.Random] = None,
    materials: Optional[list[Material]] = None,
    window: Optional[game_config.LootMaterials] = None,
) -> Material:
    """Sample a depth's power window, weighting rolls toward the more common lower powers."""
    r = rng or random
    pool = materials if materials is not None else all_materials
    window = window if window is not None else game_config.GAME_CONFIG.loot_materials
    if window is None:
        return r.choice(pool)
    lucky = r.random() < window.lucky_chance
    low, high = window.power_range(depth, lucky)
    fitting = [m for m in pool if low <= m.power <= high]
    if not fitting:
        return max((m for m in pool if m.power <= high), key=lambda m: m.power,
                   default=min(pool, key=lambda m: m.power))
    return r.choices(fitting, weights=[1 / (1 + m.power - low) ** 0.65 for m in fitting])[0]


def materials_for(template: Equipment) -> list[Material]:
    return [m for m in all_materials if not m.groups or template.material_group in m.groups]


def forge_equipment(
    template: Equipment,
    material: Optional[Material] = None,
    rng: Optional[random.Random] = None,
    enchant: bool = True,
    depth: Optional[int] = None,
) -> Equipment:
    """Combine a base and material, optionally rolling depth-gated loot effects and curses."""
    depth = max(1, depth or 1)
    r = rng or random
    if material is None:
        material = material_for_depth(depth, rng, materials_for(template))
    equipment = Equipment(
        f"{material.name} {template.name}",
        template.slot,
        template.body_part,
        material.power,
        damage=template.damage,
        ac=template.ac,
        accuracy_bonus=template.accuracy_bonus,
        weight=template.weight,
        material_type=material.name,
        gold_value=template.gold_value * material.value_multiplier,
    )
    equipment.launches = template.launches
    equipment.range = template.range
    equipment.skill = template.skill
    equipment.base_item = template.base_item
    equipment.material_group = template.material_group
    equipment.affixes = template.affixes
    if enchant:
        config = game_config.GAME_CONFIG.gear_loot
        magic_chance = config.magic_chance(depth)
        equipment.enchantment, equipment.cursed = roll_enchantment(rng, min(ENCHANT_CHANCE, magic_chance))
        mods = 0
        if r.random() < config.mod_chance:
            mods = 1 + int(r.random() < config.extra_mod_chance)
        magic = not equipment.cursed and not equipment.enchantment and r.random() < magic_chance
        for kind in ['mod'] * mods + ['enchantment'] * int(magic):
            available = [a for a in AFFIXES.values() if a.kind == kind and a.min_depth <= depth
                         and a.weight > 0 and a.fits(equipment)
                         and all((old.kind, old.effect) != (a.kind, a.effect) for old in equipment.affixes)]
            if available:
                equipment.add_affix(r.choices(available, weights=[a.weight for a in available])[0])
        equipment.enchant_known = False
        equipment.curse_known = False
    return equipment


artifact_caches: list[ArtifactCache] = []
all_artifacts, quest_artifact_names = load_artifacts(caches=artifact_caches)
_artifacts_by_name = {item.name: item for item in all_artifacts}


def install_items(
    consumable_data: list[dict[str, Any]],
    gear_data: list[dict[str, Any]],
    material_data: list[dict[str, Any]],
    artifact_data: list[dict[str, Any]],
) -> None:
    """Replace the loaded item content in place, so modules that imported the lists see it.
    Everything is built first: an error leaves the loaded content as it was."""
    built = build_item_set(consumable_data, gear_data, materials_from_records(material_data))
    caches: list[ArtifactCache] = []
    artifacts, quest_names = artifacts_from_records(artifact_data, caches=caches,
                                                    equipment=built.equipment, materials=built.materials)
    all_consumables[:] = built.consumables
    all_equipment[:] = built.equipment
    all_misc[:] = built.misc
    all_materials[:] = built.materials
    all_items[:] = built.items
    all_ammo[:] = [item for item in built.misc if item.is_ammo]
    spellbook_spells.clear()
    spellbook_spells.update(built.spellbooks)
    consumable_min_depths.clear()
    consumable_min_depths.update(built.min_depths)
    shop_only_consumables.clear()
    shop_only_consumables.update(built.shop_only)
    skill_books.clear()
    skill_books.update(built.skill_books)
    artifact_caches[:] = caches
    all_artifacts[:] = artifacts
    quest_artifact_names.clear()
    quest_artifact_names.update(quest_names)
    _artifacts_by_name.clear()
    _artifacts_by_name.update({item.name: item for item in artifacts})

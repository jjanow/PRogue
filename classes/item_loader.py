from __future__ import annotations
import json
from classes import rng as random
import os
from typing import Any, Callable, Optional, TYPE_CHECKING
from classes.item import Item, Equipment
from classes.identification import roll_enchantment
from classes import game_config

if TYPE_CHECKING:
    from classes.entity import Entity


ARTIFACTS_FILENAME = 'artifacts.json'
# Not item lists: the identification appearance table (classes/identification.py).
APPEARANCES_FILENAME = 'appearances.json'
_ARTIFACTS_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'items', ARTIFACTS_FILENAME
)


# Spellbook name -> the spell id it teaches (consumables with ``"effect": "learn_spell"``).
spellbook_spells: dict[str, str] = {}


class Material:
    def __init__(self, name: str, power: float) -> None:
        self.name = name
        self.power = power
        # Higher tier materials are worth more
        self.value_multiplier: float = power


def load_materials() -> list[Material]:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    materials_path = os.path.join(script_dir, '..', 'data', 'materials', 'materials.json')
    with open(materials_path, 'r') as f:
        material_data: list[dict[str, Any]] = json.load(f)
    return [Material(m['name'], m['power']) for m in material_data]


def load_items() -> tuple[
    list[Item],
    list[Equipment],
    list[Item],
    list[Material],
    list[Item | Equipment],
]:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    items_dir = os.path.join(script_dir, '..', 'data', 'items')

    consumables_path = os.path.join(items_dir, 'consumables.json')
    with open(consumables_path, 'r') as file:
        consumable_data: list[dict[str, Any]] = json.load(file)

    all_mats = load_materials()

    consumables: list[Item] = []
    spellbook_spells.clear()
    for item_data in consumable_data:
        if item_data.get('spell'):
            spellbook_spells[item_data['name']] = str(item_data['spell'])
        effect = create_effect(item_data['effect'], item_data['value'], item_data.get('duration', None))
        item = Item(
            item_data['name'],
            effect,
            item_data.get('duration', None),
            value=item_data.get('value'),
            weight=item_data.get('weight', 1),
            effect_type=item_data.get('effect'),
            gold_value=item_data.get('gold', 10),
            material_type=item_data.get('material_type'),
        )
        consumables.append(item)

    equipment: list[Equipment] = []
    misc_items: list[Item] = []
    for fname in sorted(os.listdir(items_dir)):  # sorted: the same order on every machine
        if not fname.endswith('.json') or fname in ('consumables.json', ARTIFACTS_FILENAME, APPEARANCES_FILENAME):
            continue
        path = os.path.join(items_dir, fname)
        with open(path, 'r') as file:
            items: list[dict[str, Any]] = json.load(file)
        for item_data in items:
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
                equipment.append(eq)
            else:
                no_effect: Callable[[Entity], None] = lambda e: None
                misc = Item(
                    item_data['name'],
                    no_effect,
                    weight=item_data.get('weight', 1),
                    gold_value=item_data.get('gold', item_data.get('value', 0)),
                    material_type=material_type,
                )
                if item_data.get('ammo_type'):
                    misc.effect = None
                    misc.ammo_type = item_data['ammo_type']
                    misc.ammo_damage = item_data.get('damage', {'min': 1, 'max': 2})
                    lo, hi = item_data.get('stack', [1, 1])
                    misc.stack_range = (lo, hi)
                misc_items.append(misc)

    all_items: list[Item | Equipment] = consumables + equipment + misc_items  # type: ignore[assignment]
    return consumables, equipment, misc_items, all_mats, all_items


def load_artifacts(path: str = _ARTIFACTS_PATH) -> tuple[list[Item], set[str]]:
    """Load unique artifacts (never part of random loot) and the names of quest artifacts."""
    if not os.path.exists(path):
        return [], set()
    with open(path, 'r') as file:
        artifact_data: list[dict[str, Any]] = json.load(file)
    artifacts: list[Item] = []
    quest_names: set[str] = set()
    for item_data in artifact_data:
        artifacts.append(Item(
            item_data['name'],
            None,
            weight=item_data.get('weight', 1),
            gold_value=item_data.get('gold', 0),
            material_type=item_data.get('material_type'),
        ))
        if item_data.get('quest', False):
            quest_names.add(item_data['name'])
    return artifacts, quest_names


def is_artifact(item: Item) -> bool:
    return any(a.name == item.name for a in all_artifacts)


def create_artifact(name: str) -> Item | None:
    """Return a fresh copy of the named artifact, or ``None`` if it is not defined."""
    template = next((a for a in all_artifacts if a.name == name), None)
    if template is None:
        return None
    return Item(
        template.name,
        None,
        weight=template.weight,
        gold_value=template.gold_value,
        material_type=template.material_type,
    )


def template_duration(name: str) -> int | None:
    """The duration of the consumable template called ``name``, or None."""
    template = next((c for c in all_consumables if c.name == name), None)
    return template.duration if template is not None else None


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
        fn = lambda e: e.detect_magic()
    elif effect_type == 'light':
        fn = lambda e: e.cast_light()
    elif effect_type == 'learn_spell':
        # Game.use_item handles spellbooks (learning needs the fail roll and messages).
        fn = lambda e: "You leaf through the book."
    elif effect_type in ('poison', 'damage'):
        fn = lambda e: e.take_damage(value)
    else:
        fn = lambda e: f"Unknown effect: {effect_type}"
    return fn


(
    all_consumables,
    all_equipment,
    all_misc,
    all_materials,
    all_items,
) = load_items()

all_artifacts, quest_artifact_names = load_artifacts()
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
    """A material for equipment found on ``depth``: uniform over the materials whose power is in
    the depth's window (``loot_materials`` in data/game.json), every material without one."""
    r = rng or random
    pool = materials if materials is not None else all_materials
    window = window if window is not None else game_config.GAME_CONFIG.loot_materials
    if window is None:
        return r.choice(pool)
    lucky = r.random() < window.lucky_chance
    low, high = window.power_range(depth, lucky)
    fitting = [m for m in pool if low <= m.power <= high]
    if not fitting:
        # Past the strongest material: the top tier; below the weakest: the bottom tier.
        best = max(pool, key=lambda m: m.power)
        fitting = [best if low > best.power else min(pool, key=lambda m: m.power)]
    return r.choice(fitting)


def forge_equipment(
    template: Equipment,
    material: Optional[Material] = None,
    rng: Optional[random.Random] = None,
    enchant: bool = True,
    depth: Optional[int] = None,
) -> Equipment:
    """A new piece of equipment from ``template`` in ``material``; when omitted, a material for
    ``depth`` (``material_for_depth``), or any material without a depth.

    With ``enchant`` (the default) it gets a random enchantment, sometimes negative
    and cursed (``roll_enchantment``), which the player does not know yet.
    """
    if material is None:
        if depth is not None:
            material = material_for_depth(depth, rng)
        else:
            material = rng.choice(all_materials) if rng is not None else random.choice(all_materials)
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
    if enchant:
        equipment.enchantment, equipment.cursed = roll_enchantment(rng)
        equipment.enchant_known = False
        equipment.curse_known = False
    return equipment

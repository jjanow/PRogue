"""Item descriptions for the examine command (``I``): what the player knows about an item.

Nothing here reveals more than the item's displayed name does: an unidentified potion or
scroll says only that its effect is unknown, an unknown enchantment or curse stays unknown.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from classes import scripting
from classes.item import Equipment, Item
from classes.item_loader import is_artifact, skill_books, spellbook_spells
from classes.shop import item_value
from classes.spell_system import get_spell

if TYPE_CHECKING:
    from classes.entity import Entity

# What a consumable's effect does; {value} and {duration} come from the item.
EFFECT_TEXT: dict[str, str] = {
    'heal': "Restores {value} health.",
    'restore_mana': "Restores {value} mana.",
    'boost_strength': "Raises Strength by {value} for {duration} turns.",
    'boost_dexterity': "Raises Dexterity by {value} for {duration} turns.",
    'boost_constitution': "Raises Constitution by {value} for {duration} turns.",
    'boost_intelligence': "Raises Intelligence by {value} for {duration} turns.",
    'boost_speed': "Raises Speed by {value} for {duration} turns, so monsters act less often.",
    'boost_charisma': "Raises Charisma by {value} for {duration} turns.",
    'cure_poison': "Cures poison.",
    'inflict_poison': "Poisonous: {value} damage a turn for {duration} turns. Better thrown than drunk.",
    'satiate': "Eases hunger by {value}.",
    'identify': "Identifies one item in your pack.",
    'remove_curse': "Lifts the curse from your worn items.",
    'detect_magic': "Reveals the locations of magical items within {value} tiles, even through walls.",
    'recall': ("Teleports you to the nearest town from a dungeon. From outside a dungeon, it returns you "
               "to the up stair on the last dungeon floor you left."),
    'light': "Extends limited sight and doorway vision by up to {value} tiles for {duration} turns.",
    'poison': "Harmful: deals {value} damage.",
    'damage': "Harmful: deals {value} damage.",
}

CATEGORY_TEXT: dict[str, str] = {
    'potion': "A potion: drink it from the inventory, or throw it at a monster.",
    'drink': "A drink: use it from the inventory.",
    'scroll': "A scroll: read it from the inventory.",
    'food': "Food: eat it from the inventory.",
    'herb': "A herb: eat it from the inventory.",
    'book': "Study it to learn the spell. It is used up even if you fail.",
    'toxin': "A vial of poison. It shatters on impact when thrown.",
}


def _number(value: float | None) -> str:
    if value is None:
        return "?"
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def effect_text(item: Item) -> str | None:
    """The sentence for ``item``'s effect, or None when it has none worth saying."""
    template = EFFECT_TEXT.get(item.effect_type or '') or scripting.active().describe(item.effect_type or '')
    if template is None:
        return None
    try:
        return template.format(value=_number(item.value), duration=_number(item.duration))
    except (KeyError, IndexError, ValueError):  # a pack script's description with other braces
        return template


def _damage_text(damage: dict[str, int] | int | None) -> str | None:
    if isinstance(damage, dict):
        return f"{damage.get('min', 0)}-{damage.get('max', 0)}"
    if isinstance(damage, int) and damage:
        return str(damage)
    return None


def _equipment_lines(item: Equipment, kind_known: bool = True) -> list[str]:
    lines: list[str] = []
    slot = item.slot.replace(' (right)', '').replace(' (left)', '')
    lines.append(f"Worn as: {slot}.")
    damage = _damage_text(item.damage)
    if damage is not None:
        lines.append(f"Damage {damage}" + (f", {item.skill} skill." if item.skill else "."))
    if item.launches:
        lines.append(f"Shoots {item.launches}s, range {item.range}.")
    if item.ac:
        lines.append(f"Armour class {item.ac}.")
    if item.attack_accuracy:
        lines.append(f"Accuracy {item.attack_accuracy:+g}.")
    # An unidentified ring or amulet keeps its power (part of the bonus) hidden.
    if item.is_weapon:
        if item.enchant_known and kind_known:
            lines.append(f"Damage bonus {item.damage_bonus:+g}.")
    elif item.enchant_known and kind_known:
        lines.append(f"Defense {item.defense_bonus:+g}.")
    if not item.enchant_known:
        lines.append("Its enchantment is unknown; wear it a while or identify it.")
    for affix in item.affixes:
        if affix.kind == 'mod' or item.enchant_known:
            kind = 'Modification' if affix.kind == 'mod' else 'Enchantment'
            lines.append(f'{kind} • {affix.name}. {affix.text()}')
    if item.curse_known:
        if item.cursed:
            lines.append("It is cursed: once worn, it can't be taken off until the curse is lifted.")
    else:
        lines.append("You don't know whether it is cursed.")
    return lines


def describe_item(viewer: Entity, item: Item, count: int = 1) -> list[str]:
    """What ``viewer`` (the player) knows about ``item``: its name, what it does, weight and value."""
    from classes.identification import Identification
    from classes.training import book_refusal
    ident: Identification | None = viewer.identification
    name = viewer.item_name(item)
    lines = [name if count <= 1 else f"{name} (x{count})"]
    known = ident is None or ident.is_kind_known(item)
    if is_artifact(item):
        lines.append("An artifact: there is only one of these.")
    if isinstance(item, Equipment):
        if is_artifact(item):
            lines.append(f'Made from {item.material_type} {item.base_item}.')
        if item.slot.startswith('ring') or item.slot == 'amulet':
            if not known:
                lines.append("You don't know what it does; put it on to find out.")
        lines.extend(_equipment_lines(item, known))
    elif item.is_ammo:
        damage = _damage_text(item.ammo_damage)
        lines.append(f"Ammunition for {item.ammo_type} launchers"
                     + (f", damage {damage}." if damage else "."))
        lines.append("It can break when fired; arrows that land can be picked up again.")
    else:
        skill_book = skill_books.get(item.name)
        category = CATEGORY_TEXT.get(item.material_type or '') if skill_book is None else (
            "Study it to raise a skill. Each kind teaches you once.")
        if category is not None:
            lines.append(category)
        if not known:
            lines.append("You don't know what it does. Using it will tell you.")
        elif skill_book is not None:
            lines.append(f"Raises {skill_book.skill} by {skill_book.points}, for a reader with "
                         f"{skill_book.lowest} to {skill_book.highest} in it.")
            refusal = book_refusal(viewer, item)
            lines.append(refusal if refusal is not None else "You could learn from it now.")
        elif item.effect_type == 'learn_spell':
            spell = get_spell(spellbook_spells.get(item.name, ''))
            if spell is not None:
                lines.append(f"Teaches {spell.name}: {spell.school} level {spell.level}, "
                             f"{spell.mana_cost} mana, {spell.targeting}.")
                if spell.description:
                    lines.append(spell.description)
                if spell.range:
                    lines.append(f"Range {spell.range} tiles." + (
                        f" Blast radius {spell.radius} tiles." if spell.radius else ""))
                if spell.duration:
                    lines.append(f"Duration {spell.duration} turns.")
        else:
            text = effect_text(item)
            if text is not None:
                lines.append(text)
                if item.name == 'Enchanted Lens':
                    lines.append("It crumbles after one use.")
                elif item.name == 'Power Crystal':
                    lines.append("It crumbles after restoring mana once.")
            elif item.effect_type is None and not is_artifact(item):
                lines.append("An empty vessel sold as a trade good." if item.name == 'Phylactery' else "A trade good.")
            elif is_artifact(item):
                lines.append("Return it to Millhaven to complete the quest.")
    # The value would give an unidentified kind away.
    if known:
        lines.append(f"Weight {item.weight}, worth about {_number(item_value(item))} gold.")
    else:
        lines.append(f"Weight {item.weight}.")
    return lines

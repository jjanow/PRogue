"""The numbers combat and movement use, each as the list of (source, amount) it is the sum of.

``Entity``, ``CombatSystem`` and ``Game`` take their values from here, and the character sheet
(``classes/character_sheet.py``) shows the same lists, so the two can't disagree. Every list ends with
what ``bonuses.PROVIDERS`` add. All neutral for monsters, which have no skills or traits.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from classes import effects, skill_system as skills
from classes.bonuses import RESIST, Source, extra_sources, total
from classes.stat_effects import corridor_sight_radius
from classes.systems.status_system import hunger_stat_penalty

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.item import Equipment, Item

# A melee blow's damage swings this much either way.
DAMAGE_SWING = 2
UNARMED_DICE = (1, 3)


def stat_sources(entity: Entity, stat: str) -> list[Source]:
    """An attribute or speed: the entity's own, status effects and hunger."""
    sources: list[Source] = [("Base", getattr(entity, stat))]
    if entity.status_comp.effects:
        sources += effects.stat_sources(entity, stat)
    penalty = hunger_stat_penalty(entity.status_comp.hunger, stat)
    if penalty:
        sources.append(("Hunger", -penalty))
    return sources + extra_sources(entity, stat)


def _fighter(entity: Entity) -> list[Source]:
    return [("Base", entity.base_damage), ("Strength", entity.get_stat('strength') * 0.5), ("Level", entity.level * 0.5)]


# ----------------------------------------------------------------------
# Attacking
# ----------------------------------------------------------------------

def attack_sources(entity: Entity, weapon: Optional[Equipment], offhand: bool = False) -> list[Source]:
    """The melee attack score with ``weapon`` (``None``: unarmed), compared with the target's defense."""
    sources = _fighter(entity)
    if weapon is not None:
        sources.append((weapon, weapon.damage_bonus + weapon.attack_accuracy))
    sources.append((skills.weapon_skill(weapon) or "Skill", skills.weapon_bonuses(entity, weapon)[0]))
    if offhand:
        sources.append(("Off hand", skills.offhand_modifiers(entity)[0]))
    return sources + extra_sources(entity, 'attack')


def damage_sources(entity: Entity, weapon: Optional[Equipment]) -> list[Source]:
    """What a melee blow adds to the weapon's own damage roll."""
    sources = _fighter(entity)
    if weapon is not None:
        sources.append((weapon, weapon.damage_bonus))
    sources.append((skills.weapon_skill(weapon) or "Skill", skills.weapon_bonuses(entity, weapon)[1]))
    return sources + extra_sources(entity, 'damage')


def weapon_dice(weapon: Optional[Equipment]) -> tuple[int, int]:
    """The least and most ``weapon``'s own damage can be."""
    if weapon is None or weapon.damage is None:
        return UNARMED_DICE
    if isinstance(weapon.damage, dict):
        return weapon.damage.get('min', 0), weapon.damage.get('max', 0)
    return weapon.damage, weapon.damage


def blow(roll: float, bonus: float, swing: int, backstab: float = 1.0, share: float = 1.0) -> int:
    """A melee blow's damage before armour."""
    return max(1, int((roll + bonus + swing) * backstab * share))


def melee_damage_range(entity: Entity, weapon: Optional[Equipment], offhand: bool = False) -> tuple[int, int]:
    """The least and most a hit does to an unarmoured, wary target."""
    low, high = weapon_dice(weapon)
    bonus = total(damage_sources(entity, weapon))
    share = skills.offhand_modifiers(entity)[1] if offhand else 1.0
    return blow(low, bonus, -DAMAGE_SWING, share=share), blow(high, bonus, DAMAGE_SWING, share=share)


def ranged_attack_sources(entity: Entity, weapon: Optional[Equipment], fired: bool = True) -> list[Source]:
    """The attack score of a shot (``weapon`` is the launcher) or a throw, before the range counts."""
    sources = _fighter(entity)
    if weapon is not None:
        sources.append((weapon, weapon.damage_bonus + weapon.attack_accuracy))
    sources.append((skills.ARCHERY if fired else skills.THROWN, skills.ranged_bonuses(entity, fired)[0]))
    return sources + extra_sources(entity, 'ranged_attack')


def ranged_damage_sources(entity: Entity, weapon: Optional[Equipment], fired: bool = True) -> list[Source]:
    """What a shot or throw adds to the missile's own damage roll."""
    sources: list[Source] = [("Dexterity", entity.get_stat('dexterity') * 0.5)]
    if weapon is not None:
        sources.append((weapon, weapon.damage_bonus))
    sources.append((skills.ARCHERY if fired else skills.THROWN, skills.ranged_bonuses(entity, fired)[1]))
    return sources + extra_sources(entity, 'ranged_damage')


def shot_dice(ammo: Item, launcher: Equipment) -> dict[str, int]:
    """The damage roll of ``ammo`` shot from ``launcher``."""
    dice = dict(ammo.ammo_damage or {'min': 1, 'max': 2})
    if isinstance(launcher.damage, dict):
        dice['min'] = dice.get('min', 1) + launcher.damage.get('min', 0)
        dice['max'] = dice.get('max', 1) + launcher.damage.get('max', 0)
    return dice


def shot(roll: float, bonus: float) -> int:
    """A shot's or throw's damage before armour."""
    return max(1, int(roll + bonus))


def missile_dice(damage: dict[str, int]) -> tuple[int, int]:
    low = damage.get('min', 1)
    return low, max(low, damage.get('max', 1))


# ----------------------------------------------------------------------
# Defending
# ----------------------------------------------------------------------

def defense_sources(entity: Entity) -> list[Source]:
    """The defense score, which combat rounds to one decimal (``Entity.defense``)."""
    sources: list[Source] = []
    for slot in entity.equipment.values():
        item = slot['item']
        if item and (bonus := item.defense_bonus):
            sources.append((item, bonus))
    sources += [("Base", entity.base_defense), ("Dexterity", entity.get_stat('dexterity') * 0.3),
                ("Constitution", entity.get_stat('constitution') * 0.2), ("Level", entity.level * 0.5),
                (skills.SHIELDS, skills.shield_defense(entity)), (skills.LIGHT_ARMOUR, skills.light_armour_defense(entity)),
                (skills.DODGING, skills.dodge_defense(entity))]
    if entity.status_comp.effects:
        sources += effects.stat_sources(entity, 'defense')
    return sources + extra_sources(entity, 'defense')


def armor_sources(entity: Entity) -> list[Source]:
    """Damage taken off every hit."""
    sources: list[Source] = []
    for slot in entity.equipment.values():
        item = slot['item']
        if item and item.ac:
            sources.append((item, item.ac))
    sources.append((skills.HEAVY_ARMOUR, skills.heavy_armour_absorption(entity)))
    return sources + extra_sources(entity, 'armor')


def resistance_sources(entity: Entity, damage_type: str) -> list[Source]:
    """The fraction of ``damage_type`` damage that does nothing (1 is immune, below 0 hurts more)."""
    natural = entity.abilities.resistances.get(damage_type, 0.0)
    sources: list[Source] = [("Natural", natural)] if natural else []
    return sources + extra_sources(entity, RESIST + damage_type)


def damage_types(entity: Entity) -> list[str]:
    """Every kind of damage there is: weapons', the effects' and spells', and what ``entity`` resists itself."""
    from classes.spell_system import SPELLS
    kinds = {'physical', *entity.abilities.resistances}
    kinds.update(kind for effect in effects.EFFECTS.values() for kind in (effect.damage, effect.resist))
    kinds.update(spell.damage_type for spell in SPELLS.values())
    return sorted(kinds - {''})


# ----------------------------------------------------------------------
# Getting around
# ----------------------------------------------------------------------

def dark_sight_sources(entity: Entity) -> list[Source]:
    """How far the player sees into the dark by eye alone (a doorway shows one tile less)."""
    return [("Perception", corridor_sight_radius(entity.get_stat('perception'))), *extra_sources(entity, 'dark_sight')]


def light_sources(entity: Entity) -> list[Source]:
    """Tiles of sight that light spells add."""
    return effects.stat_sources(entity, 'light')


def sight_sources(entity: Entity, open_sight: int = 0) -> list[Source]:
    """How far the player sees outside lit rooms. ``open_sight`` is the least anyone sees on open ground
    (caves, the overworld); a blind player sees one tile."""
    sources = dark_sight_sources(entity)
    in_the_open = open_sight - total(sources)
    if in_the_open > 0:
        sources.append(("Open ground", in_the_open))
    sources += light_sources(entity)
    lost = total(sources) - 1
    if lost > 0 and effects.blocker(entity, 'see') is not None:
        sources.append(("Blind", -lost))
    return sources


def trap_sense_sources(entity: Entity) -> list[Source]:
    """The Perception that finds traps: the stat and the skill."""
    return [("Perception stat", entity.get_stat('perception')), ("Perception skill", skills.perception_bonus(entity)),
            *extra_sources(entity, 'trap_sense')]


def mana_bonus_sources(entity: Entity) -> list[Source]:
    """Mana recovered each turn on top of Willpower's (``spell_system.mana_regen_per_turn``), gear aside."""
    from classes.class_loader import get_class
    player_class = get_class(entity.player_class)
    sources: list[Source] = [(skills.MEDITATION, skills.meditation_mana(entity))]
    if player_class is not None:
        sources.append((player_class.name, player_class.mana_regen_bonus))
    return sources + extra_sources(entity, 'mana')

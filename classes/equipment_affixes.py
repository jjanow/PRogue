"""Data-driven modifications and enchantments shared by equipment and combat."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import TYPE_CHECKING

from classes import effects

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.item import Equipment


@dataclass(frozen=True)
class Affix:
    id: str
    name: str
    kind: str
    slots: frozenset[str]
    effect: str
    power: float
    description: str
    min_depth: int
    weight: float
    value: float
    turns: int

    def fits(self, item: Equipment) -> bool:
        return item.slot in self.slots

    def text(self) -> str:
        return self.description.format(power=f'{self.power:g}', turns=self.turns)


def load_affixes() -> dict[str, Affix]:
    path = Path(__file__).parent.parent / 'data' / 'items' / 'affixes.json'
    with path.open() as file:
        entries = json.load(file)
    affixes: dict[str, Affix] = {}
    for entry in entries:
        affix = Affix(
            entry['id'], entry['name'], entry['kind'], frozenset(entry['slots']), entry['effect'],
            float(entry['power']), entry['description'], int(entry.get('min_depth', 1)),
            float(entry.get('weight', 1)), float(entry['value']), int(entry.get('turns', 0)),
        )
        if (affix.id in affixes or affix.kind not in {'mod', 'enchantment'}
                or affix.effect not in {'damage', 'accuracy', 'defense', 'poison', 'burn', 'freeze',
                                        'arcane', 'health_regen', 'mana_regen'}
                or affix.power <= 0 or affix.value < 0 or not affix.slots or affix.weight < 0
                or (affix.effect in {'poison', 'burn', 'freeze'} and affix.turns <= 0)):
            raise ValueError(f'Invalid equipment affix {affix.id!r}')
        affixes[affix.id] = affix
    return affixes


AFFIXES = load_affixes()


def apply_weapon_affixes(weapon: Equipment, target: Entity, messages: list[str]) -> None:
    """Apply the source weapon's on-hit effects to a surviving target."""
    for affix in weapon.affixes:
        if target.health <= 0:
            break
        if affix.effect == 'poison' and target.resisted('poison', affix.power):
            target.apply_poison(affix.power, affix.turns)
            messages.append(f'{target.name} is poisoned!')
        elif affix.effect == 'burn' and target.resisted('fire', affix.power):
            effects.apply(target, effects.BURN, affix.turns, affix.power)
            messages.append(f'{target.name} catches fire!')
        elif affix.effect == 'freeze':
            damage = target.resisted('cold', affix.power)
            if damage:
                effects.apply(target, effects.CHILL, affix.turns)
                target.health = max(0, target.health - damage)
                messages.append(f'{target.name} freezes for {damage} cold damage!')
        elif affix.effect == 'arcane':
            damage = target.resisted('magic', affix.power)
            if damage:
                target.health = max(0, target.health - damage)
                messages.append(f'{target.name} takes {damage} magic damage.')


def regenerate_from_gear(entity: Entity) -> None:
    """Apply the stacked health and mana recovery of worn equipment once per turn."""
    if entity.health <= 0:
        return
    hp, mana = gear_recovery(entity)
    if hp and entity.health < entity.max_health:
        entity.health = min(entity.max_health, round(entity.health + hp, 4))
    if mana and entity.mana < entity.max_mana:
        entity.mana = min(entity.max_mana, round(entity.mana + mana, 4))


def gear_recovery(entity: Entity) -> tuple[float, float]:
    """The (health, mana) that worn equipment restores each turn."""
    hp = mana = 0.0
    for slot in entity.equipment.values():
        item = slot['item']
        if item is not None:
            hp += item.affix_power('health_regen')
            mana += item.affix_power('mana_regen')
    return hp, mana

from __future__ import annotations

import os
import json
from typing import TYPE_CHECKING, Any, Optional

from classes.ecs import ARCHETYPE_FLAGS, AbilitiesComponent, abilities_from_dict
from classes.item import Item, Equipment
from classes.item_loader import all_items, forge_equipment

if TYPE_CHECKING:
    pass


class MonsterTemplate:
    def __init__(
        self,
        name: str,
        xp: int,
        gold: int,
        items: list[str],
        challenge_rating: float,
        archetype: str,
        unique: bool = False,
        final_boss: bool = False,
        char: str = 'E',
        stat_overrides: dict[str, int] | None = None,
        guaranteed_loot: list[str] | None = None,
        speed: int = 100,
        abilities: AbilitiesComponent | None = None,
        mana: int | None = None,
    ) -> None:
        self.name = name
        self.xp = xp
        self.gold = gold
        self.item_names = items
        self.challenge_rating = challenge_rating
        self.archetype = archetype
        # Uniques never enter the random spawn pool; they are placed deliberately.
        self.unique = unique
        self.final_boss = final_boss
        self.char = char
        # Fixed stats (health, strength, dexterity, constitution, level) replacing the CR formula
        self.stat_overrides: dict[str, int] = stat_overrides if stat_overrides is not None else {}
        # Item names (artifacts) always dropped on death
        self.guaranteed_loot: list[str] = guaranteed_loot if guaranteed_loot is not None else []
        # Energy gained per tick (100 = one action per player turn)
        self.speed = speed
        # Ranged attack, spells, on-hit effects, fleeing, resistances and flags
        self.abilities = abilities if abilities is not None else AbilitiesComponent()
        # A caster's maximum mana; None sizes it by Int and level (``max_mana_for``)
        self.mana = mana
        # Archetype defaults (humanoids open doors and use items, undead open doors).
        self.abilities.flags |= ARCHETYPE_FLAGS.get(archetype, frozenset())

    def create_loot(self, depth: Optional[int] = None) -> list[Item]:
        """The monster's item drops; equipment is generated at the current dungeon depth."""
        loot: list[Item] = []
        for item_name in self.item_names:
            template = next((i for i in all_items if i.name == item_name), None)
            if template:
                if isinstance(template, Equipment):
                    loot_item: Item = forge_equipment(template, depth=depth)
                else:
                    loot_item = Item(
                        template.name,
                        template.effect,
                        duration=getattr(template, 'duration', None),
                        value=getattr(template, 'value', None),
                        weight=template.weight,
                        effect_type=getattr(template, 'effect_type', None),
                        gold_value=template.gold_value,
                        material_type=getattr(template, 'material_type', None),
                    )
            else:
                # Generic placeholder item
                loot_item = Item(item_name, lambda e: None)  # type: ignore[misc]
            loot.append(loot_item)
        return loot


_STAT_OVERRIDE_KEYS = ('health', 'strength', 'dexterity', 'constitution', 'level')
_MONSTERS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'monsters')


def load_monsters(monsters_dir: str = _MONSTERS_DIR) -> list[MonsterTemplate]:
    records: list[tuple[str, dict[str, Any]]] = []
    for fname in sorted(os.listdir(monsters_dir)):  # sorted: the same order on every machine
        if not fname.endswith('.json'):
            continue
        with open(os.path.join(monsters_dir, fname), 'r') as f:
            data = json.load(f)
        records.extend((f"{fname}: {m['name']}", m) for m in data)
    return monsters_from_records(records)


def monster_from_record(m: dict[str, Any], owner: str) -> MonsterTemplate:
    """One template from its JSON record; ``owner`` names it in error messages."""
    return MonsterTemplate(
        m['name'],
        m.get('xp', 0),
        m.get('gold', 0),
        m.get('items', []),
        m.get('challenge_rating', 1),
        m.get('archetype', 'unknown'),
        unique=bool(m.get('unique', False)),
        final_boss=bool(m.get('final_boss', False)),
        char=m.get('char', 'E'),
        stat_overrides={k: int(m[k]) for k in _STAT_OVERRIDE_KEYS if k in m},
        guaranteed_loot=list(m.get('guaranteed_loot', [])),
        speed=int(m.get('speed', 100)),
        abilities=abilities_from_dict(m, owner=owner),
        mana=int(m['mana']) if 'mana' in m else None,
    )


def monsters_from_records(records: list[tuple[str, dict[str, Any]]]) -> list[MonsterTemplate]:
    """Templates from ``(owner, record)`` pairs, in order."""
    return [monster_from_record(m, owner) for owner, m in records]


def install_monsters(records: list[tuple[str, dict[str, Any]]]) -> None:
    """Replace the loaded templates in place, so modules that imported the list see them."""
    all_monsters[:] = monsters_from_records(records)


def find_template(name: str) -> MonsterTemplate | None:
    """The loaded template called ``name`` (``None`` for an unknown name)."""
    return next((m for m in all_monsters if m.name == name), None)


def spawnable_monsters(monsters: list[MonsterTemplate]) -> list[MonsterTemplate]:
    """Templates eligible for random spawning (uniques excluded)."""
    return [m for m in monsters if not m.unique]


def find_final_boss(monsters: list[MonsterTemplate]) -> MonsterTemplate | None:
    return next((m for m in monsters if m.final_boss), None)


all_monsters = load_monsters()

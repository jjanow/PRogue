from __future__ import annotations
from typing import Any, Callable, Optional

from classes import game_config
from classes.equipment_affixes import AFFIXES, Affix


class Item:
    def __init__(
        self,
        name: str,
        effect: Optional[Callable[..., Any]],
        duration: Optional[int] = None,
        value: Optional[float] = None,
        weight: int = 1,
        effect_type: Optional[str] = None,
        gold_value: float = 0,
        material_type: Optional[str] = None,
    ) -> None:
        self.name = name
        self.effect = effect
        self.duration = duration
        self.value = value
        self.weight = weight
        self.effect_type = effect_type
        self.gold_value = gold_value
        self.material_type = material_type
        self.x: Optional[int] = None
        self.y: Optional[int] = None
        self.quantity = 1
        # Track whether the player has seen this item on the ground. Items should
        # only be visible outside the current field of view after they have been
        # discovered once.
        self.seen = False
        # Ammunition: which launcher it fits ("arrow", "bolt", "stone"), its
        # damage, and the stack size it is found in (min, max).
        self.ammo_type: Optional[str] = None
        self.ammo_damage: Optional[dict[str, int]] = None
        self.stack_range: tuple[int, int] = (1, 1)

    @property
    def is_ammo(self) -> bool:
        return self.ammo_type is not None

    def __eq__(self, other: object) -> bool:
        # Plain items of the same name stack; each piece of equipment is its own
        # object (its enchantment and curse can differ from another of the same name).
        if isinstance(other, Equipment) or isinstance(self, Equipment):
            return self is other
        if isinstance(other, Item):
            return self.name == other.name
        return False

    def __hash__(self) -> int:
        return hash(self.name)

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'effect': self.effect.__name__ if self.effect else None,
            'duration': self.duration,
            'value': self.value,
            'weight': self.weight,
            'effect_type': self.effect_type,
            'gold_value': self.gold_value,
            'material_type': self.material_type,
            'x': self.x,
            'y': self.y,
            'quantity': self.quantity,
            'seen': self.seen,
            'ammo_type': self.ammo_type,
            'ammo_damage': self.ammo_damage,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Item:
        from classes.item_loader import (
            DETECT_MAGIC_RADIUS, LIGHT_SIGHT_BONUS, all_misc, create_artifact, create_effect, template_duration,
        )
        artifact = create_artifact(data['name'])
        if isinstance(artifact, Equipment):
            # Old saves held the unique monsters' artifacts as unequippable keepsakes.
            artifact.x, artifact.y = data.get('x'), data.get('y')
            artifact.quantity, artifact.seen = data.get('quantity', 1), data.get('seen', False)
            return artifact
        effect_type = data.get('effect_type')
        value = data.get('value')
        duration = data.get('duration')
        material_type = data.get('material_type')
        if not effect_type:
            # Old monster trophies may now carry a usable effect.
            template = next((item for item in all_misc if item.name == data['name'] and item.effect_type), None)
            if template is not None:
                effect_type, value, duration = template.effect_type, template.value, template.duration
                material_type = template.material_type
        if effect_type:
            if duration is None:
                # Older saves lost the duration of floor, shop and food consumables.
                duration = template_duration(data['name'])
            if value == 1 and effect_type in ('light', 'detect_magic'):
                value = LIGHT_SIGHT_BONUS if effect_type == 'light' else DETECT_MAGIC_RADIUS
            effect = create_effect(effect_type, value, duration)
        else:
            effect = None

        item = cls(
            name=data['name'],
            effect=effect,
            duration=duration,
            value=value,
            weight=data.get('weight', 1),
            effect_type=effect_type,
            gold_value=data.get('gold_value', 0),
            material_type=material_type,
        )
        item.x = data.get('x')
        item.y = data.get('y')
        item.quantity = data.get('quantity', 1)
        item.seen = data.get('seen', False)
        item.ammo_type = data.get('ammo_type')
        item.ammo_damage = data.get('ammo_damage')
        return item


class Equipment(Item):
    def __init__(
        self,
        name: str,
        slot: str,
        body_part: str,
        stat_boost: float,
        damage: dict[str, int] | int | None = None,
        ac: Optional[int] = None,
        accuracy_bonus: float = 0,
        weight: int = 1,
        material_type: Optional[str] = None,
        gold_value: float = 0,
    ) -> None:
        super().__init__(name, None, None, None, weight, None, gold_value)
        self.slot = slot
        self.body_part = body_part
        self.damage: dict[str, int] | int | None = damage
        self.ac: int = ac if ac is not None else 0
        self.stat_boost = stat_boost
        # Enchantment adds to the item's bonus; a cursed item can't be taken off.
        # The player learns them when the item is identified or worn long enough
        # (see classes/identification.py); starting and old-save items are known.
        self.enchantment: int = 0
        self.cursed: bool = False
        self.enchant_known: bool = True
        self.curse_known: bool = True
        self.worn_turns: int = 0

        self.accuracy_bonus = accuracy_bonus
        self.material_type = material_type
        # Missile weapons: the ammo they shoot and their range in tiles.
        self.launches: Optional[str] = None
        self.range: int = 0
        # Weapons: the skill (data/skills.json) that trains with and boosts this weapon.
        self.skill: Optional[str] = None
        self.base_item = name
        self.material_group = 'metal'
        self.affixes: tuple[Affix, ...] = ()

    def __eq__(self, other: object) -> bool:
        return self is other

    def __hash__(self) -> int:
        return id(self)

    @property
    def is_weapon(self) -> bool:
        return self.slot in ('weapon', 'missile weapon')

    def add_affix(self, affix: Affix) -> bool:
        """Attach a compatible effect once. Crafting can use the same checks as loot."""
        if not affix.fits(self) or any(
            (old.kind, old.effect) == (affix.kind, affix.effect) for old in self.affixes
        ):
            return False
        self.affixes += (affix,)
        return True

    def affix_power(self, effect: str) -> float:
        return sum(affix.power for affix in self.affixes if affix.effect == effect)

    @property
    def attack_accuracy(self) -> float:
        return self.accuracy_bonus + self.affix_power('accuracy')

    # Separate bonuses allow items to affect different stats
    @property
    def damage_bonus(self) -> float:
        return self.stat_boost + self.enchantment + self.affix_power('damage') if self.is_weapon else 0

    @property
    def defense_bonus(self) -> float:
        """Defense from a worn piece: its slot's share of the material power (``armour_slot_weights``
        in data/game.json), plus the full enchantment."""
        if self.is_weapon:
            return 0
        weight = game_config.GAME_CONFIG.armour_weight(self.slot)
        return round(self.stat_boost * weight + self.enchantment + self.affix_power('defense'), 1)

    def to_dict(self) -> dict[str, Any]:
        base_dict = super().to_dict()
        base_dict.update({
            'slot': self.slot,
            'body_part': self.body_part,
            'damage': self.damage,
            'ac': self.ac,
            'stat_boost': self.stat_boost,
            'damage_bonus': self.damage_bonus,
            'defense_bonus': self.defense_bonus,
            'accuracy_bonus': self.accuracy_bonus,
            'launches': self.launches,
            'range': self.range,
            'skill': self.skill,
            'base_item': self.base_item,
            'material_group': self.material_group,
            'affixes': [affix.id for affix in self.affixes],
            'enchantment': self.enchantment,
            'cursed': self.cursed,
            'enchant_known': self.enchant_known,
            'curse_known': self.curse_known,
            'worn_turns': self.worn_turns,
        })
        return base_dict

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Equipment:
        equipment = cls(
            name=data['name'],
            slot=data['slot'],
            body_part=data['body_part'],
            stat_boost=data['stat_boost'],
            damage=data.get('damage'),
            ac=data.get('ac'),
            accuracy_bonus=data.get('accuracy_bonus', 0),
            weight=data.get('weight', 1),
            material_type=data.get('material_type'),
            gold_value=data.get('gold_value', 0),
        )
        equipment.x = data.get('x')
        equipment.y = data.get('y')
        equipment.quantity = data.get('quantity', 1)
        equipment.seen = data.get('seen', False)
        equipment.launches = data.get('launches')
        equipment.range = data.get('range', 0)
        prefix = f'{equipment.material_type} '
        equipment.base_item = data.get('base_item', equipment.name.removeprefix(prefix))
        equipment.material_group = data.get('material_group', 'metal')
        for affix_id in data.get('affixes', []):
            if not equipment.add_affix(AFFIXES[affix_id]):
                raise ValueError(f'Invalid affix {affix_id!r} on {equipment.name}')
        # Named magical bases acquired before those bases had effects gain their fixed property.
        from classes.item_loader import all_equipment
        template = next((item for item in all_equipment if item.name == equipment.base_item), None)
        if template is not None:
            for affix in template.affixes:
                equipment.add_affix(affix)
        if 'skill' in data:
            equipment.skill = data['skill']
        elif equipment.is_weapon:
            # Saves from before skills: the skill of the weapon template the name ends with.
            from classes.item_loader import weapon_skill_for
            equipment.skill = weapon_skill_for(equipment.name)
        equipment.enchantment = int(data.get('enchantment', 0))
        equipment.cursed = bool(data.get('cursed', False))
        # Saves from before identification hold only plain +0 items: known.
        equipment.enchant_known = bool(data.get('enchant_known', True))
        equipment.curse_known = bool(data.get('curse_known', True))
        equipment.worn_turns = int(data.get('worn_turns', 0))
        return equipment


GOLD_MATERIAL = 'gold'
# A side dungeon's seal shard: claimed (not carried) on pickup by ``Game._claim_seal_shard``.
SEAL_SHARD_MATERIAL = 'seal'


def make_gold_pile(amount: int) -> Item:
    """A pile of ``amount`` coins for the floor (``material_type`` ``gold``); picking it up adds
    ``value`` to the purse instead of the backpack."""
    return Item(f"{amount} gold pieces", None, value=amount, weight=0, material_type=GOLD_MATERIAL)

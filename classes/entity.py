from __future__ import annotations
import copy
from collections import Counter
from fractions import Fraction
from typing import Any, Optional
from classes.game_config import GAME_CONFIG
from classes.item import Equipment, Item
from classes.identification import ENCHANT_REVEAL_TURNS, Identification, kind_of
from classes.item_loader import (
    all_consumables,
    all_equipment,
    all_materials,
    forge_equipment,
)
from classes.ecs import (
    AbilitiesComponent,
    AIStateComponent,
    BoostEffect,
    EquipmentSlot,
    PositionComponent,
    RenderableComponent,
    HealthComponent,
    EnergyComponent,
    STAT_NAMES,
    StatsComponent,
    CombatStatsComponent,
    InventoryComponent,
    EquipmentComponent,
    ManaComponent,
    CharacterInfoComponent,
    MoneyComponent,
    LootComponent,
    StatusEffectsComponent,
    SkillsComponent,
)
from classes.systems.status_system import STATUS_CONFIG, hunger_stat_penalty, hunger_state
from classes.skill_system import (
    can_dual_wield, dodge_defense, grant_level_points, heavy_armour_absorption, is_one_handed, light_armour_defense,
    shield_defense,
)


# Equipment slots a monster with ``uses_items`` fills with armour it finds.
MONSTER_ARMOUR_SLOTS = frozenset({
    'helmet', 'shield', 'armor', 'cloak', 'girdle', 'gauntlets', 'boots', 'bracers',
})


def _make_equipment_slots() -> dict[str, EquipmentSlot]:
    return {
        'a': {'name': 'weapon', 'item': None},
        'b': {'name': 'missile weapon', 'item': None},
        'c': {'name': 'helmet', 'item': None},
        'd': {'name': 'amulet', 'item': None},
        'e': {'name': 'shield', 'item': None},
        'f': {'name': 'armor', 'item': None},
        'g': {'name': 'cloak', 'item': None},
        'h': {'name': 'girdle', 'item': None},
        'i': {'name': 'gauntlets', 'item': None},
        'j': {'name': 'boots', 'item': None},
        'k': {'name': 'ring (right)', 'item': None},
        'l': {'name': 'ring (left)', 'item': None},
        'm': {'name': 'bracers', 'item': None},
    }


class Entity:
    def __init__(
        self,
        x: int,
        y: int,
        char: str,
        name: str,
        health: float,
        damage: float,
        defense: float,
    ) -> None:
        # --- Components (all data lives here) ---
        self.position = PositionComponent(x, y)
        self.renderable = RenderableComponent(char)
        self.health_comp = HealthComponent(float(health), float(health))
        self.energy_comp = EnergyComponent()
        self.stats = StatsComponent()
        self.combat_stats = CombatStatsComponent(float(damage), float(defense))
        self.inventory_comp = InventoryComponent()
        self.equipment_comp = EquipmentComponent(slots=_make_equipment_slots())
        self.mana_comp = ManaComponent()
        self.char_info = CharacterInfoComponent(name=name)
        self.money_comp = MoneyComponent()
        self.loot_comp = LootComponent()
        self.status_comp = StatusEffectsComponent()
        self.ai_state = AIStateComponent()
        self.abilities = AbilitiesComponent()
        self.skills = SkillsComponent()
        # What this entity knows about item kinds (the player only; None for monsters).
        self.identification: Optional[Identification] = None

    def item_name(self, item: Item) -> str:
        """``item``'s name as this entity knows it (its real name without identification)."""
        if self.identification is None:
            return item.name
        return self.identification.display_name(item)

    def has_flag(self, flag: str) -> bool:
        """True if this entity's abilities carry ``flag`` (e.g. "pack", "invisible")."""
        return flag in self.abilities.flags

    def resisted(self, damage_type: str, amount: float) -> int:
        """``amount`` of ``damage_type`` damage after resistance (0 when immune, at least 1 otherwise)."""
        resist = self.abilities.resistances.get(damage_type, 0.0)
        if resist >= 1.0:
            return 0
        return max(1, int(round(amount * (1.0 - resist))))

    def get_component(self, comp_type: Any) -> Any:
        for v in vars(self).values():
            if isinstance(v, comp_type):
                return v
        return None

    # ------------------------------------------------------------------
    # Property delegates — keep every existing attribute access working
    # ------------------------------------------------------------------

    @property
    def x(self) -> int: return self.position.x
    @x.setter
    def x(self, v: int) -> None: self.position.x = v

    @property
    def y(self) -> int: return self.position.y
    @y.setter
    def y(self, v: int) -> None: self.position.y = v

    @property
    def char(self) -> str: return self.renderable.char
    @char.setter
    def char(self, v: str) -> None: self.renderable.char = v

    @property
    def health(self) -> float: return self.health_comp.health
    @health.setter
    def health(self, v: float) -> None: self.health_comp.health = v

    @property
    def max_health(self) -> float: return self.health_comp.max_health
    @max_health.setter
    def max_health(self, v: float) -> None: self.health_comp.max_health = v

    @property
    def speed(self) -> int: return self.energy_comp.speed
    @speed.setter
    def speed(self, v: int) -> None: self.energy_comp.speed = v

    @property
    def strength(self) -> int: return self.stats.strength
    @strength.setter
    def strength(self, v: int) -> None: self.stats.strength = v

    @property
    def dexterity(self) -> int: return self.stats.dexterity
    @dexterity.setter
    def dexterity(self, v: int) -> None: self.stats.dexterity = v

    @property
    def constitution(self) -> int: return self.stats.constitution
    @constitution.setter
    def constitution(self, v: int) -> None: self.stats.constitution = v

    @property
    def intelligence(self) -> int: return self.stats.intelligence
    @intelligence.setter
    def intelligence(self, v: int) -> None: self.stats.intelligence = v

    @property
    def willpower(self) -> int: return self.stats.willpower
    @willpower.setter
    def willpower(self, v: int) -> None: self.stats.willpower = v

    @property
    def charisma(self) -> int: return self.stats.charisma
    @charisma.setter
    def charisma(self, v: int) -> None: self.stats.charisma = v

    @property
    def appearance(self) -> int: return self.stats.appearance
    @appearance.setter
    def appearance(self, v: int) -> None: self.stats.appearance = v

    @property
    def perception(self) -> int: return self.stats.perception
    @perception.setter
    def perception(self, v: int) -> None: self.stats.perception = v

    @property
    def level(self) -> int: return self.stats.level
    @level.setter
    def level(self, v: int) -> None: self.stats.level = v

    @property
    def xp(self) -> int: return self.stats.xp
    @xp.setter
    def xp(self, v: int) -> None: self.stats.xp = v

    @property
    def xp_to_next_level(self) -> int: return self.stats.xp_to_next_level
    @xp_to_next_level.setter
    def xp_to_next_level(self, v: int) -> None: self.stats.xp_to_next_level = v

    @property
    def base_damage(self) -> float: return self.combat_stats.base_damage
    @base_damage.setter
    def base_damage(self, v: float) -> None: self.combat_stats.base_damage = v

    @property
    def base_defense(self) -> float: return self.combat_stats.base_defense
    @base_defense.setter
    def base_defense(self, v: float) -> None: self.combat_stats.base_defense = v

    @property
    def inventory(self) -> Counter[Any]: return self.inventory_comp.items
    @inventory.setter
    def inventory(self, v: Counter[Any]) -> None: self.inventory_comp.items = v

    @property
    def equipment(self) -> dict[str, Any]: return self.equipment_comp.slots
    @equipment.setter
    def equipment(self, v: dict[str, Any]) -> None: self.equipment_comp.slots = v

    @property
    def mana(self) -> float: return self.mana_comp.mana
    @mana.setter
    def mana(self, v: float) -> None: self.mana_comp.mana = v

    @property
    def max_mana(self) -> float: return self.mana_comp.max_mana
    @max_mana.setter
    def max_mana(self, v: float) -> None: self.mana_comp.max_mana = v

    @property
    def known_spells(self) -> list[str]: return self.mana_comp.known_spells
    @known_spells.setter
    def known_spells(self, v: list[str]) -> None: self.mana_comp.known_spells = v

    @property
    def psi(self) -> float: return self.mana_comp.psi
    @psi.setter
    def psi(self, v: float) -> None: self.mana_comp.psi = v

    @property
    def max_psi(self) -> float: return self.mana_comp.max_psi
    @max_psi.setter
    def max_psi(self, v: float) -> None: self.mana_comp.max_psi = v

    @property
    def name(self) -> str: return self.char_info.name
    @name.setter
    def name(self, v: str) -> None: self.char_info.name = v

    @property
    def race(self) -> str: return self.char_info.race
    @race.setter
    def race(self, v: str) -> None: self.char_info.race = v

    @property
    def player_class(self) -> str: return self.char_info.player_class
    @player_class.setter
    def player_class(self, v: str) -> None: self.char_info.player_class = v

    @property
    def gender(self) -> str: return self.char_info.gender
    @gender.setter
    def gender(self, v: str) -> None: self.char_info.gender = v

    @property
    def sex(self) -> str: return self.char_info.sex
    @sex.setter
    def sex(self, v: str) -> None: self.char_info.sex = v

    @property
    def deity(self) -> str: return self.char_info.deity
    @deity.setter
    def deity(self, v: str) -> None: self.char_info.deity = v

    @property
    def birth(self) -> str: return self.char_info.birth
    @birth.setter
    def birth(self, v: str) -> None: self.char_info.birth = v

    @property
    def month(self) -> str: return self.char_info.month
    @month.setter
    def month(self, v: str) -> None: self.char_info.month = v

    @property
    def day(self) -> str: return self.char_info.day
    @day.setter
    def day(self, v: str) -> None: self.char_info.day = v

    @property
    def age(self) -> int: return self.char_info.age
    @age.setter
    def age(self, v: int) -> None: self.char_info.age = v

    @property
    def money(self) -> int: return self.money_comp.money
    @money.setter
    def money(self, v: int) -> None: self.money_comp.money = v

    @property
    def xp_reward(self) -> int: return self.loot_comp.xp_reward
    @xp_reward.setter
    def xp_reward(self, v: int) -> None: self.loot_comp.xp_reward = v

    @property
    def gold_reward(self) -> int: return self.loot_comp.gold_reward
    @gold_reward.setter
    def gold_reward(self, v: int) -> None: self.loot_comp.gold_reward = v

    @property
    def loot(self) -> list[Any]: return self.loot_comp.loot
    @loot.setter
    def loot(self, v: list[Any]) -> None: self.loot_comp.loot = v

    @property
    def guaranteed_loot(self) -> list[str]: return self.loot_comp.guaranteed_loot
    @guaranteed_loot.setter
    def guaranteed_loot(self, v: list[str]) -> None: self.loot_comp.guaranteed_loot = v

    @property
    def temporary_boosts(self) -> dict[str, BoostEffect]: return self.status_comp.boosts
    @temporary_boosts.setter
    def temporary_boosts(self, v: dict[str, BoostEffect]) -> None: self.status_comp.boosts = v

    @property
    def poisoned(self) -> bool: return self.status_comp.poisoned
    @poisoned.setter
    def poisoned(self, v: bool) -> None:
        if v:
            if not self.status_comp.poisoned:
                self.apply_poison(STATUS_CONFIG.poison_default_damage, STATUS_CONFIG.poison_default_duration)
        else:
            self.cure_poison()

    @property
    def hunger(self) -> int: return self.status_comp.hunger
    @hunger.setter
    def hunger(self, v: int) -> None: self.status_comp.hunger = v

    @property
    def hunger_state_name(self) -> str: return hunger_state(self.status_comp.hunger).name

    # ------------------------------------------------------------------
    # Computed combat properties
    # ------------------------------------------------------------------

    @property
    def melee_weapon(self) -> Optional[Equipment]:
        """The wielded melee weapon: the ``weapon`` slot's item, never a launcher (``None`` = unarmed)."""
        for slot in self.equipment.values():
            if slot['name'] == 'weapon':
                item = slot['item']
                if item is not None and item.launches is None:
                    return item
        return None

    @property
    def worn_shield(self) -> Optional[Equipment]:
        """The shield in the shield slot (``None`` when empty or holding an off-hand weapon)."""
        for slot in self.equipment.values():
            if slot['name'] == 'shield':
                item = slot['item']
                if item is not None and item.slot == 'shield':
                    return item
        return None

    @property
    def offhand_weapon(self) -> Optional[Equipment]:
        """A melee weapon wielded in the shield slot (Dual Wielding), or ``None``."""
        for slot in self.equipment.values():
            if slot['name'] == 'shield':
                item = slot['item']
                if item is not None and item.slot == 'weapon' and item.launches is None:
                    return item
        return None

    @property
    def base_attack(self) -> float:
        """Attack score without any weapon: base damage plus strength and level bonuses."""
        return self.base_damage + self.get_stat('strength') * 0.5 + self.level * 0.5

    @property
    def damage(self) -> float:
        """Melee attack score: ``base_attack`` plus the melee weapon's bonus (a launcher adds nothing)."""
        weapon = self.melee_weapon
        weapon_bonus = weapon.damage_bonus if weapon else 0
        return round(self.base_attack + weapon_bonus, 1)

    @property
    def defense(self) -> float:
        """Total defense score including stat and level bonuses."""
        armor_bonus: float = sum(
            slot['item'].defense_bonus
            for slot in self.equipment.values()
            if slot['item']
        )
        dexterity_bonus = self.get_stat('dexterity') * 0.3
        constitution_bonus = self.get_stat('constitution') * 0.2
        level_bonus = self.level * 0.5
        total_defense = (
            self.base_defense
            + armor_bonus
            + dexterity_bonus
            + constitution_bonus
            + level_bonus
            + shield_defense(self)
            + light_armour_defense(self)
            + dodge_defense(self)
            + self.ward_defense
        )
        return round(total_defense, 1)

    @property
    def ward_defense(self) -> float:
        """Defense from a ward spell (a temporary ``defense`` boost), 0 without one."""
        ward = self.status_comp.boosts.get('defense')
        return float(ward['value']) if ward else 0.0

    @property
    def armor(self) -> int:
        """Total damage absorption from equipped armor (AC)."""
        return sum(
            (getattr(slot['item'], 'ac', 0) or 0)
            for slot in self.equipment.values()
            if slot['item']
        ) + heavy_armour_absorption(self)

    # ------------------------------------------------------------------
    # Combat breakdown helpers
    # ------------------------------------------------------------------

    def damage_breakdown(self) -> list[tuple[str, float]]:
        components: list[tuple[str, float]] = [("Base damage", self.base_damage)]
        weapon = self.melee_weapon
        if weapon:
            if weapon.damage is not None:
                if isinstance(weapon.damage, dict):
                    w_min: int = weapon.damage.get("min", 0)
                    w_max: int = weapon.damage.get("max", 0)
                    avg: float = (w_min + w_max) / 2
                else:
                    avg = float(weapon.damage)
                components.append((f"{self.item_name(weapon)} base", avg))
            if weapon.damage_bonus:
                components.append((f"{self.item_name(weapon)} bonus", weapon.damage_bonus))
        strength = self.get_stat("strength")
        components.append((f"Strength {strength}", strength * 0.5))
        components.append((f"Level {self.level}", self.level * 0.5))
        return components

    def defense_breakdown(self) -> list[tuple[str, float]]:
        components: list[tuple[str, float]] = [("Base defense", self.base_defense)]
        for slot in self.equipment.values():
            item: Optional[Equipment] = slot.get("item")
            if item:
                if item.defense_bonus:
                    components.append((self.item_name(item), item.defense_bonus))
                if getattr(item, 'ac', 0):
                    components.append((f"{self.item_name(item)} AC", item.ac))
        dexterity = self.get_stat("dexterity")
        constitution = self.get_stat("constitution")
        components.append((f"Dexterity {dexterity}", dexterity * 0.3))
        components.append((f"Constitution {constitution}", constitution * 0.2))
        components.append((f"Level {self.level}", self.level * 0.5))
        shields = shield_defense(self)
        if shields:
            components.append(("Shields skill", shields))
        for label, amount in (("Light Armour skill", light_armour_defense(self)), ("Dodging skill", dodge_defense(self)),
                              ("Heavy Armour skill AC", heavy_armour_absorption(self))):
            if amount:
                components.append((label, amount))
        if self.ward_defense:
            components.append(("Ward", self.ward_defense))
        return components

    # ------------------------------------------------------------------
    # Inventory / equipment management
    # ------------------------------------------------------------------

    def equip(self, item: Equipment, slot_key: str) -> str:
        slot = self.equipment[slot_key]
        offhand = slot['name'] == 'shield' and can_dual_wield(self) and is_one_handed(item)
        ring = item.slot == 'ring' and slot['name'].startswith('ring')
        if item.slot == slot['name'] or offhand or ring:
            old_item: Optional[Equipment] = slot['item']
            if old_item is not None and old_item.cursed:
                return self._stuck_message(old_item)
            slot['item'] = item
            if old_item:
                self.add_item(old_item)
            if item in self.inventory:
                self.remove_item(item)
            return self._put_on(item, f"Equipped {{name}} in {slot['name']} slot")
        return f"Cannot equip {self.item_name(item)} in {slot['name']} slot"

    def _stuck_message(self, item: Equipment) -> str:
        item.curse_known = True
        return f"Your {self.item_name(item)} is welded to you. You can't remove it."

    def _put_on(self, item: Equipment, template: str) -> str:
        """Learn what wearing ``item`` reveals; ``template`` gets the item's name as ``{name}``."""
        if self.identification is not None and kind_of(item) is not None:
            # Rings and amulets make their power felt at once.
            self.identification.identify(item)
        message = template.format(name=self.item_name(item))
        if item.cursed and not item.curse_known:
            item.curse_known = True
            message += " It welds itself to you: it is cursed!"
        return message

    def tick_worn_equipment(self) -> list[str]:
        """One turn of wearing: equipment worn ``ENCHANT_REVEAL_TURNS`` turns shows its enchantment."""
        messages: list[str] = []
        for slot in self.equipment.values():
            item: Optional[Equipment] = slot['item']
            if item is None or (item.enchant_known and item.curse_known):
                continue
            item.worn_turns += 1
            if item.worn_turns >= ENCHANT_REVEAL_TURNS:
                item.enchant_known = True
                item.curse_known = True
                messages.append(f"You are now familiar with your {self.item_name(item)}.")
        return messages

    def use_item(self, item: Item) -> str:
        if item in self.inventory:
            if isinstance(item, Equipment):
                for slot_key, slot in self.equipment.items():
                    if slot['name'] == item.slot:
                        return self.equip(item, slot_key)
                return f"No suitable slot found for {item.name}"
            else:
                if item.effect is None:
                    return f"Cannot use {self.item_name(item)}: no effect."
                effect_result: str = item.effect(self)
                self.remove_item(item)
                if self.identification is not None:
                    self.identification.identify(item)
                return effect_result
        return f"You don't have {self.item_name(item)}"

    def add_item(self, item: Item, count: int = 1) -> None:
        existing_item = next((i for i in self.inventory if i == item), None)
        if existing_item:
            self.inventory[existing_item] += count
        else:
            self.inventory[item] = count

    def remove_item(self, item: Item) -> bool:
        existing_item = next((i for i in self.inventory if i == item), None)
        if existing_item and self.inventory[existing_item] > 0:
            self.inventory[existing_item] -= 1
            if self.inventory[existing_item] == 0:
                del self.inventory[existing_item]
            return True
        return False

    def get_inventory_items(self) -> list[tuple[Item, int]]:
        return list(self.inventory.items())

    # ------------------------------------------------------------------
    # Monster item use (``uses_items`` flag; see AISystem)
    # ------------------------------------------------------------------

    def _worn_in(self, slot_name: str) -> Optional[Equipment]:
        for slot in self.equipment.values():
            if slot['name'] == slot_name:
                return slot['item']
        return None

    def monster_wants(self, item: Item) -> bool:
        """True if a monster would pick ``item`` up: a healing potion, or armour that beats
        what it wears in that slot."""
        if isinstance(item, Equipment):
            if item.slot not in MONSTER_ARMOUR_SLOTS:
                return False
            worn = self._worn_in(item.slot)
            return item.defense_bonus > (worn.defense_bonus if worn is not None else 0)
        return item.effect_type == 'heal' and item.material_type == 'potion' and item.effect is not None

    def monster_take(self, item: Item) -> Optional[Equipment]:
        """A monster takes ``item``: armour goes on (the old piece into its pack, curses
        ignored), anything else into its pack. Returns the armour it took off, if any."""
        if isinstance(item, Equipment) and item.slot in MONSTER_ARMOUR_SLOTS:
            for slot in self.equipment.values():
                if slot['name'] == item.slot:
                    old = slot['item']
                    slot['item'] = item
                    if old is not None:
                        self.add_item(old)
                    return old
        self.add_item(item)
        return None

    def healing_potion(self) -> Optional[Item]:
        """A healing potion in this monster's pack, the strongest first."""
        potions = [
            i for i in self.inventory
            if i.effect_type == 'heal' and i.material_type == 'potion' and i.effect is not None
        ]
        return max(potions, key=lambda i: i.value or 0, default=None)

    def carried_items(self) -> list[Item]:
        """Everything this entity holds, worn and in its pack (one entry per item), emptied out:
        what a monster drops on death."""
        dropped: list[Item] = []
        for slot in self.equipment.values():
            if slot['item'] is not None:
                dropped.append(slot['item'])
                slot['item'] = None
        for item, count in list(self.inventory.items()):
            dropped.append(item)
            dropped.extend(copy.copy(item) for _ in range(count - 1))
        self.inventory = Counter()
        return dropped

    def _slots_for(self, item: Equipment) -> list[EquipmentSlot]:
        """Equipment slots that ``item`` fits, empty ones first (a "ring" fits either hand)."""
        fits = [
            slot for slot in self.equipment.values()
            if slot['name'] == item.slot or (item.slot == 'ring' and slot['name'].startswith('ring'))
        ]
        if self._offhand_allowed(item):
            fits += [slot for slot in self.equipment.values() if slot['name'] == 'shield']
        return sorted(fits, key=lambda slot: slot['item'] is not None)

    def _offhand_allowed(self, item: Equipment) -> bool:
        """With Dual Wielding, a one-handed weapon may go in an empty shield slot while a
        one-handed weapon is wielded (it never displaces a worn shield)."""
        if not (can_dual_wield(self) and is_one_handed(item)):
            return False
        main = self.melee_weapon
        if main is None or not is_one_handed(main):
            return False
        return any(slot['name'] == 'shield' and slot['item'] is None for slot in self.equipment.values())

    def equip_item(self, item: Equipment) -> str:
        slots = self._slots_for(item)
        if not slots:
            return f"No suitable slot found for {self.item_name(item)}."
        free = [slot for slot in slots if slot['item'] is None or not slot['item'].cursed]
        if not free:
            stuck: Equipment = slots[0]['item']  # type: ignore[assignment]
            return self._stuck_message(stuck)
        slot = free[0]
        if slot['item']:
            self.add_item(slot['item'])
        slot['item'] = item
        self.remove_item(item)
        return self._put_on(item, f"Equipped {{name}} in {slot['name']} slot.")

    def unequip_item(self, slot_key: str) -> str:
        slot = self.equipment.get(slot_key)
        if slot and slot['item'] and slot['item'].cursed:
            return self._stuck_message(slot['item'])
        if slot and slot['item']:
            self.add_item(slot['item'])
            slot['item'] = None
            return f"Unequipped item from {slot['name']} slot."
        return "No item to unequip in this slot."

    def get_equipped_items(self) -> dict[str, Equipment]:
        return {key: slot['item'] for key, slot in self.equipment.items() if slot['item']}

    # ------------------------------------------------------------------
    # Progression
    # ------------------------------------------------------------------

    def gain_xp(self, amount: int, *, source_level: int | None = None) -> int:
        """Award XP and return whole points credited, scaling monster XP by relative level."""
        if source_level is not None:
            total = self.stats.xp_remainder + Fraction(amount * source_level, self.level)
            amount = int(total)
            self.stats.xp_remainder = total - amount
        self.xp += amount
        while self.xp >= self.xp_to_next_level:
            self.level_up()
        return amount

    def level_up(self) -> None:
        grant_level_points(self)
        self.level += 1
        self.xp -= self.xp_to_next_level
        self.xp_to_next_level = GAME_CONFIG.xp.needed(self.level)
        rules = GAME_CONFIG.level_up
        hp_gain = rules.base_hp + self.constitution // rules.constitution_per_hp
        self.max_health += hp_gain
        if self.health > 0:
            self.health = min(self.max_health, self.health + hp_gain)
        if rules.speed_interval and self.level % rules.speed_interval == 0:
            self.speed += 1
        if self.skills.learns:
            self.stats.pending_stat_levels += 1
        self._update_level_mana()

    def choose_level_stat(self, stat: str) -> bool:
        """Raise a stat by one, allowing two different stats for each pending level."""
        if self.stats.pending_stat_levels == 0 or stat not in STAT_NAMES or stat == self.stats.first_stat_pick:
            return False
        setattr(self, stat, getattr(self, stat) + 1)
        if self.stats.first_stat_pick is None:
            self.stats.first_stat_pick = stat
        else:
            self.stats.pending_stat_levels -= 1
            self.stats.first_stat_pick = None
        if stat == 'intelligence':
            self._update_level_mana()
        return True

    def _update_level_mana(self) -> None:
        """Apply increased mana capacity while carrying the character's existing mana deficit."""
        from classes.spell_system import max_mana_for
        new_max = max(self.max_mana, max_mana_for(self.intelligence, self.level))
        self.mana += new_max - self.max_mana
        self.max_mana = new_max

    # ------------------------------------------------------------------
    # Health / mana / status
    # ------------------------------------------------------------------

    def heal(self, amount: float) -> str:
        prev_health = self.health
        self.health = min(self.max_health, self.health + amount)
        gained = self.health - prev_health
        if gained > 0:
            return f"You healed for {gained} HP."
        return "You're already at full health."

    def take_damage(self, amount: float) -> str:
        self.health = max(0, self.health - amount)
        return f"You take {amount} damage."

    def restore_mana(self, amount: float) -> str:
        prev_mana = self.mana
        self.mana = min(self.max_mana, self.mana + amount)
        gained = self.mana - prev_mana
        if gained > 0:
            return f"You restored {gained} mana."
        return "Your mana is already full."

    def apply_item_effect(self, item: Item) -> None:
        if item.effect == 'heal':
            self.heal(item.value or 0)
        elif item.effect == 'restore_mana':
            self.restore_mana(item.value or 0)
        elif item.effect == 'boost_strength':
            self.apply_temporary_boost('strength', item.value or 0, item.duration or 0)
        elif item.effect == 'boost_dexterity':
            self.apply_temporary_boost('dexterity', item.value or 0, item.duration or 0)

    def apply_temporary_boost(self, stat: str, value: Any, duration: Any) -> str:
        self.status_comp.boosts[stat] = {'value': value, 'duration': duration}
        return f"Your {stat.capitalize()} increases by {value} for {duration} turns."

    def update_temporary_boosts(self, elapsed: int = 1) -> list[str]:
        messages: list[str] = []
        for stat, boost in list(self.status_comp.boosts.items()):
            boost['duration'] -= elapsed
            if boost['duration'] <= 0:
                del self.status_comp.boosts[stat]
                messages.append(f"Your {stat.capitalize()} boost wears off.")
        return messages

    def get_stat(self, stat: str) -> float:
        base_value: float = getattr(self, stat)
        if stat == 'dexterity' and self.status_comp.freeze_turns:
            base_value -= 4
        boosts = self.status_comp.boosts
        if stat in boosts:
            base_value += boosts[stat]['value']
        return base_value - hunger_stat_penalty(self.status_comp.hunger, stat)

    def apply_poison(self, damage: float, duration: int) -> str:
        """Poison for ``duration`` turns at ``damage`` HP per turn; stronger/longer values win when stacking."""
        if self.resisted('poison', damage) == 0:
            return "You resist the poison."
        status = self.status_comp
        status.poisoned = True
        status.poison_damage = max(status.poison_damage, float(damage))
        status.poison_turns = max(status.poison_turns, int(duration))
        return "You have been poisoned!"

    def cure_poison(self) -> str:
        status = self.status_comp
        if status.poisoned:
            status.poisoned = False
            status.poison_turns = 0
            status.poison_damage = 0.0
            return "You feel the poison leave your body."
        return "You are not poisoned."

    def satiate(self, amount: float) -> str:
        self.status_comp.hunger = max(0, self.status_comp.hunger - int(amount))
        return f"You feel less hungry. (-{amount} hunger)"

    def identify_item(self, item: Optional[Item] = None) -> str:
        """Fully identify ``item`` (kind, enchantment, curse) for this entity."""
        if item is None:
            return "You have nothing in mind to identify."
        if self.identification is None:
            return f"You learn nothing about the {item.name}."
        before = self.item_name(item)
        if not self.identification.identify_fully(item):
            return f"You already know all about the {before}."
        return f"The {before} is {self.item_name(item)}."

    def remove_curse(self) -> str:
        """Lift the curse from every item this entity is wearing."""
        lifted = False
        for slot in self.equipment.values():
            item: Optional[Equipment] = slot['item']
            if item is not None and item.cursed:
                item.cursed = False
                item.curse_known = True
                lifted = True
        if lifted:
            return "You feel as if someone is helping you."
        return "You feel as if you need some help."

    # ------------------------------------------------------------------
    # Player initialisation
    # ------------------------------------------------------------------

    def initialize_player(self, seed: Optional[int] = None) -> None:
        """Starting kit, and a new appearance table (shuffled by ``seed``, random when omitted)."""
        self.identification = Identification.generate(seed)
        # The player gains skill practice and skill points (monsters never do).
        self.skills.learns = True
        health_potion = next((item for item in all_consumables if item.name == "Health Potion"), None)
        if health_potion:
            self.add_item(health_potion)
            self.add_item(health_potion)

        for food_name, count in STATUS_CONFIG.starting_food.items():
            food = next((item for item in all_consumables if item.name == food_name), None)
            if food:
                for _ in range(count):
                    self.add_item(food)

        dagger_base: Optional[Equipment] = next((item for item in all_equipment if item.name == "Dagger"), None)
        robe_base: Optional[Equipment] = next((item for item in all_equipment if item.name == "Robe"), None)
        starter_mat = next((m for m in all_materials if m.power == 1), all_materials[0])

        if dagger_base:
            self.equip(forge_equipment(dagger_base, starter_mat, enchant=False), 'a')

        if robe_base:
            self.equip(forge_equipment(robe_base, starter_mat, enchant=False), 'f')

        # The starting kit is familiar: its kinds are known from the start.
        for item in list(self.inventory):
            self.identification.identify(item)

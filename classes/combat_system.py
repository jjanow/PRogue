from __future__ import annotations

from classes import rng as random
import math
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from classes.entity import Entity

from classes.item import Equipment, Item
from classes.equipment_affixes import apply_weapon_affixes


class CombatSystem:
    @staticmethod
    def combat(attacker: Entity, defender: Entity, messages: list[str], offhand: bool = False) -> bool:
        """One melee attack; ``offhand`` swings the off-hand weapon (Dual Wielding) instead.

        Skills (all neutral at 0): the weapon's skill adds accuracy and damage, Backstab
        multiplies damage on an unaware defender, the off-hand attack has its own accuracy
        penalty and damage share. A learning attacker practises the weapon's skill (and
        Backstab, Dual Wielding) on a hit; a learning defender with a shield practises Shields when the attack misses.
        """
        from classes import perks, skill_system as skills
        # A launcher is no club: without a melee weapon the attacker fights unarmed.
        weapon: Optional[Equipment] = attacker.offhand_weapon if offhand else attacker.melee_weapon
        accuracy_bonus: float = weapon.attack_accuracy if weapon else 0
        skill_accuracy, skill_damage = skills.weapon_bonuses(attacker, weapon)
        offhand_accuracy, offhand_share = skills.offhand_modifiers(attacker) if offhand else (0.0, 1.0)

        # Determine base weapon damage
        if weapon and weapon.damage is not None:
            if isinstance(weapon.damage, dict):
                damage_dict: dict[str, int] = weapon.damage  # pyright: ignore[reportUnknownMemberType,reportUnknownVariableType]
                w_min = damage_dict.get('min', 0)
                w_max = damage_dict.get('max', 0)
                weapon_damage: float = random.randint(w_min, w_max)
            else:
                weapon_damage = weapon.damage
        else:
            weapon_damage = random.randint(1, 3)

        # Strength and other bonuses directly affect raw damage
        raw_damage: float = (
            weapon_damage
            + attacker.base_damage
            + (weapon.damage_bonus if weapon else 0)
            + attacker.get_stat('strength') * 0.5
            + attacker.level * 0.5
            + skill_damage
        )
        raw_damage += random.randint(-2, 2)
        backstab = skills.backstab_multiplier(attacker, defender)
        unaware = skills.is_unaware(defender)
        attack = perks.Moment('melee', skills.weapon_skill(weapon) or '', defender, unaware=unaware)
        raw_damage = max(1, int(perks.modify(attacker, 'damage', raw_damage, attack) * backstab * offhand_share))

        # Calculate attack and defense scores
        weapon_score = attacker.damage if not offhand else round(
            attacker.base_attack + (weapon.damage_bonus if weapon else 0), 1)
        attack_score = perks.modify(
            attacker, 'accuracy', weapon_score + accuracy_bonus + skill_accuracy + offhand_accuracy, attack)
        against = perks.Moment('melee', target=attacker)
        defense_score = perks.modify(defender, 'defense', defender.defense, against)

        # Logistic function converts score difference into win probability
        diff = attack_score - defense_score
        hit_chance = 1 / (1 + math.exp(-diff / 5))

        if random.random() < hit_chance:
            absorbed = perks.armor_against(attacker, defender, attack)
            damage = defender.resisted('physical', max(1, int(raw_damage) - absorbed))
            damage = perks.damage_taken(defender, damage, against)
            defender.health -= damage
            msg = f"{attacker.name} hits {defender.name} for {damage} damage"
            if offhand:
                msg = f"{attacker.name} hits {defender.name} with the off hand for {damage} damage"
            if absorbed:
                msg += f" ({absorbed} absorbed)"
            if backstab > 1.0:
                msg += " (sneak attack)"
            messages.append(msg + ".")
            messages.extend(skills.practice(attacker, skills.weapon_skill(weapon), 'weapon_hit'))
            attack.killed = defender.health <= 0
            perks.emit(attacker, 'hit', attack)
            perks.emit(defender, 'struck', against)
            if skills.is_unaware(defender):
                messages.extend(skills.practice(attacker, skills.BACKSTAB, 'backstab_hit'))
            if offhand:
                messages.extend(skills.practice(attacker, skills.DUAL_WIELDING, 'offhand_hit'))

            if weapon is not None:
                apply_weapon_affixes(weapon, defender, messages)
            if defender.health <= 0:
                messages.append(f"{defender.name} is defeated!")
                return True  # Enemy defeated
        else:
            messages.append(f"{attacker.name} misses {defender.name}.")
            perks.emit(defender, 'evaded', against)
            if defender.worn_shield is not None:
                # Only a blocked (missed) attack trains Shields.
                messages.extend(skills.practice(defender, skills.SHIELDS, 'shield_block'))

        return False  # Enemy not defeated

    @staticmethod
    def ranged_attack(
        attacker: Entity,
        defender: Entity,
        damage: dict[str, int],
        distance: int,
        messages: list[str],
        projectile: str,
        accuracy_bonus: float = 0,
        damage_bonus: float = 0,
        skill_damage: float = 0,
        weapon: Equipment | None = None,
        skill: str = '',
    ) -> tuple[bool, bool]:
        """Shoot or throw ``projectile`` at ``defender`` from ``distance`` tiles away.

        Returns ``(hit, defeated)``. The hit chance is the melee chance scaled by
        ``range_factor``; the attack score is ``base_attack`` plus the launcher's
        bonuses (a wielded melee weapon does not count). Damage is the missile's
        roll plus half dexterity (plus ``skill_damage``, which does not count toward the hit).
        ``skill`` is the skill the shot or throw uses, for perks.
        """
        from classes import perks
        from classes.ranged import RANGE_FALLOFF_PER_TILE, range_factor
        from classes.skill_system import is_unaware
        attack = perks.Moment('ranged', skill, defender, distance, is_unaware(defender))
        against = perks.Moment('ranged', target=attacker, distance=distance)
        diff = (perks.modify(attacker, 'accuracy', attacker.base_attack + damage_bonus + accuracy_bonus, attack)
                - perks.modify(defender, 'defense', defender.defense, against))
        falloff = perks.modify(attacker, 'falloff', RANGE_FALLOFF_PER_TILE, attack)
        hit_chance = range_factor(distance, falloff) / (1 + math.exp(-diff / 5))
        if random.random() >= hit_chance:
            perks.emit(defender, 'evaded', against)
            messages.append(f"The {projectile} misses {defender.name}.")
            return False, False
        raw = (
            random.randint(damage.get('min', 1), max(damage.get('min', 1), damage.get('max', 1)))
            + damage_bonus
            + skill_damage
            + attacker.get_stat('dexterity') * 0.5
        )
        raw = perks.modify(attacker, 'damage', raw, attack)
        dealt = defender.resisted('physical', max(1, int(raw) - perks.armor_against(attacker, defender, attack)))
        dealt = perks.damage_taken(defender, dealt, against)
        defender.health -= dealt
        attack.killed = defender.health <= 0
        perks.emit(attacker, 'hit', attack)
        perks.emit(defender, 'struck', against)
        messages.append(f"The {projectile} hits {defender.name} for {dealt} damage.")
        if weapon is not None:
            apply_weapon_affixes(weapon, defender, messages)
        if defender.health <= 0:
            messages.append(f"{defender.name} is defeated!")
            return True, True
        return True, False

    def create_random_item(self, depth: Optional[int] = None) -> Item | Equipment:
        """A fresh random consumable or piece of equipment (never the shared template itself);
        equipment gets a material for ``depth`` (``material_for_depth``)."""
        import copy
        from classes.item_loader import all_equipment, consumables_for_depth, forge_equipment
        # Exclude misc items from random drops - they should only drop from monsters
        ground_loot_pool: list[Item | Equipment] = consumables_for_depth(depth) + all_equipment
        template = random.choice(ground_loot_pool)
        if isinstance(template, Equipment):
            return forge_equipment(template, depth=depth)
        return copy.copy(template)

    def player_attack_enemy(
        self, player: Entity, enemy: Entity, messages: list[str], depth: Optional[int] = None
    ) -> list[Item | Equipment]:
        """Handle rewards when the player defeats an enemy."""
        messages.append(f"You defeated {enemy.name}!")

        previous_level = player.level
        xp = player.gain_xp(enemy.xp_reward, source_level=enemy.level)
        if xp:
            messages.append(f"You gain {xp} XP.")
        if player.level > previous_level:
            messages.append(f"You reach level {player.level}!")

        gold: int = getattr(enemy, 'gold_reward', 0)
        if gold:
            player.money += gold
            messages.append(f"You collect {gold} gold.")

        drops: list[Item | Equipment] = []
        loot: list[Item | Equipment] = getattr(enemy, 'loot', [])
        for item in loot:
            if random.random() < 0.05:
                item.x, item.y = enemy.x, enemy.y
                drops.append(item)

        # Guaranteed drops (e.g. a unique boss's artifact) always fall
        from classes.item_loader import create_artifact
        for name in enemy.guaranteed_loot:
            artifact = create_artifact(name)
            if artifact is not None:
                artifact.x, artifact.y = enemy.x, enemy.y
                drops.append(artifact)

        # Fallback random drop if no predefined loot
        if not drops and random.random() < 0.05:
            loot_item = self.create_random_item(depth)
            loot_item.x, loot_item.y = enemy.x, enemy.y
            drops.append(loot_item)

        return drops

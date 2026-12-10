from __future__ import annotations

import random
import math
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from classes.entity import Entity

from classes.item import Equipment, Item


class CombatSystem:
    @staticmethod
    def combat(attacker: Entity, defender: Entity, messages: list[str]) -> bool:
        # A launcher is no club: without a melee weapon the attacker fights unarmed.
        weapon: Optional[Equipment] = attacker.melee_weapon
        accuracy_bonus: float = weapon.accuracy_bonus if weapon else 0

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
        )
        raw_damage += random.randint(-2, 2)
        raw_damage = max(1, int(raw_damage))

        # Calculate attack and defense scores
        attack_score = attacker.damage + accuracy_bonus
        defense_score = defender.defense

        # Logistic function converts score difference into win probability
        diff = attack_score - defense_score
        hit_chance = 1 / (1 + math.exp(-diff / 5))

        if random.random() < hit_chance:
            absorbed = defender.armor
            damage = defender.resisted('physical', max(1, int(raw_damage) - absorbed))
            defender.health -= damage
            msg = f"{attacker.name} hits {defender.name} for {damage} damage"
            if absorbed:
                msg += f" ({absorbed} absorbed)"
            messages.append(msg + ".")

            if defender.health <= 0:
                messages.append(f"{defender.name} is defeated!")
                return True  # Enemy defeated
        else:
            messages.append(f"{attacker.name} misses {defender.name}.")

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
    ) -> tuple[bool, bool]:
        """Shoot or throw ``projectile`` at ``defender`` from ``distance`` tiles away.

        Returns ``(hit, defeated)``. The hit chance is the melee chance scaled by
        ``range_factor``; the attack score is ``base_attack`` plus the launcher's
        bonuses (a wielded melee weapon does not count). Damage is the missile's
        roll plus half dexterity.
        """
        from classes.ranged import range_factor
        diff = attacker.base_attack + damage_bonus + accuracy_bonus - defender.defense
        hit_chance = range_factor(distance) / (1 + math.exp(-diff / 5))
        if random.random() >= hit_chance:
            messages.append(f"The {projectile} misses {defender.name}.")
            return False, False
        raw = (
            random.randint(damage.get('min', 1), max(damage.get('min', 1), damage.get('max', 1)))
            + damage_bonus
            + attacker.get_stat('dexterity') * 0.5
        )
        dealt = defender.resisted('physical', max(1, int(raw) - defender.armor))
        defender.health -= dealt
        messages.append(f"The {projectile} hits {defender.name} for {dealt} damage.")
        if defender.health <= 0:
            messages.append(f"{defender.name} is defeated!")
            return True, True
        return True, False

    def create_random_item(self) -> Item | Equipment:
        """A fresh random consumable or piece of equipment (never the shared template itself)."""
        import copy
        from classes.item_loader import all_consumables, all_equipment, forge_equipment
        # Exclude misc items from random drops - they should only drop from monsters
        ground_loot_pool: list[Item | Equipment] = all_consumables + all_equipment
        template = random.choice(ground_loot_pool)
        if isinstance(template, Equipment):
            return forge_equipment(template)
        return copy.copy(template)

    def player_attack_enemy(self, player: Entity, enemy: Entity, messages: list[str]) -> list[Item | Equipment]:
        """Handle rewards when the player defeats an enemy."""
        messages.append(f"You defeated {enemy.name}!")

        xp: int = getattr(enemy, 'xp_reward', 20 + enemy.level * 5)
        player.gain_xp(xp)
        messages.append(f"You gain {xp} XP.")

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
            loot_item = self.create_random_item()
            loot_item.x, loot_item.y = enemy.x, enemy.y
            drops.append(loot_item)

        return drops

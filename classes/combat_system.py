from __future__ import annotations

from classes import rng as random
import math
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from classes.entity import Entity

from classes.item import Equipment, Item
from classes.bonuses import total
from classes.equipment_affixes import apply_weapon_affixes


class CombatSystem:
    @staticmethod
    def combat(attacker: Entity, defender: Entity, messages: list[str], offhand: bool = False) -> bool:
        """One melee attack; ``offhand`` swings the off-hand weapon (Dual Wielding) instead.

        Skills (all neutral at 0): the weapon's skill adds accuracy and damage, Backstab
        multiplies damage on an unaware defender, the off-hand attack has its own accuracy
        penalty and damage share. A learning attacker practises the weapon's skill (and
        Backstab, Dual Wielding) with every blow, a miss for less; a learning defender practises Shields, body armour and Dodging.
        """
        from classes import character_values as values, perks, skill_system as skills
        # A launcher is no club: without a melee weapon the attacker fights unarmed.
        weapon: Optional[Equipment] = attacker.offhand_weapon if offhand else attacker.melee_weapon
        offhand_share = skills.offhand_modifiers(attacker)[1] if offhand else 1.0

        low, high = values.weapon_dice(weapon)
        # A fixed damage number is not rolled.
        fixed = weapon is not None and isinstance(weapon.damage, int)
        weapon_damage = low if fixed else random.randint(low, high)
        swing = random.randint(-values.DAMAGE_SWING, values.DAMAGE_SWING)
        backstab = skills.backstab_multiplier(attacker, defender)
        unaware = skills.is_unaware(defender)
        attack = perks.Moment('melee', skills.weapon_skill(weapon) or '', defender, unaware=unaware, offhand=offhand)
        facing = perks.Moment('melee', target=attacker)
        blow = values.blow(weapon_damage, total(values.damage_sources(attacker, weapon)), swing, backstab, offhand_share)
        raw_damage = max(1, int(perks.modify(attacker, 'damage', blow, attack)))

        attack_score = perks.modify(attacker, 'accuracy', total(values.attack_sources(attacker, weapon, offhand)), attack)
        defense_score = perks.modify(defender, 'defense', defender.defense, facing)

        # Logistic function converts score difference into win probability
        diff = attack_score - defense_score
        hit_chance = 1 / (1 + math.exp(-diff / 5))

        hit = random.random() < hit_chance
        lessons: list[str] = []
        if attacker.skills.learns:
            against = skills.creature_difficulty(defender)
            lessons += skills.practice(attacker, skills.weapon_skill(weapon), 'weapon_hit', against, defender, hit)
            if unaware and not defender.has_effect(skills.OFF_GUARD):  # an opening made in a fight teaches no sneaking
                lessons += skills.practice(attacker, skills.BACKSTAB, 'backstab_hit', against, defender, hit)
            if offhand:
                lessons += skills.practice(attacker, skills.DUAL_WIELDING, 'offhand_hit', against, defender, hit)
        lessons += skills.practice_defending(defender, attacker, hit)

        if hit:
            absorbed = perks.armor_against(attacker, defender, attack)
            damage = defender.resisted('physical', max(1, raw_damage - absorbed))
            damage = perks.damage_taken(defender, damage, facing)
            defender.health -= damage
            msg = f"{attacker.name} hits {defender.name} for {damage} damage"
            if offhand:
                msg = f"{attacker.name} hits {defender.name} with the off hand for {damage} damage"
            if absorbed:
                msg += f" ({absorbed} absorbed)"
            if backstab > 1.0:
                msg += " (sneak attack)"
            messages.append(msg + ".")
            messages.extend(lessons)
            attack.killed = defender.health <= 0
            perks.emit(attacker, 'hit', attack)
            perks.emit(defender, 'struck', facing)

            if weapon is not None:
                apply_weapon_affixes(weapon, defender, messages)
            if defender.health <= 0:
                messages.append(f"{defender.name} is defeated!")
                return True  # Enemy defeated
        else:
            messages.append(f"{attacker.name} misses {defender.name}.")
            perks.emit(defender, 'evaded', facing)
            messages.extend(lessons)

        return False  # Enemy not defeated

    @staticmethod
    def ranged_attack(
        attacker: Entity,
        defender: Entity,
        damage: dict[str, int],
        distance: int,
        messages: list[str],
        projectile: str,
        weapon: Equipment | None = None,
        fired: bool = True,
    ) -> tuple[bool, bool]:
        """Shoot or throw ``projectile`` at ``defender`` from ``distance`` tiles away.

        Returns ``(hit, defeated)``. ``weapon`` is the launcher or the thrown weapon, if any. The
        hit chance is the melee chance scaled by ``range_factor``, with the attack score of
        ``ranged_attack_sources`` (a wielded melee weapon does not count). Damage is the missile's
        roll plus ``ranged_damage_sources``.
        """
        from classes import character_values as values, perks, skill_system as skills
        from classes.ranged import RANGE_FALLOFF_PER_TILE, range_factor
        attack = perks.Moment('ranged', skills.ARCHERY if fired else skills.THROWN, defender, distance,
                              skills.is_unaware(defender))
        facing = perks.Moment('ranged', target=attacker, distance=distance)
        diff = (perks.modify(attacker, 'accuracy', total(values.ranged_attack_sources(attacker, weapon, fired)), attack)
                - perks.modify(defender, 'defense', defender.defense, facing))
        falloff = perks.modify(attacker, 'falloff', RANGE_FALLOFF_PER_TILE, attack)
        hit_chance = range_factor(distance, falloff) / (1 + math.exp(-diff / 5))
        if random.random() >= hit_chance:
            perks.emit(defender, 'evaded', facing)
            messages.append(f"The {projectile} misses {defender.name}.")
            return False, False
        raw = values.shot(random.randint(*values.missile_dice(damage)),
                          total(values.ranged_damage_sources(attacker, weapon, fired)))
        raw = int(perks.modify(attacker, 'damage', raw, attack))
        dealt = defender.resisted('physical', max(1, raw - perks.armor_against(attacker, defender, attack)))
        dealt = perks.damage_taken(defender, dealt, facing)
        defender.health -= dealt
        attack.killed = defender.health <= 0
        perks.emit(attacker, 'hit', attack)
        perks.emit(defender, 'struck', facing)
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

        from classes import perks
        stolen = min(enemy.money, enemy.gold_reward)
        gold = stolen + round(perks.modify(player, 'gold_found', enemy.gold_reward - stolen))
        loot_chance = perks.modify(player, 'loot', 0.05)
        if gold:
            player.money += gold
            messages.append(f"You collect {gold} gold.")

        drops: list[Item | Equipment] = []
        loot: list[Item | Equipment] = getattr(enemy, 'loot', [])
        for item in loot:
            if random.random() < loot_chance:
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
        if not drops and random.random() < loot_chance:
            loot_item = self.create_random_item(depth)
            loot_item.x, loot_item.y = enemy.x, enemy.y
            drops.append(loot_item)

        return drops

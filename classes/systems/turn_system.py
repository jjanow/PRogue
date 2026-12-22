from __future__ import annotations

from classes import effects, perks
from classes import rng as random
from typing import TYPE_CHECKING, Protocol

from classes.bonuses import total
from classes.character_values import mana_bonus_sources
from classes.ecs import ACTION_COST
from classes.equipment_affixes import regenerate_from_gear
from classes.skill_system import (
    FIRST_AID, MEDITATION, camp_safety, depth_difficulty, practice, regen_interval,
    whole_level,
)
from classes.spell_system import regenerate_mana
from classes.systems.ai_system import AISystem
from classes.systems.status_system import StatusSystem, StatusTickResult

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game_config import GameConfig
    from classes.item import Item


class _GameLike(Protocol):
    player: Entity
    enemies: list[Entity]
    items: list[Item]
    @property
    def messages(self) -> list[str]: ...
    turn_count: int
    game_config: GameConfig
    last_spawn_turn: int
    allow_enemy_spawning: bool
    noise_events: list[tuple[int, int, float]]
    killed_by: str
    visible: list[list[bool]]
    rest_mode: bool
    dungeon_level: int
    dungeon_id: str

    def handle_player_death(self) -> None: ...
    def spawn_from_stairs(self) -> None: ...
    def update_fov(self, radius: int | None = None) -> None: ...
    def enemy_died(self, enemy: Entity) -> None: ...
    def item_name(self, item: Item) -> str: ...


class TurnSystem:
    def __init__(self, ai_system: AISystem, status_system: StatusSystem) -> None:
        self.ai_system = ai_system
        self.status_system = status_system

    def _run_enemies(self, game: _GameLike) -> bool:
        """Give every enemy one tick of energy and let them act. Returns False if the player died."""
        game.enemies = [e for e in game.enemies if e.health > 0]

        # Give every enemy their speed-based energy for this tick.
        time_scale = effects.monster_time_scale(game.player)
        for enemy in game.enemies:
            enemy.energy_comp.energy += effects.monster_energy(enemy) * time_scale

        # Each enemy acts as many times as their accumulated energy allows.
        for enemy in game.enemies[:]:
            # An enemy that left the level (fled up or down the stairs) acts no more.
            # Haste can yield fractional energy, so allow for rounding at the action threshold.
            while enemy.health > 0 and enemy.energy_comp.energy + 1e-9 >= ACTION_COST and enemy in game.enemies:
                away = perks.apart(game.player, enemy)
                self.ai_system.run_action(enemy, game)  # type: ignore[arg-type]
                if away > 1 and perks.apart(game.player, enemy) <= 1 and not effects.behaves(enemy, 'serve'):
                    perks.emit(game.player, 'closes', perks.Moment(target=enemy))
                enemy.energy_comp.energy = max(0, enemy.energy_comp.energy - ACTION_COST)
                if game.player.health <= 0:
                    return False
                perks.settle(game)  # type: ignore[arg-type]
        return True

    @staticmethod
    def _seen(enemy: Entity, game: _GameLike) -> bool:
        return (0 <= enemy.y < len(game.visible) and 0 <= enemy.x < len(game.visible[enemy.y])
                and game.visible[enemy.y][enemy.x])

    def _tick_monster_statuses(self, game: _GameLike) -> None:
        """Poison, regeneration and mana for every monster; poisoned-to-death monsters die."""
        for enemy in game.enemies[:]:
            if enemy.health <= 0:
                continue
            if enemy.abilities.spells:
                regenerate_mana(enemy)
            self.status_system.update_monster(enemy, game.messages, self._seen(enemy, game))
            regenerate_from_gear(enemy)
            if enemy.health <= 0:
                game.enemy_died(enemy)

    def process(self, game: _GameLike) -> StatusTickResult:
        self._tick_monster_statuses(game)
        if not self._run_enemies(game):
            return StatusTickResult()

        game.turn_count += 1
        multiplier = game.game_config.rest_regen_multiplier if game.rest_mode else 1.0
        mana = int(game.player.mana)
        regenerate_mana(game.player, multiplier=multiplier, bonus=total(mana_bonus_sources(game.player)))
        if int(game.player.mana) > mana:
            game.messages.extend(practice(
                game.player, MEDITATION, 'mana_recovered', depth_difficulty(game.dungeon_level),
                whole_level(game.dungeon_id, game.dungeon_level)))

        if game.turn_count % regen_interval(game.player) == 0:
            # One point per interval, ``multiplier`` points while resting.
            heal_amount = min(game.player.max_health - game.player.health,
                              int(perks.modify(game.player, 'natural_healing', int(multiplier))))
            game.player.health += heal_amount
            if heal_amount > 0:
                game.messages.append(f"You feel a bit better. (+{heal_amount} HP)")
                game.messages.extend(practice(
                    game.player, FIRST_AID, 'first_aid_heal', depth_difficulty(game.dungeon_level)))

        respawn = game.game_config.respawn
        if (game.allow_enemy_spawning and respawn.chance > 0
                and game.turn_count - game.last_spawn_turn >= respawn.interval):
            game.last_spawn_turn = game.turn_count
            if random.random() < respawn.chance * (
                    perks.modify(game.player, 'camp', camp_safety(game.player)) if game.rest_mode else 1.0):
                game.spawn_from_stairs()

        for item in game.items:
            if item.x == game.player.x and item.y == game.player.y:
                game.messages.append(f"Floor: {game.item_name(item)}")

        game.noise_events.clear()
        game.messages.extend(game.player.tick_worn_equipment())
        health_before = game.player.health
        result = self.status_system.update(game.player, game.messages)
        if result.damage > 0 and health_before > 0 and game.player.health <= 0:
            game.killed_by = result.cause
            game.handle_player_death()
            return result

        if result.fainted:
            # The player loses their next action: enemies get one extra tick.
            self._run_enemies(game)
            game.noise_events.clear()

        if game.player.health > 0:
            regenerate_from_gear(game.player)
        for enemy in game.enemies:
            self.status_system.end_monster_turn(enemy, game.messages, self._seen(enemy, game))
        game.update_fov()
        return result

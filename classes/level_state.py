"""Persistent dungeon levels: the state kept for a level the player has left.

``Game.level_cache`` maps a dungeon ID and depth to a ``LevelState``. The current level lives
in the ``Game`` fields. Leaving it stores those fields here, and coming back restores them
and applies ``settle_enemies`` plus a few ambient spawns for the turns that passed meanwhile.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.features import FeatureState
    from classes.item import Item
    from classes.shop import Shop
    from classes.traps import Trap

# Monsters heal 1 HP per this many turns the player spent away (the player's own rate).
RETURN_HEAL_TURNS_PER_HP = 10
# Cap the number of respawn rolls made at once when returning to a level.
MAX_RETURN_SPAWNS = 3


def _no_traps() -> list[Trap]:
    return []


@dataclass
class LevelState:
    """Everything that belongs to one dungeon level while the player is elsewhere."""
    map: list[list[str]]
    rooms: list[tuple[int, int, int, int]]
    explored: list[list[bool]]
    items: list[Item]
    enemies: list[Entity]
    stairs_x: int | None
    stairs_y: int | None
    stairs_up_x: int | None
    stairs_up_y: int | None
    left_turn: int
    # Shopkeepers on the level (a rare dungeon shop keeps its stock while the player is away).
    shops: list[Shop] = field(default_factory=lambda: [])
    # Room features used on the level (position -> state); unused ones have no entry.
    features: dict[tuple[int, int], FeatureState] = field(default_factory=lambda: {})
    traps: list[Trap] = field(default_factory=_no_traps)
    # Positions of locked doors ('+' tiles; see classes/locks.py).
    locked_doors: set[tuple[int, int]] = field(default_factory=lambda: set[tuple[int, int]]())
    # Theme id (classes/dungeon_themes.py); '' is the default theme.
    theme: str = ''
    dark_rooms: set[tuple[int, int, int, int]] = field(default_factory=lambda: set[tuple[int, int, int, int]]())


def return_spawn_rolls(elapsed: int, interval: int) -> int:
    """How many ambient spawn rolls a level gets for ``elapsed`` turns without the player."""
    if elapsed <= 0:
        return 0
    return min(MAX_RETURN_SPAWNS, elapsed // interval)


def settle_enemies(enemies: list[Entity], elapsed: int) -> None:
    """Advance the monsters of a level the player left ``elapsed`` turns ago.

    Poison runs its course (never killing: the player gets no credit off-level), monsters
    heal 1 HP per RETURN_HEAL_TURNS_PER_HP turns (``regenerates`` ones fully), and anything
    that was hunting or fleeing has lost track of the player and goes back to idle.
    """
    if elapsed <= 0:
        return
    for enemy in enemies:
        status = enemy.status_comp
        if status.poisoned:
            ticks = min(status.poison_turns, elapsed)
            dmg = enemy.resisted('poison', status.poison_damage) * ticks
            enemy.health = max(1, enemy.health - dmg)
            status.poisoned = False
            status.poison_turns = 0
            status.poison_damage = 0.0
        if status.burn_turns:
            ticks = min(status.burn_turns, elapsed)
            enemy.health = max(1, enemy.health - enemy.resisted('fire', status.burn_damage) * ticks)
            status.burn_turns -= ticks
            if status.burn_turns == 0:
                status.burn_damage = 0.0
        status.freeze_turns = max(0, status.freeze_turns - elapsed)
        enemy.update_temporary_boosts(elapsed)
        if enemy.has_flag('regenerates'):
            enemy.health = enemy.max_health
        else:
            enemy.health = min(enemy.max_health, enemy.health + elapsed // RETURN_HEAL_TURNS_PER_HP)
        if enemy.ai_state.state in ('alert', 'fleeing'):
            enemy.ai_state.state = 'idle'
        enemy.ai_state.flee_turns = 0

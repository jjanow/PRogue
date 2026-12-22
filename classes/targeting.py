"""Targeting cursor: pick a tile or monster, project a path to it and describe what is there.

The cursor state lives in ``TargetingState`` (held by ``Game.targeting`` while
``Game.targeting_mode`` is set). The look command (``x``) and later ranged
attacks and spells use the same mode with different confirm callbacks.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from classes import effects
from classes.message_log import with_article
from classes.overworld import (
    BADLANDS_TILE, BRIDGE_TILE, DEEP_WATER_TILE, DUNGEON_TILE, FOREST_TILE, HILL_TILE, ICE_TILE, JUNGLE_TILE,
    MARSH_TILE, MOUNTAIN_TILE, PEAK_TILE, RIVER_TILE, ROAD_TILE, SAND_TILE, SAVANNA_TILE, SCRUB_TILE, SNOW_TILE,
    TAIGA_TILE, TOWN_TILE, TREE_TILE, TUNDRA_TILE, WATER_TILE,
)
from classes.stat_effects import notices_sleep
from classes.traps import known_trap_at, trap_type

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game

# Tiles a projected path cannot pass through in towns and dungeons ('$' is a shopkeeper, '=' a counter).
BLOCKING_TILES: frozenset[str] = frozenset({'#', '+', 'T', '$', '%', '_', '='})
# The same on the overworld, where '=' is deep water, which missiles cross.
WORLD_BLOCKING_TILES: frozenset[str] = frozenset({MOUNTAIN_TILE, PEAK_TILE, TREE_TILE})

_TILE_NAMES: dict[str, str] = {
    '#': "a wall",
    '.': "the floor",
    '-': "a bridge",
    '=': "a counter",
    '+': "a closed door",
    '/': "an open door",
    '<': "a staircase leading up",
    '>': "a staircase leading down",
    'T': "a tree",
    '$': "a shopkeeper",
    '%': "the quest board",
    '_': "the bank counter",
    'A': "an altar",
    'f': "a forge",
    'b': "a herb bush",
    '^': "a trap",
}
# The overworld reuses some of those characters, so it has its own names.
_WORLD_TILE_NAMES: dict[str, str] = {
    '.': 'grassland',
    TOWN_TILE: 'a town',
    DUNGEON_TILE: 'a dungeon entrance',
    ROAD_TILE: 'a road',
    BRIDGE_TILE: 'a bridge',
    RIVER_TILE: 'a river',
    WATER_TILE: 'water',
    DEEP_WATER_TILE: 'deep water',
    MARSH_TILE: 'marshland',
    SAND_TILE: 'sand dunes',
    SCRUB_TILE: 'scrubland',
    SAVANNA_TILE: 'savanna',
    TUNDRA_TILE: 'tundra',
    SNOW_TILE: 'a snowfield',
    ICE_TILE: 'ice',
    BADLANDS_TILE: 'badlands',
    FOREST_TILE: 'woodland',
    TREE_TILE: 'a tree',
    JUNGLE_TILE: 'jungle',
    TAIGA_TILE: 'taiga',
    HILL_TILE: 'a hill',
    MOUNTAIN_TILE: 'a mountain',
    PEAK_TILE: 'a mountain peak',
}

SLEEP_UNKNOWN_TEXT = "too far to tell if it sleeps"

_AI_STATE_TEXT: dict[str, str] = {
    "asleep": "asleep",
    "idle": "awake, wandering",
    "alert": "awake, hunting you",
    "fleeing": "fleeing from you",
}


def shows_asleep(enemy: Entity, viewer: Entity) -> bool:
    """True if ``viewer`` can tell that ``enemy`` is asleep: it is, and lies within the
    viewer's Perception-based ``sleep_notice_range``."""
    if enemy.has_effect(effects.SLEEP):
        return True
    if enemy.ai_state.state != "asleep":
        return False
    distance = max(abs(enemy.x - viewer.x), abs(enemy.y - viewer.y))
    return notices_sleep(viewer.get_stat('perception'), distance)


def enemy_state_text(enemy: Entity, viewer: Entity) -> str:
    """How a seen monster looks to ``viewer``. Beyond the viewer's Perception-based
    ``sleep_notice_range`` a sleeping and a wandering monster look the same
    (``SLEEP_UNKNOWN_TEXT``); a hunting or fleeing one shows its state at any range."""
    state = enemy.ai_state.state
    if state in ("asleep", "idle"):
        distance = max(abs(enemy.x - viewer.x), abs(enemy.y - viewer.y))
        if not notices_sleep(viewer.get_stat('perception'), distance):
            return SLEEP_UNKNOWN_TEXT
    return _AI_STATE_TEXT.get(state, state)


def enemy_seen(enemy: Entity, visible: Sequence[Sequence[bool]], origin: tuple[int, int]) -> bool:
    """True if the player at ``origin`` can see ``enemy``: alive, on a visible tile, and,
    for an ``invisible`` monster, right next to the player."""
    if enemy.health <= 0:
        return False
    if not (0 <= enemy.y < len(visible) and 0 <= enemy.x < len(visible[enemy.y]) and visible[enemy.y][enemy.x]):
        return False
    return not effects.is_invisible(enemy) or chebyshev(origin, (enemy.x, enemy.y)) <= 1


def compass(dx: int, dy: int) -> str:
    """The direction of an offset in words: "north", "southeast" (y grows southward)."""
    vertical = '' if abs(dy) * 2 < abs(dx) else 'south' if dy > 0 else 'north'
    horizontal = '' if abs(dx) * 2 < abs(dy) else 'east' if dx > 0 else 'west'
    return vertical + horizontal


def _empty_targets() -> list[Entity]:
    return []


@dataclass
class TargetingState:
    """The cursor of an open targeting mode."""
    x: int
    y: int
    prompt: str
    on_confirm: Callable[[int, int], None]
    targets: list[Entity] = field(default_factory=_empty_targets)
    target_index: int = -1


def bresenham(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """All grid points on the line from (x0, y0) to (x1, y1), both ends included."""
    points: list[tuple[int, int]] = []
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        points.append((x, y))
        if x == x1 and y == y1:
            return points
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy


def blocking_tiles(in_overworld: bool) -> frozenset[str]:
    """The tiles that stop a missile, spell or targeting path on this kind of map."""
    return WORLD_BLOCKING_TILES if in_overworld else BLOCKING_TILES


def project_path(
    grid: Sequence[Sequence[str]],
    start: tuple[int, int],
    target: tuple[int, int],
    blocking: frozenset[str] = BLOCKING_TILES,
) -> list[tuple[int, int]]:
    """Tiles a projectile from ``start`` to ``target`` crosses, without ``start``.

    The path stops before the first blocking tile (a wall, closed door or tree)
    or the edge of the map, so its last point is where a missile would land.
    """
    path: list[tuple[int, int]] = []
    for x, y in bresenham(start[0], start[1], target[0], target[1])[1:]:
        if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
            break
        if grid[y][x] in blocking:
            break
        path.append((x, y))
    return path


def chebyshev(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def visible_targets(
    enemies: Sequence[Entity],
    visible: Sequence[Sequence[bool]],
    origin: tuple[int, int],
) -> list[Entity]:
    """Living enemies on visible tiles, nearest first (ties broken top-left first)."""
    found = [e for e in enemies if enemy_seen(e, visible, origin)]
    found.sort(key=lambda e: (chebyshev(origin, (e.x, e.y)), e.y, e.x))
    return found


def cycle_target(state: TargetingState, step: int = 1) -> Entity | None:
    """Move the cursor to the next (or, with ``step=-1``, previous) target."""
    if not state.targets:
        return None
    if state.target_index < 0:
        state.target_index = 0 if step > 0 else len(state.targets) - 1
    else:
        state.target_index = (state.target_index + step) % len(state.targets)
    target = state.targets[state.target_index]
    state.x, state.y = target.x, target.y
    return target


def move_cursor(state: TargetingState, dx: int, dy: int, width: int, height: int) -> None:
    """Move the cursor by (dx, dy), clamped to the map."""
    state.x = max(0, min(width - 1, state.x + dx))
    state.y = max(0, min(height - 1, state.y + dy))


def health_description(health: float, max_health: float) -> str:
    """A rough description of how hurt a creature is."""
    if max_health <= 0:
        return "unhurt"
    ratio = health / max_health
    if ratio >= 1:
        return "unhurt"
    if ratio >= 0.75:
        return "lightly wounded"
    if ratio >= 0.5:
        return "wounded"
    if ratio >= 0.25:
        return "badly wounded"
    return "almost dead"


# Curses colour pairs (set up in pRoguelike.init_colours) for a monster's health.
HEALTH_GREEN = 3
HEALTH_YELLOW = 4
HEALTH_RED = 2


def health_colour(health: float, max_health: float) -> tuple[int, bool]:
    """Colour pair and bold flag for a monster's glyph, by the bands of ``health_description``:
    green from 75 % up, yellow from 50 %, red below, bold red when almost dead (under 25 %)."""
    ratio = 1.0 if max_health <= 0 else health / max_health
    if ratio >= 0.75:
        return HEALTH_GREEN, False
    if ratio >= 0.5:
        return HEALTH_YELLOW, False
    return HEALTH_RED, ratio < 0.25


def tile_name(tile: str, in_town: bool, in_overworld: bool = False) -> str:
    if in_overworld:
        return _WORLD_TILE_NAMES.get(tile, f"'{tile}'")
    if tile == '~':
        return "water" if in_town else "a fountain"
    if tile == '>' and in_town:
        return "the dungeon entrance"
    if tile == '<' and in_town:
        return "the town gate"
    if tile == ',' and in_town:
        return 'the floor'
    return _TILE_NAMES.get(tile, f"'{tile}'")


def describe_tile(game: Game, x: int, y: int) -> list[str]:
    """What the player knows about the tile at (x, y): terrain, monster and items."""
    if not (0 <= y < len(game.map) and 0 <= x < len(game.map[y])):
        return ["There is nothing there."]
    tracked = [f"You track {with_article(e.name)} here." for e in game.tracked_enemies() if (e.x, e.y) == (x, y)]
    if not game.explored[y][x]:
        return tracked or ["You don't know what is there."]
    visible = game.visible[y][x]
    where = "You see" if visible else "You remember"
    lines: list[str] = tracked
    if (x, y) == (game.player.x, game.player.y):
        lines.append("That is you.")
    elif visible:
        origin = (game.player.x, game.player.y)
        for enemy in game.enemies:
            if (enemy.x, enemy.y) == (x, y) and enemy_seen(enemy, game.visible, origin):
                state = ', '.join([enemy_state_text(enemy, game.player),
                                   *(label.lower() for label in effects.labels(enemy))])
                hurt = health_description(enemy.health, enemy.max_health)
                lines.append(f"You see {enemy.name} ({state}, {hurt}).")
                break
        if game.in_town:
            npc = next((n for n in game.town.npcs if (n.x, n.y) == (x, y)), None)
            if npc is not None:
                lines.append(f"You see {npc.name}. Walk into them to {'train' if npc.trainer else 'talk'}.")
    items = [
        game.item_name(item) for item in game.items
        if (item.x, item.y) == (x, y) and (visible or item.seen)
    ]
    if items:
        lines.append(f"{where} {', '.join(items)} here.")
    trap = known_trap_at(game.traps, x, y)
    if trap is not None:
        lines.append(f"{where} {with_article(trap_type(trap.kind).name)} here.")
    if (x, y) in game.locked_doors:
        lines.append(f"{where} a locked door.")
    elif game.in_overworld and (site := game.world.at((x, y))) is not None:
        lines.append(f'{where} {site.name}. Walk onto it to enter.')
    else:
        lines.append(f"{where} {tile_name(game.map[y][x], game.in_town, game.in_overworld)}.")
    return lines

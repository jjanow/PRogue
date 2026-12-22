"""Ranged combat helpers: projectile flight, range falloff and ammo breakage.

These are pure functions so they can be tested without a running game; the
``Game`` methods ``start_fire``/``start_throw`` tie them to the map and turn.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from classes.targeting import BLOCKING_TILES, chebyshev, project_path

if TYPE_CHECKING:
    from classes.entity import Entity

# Each tile past the first costs this much of the hit chance, down to the floor.
RANGE_FALLOFF_PER_TILE = 0.06
MIN_RANGE_FACTOR = 0.25
# Chance that ammo breaks when it hits a creature, and when it misses.
BREAK_CHANCE_HIT = 0.35
BREAK_CHANCE_MISS = 0.1
# How far the player can throw an item that is not a missile.
THROW_RANGE = 7


@dataclass
class Flight:
    """Where a projectile went: the tiles crossed, where it stopped, and whom it reached."""

    path: list[tuple[int, int]]
    landing: tuple[int, int]
    target: Optional[Entity]


def range_factor(distance: int, falloff: float = RANGE_FALLOFF_PER_TILE) -> float:
    """Multiplier on the hit chance at ``distance`` tiles (1.0 when adjacent)."""
    return max(MIN_RANGE_FACTOR, 1.0 - falloff * max(0, distance - 1))


def trace_flight(
    grid: Sequence[Sequence[str]],
    start: tuple[int, int],
    aim: tuple[int, int],
    creatures: Sequence[Entity],
    max_range: int,
    blocking: frozenset[str] = BLOCKING_TILES,
) -> Flight:
    """Fly from ``start`` towards ``aim``; stop at the first living creature, a wall or max range.

    The projectile keeps going past the aimed tile along the same line until
    something stops it or it runs out of range, as thrown things do. ``blocking`` depends on
    the kind of map (``targeting.blocking_tiles``).
    """
    if aim == start:
        return Flight([], start, None)
    # Extend the aim point so the line continues past the target.
    dx, dy = aim[0] - start[0], aim[1] - start[1]
    steps = max(abs(dx), abs(dy))
    scale = max(1, -(-max_range // steps))
    far = (start[0] + dx * scale, start[1] + dy * scale)
    path: list[tuple[int, int]] = []
    for point in project_path(grid, start, far, blocking):
        if chebyshev(start, point) > max_range:
            break
        path.append(point)
        hit = next(
            (c for c in creatures if c.health > 0 and (c.x, c.y) == point),
            None,
        )
        if hit is not None:
            return Flight(path, point, hit)
    landing = path[-1] if path else start
    return Flight(path, landing, None)

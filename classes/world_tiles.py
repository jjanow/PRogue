"""The overworld's tile IDs: the one list the map view, the tileset and their tests share."""
from __future__ import annotations

from itertools import combinations

SIDES = 'nesw'
CORNERS = ('ne', 'se', 'sw', 'nw')
# Open terrain, drawn edge to edge, with cosmetic variants ``.v1`` and ``.v2``.
GROUND = ('grass', 'hill', 'forest', 'water', 'marsh', 'sand', 'scrub', 'savanna', 'tundra', 'snow', 'ice',
          'jungle', 'taiga', 'badlands', 'deep_water')
# Transparent terrain, drawn over the neighbouring ground.
RAISED = ('tree', 'mountain', 'peak', 'road', 'river', 'bridge', 'town', 'dungeon')
DUNGEON_KINDS = ('primary', 'caves', 'crypts', 'forges', 'maze')


def connections() -> tuple[str, ...]:
    """Every non-empty set of connected sides, in ``nesw`` order. No sides uses the plain ID."""
    return tuple(''.join(sides) for size in range(1, 5) for sides in combinations(SIDES, size))


def world_tile_ids() -> frozenset[str]:
    """Every ``world.*`` terrain, site and shore ID, and the player's overworld figure."""
    ids = {f'world.{name}' for name in (*GROUND, *RAISED)} | {'player.world', 'world.town.home'}
    ids.update(f'world.{name}.v{number}' for name in GROUND for number in (1, 2))
    ids.update(f'world.{name}.{sides}' for name in ('road', 'river') for sides in connections())
    ids.update({'world.bridge.ew', 'world.bridge.ns'})
    ids.update(f'world.dungeon.{kind}' for kind in DUNGEON_KINDS)
    ids.update(f'world.shore.{side}' for side in (*SIDES, *CORNERS))
    return frozenset(ids)

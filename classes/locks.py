"""Locked doors: an overlay of positions (``Game.locked_doors``) on closed-door ``+`` tiles.

No new map tile: a locked door is a ``+`` whose position is in the set. Only treasure rooms
get locks, and only when every way into the room can be a door (at most ``max_entries``
tiles of its surrounding ring, corners included since movement is 8-way); a lock is kept only
if, with locked doors treated as walls, everything that was reachable from the arrival point
still is, apart from the locked room itself (so the stairs, the boss arena and every other
room stay reachable). Opening a locked door (``Game.try_locked_door``) picks the lock with
Lockpicking or bashes it with Strength; monsters and the pathing treat locked doors as walls.
"""
from __future__ import annotations

from classes import rng as random
from collections import deque
from collections.abc import Iterable, Sequence
from typing import Optional

from classes.map_generator import RoomType
from classes.skill_system import SETTINGS, LockSettings

Room = tuple[int, int, int, int]
Point = tuple[int, int]

# Tiles a creature can stand on (doors included; locked ones are passed in as blocked).
PASSABLE_TILES = frozenset({'.', '+', '/', '<', '>', '^', 'A', '~', 'f', 'b'})
_DIRS = ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))


def reachable(grid: Sequence[Sequence[str]], start: Point, blocked: Iterable[Point] = ()) -> set[Point]:
    """Every tile reachable from ``start`` by 8-way steps over passable tiles, not through ``blocked``."""
    walls = set(blocked)
    sx, sy = start
    if not (0 <= sy < len(grid) and 0 <= sx < len(grid[sy])) or start in walls:
        return set()
    seen: set[Point] = {start}
    queue: deque[Point] = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in _DIRS:
            nxt = (x + dx, y + dy)
            nx, ny = nxt
            if nxt in seen or nxt in walls:
                continue
            if 0 <= ny < len(grid) and 0 <= nx < len(grid[ny]) and grid[ny][nx] in PASSABLE_TILES:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def room_tiles(room: Room) -> set[Point]:
    rx, ry, rw, rh = room
    return {(x, y) for y in range(ry, ry + rh) for x in range(rx, rx + rw)}


def _in_any_room(point: Point, rooms: Sequence[Room]) -> bool:
    x, y = point
    return any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in rooms)


def room_entries(grid: Sequence[Sequence[str]], room: Room, rooms: Sequence[Room]) -> Optional[list[Point]]:
    """The passable tiles of the ring around ``room`` (corners included), or ``None`` when the
    ring touches another room or holds anything but floor and closed doors."""
    rx, ry, rw, rh = room
    entries: list[Point] = []
    for y in range(ry - 1, ry + rh + 1):
        for x in range(rx - 1, rx + rw + 1):
            if rx <= x < rx + rw and ry <= y < ry + rh:
                continue
            if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
                continue
            tile = grid[y][x]
            if tile not in PASSABLE_TILES:
                continue
            if tile not in ('.', '+') or _in_any_room((x, y), rooms):
                return None
            entries.append((x, y))
    return entries


def place_locks(
    grid: list[list[str]],
    rooms: Sequence[Room],
    room_types: dict[int, RoomType],
    protected: Sequence[Point],
    rng: Optional[random.Random] = None,
    settings: LockSettings = SETTINGS.locks,
    avoid: Iterable[Point] = (),
) -> set[Point]:
    """Lock some treasure rooms and every vault; returns the locked door positions (their
    tiles become ``+``).

    ``protected[0]`` is where reachability is measured from (the arrival point); every
    protected point must stay reachable and outside a locked room. ``avoid`` holds tiles
    that must not become doors (e.g. trap positions). Draws one random number per
    treasure room (none for a vault), nothing when there is none.
    """
    r = rng if rng is not None else random
    locked: set[Point] = set()
    if not protected:
        return locked
    start = protected[0]
    avoid_set = set(avoid)
    for idx in sorted(room_types):
        if room_types[idx] not in (RoomType.TREASURE, RoomType.VAULT) or idx >= len(rooms):
            continue
        # A vault is always locked when it can be; a treasure room by chance.
        if room_types[idx] == RoomType.TREASURE and r.random() >= settings.chance:
            continue
        room = rooms[idx]
        interior = room_tiles(room)
        entries = room_entries(grid, room, rooms)
        if not entries or len(entries) > settings.max_entries:
            continue
        if any(p in interior or p in entries for p in protected) or avoid_set.intersection(entries):
            continue
        before = reachable(grid, start, locked)
        trial = locked | set(entries)
        after = reachable(grid, start, trial)
        if after != before - interior - set(entries):
            continue
        if any(p not in after for p in protected):
            continue
        for x, y in entries:
            grid[y][x] = '+'
        locked = trial
    return locked

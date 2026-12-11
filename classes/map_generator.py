from __future__ import annotations

from classes import rng as random
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from classes.dungeon_themes import Theme, get_theme
from classes.traps import lift_trap_tiles

if TYPE_CHECKING:
    from classes.entity import Entity

# Fixed map dimensions per spec
_MAP_W = 80
_MAP_H = 23

# BSP cell size constraints
_MIN_CELL_W = 10
_MIN_CELL_H = 8

# Corridor constraint: max new (non-room) floor tiles carved per corridor
_MAX_CORRIDOR_NEW_TILES = 15

# Tile-budget limits (corridor share, room share) come from the theme (classes/dungeon_themes.py).

_MAX_ATTEMPTS = 10

# Caves (cellular automata): initial wall chance, smoothing passes, the floor share of the
# interior a cave must have, and its chambers (the rect "rooms" content and stairs use).
_CAVE_WALL_CHANCE = 0.48
_CAVE_SMOOTHING = 4
_CAVE_MIN_FLOOR = 0.25
_CAVE_MAX_FLOOR = 0.50
_CAVE_CHAMBER_W = (3, 7)
_CAVE_CHAMBER_H = (3, 5)
_CAVE_MAX_CHAMBERS = 10
_CAVE_MIN_CHAMBERS = 6
# Solid rock or open cave kept between two chambers.
_CAVE_CHAMBER_GAP = 3

# Maze: share of the remaining cell walls knocked out (loops), and its rooms.
_MAZE_BRAID = 0.08
_MAZE_ROOMS = 8
_MAZE_ROOM_TRIES = 200
_MAZE_MIN_ROOMS = 5

_WALKABLE = frozenset({'.', '+', '<', '>', '^', 'A', '~', 'f', 'b'})


class RoomType(str, Enum):
    EMPTY = "empty"
    MONSTER_DEN = "monster_den"
    TREASURE = "treasure"
    SPECIAL = "special"
    TENSION = "tension"
    SHOP = "shop"
    BOSS_ARENA = "boss_arena"
    VAULT = "vault"


class SpecialFeature(str, Enum):
    ALTAR = "altar"
    FOUNTAIN = "fountain"
    FORGE = "forge"
    HERB_CLUSTER = "herb_cluster"
    TRAP_CLUSTER = "trap_cluster"


_FEATURE_TILE: dict[SpecialFeature, str] = {
    SpecialFeature.ALTAR: 'A',
    SpecialFeature.FOUNTAIN: '~',
    SpecialFeature.FORGE: 'f',
    SpecialFeature.HERB_CLUSTER: 'b',
    SpecialFeature.TRAP_CLUSTER: '^',
}


@dataclass
class _BSPNode:
    x: int
    y: int
    w: int
    h: int
    left: _BSPNode | None = field(default=None, repr=False)
    right: _BSPNode | None = field(default=None, repr=False)
    room: tuple[int, int, int, int] | None = None


class MapGenerator:
    MAP_W: int = _MAP_W
    MAP_H: int = _MAP_H

    def __init__(self, screen_height: int, screen_width: int) -> None:
        self.screen_height: int = screen_height
        self.screen_width: int = screen_width
        self.height: int = _MAP_H
        self.width: int = _MAP_W
        self.map: list[list[str]] = []
        self.rooms: list[tuple[int, int, int, int]] = []
        # Populated by generate_level(); game.py reads these for content spawning
        self.room_types: dict[int, RoomType] = {}
        self.special_features: dict[int, SpecialFeature] = {}
        self.has_tension_room: bool = False
        # Index of the boss arena room on the final level, else None
        self.boss_room_idx: int | None = None
        # Trap-cluster positions of the last generate_level(); the traps themselves are
        # Game.traps (classes/traps.py), never tiles in the map.
        self.trap_spots: list[tuple[int, int]] = []
        # Theme of the last generate_level() (classes/dungeon_themes.py); the default otherwise.
        self.theme: Theme = get_theme('')

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate(self) -> tuple[list[list[str]], list[tuple[int, int, int, int]]]:
        """Return map grid and room list without stairs or content metadata."""
        for _ in range(_MAX_ATTEMPTS):
            result = self._attempt_map()
            if result is not None:
                self.map, self.rooms = result
                return self.map, self.rooms
        self.map, self.rooms = self._minimal_fallback()
        return self.map, self.rooms

    def generate_level(
        self,
        player: Entity,
        dungeon_level: int = 1,
        final_level: bool = False,
        theme: Theme | None = None,
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]], int, int, int, int]:
        """Full level: map + stairs + content types + features. Sets player start.

        ``theme`` sets the layout and content mix (None: the default theme); the one used is
        left in ``self.theme``. A themed layout that fails every attempt falls back to the
        default theme's rooms. On the final level no ``>`` tile is placed; the room that
        would have held the down stairs becomes the boss arena and the returned down-stair
        coordinates are its centre (the boss spawn point).
        """
        default = get_theme('')
        self.theme = theme if theme is not None else default
        if final_level and not self.theme.allows_boss_arena:
            self.theme = default
        self.boss_room_idx = None
        self.trap_spots = []
        for _ in range(_MAX_ATTEMPTS):
            result = self._attempt_level(player, dungeon_level, final_level)
            if result is not None:
                return result
        if self.theme is not default:
            self.theme = default
            for _ in range(_MAX_ATTEMPTS):
                result = self._attempt_level(player, dungeon_level, final_level)
                if result is not None:
                    return result
        return self._fallback_level(player, final_level)

    # ------------------------------------------------------------------
    # Core generation attempt
    # ------------------------------------------------------------------

    def _attempt_map(
        self,
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]]] | None:
        grid: list[list[str]] = [['#'] * _MAP_W for _ in range(_MAP_H)]
        room_floor: list[list[bool]] = [[False] * _MAP_W for _ in range(_MAP_H)]

        root = _BSPNode(0, 0, _MAP_W, _MAP_H)
        self._partition(root)

        rooms: list[tuple[int, int, int, int]] = []
        self._place_rooms(root, grid, room_floor, rooms)

        if len(rooms) < 8:
            return None

        if self._connect_bsp(root, grid):
            return None  # A corridor exceeded the length limit

        # Tile-budget validation
        floor_count = sum(
            1 for y in range(_MAP_H) for x in range(_MAP_W) if grid[y][x] == '.'
        )
        room_count = sum(
            1 for y in range(_MAP_H) for x in range(_MAP_W) if room_floor[y][x]
        )
        if floor_count == 0:
            return None
        corridor_count = floor_count - room_count
        if corridor_count / floor_count > self.theme.corridor_ratio:
            return None
        if room_count / floor_count < self.theme.room_coverage:
            return None

        return grid, rooms

    def _attempt_level(
        self,
        player: Entity,
        dungeon_level: int,
        final_level: bool = False,
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]], int, int, int, int] | None:
        layout = self.theme.layout
        if layout == 'caves':
            pair = self._attempt_caves()
        elif layout == 'maze':
            pair = self._attempt_maze()
        else:
            pair = self._attempt_map()
        if pair is None:
            return None
        grid, rooms = pair

        # Solid outer border
        for x in range(_MAP_W):
            grid[0][x] = '#'
            grid[_MAP_H - 1][x] = '#'
        for y in range(_MAP_H):
            grid[y][0] = '#'
            grid[y][_MAP_W - 1] = '#'

        # Assign content types (needed before selecting stair rooms)
        self._assign_content_types(rooms, dungeon_level)
        if self.theme.vault and not final_level:
            self._make_vault(rooms)

        # Seal tension rooms (walled BSP rooms only) and the vault to a single corridor
        # entry; connectivity check follows
        sealed = {RoomType.VAULT}
        if layout == 'rooms':
            sealed.add(RoomType.TENSION)
        if not self._seal_tension_rooms(grid, rooms, sealed) and self.theme.vault:
            return None  # a vault level whose vault stays open is a failed attempt

        # Stair rooms: avoid TENSION / SHOP / VAULT
        eligible = [
            i for i in range(len(rooms))
            if self.room_types.get(i) not in (RoomType.TENSION, RoomType.SHOP, RoomType.VAULT)
        ]
        if len(eligible) < 2:
            eligible = list(range(len(rooms)))

        up_idx = random.choice(eligible)
        rest = [i for i in eligible if i != up_idx]
        if not rest:
            rest = [0 if up_idx != 0 else len(rooms) - 1]

        up_cx = rooms[up_idx][0] + rooms[up_idx][2] // 2
        up_cy = rooms[up_idx][1] + rooms[up_idx][3] // 2
        down_idx = max(
            rest,
            key=lambda i: (
                abs(rooms[i][0] + rooms[i][2] // 2 - up_cx)
                + abs(rooms[i][1] + rooms[i][3] // 2 - up_cy)
            ),
        )

        up_x = rooms[up_idx][0] + rooms[up_idx][2] // 2
        up_y = rooms[up_idx][1] + rooms[up_idx][3] // 2
        dn_x = rooms[down_idx][0] + rooms[down_idx][2] // 2
        dn_y = rooms[down_idx][1] + rooms[down_idx][3] // 2
        grid[up_y][up_x] = '<'
        if final_level:
            self._make_boss_arena(down_idx)
        else:
            grid[dn_y][dn_x] = '>'

        # Flood-fill connectivity check from up-stairs
        reachable = self._flood_fill(grid, up_x, up_y)
        for rx, ry, rw, rh in rooms:
            if (rx + rw // 2, ry + rh // 2) not in reachable:
                return None
        # Wall off floor the stairs can't reach (a corridor stub cut by sealing, a cave pocket),
        # so nothing spawns where the player can never go.
        for y in range(_MAP_H):
            for x in range(_MAP_W):
                if grid[y][x] in _WALKABLE and (x, y) not in reachable:
                    grid[y][x] = '#'

        self._place_doors(grid, rooms)
        self._place_special_features(grid, rooms)
        # Trap clusters are placed as '^' like the other features, then lifted out of
        # the grid into trap_spots: Game turns them into hidden traps.
        self.trap_spots = lift_trap_tiles(grid)

        player.x, player.y = up_x, up_y
        self.map = grid
        self.rooms = rooms
        return grid, rooms, up_x, up_y, dn_x, dn_y

    # ------------------------------------------------------------------
    # BSP partitioning
    # ------------------------------------------------------------------

    def _partition(self, node: _BSPNode) -> None:
        can_h = node.h >= 2 * _MIN_CELL_H  # top/bottom split
        can_v = node.w >= 2 * _MIN_CELL_W  # left/right split
        if not can_h and not can_v:
            return
        split_h = (node.h >= node.w) if (can_h and can_v) else can_h

        if split_h:
            lo, hi = _MIN_CELL_H, node.h - _MIN_CELL_H
            if lo > hi:
                return
            s = random.randint(lo, hi)
            node.left = _BSPNode(node.x, node.y, node.w, s)
            node.right = _BSPNode(node.x, node.y + s, node.w, node.h - s)
        else:
            lo, hi = _MIN_CELL_W, node.w - _MIN_CELL_W
            if lo > hi:
                return
            s = random.randint(lo, hi)
            node.left = _BSPNode(node.x, node.y, s, node.h)
            node.right = _BSPNode(node.x + s, node.y, node.w - s, node.h)

        self._partition(node.left)
        self._partition(node.right)

    # ------------------------------------------------------------------
    # Room placement
    # ------------------------------------------------------------------

    def _place_rooms(
        self,
        node: _BSPNode,
        grid: list[list[str]],
        room_floor: list[list[bool]],
        rooms: list[tuple[int, int, int, int]],
    ) -> None:
        if node.left is None and node.right is None:
            room = self._place_one_room(node, grid, room_floor)
            if room:
                node.room = room
                rooms.append(room)
            return
        if node.left:
            self._place_rooms(node.left, grid, room_floor, rooms)
        if node.right:
            self._place_rooms(node.right, grid, room_floor, rooms)

    def _place_one_room(
        self,
        node: _BSPNode,
        grid: list[list[str]],
        room_floor: list[list[bool]],
    ) -> tuple[int, int, int, int] | None:
        margin = 2
        max_rw = min(self.theme.room_max_w, node.w - 2 * margin)
        max_rh = min(self.theme.room_max_h, node.h - 2 * margin)
        if max_rw < 3 or max_rh < 3:
            # Cell too tight: squeeze in minimal room with 1-tile margin
            margin = 1
            max_rw = max(3, node.w - 2 * margin)
            max_rh = max(3, node.h - 2 * margin)
            if max_rw < 3 or max_rh < 3:
                return None

        rw = random.randint(3, max_rw)
        rh = random.randint(3, max_rh)

        x_lo = node.x + margin
        x_hi = node.x + node.w - margin - rw
        y_lo = node.y + margin
        y_hi = node.y + node.h - margin - rh
        if x_lo > x_hi:
            x_lo = x_hi = node.x + max(0, (node.w - rw) // 2)
        if y_lo > y_hi:
            y_lo = y_hi = node.y + max(0, (node.h - rh) // 2)

        rx = random.randint(x_lo, x_hi)
        ry = random.randint(y_lo, y_hi)
        rx = max(1, min(rx, _MAP_W - 1 - rw))
        ry = max(1, min(ry, _MAP_H - 1 - rh))

        for row in range(ry, ry + rh):
            for col in range(rx, rx + rw):
                if 0 <= row < _MAP_H and 0 <= col < _MAP_W:
                    grid[row][col] = '.'
                    room_floor[row][col] = True
        return rx, ry, rw, rh

    # ------------------------------------------------------------------
    # BSP corridor connection
    # ------------------------------------------------------------------

    def _connect_bsp(self, node: _BSPNode, grid: list[list[str]]) -> bool:
        """Recursively connect BSP siblings with L-shaped corridors.

        Returns True if any single corridor exceeded _MAX_CORRIDOR_NEW_TILES,
        which causes the entire attempt to be discarded."""
        if node.left is None or node.right is None:
            return False

        exceeded = self._connect_bsp(node.left, grid) or self._connect_bsp(node.right, grid)

        left_rooms = self._leaf_rooms(node.left)
        right_rooms = self._leaf_rooms(node.right)
        if not left_rooms or not right_rooms:
            return exceeded

        # Nearest room pair by boundary-to-boundary distance
        best_d = float('inf')
        best_r1 = left_rooms[0]
        best_r2 = right_rooms[0]
        for r1 in left_rooms:
            for r2 in right_rooms:
                d = _bdist(r1, r2)
                if d < best_d:
                    best_d, best_r1, best_r2 = d, r1, r2

        # Boundary points on each room facing the other room's center
        cx1 = best_r1[0] + best_r1[2] // 2
        cy1 = best_r1[1] + best_r1[3] // 2
        cx2 = best_r2[0] + best_r2[2] // 2
        cy2 = best_r2[1] + best_r2[3] // 2
        p1 = _bpoint(best_r1, cx2, cy2)
        p2 = _bpoint(best_r2, cx1, cy1)

        # Pick whichever L-orientation carves fewer new tiles
        tiles_hv = self._l_tiles(p1[0], p1[1], p2[0], p2[1], True)
        tiles_vh = self._l_tiles(p1[0], p1[1], p2[0], p2[1], False)
        new_hv = sum(
            1 for x, y in tiles_hv
            if 0 <= y < _MAP_H and 0 <= x < _MAP_W and grid[y][x] == '#'
        )
        new_vh = sum(
            1 for x, y in tiles_vh
            if 0 <= y < _MAP_H and 0 <= x < _MAP_W and grid[y][x] == '#'
        )
        tiles = tiles_hv if new_hv <= new_vh else tiles_vh
        new_count = min(new_hv, new_vh)

        for x, y in tiles:
            if 0 <= y < _MAP_H and 0 <= x < _MAP_W:
                grid[y][x] = '.'

        return exceeded or new_count > _MAX_CORRIDOR_NEW_TILES

    def _leaf_rooms(
        self, node: _BSPNode | None
    ) -> list[tuple[int, int, int, int]]:
        if node is None:
            return []
        if node.left is None and node.right is None:
            return [node.room] if node.room else []
        return self._leaf_rooms(node.left) + self._leaf_rooms(node.right)

    # ------------------------------------------------------------------
    # Path helpers
    # ------------------------------------------------------------------

    def _l_tiles(
        self, x1: int, y1: int, x2: int, y2: int, h_first: bool
    ) -> list[tuple[int, int]]:
        tx, ty = (x2, y1) if h_first else (x1, y2)
        seg1 = list(_straight(x1, y1, tx, ty))
        seg2 = list(_straight(tx, ty, x2, y2))
        return seg1 + seg2[1:]

    # ------------------------------------------------------------------
    # Tension room sealing (single entry point)
    # ------------------------------------------------------------------

    def _seal_tension_rooms(
        self,
        grid: list[list[str]],
        rooms: list[tuple[int, int, int, int]],
        sealed: set[RoomType] | None = None,
    ) -> bool:
        """Seal every room of the ``sealed`` types (default: tension) to one door; False when
        some vault stays open.

        A room is sealed through an entry that keeps every room reachable. When none does (a
        room the corridors pass through), the room swaps its type with the first plain room
        (empty or monster den; the largest first for a vault) that can be sealed; failing
        that it stays open.
        """
        kinds = sealed if sealed is not None else {RoomType.TENSION}
        vault_sealed = True
        for idx in sorted(self.room_types):
            rtype = self.room_types[idx]
            if rtype not in kinds or self._seal_room(grid, rooms, idx):
                continue
            plain = [
                i for i, t in self.room_types.items()
                if t in (RoomType.EMPTY, RoomType.MONSTER_DEN)
            ]
            random.shuffle(plain)
            if rtype == RoomType.VAULT:
                plain.sort(key=lambda i: rooms[i][2] * rooms[i][3], reverse=True)
            for other in plain:
                if self._seal_room(grid, rooms, other):
                    self.room_types[idx], self.room_types[other] = self.room_types[other], rtype
                    feature = self.special_features.pop(idx, None)
                    if feature is not None:
                        self.special_features[other] = feature
                    break
            else:
                if rtype == RoomType.VAULT:
                    vault_sealed = False
        return vault_sealed

    def _seal_room(
        self,
        grid: list[list[str]],
        rooms: list[tuple[int, int, int, int]],
        idx: int,
    ) -> bool:
        """Wall room ``idx``'s corridor entries but one, which becomes a door, if some
        choice keeps every room centre connected; True when sealed (or nothing to seal)."""
        rx, ry, rw, rh = rooms[idx]
        exterior: list[tuple[int, int]] = []
        for dx in range(rw):
            exterior.append((rx + dx, ry - 1))
            exterior.append((rx + dx, ry + rh))
        for dy in range(rh):
            exterior.append((rx - 1, ry + dy))
            exterior.append((rx + rw, ry + dy))

        entries = [
            (x, y) for (x, y) in exterior
            if 0 <= y < _MAP_H and 0 <= x < _MAP_W
            and grid[y][x] == '.'
            and not _in_room(x, y, rooms)
        ]
        if not entries:
            return True
        centres = [(ox + ow // 2, oy + oh // 2) for ox, oy, ow, oh in rooms]
        random.shuffle(entries)
        for door_x, door_y in entries:
            trial = [row[:] for row in grid]
            trial[door_y][door_x] = '+'
            for x, y in entries:
                if (x, y) != (door_x, door_y):
                    trial[y][x] = '#'
            reached = self._flood_fill(trial, *centres[0])
            if all(c in reached for c in centres):
                for y, row in enumerate(trial):
                    grid[y][:] = row
                return True
        return False

    # ------------------------------------------------------------------
    # Door placement
    # ------------------------------------------------------------------

    def _place_doors(
        self,
        grid: list[list[str]],
        rooms: list[tuple[int, int, int, int]],
    ) -> None:
        rate = self.theme.door_rate
        if rate <= 0:
            return
        for y in range(1, _MAP_H - 1):
            for x in range(1, _MAP_W - 1):
                if grid[y][x] != '.':
                    continue
                if _in_room(x, y, rooms):
                    continue
                if (
                    any(
                        _in_room(x + dx, y + dy, rooms)
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                    )
                    and random.random() < rate
                ):
                    grid[y][x] = '+'

    # ------------------------------------------------------------------
    # Content type assignment
    # ------------------------------------------------------------------

    def _assign_content_types(
        self,
        rooms: list[tuple[int, int, int, int]],
        dungeon_level: int,
    ) -> None:
        n = len(rooms)
        theme = self.theme

        def share(kind: RoomType, base: float) -> int:
            # The theme scales each base share; a zero weight removes the room type.
            weight = theme.room_share(kind.value)
            return 0 if weight <= 0 else max(1, round(n * base * weight))

        targets: dict[RoomType, int] = {
            RoomType.SHOP: min(1, max(0, round(n * 0.05 * theme.room_share('shop')))),
            RoomType.TENSION: share(RoomType.TENSION, 0.10),
            RoomType.TREASURE: share(RoomType.TREASURE, 0.15),
            RoomType.SPECIAL: share(RoomType.SPECIAL, 0.20),
            RoomType.EMPTY: share(RoomType.EMPTY, 0.20),
        }
        targets[RoomType.MONSTER_DEN] = max(1, n - sum(targets.values()))

        # Normalise total to exactly n rooms
        total = sum(targets.values())
        diff = n - total
        for adjust_type in (RoomType.EMPTY, RoomType.MONSTER_DEN, RoomType.SPECIAL):
            if diff == 0:
                break
            if diff > 0:
                targets[adjust_type] += diff
                diff = 0
            elif targets[adjust_type] > 1:
                cut = min(-diff, targets[adjust_type] - 1)
                targets[adjust_type] -= cut
                diff += cut

        assignment: list[RoomType] = []
        for t, c in targets.items():
            assignment.extend([t] * c)
        # Pad or trim if rounding left a mismatch
        while len(assignment) < n:
            assignment.append(RoomType.EMPTY)
        assignment = assignment[:n]
        random.shuffle(assignment)

        # Demote SHOP to EMPTY if the room is too small (min 5×4)
        for i, (room, rtype) in enumerate(zip(rooms, assignment)):
            if rtype == RoomType.SHOP and (room[2] < 5 or room[3] < 4):
                assignment[i] = RoomType.EMPTY

        self.room_types = {i: t for i, t in enumerate(assignment)}
        self.has_tension_room = RoomType.TENSION in self.room_types.values()

        # Assign one special feature per SPECIAL room
        self.special_features = {}
        has_altar = has_forge = False
        all_features = list(SpecialFeature)
        if dungeon_level < 4:
            all_features = [
                f for f in all_features
                if f not in (SpecialFeature.ALTAR, SpecialFeature.FORGE)
            ]

        for idx, rtype in self.room_types.items():
            if rtype != RoomType.SPECIAL:
                continue
            cands = [f for f in all_features]
            if has_altar:
                cands = [f for f in cands if f != SpecialFeature.ALTAR]
            if has_forge:
                cands = [f for f in cands if f != SpecialFeature.FORGE]
            if not cands:
                cands = [
                    SpecialFeature.FOUNTAIN,
                    SpecialFeature.HERB_CLUSTER,
                    SpecialFeature.TRAP_CLUSTER,
                ]
            weights = [theme.feature_weight(f.value) for f in cands]
            if all(w == 1.0 for w in weights):
                feat = random.choice(cands)
            elif sum(weights) > 0:
                feat = random.choices(cands, weights=weights)[0]
            else:
                feat = random.choice(cands)
            self.special_features[idx] = feat
            if feat == SpecialFeature.ALTAR:
                has_altar = True
            elif feat == SpecialFeature.FORGE:
                has_forge = True

    # ------------------------------------------------------------------
    # Special feature tile placement
    # ------------------------------------------------------------------

    def _place_special_features(
        self,
        grid: list[list[str]],
        rooms: list[tuple[int, int, int, int]],
    ) -> None:
        for idx, feat in self.special_features.items():
            rx, ry, rw, rh = rooms[idx]
            tile = _FEATURE_TILE[feat]

            if feat in (SpecialFeature.HERB_CLUSTER, SpecialFeature.TRAP_CLUSTER):
                count = (
                    random.randint(2, 3)
                    if feat == SpecialFeature.TRAP_CLUSTER
                    else random.randint(2, 4)
                )
                cands = [
                    (rx + dx, ry + dy)
                    for dy in range(rh)
                    for dx in range(rw)
                    if grid[ry + dy][rx + dx] == '.'
                ]
                random.shuffle(cands)
                for cx, cy in cands[:count]:
                    grid[cy][cx] = tile
            else:
                cx, cy = rx + rw // 2, ry + rh // 2
                if grid[cy][cx] == '.':
                    grid[cy][cx] = tile

    # ------------------------------------------------------------------
    # Caves: cellular automata, chambers as rooms
    # ------------------------------------------------------------------

    def _attempt_caves(
        self,
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]]] | None:
        """A cellular-automata cave: random fill, smoothing, the largest open region kept.

        Its "rooms" are rectangular chambers of solid floor inside the cave (stairs, content
        and room lighting use them); everything else is open cave passage.
        """
        grid: list[list[str]] = [['#'] * _MAP_W for _ in range(_MAP_H)]
        for y in range(1, _MAP_H - 1):
            for x in range(1, _MAP_W - 1):
                if random.random() >= _CAVE_WALL_CHANCE:
                    grid[y][x] = '.'
        for _ in range(_CAVE_SMOOTHING):
            grid = _smooth_cave(grid)

        regions = _floor_regions(grid)
        if not regions:
            return None
        keep = max(regions, key=len)
        for y in range(_MAP_H):
            for x in range(_MAP_W):
                if grid[y][x] == '.' and (x, y) not in keep:
                    grid[y][x] = '#'
        interior = (_MAP_W - 2) * (_MAP_H - 2)
        if not _CAVE_MIN_FLOOR <= len(keep) / interior <= _CAVE_MAX_FLOOR:
            return None

        rooms = _cave_chambers(grid)
        if len(rooms) < _CAVE_MIN_CHAMBERS:
            return None
        return grid, rooms

    # ------------------------------------------------------------------
    # Maze: a braided perfect maze with a few rooms cut into it
    # ------------------------------------------------------------------

    def _attempt_maze(
        self,
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]]] | None:
        """A maze over the odd-coordinate cells (depth-first carving), braided with a few
        loops, then rooms on odd coordinates cut into it. Carving rooms only opens more
        floor, so the maze stays connected."""
        grid: list[list[str]] = [['#'] * _MAP_W for _ in range(_MAP_H)]
        cols = range(1, _MAP_W - 1, 2)
        rows = range(1, _MAP_H - 1, 2)
        start = (random.choice(cols), random.choice(rows))
        grid[start[1]][start[0]] = '.'
        stack = [start]
        while stack:
            x, y = stack[-1]
            nexts = [
                (x + dx, y + dy) for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2))
                if 1 <= x + dx < _MAP_W - 1 and 1 <= y + dy < _MAP_H - 1
                and grid[y + dy][x + dx] == '#'
            ]
            if not nexts:
                stack.pop()
                continue
            nx, ny = random.choice(nexts)
            grid[(y + ny) // 2][(x + nx) // 2] = '.'
            grid[ny][nx] = '.'
            stack.append((nx, ny))

        # Braid: knock out some of the walls left between two cells
        for y in range(1, _MAP_H - 1):
            for x in range(1, _MAP_W - 1):
                if grid[y][x] != '#' or (x % 2) == (y % 2):
                    continue
                between = ((x - 1, y), (x + 1, y)) if x % 2 == 0 else ((x, y - 1), (x, y + 1))
                if all(grid[by][bx] == '.' for bx, by in between) and random.random() < _MAZE_BRAID:
                    grid[y][x] = '.'

        rooms: list[tuple[int, int, int, int]] = []
        for _ in range(_MAZE_ROOM_TRIES):
            if len(rooms) >= _MAZE_ROOMS:
                break
            rw = random.choice((3, 5, 7))
            rh = random.choice((3, 5))
            rx = random.randrange(1, _MAP_W - 1 - rw, 2)
            ry = random.randrange(1, _MAP_H - 1 - rh, 2)
            # Keep at least one maze cell between rooms
            if any(
                rx - 2 < ox + ow and ox - 2 < rx + rw and ry - 2 < oy + oh and oy - 2 < ry + rh
                for ox, oy, ow, oh in rooms
            ):
                continue
            for y in range(ry, ry + rh):
                for x in range(rx, rx + rw):
                    grid[y][x] = '.'
            rooms.append((rx, ry, rw, rh))
        if len(rooms) < _MAZE_MIN_ROOMS:
            return None
        return grid, rooms

    # ------------------------------------------------------------------
    # Vault level
    # ------------------------------------------------------------------

    def _make_vault(self, rooms: list[tuple[int, int, int, int]]) -> None:
        """Retag the largest room as the vault (sealed to one door, guarded, full of loot)."""
        if not rooms:
            return
        idx = max(range(len(rooms)), key=lambda i: (rooms[i][2] * rooms[i][3], -i))
        self.room_types[idx] = RoomType.VAULT
        self.special_features.pop(idx, None)
        self.has_tension_room = RoomType.TENSION in self.room_types.values()

    # ------------------------------------------------------------------
    # Connectivity validation
    # ------------------------------------------------------------------

    def _flood_fill(
        self, grid: list[list[str]], sx: int, sy: int
    ) -> set[tuple[int, int]]:
        walkable = _WALKABLE
        visited: set[tuple[int, int]] = set()
        if not (0 <= sx < _MAP_W and 0 <= sy < _MAP_H):
            return visited
        if grid[sy][sx] not in walkable:
            return visited
        q: deque[tuple[int, int]] = deque([(sx, sy)])
        visited.add((sx, sy))
        while q:
            x, y = q.popleft()
            for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                nx, ny = x + dx, y + dy
                if (
                    0 <= nx < _MAP_W
                    and 0 <= ny < _MAP_H
                    and (nx, ny) not in visited
                    and grid[ny][nx] in walkable
                ):
                    visited.add((nx, ny))
                    q.append((nx, ny))
        return visited

    # ------------------------------------------------------------------
    # Fallback: 4-column × 2-row grid (8 rooms, always valid)
    # ------------------------------------------------------------------

    def _minimal_fallback(
        self,
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]]]:
        grid: list[list[str]] = [['#'] * _MAP_W for _ in range(_MAP_H)]
        rooms: list[tuple[int, int, int, int]] = []
        cols, row_count = 4, 2
        cell_w = _MAP_W // cols  # 20
        cell_h = _MAP_H // row_count  # 11

        for row in range(row_count):
            for col in range(cols):
                rx = col * cell_w + cell_w // 2 - 2
                ry = row * cell_h + cell_h // 2 - 1
                rw, rh = 4, 3
                rx = max(1, min(rx, _MAP_W - rw - 1))
                ry = max(1, min(ry, _MAP_H - rh - 1))
                for y in range(ry, ry + rh):
                    for x in range(rx, rx + rw):
                        grid[y][x] = '.'
                rooms.append((rx, ry, rw, rh))

        # Horizontal corridors within each row
        for row in range(row_count):
            for col in range(cols - 1):
                r1 = rooms[row * cols + col]
                r2 = rooms[row * cols + col + 1]
                for x, y in self._l_tiles(
                    r1[0] + r1[2] // 2, r1[1] + r1[3] // 2,
                    r2[0] + r2[2] // 2, r2[1] + r2[3] // 2,
                    True,
                ):
                    if 0 <= y < _MAP_H and 0 <= x < _MAP_W:
                        grid[y][x] = '.'

        # Vertical corridors between rows
        for col in range(cols):
            r1 = rooms[col]
            r2 = rooms[cols + col]
            for x, y in self._l_tiles(
                r1[0] + r1[2] // 2, r1[1] + r1[3] // 2,
                r2[0] + r2[2] // 2, r2[1] + r2[3] // 2,
                False,
            ):
                if 0 <= y < _MAP_H and 0 <= x < _MAP_W:
                    grid[y][x] = '.'

        return grid, rooms

    def _make_boss_arena(self, idx: int) -> None:
        """Retag room ``idx`` as the boss arena (no special feature, no stairs)."""
        self.room_types[idx] = RoomType.BOSS_ARENA
        self.special_features.pop(idx, None)
        self.has_tension_room = RoomType.TENSION in self.room_types.values()
        self.boss_room_idx = idx

    def _fallback_level(
        self, player: Entity, final_level: bool = False
    ) -> tuple[list[list[str]], list[tuple[int, int, int, int]], int, int, int, int]:
        grid, rooms = self._minimal_fallback()
        self.room_types = {i: RoomType.EMPTY for i in range(len(rooms))}
        self.special_features = {}
        self.has_tension_room = False

        up_room, dn_room = rooms[0], rooms[-1]
        up_x = up_room[0] + up_room[2] // 2
        up_y = up_room[1] + up_room[3] // 2
        dn_x = dn_room[0] + dn_room[2] // 2
        dn_y = dn_room[1] + dn_room[3] // 2
        grid[up_y][up_x] = '<'
        if final_level:
            self._make_boss_arena(len(rooms) - 1)
        else:
            grid[dn_y][dn_x] = '>'

        player.x, player.y = up_x, up_y
        self.map = grid
        self.rooms = rooms
        return grid, rooms, up_x, up_y, dn_x, dn_y


# ------------------------------------------------------------------
# Module-level helpers (shared by map_generator and tests)
# ------------------------------------------------------------------

def _straight(x1: int, y1: int, x2: int, y2: int) -> Iterator[tuple[int, int]]:
    if x1 == x2:
        step = 1 if y2 >= y1 else -1
        for y in range(y1, y2 + step, step):
            yield x1, y
    else:
        step = 1 if x2 >= x1 else -1
        for x in range(x1, x2 + step, step):
            yield x, y1


def _in_room(x: int, y: int, rooms: list[tuple[int, int, int, int]]) -> bool:
    return any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in rooms)


def _bpoint(
    room: tuple[int, int, int, int], tx: int, ty: int
) -> tuple[int, int]:
    rx, ry, rw, rh = room
    return max(rx, min(rx + rw - 1, tx)), max(ry, min(ry + rh - 1, ty))


def _bdist(
    r1: tuple[int, int, int, int], r2: tuple[int, int, int, int]
) -> float:
    x1, y1, w1, h1 = r1
    x2, y2, w2, h2 = r2
    hg = max(0, x2 - (x1 + w1), x1 - (x2 + w2))
    vg = max(0, y2 - (y1 + h1), y1 - (y2 + h2))
    return float(hg + vg)


def _smooth_cave(grid: list[list[str]]) -> list[list[str]]:
    """One cellular-automata pass: a tile with 5+ wall neighbours (the map edge counts as
    wall) becomes wall, one with 3 or fewer becomes floor, 4 keeps it. The border stays wall."""
    out = [row[:] for row in grid]
    for y in range(1, _MAP_H - 1):
        for x in range(1, _MAP_W - 1):
            walls = sum(
                1 for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                if (dx or dy) and grid[y + dy][x + dx] == '#'
            )
            if walls >= 5:
                out[y][x] = '#'
            elif walls <= 3:
                out[y][x] = '.'
    return out


def _floor_regions(grid: list[list[str]]) -> list[set[tuple[int, int]]]:
    """The 4-connected regions of '.' tiles."""
    seen: set[tuple[int, int]] = set()
    regions: list[set[tuple[int, int]]] = []
    for y in range(_MAP_H):
        for x in range(_MAP_W):
            if grid[y][x] != '.' or (x, y) in seen:
                continue
            region = {(x, y)}
            seen.add((x, y))
            q: deque[tuple[int, int]] = deque([(x, y)])
            while q:
                cx, cy = q.popleft()
                for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    nx, ny = cx + dx, cy + dy
                    if (
                        0 <= nx < _MAP_W and 0 <= ny < _MAP_H
                        and grid[ny][nx] == '.' and (nx, ny) not in seen
                    ):
                        seen.add((nx, ny))
                        region.add((nx, ny))
                        q.append((nx, ny))
            regions.append(region)
    return regions


def _cave_chambers(grid: list[list[str]]) -> list[tuple[int, int, int, int]]:
    """Up to _CAVE_MAX_CHAMBERS rects of solid floor, largest first (ties at random), with
    at least _CAVE_CHAMBER_GAP tiles between any two."""
    # Prefix sums of wall tiles: a rect is all floor when its wall count is 0.
    acc = [[0] * (_MAP_W + 1) for _ in range(_MAP_H + 1)]
    for y in range(_MAP_H):
        for x in range(_MAP_W):
            acc[y + 1][x + 1] = (
                acc[y][x + 1] + acc[y + 1][x] - acc[y][x] + (grid[y][x] != '.')
            )

    def walls(x: int, y: int, w: int, h: int) -> int:
        return acc[y + h][x + w] - acc[y][x + w] - acc[y + h][x] + acc[y][x]

    candidates = [
        (x, y, w, h)
        for w in range(_CAVE_CHAMBER_W[0], _CAVE_CHAMBER_W[1] + 1)
        for h in range(_CAVE_CHAMBER_H[0], _CAVE_CHAMBER_H[1] + 1)
        for y in range(1, _MAP_H - h)
        for x in range(1, _MAP_W - w)
        if walls(x, y, w, h) == 0
    ]
    random.shuffle(candidates)
    candidates.sort(key=lambda r: r[2] * r[3], reverse=True)
    chambers: list[tuple[int, int, int, int]] = []
    for x, y, w, h in candidates:
        if len(chambers) >= _CAVE_MAX_CHAMBERS:
            break
        gap = _CAVE_CHAMBER_GAP
        if any(
            x - gap < ox + ow and ox - gap < x + w and y - gap < oy + oh and oy - gap < y + h
            for ox, oy, ow, oh in chambers
        ):
            continue
        chambers.append((x, y, w, h))
    return chambers

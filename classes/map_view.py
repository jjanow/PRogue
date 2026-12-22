"""Compose the player-visible map in viewport cells for any display."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from typing import TYPE_CHECKING, NamedTuple

from classes.dungeon_themes import get_theme
from classes.item import SEAL_SHARD_MATERIAL, Equipment, Item
from classes.item_loader import is_artifact
from classes.monster_loader import find_template
from classes.overworld import (
    BADLANDS_TILE, BRIDGE_TILE as WORLD_BRIDGE_TILE, DEEP_WATER_TILE, DUNGEON_TILE, FOREST_TILE, HILL_TILE,
    ICE_TILE, JUNGLE_TILE, MARSH_TILE, MOUNTAIN_TILE, PEAK_TILE, RIVER_TILE, ROAD_TILE, SAND_TILE, SAVANNA_TILE,
    SCRUB_TILE, SNOW_TILE, TAIGA_TILE, TOWN_TILE, TREE_TILE, TUNDRA_TILE, WATER_TILE,
)
from classes.shop import SHOP_CONFIG, SHOPKEEPER_TILE
from classes.targeting import blocking_tiles, enemy_seen, health_colour, project_path, shows_asleep
from classes.town import BANK_TILE, BOARD_TILE, BRIDGE_TILE, COUNTER_TILE, INDOOR_FLOOR
from classes.training import TRAINERS
from classes.world_tiles import CORNERS, GROUND, RAISED, SIDES, world_tile_ids

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game


@dataclass(frozen=True, slots=True)
class Appearance:
    """A semantic tile with the glyph and style used for text fallback.

    ``ground`` lists the tiles beneath transparent art, bottom first, and ``overlays`` those drawn
    on top. Both share ``dim`` and only matter to tile art: a terminal shows the one glyph."""

    tile_id: str
    glyph: str
    colour_pair: int | None = 1
    dim: bool = False
    bold: bool = False
    reverse: bool = False
    monster_name: str | None = None
    monster_family: str | None = None
    ground: tuple[str, ...] = ()
    overlays: tuple[str, ...] = ()


class MapCell(NamedTuple):
    """One drawn cell. A named tuple: a snapshot builds one per tile every frame, and a
    frozen dataclass is several times slower to construct."""

    x: int
    y: int
    appearance: Appearance


@dataclass(frozen=True, slots=True)
class Viewport:
    """The visible map rectangle and its origin within the requested viewport."""

    map_x: int
    map_y: int
    x: int
    y: int
    width: int
    height: int

    @classmethod
    def for_map(cls, width: int, height: int, map_width: int, map_height: int,
                player_x: int, player_y: int) -> Viewport:
        width, height = max(0, width), max(0, height)
        return cls(
            max(0, min(player_x - width // 2, map_width - width)),
            max(0, min(player_y - height // 2, map_height - height)),
            max(0, (width - map_width) // 2),
            max(0, (height - map_height) // 2),
            min(width, map_width), min(height, map_height),
        )

    def position(self, map_x: int, map_y: int) -> tuple[int, int] | None:
        dx, dy = map_x - self.map_x, map_y - self.map_y
        if 0 <= dx < self.width and 0 <= dy < self.height:
            return self.x + dx, self.y + dy
        return None


@dataclass(frozen=True, slots=True)
class MapView:
    """A snapshot. Draw cells in order, starting with terrain and ending with overlays."""

    viewport: Viewport
    cells: tuple[MapCell, ...]


# The map stores letters for much of the terrain; monsters use letters too, so the screen shows
# punctuation, and colour tells related terrain apart. Pairs 3 and 8 look the same in a terminal,
# and so do 6 and 9. Only sites keep their letter.
_WORLD_TERRAIN = {
    '.': Appearance('world.grass', '.', 3),
    SCRUB_TILE: Appearance('world.scrub', '"', 3),
    SAVANNA_TILE: Appearance('world.savanna', "'", 4),
    TUNDRA_TILE: Appearance('world.tundra', "'", 6),
    SNOW_TILE: Appearance('world.snow', '.', 1, bold=True),
    ICE_TILE: Appearance('world.ice', '_', 6),
    SAND_TILE: Appearance('world.sand', '.', 4),
    BADLANDS_TILE: Appearance('world.badlands', '.', 2),
    MARSH_TILE: Appearance('world.marsh', '~', 3),
    FOREST_TILE: Appearance('world.forest', '%', 8),
    TREE_TILE: Appearance('world.tree', '%', 8, bold=True),
    JUNGLE_TILE: Appearance('world.jungle', '%', 4),
    TAIGA_TILE: Appearance('world.taiga', '%', 6),
    HILL_TILE: Appearance('world.hill', '^', 3),
    MOUNTAIN_TILE: Appearance('world.mountain', '#'),
    PEAK_TILE: Appearance('world.peak', '^', 1, bold=True),
    WATER_TILE: Appearance('world.water', '~', 9),
    DEEP_WATER_TILE: Appearance('world.deep_water', '~', 5),
    RIVER_TILE: Appearance('world.river', '~', 5, bold=True),
    ROAD_TILE: Appearance('world.road', ':', 6),
    WORLD_BRIDGE_TILE: Appearance('world.bridge', '-', 6),
    TOWN_TILE: Appearance('world.town', 'M', 6, bold=True),
    DUNGEON_TILE: Appearance('world.dungeon', 'O', 4, bold=True),
}
_LOCAL_TERRAIN = {
    '.': ('.', 'floor', 1, False),
    '+': ('+', 'door.closed', 6, False),
    '/': ('/', 'door.open', 6, False),
    'T': ('T', 'tree', 8, False),
    SHOPKEEPER_TILE: (SHOPKEEPER_TILE, 'shopkeeper', 4, True),
}
_TOWN_TERRAIN = {
    BOARD_TILE: (BOARD_TILE, 'quest_board', 6, True),
    BANK_TILE: (BANK_TILE, 'bank', 6, True),
    BRIDGE_TILE: (BRIDGE_TILE, 'bridge', 6, False),
    COUNTER_TILE: (COUNTER_TILE, 'counter', 6, False),
    INDOOR_FLOOR: ('.', 'indoor_floor', 1, False),
    '<': ('<', 'gate', 1, False),
    '>': ('>', 'dungeon_entrance', 1, False),
    '~': ('~', 'water', 9, False),
}
_DUNGEON_TERRAIN = {
    '<': ('<', 'stair.up', 1, False),
    '>': ('>', 'stair.down', 1, False),
    'A': ('A', 'altar', 1, False),
    '~': ('~', 'fountain', 9, False),
    'f': ('f', 'forge', 1, False),
    'b': ('b', 'herb_bush', 1, False),
    '^': ('^', 'trap_marker', 1, False),
}
_UNEXPLORED = Appearance('unexplored', ' ', None)


def _terrain_at(game: Game, x: int, y: int, wall_pair: int, theme: str) -> Appearance:
    if not game.explored[y][x]:
        return _UNEXPLORED
    glyph = game.map[y][x]
    context = 'town' if game.in_town else 'dungeon'
    locked = glyph == '+' and (x, y) in game.locked_doors
    shop = game.shops.get((x, y)) if glyph == SHOPKEEPER_TILE and game.shops else None
    return _terrain_appearance(context, glyph, locked, wall_pair, theme, game.visible[y][x],
                               shop.kind_id if shop is not None else '')


@lru_cache(maxsize=1024)
def _terrain_appearance(context: str, glyph: str, locked: bool, wall_pair: int, theme: str,
                        visible: bool, shop: str = '') -> Appearance:
    """One shared appearance per terrain look; a map has only a few dozen, drawn every frame.

    Dungeon walls carry the level's theme (``dungeon.wall.caves``) so a tileset can give a theme
    its own wall and fall back to ``dungeon.wall``. A shopkeeper carries its shop kind
    (``town.shopkeeper.armorer``), falling back to ``town.shopkeeper``."""
    if glyph == '#':
        wall = f'{context}.wall.{theme}' if context == 'dungeon' and theme else f'{context}.wall'
        appearance = Appearance(wall, glyph, wall_pair)
    elif locked:
        appearance = Appearance(f'{context}.door.locked', glyph, 4)
    else:
        palette = _TOWN_TERRAIN if context == 'town' else _DUNGEON_TERRAIN
        symbol, kind, pair, bold = palette.get(glyph) or _LOCAL_TERRAIN.get(glyph, (glyph, 'unknown', 1, False))
        tile_id = f'{context}.{kind}.{shop}' if shop and glyph == SHOPKEEPER_TILE else f'{context}.{kind}'
        appearance = Appearance(tile_id, symbol, pair, bold=bold)
    return appearance if visible else replace(appearance, dim=True)


def _world_glyphs(names: tuple[str, ...]) -> tuple[str, ...]:
    ids = {appearance.tile_id: glyph for glyph, appearance in _WORLD_TERRAIN.items()}
    return tuple(ids[f'world.{name}'] for name in names)


_UNKNOWN = ' '  # An unexplored tile, or one off the map, as a neighbour.
_WATERS = frozenset({WATER_TILE, DEEP_WATER_TILE})
_NOT_LAND = _WATERS | {RIVER_TILE, WORLD_BRIDGE_TILE, _UNKNOWN}
_OPEN = frozenset(_world_glyphs(GROUND)) - _WATERS
_RAISED = frozenset(_world_glyphs(RAISED))
# Dry open terrain that raised tiles can stand on, in the order that settles a draw.
_DRY_GROUND = tuple(glyph for glyph in _world_glyphs(GROUND) if glyph not in _WATERS)
_ROAD_LINKS = frozenset({ROAD_TILE, WORLD_BRIDGE_TILE, TOWN_TILE, DUNGEON_TILE})
_RIVER_LINKS = _WATERS | {RIVER_TILE, WORLD_BRIDGE_TILE}
_CONNECTED = frozenset({ROAD_TILE, RIVER_TILE, WORLD_BRIDGE_TILE})
_SITES = frozenset({TOWN_TILE, DUNGEON_TILE})
_ROADS = frozenset({ROAD_TILE, WORLD_BRIDGE_TILE})
# Where each neighbour sits in the nine characters around a tile, read row by row.
_AROUND = {'nw': 0, 'n': 1, 'ne': 2, 'w': 3, 'e': 5, 'sw': 6, 's': 7, 'se': 8}
# How far to look for the ground beneath a raised tile, such as one deep inside a mountain range.
_GROUND_REACH = 4


@lru_cache(maxsize=1 << 15)
def _variant(x: int, y: int) -> int:
    """Which look open terrain has at (x, y): 0 (plain) three times in four, else 1 or 2."""
    mixed = (x * 374761393 + y * 668265263) & 0xffffffff
    mixed = ((mixed ^ (mixed >> 13)) * 1274126177) & 0xffffffff
    return {0: 1, 1: 2}.get((mixed ^ (mixed >> 16)) % 8, 0)


@lru_cache(maxsize=4096)
def _common_ground(area: str) -> str:
    """The tile ID of the commonest dry open terrain in ``area``, or '' when it has none."""
    glyph = max(_DRY_GROUND, key=area.count)
    return _WORLD_TERRAIN[glyph].tile_id if glyph in area else ''


def _links(around: str, to: frozenset[str]) -> str:
    return ''.join(side for side in SIDES if around[_AROUND[side]] in to)


def _shores(around: str) -> tuple[str, ...]:
    """The shore overlays of a water tile: its land sides, and corners where only the diagonal is land.
    A corner beside a river mouth is left open, or its sand would block the river."""
    mouths = {side for side in SIDES if around[_AROUND[side]] in (RIVER_TILE, WORLD_BRIDGE_TILE)}
    land = {side for side, index in _AROUND.items() if around[index] not in _NOT_LAND}
    return tuple(f'world.shore.{side}' for side in (*SIDES, *CORNERS)
                 if side in land and (len(side) == 1 or (land | mouths).isdisjoint(side)))


def _bridge(around: str, ground: str) -> tuple[str, tuple[str, ...]]:
    """The direction a bridge is walked (``ew`` or ``ns``) and what it lies on."""
    walked, wet = _links(around, _ROAD_LINKS), _links(around, _WATERS | {RIVER_TILE})

    def eastward(sides: str) -> int:
        return sum(1 if side in 'ew' else -1 for side in sides)

    direction = 'ew' if (eastward(walked) or -eastward(wet)) >= 0 else 'ns'
    across = 'ns' if direction == 'ew' else 'ew'
    below = {around[_AROUND[side]] for side in wet if side in across} or {around[_AROUND[side]] for side in wet}
    if below and RIVER_TILE not in below:
        water = WATER_TILE if WATER_TILE in below else DEEP_WATER_TILE
        return direction, (_WORLD_TERRAIN[water].tile_id, *_shores(around))
    return direction, (ground, f'world.river.{wet if len(wet) > 1 else across}')


@lru_cache(maxsize=8192)
def _world_appearance(glyph: str, visible: bool, variant: int = 0, around: str = '', ground: str = '',
                      site: str = '') -> Appearance:
    """One shared appearance per overworld look. ``around`` holds the explored terrain of the nine
    tiles centred on this one, given only for terrain whose look depends on it."""
    base = _WORLD_TERRAIN.get(glyph) or Appearance('world.unknown', glyph)
    tile_id, below, overlays = base.tile_id, (ground,) if ground else (), ()
    if glyph in _SITES:
        tile_id = f'{tile_id}.{site}' if site else tile_id
        road = _links(around, _ROADS)
        below = (*below, f'world.road.{road}') if road else below
    elif variant:
        tile_id = f'{tile_id}.v{variant}'
    elif glyph == WORLD_BRIDGE_TILE:
        direction, below = _bridge(around, ground)
        tile_id = f'{tile_id}.{direction}'
    elif glyph in (ROAD_TILE, RIVER_TILE):
        sides = _links(around, _ROAD_LINKS if glyph == ROAD_TILE else _RIVER_LINKS)
        tile_id = f'{tile_id}.{sides}' if sides else tile_id
    if glyph in _WATERS:
        overlays = _shores(around)
    return replace(base, tile_id=tile_id, dim=not visible, ground=below, overlays=overlays)


def _site_kind(game: Game, glyph: str, x: int, y: int) -> str:
    """What sets the site at (x, y) apart: the home town, the main dungeon or a dungeon's theme."""
    site = game.world.at((x, y))
    if site is None or (site.kind == 'town') != (glyph == TOWN_TILE):
        return ''
    if site.kind == 'town':
        return 'home' if site.id == game.world.town_id else ''
    return 'primary' if site.id == game.world.primary_dungeon else site.theme or ''


def _world_cells(game: Game, view: Viewport) -> list[MapCell]:
    """The overworld in the viewport. Neighbours count only once explored, so the way a road
    bends or a shore runs never gives away land the player has not seen."""
    reach = _GROUND_REACH
    map_height, map_width = len(game.map), len(game.map[0])
    first, last = max(0, view.map_x - reach), min(map_width, view.map_x + view.width + reach)
    left = _UNKNOWN * (first - view.map_x + reach)
    right = _UNKNOWN * (view.map_x + view.width + reach - last)
    blank = _UNKNOWN * (view.width + 2 * reach)
    known = [
        left + ''.join([glyph if seen else _UNKNOWN for glyph, seen in
                        zip(game.map[y][first:last], game.explored[y][first:last])]) + right
        if 0 <= y < map_height else blank
        for y in range(view.map_y - reach, view.map_y + view.height + reach)
    ]
    cells: list[MapCell] = []
    for dy in range(view.height):
        row, y = dy + reach, view.map_y + dy
        above, here, under, lit = known[row - 1], known[row], known[row + 1], game.visible[y]
        for dx in range(view.width):
            col, x = dx + reach, view.map_x + dx
            glyph = here[col]
            if glyph == _UNKNOWN:
                appearance = _UNEXPLORED
            elif glyph in _OPEN:
                appearance = _world_appearance(glyph, bool(lit[x]), _variant(x, y))
            else:
                around = above[col - 1:col + 2] + here[col - 1:col + 2] + under[col - 1:col + 2]
                ground = site = ''
                if glyph in _RAISED:
                    ground = _common_ground(around)
                    for size in range(2, reach + 1):
                        if ground:
                            break
                        ground = _common_ground(''.join(
                            [line[col - size:col + size + 1] for line in known[row - size:row + size + 1]]))
                    ground = ground or 'world.grass'
                    if glyph in _SITES:
                        site = _site_kind(game, glyph, x, y)
                    if glyph not in _CONNECTED and glyph not in _SITES:
                        around = ''  # Only the ground depends on the neighbours: share the entry.
                variant = _variant(x, y) if glyph in _WATERS else 0
                appearance = _world_appearance(glyph, bool(lit[x]), variant, around, ground, site)
            cells.append(MapCell(view.x + dx, view.y + dy, appearance))
    return cells


ITEM_ICONS = {
    'weapon': '/',
    'missile weapon': '}',
    'helmet': '^',
    'armor': '[',
    'cloak': 'B',
    'shield': ')',
    'boots': '(',
    'bracers': '|',
    'gauntlets': ']',
    'girdle': ':',
    'amulet': '"',
    'ring (right)': '=',
    'ring (left)': '=',
}
ARTIFACT_ICON = '&'
BOOK_ICON = '?'
AMMO_ICON = '{'
CONSUMABLE_ICONS = {
    'potion': '!',
    'drink': '!',
    'scroll': '?',
    'book': BOOK_ICON,
    'food': ',',
    'herb': ';',
    'gold': '$',
}
ITEM_COLOUR_PAIR = 4
BOOK_COLOUR_PAIR = 6
TRAP_GLYPH = '^'


def item_appearance(item: Item) -> Appearance:
    """Use only the broad category apparent from the floor glyph."""
    material = item.material_type or ''
    pair = BOOK_COLOUR_PAIR if material == 'book' and not isinstance(item, Equipment) else ITEM_COLOUR_PAIR
    if is_artifact(item) or (material == SEAL_SHARD_MATERIAL and not isinstance(item, Equipment)):
        return Appearance('item.artifact', ARTIFACT_ICON, pair)
    if isinstance(item, Equipment):
        slot = 'ring' if item.slot in ('ring (right)', 'ring (left)', 'ring') else item.slot
        kind = slot.replace(' ', '_') if item.slot in ITEM_ICONS or slot == 'ring' else 'equipment'
        return Appearance(f'item.{kind}', ITEM_ICONS.get(item.slot, '?'), pair)
    if item.is_ammo:
        return Appearance('item.ammo', AMMO_ICON, pair)
    kind = material if material in CONSUMABLE_ICONS else 'other'
    return Appearance(f'item.{kind}', CONSUMABLE_ICONS.get(material, '!'), pair)


@lru_cache(maxsize=256)
def monster_family(name: str) -> str | None:
    """The archetype of the monster template called ``name`` (``None`` for an unknown name)."""
    template = find_template(name)
    return template.archetype if template is not None else None


def tile_ids() -> frozenset[str]:
    """Every tile ID ``snapshot_map`` can emit, apart from per-monster keys and theme walls."""
    ids = {'player', 'npc', 'monster', 'trap.found', 'target.path', 'target.cursor', 'unexplored',
           'world.unknown', 'world.monster', 'item.artifact', 'item.ammo', 'item.equipment', 'item.other', 'item.ring'}
    ids |= world_tile_ids()
    for context, palette in (('town', _TOWN_TERRAIN), ('dungeon', _DUNGEON_TERRAIN)):
        ids.update({f'{context}.wall', f'{context}.door.locked', f'{context}.unknown'})
        ids.update(f'{context}.{kind}' for _, kind, _, _ in (*palette.values(), *_LOCAL_TERRAIN.values()))
        ids.update(f'{context}.shopkeeper.{shop}' for shop in SHOP_CONFIG.kinds)
    ids.update(f"item.{slot.replace(' ', '_')}" for slot in ITEM_ICONS if not slot.startswith('ring'))
    ids.update(f'item.{kind}' for kind in CONSUMABLE_ICONS)
    ids.update(f'npc.trainer.{trainer}' for trainer in TRAINERS)
    return frozenset(ids)


def targeting_path(game: Game) -> list[tuple[int, int]]:
    state = game.targeting if game.targeting_mode else None
    if state is None:
        return []
    return project_path(game.map, (game.player.x, game.player.y), (state.x, state.y),
                        blocking_tiles(game.in_overworld))


def targeted_enemy(game: Game) -> Entity | None:
    state = game.targeting if game.targeting_mode else None
    if state is None:
        return None
    origin = (game.player.x, game.player.y)
    return next((enemy for enemy in game.enemies
                 if (enemy.x, enemy.y) == (state.x, state.y) and enemy_seen(enemy, game.visible, origin)), None)


def snapshot_map(game: Game, width: int, height: int) -> MapView:
    """Read the map at the requested size in cells without advancing the game."""
    map_height = len(game.map)
    map_width = len(game.map[0]) if map_height else 0
    player = game.player
    origin = (player.x, player.y)
    view = Viewport.for_map(width, height, map_width, map_height, *origin)
    theme = get_theme('' if game.in_town else game.level_theme)
    wall_pair, theme_id = theme.wall_pair, ('' if game.in_town or not game.level_theme else theme.id)
    cells = _world_cells(game, view) if game.in_overworld else [
        MapCell(view.x + dx, view.y + dy, _terrain_at(game, view.map_x + dx, view.map_y + dy, wall_pair, theme_id))
        for dy in range(view.height) for dx in range(view.width)
    ]

    for trap in game.traps:
        pos = view.position(trap.x, trap.y)
        if pos is not None and not trap.hidden and game.explored[trap.y][trap.x]:
            cells.append(MapCell(*pos, Appearance('trap.found', TRAP_GLYPH, 7, dim=not game.visible[trap.y][trap.x])))

    for item in game.items:
        x, y = item.x, item.y
        if x is None or y is None or (pos := view.position(x, y)) is None:
            continue
        visible = game.visible[y][x]
        if visible or (item.seen and game.explored[y][x]):
            appearance = item_appearance(item)
            cells.append(MapCell(*pos, appearance if visible else replace(appearance, dim=True)))

    if game.in_town:
        for npc in game.town.npcs:
            pos = view.position(npc.x, npc.y)
            if pos is not None and game.visible[npc.y][npc.x]:
                tile_id = f'npc.trainer.{npc.trainer}' if npc.trainer else 'npc'
                cells.append(MapCell(*pos, Appearance(tile_id, npc.char, 6)))

    for enemy in game.enemies:
        pos = view.position(enemy.x, enemy.y)
        if pos is not None and enemy_seen(enemy, game.visible, origin):
            pair, bold = health_colour(enemy.health, enemy.max_health)
            appearance = Appearance('world.monster' if game.in_overworld else 'monster', enemy.char, pair, bold=bold,
                                    reverse=shows_asleep(enemy, player), monster_name=enemy.name,
                                    monster_family=monster_family(enemy.name))
            cells.append(MapCell(*pos, appearance))

    for enemy in game.tracked_enemies():
        if (pos := view.position(enemy.x, enemy.y)) is not None:
            cells.append(MapCell(*pos, Appearance('world.monster' if game.in_overworld else 'monster', enemy.char, 7, dim=True,
                                                  monster_name=enemy.name, monster_family=monster_family(enemy.name))))

    if (pos := view.position(*origin)) is not None:
        cells.append(MapCell(*pos, Appearance('player.world' if game.in_overworld else 'player', player.char, 2)))

    state = game.targeting if game.targeting_mode else None
    if state is not None:
        for x, y in targeting_path(game)[:-1]:
            if (pos := view.position(x, y)) is not None:
                cells.append(MapCell(*pos, Appearance('target.path', '*', 6)))
        if (pos := view.position(state.x, state.y)) is not None:
            glyph = next(cell.appearance.glyph for cell in reversed(cells) if (cell.x, cell.y) == pos)
            target = targeted_enemy(game)
            pair = 4 if target is None else health_colour(target.health, target.max_health)[0]
            cells.append(MapCell(*pos, Appearance('target.cursor', glyph, pair, reverse=True)))

    return MapView(view, tuple(cells))

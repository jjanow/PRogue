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
    BRIDGE_TILE as WORLD_BRIDGE_TILE, DUNGEON_TILE, FOREST_TILE, HILL_TILE, MARSH_TILE,
    MOUNTAIN_TILE, ROAD_TILE, SAND_TILE, TOWN_TILE, TREE_TILE, WATER_TILE,
)
from classes.shop import SHOP_CONFIG, SHOPKEEPER_TILE
from classes.targeting import enemy_seen, health_colour, project_path, shows_asleep
from classes.town import BANK_TILE, BOARD_TILE, BRIDGE_TILE, COUNTER_TILE, INDOOR_FLOOR

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game


@dataclass(frozen=True, slots=True)
class Appearance:
    """A semantic tile with the glyph and style used for text fallback."""

    tile_id: str
    glyph: str
    colour_pair: int | None = 1
    dim: bool = False
    bold: bool = False
    reverse: bool = False
    monster_name: str | None = None
    monster_family: str | None = None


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


_WORLD_TERRAIN = {
    '.': Appearance('world.grass', '.'),
    TOWN_TILE: Appearance('world.town', TOWN_TILE, 6, bold=True),
    DUNGEON_TILE: Appearance('world.dungeon', DUNGEON_TILE, 4, bold=True),
    ROAD_TILE: Appearance('world.road', ROAD_TILE, 6),
    HILL_TILE: Appearance('world.hill', HILL_TILE, 4),
    MARSH_TILE: Appearance('world.marsh', MARSH_TILE, 3),
    FOREST_TILE: Appearance('world.forest', FOREST_TILE, 8),
    TREE_TILE: Appearance('world.tree', TREE_TILE, 8),
    WATER_TILE: Appearance('world.water', WATER_TILE, 9),
    SAND_TILE: Appearance('world.sand', SAND_TILE, 4),
    MOUNTAIN_TILE: Appearance('world.mountain', MOUNTAIN_TILE),
    WORLD_BRIDGE_TILE: Appearance('world.bridge', WORLD_BRIDGE_TILE, 6),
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
    context = 'world' if game.in_overworld else 'town' if game.in_town else 'dungeon'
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
    if context == 'world':
        appearance = _WORLD_TERRAIN.get(glyph) or Appearance('world.unknown', glyph)
    elif glyph == '#':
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
           'world.unknown', 'item.artifact', 'item.ammo', 'item.equipment', 'item.other', 'item.ring'}
    ids.update(appearance.tile_id for appearance in _WORLD_TERRAIN.values())
    for context, palette in (('town', _TOWN_TERRAIN), ('dungeon', _DUNGEON_TERRAIN)):
        ids.update({f'{context}.wall', f'{context}.door.locked', f'{context}.unknown'})
        ids.update(f'{context}.{kind}' for _, kind, _, _ in (*palette.values(), *_LOCAL_TERRAIN.values()))
        ids.update(f'{context}.shopkeeper.{shop}' for shop in SHOP_CONFIG.kinds)
    ids.update(f"item.{slot.replace(' ', '_')}" for slot in ITEM_ICONS if not slot.startswith('ring'))
    ids.update(f'item.{kind}' for kind in CONSUMABLE_ICONS)
    return frozenset(ids)


def targeting_path(game: Game) -> list[tuple[int, int]]:
    state = game.targeting if game.targeting_mode else None
    if state is None:
        return []
    return project_path(game.map, (game.player.x, game.player.y), (state.x, state.y))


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
    cells = [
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
                cells.append(MapCell(*pos, Appearance('npc', npc.char, 6)))

    for enemy in game.enemies:
        pos = view.position(enemy.x, enemy.y)
        if pos is not None and enemy_seen(enemy, game.visible, origin):
            pair, bold = health_colour(enemy.health, enemy.max_health)
            appearance = Appearance('monster', enemy.char, pair, bold=bold,
                                    reverse=shows_asleep(enemy, player), monster_name=enemy.name,
                                    monster_family=monster_family(enemy.name))
            cells.append(MapCell(*pos, appearance))

    if (pos := view.position(*origin)) is not None:
        cells.append(MapCell(*pos, Appearance('player', player.char, 2)))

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

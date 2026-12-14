"""The world map and the locations reached from it."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from classes.dungeon_themes import THEME_CONFIG
from classes.static_map_loader import StaticMapLoader


MAPS_DIR = Path(__file__).parent.parent / 'data' / 'maps'
OVERWORLD_PATH = MAPS_DIR / 'overworld.json'
TRAVEL_PAGE_SIZE = 8
TOWN_TILE = 'M'
DUNGEON_TILE = 'O'
ROAD_TILE = ':'
HILL_TILE = 'n'
FOREST_TILE = 'F'
WATER_TILE = 'W'
TREE_TILE = 'T'
MARSH_TILE = 'm'
SAND_TILE = 's'
BRIDGE_TILE = '-'
MOUNTAIN_TILE = '#'
WORLD_WALKABLE = frozenset({
    '.', TOWN_TILE, DUNGEON_TILE, ROAD_TILE, HILL_TILE, FOREST_TILE, WATER_TILE,
    TREE_TILE, MARSH_TILE, SAND_TILE, BRIDGE_TILE,
})


@dataclass(frozen=True)
class Location:
    id: str
    name: str
    kind: str
    position: tuple[int, int]
    map_path: Path | None = None
    final_depth: int | None = None
    theme: str | None = None


@dataclass(frozen=True)
class Overworld:
    name: str
    tiles: tuple[tuple[str, ...], ...]
    rooms: tuple[tuple[int, int, int, int], ...]
    start: tuple[int, int]
    locations: dict[str, Location]
    town_id: str
    primary_dungeon: str
    sight_radius: int
    encounter_chances: dict[str, float]
    encounter_monsters: tuple[str, ...]

    @property
    def town(self) -> Location:
        return self.locations[self.town_id]

    def at(self, position: tuple[int, int]) -> Location | None:
        return next((site for site in self.locations.values() if site.position == position), None)


@lru_cache(maxsize=None)
def load_overworld(path: Path = OVERWORLD_PATH) -> Overworld:
    grid, rooms, spawns, meta = StaticMapLoader().load(path)
    with path.open(encoding='utf-8') as file:
        data = json.load(file)
    locations: dict[str, Location] = {}
    for location_id, entry in data['locations'].items():
        position = spawns[f'location:{location_id}']
        x, y = position
        kind = entry['kind']
        if kind == 'town' and grid[y][x] == TOWN_TILE:
            location = Location(location_id, entry['name'], kind, position,
                                map_path=path.parent / entry['map'])
        elif kind == 'dungeon' and grid[y][x] == DUNGEON_TILE:
            final_depth = entry.get('final_depth')
            if final_depth is not None and (not isinstance(final_depth, int) or final_depth < 1):
                raise ValueError(f'{location_id}: final_depth must be positive')
            theme = entry.get('theme')
            if theme is not None and theme not in THEME_CONFIG.themes:
                raise ValueError(f'{location_id}: unknown dungeon theme {theme!r}')
            location = Location(location_id, entry['name'], kind, position,
                                final_depth=final_depth, theme=theme)
        else:
            raise ValueError(f'{location_id}: location kind and map tile must agree')
        locations[location_id] = location
    town_ids = [site.id for site in locations.values() if site.kind == 'town']
    home = data.get('starting_town', town_ids[0] if town_ids else None)
    primary = data['primary_dungeon']
    if home not in town_ids or primary not in locations or locations[primary].kind != 'dungeon':
        raise ValueError('The overworld needs a starting town and a primary dungeon')
    if any(tile != MOUNTAIN_TILE and tile not in WORLD_WALKABLE for row in grid for tile in row):
        raise ValueError('Unknown overworld terrain')
    encounters = data.get('encounters', {})
    chances = {tile: float(chance) for tile, chance in encounters.get('chances', {}).items()}
    if any(tile not in WORLD_WALKABLE or not 0 <= chance <= 1 for tile, chance in chances.items()):
        raise ValueError('Overworld encounter chances must be between 0 and 1 on walkable terrain')
    sight_radius = int(data.get('sight_radius', 8))
    if sight_radius < 3:
        raise ValueError('Overworld sight_radius must be at least 3')
    return Overworld(meta['name'], tuple(map(tuple, grid)), tuple(rooms), spawns['player_start'],
                     locations, home, primary, sight_radius, chances,
                     tuple(encounters.get('monsters', ())))

"""The world map and the locations reached from it."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from functools import lru_cache
from math import isqrt
from pathlib import Path
from typing import Any

from classes import rng
from classes import dungeon_themes
from classes.game_config import OverworldConfig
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
RIVER_TILE = 'R'
SCRUB_TILE = 'u'
SAVANNA_TILE = 'v'
TUNDRA_TILE = 't'
SNOW_TILE = '*'
ICE_TILE = 'i'
JUNGLE_TILE = 'J'
TAIGA_TILE = 'P'
BADLANDS_TILE = 'd'
DEEP_WATER_TILE = '='
PEAK_TILE = 'N'
# Terrain nobody can enter. Mountains and peaks also block sight; deep water does not.
WORLD_BLOCKED = frozenset({MOUNTAIN_TILE, PEAK_TILE, DEEP_WATER_TILE})
WORLD_WALKABLE = frozenset({
    '.', TOWN_TILE, DUNGEON_TILE, ROAD_TILE, HILL_TILE, FOREST_TILE, WATER_TILE,
    TREE_TILE, MARSH_TILE, SAND_TILE, BRIDGE_TILE, RIVER_TILE, SCRUB_TILE, SAVANNA_TILE,
    TUNDRA_TILE, SNOW_TILE, ICE_TILE, JUNGLE_TILE, TAIGA_TILE, BADLANDS_TILE,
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
    # The shallowest level of a dungeon: entering it starts there and its up stair leads outside.
    first_depth: int = 1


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

    def to_dict(self) -> dict[str, Any]:
        locations: dict[str, dict[str, Any]] = {}
        for site in self.locations.values():
            map_path = site.map_path.absolute() if site.map_path is not None else None
            if map_path is not None and map_path.is_relative_to(MAPS_DIR):
                map_path = map_path.relative_to(MAPS_DIR)
            locations[site.id] = {
                'name': site.name, 'kind': site.kind, 'position': site.position,
                'map': str(map_path) if map_path is not None else None,
                'final_depth': site.final_depth, 'theme': site.theme, 'first_depth': site.first_depth,
            }
        return {
            'name': self.name, 'tiles': [''.join(row) for row in self.tiles], 'rooms': self.rooms,
            'start': self.start, 'town_id': self.town_id, 'primary_dungeon': self.primary_dungeon,
            'sight_radius': self.sight_radius, 'encounter_chances': self.encounter_chances,
            'encounter_monsters': self.encounter_monsters,
            'locations': locations,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Overworld:
        entries: dict[str, dict[str, Any]] = data['locations']
        locations: dict[str, Location] = {}
        for site_id, entry in entries.items():
            x, y = entry['position']
            map_name: str | None = entry['map']
            locations[site_id] = Location(
                site_id, entry['name'], entry['kind'], (x, y),
                MAPS_DIR / map_name if map_name is not None else None,
                entry['final_depth'], entry['theme'], int(entry.get('first_depth', 1)),
            )
        tiles: list[str] = data['tiles']
        rooms: list[list[int]] = data['rooms']
        sx, sy = data['start']
        return cls(data['name'], tuple(map(tuple, tiles)), tuple((x, y, w, h) for x, y, w, h in rooms),
                   (sx, sy), locations, data['town_id'], data['primary_dungeon'],
                   data['sight_radius'], data['encounter_chances'], tuple(data['encounter_monsters']))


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
            if theme is not None and theme not in dungeon_themes.THEME_CONFIG.themes:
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
    if any(tile not in WORLD_BLOCKED and tile not in WORLD_WALKABLE for row in grid for tile in row):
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


def _site_templates(world: Overworld, kind: str, first_id: str, count: int) -> list[Location]:
    sites = [world.locations[first_id]]
    sites.extend(site for site in world.locations.values() if site.kind == kind and site.id != first_id)
    # Extra sites reuse authored town maps or side-dungeon rules, with their own IDs and visits.
    templates = sites[1:] or sites
    suffix = len(sites) + 1
    while len(sites) < count:
        template = templates[(len(sites) - 1) % len(templates)]
        site_id = f'generated-{kind}-{suffix}'
        if site_id not in world.locations:
            depth = (template.final_depth or 5) if kind == 'dungeon' else None
            sites.append(replace(template, id=site_id, name=f'{template.name} {suffix}', final_depth=depth))
        suffix += 1
    return sites[:count]


def _terrain(width: int, height: int, random: rng.Random) -> list[list[str]]:
    grid = [['.'] * width for _ in range(height)]
    # Overlapping patches make irregular woods, hills and mountain ranges.
    for tile, count in ((HILL_TILE, 8), (FOREST_TILE, 7), (TREE_TILE, 14), (MOUNTAIN_TILE, 10)):
        for _ in range(count):
            cx, cy = random.randrange(width), random.randrange(height)
            scale = 2 if tile == TREE_TILE else 1
            rx = max(1, int(width * random.uniform(0.04, 0.16) / scale))
            ry = max(1, int(height * random.uniform(0.05, 0.24) / scale))
            for y in range(max(0, cy - ry), min(height, cy + ry + 1)):
                for x in range(max(0, cx - rx), min(width, cx + rx + 1)):
                    if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                        grid[y][x] = tile

    river_x = random.randrange(width // 4, width - width // 4)
    half_width = min(width // 4, width // 70)
    for row in grid:
        left, right = river_x - half_width, river_x + half_width
        for x in range(max(0, left - 1), min(width, right + 2)):
            if left <= x <= right:
                row[x] = WATER_TILE
            elif row[x] != MOUNTAIN_TILE:
                row[x] = MARSH_TILE if row[x] in (FOREST_TILE, TREE_TILE) else SAND_TILE
        river_x = max(half_width, min(width - half_width - 1, river_x + random.randint(-2, 2)))
    return grid


def _connect_sites(grid: list[list[str]], positions: list[tuple[int, int]], start: tuple[int, int]) -> None:
    height, width = len(grid), len(grid[0])

    def pave(x: int, y: int) -> None:
        if grid[y][x] == WATER_TILE:
            grid[y][x] = BRIDGE_TILE
        elif grid[y][x] != BRIDGE_TILE:
            grid[y][x] = ROAD_TILE

    # Site coordinates are odd on both axes. Use even rows and columns so no road crosses a site.
    band_height = isqrt(width * height // len(positions))
    ordered = positions[:2] + sorted(positions[2:], key=lambda p: (
        p[1] // band_height, p[0] if p[1] // band_height % 2 == 0 else -p[0],
    ))
    for x, y in ordered:
        pave(x - 1, y)
        pave(x - 1, y - 1)
    for (x1, y1), (x2, y2) in zip(ordered, ordered[1:]):
        for x in range(min(x1, x2) - 1, max(x1, x2)):
            pave(x, y1 - 1)
        for y in range(min(y1, y2) - 1, max(y1, y2)):
            pave(x2 - 1, y)

    # Close pockets that are cut off by mountains. Sites are entered automatically, so they
    # cannot count as through-roads when checking reachability.
    reachable = {start}
    pending = [start]
    while pending:
        x, y = pending.pop()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if (0 <= nx < width and 0 <= ny < height and (nx, ny) not in reachable
                    and grid[ny][nx] not in (MOUNTAIN_TILE, TOWN_TILE, DUNGEON_TILE)):
                reachable.add((nx, ny))
                pending.append((nx, ny))
    site_positions = set(positions)
    for y, row in enumerate(grid):
        for x in range(width):
            if (x, y) not in reachable and (x, y) not in site_positions:
                row[x] = MOUNTAIN_TILE


def side_depth_ranges(seed: int, count: int, config: OverworldConfig,
                      final_depth: int) -> list[tuple[int, int]]:
    """``(first_depth, final_depth)`` for ``count`` side dungeons, in random order.

    The starts are spread over bands from depth 1 down to the main dungeon's last levels, so a
    new character and a seasoned one both have somewhere to go; every range ends above
    ``final_depth``. Drawn from their own stream, so terrain does not depend on them."""
    random = rng.Random(f'{seed}:dungeon-depths')
    bottom = max(1, final_depth - 1)
    last_start = max(1, bottom - config.side_levels_min + 1)
    ranges: list[tuple[int, int]] = []
    for band in range(count):
        low = 1 + band * last_start // count
        high = max(low, (band + 1) * last_start // count)
        start = random.randint(low, high)
        levels = random.randint(config.side_levels_min, config.side_levels_max)
        ranges.append((start, max(start, min(bottom, start + levels - 1))))
    random.shuffle(ranges)
    return ranges


def generate_overworld(seed: int, config: OverworldConfig, template: Overworld,
                       final_depth: int | None = None) -> Overworld:
    """Generate a valley without advancing the run's gameplay RNG. With ``final_depth`` (the
    main dungeon's), side dungeons get random depth ranges (``side_depth_ranges``)."""
    random = rng.Random(f'{seed}:overworld')
    width, height = config.width, config.height
    towns = _site_templates(template, 'town', template.town_id, config.town_count)
    dungeons = _site_templates(template, 'dungeon', template.primary_dungeon, config.dungeon_count)
    if final_depth is not None:
        ranges = side_depth_ranges(seed, len(dungeons) - 1, config, final_depth)
        dungeons[1:] = [replace(site, first_depth=first, final_depth=last)
                        for site, (first, last) in zip(dungeons[1:], ranges)]
    candidates = [(x, y) for y in range(1, height, 2) for x in range(1, width, 2)]
    home_x, home_y = random.choice(candidates)
    home = (home_x, home_y)
    candidates.remove(home)
    # Keep the main quest within a short walk even on very large worlds.
    nearby = [point for point in candidates
              if 8 <= max(abs(point[0] - home_x), abs(point[1] - home_y)) <= 16]
    crypt = random.choice(nearby or candidates)
    candidates.remove(crypt)
    sites = [towns[0], dungeons[0], *towns[1:], *dungeons[1:]]
    positions = [home, crypt, *random.sample(candidates, len(sites) - 2)]
    locations = {site.id: replace(site, position=point) for site, point in zip(sites, positions)}
    start = (home_x - 1, home_y)
    grid = _terrain(width, height, random)
    for site in locations.values():
        x, y = site.position
        grid[y][x] = TOWN_TILE if site.kind == 'town' else DUNGEON_TILE
    _connect_sites(grid, positions, start)
    return replace(template, tiles=tuple(map(tuple, grid)), rooms=(), start=start, locations=locations)

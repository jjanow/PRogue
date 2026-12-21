"""The world map and the locations reached from it."""
from __future__ import annotations

import json
from bisect import bisect_left
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from functools import lru_cache
from heapq import heapify, heappop, heappush
from pathlib import Path
from typing import Any

from classes import rng
from classes import dungeon_themes
from classes.game_config import OverworldConfig, fit_overworld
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
    # Names for generated sites by 'town' or dungeon theme, and 'prefixes'; empty once generated.
    extra_names: dict[str, tuple[str, ...]] = field(default_factory=lambda: {}, compare=False)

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
                     tuple(encounters.get('monsters', ())),
                     {kind: tuple(names) for kind, names in data.get('extra_names', {}).items()})


def _place_names(world: Overworld, kind: str, random: rng.Random) -> Iterator[str]:
    """Unused names for extra sites, in random order; prefixed ones once the plain ones run out."""
    names = list(world.extra_names.get(kind, ()))
    random.shuffle(names)
    prefixes = ['', *world.extra_names.get('prefixes', ())]
    for prefix in prefixes:
        for name in names:
            yield f'{prefix} {name.removeprefix("The ")}' if prefix else name


def _site_templates(world: Overworld, kind: str, first_id: str, count: int, random: rng.Random) -> list[Location]:
    sites = [world.locations[first_id]]
    sites.extend(site for site in world.locations.values() if site.kind == kind and site.id != first_id)
    # Extra sites reuse authored town maps or side-dungeon rules, with their own IDs, names and visits.
    templates = sites[1:] or sites
    names: dict[str | None, Iterator[str]] = {}
    suffix = len(sites) + 1
    while len(sites) < count:
        template = templates[(len(sites) - 1) % len(templates)]
        site_id = f'generated-{kind}-{suffix}'
        if site_id not in world.locations:
            depth = (template.final_depth or 5) if kind == 'dungeon' else None
            if template.theme not in names:
                names[template.theme] = _place_names(world, template.theme or kind, random)
            name = next(names[template.theme], f'{template.name} {suffix}')
            sites.append(replace(template, id=site_id, name=name, final_depth=depth))
        suffix += 1
    return sites[:count]


# --- Generated geography -------------------------------------------------------------------
#
# Every layer is a flat list over a grid padded with one ring of open sea, so neighbour offsets
# (-1, +1, -width, +width) never need a bounds check. The ring is cut off at the end.

# Longest walk from home to another site, in steps: a return trip costs about a quarter of the
# way from full to Hungry, whatever the size of the world.
MAX_SITE_WALK = 240
# By level, -2 to 2: the share of the world under the sea, and the shares of the land that are
# mountains (peaks included) and hills.
SEA_SHARES = (0.24, 0.34, 0.45, 0.57, 0.69)
MOUNTAIN_SHARES = (0.015, 0.04, 0.08, 0.13, 0.19)
HILL_SHARES = (0.05, 0.09, 0.14, 0.20, 0.27)
CLIMATE_STEP = 0.16  # how far one temperature or rainfall level moves the 0..1 climate scales
# Successive tries at a world with room for its sites: (share of the normal sea, mountains).
# The last always fits: no sea and nothing that blocks the way.
ATTEMPTS = ((1.0, True), (1.0, True), (1.0, True), (0.6, True), (0.3, True), (0.0, False))
# Road-building cost by terrain. Terrain that is missing can't carry a road.
ROAD_COSTS = {
    ROAD_TILE: 1, BRIDGE_TILE: 1, '.': 5, SAVANNA_TILE: 5, SCRUB_TILE: 5, SAND_TILE: 6, TUNDRA_TILE: 6,
    FOREST_TILE: 8, TAIGA_TILE: 8, TREE_TILE: 9, SNOW_TILE: 9, BADLANDS_TILE: 10, JUNGLE_TILE: 11,
    HILL_TILE: 11, MARSH_TILE: 13, ICE_TILE: 13, RIVER_TILE: 32, WATER_TILE: 36,
}
_SITE_GROUND = frozenset(ROAD_COSTS) - {ROAD_TILE, BRIDGE_TILE, RIVER_TILE, WATER_TILE}
_HOME_GROUND = frozenset({'.', SAVANNA_TILE, FOREST_TILE})
_WILD_GROUND = frozenset({HILL_TILE, BADLANDS_TILE, MARSH_TILE, TREE_TILE, JUNGLE_TILE, TAIGA_TILE})


@dataclass
class _Geography:
    """A padded grid of terrain. ``ocean`` marks the open sea and its shallows, not lakes."""
    width: int
    height: int
    tiles: list[str]
    ocean: bytearray


def _noise(width: int, height: int, random: rng.Random, octaves: list[tuple[float, float]]) -> list[float]:
    """Seeded value noise around 0, about -1..1: a smoothly blended lattice for each
    ``(spacing, weight)`` octave, spacing in cells."""
    layers: list[tuple[list[list[float]], list[int], list[float], float, float]] = []
    total = sum(weight for _, weight in octaves)
    for spacing, weight in octaves:
        spacing = max(1.5, spacing)
        columns, rows = int(width / spacing) + 3, int(height / spacing) + 3
        amount = weight / total
        lattice = [[(random.random() * 2 - 1) * amount for _ in range(columns)] for _ in range(rows)]
        offset_x, offset_y = random.random(), random.random()
        places = [x / spacing + offset_x for x in range(width)]
        cells = [int(place) for place in places]
        blends = [(place - cell) ** 2 * (3 - 2 * (place - cell)) for place, cell in zip(places, cells)]
        layers.append((lattice, cells, blends, spacing, offset_y))
    out: list[float] = []
    for y in range(height):
        values = [0.0] * width
        for lattice, cells, blends, spacing, offset_y in layers:
            place = y / spacing + offset_y
            row = int(place)
            blend = place - row
            blend *= blend * (3 - 2 * blend)
            line = [a + (b - a) * blend for a, b in zip(lattice[row], lattice[row + 1])]
            steps = [b - a for a, b in zip(line, line[1:])]
            values = [value + line[cell] + steps[cell] * t for value, cell, t in zip(values, cells, blends)]
        out += values
    return out


def _quantile(ordered: list[float], share: float) -> float:
    """The value below which ``share`` of ``ordered`` (sorted, not empty) lies."""
    return ordered[max(0, min(len(ordered) - 1, int(share * len(ordered))))]


def _elevation(width: int, height: int, random: rng.Random, scale: float) -> list[float]:
    """Continents: noise that sinks towards the edges, bent by a second noise so that coasts
    don't follow the lattice."""
    base = _noise(width, height, random, [(scale, 1.0), (scale / 2, 0.55), (scale / 4, 0.3),
                                          (scale / 8, 0.2), (scale / 16, 0.13)])
    reach = max(1.0, scale / 5)
    bend_x = _noise(width, height, random, [(scale / 2.5, 1.0), (scale / 6, 0.6), (scale / 14, 0.3)])
    bend_y = _noise(width, height, random, [(scale / 2.5, 1.0), (scale / 6, 0.6), (scale / 14, 0.3)])

    def sink(size: int, depth: float, margin: float) -> list[float]:
        return [max(0.0, 1 - min(i, size - 1 - i) / margin) ** 2 * depth for i in range(size)]

    # A wide slope that bends with the coast, and a steep one that keeps the very edge at sea.
    slope_x, slope_y = (sink(size, 0.8, max(1.0, min(scale * 0.7, size * 0.22))) for size in (width, height))
    edge_x, edge_y = (sink(size, 1.2, max(1.0, min(6.0, size * 0.08))) for size in (width, height))
    out: list[float] = []
    index = 0
    for y in range(height):
        fall = edge_y[y]
        for x in range(width):
            from_x = x + int(bend_x[index] * reach)
            from_y = y + int(bend_y[index] * reach)
            from_x = 0 if from_x < 0 else width - 1 if from_x >= width else from_x
            from_y = 0 if from_y < 0 else height - 1 if from_y >= height else from_y
            out.append(base[from_y * width + from_x] - slope_x[from_x] - slope_y[from_y] - fall - edge_x[x])
            index += 1
    return out


def _drain(width: int, surface: list[float], ocean: bytearray,
           jitter: Callable[[], float]) -> tuple[list[int], list[int], list[float]]:
    """Flood the land inwards from the sea, lowest ground first. Returns the land cells from the
    mouth up, the cell each one drains into and the water level that lets it drain: above the
    surface in hollows, which are lakes."""
    count = len(surface)
    level = list(surface)
    downhill = [-1] * count
    seen = bytearray(ocean)
    heap: list[tuple[float, int]] = []
    for cell in range(width, count - width):
        if not ocean[cell]:
            for near in (cell - 1, cell + 1, cell - width, cell + width):
                if ocean[near]:
                    seen[cell] = 1
                    downhill[cell] = near
                    heap.append((surface[cell], cell))
                    break
    order: list[int] = []
    heapify(heap)
    while heap:
        here, cell = heappop(heap)
        order.append(cell)
        for near in (cell - 1, cell + 1, cell - width, cell + width):
            if not seen[near]:
                seen[near] = 1
                downhill[near] = cell
                if level[near] <= here:
                    # A slight random rise lets water wander across a hollow instead of running straight.
                    level[near] = here + jitter() * 0.0004
                heappush(heap, (level[near], near))
    return order, downhill, level


def _rainfall(width: int, height: int, random: rng.Random, scale: float, heights: list[float],
              ocean: bytearray) -> list[float]:
    """Noise plus what the prevailing wind carries: air gathers water over the sea, drops it on
    rising ground and arrives dry behind the mountains."""
    noise = _noise(width, height, random, [(scale * 0.8, 1.0), (scale / 3, 0.4), (scale / 9, 0.15), (scale / 20, 0.1)])
    rain = [0.0] * len(heights)
    gather, dry = min(0.5, 5 / scale), min(0.3, 1.1 / scale)
    lift = 5.0
    columns = range(width) if random.random() < 0.5 else range(width - 1, -1, -1)
    air = [0.8] * height
    before = [0.0] * height
    for x in columns:
        # Air mixes with the rows beside it, or every row would leave its own streak.
        air = [(a + b * 2 + c) / 4 for a, b, c in zip([air[0], *air], air, [*air[1:], air[-1]])]
        index = x
        for y in range(height):
            wet = air[y]
            if ocean[index]:
                air[y] = wet + (1 - wet) * gather
                before[y] = 0.0
            else:
                ground = heights[index]
                rise = ground - before[y]
                before[y] = ground
                drop = wet * (dry + rise * lift if rise > 0 else dry)
                if drop > wet * 0.4:
                    drop = wet * 0.4
                air[y] = wet - drop
                rain[index] = wet + noise[index] * 0.75
            index += width
    return rain


def _ranked(values: list[float], cells: list[int]) -> list[float]:
    """``values`` at ``cells`` as their 0..1 rank among those cells; 0 elsewhere."""
    ordered = sorted(values[cell] for cell in cells)
    marks = [_quantile(ordered, step / 200) for step in range(1, 200)]
    out = [0.0] * len(values)
    for cell in cells:
        out[cell] = bisect_left(marks, values[cell]) / 199
    return out


def _biome(heat: float, rain: float, drainage: float) -> str:
    """The open ground for a climate. All three run from about 0 to 1."""
    if heat < 0.09:
        return ICE_TILE if rain > 0.35 else SNOW_TILE
    if heat < 0.19:
        return SNOW_TILE if rain > 0.3 else TUNDRA_TILE
    if heat < 0.33:
        if rain < 0.45:
            return TUNDRA_TILE
        return MARSH_TILE if drainage < 0.16 else TAIGA_TILE
    if rain > 0.5 and drainage < 0.18:
        return MARSH_TILE
    if heat < 0.66:
        return SCRUB_TILE if rain < 0.15 else '.' if rain < 0.55 else FOREST_TILE
    if rain < 0.24:
        return SAND_TILE
    return SCRUB_TILE if rain < 0.36 else SAVANNA_TILE if rain < 0.66 else JUNGLE_TILE


def _geography(config: OverworldConfig, random: rng.Random, sea_factor: float, mountains: bool) -> _Geography:
    """Terrain from elevation, climate and drainage. Without ``mountains`` nothing blocks the way."""
    width, height = config.width + 2, config.height + 2
    count = width * height
    # Continents grow with the world up to a point; then there are more of them.
    scale = min(105.0, max(5.0, (config.width * config.height) ** 0.5 * 0.36))
    raw = _elevation(width, height, random, scale)
    inside = [cell for y in range(1, height - 1) for cell in range(y * width + 1, (y + 1) * width - 1)]
    share = SEA_SHARES[config.sea_level + 2] * sea_factor
    sea = _quantile(sorted(raw[cell] for cell in inside), share) if share else min(raw) - 1
    ocean = bytearray(b'\1') * count
    land = [cell for cell in inside if raw[cell] >= sea]
    for cell in land:
        ocean[cell] = 0
    if not land:
        return _Geography(width, height, [DEEP_WATER_TILE] * count, ocean)

    # Mountain ranges follow the crests of a ridged noise, only in some regions and off the coast.
    crest = _noise(width, height, random, [(scale * 0.55, 1.0), (scale * 0.22, 0.4), (scale * 0.09, 0.2)])
    region = _noise(width, height, random, [(scale * 0.9, 1.0), (scale * 0.4, 0.4)])
    heights = [0.0] * count
    for cell in land:
        rise = raw[cell] - sea
        ridge = 1 - abs(crest[cell]) * 3
        where = region[cell] + 0.45
        inland = min(1.0, rise * 5)
        heights[cell] = rise * 0.6 + (ridge * where * inland if ridge > 0 and where > 0 else 0.0)

    rainfall = _ranked(_rainfall(width, height, random, scale, heights, ocean), land)
    drainage = _noise(width, height, random, [(scale * 0.35, 1.0), (scale * 0.12, 0.5), (scale * 0.05, 0.3)])
    # Small bumps keep streams on even slopes from running straight.
    bumps = _noise(width, height, random, [(5.0, 1.0), (2.5, 0.6)])
    surface = [ground + bump * 0.05 + random.random() * 0.03 for ground, bump in zip(heights, bumps)]
    order, downhill, level = _drain(width, surface, ocean, random.random)

    # Drainage from slope and soil: flat, sunken land holds its water.
    wet = config.rainfall * CLIMATE_STEP
    lakes = bytearray(count)
    flow = [0.0] * count
    source = 14 + count ** 0.5 * 0.35
    for cell in reversed(order):
        rain = rainfall[cell] + wet
        flow[cell] += rain if rain > 0.04 else 0.04
        flow[downhill[cell]] += flow[cell]
        if level[cell] - surface[cell] > 0.09 - 0.05 * rain:  # dry hollows hold less water
            lakes[cell] = 1

    ordered = sorted(heights[cell] for cell in land)
    high = MOUNTAIN_SHARES[config.ruggedness + 2]
    mountain_line = _quantile(ordered, 1 - high)
    peak_line = _quantile(ordered, 1 - high * 0.17)
    hill_line = _quantile(ordered, 1 - high - HILL_SHARES[config.ruggedness + 2])
    warmth = _noise(width, height, random, [(scale * 0.6, 1.0), (scale * 0.15, 0.4), (scale * 0.05, 0.2)])
    trees = _noise(width, height, random, [(scale * 0.2, 1.0), (scale * 0.07, 0.6)])
    warm = config.temperature * CLIMATE_STEP
    roll = random.random
    tiles = [DEEP_WATER_TILE] * count
    heats = [((cell // width) - 1) / max(1, height - 3) * 0.98 + 0.01 + warm + warmth[cell] * 0.16
             for cell in range(count)]
    for cell in land:
        ground = heights[cell]
        # Mountain valleys are cold too, but altitude counts for less on the hills below.
        heat = heats[cell] - 0.16 * min(1.0, ground / mountain_line if mountain_line else 0.0) ** 2
        rain = rainfall[cell] + wet
        if lakes[cell] and (lakes[cell - 1] or lakes[cell + 1] or lakes[cell - width] or lakes[cell + width]):
            tile = WATER_TILE
        elif flow[cell] > source and share:  # a world without a sea gives rivers no mouth
            tile = RIVER_TILE
        elif ground >= mountain_line and mountains:
            tile = PEAK_TILE if ground >= peak_line else MOUNTAIN_TILE
        elif ground >= hill_line:
            if rain < 0.34 and heat > 0.4:
                tile = BADLANDS_TILE
            else:
                tile = SNOW_TILE if heat < 0.1 else HILL_TILE
        else:
            tile = _biome(heat, rain, drainage[cell] + 0.42 + ground * 0.8)
            if tile in (FOREST_TILE, JUNGLE_TILE, TAIGA_TILE):
                if trees[cell] > 0.12 and roll() < 0.3:
                    tile = TREE_TILE
        tiles[cell] = tile

    beaches = _noise(width, height, random, [(scale * 0.25, 1.0)])
    for cell in land:
        near = (cell - 1, cell + 1, cell - width, cell + width)
        tile = tiles[cell]
        if tile in (MOUNTAIN_TILE, PEAK_TILE):
            # Ranges, not lone rocks: a summit stands among mountains, a mountain beside others.
            around = sum(tiles[other] in WORLD_BLOCKED and not ocean[other] for other in near)
            if around < 1:
                tiles[cell] = HILL_TILE
            elif around < 3 and tile == PEAK_TILE:
                tiles[cell] = MOUNTAIN_TILE
        elif lakes[cell]:
            if mountains and all(lakes[other] for other in near) and all(
                    lakes[other] for other in (cell - width - 1, cell - width + 1, cell + width - 1, cell + width + 1)):
                tiles[cell] = DEEP_WATER_TILE
        elif (tile not in (RIVER_TILE, HILL_TILE, BADLANDS_TILE, MARSH_TILE) and beaches[cell] > -0.25
                and heats[cell] > 0.24 and any(ocean[other] for other in near)):
            tiles[cell] = SAND_TILE

    # Shallows hug the coast, wider where the sea floor slopes gently.
    shallow = _quantile(sorted(raw[cell] for cell in inside), share * 0.72) if share else sea
    edge = [cell for cell in land if ocean[cell - 1] or ocean[cell + 1] or ocean[cell - width] or ocean[cell + width]]
    for distance in range(4):
        reached: list[int] = []
        for cell in edge:
            for near in (cell - 1, cell + 1, cell - width, cell + width):
                if (0 < near % width < width - 1 and 0 <= near < count and ocean[near]
                        and tiles[near] == DEEP_WATER_TILE and (distance == 0 or raw[near] > shallow)):
                    tiles[near] = ICE_TILE if heats[near] < 0.04 and distance else WATER_TILE
                    reached.append(near)
        edge = reached
    return _Geography(width, height, tiles, ocean)


def _landmass(land: _Geography) -> list[int]:
    """The largest stretch of ground that can be walked without entering the sea."""
    tiles, width = land.tiles, land.width
    todo = bytearray(tile not in WORLD_BLOCKED and not sea for tile, sea in zip(tiles, land.ocean))
    best: list[int] = []
    for first in range(len(tiles)):
        if not todo[first]:
            continue
        todo[first] = 0
        mass = [first]
        for cell in mass:
            for near in (cell - 1, cell + 1, cell - width, cell + width):
                if todo[near]:
                    todo[near] = 0
                    mass.append(near)
        if len(mass) > len(best):
            best = mass
    return best


def _walks(start: int, width: int, ground: bytearray, limit: int) -> dict[int, int]:
    """Steps from ``start`` over ``ground``, up to ``limit``."""
    steps = {start: 0}
    edge = [start]
    around = (-1, 1, -width, width, -width - 1, -width + 1, width - 1, width + 1)
    for distance in range(1, limit + 1):
        reached: list[int] = []
        for cell in edge:
            for offset in around:
                near = cell + offset
                if ground[near] and near not in steps:
                    steps[near] = distance
                    reached.append(near)
        if not reached:
            break
        edge = reached
    return steps


def _place_sites(land: _Geography, kinds: list[str], random: rng.Random, last_try: bool) -> list[int] | None:
    """Cells for home, the main dungeon and the other ``kinds``, or None when they don't fit.

    Sites lie on odd map coordinates (even on the padded grid), so none touch. Each one leaves
    the ground around it connected, so no site can bar the way to another."""
    width, tiles = land.width, land.tiles
    ground = bytearray(len(tiles))
    mass = _landmass(land)
    for cell in mass:
        ground[cell] = 1
    ring = (-width - 1, -width, -width + 1, 1, width + 1, width, width - 1, -1)

    def open_around(cell: int) -> bool:
        # Walking the ring, the stretches of ground that touch the cell's sides must be one.
        states = [ground[cell + offset] for offset in ring]
        if 0 not in states:
            return True
        gap = states.index(0)
        stretches, touches = 0, False
        for i in range(gap, gap + 9):
            if states[i % 8]:
                touches = touches or i % 2 == 1
            else:
                stretches += touches
                touches = False
        return stretches == 1

    def near_water(cell: int) -> bool:
        return any(0 <= cell + dy * width + dx < len(tiles) and tiles[cell + dy * width + dx] in (RIVER_TILE, WATER_TILE)
                   for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (-2, -2), (2, -2), (-2, 2), (2, 2)))

    def apart(a: int, b: int) -> int:
        return max(abs(a % width - b % width), abs(a // width - b // width))

    spots = sorted(cell for cell in mass if not cell % width % 2 and not cell // width % 2
                   and tiles[cell] in _SITE_GROUND and open_around(cell))
    if last_try:
        spots = sorted(cell for cell in mass if not cell % width % 2 and not cell // width % 2)
    elif len(spots) < len(kinds) * 4:
        return None

    homes = [cell for cell in spots if ground[cell - 1] and (last_try or tiles[cell - 1] in _SITE_GROUND)]
    if not homes:
        return None
    scores: list[tuple[float, int]] = []
    for cell in random.sample(homes, min(24, len(homes))):
        # A mild place with fresh water near and open land all around, for the first walks.
        x, y = cell % width, cell // width
        room = 0
        for dx in range(-16, 17, 4):
            for dy in range(-16, 17, 4):
                if 0 < x + dx < width - 1 and 0 < y + dy < land.height - 1:
                    room += ground[cell + dy * width + dx]
        score = (tiles[cell] in _HOME_GROUND) * 1.5 + near_water(cell) * 0.4 + room / 40 + random.random() * 0.3
        scores.append((score, cell))
    # Keep the main quest within a short walk even on very large worlds.
    home, crypts = max(scores)[1], list[int]()
    for _, cell in sorted(scores, reverse=True):
        near = _walks(cell - 1, width, ground, 32)
        crypts = [other for other in spots if 8 <= apart(other, cell) <= 16 and other in near]
        if crypts:
            home = cell
            break
    if not crypts and not last_try and max(width, land.height) >= 24:
        return None
    steps = _walks(home - 1, width, ground, len(tiles) if last_try else MAX_SITE_WALK)
    pool = [cell for cell in spots if cell != home and cell in steps]
    if len(pool) < len(kinds) * (1 if last_try else 3) - 1:
        return None
    chosen = [home]
    if len(kinds) > 1:
        wild = [cell for cell in crypts if tiles[cell] in _WILD_GROUND]
        chosen.append(random.choice(wild or crypts or pool))
    spacing = max(2.0, (len(steps) / len(kinds)) ** 0.5 * 0.75)
    taken = set(chosen)
    for kind in kinds[2:]:
        best_score, best = -1.0, -1
        for cell in random.sample(pool, min(20, len(pool))):
            if cell in taken:
                continue
            tile = tiles[cell]
            suits = (tile in _HOME_GROUND) + near_water(cell) if kind == 'town' else (tile in _WILD_GROUND) * 1.5
            gap = min(apart(cell, other) for other in chosen)
            score = min(1.0, gap / spacing) * 4 + suits * 0.5 + random.random() * 0.5
            if score > best_score:
                best_score, best = score, cell
        if best < 0:
            best = random.choice([cell for cell in pool if cell not in taken])
        chosen.append(best)
        taken.add(best)
    return chosen


def _build_roads(land: _Geography, sites: list[int], random: rng.Random) -> None:
    """Join every site to home. Each road takes the cheapest way to the nearest part of the
    network, side by side only, and bridges the water it crosses."""
    width, tiles = land.width, land.tiles
    # Uneven costs make roads on open ground wander.
    rough = _noise(width, land.height, random, [(7.0, 1.0), (3.0, 1.0)])
    costs = [0 if sea else ROAD_COSTS.get(tile, 0) for tile, sea in zip(tiles, land.ocean)]
    costs = [cost and cost * 5 + int(min(1.0, max(0.0, 0.5 + bump * 1.6)) * 110) for cost, bump in zip(costs, rough)]
    for site in sites:
        costs[site] = 0
    network: set[int] = set()

    def pave(cell: int) -> None:
        tiles[cell] = BRIDGE_TILE if tiles[cell] in (RIVER_TILE, WATER_TILE, BRIDGE_TILE) else ROAD_TILE
        costs[cell] = 4
        network.add(cell)

    pave(sites[0] - 1)
    nearest = {site: abs(site % width - sites[0] % width) + abs(site // width - sites[0] // width)
               for site in sites[1:]}
    while nearest:
        site = min(nearest, key=lambda cell: (nearest[cell], cell))
        del nearest[site]
        for other in nearest:
            nearest[other] = min(nearest[other], abs(site % width - other % width) + abs(site // width - other // width))
        spent = {site: 0}
        back: dict[int, int] = {}
        heap = [(0, site)]
        while heap:
            cost, cell = heappop(heap)
            if cell in network:
                while cell != site:
                    pave(cell)
                    cell = back[cell]
                break
            if cost > spent[cell]:
                continue
            for near in (cell - 1, cell + 1, cell - width, cell + width):
                step = costs[near]
                if step and cost + step < spent.get(near, 1 << 60):
                    spent[near] = cost + step
                    back[near] = cell
                    heappush(heap, (cost + step, near))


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
    """Generate a world without advancing the run's gameplay RNG. With ``final_depth`` (the
    main dungeon's), side dungeons get random depth ranges (``side_depth_ranges``).
    Sizes and site counts that can't work are adjusted (``fit_overworld``)."""
    config = fit_overworld(config)
    names = rng.Random(f'{seed}:names')
    towns = _site_templates(template, 'town', template.town_id, config.town_count, names)
    dungeons = _site_templates(template, 'dungeon', template.primary_dungeon, config.dungeon_count, names)
    if final_depth is not None:
        ranges = side_depth_ranges(seed, len(dungeons) - 1, config, final_depth)
        dungeons[1:] = [replace(site, first_depth=first, final_depth=last)
                        for site, (first, last) in zip(dungeons[1:], ranges)]
    sites = [towns[0], dungeons[0], *towns[1:], *dungeons[1:]]
    for number, (sea_factor, mountains) in enumerate(ATTEMPTS):
        random = rng.Random(f'{seed}:overworld:{number}')
        land = _geography(config, random, sea_factor, mountains)
        cells = _place_sites(land, [site.kind for site in sites], random, not mountains)
        if cells is not None:
            break
    else:
        raise AssertionError('The last attempt fits every site')
    _build_roads(land, cells, random)
    width = land.width
    for site, cell in zip(sites, cells):
        land.tiles[cell] = TOWN_TILE if site.kind == 'town' else DUNGEON_TILE
    points = [(cell % width - 1, cell // width - 1) for cell in cells]
    return replace(
        template, rooms=(), start=(points[0][0] - 1, points[0][1]), extra_names={},
        tiles=tuple(tuple(land.tiles[y * width + 1:(y + 1) * width - 1]) for y in range(1, land.height - 1)),
        locations={site.id: replace(site, position=point) for site, point in zip(sites, points)},
    )

"""Turn generated artwork into PRogue tiles (development tool; needs Pillow).

Terrain: the master is the centre 360x360 crop of the generated texture, box-filtered to 120x120. A tile is the
master box-filtered to the tile size, stretched to full contrast, cut to eight grey levels, with opposite edges
averaged so the tile repeats without a seam, then mapped onto the asset's dark-to-light colour ramp.

Sprites: the master is the proper-pixel-art cut-out. A tile is the master cropped to its opaque pixels,
box-filtered to fit the tile less a one-pixel margin (scaled by the asset's width and height factors), quantized
to 18 colours with binary alpha and placed at the bottom centre.

World map: every tile is drawn on a coarse grid of PALETTE codes, 20x20 cells shown at 2x for the 40 px size and
24x24 cells for the 24 px size. Icons and ground motifs are cut-outs reduced to that grid by a majority vote of
palette colours. A ground tile scatters its motif over a flat colour; motifs that cross an edge wrap round and are
the same in every variant, so any two variants join. Roads, rivers, bridges and shores are cut from masks whose
outermost cells follow one fixed profile, so connecting tiles always meet.
"""
# Pillow's stubs leave some resize and point overloads partly unknown.
# pyright: reportUnknownMemberType=false
from __future__ import annotations

import math
from collections import Counter
from random import Random
from typing import Any, Sequence

from PIL import Image, ImageEnhance, ImageOps

from classes.world_tiles import CORNERS, SIDES, connections

TERRAIN_CROP = 360
TERRAIN_MASTER = 120
GREY_LEVELS = 8
SPRITE_COLOURS = 18
BINARY_ALPHA = [0] * 128 + [255] * 128


def terrain_master(source: Image.Image) -> Image.Image:
    rgb = source.convert("RGB")
    left = (rgb.width - TERRAIN_CROP) // 2
    top = (rgb.height - TERRAIN_CROP) // 2
    crop = rgb.crop((left, top, left + TERRAIN_CROP, top + TERRAIN_CROP))
    return crop.resize((TERRAIN_MASTER, TERRAIN_MASTER), Image.Resampling.BOX)


def _hex(colour: str) -> tuple[int, int, int]:
    value = colour.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def terrain_tile(master: Image.Image, size: int, ramp: tuple[str, str]) -> Image.Image:
    grey = ImageOps.autocontrast(master.convert("RGB").resize((size, size), Image.Resampling.BOX).convert("L"),
                                 cutoff=1)
    pixels = grey.tobytes()
    levels = [[round(pixels[y * size + x] * (GREY_LEVELS - 1) / 255) for x in range(size)] for y in range(size)]
    values = [[float(level) for level in row] for row in levels]
    for row in values:
        row[0] = row[-1] = (row[0] + row[-1]) / 2
    for x in range(size):
        values[0][x] = values[-1][x] = (values[0][x] + values[-1][x]) / 2
    dark, light = _hex(ramp[0]), _hex(ramp[1])
    tile = Image.new("RGB", (size, size))
    for y, row in enumerate(values):
        for x, value in enumerate(row):
            t = value / (GREY_LEVELS - 1)
            tile.putpixel((x, y), tuple(round(d + (l - d) * t) for d, l in zip(dark, light)))
    return tile.convert("RGBA")


def sprite_tile(master: Image.Image, size: int, width: float = 1.0, height: float = 1.0) -> Image.Image:
    rgba = master.convert("RGBA")
    alpha = rgba.getchannel("A").point(BINARY_ALPHA)
    box = alpha.getbbox()
    if box is None:
        raise ValueError("sprite master has no opaque pixels")
    rgba = rgba.crop(box)
    limit_w = max(1.0, (size - 2) * width)
    limit_h = max(1.0, (size - 2) * height)
    scale = min(limit_w / rgba.width, limit_h / rgba.height)
    target = (max(1, round(rgba.width * scale)), max(1, round(rgba.height * scale)))
    small = rgba.convert("RGBa").resize(target, Image.Resampling.BOX).convert("RGBA")
    mask = small.getchannel("A").point(BINARY_ALPHA)
    colours = small.convert("RGB").quantize(SPRITE_COLOURS, method=Image.Quantize.MEDIANCUT,
                                            dither=Image.Dither.NONE).convert("RGB")
    sprite = colours.convert("RGBA")
    sprite.putalpha(mask)
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tile.paste(sprite, ((size - sprite.width) // 2, size - 1 - sprite.height))
    return tile


# The world map's one palette: 12-bit colours (each hex digit is a channel), named by a code letter.
PALETTE = {
    "k": "000", "g": "444", "G": "777", "s": "aaa", "w": "ddd", "W": "fff",
    "n": "005", "b": "008", "B": "22c", "c": "48f", "C": "9df",
    "t": "144", "T": "377",
    "e": "030", "f": "050", "F": "181", "h": "3b2", "H": "8e4",
    "o": "551", "O": "884", "y": "ba3", "Y": "ee6",
    "r": "310", "R": "630", "m": "953", "M": "c84", "p": "eb6", "P": "fe9",
    "x": "800", "X": "d22", "q": "f82", "u": "639",
}
COLOURS = {code: (int(rgb[0], 16) * 17, int(rgb[1], 16) * 17, int(rgb[2], 16) * 17) for code, rgb in PALETTE.items()}
WORLD_GRIDS = {40: 20, 24: 24}
CLEAR = "."
Grid = list[list[str]]


def new_grid(cells: int, code: str = CLEAR) -> Grid:
    return [[code] * cells for _ in range(cells)]


def grid_image(grid: Grid, size: int) -> Image.Image:
    cells = len(grid)
    image = Image.new("RGBA", (cells, cells), (0, 0, 0, 0))
    for y, row in enumerate(grid):
        for x, code in enumerate(row):
            if code != CLEAR:
                image.putpixel((x, y), (*COLOURS[code], 255))
    return image.resize((size, size), Image.Resampling.NEAREST)


def _nearest(rgb: tuple[int, int, int], codes: str) -> str:
    def distance(code: str) -> float:
        red, green, blue = COLOURS[code]
        mean = (rgb[0] + red) / 2
        return ((2 + mean / 256) * (rgb[0] - red) ** 2 + 4 * (rgb[1] - green) ** 2
                + (2 + (255 - mean) / 256) * (rgb[2] - blue) ** 2)
    return min(codes, key=distance)


def cut_out(master: Image.Image, width: int, height: int, codes: str, stretch: bool = False) -> Grid:
    """Reduce a cut-out to at most ``width`` x ``height`` cells, each the commonest palette colour under it."""
    rgba = master.convert("RGBA")
    box = rgba.getchannel("A").point(BINARY_ALPHA).getbbox()
    if box is None:
        raise ValueError("master has no opaque pixels")
    rgba = rgba.crop(box)
    if stretch:
        target = width, height
    else:
        scale = min(width / rgba.width, height / rgba.height)
        target = max(1, round(rgba.width * scale)), max(1, round(rgba.height * scale))
    over = 4  # samples per cell and direction
    big = rgba.resize((target[0] * over, target[1] * over), Image.Resampling.NEAREST)
    alpha = big.getchannel("A").tobytes()
    rgb = ImageEnhance.Color(big.convert("RGB")).enhance(1.3).tobytes()
    seen: dict[tuple[int, int, int], str] = {}
    grid: Grid = []
    for cy in range(target[1]):
        row: list[str] = []
        for cx in range(target[0]):
            votes: Counter[str] = Counter()
            for y in range(cy * over, (cy + 1) * over):
                for x in range(cx * over, (cx + 1) * over):
                    at = y * big.width + x
                    if alpha[at] < 128:
                        votes[CLEAR] += 1
                        continue
                    pixel = rgb[at * 3], rgb[at * 3 + 1], rgb[at * 3 + 2]
                    if pixel not in seen:
                        seen[pixel] = _nearest(pixel, codes)
                    votes[seen[pixel]] += 1
            row.append(CLEAR if votes[CLEAR] > over * over // 2 else
                       max((code for code in votes if code != CLEAR), key=lambda code: (votes[code], code)))
        grid.append(row)
    return grid


def shaded(master: Image.Image, width: int, height: int, ramp: str, cover: float) -> Grid:
    """Reduce a cut-out to ``width`` x ``height`` cells and share its cells out over a dark-to-light ``ramp`` by
    brightness. A cell is drawn where at least ``cover`` of it is opaque."""
    rgba = master.convert("RGBA")
    box = rgba.getchannel("A").point(BINARY_ALPHA).getbbox()
    if box is None:
        raise ValueError("master has no opaque pixels")
    small = rgba.crop(box).convert("RGBa").resize((width, height), Image.Resampling.BOX).convert("RGBA")
    alpha, grey = small.getchannel("A").tobytes(), small.convert("RGB").convert("L").tobytes()
    drawn = sorted((at for at in range(width * height) if alpha[at] >= cover * 255), key=lambda at: (grey[at], at))
    codes = {at: ramp[rank * len(ramp) // len(drawn)] for rank, at in enumerate(drawn)}
    return [[codes.get(y * width + x, CLEAR) for x in range(width)] for y in range(height)]


def outlined(grid: Grid, code: str = "k") -> Grid:
    """The grid grown by one cell on every side, with an outline round its opaque cells."""
    height, width = len(grid) + 2, len(grid[0]) + 2
    grown = [[CLEAR] * width, *([CLEAR, *row, CLEAR] for row in grid), [CLEAR] * width]
    result = [row[:] for row in grown]
    for y in range(height):
        for x in range(width):
            if grown[y][x] == CLEAR and any(
                    0 <= y + dy < height and 0 <= x + dx < width and grown[y + dy][x + dx] != CLEAR
                    for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0))):
                result[y][x] = code
    return result


def stamp(target: Grid, piece: Grid, left: int, top: int) -> None:
    for y, row in enumerate(piece, top):
        for x, code in enumerate(row, left):
            if code != CLEAR and 0 <= y < len(target) and 0 <= x < len(target[0]):
                target[y][x] = code


def icon_grid(master: Image.Image, cells: int, asset: dict[str, Any]) -> Grid:
    """A site, figure or landform. ``bleed`` lets a landform fill the tile's width so that ranges join up."""
    bleed = asset.get("bleed", False)
    room = cells if bleed else cells - 2
    piece = outlined(cut_out(master, round(room * asset.get("width", 1.0)), round(room * asset.get("height", 1.0)),
                             asset.get("colours", "".join(PALETTE)), bleed))
    grid = new_grid(cells)
    stamp(grid, piece, (cells - len(piece[0])) // 2, cells - len(piece) + (1 if bleed else 0))
    return grid


def _scatter(rng: Random, taken: list[tuple[float, float]], spacing: float, crossing: bool,
             size: tuple[float, float]) -> list[tuple[float, float]]:
    """Places on a 20-cell tile that repeats, at least ``spacing`` apart; ``crossing`` ones lie over its edge."""
    found: list[tuple[float, float]] = []
    for _ in range(600):
        x, y = rng.uniform(0, 20), rng.uniform(0, 20)
        inside = x + size[0] <= 20 and y + size[1] <= 20
        if inside == crossing:
            continue
        near = (math.hypot(min(abs(x - px), 20 - abs(x - px)), min(abs(y - py), 20 - abs(y - py)) * 1.3)
                for px, py in (*taken, *found))
        if all(gap >= spacing for gap in near):
            found.append((x, y))
    return found


def ground_motif(master: Image.Image, cells: int, asset: dict[str, Any]) -> Grid:
    shape = tuple(round(side * cells / 20) for side in asset["size"])
    piece = (shaded(master, shape[0], shape[1], asset["ramp"], asset.get("cover", 0.5)) if "ramp" in asset else
             cut_out(master, shape[0], shape[1], asset["colours"], True))
    if "swap" in asset:  # match one code but draw another
        piece = [[asset["swap"][1] if code == asset["swap"][0] else code for code in row] for row in piece]
    return outlined(piece, asset["outline"]) if asset.get("outline") else piece


def ground_layers(master: Image.Image, cells: int, asset: dict[str, Any], variant: int) -> tuple[Grid, Grid]:
    """The motifs inside a terrain tile, and those crossing its edges, which are the same in every variant."""
    scale = cells / 20
    piece = ground_motif(master, cells, asset)
    size = len(piece[0]) / scale, len(piece) / scale
    seed = asset["seed"]
    shared = _scatter(Random(seed), [], asset["spacing"], True, size) if asset.get("crossing") else []
    inner = _scatter(Random(seed * 10 + variant), shared, asset["spacing"], False, size)
    layers = new_grid(cells), new_grid(cells)
    for layer, places in zip(layers, (inner, shared)):
        copies = [(round(y * scale) + dy, round(x * scale) + dx) for x, y in places
                  for dx in (0, -cells) for dy in (0, -cells)]
        for top, left in sorted(copies):
            stamp(layer, piece, left, top)
    return layers


def ground_grid(master: Image.Image, cells: int, asset: dict[str, Any], variant: int) -> Grid:
    """An opaque terrain tile: the motif scattered over ``base``, with a few loose ``specks``. Crossing motifs go on
    top, so nothing in one variant covers half of a motif that goes on in the next tile."""
    grid = new_grid(cells, asset["base"])
    rng = Random(asset["seed"] * 10 + variant + 5)
    for code in asset.get("specks", ""):
        grid[rng.randrange(cells)][rng.randrange(cells)] = code
    for layer in ground_layers(master, cells, asset, variant):
        stamp(grid, layer, 0, 0)
    return grid


def texture_grid(master: Image.Image, cells: int, codes: str) -> Grid:
    """A frame texture as three codes: its darkest eighth, the flat middle and its lightest eighth."""
    grey = master.convert("L").resize((cells, cells), Image.Resampling.BOX).tobytes()
    order = sorted(grey)
    low, high = order[len(order) // 8], order[len(order) * 7 // 8]
    return [[codes[0] if grey[y * cells + x] < low else codes[2] if grey[y * cells + x] > high else codes[1]
             for x in range(cells)] for y in range(cells)]


def profile(cells: int, width: int) -> tuple[int, int]:
    """First and last cell of a path where it crosses a tile edge: the same on all four sides."""
    first = (cells - width + 1) // 2
    return first, first + width - 1


def _path_points(cells: int, sides: str, middle: float, wiggle: float) -> list[tuple[float, float]]:
    ends = {"n": (middle, 0.0), "e": (float(cells), middle), "s": (middle, float(cells)), "w": (0.0, middle)}
    steps = [step / (cells * 2) for step in range(cells * 2 + 1)]
    if len(sides) == 2 and sides not in ("ns", "ew"):  # a bend: one curve through both ends
        (ax, ay), (bx, by) = ends[sides[0]], ends[sides[1]]
        return [((1 - t) ** 2 * ax + 2 * t * (1 - t) * middle + t * t * bx,
                 (1 - t) ** 2 * ay + 2 * t * (1 - t) * middle + t * t * by) for t in steps]
    points: list[tuple[float, float]] = [(middle, middle)]
    for side in sides:
        x, y = ends[side]
        sway = wiggle if side in "ne" else -wiggle
        for t in steps:
            bend = sway * math.sin(math.pi * t) ** 2
            points.append((x + (middle - x) * t + (bend if side in "ns" else 0),
                           y + (middle - y) * t + (bend if side in "ew" else 0)))
    return points


def path_grid(cells: int, sides: str, width: int, texture: Grid, outline: str, body: str, wiggle: float) -> Grid:
    """A road or river joining ``sides``; without sides, a patch in the middle."""
    first, last = profile(cells, width)
    middle = (first + last + 1) / 2
    radius = width / 2 if sides else width * 0.75
    points = _path_points(cells, sides, middle, wiggle)
    inside = [[any((x + 0.5 - px) ** 2 + (y + 0.5 - py) ** 2 < radius ** 2 + 0.01 for px, py in points)
               for x in range(cells)] for y in range(cells)]
    for at in range(cells):  # the outer two rings follow the profile exactly
        crossing = first <= at <= last
        for depth in (0, 1):
            if depth <= at < cells - depth:
                inside[depth][at] = crossing and "n" in sides
                inside[cells - 1 - depth][at] = crossing and "s" in sides
                inside[at][depth] = crossing and "w" in sides
                inside[at][cells - 1 - depth] = crossing and "e" in sides
    grid = [[texture[y][x] if inside[y][x] else CLEAR for x in range(cells)] for y in range(cells)]
    grid = [row[1:-1] for row in outlined(grid, outline)[1:-1]]
    for at in range(cells):
        for y, x in ((0, at), (cells - 1, at), (at, 0), (at, cells - 1)):
            if inside[y][x]:
                grid[y][x] = body
    return grid


ROAD_WIDTH = {20: 4, 24: 5}
RIVER_WIDTH = {20: 6, 24: 7}


def road_grid(master: Image.Image, cells: int, sides: str) -> Grid:
    return path_grid(cells, sides, ROAD_WIDTH[cells], texture_grid(master, cells, "mMp"), "r", "M", 1.0)


def river_grid(master: Image.Image, cells: int, sides: str, wiggle: float = 1.3) -> Grid:
    return path_grid(cells, sides, RIVER_WIDTH[cells], texture_grid(master, cells, "BBc"), "n", "B", wiggle)


def bridge_grid(planks: Image.Image, road: Image.Image, river: Image.Image, cells: int, direction: str) -> Grid:
    """A plank deck walked ``ew`` or ``ns`` over a river, meeting the road and river tiles on either side."""
    grid = river_grid(river, cells, "ns", 0.0)
    stamp(grid, path_grid(cells, "ew", ROAD_WIDTH[cells], texture_grid(road, cells, "MMM"), "r", "M", 0.0), 0, 0)
    first, last = profile(cells, ROAD_WIDTH[cells])
    left, right = profile(cells, RIVER_WIDTH[cells])
    shades = texture_grid(planks, cells, "RmM")
    for x in range(left - 2, right + 3):
        gap = (x - left) % 3 == 2
        for y in range(first - 2, last + 3):
            grid[y][x] = "r" if gap else shades[y][x]
        for y in (first - 3, last + 3):
            grid[y][x] = "M" if gap else "k"
    return grid if direction == "ew" else [list(column) for column in zip(*grid)]


BEACH = {20: 3, 24: 4}


def shore_grid(cells: int, side: str) -> Grid:
    """Beach along ``side`` (or in that corner) of a water tile. Surf keeps clear of the corners, so two
    neighbouring sides overlap in plain sand."""
    depth = BEACH[cells]
    grid = new_grid(cells)
    if len(side) == 2:
        for y in range(depth):
            for x in range(depth):
                if x + y < 2 * depth - 2:
                    grid[y][x] = "p"
        rows = grid if side[0] == "n" else grid[::-1]
        return rows if side[1] == "w" else [row[::-1] for row in rows]
    margin = depth + 1
    for x in range(cells):
        reach = depth
        if margin <= x < cells - margin:
            swell = math.sin((x - margin) / (cells - 2 * margin - 1) * math.pi * 2)
            reach += 1 if swell > 0.5 else -1 if swell < -0.5 else 0
        for y in range(reach):
            grid[y][x] = "p"
        if margin <= x < cells - margin:
            grid[reach - 1][x] = "M"
            grid[reach][x] = "W"
            if x % 3:
                grid[reach + 1][x] = "c"
    if side == "s":
        return grid[::-1]
    if side == "n":
        return grid
    turned = [list(column) for column in zip(*grid)]
    return turned if side == "w" else [row[::-1] for row in turned]


def world_tiles(kind: str, masters: Sequence[Image.Image], asset: dict[str, Any], size: int) -> dict[str, Image.Image]:
    """Every tile one world asset gives, by ID. ``masters`` starts with its own; a bridge adds road and river."""
    cells, name = WORLD_GRIDS[size], asset["ids"][0]
    if kind == "icon":
        grids = {name: icon_grid(masters[0], cells, asset)}
    elif kind == "motif":
        grids = {name + suffix: ground_grid(masters[0], cells, asset, variant)
                 for variant, suffix in enumerate(("", ".v1", ".v2"))}
    elif name == "world.bridge":
        grids = {f"{name}.{way}": bridge_grid(masters[0], masters[1], masters[2], cells, way) for way in ("ew", "ns")}
        grids[name] = grids[f"{name}.ew"]
    else:
        draw = road_grid if name == "world.road" else river_grid
        grids = {name + ("." + sides if sides else ""): draw(masters[0], cells, sides)
                 for sides in ("", *connections())}
    return {tile_id: grid_image(grid, size) for tile_id, grid in grids.items()}


def shore_tiles(size: int) -> dict[str, Image.Image]:
    return {f"world.shore.{side}": grid_image(shore_grid(WORLD_GRIDS[size], side), size) for side in (*SIDES, *CORNERS)}

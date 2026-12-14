"""Turn generated artwork into PRogue tiles (development tool; needs Pillow).

Terrain: the master is the centre 360x360 crop of the generated texture, box-filtered to 120x120. A tile is the
master box-filtered to the tile size, stretched to full contrast, cut to eight grey levels, with opposite edges
averaged so the tile repeats without a seam, then mapped onto the asset's dark-to-light colour ramp.

Sprites: the master is the proper-pixel-art cut-out. A tile is the master cropped to its opaque pixels,
box-filtered to fit the tile less a one-pixel margin (scaled by the asset's width and height factors), quantized
to 18 colours with binary alpha and placed at the bottom centre.
"""
# Pillow's stubs leave some resize and point overloads partly unknown.
# pyright: reportUnknownMemberType=false
from __future__ import annotations

from PIL import Image, ImageOps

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

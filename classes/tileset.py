"""Read the versioned, display-independent mapping from tile IDs to images."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import cast


@dataclass(frozen=True, slots=True)
class TileImage:
    path: Path
    cell: tuple[int, int] | None = None


@lru_cache(maxsize=4096)
def fallback_keys(tile_id: str, monster_name: str | None = None, monster_family: str | None = None) -> tuple[str, ...]:
    """The keys to try for a tile, most specific first; the glyph is the last resort.

    A monster tries ``monster.<name>`` (lowercase, underscores between words), then
    ``monster.family.<archetype>``, then ``monster``. On the overworld (tile ID ``world.monster``)
    the same keys with ``world.`` in front come first. Any other ID drops its last dotted part
    until none is left, so ``dungeon.door.locked`` falls back to ``dungeon.door``.
    """
    if monster_name is not None or tile_id == "world.monster":
        keys = [f"monster.{'_'.join(monster_name.casefold().split())}"] if monster_name is not None else []
        if monster_family:
            keys.append(f"monster.family.{monster_family}")
        keys.append("monster")
        if tile_id == "world.monster":
            keys = [*(f"world.{key}" for key in keys), *keys]
        return tuple(keys)
    parts = tile_id.split(".")
    return tuple(".".join(parts[:end]) for end in range(len(parts), 0, -1))


def load_tileset(manifest: Path) -> dict[int, dict[str, TileImage]]:
    """Read native tile sizes, semantic IDs, and image paths relative to the manifest."""
    return load_manifest(manifest)[0]


def load_underlays(manifest: Path) -> dict[str, str]:
    """Read the optional map from tile keys to the key drawn beneath their transparent pixels."""
    return load_manifest(manifest)[1]


def load_manifest(manifest: Path) -> tuple[dict[int, dict[str, TileImage]], dict[str, str]]:
    with manifest.open(encoding="utf-8") as source:
        data: object = json.load(source)
    document = cast(dict[str, object], data) if isinstance(data, dict) else {}
    version = document.get("version")
    raw_sizes = document.get("sizes")
    if type(version) is not int or version != 1 or not isinstance(raw_sizes, dict):
        raise ValueError(f"{manifest}: expected a version 1 tileset with a sizes object")
    sizes = cast(dict[str, object], raw_sizes)

    result: dict[int, dict[str, TileImage]] = {}
    for size_name, raw_tiles in sizes.items():
        if not size_name.isascii() or not size_name.isdecimal() or int(size_name) < 1:
            raise ValueError(f"{manifest}: invalid tile size {size_name!r}")
        size = int(size_name)
        if size in result or not isinstance(raw_tiles, dict):
            raise ValueError(f"{manifest}: expected a unique tile object for size {size}")
        tiles = cast(dict[str, object], raw_tiles)
        entries: dict[str, TileImage] = {}
        for tile_id, tile in tiles.items():
            match tile:
                case str(image):
                    cell = None
                case {"image": str(image), "cell": [int(x), int(y)]} if type(x) is int and type(y) is int and x >= 0 and y >= 0:
                    cell = (x, y)
                case _:
                    raise ValueError(f"{manifest}: invalid image or atlas cell for {tile_id}")
            path = Path(image)
            if not image.strip() or path.is_absolute():
                raise ValueError(f"{manifest}: expected a relative image path for {tile_id}")
            entries[tile_id] = TileImage(manifest.parent / path, cell)
        result[size] = entries
    raw_underlays = document.get("underlays", {})
    if not isinstance(raw_underlays, dict) or not all(
            isinstance(key, str) and isinstance(value, str) and value
            for key, value in cast(dict[object, object], raw_underlays).items()):
        raise ValueError(f"{manifest}: expected underlays to map tile keys to tile keys")
    return result, dict(cast(dict[str, str], raw_underlays))

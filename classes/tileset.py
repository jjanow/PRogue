"""Read the versioned, display-independent mapping from tile IDs to images."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast


@dataclass(frozen=True, slots=True)
class TileImage:
    path: Path
    cell: tuple[int, int] | None = None


def load_tileset(manifest: Path) -> dict[int, dict[str, TileImage]]:
    """Read native tile sizes, semantic IDs, and image paths relative to the manifest."""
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
    return result

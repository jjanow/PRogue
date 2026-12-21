"""The world a new run is shaped with: size presets (``world_sizes`` in ``data/game.json``),
climate levels, and the player's choice of both."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from classes.game_config import GAME_CONFIG_PATH, OverworldConfig

# Limits for a custom size, in tiles.
MIN_WIDTH, MAX_WIDTH = 64, 512
MIN_HEIGHT, MAX_HEIGHT = 32, 512

# The climate settings: (OverworldConfig field, label, names of the levels -2 to 2).
CLIMATE: tuple[tuple[str, str, tuple[str, str, str, str, str]], ...] = (
    ('sea_level', 'Sea level', ('Very low', 'Low', 'Normal', 'High', 'Very high')),
    ('temperature', 'Temperature', ('Freezing', 'Cold', 'Temperate', 'Warm', 'Scorching')),
    ('rainfall', 'Rainfall', ('Arid', 'Dry', 'Normal', 'Wet', 'Drenched')),
    ('ruggedness', 'Ruggedness', ('Flat', 'Gentle', 'Normal', 'Rugged', 'Jagged')),
)


@dataclass(frozen=True)
class WorldSize:
    """One size preset. ``dungeon_count`` includes the main dungeon."""

    id: str
    name: str
    width: int
    height: int
    town_count: int = 4
    dungeon_count: int = 5

    def label(self) -> str:
        return f'{self.name} ({self.width}x{self.height}, {self.town_count} towns)'


# Used when data/game.json has no valid preset.
FALLBACK_SIZES = (WorldSize('small', 'Small', 140, 40),)


@dataclass(frozen=True)
class WorldSizes:
    presets: tuple[WorldSize, ...] = FALLBACK_SIZES
    default: WorldSize = FALLBACK_SIZES[0]

    def get(self, size_id: str) -> WorldSize | None:
        return next((size for size in self.presets if size.id == size_id), None)

    def custom(self, width: int, height: int) -> WorldSize:
        """A size of the player's own, with the site counts of the largest preset it can hold."""
        by_area = sorted(self.presets, key=lambda size: size.width * size.height)
        fitting = [size for size in by_area if size.width * size.height <= width * height]
        return replace(fitting[-1] if fitting else by_area[0],
                       id=f'{width}x{height}', name='Custom', width=width, height=height)

    def parse(self, text: str) -> WorldSize:
        """A preset by name or a custom ``WIDTHxHEIGHT``; ValueError says what is wrong with it."""
        text = text.strip().lower()
        preset = self.get(text)
        if preset is not None:
            return preset
        match = re.fullmatch(r'([0-9]+)\s*x\s*([0-9]+)', text)
        if match is None:
            names = ', '.join(size.id for size in self.presets)
            raise ValueError(f'World size must be {names} or WIDTHxHEIGHT, such as 200x120.')
        if any(len(number) > 6 for number in match.groups()):
            width = height = 0
        else:
            width, height = int(match[1]), int(match[2])
        if not (MIN_WIDTH <= width <= MAX_WIDTH and MIN_HEIGHT <= height <= MAX_HEIGHT):
            raise ValueError(f'World size must be {MIN_WIDTH}x{MIN_HEIGHT} to {MAX_WIDTH}x{MAX_HEIGHT}.')
        return self.custom(width, height)


def _preset(raw: Any) -> WorldSize | None:
    """A preset from its data entry; None when it is unusable."""
    if not isinstance(raw, dict):
        return None
    data: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    size_id, name = data.get('id'), data.get('name')
    counts = [data.get(key) for key in ('width', 'height', 'town_count', 'dungeon_count')]
    if not isinstance(size_id, str) or not isinstance(name, str) or any(type(n) is not int for n in counts):
        return None
    width, height, towns, dungeons = (int(n or 0) for n in counts)
    if (not MIN_WIDTH <= width <= MAX_WIDTH or not MIN_HEIGHT <= height <= MAX_HEIGHT
            or towns < 1 or dungeons < 1 or towns + dungeons > (width // 2) * (height // 2)):
        return None
    return WorldSize(size_id.lower(), name, width, height, towns, dungeons)


def load_world_sizes(path: Path | str = GAME_CONFIG_PATH) -> WorldSizes:
    """The size presets in data order; unusable entries are skipped. The one marked
    ``"default": true`` (else the first) is offered to a new player."""
    try:
        with open(path, encoding='utf-8') as file:
            raw: Any = json.load(file)
    except (OSError, ValueError):
        return WorldSizes()
    entries: Any = raw.get('world_sizes') if isinstance(raw, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(entries, list):
        return WorldSizes()
    presets: list[WorldSize] = []
    default: WorldSize | None = None
    for entry in entries:  # pyright: ignore[reportUnknownVariableType]
        size = _preset(entry)
        if size is None or any(size.id == other.id for other in presets):
            continue
        presets.append(size)
        if default is None and entry.get('default') is True:  # pyright: ignore[reportUnknownMemberType]
            default = size
    if not presets:
        return WorldSizes()
    return WorldSizes(tuple(presets), default or presets[0])


WORLD_SIZES: WorldSizes = load_world_sizes()


@dataclass(frozen=True)
class WorldChoice:
    """What the World step sets, remembered in ``options.json``. The seed is not part of it."""

    size: WorldSize = field(default_factory=lambda: WORLD_SIZES.default)
    sea_level: int = 0
    temperature: int = 0
    rainfall: int = 0
    ruggedness: int = 0

    def level(self, setting: str) -> int:
        return int(getattr(self, setting))

    def with_level(self, setting: str, level: int) -> WorldChoice:
        return replace(self, **{setting: level})  # pyright: ignore[reportArgumentType]

    def config(self, base: OverworldConfig) -> OverworldConfig:
        """``base`` (``data/game.json``) with this size, its site counts and this climate."""
        return replace(base, width=self.size.width, height=self.size.height,
                       town_count=self.size.town_count, dungeon_count=self.size.dungeon_count,
                       sea_level=self.sea_level, temperature=self.temperature,
                       rainfall=self.rainfall, ruggedness=self.ruggedness)

    def to_dict(self) -> dict[str, Any]:
        return {'size': self.size.id, **{setting: self.level(setting) for setting, _, _ in CLIMATE}}

    @classmethod
    def from_dict(cls, raw: object) -> WorldChoice:
        """A remembered choice; anything missing or invalid falls back to its default."""
        if not isinstance(raw, dict):
            return cls()
        data: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
        try:
            size = WORLD_SIZES.parse(str(data.get('size', '')))
        except ValueError:
            size = WORLD_SIZES.default
        levels: dict[str, int] = {}
        for item in fields(cls):
            value = data.get(item.name)
            if item.name != 'size' and type(value) is int and -2 <= value <= 2:
                levels[item.name] = value
        return cls(size, **levels)

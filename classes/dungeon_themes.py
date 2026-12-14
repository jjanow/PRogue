"""Dungeon themes by depth: ``data/dungeon_themes.json``.

A theme sets a level's layout (BSP rooms, cellular-automata caves or a maze), biases the
monster archetypes drawn from the depth's CR pool, scales the room-type mix and special
feature odds, and gives the walls a colour. Depth bands list weighted themes; special
levels (a vault, a maze) replace the band's theme with a small chance per level.
Unknown keys or values raise ``ValueError``.
"""
from __future__ import annotations

import json
from classes import rng as random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DUNGEON_THEMES_PATH = Path(__file__).parent.parent / "data" / "dungeon_themes.json"

LAYOUTS = frozenset({'rooms', 'caves', 'maze'})
# MonsterTemplate.archetype values (data/monsters/*.json).
ARCHETYPES = frozenset({'animal', 'humanoid', 'undead', 'construct', 'abomination'})
# RoomType values a theme may weight (the generator assigns the rest itself).
ROOM_KINDS = frozenset({'empty', 'treasure', 'special', 'tension', 'shop'})
# SpecialFeature values.
FEATURE_KINDS = frozenset({'altar', 'fountain', 'forge', 'herb_cluster', 'trap_cluster'})
# Wall colour names -> curses colour pair numbers (set up in pRoguelike.py).
WALL_COLOURS: dict[str, int] = {
    'white': 1, 'red': 2, 'green': 3, 'yellow': 4, 'blue': 5, 'cyan': 6, 'magenta': 7,
}

_THEME_KEYS = frozenset({
    'name', 'layout', 'message', 'archetypes', 'rooms', 'features', 'room_max_w', 'room_max_h',
    'corridor_ratio', 'room_coverage', 'door_rate', 'density', 'wall_colour', 'vault',
    'sight_radius',
})
_TOP_KEYS = frozenset({'default', 'themes', 'bands', 'special_levels'})
_BAND_KEYS = frozenset({'from', 'to', 'themes'})
_SPECIAL_KEYS = frozenset({'theme', 'chance', 'min_depth'})


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    layout: str = 'rooms'
    # Shown when the player arrives on a level of this theme (empty: nothing).
    message: str = ''
    # Archetype -> weight in the CR pool (missing archetypes weigh 1).
    archetypes: dict[str, float] = field(default_factory=lambda: {})
    # Room type -> multiplier on its base share of rooms (monster dens take the rest).
    rooms: dict[str, float] = field(default_factory=lambda: {})
    # Special feature -> weight when a special room picks its feature (missing: 1).
    features: dict[str, float] = field(default_factory=lambda: {})
    room_max_w: int = 9
    room_max_h: int = 6
    # BSP tile budget: most corridor share and least room share of the floor.
    corridor_ratio: float = 0.45
    room_coverage: float = 0.40
    # Chance a corridor tile next to a room becomes a door.
    door_rate: float = 0.70
    # Multiplier on the ambient monster and item budgets.
    density: float = 1.0
    # Above 0: the player sees by line of sight alone up to this radius (at least the
    # Perception corridor radius), with no lit-room rules (open layouts such as caves).
    sight_radius: int = 0
    wall_colour: str = 'blue'
    # A vault level: the largest room becomes a sealed, guarded treasure vault.
    vault: bool = False

    def archetype_weight(self, archetype: str) -> float:
        return self.archetypes.get(archetype, 1.0)

    def feature_weight(self, feature: str) -> float:
        return self.features.get(feature, 1.0)

    def room_share(self, kind: str) -> float:
        return self.rooms.get(kind, 1.0)

    @property
    def wall_pair(self) -> int:
        return WALL_COLOURS[self.wall_colour]

    @property
    def allows_boss_arena(self) -> bool:
        """The final level needs a plain room layout for its boss arena."""
        return self.layout == 'rooms' and not self.vault


@dataclass(frozen=True)
class Band:
    min_depth: int
    max_depth: int
    themes: dict[str, float]


@dataclass(frozen=True)
class SpecialLevel:
    theme: str
    chance: float
    min_depth: int


@dataclass(frozen=True)
class ThemeConfig:
    default: str
    themes: dict[str, Theme]
    bands: list[Band]
    specials: list[SpecialLevel]

    def get(self, theme_id: str) -> Theme:
        """The theme ``theme_id``, or the default for an empty or unknown id (old saves)."""
        return self.themes.get(theme_id) or self.themes[self.default]

    def band_for(self, depth: int) -> Band | None:
        for band in self.bands:
            if band.min_depth <= depth <= band.max_depth:
                return band
        return None


def _fail(where: str, msg: str) -> ValueError:
    return ValueError(f"dungeon_themes: {where}: {msg}")


def _check_keys(data: dict[str, Any], allowed: frozenset[str], where: str) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise _fail(where, f"unknown keys {unknown}")


def _as_dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(where, "expected an object")
    return value  # pyright: ignore[reportUnknownVariableType]


def _number(value: Any, where: str, lo: float = 0.0, hi: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _fail(where, f"expected a number, got {value!r}")
    if value < lo or (hi is not None and value > hi):
        raise _fail(where, f"{value} out of range")
    return float(value)


def _int(value: Any, where: str, lo: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < lo:
        raise _fail(where, f"expected an integer >= {lo}, got {value!r}")
    return value


def _weights(value: Any, allowed: frozenset[str], where: str) -> dict[str, float]:
    data = _as_dict(value, where)
    out: dict[str, float] = {}
    for key, weight in data.items():
        if key not in allowed:
            raise _fail(where, f"unknown name {key!r}")
        out[key] = _number(weight, f"{where}.{key}")
    return out


def _parse_theme(theme_id: str, raw: Any) -> Theme:
    where = f"themes.{theme_id}"
    data = _as_dict(raw, where)
    _check_keys(data, _THEME_KEYS, where)
    d = Theme(theme_id, theme_id)
    layout = data.get('layout', d.layout)
    if layout not in LAYOUTS:
        raise _fail(where, f"unknown layout {layout!r}")
    colour = data.get('wall_colour', d.wall_colour)
    if colour not in WALL_COLOURS:
        raise _fail(where, f"unknown wall_colour {colour!r}")
    vault = data.get('vault', False)
    if not isinstance(vault, bool):
        raise _fail(where, "vault must be true or false")
    if vault and layout != 'rooms':
        raise _fail(where, "a vault needs the rooms layout")
    # BSP cells hold rooms of at most 9x6 (the defaults).
    room_max_w = _int(data.get('room_max_w', d.room_max_w), f"{where}.room_max_w", 3)
    room_max_h = _int(data.get('room_max_h', d.room_max_h), f"{where}.room_max_h", 3)
    if room_max_w > d.room_max_w or room_max_h > d.room_max_h:
        raise _fail(where, f"rooms are at most {d.room_max_w}x{d.room_max_h}")
    return Theme(
        id=theme_id,
        name=str(data.get('name', theme_id)),
        layout=str(layout),
        message=str(data.get('message', '')),
        archetypes=_weights(data.get('archetypes', {}), ARCHETYPES, f"{where}.archetypes"),
        rooms=_weights(data.get('rooms', {}), ROOM_KINDS, f"{where}.rooms"),
        features=_weights(data.get('features', {}), FEATURE_KINDS, f"{where}.features"),
        room_max_w=room_max_w,
        room_max_h=room_max_h,
        corridor_ratio=_number(data.get('corridor_ratio', d.corridor_ratio), f"{where}.corridor_ratio", 0, 1),
        room_coverage=_number(data.get('room_coverage', d.room_coverage), f"{where}.room_coverage", 0, 1),
        door_rate=_number(data.get('door_rate', d.door_rate), f"{where}.door_rate", 0, 1),
        density=_number(data.get('density', d.density), f"{where}.density"),
        sight_radius=_int(data.get('sight_radius', d.sight_radius), f"{where}.sight_radius", 0),
        wall_colour=str(colour),
        vault=vault,
    )


def parse_theme_config(raw: Any) -> ThemeConfig:
    data = _as_dict(raw, "top level")
    _check_keys(data, _TOP_KEYS, "top level")
    themes = {
        str(tid): _parse_theme(str(tid), traw)
        for tid, traw in _as_dict(data.get('themes'), 'themes').items()
    }
    default = data.get('default')
    if default not in themes:
        raise _fail('default', f"unknown theme {default!r}")
    if not themes[str(default)].allows_boss_arena:
        raise _fail('default', "the default theme needs the plain rooms layout")

    bands: list[Band] = []
    raw_bands: Any = data.get('bands', [])
    if not isinstance(raw_bands, list):
        raise _fail('bands', "expected a list")
    for i, braw in enumerate(raw_bands):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        where = f"bands[{i}]"
        bdata = _as_dict(braw, where)
        _check_keys(bdata, _BAND_KEYS, where)
        lo = _int(bdata.get('from'), f"{where}.from", 1)
        hi = _int(bdata.get('to'), f"{where}.to", lo)
        weights = _weights(bdata.get('themes'), frozenset(themes), f"{where}.themes")
        if not weights or sum(weights.values()) <= 0:
            raise _fail(where, "needs at least one theme with a positive weight")
        for other in bands:
            if lo <= other.max_depth and other.min_depth <= hi:
                raise _fail(where, f"depths {lo}-{hi} overlap another band")
        bands.append(Band(lo, hi, weights))

    specials: list[SpecialLevel] = []
    raw_specials: Any = data.get('special_levels', [])
    if not isinstance(raw_specials, list):
        raise _fail('special_levels', "expected a list")
    for i, sraw in enumerate(raw_specials):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        where = f"special_levels[{i}]"
        sdata = _as_dict(sraw, where)
        _check_keys(sdata, _SPECIAL_KEYS, where)
        theme_id = sdata.get('theme')
        if theme_id not in themes:
            raise _fail(where, f"unknown theme {theme_id!r}")
        specials.append(SpecialLevel(
            theme=str(theme_id),
            chance=_number(sdata.get('chance'), f"{where}.chance", 0, 1),
            # Never depth 1: the first level stays gentle.
            min_depth=_int(sdata.get('min_depth', 2), f"{where}.min_depth", 2),
        ))
    return ThemeConfig(default=str(default), themes=themes, bands=bands, specials=specials)


def load_theme_config(path: Path | str = DUNGEON_THEMES_PATH) -> ThemeConfig:
    with open(path, 'r') as f:
        return parse_theme_config(json.load(f))


THEME_CONFIG: ThemeConfig = load_theme_config()


def install_theme_config(config: ThemeConfig) -> None:
    """Use ``config`` for every later theme lookup (read through the module, never imported by name)."""
    global THEME_CONFIG
    THEME_CONFIG = config  # pyright: ignore[reportConstantRedefinition]


def get_theme(theme_id: str) -> Theme:
    return THEME_CONFIG.get(theme_id)


def choose_theme(
    depth: int,
    final_level: bool = False,
    rng: random.Random | None = None,
    config: ThemeConfig | None = None,
) -> Theme:
    """The theme for a new level at ``depth``.

    Special levels roll first (never on the final level); otherwise a weighted pick from the
    depth's band, or the default theme outside every band. The final level only takes themes
    that can hold the boss arena. Draws no random number when there is a single choice and no
    special level can apply, so plain depths generate exactly as before.
    """
    if config is None:
        config = THEME_CONFIG
    r = rng if rng is not None else random
    if not final_level:
        for special in config.specials:
            if depth >= special.min_depth and special.chance > 0 and r.random() < special.chance:
                return config.themes[special.theme]
    band = config.band_for(depth)
    if band is None:
        return config.themes[config.default]
    options = [
        (config.themes[tid], w) for tid, w in band.themes.items()
        if w > 0 and (not final_level or config.themes[tid].allows_boss_arena)
    ]
    if not options:
        return config.themes[config.default]
    if len(options) == 1:
        return options[0][0]
    return r.choices([t for t, _ in options], weights=[w for _, w in options])[0]

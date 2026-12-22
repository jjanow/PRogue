from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

DEFAULT_FINAL_DEPTH = 20
DEFAULT_DEEP_SCALING_FROM_CR = 4.0
DEFAULT_DEEP_SCALING_PER_CR = 0.0
GAME_CONFIG_PATH = Path(__file__).parent.parent / "data" / "game.json"


@dataclass(frozen=True)
class LootMaterials:
    """The material window for found and dropped equipment by depth (``material_for_depth``).

    The window is centred on ``depth × power_per_depth`` and spans ``below`` tiers under it and
    ``above`` over it; with ``lucky_chance`` its top rises by ``lucky_bonus``.
    """
    power_per_depth: float = 1.0
    below: int = 4
    above: int = 1
    lucky_chance: float = 0.05
    lucky_bonus: int = 4

    def power_range(self, depth: int, lucky: bool = False) -> tuple[int, int]:
        """The lowest and highest material power for ``depth`` (the town counts as depth 1)."""
        centre = round(max(1, depth) * self.power_per_depth)
        top = centre + self.above + (self.lucky_bonus if lucky else 0)
        return max(1, centre - self.below), max(1, top)


@dataclass(frozen=True)
class GearLoot:
    mod_chance: float = 0.23
    extra_mod_chance: float = 0.18
    enchant_min_depth: int = 3
    enchant_chance: float = 0.024
    enchant_per_depth: float = 0.003
    enchant_max_chance: float = 0.07
    vault_artifact_chance: float = 0.33

    def magic_chance(self, depth: int) -> float:
        if depth < self.enchant_min_depth:
            return 0.0
        return min(self.enchant_max_chance, self.enchant_chance
                   + self.enchant_per_depth * (depth - self.enchant_min_depth))


@dataclass(frozen=True)
class FloorGold:
    """Gold piles left on the floor of each new dungeon level: ``piles_min``..``piles_max``
    piles, each worth ``per_depth_min``..``per_depth_max`` gold per level of depth."""
    piles_min: int = 0
    piles_max: int = 0
    per_depth_min: int = 0
    per_depth_max: int = 0


@dataclass(frozen=True)
class SkillBooks:
    """Chance of a skill book on each new dungeon level, and at each Bookseller for each deepest
    level reached. The books' own ``min_depth`` says where they start."""
    level_chance: float = 0.0
    shop_chance: float = 0.0


@dataclass(frozen=True)
class DarkRooms:
    """Chance per room, rising by ``chance_per_depth`` from ``from_depth`` onward."""
    from_depth: int = 1
    chance_per_depth: float = 0.0

    def chance_at(self, depth: int) -> float:
        return min(1.0, self.chance_per_depth * max(0, depth - self.from_depth + 1))


@dataclass(frozen=True)
class Respawn:
    """One chance to replenish monsters per interval of turns."""
    interval: int = 100
    chance: float = 0.40


@dataclass(frozen=True)
class XP:
    """XP needed to advance from a level, with a linear increase after level one."""

    first_level: int = 460
    per_level: int = 500

    def needed(self, level: int) -> int:
        return self.first_level + self.per_level * (level - 1)


@dataclass(frozen=True)
class LevelUp:
    """Health gained per level, and the interval between single-point speed gains."""

    base_hp: int = 6
    constitution_per_hp: int = 3
    speed_interval: int = 4


@dataclass(frozen=True)
class OverworldConfig:
    width: int = 140
    height: int = 40
    town_count: int = 4
    dungeon_count: int = 5
    # Each side dungeon of a generated world spans this many levels (a random count in range).
    side_levels_min: int = 3
    side_levels_max: int = 6
    # The climate and shape of the generated world, each from -2 (least) to 2 (most); 0 is normal.
    sea_level: int = 0
    temperature: int = 0
    rainfall: int = 0
    ruggedness: int = 0


@dataclass(frozen=True)
class GameConfig:
    final_depth: int = DEFAULT_FINAL_DEPTH
    # Monsters above ``deep_scaling_from_cr`` get ``deep_scaling_per_cr`` more health and damage
    # per CR point past it (``monster_power_factor``).
    deep_scaling_from_cr: float = DEFAULT_DEEP_SCALING_FROM_CR
    deep_scaling_per_cr: float = DEFAULT_DEEP_SCALING_PER_CR
    # Monster fighting skill per CR point: added to ``base_damage`` (attack score and damage).
    monster_skill_per_cr: float = 0.0
    # Combat stat growth beyond CR 1. Spawn pools, XP and deep scaling use the original CR.
    monster_cr_growth: float = 1.0
    # Found equipment's material by depth; None draws from every material (``material_for_depth``).
    loot_materials: LootMaterials | None = None
    gear_loot: GearLoot = field(default_factory=GearLoot)
    # Share of a worn piece's material power that counts as defense, by slot (missing: 1.0).
    armour_slot_weights: dict[str, float] = field(default_factory=lambda: {})
    # Gold piles on new dungeon levels (none when the setting is missing).
    floor_gold: FloorGold = field(default_factory=FloorGold)
    skill_books: SkillBooks = field(default_factory=SkillBooks)
    xp: XP = field(default_factory=XP)
    level_up: LevelUp = field(default_factory=LevelUp)
    dark_rooms: DarkRooms = field(default_factory=DarkRooms)
    respawn: Respawn = field(default_factory=Respawn)
    overworld: OverworldConfig = field(default_factory=OverworldConfig)
    # Natural health and mana regeneration (not gear) is multiplied by this while resting.
    rest_regen_multiplier: float = 1.0

    def armour_weight(self, slot: str) -> float:
        return self.armour_slot_weights.get(slot, 1.0)

    def monster_power_factor(self, challenge_rating: float) -> float:
        """Health and damage multiplier for a monster of this challenge rating (1.0 up to the threshold)."""
        return 1.0 + self.deep_scaling_per_cr * max(0.0, challenge_rating - self.deep_scaling_from_cr)


def _number(value: Any, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return default
    return float(value)


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return value  # pyright: ignore[reportUnknownVariableType]


def _loot_materials(value: Any) -> LootMaterials | None:
    if not isinstance(value, dict):
        return None
    data = _object(value)
    d = LootMaterials()
    return LootMaterials(
        power_per_depth=_number(data.get('power_per_depth'), d.power_per_depth),
        below=int(_number(data.get('below'), d.below)),
        above=int(_number(data.get('above'), d.above)),
        lucky_chance=min(1.0, _number(data.get('lucky_chance'), d.lucky_chance)),
        lucky_bonus=int(_number(data.get('lucky_bonus'), d.lucky_bonus)),
    )


def _floor_gold(value: Any) -> FloorGold:
    data = _object(value)
    piles_min = int(_number(data.get('piles_min'), 0))
    per_min = int(_number(data.get('per_depth_min'), 0))
    return FloorGold(
        piles_min=piles_min,
        piles_max=max(piles_min, int(_number(data.get('piles_max'), piles_min))),
        per_depth_min=per_min,
        per_depth_max=max(per_min, int(_number(data.get('per_depth_max'), per_min))),
    )


def _gear_loot(value: Any) -> GearLoot:
    data = _object(value)
    defaults = GearLoot()
    return GearLoot(
        mod_chance=_number(data.get('mod_chance'), defaults.mod_chance),
        extra_mod_chance=_number(data.get('extra_mod_chance'), defaults.extra_mod_chance),
        enchant_min_depth=int(_number(data.get('enchant_min_depth'), defaults.enchant_min_depth)),
        enchant_chance=_number(data.get('enchant_chance'), defaults.enchant_chance),
        enchant_per_depth=_number(data.get('enchant_per_depth'), defaults.enchant_per_depth),
        enchant_max_chance=_number(data.get('enchant_max_chance'), defaults.enchant_max_chance),
        vault_artifact_chance=_number(data.get('vault_artifact_chance'), defaults.vault_artifact_chance),
    )


def _dark_rooms(value: Any) -> DarkRooms:
    data = _object(value)
    return DarkRooms(
        from_depth=max(1, int(_number(data.get('from_depth'), 1))),
        chance_per_depth=min(1.0, _number(data.get('chance_per_depth'), 0.0)),
    )


def _respawn(value: Any) -> Respawn:
    data = _object(value)
    defaults = Respawn()
    interval: Any = data.get('interval')
    if isinstance(interval, bool) or not isinstance(interval, int) or interval < 1:
        interval = defaults.interval
    chance: Any = data.get('chance')
    if isinstance(chance, bool) or not isinstance(chance, (int, float)) or not 0 <= chance <= 1:
        chance = defaults.chance
    return Respawn(interval=interval, chance=float(chance))


def _xp(value: Any) -> XP:
    data = _object(value)
    defaults = XP()
    return XP(
        first_level=max(1, int(_number(data.get('first_level'), defaults.first_level))),
        per_level=int(_number(data.get('per_level'), defaults.per_level)),
    )


def _level_up(value: Any) -> LevelUp:
    data = _object(value)
    defaults = LevelUp()
    return LevelUp(
        base_hp=int(_number(data.get('base_hp'), defaults.base_hp)),
        constitution_per_hp=max(1, int(_number(data.get('constitution_per_hp'), defaults.constitution_per_hp))),
        speed_interval=int(_number(data.get('speed_interval'), defaults.speed_interval)),
    )


def fit_overworld(config: OverworldConfig) -> OverworldConfig:
    """``config`` with sides of at least 4, no more sites than fit and levels within -2..2."""
    width, height = max(4, config.width), max(4, config.height)
    towns, dungeons = max(1, config.town_count), max(1, config.dungeon_count)
    capacity = (width // 2) * (height // 2)
    if towns + dungeons > capacity:
        defaults = OverworldConfig()
        towns = min(defaults.town_count, capacity // 2)
        dungeons = min(defaults.dungeon_count, capacity - towns)

    def level(value: int) -> int:
        return max(-2, min(2, value))

    return replace(config, width=width, height=height, town_count=towns, dungeon_count=dungeons,
                   sea_level=level(config.sea_level), temperature=level(config.temperature),
                   rainfall=level(config.rainfall), ruggedness=level(config.ruggedness))


def _overworld(value: Any) -> OverworldConfig:
    data = _object(value)
    defaults = OverworldConfig()

    def integer(key: str, minimum: int, default: int) -> int:
        setting = data.get(key)
        if type(setting) is int and setting >= minimum:
            return setting
        return default

    width = integer('width', 4, defaults.width)
    height = integer('height', 4, defaults.height)
    towns = integer('town_count', 1, defaults.town_count)
    dungeons = integer('dungeon_count', 1, defaults.dungeon_count)
    levels_min = integer('side_levels_min', 1, defaults.side_levels_min)
    levels_max = max(levels_min, integer('side_levels_max', 1, defaults.side_levels_max))

    def level(key: str) -> int:
        setting = data.get(key)
        return setting if type(setting) is int and -2 <= setting <= 2 else 0

    return fit_overworld(OverworldConfig(
        width, height, towns, dungeons, levels_min, levels_max,
        level('sea_level'), level('temperature'), level('rainfall'), level('ruggedness')))


def load_game_config(path: Path | str = GAME_CONFIG_PATH) -> GameConfig:
    """Load run-wide settings from ``data/game.json``; missing or invalid values use defaults."""
    try:
        with open(path, 'r') as f:
            raw: Any = json.load(f)
    except (OSError, json.JSONDecodeError):
        return GameConfig()
    if not isinstance(raw, dict):
        return GameConfig()
    data: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    final_depth: Any = data.get('final_depth', DEFAULT_FINAL_DEPTH)
    if isinstance(final_depth, bool) or not isinstance(final_depth, int) or final_depth < 1:
        final_depth = DEFAULT_FINAL_DEPTH
    deep_data = _object(data.get('deep_scaling'))
    books = _object(data.get('skill_books'))
    weights = {
        str(slot): _number(w, 1.0) for slot, w in _object(data.get('armour_slot_weights')).items()
    }
    return GameConfig(
        final_depth=final_depth,
        deep_scaling_from_cr=_number(deep_data.get('from_cr'), DEFAULT_DEEP_SCALING_FROM_CR),
        deep_scaling_per_cr=_number(deep_data.get('per_cr'), DEFAULT_DEEP_SCALING_PER_CR),
        monster_skill_per_cr=_number(data.get('monster_skill_per_cr'), 0.0),
        monster_cr_growth=_number(data.get('monster_cr_growth'), 1.0),
        loot_materials=_loot_materials(data.get('loot_materials')),
        gear_loot=_gear_loot(data.get('gear_loot')),
        armour_slot_weights=weights,
        floor_gold=_floor_gold(data.get('floor_gold')),
        skill_books=SkillBooks(_number(books.get('level_chance'), 0.0), _number(books.get('shop_chance'), 0.0)),
        xp=_xp(data.get('xp')),
        level_up=_level_up(data.get('level_up')),
        dark_rooms=_dark_rooms(data.get('dark_rooms')),
        respawn=_respawn(data.get('respawn')),
        overworld=_overworld(data.get('overworld')),
        rest_regen_multiplier=max(1.0, _number(data.get('rest_regen_multiplier'), 1.0)),
    )


# The shipped settings, for code without a ``Game`` at hand (item defense, loot materials).
GAME_CONFIG: GameConfig = load_game_config()

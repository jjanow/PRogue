"""Traps: hidden hazards kept as an overlay (``Game.traps``) rather than tiles in the map.

A ``Trap`` sits on a floor tile and is ``hidden`` until the player finds it: passively
(each turn, for hidden traps on visible tiles within ``passive_radius``) or by searching
(``s``, every trap within ``search_radius``). Only found traps are drawn, described or
avoided by auto-walk; a hidden trap only shows itself when stepped on. Trap types, the
detection and disarm tuning and the per-level scatter come from ``data/traps.json``.

The ``Game``-level actions (``trigger_trap``, ``search``, ``passive_detect``,
``attempt_disarm``, ``scatter_traps``) live here so ``classes/game.py`` only wires keys
and movement to them.
"""
from __future__ import annotations

import json
import os
from classes import effects
from classes import rng as random
from classes.bonuses import total
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from classes.message_log import with_article

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game

TRAPS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'traps.json')

EFFECT_KINDS = ('dart', 'pit', 'teleport', 'alarm', 'summon')

# The old map tile for a trap; saves before 2.7 (and nothing else) still contain it.
LEGACY_TRAP_TILE = '^'


@dataclass(frozen=True)
class TrapType:
    id: str
    name: str
    effect: str
    min_depth: int = 1
    weight: int = 1
    difficulty: int = 10
    damage_min: int = 0
    damage_max: int = 0
    poison_damage: float = 0.0
    poison_turns: int = 0
    noise: float = 0.0
    summon_min: int = 0
    summon_max: int = 0


@dataclass(frozen=True)
class DetectionConfig:
    passive_radius: int = 3
    passive_base: float = 0.05
    search_radius: int = 2
    search_base: float = 0.45
    per_point: float = 0.03
    distance_penalty: float = 0.03
    min_chance: float = 0.01
    max_chance: float = 0.95


@dataclass(frozen=True)
class DisarmConfig:
    base: float = 0.55
    per_point: float = 0.04
    min_chance: float = 0.05
    max_chance: float = 0.95
    fail_trigger_chance: float = 0.5


@dataclass(frozen=True)
class AmbientConfig:
    base: int = 2
    per_depth: float = 0.4
    max: int = 10


def _empty_types() -> dict[str, TrapType]:
    return {}


@dataclass(frozen=True)
class TrapConfig:
    types: dict[str, TrapType] = field(default_factory=_empty_types)
    detection: DetectionConfig = DetectionConfig()
    disarm: DisarmConfig = DisarmConfig()
    ambient: AmbientConfig = AmbientConfig()
    default_type: str = 'dart'


@dataclass
class Trap:
    """One trap on a level. ``kind`` is a ``TrapType.id``."""
    x: int
    y: int
    kind: str
    hidden: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {'x': self.x, 'y': self.y, 'kind': self.kind, 'hidden': self.hidden}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Trap:
        return cls(int(data['x']), int(data['y']), str(data['kind']), bool(data.get('hidden', True)))


def _trap_type_from_dict(raw: dict[str, Any]) -> TrapType:
    effect = str(raw['effect'])
    if effect not in EFFECT_KINDS:
        raise ValueError(f"Trap {raw.get('id')!r} has unknown effect {effect!r}")
    damage: dict[str, Any] = raw.get('damage', {})
    summon: dict[str, Any] = raw.get('summon', {})
    return TrapType(
        id=str(raw['id']),
        name=str(raw['name']),
        effect=effect,
        min_depth=int(raw.get('min_depth', 1)),
        weight=int(raw.get('weight', 1)),
        difficulty=int(raw.get('difficulty', 10)),
        damage_min=int(damage.get('min', 0)),
        damage_max=int(damage.get('max', 0)),
        poison_damage=float(raw.get('poison_damage', 0.0)),
        poison_turns=int(raw.get('poison_turns', 0)),
        noise=float(raw.get('noise', 0.0)),
        summon_min=int(summon.get('min', 0)),
        summon_max=int(summon.get('max', 0)),
    )


def load_trap_config(path: str = TRAPS_PATH) -> TrapConfig:
    """Load ``data/traps.json``. Unknown effects or a missing default type raise ``ValueError``."""
    with open(path, 'r') as f:
        raw: dict[str, Any] = json.load(f)
    types = {t.id: t for t in (_trap_type_from_dict(entry) for entry in raw.get('traps', []))}
    default_type = str(raw.get('default_type', 'dart'))
    if default_type not in types:
        raise ValueError(f"default_type {default_type!r} is not a trap in {path}")
    det: dict[str, Any] = raw.get('detection', {})
    dis: dict[str, Any] = raw.get('disarm', {})
    amb: dict[str, Any] = raw.get('ambient', {})
    d0, s0, a0 = DetectionConfig(), DisarmConfig(), AmbientConfig()
    return TrapConfig(
        types=types,
        detection=DetectionConfig(
            passive_radius=int(det.get('passive_radius', d0.passive_radius)),
            passive_base=float(det.get('passive_base', d0.passive_base)),
            search_radius=int(det.get('search_radius', d0.search_radius)),
            search_base=float(det.get('search_base', d0.search_base)),
            per_point=float(det.get('per_point', d0.per_point)),
            distance_penalty=float(det.get('distance_penalty', d0.distance_penalty)),
            min_chance=float(det.get('min_chance', d0.min_chance)),
            max_chance=float(det.get('max_chance', d0.max_chance)),
        ),
        disarm=DisarmConfig(
            base=float(dis.get('base', s0.base)),
            per_point=float(dis.get('per_point', s0.per_point)),
            min_chance=float(dis.get('min_chance', s0.min_chance)),
            max_chance=float(dis.get('max_chance', s0.max_chance)),
            fail_trigger_chance=float(dis.get('fail_trigger_chance', s0.fail_trigger_chance)),
        ),
        ambient=AmbientConfig(
            base=int(amb.get('base', a0.base)),
            per_depth=float(amb.get('per_depth', a0.per_depth)),
            max=int(amb.get('max', a0.max)),
        ),
        default_type=default_type,
    )


TRAP_CONFIG: TrapConfig = load_trap_config()


def trap_type(kind: str, config: TrapConfig = TRAP_CONFIG) -> TrapType:
    """The type of a trap; an unknown kind (e.g. from an edited save) falls back to the default."""
    return config.types.get(kind) or config.types[config.default_type]


# ----------------------------------------------------------------------
# Pure rules
# ----------------------------------------------------------------------

def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def detection_chance(
    perception: float, difficulty: int, distance: int, active: bool,
    config: DetectionConfig = TRAP_CONFIG.detection,
) -> float:
    """Chance to find one hidden trap this turn: a base (higher when searching), plus
    ``per_point`` per point of Perception above the trap's difficulty, minus
    ``distance_penalty`` per tile away, clamped to [min_chance, max_chance]."""
    base = config.search_base if active else config.passive_base
    chance = base + (perception - difficulty) * config.per_point - distance * config.distance_penalty
    return _clamp(chance, config.min_chance, config.max_chance)


def disarm_skill_bonus(skill_level: float = 0) -> float:
    """Points added to Dex when disarming: ``lockpick_disarm_per_rank`` (2) per Lockpicking rank, in
    proportion between ranks."""
    from classes.skill_system import SETTINGS
    return skill_level * SETTINGS.lockpick_disarm_per_rank


def disarm_chance(
    dexterity: float, difficulty: int, skill: float = 0,
    config: DisarmConfig = TRAP_CONFIG.disarm,
) -> float:
    """Chance to disarm a found trap: ``base`` plus ``per_point`` per point of
    Dex (+ skill bonus) above the trap's difficulty, clamped."""
    chance = config.base + (dexterity + disarm_skill_bonus(skill) - difficulty) * config.per_point
    return _clamp(chance, config.min_chance, config.max_chance)


def ambient_trap_count(depth: int, config: AmbientConfig = TRAP_CONFIG.ambient) -> int:
    """How many random traps a fresh level at ``depth`` gets (besides trap-cluster rooms)."""
    if depth < 1:
        return 0
    return min(config.max, config.base + int(depth * config.per_depth))


def choose_trap_kind(
    depth: int, final_level: bool = False, config: TrapConfig = TRAP_CONFIG,
    rng: random.Random | None = None,
) -> str:
    """A weighted random trap kind allowed at ``depth`` (no pits on the final level)."""
    r = rng or random
    pool = [
        t for t in config.types.values()
        if t.min_depth <= depth and t.weight > 0 and not (final_level and t.effect == 'pit')
    ]
    if not pool:
        return config.default_type
    return r.choices([t.id for t in pool], weights=[t.weight for t in pool])[0]


def lift_trap_tiles(rows: list[list[str]]) -> list[tuple[int, int]]:
    """Turn every legacy ``^`` tile in ``rows`` into floor and return their positions."""
    spots: list[tuple[int, int]] = []
    for y, row in enumerate(rows):
        for x, cell in enumerate(row):
            if cell == LEGACY_TRAP_TILE:
                row[x] = '.'
                spots.append((x, y))
    return spots


def known_trap_at(traps: Iterable[Trap], x: int, y: int) -> Trap | None:
    """The found trap at (x, y), if any; hidden traps are never returned."""
    return next((t for t in traps if not t.hidden and (t.x, t.y) == (x, y)), None)


def trap_at(traps: Iterable[Trap], x: int, y: int) -> Trap | None:
    """The trap at (x, y), hidden or not (for game logic only, never for display)."""
    return next((t for t in traps if (t.x, t.y) == (x, y)), None)


def _chebyshev(ax: int, ay: int, bx: int, by: int) -> int:
    return max(abs(ax - bx), abs(ay - by))


def _visible(visible: Sequence[Sequence[bool]], x: int, y: int) -> bool:
    return 0 <= y < len(visible) and 0 <= x < len(visible[y]) and visible[y][x]


# ----------------------------------------------------------------------
# Game actions
# ----------------------------------------------------------------------

def _reveal(game: Game, trap: Trap, verb: str) -> None:
    trap.hidden = False
    game.trap_events += 1
    game.messages.append(f"You {verb} {with_article(trap_type(trap.kind).name)}!")


def passive_detect(game: Game, config: TrapConfig = TRAP_CONFIG) -> list[Trap]:
    """Each turn: roll to notice every hidden trap on a visible tile within ``passive_radius``."""
    if game.in_town or game.game_over:
        return []
    from classes import perks
    px, py = game.player.x, game.player.y
    found: list[Trap] = []
    reach = perks.modify(game.player, 'trap_range', config.detection.passive_radius)
    for trap in game.traps:
        if not trap.hidden or not _visible(game.visible, trap.x, trap.y):
            continue
        dist = _chebyshev(px, py, trap.x, trap.y)
        if dist > reach:
            continue
        chance = detection_chance(_trap_sense(game.player), trap_type(trap.kind, config).difficulty,
                                  dist, active=False, config=config.detection)
        if random.random() < chance:
            _reveal(game, trap, "notice")
            _trap_lesson(game, trap, True)
            found.append(trap)
    return found


def _trap_sense(player: Entity) -> float:
    """The Perception that finds traps: the stat plus the skill's ``perception_bonus``."""
    from classes.character_values import trap_sense_sources
    return total(trap_sense_sources(player))


def _trap_lesson(game: Game, trap: Trap, found: bool) -> None:
    """Perception learns from a trap found, and half as much from one found the hard way."""
    from classes import skill_system
    game.messages.extend(skill_system.practice(
        game.player, skill_system.PERCEPTION, 'trap_found', skill_system.depth_difficulty(game.dungeon_level),
        skill_system.place(game.dungeon_id, game.dungeon_level, trap.x, trap.y), found))


def search(game: Game, config: TrapConfig = TRAP_CONFIG) -> list[Trap]:
    """The search command: roll for every hidden trap within ``search_radius`` (with line of sight)."""
    px, py = game.player.x, game.player.y
    found: list[Trap] = []
    for trap in game.traps:
        if not trap.hidden:
            continue
        dist = _chebyshev(px, py, trap.x, trap.y)
        if dist > config.detection.search_radius:
            continue
        if dist > 0 and not _visible(game.visible, trap.x, trap.y):
            continue
        chance = detection_chance(_trap_sense(game.player), trap_type(trap.kind, config).difficulty,
                                  dist, active=True, config=config.detection)
        if random.random() < chance:
            _reveal(game, trap, "find")
            _trap_lesson(game, trap, True)
            found.append(trap)
    if not found:
        game.messages.append("You search carefully but find nothing.")
    return found


def adjacent_known_traps(game: Game) -> list[Trap]:
    """Found traps under or next to the player (the ones ``D`` can reach)."""
    px, py = game.player.x, game.player.y
    return [t for t in game.traps if not t.hidden and _chebyshev(px, py, t.x, t.y) <= 1]


def attempt_disarm(game: Game, trap: Trap, config: TrapConfig = TRAP_CONFIG) -> bool:
    """Try to disarm ``trap``. Success removes it; failure may set it off
    (``fail_trigger_chance``). Returns True when it was disarmed."""
    from classes import perks, skill_system
    ttype = trap_type(trap.kind, config)
    chance = perks.tinkering(game.player, disarm_chance(
        game.player.get_stat('dexterity'), ttype.difficulty, skill_system.disarm_rank(game.player), config=config.disarm))
    disarmed = random.random() < chance
    game.messages.extend(skill_system.practice(
        game.player, skill_system.LOCKPICKING, 'disarm_attempt', skill_system.depth_difficulty(game.dungeon_level),
        skill_system.place(game.dungeon_id, game.dungeon_level, trap.x, trap.y), disarmed))
    if disarmed:
        if trap in game.traps:
            game.traps.remove(trap)
        game.trap_events += 1
        game.messages.append(f"You disarm the {ttype.name}.")
        perks.emit(game.player, 'disarm')
        return True
    if random.random() < perks.modify(game.player, 'sprung', config.disarm.fail_trigger_chance):
        game.messages.append(f"You fumble and set off the {ttype.name}!")
        _go_off(game, trap, config)
    else:
        game.messages.append(f"You fail to disarm the {ttype.name}.")
    return False


def trigger_trap(game: Game, trap: Trap, config: TrapConfig = TRAP_CONFIG) -> None:
    """The player stepped on ``trap``: it goes off, unless a perk (``sprung``) keeps it from that.
    Either way it is known from now on (it stays armed)."""
    from classes import perks
    chance = perks.modify(game.player, 'sprung', 1)
    if chance < 1 and random.random() >= chance:
        name = trap_type(trap.kind, config).name
        game.messages.append(f"The {name} clicks under your foot, but you are off it before it can go off.")
        if trap.hidden:
            _trap_lesson(game, trap, False)
        trap.hidden = False
        game.trap_events += 1
        return
    _go_off(game, trap, config)


def _go_off(game: Game, trap: Trap, config: TrapConfig) -> None:
    """What ``trap`` does to the player."""
    ttype = trap_type(trap.kind, config)
    if trap.hidden:
        game.messages.append(f"You trigger a hidden {ttype.name}!")
        _trap_lesson(game, trap, False)
    trap.hidden = False
    game.trap_events += 1
    effect = ttype.effect
    if effect == 'dart':
        _dart(game, ttype)
    elif effect == 'pit':
        _pit(game, ttype)
    elif effect == 'teleport':
        _teleport(game)
    elif effect == 'alarm':
        _alarm(game, trap, ttype)
    elif effect == 'summon':
        _summon(game, ttype)


def _hurt(game: Game, ttype: TrapType, text: str) -> bool:
    """Say ``text`` and roll the trap's damage on the player. Returns False if the player died."""
    if ttype.damage_max <= 0:
        game.messages.append(text)
        return True
    dmg = game.player.resisted('physical', random.randint(ttype.damage_min, ttype.damage_max))
    game.player.health -= dmg
    game.messages.append(f"{text} (-{dmg} HP)")
    if game.player.health <= 0:
        game.killed_by = "a trap"
        game.handle_player_death()
        return False
    return True


def _dart(game: Game, ttype: TrapType) -> None:
    if not _hurt(game, ttype, "A poisoned dart hits you!"):
        return
    if ttype.poison_turns > 0:
        game.messages.append(game.player.apply_poison(ttype.poison_damage, ttype.poison_turns))


def _pit(game: Game, ttype: TrapType) -> None:
    if game.is_final_depth() or game.in_town:
        _hurt(game, ttype, "The floor gives way into a shallow pit.")
        return
    if not _hurt(game, ttype, "The floor gives way and you fall through!"):
        return
    game.next_level()


def _teleport(game: Game) -> None:
    pos = game.get_random_floor()
    if pos is None:
        game.messages.append("The air shimmers, but nothing happens.")
        return
    game.player.x, game.player.y = pos
    effects.remove(game.player, effects.ROOT)
    game.messages.append("The world twists around you!")
    game.invalidate_flow_field()
    game.update_fov()


def _alarm(game: Game, trap: Trap, ttype: TrapType) -> None:
    game.messages.append("A shrill alarm echoes through the level!")
    game.emit_noise(trap.x, trap.y, ttype.noise)
    for enemy in game.enemies:
        if enemy.health > 0 and enemy.ai_state.state in ('asleep', 'idle'):
            enemy.ai_state.state = 'alert'


def _summon(game: Game, ttype: TrapType) -> None:
    count = random.randint(ttype.summon_min, max(ttype.summon_min, ttype.summon_max))
    if game.summon_monsters(count):
        game.messages.append("You hear monsters rushing toward you!")
    else:
        game.messages.append("Something howls in the distance, but nothing comes.")


def scatter_traps(
    game: Game, cluster_spots: Iterable[tuple[int, int]] = (), config: TrapConfig = TRAP_CONFIG,
) -> None:
    """Fill ``game.traps`` for a freshly generated level: one trap per trap-cluster spot plus
    ``ambient_trap_count`` on random floor tiles, all away from the stairs and the arrival zone."""
    depth = game.dungeon_level
    final_level = game.is_final_depth()
    taken: set[tuple[int, int]] = set()
    stairs = {(game.stairs_x, game.stairs_y), (game.stairs_up_x, game.stairs_up_y)}

    def add(x: int, y: int) -> None:
        taken.add((x, y))
        game.traps.append(Trap(x, y, choose_trap_kind(depth, final_level, config)))

    for x, y in cluster_spots:
        if (x, y) not in taken and (x, y) not in stairs \
                and not game._in_arrival_zone(x, y):  # pyright: ignore[reportPrivateUsage]
            add(x, y)
    tiles = [
        (x, y)
        for y in range(game.height)
        for x in range(game.width)
        if game.map[y][x] == '.'
        and (x, y) not in stairs
        and (x, y) not in taken
        and not game._in_arrival_zone(x, y)  # pyright: ignore[reportPrivateUsage]
    ]
    random.shuffle(tiles)
    for x, y in tiles[:ambient_trap_count(depth, config.ambient)]:
        add(x, y)


def safe_path(game: Game, target: tuple[int, int]) -> list[tuple[int, int]] | None:
    """Shortest walk from the player to ``target`` that steps on no found trap
    (the target itself excepted), or None. Hidden traps play no part."""
    start = (game.player.x, game.player.y)
    blocked = {(t.x, t.y) for t in game.traps if not t.hidden} - {target}
    prev: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    queue: deque[tuple[int, int]] = deque([start])
    while queue:
        cur = queue.popleft()
        if cur == target:
            path: list[tuple[int, int]] = []
            node: tuple[int, int] | None = cur
            while node is not None:
                path.append(node)
                node = prev[node]
            path.reverse()
            return path
        cx, cy = cur
        for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            nxt = (cx + dx, cy + dy)
            nx, ny = nxt
            if nxt in prev or nxt in blocked:
                continue
            if not (0 <= nx < game.width and 0 <= ny < game.height):
                continue
            if game.is_valid_move(nx, ny) or (game.map[ny][nx] == '+' and nxt not in game.locked_doors):
                prev[nxt] = cur
                queue.append(nxt)
    return None

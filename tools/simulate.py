"""Headless simulation harness: numbers for balance questions instead of hand play-tests.

Run ``python tools/simulate.py <probe> [options]``; ``python tools/simulate.py all`` runs every probe.

Probes:
  runs    a bot plays whole runs per class (explore, fight, rest, eat, quaff, descend) and reports
          depth reached, cause of death, turns per level, character level and skill values
  duel    melee duels: each class at a given level against the monster pool of each depth
  levels  generated levels by depth: monsters (count, HP, strength), traps, locked doors, items
  shops   town stock at depth 1 against each class's starting gold
  altar   altar blessing odds by piety, forge cost and failure odds by enchantment
  skills  practice needed per 100 points of a skill, by cost multiplier
  perks   the change in deaths one perk makes in the depth slices where a character could own it;
          by itself (``--depths auto``) it first runs characters without a perk at PERK_DEPTHS and
          leaves out the depths where under PERK_MIN_DEATHS % of them die: no perk can break the
          bound by saving lives there
  masteries  the same for a whole mastery, where a character first has one and near the end
  spells  ball and beam spells cast on real levels: hits, self hits, errors
  slices  short runs that start on a depth with a character as a full run brings there
  check   the slices of CHECK_DEPTHS against the committed baseline
  pace    skill values a full run ends with: practice recorded in one-floor slices of every
          depth, played back floor by floor with the skill points of each level
  gold    what a run earns by each depth (one-floor slices of every depth, added up) against what
          trainers charge

Every probe seeds the run RNG (``classes.rng``), so a seed gives the same numbers on the same
code. Run records the game writes on death go to a temporary
folder that is removed afterwards.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import statistics
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Optional, Sequence
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from classes import features as room_features  # noqa: E402
from classes import morgue  # noqa: E402
from classes import masteries, perks  # noqa: E402
from classes import rng as random  # noqa: E402
from classes.borg import Borg, BorgStats as RunResult, chebyshev  # noqa: E402
from classes import skill_system, training  # noqa: E402
from classes.class_loader import all_classes, apply_class, apply_class_bonuses, get_class  # noqa: E402
from classes.combat_system import CombatSystem  # noqa: E402
from classes.entity import Entity  # noqa: E402
from classes.game import Game  # noqa: E402
from classes.game_config import GAME_CONFIG  # noqa: E402
from classes.item import GOLD_MATERIAL, Equipment  # noqa: E402
from classes.item_loader import all_consumables, all_equipment, forge_equipment, is_artifact  # noqa: E402
from classes.monster_loader import all_monsters, spawnable_monsters  # noqa: E402
from classes.options import Options  # noqa: E402
from classes.race_loader import all_races  # noqa: E402
from classes.shop import SHOP_CONFIG, make_shop, sell_offer  # noqa: E402
from classes.spell_system import SPELLS, cast as resolve_cast  # noqa: E402
from classes.systems import turn_system  # noqa: E402

ATTRIBUTES = (
    'strength', 'dexterity', 'constitution', 'intelligence',
    'willpower', 'charisma', 'appearance', 'perception',
)
# The 20 point-buy points (base 10 everywhere) a sensible player of each class would spend.
POINT_BUY: dict[str, dict[str, int]] = {
    'Warrior': {'strength': 8, 'constitution': 8, 'dexterity': 4},
    'Ranger': {'dexterity': 8, 'constitution': 6, 'perception': 6},
    'Mage': {'intelligence': 8, 'willpower': 6, 'constitution': 6},
    'Rogue': {'dexterity': 8, 'constitution': 6, 'strength': 6},
    'Cleric': {'willpower': 6, 'strength': 6, 'constitution': 8},
}


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def class_names() -> list[str]:
    return [c.name for c in all_classes]


def make_stats(class_name: str, race_name: str = 'Human') -> dict[str, int]:
    """Point-buy stats for ``class_name`` plus race and class bonuses, as creation does."""
    cls = get_class(class_name)
    if cls is None:
        raise ValueError(f"Unknown class {class_name!r}")
    race = next(r for r in all_races if r.name == race_name)
    spend = POINT_BUY.get(class_name, {})
    base = {a: 10 + spend.get(a, 0) for a in ATTRIBUTES}
    return apply_class_bonuses({a: max(1, base[a] + race.bonuses.get(a, 0)) for a in ATTRIBUTES}, cls)


def make_game(class_name: str, seed: int, race_name: str = 'Human') -> Game:
    """A new headless game with a player of ``class_name``, set up as ``pRoguelike.main`` does."""
    game = Game(30, 100, None, seed=seed, start_in_town=True)
    # Fixed options, not the player's options.json: no auto-pickup (the borg picks up what it
    # wants itself), no hints or "more" pages.
    game.options = Options(auto_pickup_gold=False, auto_pickup_ammo=False, tutorial_hints=False,
                           more_prompt=False)
    player = game.player
    player.name = f"Bot{seed}"
    player.race = race_name
    for stat, value in make_stats(class_name, race_name).items():
        setattr(player, stat, value)
    player.max_health = 50 + player.constitution * 5
    player.health = player.max_health
    cls = get_class(class_name)
    assert cls is not None
    race = next(r for r in all_races if r.name == race_name)
    apply_class(player, cls, race.spells, [])
    # The probes measure the main dungeon alone: its last stair is never sealed.
    game.cleared_dungeons = {site.id for site in game.side_dungeons()}
    return game


class _MorgueToTemp:
    """Send the run records the game writes on death to a temporary folder (removed on exit)."""

    def __enter__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix='progue-sim-')
        self._saved = (morgue.MORGUE_DIR, morgue.SCORES_PATH)
        morgue.MORGUE_DIR = os.path.join(self._tmp.name, 'morgues')
        morgue.SCORES_PATH = os.path.join(self._tmp.name, 'scores.json')

    def __exit__(self, *exc: object) -> None:
        morgue.MORGUE_DIR, morgue.SCORES_PATH = self._saved
        self._tmp.cleanup()


def play_run(class_name: str, seed: int, max_turns: int = 20000) -> RunResult:
    with _MorgueToTemp():
        game = make_game(class_name, seed)
        bot = Borg(game, knows_all=True, forced_descent=True, max_turns=max_turns)
        bot.result.seed = seed
        return bot.run()


# ---------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------

def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    cells = [[str(h) for h in headers]] + [[f"{c:.2f}" if isinstance(c, float) else str(c) for c in r] for r in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]
    lines = ['  '.join(c.rjust(w) if j else c.ljust(w) for j, (c, w) in enumerate(zip(row, widths))) for row in cells]
    lines.insert(1, '  '.join('-' * w for w in widths))
    return '\n'.join(lines)


def probe_runs(classes: Sequence[str], seeds: Sequence[int], max_turns: int) -> str:
    out: list[str] = []
    rows: list[list[object]] = []
    all_results: list[RunResult] = []
    for name in classes:
        results = [play_run(name, s, max_turns) for s in seeds]
        all_results += results
        depths = [r.depth for r in results]
        ends = Counter(r.end for r in results)
        rows.append([
            name, len(results), statistics.median(depths), min(depths), max(depths),
            statistics.median([r.level for r in results]),
            statistics.median([r.turns for r in results]),
            statistics.median([r.kills for r in results]),
            ', '.join(f"{k} {v}" for k, v in ends.most_common()),
        ])
    out.append("Bot runs: depth reached, character level, turns, kills")
    out.append(_table(['class', 'runs', 'depth med', 'min', 'max', 'clvl med', 'turns med', 'kills med', 'ended'], rows))

    killers = Counter(r.killed_by for r in all_results if r.end == 'died')
    out.append("\nKilled by (all classes): " + ', '.join(f"{k} {v}" for k, v in killers.most_common(12)))

    death_depth: dict[str, Counter[int]] = {n: Counter() for n in classes}
    for r in all_results:
        if r.end == 'died':
            death_depth[r.class_name][r.depth] += 1
    out.append("Deaths by depth: " + '; '.join(
        f"{n}: " + ' '.join(f"d{d}x{c}" for d, c in sorted(death_depth[n].items())) for n in classes))

    depth_rows: list[list[object]] = []
    max_depth = max((max(r.turns_per_depth, default=0) for r in all_results), default=0)
    for d in range(1, max_depth + 1):
        turns = [r.turns_per_depth[d] for r in all_results if d in r.turns_per_depth]
        lvls = [r.level_at_depth[d] for r in all_results if d in r.level_at_depth]
        if turns:
            depth_rows.append([d, len(turns), statistics.median(turns), statistics.median(lvls)])
    out.append("\nPer depth (runs that cleared it): turns spent, character level on leaving")
    out.append(_table(['depth', 'cleared', 'turns med', 'clvl med'], depth_rows))

    skill_rows: list[list[object]] = []
    for name in classes:
        values: dict[str, list[int]] = {}
        results = [r for r in all_results if r.class_name == name]
        for r in results:
            for k, v in r.skill_values.items():
                values.setdefault(k, []).append(v)
        skill_rows.append([name, ', '.join(f"{k} {statistics.median(v):g}" for k, v in sorted(values.items()))])
    out.append("\nSkill values at the end of the run (median over runs that have the skill)")
    out.append(_table(['class', 'skills'], skill_rows))
    def med(n: str, f: Callable[[RunResult], float]) -> float:
        return statistics.median([f(r) for r in all_results if r.class_name == n])
    use_rows = [[n, med(n, lambda r: r.potions), med(n, lambda r: r.casts), med(n, lambda r: r.shots),
                 med(n, lambda r: r.meals), med(n, lambda r: r.food_left), med(n, lambda r: r.forced_descents)]
                for n in classes]
    out.append("\nPer run (median): healing items used, spells cast, shots fired, meals eaten, food left at the end, "
               "levels left without finding the stair")
    out.append(_table(['class', 'heals', 'casts', 'shots', 'meals', 'food left', 'no stair'], use_rows))
    return '\n'.join(out)


def depth_pool(depth: int) -> list[object]:
    pool = spawnable_monsters(all_monsters)
    min_cr = max(0.1, (depth - 1) * 0.5)
    max_cr = depth * 0.5 + 0.5
    return [m for m in pool if min_cr <= m.challenge_rating <= max_cr] or list(pool)


def _monster_at_depth(game: Game, depth: int) -> Entity:
    game.dungeon_level = depth
    template = game.get_monster_template()
    return game._make_enemy_from_template(template, 0, 0)  # pyright: ignore[reportPrivateUsage]


def duel(player: Entity, monster: Entity, max_rounds: int = 200) -> tuple[bool, float]:
    """Trade melee blows (player first, monster speed ignored) until one falls: (won, HP fraction left)."""
    msgs: list[str] = []
    monster.ai_state.state = 'alert'
    for _ in range(max_rounds):
        if CombatSystem.combat(player, monster, msgs):
            return True, player.health / player.max_health
        if CombatSystem.combat(monster, player, msgs) or player.health <= 0:
            return False, 0.0
        msgs.clear()
    return False, player.health / player.max_health


def _levelled_player(class_name: str, level: int, seed: int) -> Entity:
    game = make_game(class_name, seed)
    p = game.player
    while p.level < level:
        p.gain_xp(p.xp_to_next_level - p.xp)
        Borg.spend_stat_picks(p)
    p.health = p.max_health
    return p


def probe_duel(classes: Sequence[str], depths: Sequence[int], trials: int, seed: int,
               level_for_depth: Callable[[int], int]) -> str:
    rows: list[list[object]] = []
    stat_rows: list[list[object]] = []
    with _MorgueToTemp():
        arena = make_game(classes[0], seed)
        for d in depths:
            lvl = level_for_depth(d)
            row: list[object] = [d, lvl]
            hp: list[float] = []
            strength: list[float] = []
            for name in classes:
                wins = 0
                left: list[float] = []
                for t in range(trials):
                    player = _levelled_player(name, lvl, seed + t)
                    random.seed(seed * 1000 + d * 100 + t)
                    monster = _monster_at_depth(arena, d)
                    hp.append(monster.max_health)
                    strength.append(monster.strength)
                    won, frac = duel(player, monster)
                    wins += won
                    if won:
                        left.append(frac)
                row.append(f"{100 * wins // trials}% ({statistics.median(left):.0%})" if left else "0%")
            rows.append(row)
            stat_rows.append([d, statistics.median(hp), max(hp), statistics.median(strength), max(strength)])
    out = ["Melee duels: win rate (median HP left when won); player at the level shown, full HP, one monster"]
    out.append(_table(['depth', 'clvl', *classes], rows))
    out.append("\nMonsters met in those duels")
    out.append(_table(['depth', 'HP med', 'HP max', 'str med', 'str max'], stat_rows))
    return '\n'.join(out)


def _level_samples(depths: Sequence[int], per_depth: int, seed: int) -> Iterator[tuple[int, Game]]:
    with _MorgueToTemp():
        game = make_game(class_names()[0], seed)
        game.in_town = False
        for d in depths:
            for i in range(per_depth):
                random.seed(seed * 1000 + d * 100 + i)
                game.dungeon_level = d
                game.max_depth = d
                game.enemies = []
                game.items = []
                game._generate_random_level()  # pyright: ignore[reportPrivateUsage]
                yield d, game


def probe_levels(depths: Sequence[int], per_depth: int, seed: int) -> str:
    rows: list[list[object]] = []
    for d in depths:
        enemies: list[int] = []
        hp: list[float] = []
        strength: list[float] = []
        traps: list[int] = []
        locks: list[int] = []
        items: list[int] = []
        shops = 0
        names: Counter[str] = Counter()
        for _, g in _level_samples([d], per_depth, seed):
            enemies.append(len(g.enemies))
            hp += [e.max_health for e in g.enemies]
            strength += [e.strength for e in g.enemies]
            names.update(e.name for e in g.enemies)
            traps.append(len(g.traps))
            locks.append(len(g.locked_doors))
            items.append(len(g.items))
            shops += bool(g.shops)
        rows.append([
            d, statistics.mean(enemies), statistics.median(hp) if hp else 0, max(hp, default=0),
            statistics.median(strength) if strength else 0, statistics.mean(traps), statistics.mean(locks),
            statistics.mean(items), f"{shops}/{per_depth}", ', '.join(n for n, _ in names.most_common(3)),
        ])
    out = [f"Generated levels ({per_depth} per depth)"]
    out.append(_table(['depth', 'monsters', 'HP med', 'HP max', 'str med', 'traps', 'locked', 'items', 'shop',
                       'most common'], rows))
    return '\n'.join(out)


def probe_shops(classes: Sequence[str], depth: int, samples: int, seed: int) -> str:
    rng = random.Random(seed)
    rows: list[list[object]] = []
    for name in classes:
        cls = get_class(name)
        assert cls is not None
        stats = make_stats(name)
        gold = cls.gold
        cha, app = stats['charisma'], stats['appearance']
        for kind_id, kind in SHOP_CONFIG.kinds.items():
            if kind.services:
                prices = [s.price for s in kind.services]
                rows.append([name, gold, kind.name, '-', f"services {min(prices)}-{max(prices)}", '-'])
                continue
            afford: list[int] = []
            cheapest: list[int] = []
            counts: list[int] = []
            for _ in range(samples):
                shop = make_shop(kind_id, 0, 0, depth, rng=rng)
                prices = [shop.price_of(e, cha, app) for e in shop.stock]
                counts.append(len(prices))
                afford.append(sum(p <= gold for p in prices))
                cheapest.append(min(prices) if prices else 0)
            rows.append([name, gold, kind.name, statistics.median(counts), statistics.median(cheapest),
                         statistics.median(afford)])
    out = [f"Town shops at depth {depth} ({samples} restocks each): what starting gold buys (class stats as the bot builds them)"]
    out.append(_table(['class', 'gold', 'shop', 'stock', 'cheapest', 'affordable'], rows))
    return '\n'.join(out)


def probe_altar(samples: int, seed: int) -> str:
    altar = room_features.FEATURES.altar
    forge = room_features.FEATURES.forge
    rng = random.Random(seed)
    rows: list[list[object]] = []
    step = max(1, altar.max_piety // 10)
    for piety in range(0, altar.max_piety + 1, step):
        rows.append([piety, room_features.blessing_chance(piety, altar)])
    out = [f"Altar: blessing chance by piety (max {altar.max_piety}; a prayer costs {altar.piety_per_prayer}, "
           f"a sacrifice gives {altar.sacrifice_piety} + 1 per {altar.sacrifice_gold_per_piety} gold, "
           f"at most {altar.max_sacrifice_piety}; {altar.prayers} prayers per altar)"]
    out.append(_table(['piety', 'bless %'], rows))
    frows: list[list[object]] = []
    from classes.item_loader import all_equipment
    base = next(e for e in all_equipment if e.slot == 'weapon')
    for ench in range(0, forge.max_enchantment):
        item = Equipment.from_dict(base.to_dict())
        item.enchantment = ench
        frows.append([f"+{ench}->+{ench + 1}", room_features.forge_cost(item, forge),
                      room_features.forge_fail_chance(item, forge)])
    # Expected gold and tries from +0 to the top, with failures applied as rolled.
    totals: list[int] = []
    reached: list[int] = []
    for _ in range(samples):
        item = Equipment.from_dict(base.to_dict())
        gold = 0
        for _try in range(forge.uses):
            if not room_features.can_forge(item, forge) or item.cursed:
                break
            gold += room_features.forge_cost(item, forge)
            room_features.roll_forge(item, forge, rng)
        totals.append(gold)
        reached.append(item.enchantment)
    out.append(f"\nForge ({forge.uses} uses per forge, max +{forge.max_enchantment})")
    out.append(_table(['step', 'cost', 'fail'], frows))
    out.append(f"One forge used to the end from +0: median gold {statistics.median(totals)}, "
               f"median result +{statistics.median(reached):g} (range {min(reached)}..{max(reached)})")
    return '\n'.join(out)


def probe_skills() -> str:
    settings = skill_system.SETTINGS
    mults = sorted({s.cost_multiplier for s in skill_system.SKILL_CONFIG.skills.values()} | {0.5, 1.0})
    rows: list[list[object]] = []
    dummy = Entity(0, 0, '@', 'Dummy', 10, 0, 0)
    step = skill_system.RANK_POINTS
    for target in range(step, settings.max_value + 1, step):
        row: list[object] = [target]
        for m in mults:
            total = 0.0
            for start in range(0, target, step):
                dummy.skills.values['Stealth'] = start
                dummy.skills.aptitudes['Stealth'] = m
                total += step * skill_system.progress_needed(dummy, 'Stealth')
            row.append(round(total))
        rows.append(row)
    out = ["Skills: practice from 0 to each value, by cost multiplier "
           f"(gains per event: {', '.join(f'{k} {v:g}' for k, v in settings.gains.items())})"]
    out.append(_table(['value', *[f"x{m:g}" for m in mults]], rows))
    out.append(f"Skill points: {settings.points_per_level} per character level; "
               "the run probe shows the values bots actually reach")
    return '\n'.join(out)


def probe_spells(depths: Sequence[int], trials: int, seed: int) -> str:
    area = [s for s in SPELLS.values() if s.targeting in ('ball', 'beam')]
    rows: list[list[object]] = []
    for spell in area:
        hits: list[int] = []
        self_hits = 0
        stray_self = 0
        errors: Counter[str] = Counter()
        casts = 0
        for _, g in _level_samples(depths, trials, seed):
            p = g.player
            p.max_mana = p.mana = 999
            p.max_health = p.health = 9999
            room = random.choice(g.rooms)
            floor = [(x, y) for y in range(room[1], room[1] + room[3]) for x in range(room[0], room[0] + room[2])
                     if g.map[y][x] == '.']
            if len(floor) < 4:
                continue
            spots = random.sample(floor, 4)
            p.x, p.y = spots[0]
            g.enemies = []
            for x, y in spots[1:]:
                e = _monster_at_depth(g, g.dungeon_level)
                e.x, e.y = x, y
                e.max_health = e.health = 9999
                g.enemies.append(e)
            aim = (g.enemies[0].x, g.enemies[0].y)
            msgs: list[str] = []
            try:
                result = resolve_cast(p, spell, aim, g.map, [p, *g.enemies], msgs, player=p)
            except Exception as exc:  # report, keep going
                errors[type(exc).__name__] += 1
                continue
            casts += 1
            if result is None:
                errors['refused'] += 1
                continue
            hits.append(sum(1 for v in result.hits if v is not p))
            if p in result.hits:
                self_hits += 1
                stray_self += spell.targeting != 'ball' or chebyshev(p.x, p.y, *aim) > spell.radius
        rows.append([spell.name, spell.targeting, casts, statistics.mean(hits) if hits else 0,
                     max(hits, default=0), self_hits, stray_self, ', '.join(f"{k} {v}" for k, v in errors.items()) or 'none'])
    out = ["Area spells cast at the first of 3 monsters placed at random in one room of a generated level",
           "(self hits: the caster stood in the blast; aimed beyond: of those, aimed farther than the radius, where a nearer creature on the line set the ball off)"]
    out.append(_table(['spell', 'kind', 'casts', 'hits avg', 'hits max', 'self hits', 'aimed beyond', 'errors'], rows))
    return '\n'.join(out)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def default_level_for_depth(depth: int) -> int:
    """Target character level after clearing ``depth``."""
    return depth + 1


# ---------------------------------------------------------------------------
# Depth slices and the quick balance check
# ---------------------------------------------------------------------------

# A slice character represents a full bot run arriving on the depth: about one level gained per
# floor, every slot filled from depth 3-5, trained class skills, and about three healing potions.
SLICE_POTIONS = ('Health Potion', 3)
SLICE_THROWN = 6
SLICE_GOLD = 1000
SLICE_SPARE_POTIONS = 10


def slice_level_for_depth(depth: int) -> int:
    """Character level of a full bot run arriving on ``depth``."""
    return max(1, depth)


# Skills every full run picks up by fighting, whatever its class (``pace`` probe).
SLICE_PRACTISED = (skill_system.LIGHT_ARMOUR, skill_system.HEAVY_ARMOUR, skill_system.DODGING, skill_system.FIRST_AID)


def slice_skill_value(start: int, depth: int) -> int:
    """What a class skill that starts at ``start`` has reached on arriving on ``depth`` (``pace`` probe)."""
    return start + (30 if start >= 200 else 25) * (depth - 1)


def slice_enchantment(depth: int) -> int:
    return (depth + 1) // 6
BASELINE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'balance_baseline.json')
CHECK_CLASSES = ('Warrior', 'Rogue', 'Mage', 'Ranger', 'Cleric')
# 100 slices (user, s46: a baseline needs no more runs than that).
CHECK_DEPTHS = (1, 5, 9, 14, 19)
DEFAULT_DEPTHS = '1,3,5,8,10,12,15,18,20'
CHECK_SEEDS = tuple(range(1, 5))


@dataclass(frozen=True)
class SliceResult:
    """One depth slice: the bot starts on ``depth`` and plays until it reaches ``depth + levels``."""
    class_name: str
    depth: int
    seed: int
    died: bool
    killed_by: str
    died_on: int
    turns: int
    end: str
    uses: int = 0  # how often the perk under test did something
    low: float = 1.0  # the lowest share of its health the character fell to
    used: dict[str, int] = field(default_factory=dict[str, int], compare=False)  # how often each perk did something


def _slice_gear(game: Game, depth: int, skill: str = '') -> None:
    """Gear and train a character as a full bot run reaching ``depth`` would be: from depth 3 every
    slot filled (the kit's pieces re-made) in a material for the depth with ``slice_enchantment``
    (known, never cursed), class skills raised, and a few healing potions. With a weapon ``skill``
    the class's weapon makes way for one of that skill, if it is of another."""
    p = game.player
    enchant = slice_enchantment(depth)
    for slot in p.equipment.values():
        worn = slot['item']
        if worn is None and depth < 3:
            continue
        if worn is not None:
            template = next((t for t in all_equipment if worn.name.endswith(' ' + t.name)), None)
        else:
            want = 'ring' if slot['name'].startswith('ring') else slot['name']
            pool = [t for t in all_equipment if t.slot.startswith(want)]
            if slot['name'] == 'missile weapon' and not any(i.is_ammo for i, _ in p.get_inventory_items()):
                pool = []
            template = random.choice(pool) if pool else None
        if template is None:
            continue
        piece = forge_equipment(template, depth=depth, enchant=False)
        piece.enchantment, piece.cursed, piece.enchant_known, piece.curse_known = enchant, False, True, True
        slot['item'] = None
        p.add_item(piece)
        p.equip_item(piece)
    _skill_weapon(p, skill, depth)
    _skill_armour(p, skill, depth)
    _skill_pack(p, skill)
    for name, start in list(p.skills.values.items()):
        if start > 0:
            p.skills.values[name] = slice_skill_value(start, depth)
    for name in SLICE_PRACTISED:
        p.skills.values.setdefault(name, 20 * (depth - 1))
    potion = next(c for c in all_consumables if c.name == SLICE_POTIONS[0])
    p.add_item(potion, SLICE_POTIONS[1])


def _skill_weapon(p: Entity, skill: str, depth: int) -> None:
    """Swap the wielded weapon for one of ``skill``. A thrower gets ``SLICE_THROWN`` more to
    throw and no launcher, or it would never throw. For Unarmed every weapon goes, the launcher too."""
    if skill == skill_system.UNARMED:
        for slot in p.equipment.values():
            if slot['item'] is not None and slot['item'].is_weapon:
                slot['item'] = None
        return
    pool = [t for t in all_equipment if t.slot == 'weapon' and t.skill == skill]
    if not pool or p.melee_weapon is not None and p.melee_weapon.skill == skill:
        return
    pieces = [forge_equipment(random.choice(pool), depth=depth, enchant=False)
              for _ in range(1 + (SLICE_THROWN if skill == skill_system.THROWN else 0))]
    for piece in pieces:
        piece.enchantment, piece.cursed = slice_enchantment(depth), False
        piece.enchant_known = piece.curse_known = True
        p.add_item(piece)
    for slot in p.equipment.values():
        if slot['name'] == 'weapon' or slot['name'] == 'missile weapon' and skill == skill_system.THROWN:
            slot['item'] = None
    p.equip_item(pieces[0])


def _skill_pack(p: Entity, skill: str) -> None:
    """What some perks of ``skill`` spend: gold for Bartering, potions nobody here would drink for Item Lore."""
    if skill == skill_system.BARTERING:
        p.money += SLICE_GOLD
    if skill == skill_system.ITEM_LORE:
        p.add_item(next(c for c in all_consumables if c.name == 'Minor Mana Potion'), SLICE_SPARE_POTIONS)


def _skill_armour(p: Entity, skill: str, depth: int) -> None:
    """Swap the body armour for a suit ``skill`` works in, if it is of the other weight (Dodging: any light one)."""
    want = {skill_system.DODGING: skill_system.LIGHT_ARMOUR}.get(skill, skill)
    if want not in (skill_system.LIGHT_ARMOUR, skill_system.HEAVY_ARMOUR) or skill_system.armour_skill(p) == want:
        return
    limit = skill_system.SETTINGS.light_armour_max_weight
    pool = [t for t in all_equipment if t.slot == 'armor' and (t.weight <= limit) == (want == skill_system.LIGHT_ARMOUR)]
    piece = forge_equipment(random.choice(pool), depth=depth, enchant=False)
    piece.enchantment, piece.cursed, piece.enchant_known, piece.curse_known = slice_enchantment(depth), False, True, True
    next(slot for slot in p.equipment.values() if slot['name'] == 'armor')['item'] = None
    p.add_item(piece)
    p.equip_item(piece)


def _skill_spells(p: Entity, skill: str) -> None:
    """Someone devoted to a school of magic knows its spells, as far as mana and level allow."""
    p.known_spells += [s.id for s in SPELLS.values() if skill_system.school_skill(s.school) == skill
                       and s.id not in p.known_spells and s.mana_cost <= p.max_mana and s.level <= p.level]


def perk_skill_value(depth: int) -> int:
    """A skill the character is devoted to when it reaches ``depth``: the slices' pace, without their cap."""
    return min(skill_system.SETTINGS.max_value, skill_system.RANK_POINTS * (2 + depth))


class _BareHanded(Borg):
    """A bot that fights with its hands whatever weapons turn up."""

    def _equipment_score(self, item: Equipment | None, slot: str) -> float:
        return -1000 if item is not None and item.is_weapon else super()._equipment_score(item, slot)


def play_slice(class_name: str, depth: int, seed: int, levels: int = 2, max_turns: int = 6000,
               skill: str = '', perk: str = '', mastery: bool = False) -> SliceResult:
    """Drop a character of level ``slice_level_for_depth(depth)``, geared for the depth, onto
    ``depth`` and let the bot play until it reaches ``depth + levels`` (or the final depth's end),
    dies or uses up ``max_turns``. With ``skill`` the character is devoted to it (``perk_skill_value``)
    and has ``perk`` (or those of a set, ``a+b``, it is good enough for) or, without one, no perk at all. For a ``mastery`` they are the IDs of the
    one the character is good enough for (``mastery_skill_value``) and of the one it has or ''. Otherwise the
    bot chooses as in play."""
    with _MorgueToTemp():
        game = make_game(class_name, seed * 100 + depth)
        p = game.player
        while p.level < slice_level_for_depth(depth):
            p.gain_xp(p.xp_to_next_level - p.xp)
            Borg.spend_stat_picks(p)
        _slice_gear(game, depth, '' if mastery else skill)
        if mastery:
            for side in masteries.MASTERIES[skill].skills:
                name = masteries.best(p, side)
                p.skills.values[name] = max(mastery_skill_value(depth), p.skills.values.get(name, 0))
                school = sorted((s for s in SPELLS.values() if skill_system.school_skill(s.school) == name), key=lambda s: s.level)
                if school and not any(s.id in p.known_spells for s in school):
                    p.known_spells.append(school[0].id)  # whoever is that good at magic knows some
            if perk and not masteries.choose(p, perk):
                raise ValueError(f"{perk} is out of reach at depth {depth}")
        elif skill:
            p.skills.values[skill] = max(perk_skill_value(depth), p.skills.values.get(skill, 0))
            _skill_spells(p, skill)
            for one in perk.split('+') if perk else ():
                if not perks.choose(p, one) and one == perk:
                    raise ValueError(f"{perk} is out of reach at depth {depth}")
        p.health = p.max_health
        game.enter_dungeon()
        if depth > 1:
            game._travel_to(depth, 'down')  # pyright: ignore[reportPrivateUsage]
        start = game.turn_count
        kind = _BareHanded if skill == skill_system.UNARMED else Borg
        bot = kind(game, knows_all=True, forced_descent=True, max_turns=start + max_turns, takes_perks=not skill)
        low = 1.0
        goal = min(depth + levels, game.final_depth)
        end = ''
        while not game.game_over and game.turn_count - start < max_turns:
            if game.dungeon_level >= goal and (goal < game.final_depth or game.victory):
                end = 'reached'
                break
            stop = bot.play_turn()
            low = min(low, max(0.0, p.health / p.max_health))
            if stop is not None:
                end = stop
                break
        died = game.game_over and not game.victory
        return SliceResult(class_name, depth, seed, died, game.killed_by or '' if died else '',
                           game.dungeon_level if died else 0, game.turn_count - start,
                           'died' if died else (end or 'turn cap'), sum(p.perks.uses[one] for one in perk.split('+')), low, dict(p.perks.uses))


def _slice_job(job: tuple[str, int, int]) -> SliceResult:
    return play_slice(*job)


# ---------------------------------------------------------------------------
# Perks: what one perk does to the deaths of a depth slice
# ---------------------------------------------------------------------------

# No perk may move the deaths of a depth slice by more than this many percentage points.
PERK_BOUND = 10.0
# Seeds per perk after each look; the slices without a perk get PERK_CONTROL times as many, because
# every perk of the skill is compared with them. A cell stops once its change is inside or outside
# the bound by two standard errors, or once a change as large as the bound would show (PERK_ERROR)
# and what shows is at most half of it (PERK_DOUBT).
PERK_LOOKS = (30, 60, 160, 400)
PERK_CONTROL = 3
PERK_ERROR = 4.0
PERK_DOUBT = 5.0
# Depths tried when none are given; perks are measured where at least this share (%) of the characters
# without one die. Fewer deaths can't show how many a perk prevents.
PERK_DEPTHS = (5, 9, 14, 19)
PERK_MIN_DEATHS = 5.0

# Who tests the perks of a skill, or one perk, that say nothing about who fights: a sword and shield wear least.
PERK_TAKERS = {'Perception': ('Warrior',), 'Item Lore': ('Warrior',), 'Tracking': ('Warrior',), 'Survival': ('Warrior',),
               'keen_eyes': ('Ranger',), 'hunter': ('Ranger', 'Mage')}

PerkJob = tuple[str, int, int, str, str]
# A mastery is held to the bound of a single perk, where a character first has one and near the end:
# between them too few die for a mastery that is too strong to show.
MASTERY_DEPTHS = (10, 19)


def mastery_skill_value(depth: int) -> int:
    """Both skills of a mastery on reaching ``depth``: the pace of a class's best skill, and at least
    enough for every ability. At depth 10 few have them all, so that cell shows the most a mastery can do there."""
    return max(slice_skill_value(200, depth), *(a.milestone for a in perks.MASTERED.values()))


def mastery_classes(mastery_id: str) -> list[str]:
    """Who would take it: the classes that start with both skills, else those with one of them."""
    sides = masteries.MASTERIES[mastery_id].skills
    has = {c.name: sum(any(c.skill_values.get(s) for s in side) for side in sides) for c in all_classes}
    return [name for name, n in has.items() if n == max(has.values())]


def _mastery_job(job: PerkJob) -> tuple[PerkJob, bool, int, float, dict[str, int]]:
    class_name, depth, seed, subject, mastery = job
    r = play_slice(class_name, depth, seed, skill=subject, perk=mastery, mastery=True)
    return job, r.died, sum(r.used.values()), r.low, r.used


def perk_classes(skill: str, perk: str = '') -> list[str]:
    """Who tests ``perk`` of ``skill``: those named in ``PERK_TAKERS``, else whoever would master ``skill``: the classes that start with it, else those with an aptitude for it, else all
    without a handicap in it."""
    if named := PERK_TAKERS.get(perk) or PERK_TAKERS.get(skill):
        return list(named)
    return ([c.name for c in all_classes if c.skill_values.get(skill)]
            or [c.name for c in all_classes if c.aptitudes.get(skill, 1.0) < 1.0]
            or [c.name for c in all_classes if c.aptitudes.get(skill, 1.0) <= 1.0])


def _perk_job(job: PerkJob) -> tuple[PerkJob, bool, int, float, dict[str, int]]:
    class_name, depth, seed, skill, perk = job
    r = play_slice(class_name, depth, seed, skill=skill, perk=perk)
    return job, r.died, r.uses, r.low, r.used


@dataclass
class PerkCell:
    """One perk at one depth: percentage points of deaths added, with the standard error."""
    perk: str
    depth: int
    runs: int
    base: float
    change: float
    error: float
    used: float  # share of the runs in which it did something
    low: float  # change in the lowest share of health, in percentage points, and its standard error
    low_error: float

    @property
    def done(self) -> bool:
        return self.clear or '+' not in self.perk and self.error <= PERK_ERROR and abs(self.change) <= PERK_DOUBT

    @property
    def clear(self) -> bool:
        return abs(abs(self.change) - PERK_BOUND) >= 2 * self.error


def perk_cell(perk: str, depth: int, runs: dict[int, tuple[bool, int, float]],
              control: dict[int, tuple[bool, int, float]]) -> PerkCell:
    """Deaths with the perk against those without it. The perk's seeds are a part of the control's,
    so the covariance over the shared seeds comes off the variance."""
    n, m = len(runs), len(control)
    died = sum(d for d, _, _ in runs.values()) / n
    base = sum(d for d, _, _ in control.values()) / m
    shared = [(d, control[s][0]) for s, (d, _, _) in runs.items() if s in control]
    covariance = sum((a - died) * (b - base) for a, b in shared) / max(1, len(shared))

    lows = [low - control[s][2] for s, (_, _, low) in runs.items() if s in control]

    def variance(share: float, size: int) -> float:
        smooth = (share * size + 1) / (size + 2)  # no deaths in 60 runs is not certainty
        return smooth * (1 - smooth)
    error = max(1e-9, variance(died, n) / n + variance(base, m) / m - 2 * covariance / m) ** 0.5
    return PerkCell(perk, depth, n, 100 * base, 100 * (died - base), 100 * error,
                    sum(u > 0 for _, u, _ in runs.values()) / n, 100 * statistics.mean(lows),
                    100 * statistics.stdev(lows) / len(lows) ** 0.5)


def perk_subjects(skill: str, only: Sequence[str] = ()) -> list[str]:
    """The perks of ``skill`` and the sets of them in ``only``; without ``only`` every perk of the skill."""
    return ([p.id for p in perks.PERKS.values() if p.skill == skill and (not only or p.id in only)]
            + [s for s in only if '+' in s and all(perks.PERKS[one].skill == skill for one in s.split('+'))])


def measure_perks(skill: str, depths: Optional[Sequence[int]] = None, only: Sequence[str] = (), jobs: int = 0,
                  looks: Sequence[int] = PERK_LOOKS, first_seed: int = 1,
                  uses: Optional[Counter[tuple[int, str]]] = None) -> tuple[list[PerkCell], dict[int, float]]:
    """Every perk of ``skill`` (or those in ``only``) at each of ``depths`` where the skill is past its
    milestone. Without ``depths`` the probe picks them from ``PERK_DEPTHS`` (``_measure``). A set in ``only``,
    ``a+b+c``, counts as one perk, from its first milestone on: if all of it stays inside the bound, so does each
    of its perks, as long as none of them does harm. The perks in one call must have the same takers."""
    mine = perk_subjects(skill, only)
    cells = [(subject, d) for subject in mine for d in (PERK_DEPTHS if depths is None else depths)
             if perk_skill_value(d) >= min(perks.PERKS[one].milestone for one in subject.split('+'))]
    return _measure(skill, perk_classes(skill, mine[0]), cells, _perk_job, jobs, looks, first_seed, uses, pick=depths is None)


def _measure(subject: str, classes: Sequence[str], cells: Sequence[tuple[str, int]],
             job: Callable[[PerkJob], tuple[PerkJob, bool, int, float, dict[str, int]]], jobs: int,
             looks: Sequence[int], first_seed: int, uses: Optional[Counter[tuple[int, str]]] = None,
             pick: bool = False) -> tuple[list[PerkCell], dict[int, float]]:
    """Each (perk, depth) cell against the same characters without a perk, a look at a time until it is
    clear, and the deaths (%) at the depths left out. With ``pick`` the first look's characters without a
    perk decide which depths stay (``PERK_MIN_DEATHS``), and count toward every look. ``uses`` collects in
    how many runs each perk did something, by depth and perk."""
    runs: dict[tuple[str, int], dict[int, tuple[bool, int, float]]] = {}
    results: dict[tuple[str, int], PerkCell] = {}
    skipped: dict[int, float] = {}
    ctx = multiprocessing.get_context('spawn')
    with ctx.Pool(jobs or max(1, min(12, (os.cpu_count() or 2) - 2))) as pool:
        def play(wanted: Sequence[tuple[str, int, int]]) -> int:
            """Bring each (perk, depth) up to so many seeds; returns how many runs that took."""
            work = [(classes[seed % len(classes)], d, seed, subject, perk) for perk, d, size in wanted
                    for seed in range(first_seed, first_seed + size) if seed not in runs.get((perk, d), {})]
            for (_, d, seed, _, perk), died, used, low, by_perk in pool.imap_unordered(job, work, chunksize=4):
                runs.setdefault((perk, d), {})[seed] = (died, used, low)
                if uses is not None:
                    uses.update((d, name) for name, count in by_perk.items() if count)
            return len(work)

        if pick:
            tried = sorted({d for _, d in cells})
            count = play([('', d, looks[0] * PERK_CONTROL) for d in tried])
            deaths = {d: 100 * statistics.mean(died for died, _, _ in runs[('', d)].values()) for d in tried}
            skipped = {d: share for d, share in deaths.items() if share < PERK_MIN_DEATHS}
            cells = [(perk, d) for perk, d in cells if d not in skipped]
            print(f"{subject}: {count} runs without a perk, {len(tried) - len(skipped)} of {len(tried)} depths kept",
                  file=sys.stderr, flush=True)
        for look in looks:
            open_cells = [c for c in cells if c not in results or not results[c].done]
            wanted = [(perk, d, look) for perk, d in open_cells]
            wanted += [('', d, look * PERK_CONTROL) for d in sorted({d for _, d in open_cells})]
            count = play(wanted)
            print(f"{subject}: {count} runs, {len(open_cells)} cells", file=sys.stderr, flush=True)
            for perk, d in open_cells:
                results[(perk, d)] = perk_cell(perk, d, runs[(perk, d)], runs[('', d)])
    return [results[c] for c in cells], skipped


def probe_perks(skills: Sequence[str], depths: Optional[Sequence[int]], only: Sequence[str], jobs: int,
                looks: Sequence[int] = PERK_LOOKS, first_seed: int = 1) -> str:
    out = [f"Perks: deaths with one perk against the same character without it, in percentage points (bound {PERK_BOUND:g}).",
           "'used': runs in which it did something; 'low': change in the lowest health reached; "
           "with its error; OVER: past the bound; ?: the bound is within two standard errors; few: too few die there "
           "for a perk to save that many, so judge it by 'low'"]
    groups: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for skill in skills:
        for subject in perk_subjects(skill, only):
            groups.setdefault((skill, tuple(perk_classes(skill, subject))), []).append(subject)
    for (skill, takers), subjects in groups.items():
        rows: list[list[object]] = []
        uses: Counter[tuple[int, str]] = Counter()
        cells, skipped = measure_perks(skill, depths, subjects, jobs, looks, first_seed, uses)
        for c in cells:
            rows.append(_perk_row(c))
        out.append(f"\n{skill} ({', '.join(takers)})")
        out.append(_table(PERK_COLUMNS, rows))
        out += [f"  used at {c.depth}: " + ', '.join(f"{one} {100 * uses[(c.depth, one)] / c.runs:.0f}%" for one in c.perk.split('+'))
                for c in cells if '+' in c.perk]
        if skipped:
            out.append(f"Left out, under {PERK_MIN_DEATHS:g}% die without a perk: "
                       + ', '.join(f"depth {d} ({share:.1f}%)" for d, share in skipped.items()))
    return '\n'.join(out)


PERK_COLUMNS = ('perk', 'depth', 'runs', 'deaths', 'change', 'error', 'used', 'low', 'error', '')


def _perk_row(c: PerkCell) -> list[object]:
    mark = ('OVER' if abs(c.change) > PERK_BOUND else '?' if not c.clear else 'few' if c.base < PERK_BOUND else '')
    perk = perks.PERKS.get(c.perk)
    counted = perk is None or bool(perk.modifiers or perk.triggers or perk.active)  # bonuses alone are not
    if counted and not c.used:
        mark = 'NEVER USED'
    return [c.perk, c.depth, c.runs, f"{c.base:.0f}%", f"{c.change:+.1f}", f"{c.error:.1f}",
            f"{100 * c.used:.0f}%" if counted else '-', f"{c.low:+.1f}", f"{c.low_error:.1f}", mark]


def probe_masteries(ids: Sequence[str], depths: Sequence[int], jobs: int, looks: Sequence[int] = PERK_LOOKS,
                    first_seed: int = 1) -> str:
    """``probe_perks`` for whole masteries, plus the share of the runs in which each ability did something."""
    out = [f"Masteries: deaths with all of one against the same character without it, in percentage points "
           f"(bound {PERK_BOUND:g}; columns as in 'perks')."]
    for mastery_id in ids:
        uses: Counter[tuple[int, str]] = Counter()
        classes = mastery_classes(mastery_id)
        cells, _ = _measure(mastery_id, classes, [(mastery_id, d) for d in depths], _mastery_job, jobs, looks,
                            first_seed, uses)
        out += [f"\n{mastery_id} ({', '.join(classes)})", _table(PERK_COLUMNS, [_perk_row(c) for c in cells])]
        out += [f"  used at {c.depth}: " + ', '.join(
            f"{a.id} {100 * uses[(c.depth, a.id)] / c.runs:.0f}%" for a in masteries.MASTERIES[mastery_id].abilities)
            for c in cells]
    return '\n'.join(out)


def run_slices(classes: Sequence[str], depths: Sequence[int], seeds: Sequence[int],
               jobs: int = 0) -> list[SliceResult]:
    """Every (class, depth, seed) slice, in parallel processes; results in a fixed order."""
    work = [(c, d, s) for c in classes for d in depths for s in seeds]
    jobs = jobs or max(1, min(12, (os.cpu_count() or 2) - 2))
    if jobs == 1:
        return [_slice_job(w) for w in work]
    ctx = multiprocessing.get_context('spawn')  # fresh interpreters: no state shared between runs
    with ctx.Pool(jobs) as pool:
        return pool.map(_slice_job, work, chunksize=1)


# ---------------------------------------------------------------------------
# Pace of the skills over a full run
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Creature:
    """A creature in a ``PracticeLog``: its number on the floor, and whether it teaches."""
    number: int
    teaches: bool


@dataclass(frozen=True)
class PracticeLog:
    """What one floor taught: the arguments of every ``skill_system.practice`` call for the
    player, each ``Entity`` replaced by a ``Creature``."""
    class_name: str
    depth: int
    died: bool
    calls: tuple[tuple[Any, ...], ...]


def record_practice(class_name: str, depth: int, seed: int, max_turns: int = 2000) -> PracticeLog:
    """Play one floor as ``play_slice`` does and note every attempt the player learns from. Most floors
    take under 1000 turns; the rare longer ones are one endless fight, which stops teaching early."""
    calls: list[tuple[Any, ...]] = []
    met: dict[int, tuple[Entity, Creature]] = {}  # keeps every creature alive, so no id() is used twice
    practice = skill_system.practice

    def note(entity: Entity, *args: Any) -> list[str]:
        if entity.skills.learns:
            row: list[Any] = []
            for arg in args:
                if isinstance(arg, Entity):
                    known = met.setdefault(id(arg), (arg, Creature(len(met), arg.skills.teaches)))
                    row.append(known[1])
                else:
                    row.append(arg)
            calls.append(tuple(row))
        return practice(entity, *args)

    with mock.patch.object(skill_system, 'practice', note), mock.patch.object(turn_system, 'practice', note):
        result = play_slice(class_name, depth, seed, levels=1, max_turns=max_turns)
    return PracticeLog(class_name, depth, result.died, tuple(calls))


def _record_job(job: tuple[str, int, int]) -> PracticeLog:
    return record_practice(*job)


def replay_run(class_name: str, floors: Sequence[PracticeLog], spend: bool = True) -> dict[int, dict[str, int]]:
    """Skill values on leaving each floor of a run whose floors taught ``floors``, in order. The
    character starts as at creation and, with ``spend``, puts each level's skill points where the borg does:
    all in its best skill until that is full."""
    player = Entity(0, 0, '@', class_name, 1, 0, 0)
    cls = get_class(class_name)
    assert cls is not None
    apply_class(player, cls, [], [])
    values: dict[int, dict[str, int]] = {}
    for floor in floors:
        while player.level < slice_level_for_depth(floor.depth):
            player.level += 1
            skill_system.grant_level_points(player)
        if spend:
            Borg.spend_skill_points_of(player)
        met: dict[int, Entity] = {}
        for call in floor.calls:
            args: list[Any] = []
            for arg in call:
                if isinstance(arg, Creature):
                    if arg.number not in met:
                        met[arg.number] = Entity(0, 0, 'm', 'monster', 1, 0, 0)
                        met[arg.number].skills.teaches = arg.teaches
                    arg = met[arg.number]
                args.append(arg)
            skill_system.practice(player, *args)
        values[floor.depth] = dict(player.skills.values)
    return values


PACE_SEEDS = tuple(range(1, 6))
PACE_CHAINS = 40
PACE_SHOWN_DEPTHS = (1, 5, 10, 15)


def pace_logs(classes: Sequence[str], seeds: Sequence[int], jobs: int = 0) -> list[PracticeLog]:
    work = [(c, d, s) for c in classes for d in range(1, GAME_CONFIG.final_depth + 1) for s in seeds]
    with multiprocessing.get_context('spawn').Pool(jobs or max(1, min(12, (os.cpu_count() or 2) - 2))) as pool:
        return pool.map(_record_job, work, chunksize=1)


def pace_runs(class_name: str, logs: Sequence[PracticeLog], spend: bool = True, chains: int = PACE_CHAINS,
              seed: int = 1) -> list[dict[int, dict[str, int]]]:
    """``chains`` full runs, each put together from one recorded floor per depth. A floor the bot
    died on is left out where another sample got through: a full run clears every floor."""
    pick = random.Random(seed)
    by_depth: dict[int, list[PracticeLog]] = {}
    for log in logs:
        if log.class_name == class_name:
            by_depth.setdefault(log.depth, []).append(log)
    pools = [[log for log in by_depth[d] if not log.died] or by_depth[d] for d in sorted(by_depth)]
    return [replay_run(class_name, [pick.choice(pool) for pool in pools], spend) for _ in range(chains)]


def pace_report(classes: Sequence[str], logs: Sequence[PracticeLog]) -> str:
    out = ["Skill values on leaving a depth, median of runs put together from recorded floors; "
           "bottom: median (10%-90%) at the end; practice: the same without spending skill points"]
    rows: list[list[object]] = []
    for name in classes:
        runs = pace_runs(name, logs)
        unspent = pace_runs(name, logs, spend=False)
        last = max(runs[0])
        skills = sorted({k for r in runs for k in r[last]},
                        key=lambda k: -statistics.median(r[last].get(k, 0) for r in runs))
        for skill in skills:
            final = sorted(r[last].get(skill, 0) for r in runs)
            row: list[object] = [name, skill]
            row += [round(statistics.median(r[d].get(skill, 0) for r in runs)) for d in PACE_SHOWN_DEPTHS]
            row.append(f"{statistics.median(final):.0f} ({final[len(final) // 10]}-{final[-1 - len(final) // 10]})")
            row.append(round(statistics.median(r[last].get(skill, 0) for r in unspent)))
            rows.append(row)
    out.append(_table(['class', 'skill', *(f"d{d}" for d in PACE_SHOWN_DEPTHS), 'bottom', 'practice'], rows))
    return '\n'.join(out)


def probe_pace(classes: Sequence[str], seeds: Sequence[int], jobs: int = 0) -> str:
    return pace_report(classes, pace_logs(classes, seeds, jobs))


# ---------------------------------------------------------------------------
# Gold earned over a full run
# ---------------------------------------------------------------------------

GOLD_SEEDS = tuple(range(1, 7))


@dataclass(frozen=True)
class GoldLog:
    """What one floor earned: ``coins`` picked up or paid, and ``goods``, what a shop would pay
    for the gear brought out of it. ``there`` is all the gold and gear value the floor held."""
    depth: int
    died: bool
    coins: int
    goods: int
    there: int


def record_gold(job: tuple[str, int, int]) -> GoldLog:
    """Play one floor as ``play_slice`` does and count its income."""
    class_name, depth, seed = job
    seen: dict[str, Any] = {'coins': 0, 'there': 0}
    play_turn = Borg.play_turn

    def worth(items: Sequence[Any], player: Entity) -> int:
        return sum(sell_offer(i, 1, player) for i in items if isinstance(i, Equipment) and not is_artifact(i))

    def turn(bot: Borg) -> Optional[str]:
        g, p = bot.game, bot.player
        if 'pack' not in seen:
            seen['player'] = p
            seen['pack'] = {id(i) for i in p.inventory} | {id(i) for i in p.get_equipped_items().values()}
            seen['there'] = (sum(int(i.value or 0) for i in g.items if i.material_type == GOLD_MATERIAL)
                             + sum(e.gold_reward for e in g.enemies) + worth(g.items, p))
        before = p.money
        stop = play_turn(bot)
        seen['coins'] += max(0, p.money - before)
        return stop

    with mock.patch.object(Borg, 'play_turn', turn):
        result = play_slice(class_name, depth, seed, levels=1, max_turns=2000)
    p = seen['player']
    new = [i for i in (*p.inventory, *p.get_equipped_items().values()) if id(i) not in seen['pack']]
    return GoldLog(depth, result.died, seen['coins'], worth(new, p), seen['there'])


def gold_logs(classes: Sequence[str], seeds: Sequence[int], jobs: int = 0) -> list[GoldLog]:
    work = [(c, d, s) for c in classes for d in range(1, GAME_CONFIG.final_depth + 1) for s in seeds]
    with multiprocessing.get_context('spawn').Pool(jobs or max(1, min(12, (os.cpu_count() or 2) - 2))) as pool:
        return pool.map(record_gold, work, chunksize=1)


def income_by_depth(logs: Sequence[GoldLog], chains: int = 200, seed: int = 1) -> dict[int, list[int]]:
    """Gold earned (coins and goods) on leaving each depth, sorted, over ``chains`` full runs each put
    together from one recorded floor per depth (floors the bot died on are left out, as in ``pace_runs``)."""
    pick = random.Random(seed)
    totals = [0] * chains
    out: dict[int, list[int]] = {}
    for depth in sorted({log.depth for log in logs}):
        floor = [log for log in logs if log.depth == depth]
        floor = [log for log in floor if not log.died] or floor
        totals = [total + log.coins + log.goods for total, log in ((t, pick.choice(floor)) for t in totals)]
        out[depth] = sorted(totals)
    return out


def training_cost(class_name: str, skill: str, start: int) -> int:
    """Gold for every lesson from ``start`` to the most trainers teach, with average Charisma and looks."""
    player = Entity(0, 0, '@', class_name, 1, 0, 0)
    player.charisma = player.appearance = 10
    cls = get_class(class_name)
    assert cls is not None
    player.skills.aptitudes = dict(cls.aptitudes)
    player.skills.values[skill] = start
    total = 0
    while points := training.lesson_points(player, skill):
        total += training.lesson_price(player, skill)
        skill_system.raise_value(player, skill, points)
    return total


# The class skill each class leans on, and one it has no gift for.
GOLD_SKILLS = {'Warrior': 'Swords', 'Rogue': 'Backstab', 'Mage': 'Evocation', 'Ranger': 'Archery', 'Cleric': 'Blunt Weapons'}
GOLD_PLAIN_SKILL = ('Warrior', 'Dodging')
GOLD_SHOWN_DEPTHS = (1, 2, 3, 5, 7, 10, 15, 20)


def gold_report(logs: Sequence[GoldLog]) -> str:
    """Income by depth against lessons up to the most trainers teach, from where practice has the skill
    by then (``slice_skill_value``), as a share of the median income."""
    top = skill_system.SETTINGS.training.max_value
    income = income_by_depth(logs)
    rows: list[list[object]] = []
    for depth in GOLD_SHOWN_DEPTHS:
        earned = income.get(depth)
        if earned is None:
            continue
        median = statistics.median(earned)
        mains = [training_cost(c, s, slice_skill_value(100, depth)) for c, s in GOLD_SKILLS.items()]
        untrained = training_cost(*GOLD_PLAIN_SKILL, 0)
        rows.append([depth, round(median), f"{earned[len(earned) // 10]}-{earned[-1 - len(earned) // 10]}",
                     *(f"{cost} ({cost / median:.0%})" for cost in (min(mains), max(mains), untrained))])
    return (f"Gold earned (coins, and gear at what shops pay) by the end of a depth, median and 10%-90% of runs put "
            f"together from recorded floors, against lessons to {top} (share of the median)\n"
            + _table(['depth', 'earned', '10%-90%', 'main skill, cheapest', 'dearest', 'plain skill from 0'], rows))


def probe_gold(classes: Sequence[str], jobs: int = 0) -> str:
    return gold_report(gold_logs(classes, GOLD_SEEDS, jobs))


def _death_table(results: Sequence[SliceResult], classes: Sequence[str], depths: Sequence[int]) -> list[list[object]]:
    rows: list[list[object]] = []
    for d in depths:
        row: list[object] = [d, slice_level_for_depth(d)]
        for c in classes:
            cell = [r for r in results if r.class_name == c and r.depth == d]
            row.append(f"{sum(r.died for r in cell)}/{len(cell)}")
        rows.append(row)
    return rows


def probe_slices(classes: Sequence[str], depths: Sequence[int], seeds: Sequence[int], jobs: int = 0) -> str:
    results = run_slices(classes, depths, seeds, jobs)
    out = [f"Depth slices: deaths / runs, character as a full run arrives (level, gear, skills), playing 2 levels "
           f"(seeds {seeds[0]}-{seeds[-1]})"]
    out.append(_table(['depth', 'clvl', *classes], _death_table(results, classes, depths)))
    killers = Counter(r.killed_by for r in results if r.died)
    out.append("\nKilled by: " + ', '.join(f"{k} {v}" for k, v in killers.most_common(12)))
    return '\n'.join(out)


def _slice_key(r: SliceResult) -> str:
    return f"{r.class_name}:{r.depth}:{r.seed}"


def save_baseline(results: Sequence[SliceResult], path: str = BASELINE_PATH) -> None:
    data = {_slice_key(r): {'died': r.died, 'killed_by': r.killed_by, 'turns': r.turns} for r in results}
    lines = [f"{json.dumps(k)}: {json.dumps(data[k], sort_keys=True)}" for k in sorted(data)]
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{\n' + ',\n'.join(lines) + '\n}\n')  # one slice per line, so diffs stay readable


def _sign_z(worse: int, better: int) -> float:
    """McNemar's sign test as a z score: under a neutral change a flipped slice is as likely to
    flip either way, so net / sqrt(flips) is about standard normal."""
    flips = worse + better
    return (worse - better) / flips ** 0.5 if flips else 0.0


def compare_to_baseline(results: Sequence[SliceResult], baseline: dict[str, dict[str, object]],
                        classes: Sequence[str], depths: Sequence[int], total_z: float = 3.0,
                        depth_z: float = 3.5, cell_z: float = 2.0) -> tuple[str, bool]:
    """Paired comparison: the same seeds replay the same slices, so the slices whose outcome flipped
    were flipped by the change. Any change in how the random numbers are drawn also flips slices
    both ways, so the test is whether the flips lean one way: McNemar's sign test (``_sign_z``).
    Fails when all slices together reach ``total_z`` or one depth ``depth_z`` (nine depths are
    tested, hence the higher bar); cells past ``cell_z`` are marked ``?`` to show where to look.
    Session 12: two neutral changes (one or two extra draws per turn) gave total z 0.3 and 0.6 and
    depths up to 1.9; reverting two balance fixes gave total z ~4. Returns the report and whether
    it failed."""
    rows: list[list[object]] = []
    flagged = False
    missing = 0
    all_worse = all_better = 0
    for d in depths:
        row: list[object] = [d]
        d_worse = d_better = 0
        for c in classes:
            worse = better = 0
            for r in results:
                if r.class_name != c or r.depth != d:
                    continue
                old = baseline.get(_slice_key(r))
                if old is None:
                    missing += 1
                    continue
                if r.died and not old['died']:
                    worse += 1
                elif old['died'] and not r.died:
                    better += 1
            d_worse += worse
            d_better += better
            mark = ' ?' if abs(_sign_z(worse, better)) >= cell_z else ''
            row.append(f"+{worse}/-{better}{mark}" if worse or better else '.')
        all_worse += d_worse
        all_better += d_better
        z = _sign_z(d_worse, d_better)
        dmark = ' !' if abs(z) >= depth_z else ''
        flagged |= bool(dmark)
        row.append(f"{d_worse - d_better:+d}")
        row.append(f"{z:+.1f}{dmark}")
        rows.append(row)
    z = _sign_z(all_worse, all_better)
    flagged |= abs(z) >= total_z
    out = ["Against the baseline: slices that now die (+) / now survive (-) on the same seed; z = net / "
           f"sqrt(flips). Fails (!) at total |z| >= {total_z:g} or a depth's |z| >= {depth_z:g}; ? marks a cell"]
    out.append(_table(['depth', *classes, 'net', 'z'], rows))
    out.append(f"Total: +{all_worse}/-{all_better}, net {all_worse - all_better:+d}, z {z:+.1f}"
               f"{' !' if abs(z) >= total_z else ''} "
               f"({'FAILED: balance moved' if flagged else 'ok: within the noise of a neutral change'})")
    if missing:
        out.append(f"({missing} slices have no baseline entry; run with --update-baseline)")
    return '\n'.join(out), flagged


def probe_check(jobs: int = 0, update: bool = False, path: str = BASELINE_PATH) -> tuple[str, bool]:
    """The quick balance check: every class at every CHECK_DEPTHS slice on CHECK_SEEDS, compared
    with the committed baseline (``tools/balance_baseline.json``)."""
    results = run_slices(CHECK_CLASSES, CHECK_DEPTHS, CHECK_SEEDS, jobs)
    out = [f"Depth slices: deaths / {len(CHECK_SEEDS)} runs (character as a full run arrives, playing 2 levels)"]
    out.append(_table(['depth', 'clvl', *CHECK_CLASSES], _death_table(results, CHECK_CLASSES, CHECK_DEPTHS)))
    killers = Counter(r.killed_by for r in results if r.died)
    out.append("\nKilled by: " + ', '.join(f"{k} {v}" for k, v in killers.most_common(12)))
    flagged = False
    if update or not os.path.exists(path):
        save_baseline(results, path)
        out.append(f"\nBaseline written to {path}")
    else:
        with open(path, encoding='utf-8') as f:
            baseline = json.load(f)
        report, flagged = compare_to_baseline(results, baseline, CHECK_CLASSES, CHECK_DEPTHS)
        out.append('\n' + report)
    return '\n'.join(out), flagged


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('probe', choices=['runs', 'duel', 'levels', 'shops', 'altar', 'skills', 'spells', 'slices', 'check', 'perks', 'masteries',
                                      'pace', 'gold', 'all'])
    ap.add_argument('--classes', default=','.join(class_names()), help='comma list (default: all)')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--runs', type=int, default=10, help='bot runs per class')
    ap.add_argument('--max-turns', type=int, default=20000, help='turn cap per bot run')
    ap.add_argument('--trials', type=int, default=20, help='duels per cell, levels per depth, casts per depth')
    ap.add_argument('--depths', default='auto', help='comma list (auto: a fixed list; perks: where enough characters die)')
    ap.add_argument('--level', type=int, default=0, help='player level in duels (default depth + 1)')
    ap.add_argument('--jobs', type=int, default=0, help='processes for slices/check (default: CPUs - 2, at most 12)')
    ap.add_argument('--update-baseline', action='store_true', help='check: write the results as the new baseline')
    ap.add_argument('--skills', default='', help='perks: comma list (default: every skill with perks)')
    ap.add_argument('--perks', default='', help='perks: comma list of perk IDs, or of sets a+b+c (default: all of the skills)')
    ap.add_argument('--looks', default=','.join(map(str, PERK_LOOKS)), help='perks, masteries: runs per perk and depth at each look')
    ap.add_argument('--masteries', default=','.join(masteries.MASTERIES), help='masteries: comma list of IDs (default: all)')
    args = ap.parse_args(argv)
    if args.probe == 'perks':
        only = [i for i in args.perks.split(',') if i]
        skills = [s for s in args.skills.split(',') if s] or list(dict.fromkeys(
            p.skill for p in perks.PERKS.values() if not only or any(p.id in s.split('+') for s in only)))
        chosen_depths = None if args.depths == 'auto' else [int(d) for d in args.depths.split(',')]
        print(probe_perks(skills, chosen_depths, only, args.jobs, [int(n) for n in args.looks.split(',')], args.seed))
        return 0
    if args.probe == 'masteries':
        depths = MASTERY_DEPTHS if args.depths == ap.get_default('depths') else [int(d) for d in args.depths.split(',')]
        print(probe_masteries(args.masteries.split(','), depths, args.jobs, [int(n) for n in args.looks.split(',')],
                              args.seed))
        return 0
    if args.probe == 'check':
        report, flagged = probe_check(args.jobs, args.update_baseline)
        print(report)
        return 1 if flagged else 0
    classes = [c.strip() for c in args.classes.split(',') if c.strip()]
    for c in classes:
        if get_class(c) is None:
            ap.error(f"unknown class {c!r}; classes: {', '.join(class_names())}")
    depths = [int(d) for d in (DEFAULT_DEPTHS if args.depths == 'auto' else args.depths).split(',')]
    seeds = list(range(args.seed, args.seed + args.runs))
    level_fn: Callable[[int], int] = (lambda _d: args.level) if args.level else default_level_for_depth
    probes: dict[str, Callable[[], str]] = {
        'shops': lambda: probe_shops(classes, 1, args.trials, args.seed),
        'altar': lambda: probe_altar(max(100, args.trials * 50), args.seed),
        'skills': probe_skills,
        'levels': lambda: probe_levels(depths, args.trials, args.seed),
        'spells': lambda: probe_spells(depths, max(1, args.trials // 4), args.seed),
        'duel': lambda: probe_duel(classes, depths, args.trials, args.seed, level_fn),
        'runs': lambda: probe_runs(classes, seeds, args.max_turns),
        'slices': lambda: probe_slices(classes, depths, seeds, args.jobs),
        'pace': lambda: probe_pace(classes, PACE_SEEDS, args.jobs),
        'gold': lambda: probe_gold(classes, args.jobs),
    }
    chosen = list(probes) if args.probe == 'all' else [args.probe]
    for i, name in enumerate(chosen):
        if i:
            print('\n' + '=' * 78 + '\n')
        print(probes[name]())
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Headless simulation harness: numbers for balance questions instead of hand play-tests.

Run ``python tools/simulate.py <probe> [options]``; ``python tools/simulate.py all`` runs every probe.

Probes:
  runs    a bot plays whole runs per class (explore, fight, rest, eat, quaff, descend) and reports
          depth reached, cause of death, turns per level, character level and skill ranks
  duel    melee duels: each class at a given level against the monster pool of each depth
  levels  generated levels by depth: monsters (count, HP, strength), traps, locked doors, items
  shops   town stock at depth 1 against each class's starting gold
  altar   altar blessing odds by piety, forge cost and failure odds by enchantment
  skills  practice events needed per skill rank, by cost multiplier
  spells  ball and beam spells cast on real levels: hits, self hits, errors

Every probe seeds the module ``random`` (the game has no per-run RNG yet, chunk 22), so a seed
gives the same numbers on the same code. Run records the game writes on death go to a temporary
folder that is removed afterwards.
"""
from __future__ import annotations

import argparse
import os
import random
import statistics
import sys
import tempfile
from collections import Counter
from typing import Callable, Iterator, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from classes import features as room_features  # noqa: E402
from classes import morgue  # noqa: E402
from classes.borg import Borg, BorgStats as RunResult, chebyshev  # noqa: E402
from classes import skill_system  # noqa: E402
from classes.class_loader import all_classes, apply_class, apply_class_bonuses, get_class  # noqa: E402
from classes.combat_system import CombatSystem  # noqa: E402
from classes.entity import Entity  # noqa: E402
from classes.game import Game  # noqa: E402
from classes.item import Equipment  # noqa: E402
from classes.monster_loader import all_monsters, spawnable_monsters  # noqa: E402
from classes.options import Options  # noqa: E402
from classes.race_loader import all_races  # noqa: E402
from classes.shop import SHOP_CONFIG, make_shop  # noqa: E402
from classes.spell_system import SPELLS, cast as resolve_cast  # noqa: E402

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
    random.seed(seed)
    game = Game(30, 100, None)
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
        ranks: dict[str, list[int]] = {}
        results = [r for r in all_results if r.class_name == name]
        for r in results:
            for k, v in r.skill_ranks.items():
                ranks.setdefault(k, []).append(v)
        skill_rows.append([name, ', '.join(f"{k} {statistics.median(v):g}" for k, v in sorted(ranks.items()))])
    out.append("\nSkill ranks at the end of the run (median over runs that have the skill)")
    out.append(_table(['class', 'ranks'], skill_rows))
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
    for target in range(1, settings.max_rank + 1):
        row: list[object] = [target]
        for m in mults:
            total = 0.0
            for r in range(target):
                dummy.skills.ranks['Stealth'] = r
                dummy.skills.aptitudes['Stealth'] = m
                total += skill_system.progress_needed(dummy, 'Stealth')
            row.append(int(total))
        rows.append(row)
    out = ["Skills: practice points from rank 0 to each rank, by cost multiplier "
           f"(gains per event: {', '.join(f'{k} {v:g}' for k, v in settings.gains.items())})"]
    out.append(_table(['rank', *[f"x{m:g}" for m in mults]], rows))
    out.append(f"Skill points: {settings.points_per_level} per character level; "
               "the run probe shows the ranks bots actually reach")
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
    """Character level on reaching ``depth``, roughly as bot runs show it (level 5 after depth 1)."""
    return depth + 3


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('probe', choices=['runs', 'duel', 'levels', 'shops', 'altar', 'skills', 'spells', 'all'])
    ap.add_argument('--classes', default=','.join(class_names()), help='comma list (default: all)')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--runs', type=int, default=10, help='bot runs per class')
    ap.add_argument('--max-turns', type=int, default=20000, help='turn cap per bot run')
    ap.add_argument('--trials', type=int, default=20, help='duels per cell, levels per depth, casts per depth')
    ap.add_argument('--depths', default='1,3,5,8,10,12,15,18,20')
    ap.add_argument('--level', type=int, default=0, help='player level in duels (default depth + 3, as bot runs reach)')
    args = ap.parse_args(argv)
    classes = [c.strip() for c in args.classes.split(',') if c.strip()]
    for c in classes:
        if get_class(c) is None:
            ap.error(f"unknown class {c!r}; classes: {', '.join(class_names())}")
    depths = [int(d) for d in args.depths.split(',')]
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
    }
    chosen = list(probes) if args.probe == 'all' else [args.probe]
    for i, name in enumerate(chosen):
        if i:
            print('\n' + '=' * 78 + '\n')
        print(probes[name]())
    return 0


if __name__ == '__main__':
    sys.exit(main())

# Chunk 21 part 4: balance after Phase 6 (session 12 lane)

Goal: bring the bot's median death depth back to the pre-Phase-6 level (~9-10, Mage not far behind, few
d1-3 deaths) without removing Phase 6 features.

## Method

- Each variant is a copy of the branch with one change. Runs: `tools/simulate.py runs` equivalent, one
  process per class and seed block: `--classes X --runs 12 --seed 100 --max-turns 40000` and the same with
  `--seed 200` (24 runs per class, 120 per variant). A small driver printed one line per run (depth, end,
  killer, theme of the level the bot died on) so killers and death themes can be counted.
- "d1-3" counts deaths at depth 1-3 out of 120 runs.

## Finding 0: seeded bot runs were not reproducible (fixed, dabe8e6)

The same seed gave different runs in different processes (Ranger seed 102: depth 11 in one process, 7 in
another; `simulate.py` and the driver disagreed on 4 of 5 classes for the s11 seeds). Cause: the borg keeps
sets of `id(item)` / `id(trap)` (items it gave up on, unknown kinds tried, disarm tries); a freed item's
address was reused by a new item, which the bot then skipped. Which address gets reused depends on the
process's memory layout. Fix: the borg keeps every object it records alive (this lane's dabe8e6; main's b11419f fixed the same bug the same way and replaced it at the merge). After the fix
four processes (two with `PYTHONHASHSEED=0`) gave identical runs. The s11 per-chunk comparison
(9.5/7/7/8/10.5 vs 6/6/6/6/8.5) was therefore partly noise; the numbers below are all after the fix.

Chunk 22 (seeded run RNG, 2063c1b) was merged into this branch (1aff2e4) before the sweeps below, so every
number here is on the seeded RNG: same seed, same levels per class. `pre6` is 2d80666 (before Phase 6) plus
the borg fix, on the old module `random`; it is a statistical reference only (different streams).

## Pre-Phase-6 reference (2d80666 + borg fix, old RNG)

112 of 120 runs (seed blocks 100 and 200, the 200 block cut short by the merges):

- median W/R/M/Rg/C **9/8/7/7/9.5**, all median 8, mean depth 7.6; seed 100 alone 9/8/7/7/9, seed 200
  9/7.5/7.5/7/10.5.
- **d1-3 deaths 21 of 112** (19%): poison 6, Kobold 5, Old Mother Silkweave 4.
- killers: Sir Corvin 26 (10 at d4-7, 16 at d8-11), Lich 14, poison 10, Eldritch Horror 6, Silkweave 6.

So even before Phase 6 the reproducible bot's median was about 8, not 9-10, and Sir Corvin was already the
top killer: the s11 "pre-Phase-6 9.5/7/7/8/10.5" numbers were the noisy bot's.

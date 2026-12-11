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

## Sweep 1: baseline and single levers (branch at 182e830: main with chunks 22-24 and the borg fix b11419f, seeded RNG)

Each line: 120 runs (seeds 100-111 and 200-211, 12 per class per block). Commands per class X and variant:
`python tools/simulate.py runs --classes X --runs 12 --seed 100 --max-turns 40000` and `--seed 200`.

| variant | change | median W/R/M/Rg/C | all med | mean | d1-3 |
|---|---|---|---|---|---|
| pre6 (ref) | 2d80666, old RNG, 112 runs | 9/8/7/7/9.5 | 8 | 7.59 | 21/112 |
| base | merged main | 8/8/6/6.5/9 | 7 | 7.03 | 20 |
| caves11 | d4-7 caves 1 : halls 1 (was 3:1) | 8.5/8/7/8/9.5 | 8 | 7.45 | 20 |
| nocaves811 | d8-11 crypts only (was crypts 3 : caves 1) | 8.5/8.5/6/6.5/10 | 7 | 7.25 | 20 |
| stairsleep | stair arrivals roll the normal 40% sleep (were always idle) | 7.5/8/6/7/9 | 7 | 7.03 | 20 |
| uniqc08 | `UNIQUE_SPAWN_CHANCE` 0.15 -> 0.08 | 9/8/6/6.5/10 | 8 | 7.42 | 20 |
| crypts2 | crypts undead weight 4 -> 2 | 8/8/6/6.5/10 | 7 | 7.18 | 19/116 |
| uniq15 | `UNIQUE_MAX_OUT_OF_DEPTH` 2.5 -> 1.5 | 9.5/8.5/6/7.5/10 | 9 | 7.83 | 11/116 |
| quaff25 | `MONSTER_QUAFF_CHANCE` 0.5 -> 0.25 | 8.5/8/6/7/9 | 8 | 7.12 | 20 |
| cavsight9 | caves `sight_radius` 7 -> 9 | 9/9/7/8/10 | 9 | 7.73 | 20 |
| lich55 | Lich CR 5 -> 5.5 (depths 9-11 -> 10-12) | 8/8/6/6.5/10 | 7 | 7.12 | 20 |

Base: seed blocks 100 / 200 mean 6.82 / 7.25, and 7.61 on the holdout blocks 300 / 400 (below): the same code moves 0.6 between seed sets, so single-lever shifts under ~0.6 are noise. Base deaths by band:
d1-3 20 (Silkweave 5, starvation 4, poison 4), d4-7 41 (Arcane Sentinel 10, Dark Elf 9, Sir Corvin 8),
d8-11 53 (Lich 23, Sir Corvin 16), d12+ 6. Death level theme: caves 54, crypts 32, halls 23.

caves11 (mean +0.4, noise) halves the d4-7 deaths (41 -> 24) but the runs then die at d8-11 instead (53 -> 71; Lich 31): the
Lich and Sir Corvin at 8-11 are a wall whatever happens above them.

stairsleep: no effect (stair arrivals were already idle, never alert; the s11 note "awake" meant idle).
uniqc08: Sir Corvin deaths 24 -> 9, mean +0.4 (noise), but the Lich takes over (23 -> 29). nocaves811: within noise.
crypts2: Lich deaths 23 -> 16 but Warforged Scout 3 -> 9 (constructs share the crypts' pool); noise overall.
uniq15 is the strongest single lever: Old Mother Silkweave (CR 4) can no longer appear before depth 4 (was
depth 2) and Sir Corvin (CR 6.5) before depth 9 (was 7). d1-3 deaths 20 -> 11, mean +0.8, both seed blocks
up (7.71 / 7.93 against 6.82 / 7.25).
quaff25: no effect. cavsight9: d4-7 deaths 41 -> 21 and the Dark Elf (ranged, range 8) drops out of the
killers entirely: with sight 7 the cave archers and casters (range 8) shot from beyond the player's view. It
keeps caves as common as before, unlike caves11, and gains more (mean +0.7, both blocks up). The deaths
move on to the Lich at d8-11 again.
lich55: no effect; the Lich still meets the bot inside the crypts band and kills as often (26).

## Sweep 2: combinations (seeds 100 and 200)

| variant | change | median W/R/M/Rg/C | all med | mean | d1-3 |
|---|---|---|---|---|---|
| comboC | cavsight9 + uniq15 | 10/9/7/9/10 | 9 | 8.32 | 13 |
| comboD | comboC + lich55 | 10/10/7/9.5/11 | 10 | 8.57 | 13 |
| mage3hp | Mage kit 3 Health Potions (was 1), Mage only | Mage 6 | | Mage 6.38 (base 5.42) | Mage 4/24 (base 7) |

comboC: d4-7 deaths 41 -> 20, d1-3 20 -> 13 (4 of them the starvation stalls below), Lich 30 of the d8-11
deaths (the wall moves down to mid-depth). comboD adds +0.25 (noise); the Lich then kills 35. The Mage
stays the laggard (median 7, 4 deaths at d1).

Check that sight 9 does not make caves rarer or emptier (d4-7 levels of run seeds 1-60, generated through
`make_game` + `_generate_random_level`): base caves 152 of 240 levels, 16.5 monsters each (1.4 ranged or
casters); sight 9: 159 of 240, 15.9 monsters (1.7 ranged or casters). So the gain is the player seeing the
shooters, not fewer caves.

Starvation deaths are a borg stall, not hunger balance: seed 110 kills Cleric, Mage and Warrior by
starvation on depth 1 after 8700-9700 turns (levels are seeded per depth, so all classes get the same
depth 1), Rogue seed 204 on depth 1 after 7200 turns. Cause and fix: see the borg fix under Result (f5d58b8).

## Holdout check (seeds 300-311 and 400-411, not used for tuning; 120 runs each)

| variant | median W/R/M/Rg/C | all med | mean | d1-3 | d12+ |
|---|---|---|---|---|---|
| base | 9/9/6/8/9 | 8 | 7.61 | 16 | 5 |
| comboC | 9/9/6.5/9/10.5 | 9 | 8.59 | 10 | 16 |

comboC gains a full depth on fresh seeds too (both blocks: 7.82 / 7.40 -> 8.62 / 8.57). Base killers there:
Sir Corvin 42 (12 at d4-7), Lich 19, Arcane Sentinel 12; comboC: Lich 27, Sir Corvin 17 (none above d8),
Arcane Sentinel 7.

Mage kit (3 Health Potions, was 1) on top of comboC, Mage only: seeds 100/200 Mage mean 5.42 (base) -> 6.38;
holdout seeds 300/400 comboC 5.92 -> 6.62, median 6.5 -> 7, d1-3 7 -> 5 of 24. Same direction on all four
blocks but within the block-to-block spread (0.6; standard error of the difference about 1 with 24 Mage runs
per arm). Not adopted (9d1b12f, reverted in e2502e4); a candidate if the Mage lag matters, proving it would
take many more Mage-only blocks.

## Result (adopted on this branch)

- `data/dungeon_themes.json`: caves `sight_radius` 7 -> 9 (424bcb2).
- `classes/game.py`: `UNIQUE_MAX_OUT_OF_DEPTH` 2.5 -> 1.5 (424bcb2). Uniques come later and rarer: Old Mother
  Silkweave at depths 4-6 (was 2-6), Sir Corvin 9-11 (was 7-11), the Clockwork Marksman (CR 9) 14-17 (was
  12-17); Grishnak (CR 2) stays at 1-2. Slay-quest depths follow (`quests.unique_depth` uses the constant).
- Borg fix (f5d58b8): a found trap on the only way to the stair made `descend` call `walk_to` forever without
  a turn passing (the starvation deaths at depth 1 and the slowest sweep jobs); it now clears the trap like
  one in the way of exploring, or forces a descent.

Not adopted: caves11 (makes caves rarer; sight 9 does more), nocaves811, stairsleep, quaff25, uniqc08
(overlaps uniq15), crypts2, lich55 (no effect), the Mage kit (not proven).

Open: the Lich (CR 5, depths 9-11, never sleeps, ranged 8-14 plus frost ray, fireball, healing) is now the
top killer and the wall at depth 8-11 (27-35 of 120 deaths); neither its CR nor the crypts' undead weight
moved it. The Mage still lags (median ~7, about 4 depth-1 deaths in 24, Kobold and Clockwork Soldier in the
first 300 turns).

Check after the borg fix: `tools/simulate.py runs --classes Ranger --runs 12 --seed 100 --max-turns 40000`
on the final head prints the same "Deaths by depth" as the per-run driver (d1x1 d4x1 d6x1 d7x1 d8x2 d9x5
d11x1).

## Final head (e2502e4 + docs: caves sight 9, uniques 1.5, borg stair fix), all four blocks

Per class and block, the medians the lead's `simulate.py runs --classes X --runs 12 --seed S --max-turns
40000` should reproduce exactly on this code (W/R/M/Rg/C):

- seed 100: 10/9/8.5/8.5/10, mean 8.52, d1-3 3 of 60
- seed 200: 10/9.5/7/9/11.5, mean 8.67, d1-3 7 of 60
- seed 300: 9/9/7/9/9, mean 8.62, d1-3 4 of 60
- seed 400: 7.5/9.5/7/9.5/11.5, mean 8.68, d1-3 5 of 60

All 240: median 9, mean 8.62 (base 7.03 / 7.61 on the same blocks), d1-3 19 of 240 (base 36), no starvation.
Killers: Lich 66, Sir Corvin 24 (all at d8-11), Eldritch Horror 15, Arcane Sentinel 15, Warforged Scout 13.
Deaths by band: d1-3 19, d4-7 42, d8-11 153, d12+ 26.

## What this says about Phase 6

With the reproducible bot, base on blocks 100-400 (mean 7.03 and 7.61) is inside the 0.6 noise band of the
pre-Phase-6 reference (7.59): Phase 6 as a whole cost little measurable depth. The class it did cost is the
Mage (pre6 mean 6.5 on 24 runs, base 5.2 on 48), back to 6.5 on the final head. Cleric: pre6 8.8, base 8.8,
final 10.3, so the s11 "Cleric -1.5 on chunk 18" was the noisy bot.

Maze and vault levels are not over-represented among deaths: of the d4-11 deaths on the final head, maze 5
and vault 8 of 195 (3% and 4%), against 7.5% and 4% of d4-7 levels.

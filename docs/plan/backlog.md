# Backlog: open chunks

The chunks still to do, moved out of PLAN.md (2026-12-09); PLAN.md lists the next ones in order. Chunk numbers never
change: grep `^### Chunk 10 ` here. Finished chunks are in [done.md](done.md). Each chunk lists its goal, the files it
touches, its tests, the docs to update and a "done when" bar.

This plan breaks the remaining work into chunks, each about one commit (or a small PR), ordered so that every chunk builds only on chunks before it. Each chunk lists its goal, the files it touches, its tests, the docs to update and a "done when" bar.

**Acceptance criteria that apply to every chunk** (they are left out of each chunk below):

- `python -m pytest tests/` is green, and new functions and methods have tests in `tests/` that mirror `classes/`.
- Code passes pyright strict, like the rest of the codebase.
- `AGENTS.md` is updated as its maintenance rules require (new files go in "Other Key Classes", new data goes in "Data Files", new fields go in "Adding Content", architecture changes go in "ECS Architecture" or "Game Object").
- `README.md` controls and mechanics reflect any player-visible change.
- Any new persistent state round-trips through `save_manager` (save → load → equal), and older saves load through the existing `version` check.
- New content stays data-driven: if a feature can be expressed in `data/` JSON, it is.

## Phase 1 — Close the Core Loop

All Phase 1 chunks are done (done.md).

---

## Phase 2 — Shared Infrastructure

All Phase 2 chunks are done (done.md).

These are the building blocks that several later systems depend on. Build them once, before the features that use them.

---

## Phase 3 — Combat Depth

Chunks 7, 8 and 9 are done (done.md).

---

## Phase 4 — Items and Economy

Chunks 10, 12, 13 and 14 are done (done.md).

---

## Phase 5 — Character Progression

Chunks 15, 16 and 17 are done (done.md).

---

## Phase 6 — World Dynamism

### Chunk 18 — Dungeon variety by depth
- **Goal:** Depth feels different, not just harder.
- **Files:** `classes/map_generator.py`, new `data/dungeon_themes.json`.
- **Changes:**
  - Depth bands get themes: caves (a cellular-automata variant), crypts (more undead, narrow corridors), forges (constructs) and the abyss (abominations).
  - Each theme biases monster archetypes, room-type weights and tile flavour.
  - Add occasional special levels: a vault level and a maze.
- **Tests:** Each theme generates valid, connected maps, using the existing connectivity validation.

### Chunk 19 — Monster ecology
- **Goal:** The dungeon behaves like a place.
- **Files:** `classes/systems/ai_system.py`, `classes/systems/turn_system.py`.
- **Changes:**
  - Monsters pick up and use items: they drink healing potions and wear armour they find.
  - Some monsters open doors and others can't.
  - Fleeing monsters use the stairs.
  - Ambient spawns enter from the stairs instead of appearing in place.
  - Packs share alert state.
- **Tests:** Door handling per flag, item pickup, pack alert propagation.

### Chunk 20 — Town life
- **Goal:** Millhaven is a hub, not a waiting room.
- **Files:** `data/maps/town.json`, `classes/game.py`, new `data/npcs.json`.
- **Changes:**
  - NPCs wander and offer rumours (hints about uniques and features).
  - Add a simple quest board: kill a unique, or fetch an item from depth N, for gold or items.
  - Add a stash or bank so players can bank gold or items before a risky dive.
- **Tests:** Quest completion detection, stash persistence.

---

## Phase 7 — Balance, Polish, Release

### Chunk 21 — Balance pass and simulation harness
- **Goal:** A tunable, measurable difficulty curve.
- **Files:** new `tools/simulate.py` (headless bot runs using auto-explore + fight + descend), `data/*.json`.
- **Changes:**
  - Record depth reached, cause of death and turns per level across N seeded runs.
  - Tune XP curve, monster scaling (`_make_enemy`), item drop rates, hunger rate and shop prices until a median bot reaches mid-depth and dies there.
- **Tests:** The simulator runs a short seeded game to completion without exceptions.
- **Found (2026-12-10; fixed in part 2):** the CR formula in `_make_enemy_from_template` explodes deep down: a CR 10 monster on level 20 has about 1300 HP and strength about 540 (hits for ~270), against a final boss with fixed 600 HP and strength 80. Levels 12-20 only spawn such monsters since chunk 9.
- **Part 1 done (2026-12-10, 31ad0ca, 07f9310):** `tools/simulate.py` (probes `runs`, `duel`, `levels`, `shops`,
  `altar`, `skills`, `spells`; `python tools/simulate.py all`); 08ed01a made `update_fov` scan only the player's room
  and doorway reach (85% of bot time; same result, tested). Bot: explores, fights, rests, eats, quaffs, casts, shoots,
  picks up and equips by a simple score, spends skill points; never shops, prays or forges; knows true item names.
- **Findings (30 bot runs, 6 per class, 20k-turn cap, seeds 1-6):**
  - **Food is the top killer:** starvation 16 of 30 deaths, every run ends with no food. A Food Ration is 500
    turns, a level gives about 0.6 food items, bots spend 330 turns per level early and 700-1400 from depth 8.
  - **Wall at depths 7-12:** median depth 7 (Mage) to 11 (Ranger); none past 12. Character level stalls at 12-13
    (XP needed x1.5 per level). Duels with the starting kit at level depth+3: about 50% won at depth 5, 0% from 8.
    Monster median HP 260 at depth 8, 550 at 12, 1290 at 20. Monster deaths: Lich, Arcane Sentinel.
  - **Shields reach rank 10 for every class, the Mage included** (practice on every attack against a shield
    bearer); weapon skills 6-10, Evocation/Restoration 10 by depth 10. Skill gain is too fast.
  - **Starting gold (10-40) buys almost nothing:** cheapest at depth 1: Armorer 50, Magic Shop 30-50, Alchemist
    25-40, Temple services 30-150; only General Store and Weaponsmith items fit.
  - Altar: 50% blessing at piety 0, 86% at max 10; a prayer costs 3, a sacrifice gives 1 per 50 gold (max 4).
    Forge: 3 uses, +0 to +3 for a median 300 gold, may end at -1.
  - Levels: 22-26 monsters per level at every depth, traps 3.5 (depth 1) to 11 (depth 20), locked vaults 0-0.7
    per level, a dungeon shop on about 1 level in 10.
  - Cleric: all 6 runs hit the 20k-turn cap at depth 10-12 (not looked into; self-heal stalemates?). Bots leave
    1.5-3 levels per run without finding the stair within 2500 turns (not looked into).
- **Part 2 first pass (2026-12-10, 8c50cfb):** monster stats from CR alone, food x3 and on 75% of levels,
  35 practice per rank step, Shields only on a block, starting gold 50-80, the bot clears found traps in its way
  (the "no stair" levels and the Cleric turn caps were the bot stopping at a found trap). Final sweep (50 runs,
  10 per class, seeds 1-10): median depth 14 (Mage) to 19.5 (Cleric), boss slain 9 of 50, starvation 5,
  Shields 3-7.5 (Cleric 10), clvl 15-16 at the end. Duels with the starting kit: 100% to depth 3, 45-100% at 8,
  0-30% at 12. Details and the formula reasons: `docs/decisions-log.md` (s9).
- **Part 3 (2026-12-10, session 10):** extra deep monster scaling alone did not move deaths (sweeps 1-3 stayed at
  d13-16). Instrumented runs showed monster melee never landed past depth 1: found gear drew any of the 20
  materials at any depth (Adamantine on level 1), and every worn slot (rings and amulets too) added its full
  material power to defense (defense 100 at depth 3 against monster attack scores of 7-60); only casters hurt
  the bot. Fixes (user chose both): loot materials follow depth, armour defense weighted by slot, monster
  fighting skill (`monster_skill_per_cr`), deep scaling, the borg casts bolts at adjacent foes. Final sweep (50
  runs, 10 per class, 40k-turn cap, no run capped): median death depth Warrior 9.5, Ranger 10.5, Rogue 9,
  Cleric 9, Mage 6.5; deepest 13; Shields 2-6; melee monsters kill again. Numbers and reasons:
  `docs/decisions-log.md` (s10).
- **Still open (part 4, optional):** the Mage lags (median 6.5, deaths at d2-d9); overall median 9 is a little
  shallow of 10-12; 1 depth-1 death in 50; Old Mother Silkweave and Sir Corvin (out-of-depth uniques) are
  frequent killers. Sweep: `python tools/simulate.py runs --classes X --seed 1 --runs 5 --max-turns 40000`
  plus `--seed 6`, ten processes (~20 min).
- **The borg (2026-12-10, 8c50cfb):** the bot is now `classes/borg.py`, played in the game with Ctrl+B
  (Angband-style; run record marked `borg_used`, save 2.10). Later ideas: the borg shopping, praying, using
  Identify on purpose, a speed option.

### Chunk 22 — Seeds and reproducibility
- **Goal:** Runs can be shared and bugs reproduced.
- **Files:** `classes/game.py`, `pRoguelike.py`, `classes/save_manager.py`.
- **Changes:**
  - A single `random.Random` instance seeded per run, replacing module-level `random` calls.
  - Show the seed on the character sheet and in the morgue file.
  - Let players enter a seed on the new-game screen.
- **Tests:** The same seed produces identical first-level maps and spawns.

### Chunk 23 — UX polish
- **Goal:** Friendly for new players.
- **Changes:**
  - Item descriptions in inventory, via an `examine` key.
  - Confirm before dangerous actions (drinking from an unknown fountain, descending while starving).
  - Auto-pickup options for gold and ammo.
  - Colour-coded health on monsters.
  - A "more" prompt for message overflow.
  - Update the help screen from `keybindings.json` automatically.
  - Optional tutorial hints on the first run.
- **Tests:** The help text is generated from keybindings, and the auto-pickup filter works.
- **Found in play-test (2026-12-10):** `f` with no monster in sight opens the cursor on yourself and Enter says "You can't shoot yourself"; say "No target in sight" up front instead. All consumables (food included) share the `!` glyph.
- **Found by the harness (2026-12-10):** Fireball (radius 2) cast at a monster in the same room burns the caster in
  69% of random placements (no errors in 300 area casts; a ball also goes off at the first creature on the line). Warn
  or confirm when the caster is inside the blast.

### Chunk 24 — Release hardening
- **Goal:** It runs everywhere and doesn't lose saves.
- **Changes:**
  - Write save files atomically (temp file + rename).
  - Catch exceptions in a crash handler that writes an emergency save and a traceback log.
  - Handle terminal resize events.
  - Run the Windows `windows-curses` smoke test.
  - Package with a `pyproject.toml` entry point.
  - Add a CHANGELOG.
- **Done when:** A fresh clone installs and runs on Linux, macOS and Windows, and a forced exception mid-game leaves a loadable save.

## Dependency Summary

```
0 ─ 1 ─ 2 ─ 3                     (core loop; do first, in order)
4 ─┬─ 7 ─────────────┐
   └─ 11 (also 8)    │
5, 6 independent (done)      │
8 ─ 9                │
10 ─ 12 ─ 13         │
14 needs 15 (Per) or a stub
15 needs 11, 12 for Int/Cha hooks
16 needs 7, 11, 14
17 needs 16
18, 19, 20 after Phase 4
21 after everything gameplay-related; 22 before 21 for reproducible sims
23, 24 last
```

**Minimum "fully playable" milestone (reached 2026-12-10, with chunk 17):** Chunks 0–4, 7, 10, 11, 12, 15 and 17. Reaching it means the game has a win and a loss, a survival clock, ranged and magic options, identification risk, a gold sink and every stat mattering. Everything after that adds depth and replayability.

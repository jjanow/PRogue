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

## Phase 7 — Balance, Polish, Release

### Chunk 21 — Balance pass and simulation harness
- **Goal:** A tunable, measurable difficulty curve.
- **Done so far:** parts 1-4, in [done.md](done.md) (chunk 21) and `docs/decisions-log.md` (s9-s12); part 4's sweeps in
  [balance-s12.md](balance-s12.md). Bot median death depth 9 (mean 9.4 over 120 runs at the v0.1.0 release, s15), no starvation.
- **How to measure (s12, user):** `python tools/simulate.py check` (about 1 minute): 540 depth slices compared
  per seed with `tools/balance_baseline.json` by a sign test. Run it on changes that touch combat, monsters, items,
  spawns or balance data; update the baseline (`--update-baseline`) only with a change meant to move balance, in
  the same commit. Use `slices` to look at a few depths or classes, paired before/after on the same seeds. Full
  `runs` sweeps only at milestones (a release), never every session.
- **Still open:** (the Lich wall and the Mage lag are done, s15: done.md chunk 21 part 5)
  - Ranged monsters and monster spells hit the player from beyond its sight (sling range 6, corridor sight 3);
    the bot rests while an archer shoots it from the dark (18 of 26 remaining Mage depth-1 deaths). A game
    rule (a shot reveals its shooter, or no shots from out of sight) or a bot fix (react to fire); unexplored.
  - Sir Corvin the Unburied is the top killer at depths 8-11 (about 170 damage per fight); Arcane Sentinel
    (CR 3.5) still has Frost Ray; Liches are still 43-50% of crypt spawns at depths 10-11 (another undead
    near CR 5-5.5 would dilute them).
  - The Mage still trails (mean 7.7 vs Warrior 9.7) and dies dry of mana deep; 3 starting Health Potions would
    add about +0.2.
  - Later borg ideas: shopping, praying, using Identify on purpose, a speed option.

### Chunk 24 — Release hardening (what is left)
- Released as v0.1.0 in s15 (done.md chunk 24). Left: Manage Saves can't delete the crash save; the quit Y/N
  prompt isn't redrawn after a resize; `resize_term(0, 0)` has never run on Windows by hand.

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
18, 19, 20 after Phase 4 (done)
21 after everything gameplay-related; 22 before 21 for reproducible sims (done)
23, 24 last (done; 24 has small loose ends)
```

**Minimum "fully playable" milestone (reached 2026-12-10, with chunk 17):** Chunks 0–4, 7, 10, 11, 12, 15 and 17. Reaching it means the game has a win and a loss, a survival clock, ranged and magic options, identification risk, a gold sink and every stat mattering. Everything after that adds depth and replayability.

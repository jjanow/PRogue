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
- **Still open:** (ranged sight, Sir Corvin, Arcane Sentinel and crypt Liches are done, s17: done.md chunk 21 part 6)
  - The Mage still trails. Phase 8's 30-run sweep had a median reached depth of 5.5 for the Mage and 16 for
    the Warrior (six seeds each). Previous sweeps also showed the Mage running dry of mana.
  - Mind Flayer (CR 7) has Magic Missile and Frost Ray on its default mana, the kit the Lich and Sentinel lost;
    7 deep kills in the s17 `check`.
  - Borg stalls (6000-turn cap, Mage depth 1): seed 57 paths through a dungeon shopkeeper `$` (`find_path` treats
    it as passable; each bump opens the shop, no turn); seed 187 steps in and out of a Giant Bat's view.
  - Later borg ideas: shopping, praying, using Identify on purpose (the borg speed option is done, s18).

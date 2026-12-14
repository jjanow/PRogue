# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | open chunks and acceptance criteria | before starting a chunk |
| [docs/plan/graphical-tiles.md](docs/plan/graphical-tiles.md) | graphical window, tile generation and release checks | chunks 40–43 |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks and their commits | when a chunk number comes up |
| [docs/plan/balance-s12.md](docs/plan/balance-s12.md) | chunk 21 part 4 sweeps and commands | rarely |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older session notes | rarely; `git log` too |
| [docs/decisions.md](docs/decisions.md) | short digest of standing rules | at session start |
| [docs/decisions-log.md](docs/decisions-log.md) | the full record of decisions from session 9 on | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

**v0.1.0 released** (2026-12-11). CI runs on version tags. Phase 8 is complete on `main` at `f4bf59e`.
The 30-run Phase 8 sweep put median character level within one of depth + 1 through depth 10 and median
death depth at 11 (release 9). Chunk 21 is complete at `6cbb3cb`. The current balance baseline passes
`python tools/simulate.py check`. Chunk 32 expands the scrolling valley to four towns and five dungeon sites,
with passable trees, mountains as the only overworld barriers, and fast travel from town (`a611036`).
Composite gear, 16 new artifacts, and opt-in dungeon regeneration landed in `e684531`.
Chunks 33 and 35 are complete at `0f4e622`. New runs generate a connected valley from the seed and settings. Save
format 2.20 keeps the world and active magic effects. The magic-item audit also fixed Light, Detect Magic,
haste, and Poison Cloud, and set depth requirements for stronger random consumables and spellbooks.
Chunk 37 (`3adc52d`) adds town Booksellers and Recall. Save version 2.21 remembers the last dungeon floor left.
The borg uses Recall and more of its known magic, and keeps exploring long floors until it finds a route.
Chunk 38 (`f4f7c8b`) improves the borg's equipment choices for composite gear, ammunition, and dual wielding.
Chunk 39 (`b593889`) adds category groups, filters, and sorting to the inventory, examine, and drop screens.
Chunk 40 (`ca4bc05`) shares the viewport, terrain, visibility and targeting rules for curses and the graphical pilot.
Chunk 41 ships a playable pygame-ce pilot with u2 artwork, 40 px default and 24 px compact tiles,
and optional replacement tilesets. The [pilot notes](docs/plan/tiles-pilot/README.md) record the style and art batches.
Chunk 42 (`322b7e5`) adds `progue --graphics` with shared menus, gameplay and saves. The installed window
passed Linux X11 and native Windows smoke tests. The release matrix includes headless graphics tests.
Map snapshots reuse terrain appearances, so the terminal borg is back near its pre-chunk-40 speed (`20152a0`).
Chunk 43 (`f4aaa64`) ships 51 generated tiles at 40 and 24 px in `tiles/default/`, covering all three map contexts,
with name, family and category fallbacks to glyphs. `tools/tiles/` rebuilds them from recorded prompts and seeds.
Chunk 44 (`6b9d535`, `ab0e548`) adds data packs. Packs in the per-user `mods/` folder override records by ID,
in a load order set on the Mods screen or checked with `progue --mods`. Save version 2.22 pins each save's packs.
See [docs/modding.md](docs/modding.md).

## Next, in order

1. Chunk 45 — Add gameplay scripting for mods.

## Parked

Nothing.

## Open questions for the user

- Try the new tiles in play (`progue --graphics`). Say if any tile should be redone; the review frames used
  `python -m tools.tiles.review`.
- Base data repeats six item names: five rings appear twice in `rings.json`, and two different Siege Crossbows
  are defined. Deduplicating them changes loot odds, so it needs a balance-check baseline. Should it be done?

## Last session

2026-12-14 (forty-first session). Chunk 44: data packs with a Mods screen, `progue --mods`, merge diagnostics,
validation through the real loaders, an example pack and pinned save packs (2.22). 1,771 tests passed with
pygame-ce; strict Pyright clean on changed code; `simulate.py check` identical to HEAD.

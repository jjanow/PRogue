# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | open chunks and acceptance criteria | before starting a chunk |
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

## Next, in order

No queued chunks.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-14 (twenty-ninth session). Completed seeded valleys and the magic-item audit. Verified routes on
100 generated worlds and tested travel, resizing, and save compatibility. All 1650 tests, 221 subtests, and
540 balance slices pass. Strict Pyright reports the same 20 pre-existing diagnostics.

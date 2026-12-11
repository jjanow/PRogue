# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria and the remaining work in chunk 21 | before starting a chunk (grep `^### Chunk 21 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks through 29 with their commits (21 in parts 1-7) | when a chunk number comes up |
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
death depth at 11 (release 9). The current balance baseline passes `python tools/simulate.py check`.
1575 tests pass. Strict Pyright reports 20 existing diagnostics.

## Next, in order

1. **Chunk 21 open.** Two borg stalls and the Mage trailing. Measure with `check` and `slices`.
2. Later borg ideas include shopping, praying, and using Identify on purpose.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-11 (twenty-second session). Mind Flayers spawn with Magic Missile and 12 mana (`d550676`). In 320
paired slices starting at depths 12–15, deaths to Mind Flayers fell from 12 to 2 and all deaths from 37 to 18.
Updated the balance baseline.

# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 0 and 4-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 1-3 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |

Chunk numbers never change (chunk 7 stays 7 when it moves between files). No separate decisions file: the one
decision so far (chunk 6 deferred) is recorded in its chunk in backlog.md.

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phase 1 mostly done: permadeath, death screen and morgue (chunk 1), win condition (chunk 2), hunger and poison
(chunk 3) built and documented (2026-10-30). Chunk 0 (README sync) is still open: the test count is current, but
README does not yet describe BSP generation, the town or `static_map_loader.py`. 569 tests pass.

## Next, in order

1. **Chunk 0** finish syncing README to reality.
2. **Chunk 4** targeting cursor and look command (needed by 7 and 11).
3. **Chunk 5** message log history (independent).
4. **Chunk 7** ranged combat and throwing.
5. **Chunk 8** monster ability schema, then **9** monster content pass.
Then Phase 4 (10-14) per the dependency summary in backlog.md. Milestone "fully playable": chunks 0-4, 7, 10, 11,
12, 15, 17.

## Parked

- **Chunk 6** persistent levels: deferred (levels stay non-persistent; revisit later).

## Open questions for the user

None.

## Last session

2026-12-09: PLAN.md split into this index plus docs/plan/, so a session start reads little; chunks 1-3
moved to done.md. Before that (git log): 2026-11-03 agent rules moved from CLAUDE.md to
AGENTS.md; 2026-10-30 chunks 1-3 built and documented.
Older sessions: docs/plan/sessions.md.

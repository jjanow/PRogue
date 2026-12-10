# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 6-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-5 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |

Chunk numbers never change (chunk 7 stays 7 when it moves between files). No separate decisions file: the one
decision so far (chunk 6 deferred) is recorded in its chunk in backlog.md.

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-3 done apart from chunk 6 (parked). This session: chunk 7 play-tested in the real game (fixes in
30ff937), chunk 8 monster ability schema (8c23b12), chunk 9 monster roster (2ee7e8a: 72 regular monsters, every
depth 1-20 has 4+, 4 out-of-depth uniques), plus ring and misc-trophy fixes (421276c). 714 tests pass; pyright
(`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. **Phase 4: chunk 10** item identification, then **11** magic (builds on chunk 4; monsters already carry
   `spells`), **12** shops, then 13-14, per the dependency summary in backlog.md.
2. Deep levels are brutal (CR formula, noted in chunk 21); worth a look before long play-tests below level 10.
Milestone "fully playable": chunks 0-4, 7, 10, 11, 12, 15, 17; still to do: 10, 11, 12, 15, 17.

## Parked

- **Chunk 6** persistent levels: deferred (levels stay non-persistent; revisit later).

## Open questions for the user

None.

## Last session

2026-12-10 (third session): chunk 7 play-tested and fixed, chunks 8 and 9 built and checked in the running game
(pty driver, scratch only); backlog.md and done.md repaired after the chunk 7 move had put chunk 6 and the
backlog intro into done.md. Previous entry: docs/plan/sessions.md.

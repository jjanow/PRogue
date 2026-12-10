# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 11-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-10 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |

Chunk numbers never change (chunk 7 stays 7 when it moves between files). No separate decisions file: decisions
are recorded in their chunk (chunk 6's town and final-level choices are in done.md).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-3 done, and chunk 10 (item identification) from phase 4. This session: chunk 6 persistent levels
(d3e1446..468623c, un-parked by the user) and chunk 10 (da4ac57..cdeaffa), built in parallel worktrees and merged;
`SAVE_VERSION` 2.3 migrates 2.0 and 2.2 saves. 783 tests pass; pyright (`uvx pyright --pythonpath "$(which
python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. **Phase 4: chunk 11** magic (builds on chunk 4; monsters already carry `spells`), then **12** shops (sell
   prices can now use identified vs unidentified), then 13-14, per the dependency summary in backlog.md.
2. Deep levels are brutal (CR formula, noted in chunk 21); worth a look before long play-tests below level 10.
Milestone "fully playable": chunks 0-4, 7, 10, 11, 12, 15, 17; still to do: 11, 12, 15, 17.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-10 (fourth session): chunks 6 and 10 built by two agents in parallel worktrees, chunk 6 rebased on
chunk 10 (save migrations chained), both merged to main and play-tested together in the real game (pty driver,
scratch only). Found: debug menu `d`/`i` never fire (noted in chunk 10, done.md). Previous entry: docs/plan/sessions.md.

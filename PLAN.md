# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 12-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-11 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |

Chunk numbers never change (chunk 7 stays 7 when it moves between files). No separate decisions file: decisions
are recorded in their chunk (chunk 6's town and final-level choices are in done.md).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-3 done; from phase 4, chunks 10 (identification) and 11 (magic, 8b32c39: `data/spells.json`, spellbooks,
`Z` to cast, eight monster casters, `SAVE_VERSION` 2.4). 830 tests pass; pyright (`uvx pyright --pythonpath
"$(which python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. **Phase 4: chunk 12** shops (sell prices can use identified vs unidentified; spellbooks are a natural shop
   item), then 13-14, per the dependency summary in backlog.md.
2. Play-test magic deeper: monster casters, spellbooks on the floor, ball and beam spells were only
   unit-tested (chunk 11 in done.md). Deep levels are brutal (CR formula, noted in chunk 21).
Milestone "fully playable": chunks 0-4, 7, 10, 11, 12, 15, 17; still to do: 12, 15, 17.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-10 (fifth session): chunk 11 magic built, unit-tested (47 tests) and play-tested in the real game as an
Elf (pty driver; test save in slot 7, deleted; the user's slot 1 save only read). Previous entry: docs/plan/sessions.md.

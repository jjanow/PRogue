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

Phases 1-4 done: chunk 12 shops (`$` keepers in town, rare dungeon shops, temple), 13 room features (altar,
fountain, forge, herb bush with `,`), 14 traps (hidden overlay, `s` search, `D` disarm); `SAVE_VERSION` 2.7.
1013 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. **Phase 5: chunk 15** wire every stat (Perception already drives trap detection; Charisma drives shop
   prices), then 16 skills (Lockpicking hooks `traps.disarm_skill_bonus`), then 17 classes.
2. Play-test the new systems together in the real game: shops with real gold (start gold is 0), altar and forge
   odds, trap density by depth; magic casters and ball/beam spells are still unit-tested only (chunk 11).
   Known quirks of 12-14 are listed in done.md. Deep levels are brutal (CR formula, chunk 21).
Milestone "fully playable": chunks 0-4, 7, 10, 11, 12, 15, 17; still to do: 15, 17.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-10 (sixth session): chunks 12, 13 and 14 built by three agents in parallel worktrees, merged in order
(12 fast-forward, then 13 and 14 with save migrations chained 2.5 → 2.6 → 2.7); merged result smoke-tested
headless (shop, forge and traps on one level through cache, save/load and town return) and launched in a pty.

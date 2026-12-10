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

Phase 1 done and Phase 2 done apart from chunk 6 (parked). Chunk 7 done: `f` fires the missile weapon,
`t` throws any pack item (ammo stacks, range falloff, breakage and recovery, potions shatter on monsters). Chunk 0: README matches the game (controls from
`data/keybindings.json`, town, BSP generation, materials, file tree). Chunk 4: look cursor (`x`) with a reusable
`Game.start_targeting(prompt, on_confirm)` for ranged attacks and spells. Chunk 5: message log (`Ctrl+P`/`M`,
500 lines, repeats collapsed, saved). 637 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`)
shows only the 18 errors already on 911506d.

## Next, in order

1. Play-test chunk 7 in the real game (a bow character clearing a level at range); tune ranges or
   breakage if it feels off.
2. **Chunk 8** monster ability schema, then **9** monster content pass.
3. Then Phase 4 (10-14) per the dependency summary in backlog.md; chunk 11 also builds on chunk 4.
Milestone "fully playable": chunks 0-4, 7, 10, 11, 12, 15, 17; still to do: 10, 11, 12, 15, 17.

## Parked

- **Chunk 6** persistent levels: deferred (levels stay non-persistent; revisit later).

## Open questions for the user

None.

## Last session

2026-12-10 (second session): chunk 7 built (c005eba, after WIP 0e8ea80) and unit-tested; not yet run
in the real game (session was short on tokens). Previous entry: docs/plan/sessions.md.

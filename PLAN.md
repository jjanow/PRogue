# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 18-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-17 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |

Chunk numbers never change (chunk 7 stays 7 when it moves between files). No separate decisions file: decisions
are recorded in their chunk (chunk 6's town and final-level choices are in done.md).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-5 done; the "fully playable" milestone is reached. Chunk 15 wired every stat (`classes/stat_effects.py`),
16 added skills (16 kept, ranks 0-10, `S` screen, locked vault doors), 17 added classes (Warrior, Ranger, Mage,
Rogue, Cleric in `data/classes.json`); `SAVE_VERSION` 2.9. 1149 tests pass; pyright
(`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. Play-test the whole game as each class: shops with class gold, altar and forge odds, trap density and locked
   vaults by depth, skill gain pace, spell casters (ball/beam spells still unit-tested only). Deep levels are
   brutal (CR formula, chunk 21). Known quirks of 12-16 are listed in done.md.
2. **Phase 6:** chunk 18 dungeon variety by depth, then 19 monster ecology, 20 town life; 21 balance pass and
   simulation harness fits well right after the play-test.

## Parked

Nothing.

## Open questions for the user

- Chunk 15 changed ranged hit chance: shots use the launcher's bonus, not the wielded melee weapon's (one-line
  revert in `CombatSystem.ranged_attack`). Keep it?

## Last session

2026-12-10 (seventh session): chunks 15, 16 and 17 built one after another by three agents on branches in the
main checkout, each reviewed (suite, pyright, diff) and fast-forwarded into main; 16 and 17 smoke-tested in a pty
through character creation, save and load (every class created, Mage cast Blink).

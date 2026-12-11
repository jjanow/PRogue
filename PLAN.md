# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 18-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-17 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |
| [docs/decisions-log.md](docs/decisions-log.md) | design decisions from session 9 on (older ones sit in their chunk in done.md) | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-5 done; the "fully playable" milestone is reached. Classes, skills and every stat are wired (chunks
15-17). Chunk 21: harness `tools/simulate.py` (part 1), first balance pass and the borg (`Ctrl+B`, part 2),
deep balance (part 3: loot materials by depth, armour defense by slot, monster fighting skill, deep scaling;
median bot death depth 9-10.5, Mage 6.5). Balance numbers live in `data/game.json`. `SAVE_VERSION` 2.10.
1199 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on
911506d.

## Next, in order

1. **Phase 6:** chunk 18 dungeon variety by depth, then 19 monster ecology, 20 town life.
2. **Chunk 21 part 4 (optional):** the Mage lags (median death depth 6.5); out-of-depth uniques (Silkweave,
   Corvin) kill often. Details: backlog.md chunk 21. Hands-on play of depths 1-5 per class (or watching the
   borg) is the user's call.

## Parked

Nothing.

## Open questions for the user

- Chunk 15 changed ranged hit chance: shots use the launcher's bonus, not the wielded melee weapon's (one-line
  revert in `CombatSystem.ranged_attack`). Keep it?

## Last session

2026-12-10 (tenth session): chunk 21 part 3 in eight sweeps (ten processes, 40k-turn cap). Deep monster
scaling alone moved nothing; instrumented runs found monster melee never landed past depth 1 (any-depth
materials, full material defense per slot). Fixed both (user's choice), added monster fighting skill, the
borg casts bolts at adjacent foes. Commits e7ebfd0 and the wrap commit.

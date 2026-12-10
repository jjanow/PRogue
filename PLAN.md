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
Rogue, Cleric in `data/classes.json`); `SAVE_VERSION` 2.9. Chunk 21 part 1 done: `tools/simulate.py` (bot runs
and probes; findings in backlog.md under chunk 21). 1160 tests pass; pyright
(`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. **Chunk 21 part 2, balance from the harness findings:** food supply (starvation kills over half the bots),
   the monster CR formula (wall at depths 7-12), skill gain (Shields 10 for everyone), starting gold vs shop
   prices; check the Cleric turn-cap runs and levels left without a stair. Rerun `python tools/simulate.py runs`
   after each change (30 runs, ~10 min). A short hands-on play of depths 1-5 per class for feel is the user's call.
2. **Phase 6:** chunk 18 dungeon variety by depth, then 19 monster ecology, 20 town life.

## Parked

Nothing.

## Open questions for the user

- Chunk 15 changed ranged hit chance: shots use the launcher's bonus, not the wielded melee weapon's (one-line
  revert in `CombatSystem.ranged_attack`). Keep it?

## Last session

2026-12-10 (eighth session): replaced the hand play-test with a simulation harness (chunk 21 part 1):
`tools/simulate.py`, a bot and six probes; two 30-run sweeps (the second after fixing the bot's eating); FOV
bounded to the player's room (bot 5x faster, same result). Commits 08ed01a, 31ad0ca, 07f9310.

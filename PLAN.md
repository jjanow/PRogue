# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, open chunks 21-24 in full, the dependency summary and the "fully playable" milestone | before starting a chunk (grep `^### Chunk 7 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-20 with their commits | when a chunk number comes up |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older status notes (the state and gap table at commit 253daa7) | rarely; `git log` too |
| [docs/decisions-log.md](docs/decisions-log.md) | design decisions from session 9 on (older ones sit in their chunk in done.md) | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-6 done; the "fully playable" milestone is reached. Phase 6 (s11): dungeon themes by depth with maze
and vault levels (18), monster ecology: doors, item use, stair escapes and arrivals, pack alarm (19), town
life: townsfolk with rumours, quest board, bank (20). Chunk 21 parts 1-3 (harness, the borg `Ctrl+B`, deep
balance) are done. Balance numbers live in `data/game.json`, themes in `data/dungeon_themes.json`.
`SAVE_VERSION` 2.13. 1326 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the
18 errors already on 911506d.

## Next, in order

1. **Chunk 21 part 4:** Phase 6 made the bot shallower: median death depth 6 for four classes (Cleric 8.5),
   was 7-10.5 on the same seeds; each chunk alone costs at most ~1 depth, together ~2. Numbers and levers
   (caves sight and weight, stair-arrival spawns awake, monster potions): backlog.md chunk 21. Also the Mage
   lag and out-of-depth uniques (Sir Corvin, Silkweave).
2. **Phase 7:** chunk 22 seeds and reproducibility (before more sim tuning helps most), 23 UX polish, 24
   release hardening.

## Parked

Nothing.

## Open questions for the user

- Chunk 15 changed ranged hit chance: shots use the launcher's bonus, not the wielded melee weapon's (one-line
  revert in `CombatSystem.ranged_attack`). Keep it?

## Last session

2026-12-10 (eleventh session): Phase 6 in parallel, one agent per chunk in its own worktree (18 themes, 19
ecology, 20 town), merged into main with save versions 2.11-2.13 chained. At merge: a vault level whose vault
can't be sealed is now regenerated. Same-seed bot comparison per chunk found the combined drop (chunk 21 part
4). Merges fa04b0b, bba71eb, e1b7357 and the wrap commit.

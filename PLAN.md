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
15-17). Chunk 21: harness `tools/simulate.py` (part 1) and a first balance pass (part 2, 8c50cfb: monster stats
from CR alone, food, skill gain, starting gold). The bot is now **the borg** (`classes/borg.py`, `Ctrl+B` in the
game, Angband-style); `SAVE_VERSION` 2.10. 1176 tests pass; pyright
(`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on 911506d.

## Next, in order

1. **Chunk 21 part 3, tighten past depth 12:** last sweep had median depth 14-19.5, 9 of 50 boss kills, the
   Cleric never died (Shields 10). Target: a median bot dies around depth 10-12. Run
   `python tools/simulate.py runs --classes X` for the five classes in parallel (~15 min). Findings and what was
   tried: backlog.md chunk 21, decisions-log.md s9. Hands-on play of depths 1-5 per class (or watching the borg)
   is the user's call.
2. **Phase 6:** chunk 18 dungeon variety by depth, then 19 monster ecology, 20 town life.

## Parked

Nothing.

## Open questions for the user

- Chunk 15 changed ranged hit chance: shots use the launcher's bonus, not the wielded melee weapon's (one-line
  revert in `CombatSystem.ranged_attack`). Keep it?

## Last session

2026-12-10 (ninth session): chunk 21 part 2, four bot sweeps (two at 30 runs, two at 50, run one process per
class): monster formula, food, skills, gold; found that "no stair" levels and Cleric turn caps were the bot
stopping at a found trap. Made the bot a game feature on the user's request (the borg, Ctrl+B; pty and `screen`
smoke test). Adopted the goldbox/grimoire wrap procedure (AGENTS.md). Commit 8c50cfb.

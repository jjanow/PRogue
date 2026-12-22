# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a roguelike (Python; a pygame-ce window by default, `curses` in the terminal). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | open chunks and acceptance criteria | before starting a chunk |
| [docs/plan/graphical-tiles.md](docs/plan/graphical-tiles.md) | graphical window, tile generation and release checks | chunks 40–43 (54-55 are in done.md) |
| [docs/plan/story.md](docs/plan/story.md) | main quest, endings and every side quest (spoilers) | chunks 74-80 |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks and their commits | when a chunk number comes up |
| [docs/plan/balance-s12.md](docs/plan/balance-s12.md) | chunk 21 part 4 sweeps and commands | rarely |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older session notes | rarely; `git log` too |
| [docs/decisions.md](docs/decisions.md) | short digest of standing rules | at session start |
| [docs/decisions-log.md](docs/decisions-log.md) | the full record of decisions from session 9 on | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

**v0.1.0 released** (2026-12-11). CI runs on version tags. Chunks 1-58, 60 and 62 are done (`docs/plan/done.md`). Save format 2.31.
The balance baseline passes `python tools/simulate.py check`; the suite has 1,643 tests.
The game has: a pygame-ce window by default (`--terminal` for curses) with one 32-colour tile style; generated worlds up to
512x384 with towns, side dungeons and the Crypt, sealed behind one shard per side dungeon; five classes; 26 skills from
0 to 1000, learned by challenge; one status effect engine; 9 spells; Scrolls of Recall; composite gear; notice-board jobs; data packs with Python scripts; the borg.

## Next, in order

Planned 2026-12-22 (user: full character development, quests, crafting, runes, psionics and more). Details and criteria in
`backlog.md`; story and side quests in `story.md`. One chunk (or part of one) per session.

- Character: **59** perks ·
  **61** trainers, masteries
- Groundwork: **63** allies, pets, mounts
- Magic and mind: **64** eight circles of spells · **65** Mark and Recall runes · **66** Gate Travel, runebook ·
  **67** psionics, Psion class · **68** all disciplines
- Crafting: **69** gathering · **70** crafting core, smithing · **71** leather, bows, jewels · **72** alchemy, cooking ·
  **73** enchanting, inscription
- Quests: **74** quest engine · **75** conversations, journal · **86** day, night, weather · **76** main quest act I · **77** act II ·
  **78** act III, endings · **79** town side quests · **81** wilderness places
- World life: **82** guilds, reputation · **83** treasure maps, fishing · **84** a house · **85** elites, champions ·
  **80** wild and deep side quests · **87** sound, music · **88** tavern, arena · **89** codex, deeds, the Rift
- Milestone: **90** borg and balance · **91** release

New chunks start at 92.

**In progress (session 53, two chunks at a time, user: up to 62):** merged: 61 part 1 (trainers, books) and 59 part 1 (perk engine, 48
perks for Swords, Shields, Archery, Stealth, Evocation, First Aid; its balance probe still runs in `../PRogue-wt-59`). Also merged: 59
part 2 (Daggers, Axes, Blunt Weapons, Polearms, Thrown Weapons; probe running in `../PRogue-wt-59b`). Running: 59 part 3 (`chunk-59c`:
Dual Wielding, Backstab, Lockpicking, Conjuration, Restoration) and 61 part 2, masteries (`chunk-61b`, save 2.32). Then 59 part 4 (the ten
skills of chunk 58), the probes of parts 3 and 4, and a new balance baseline.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-22 (fifty-second session). Planning only, no game code changed: chunks 57-91 written, with the main quest "What the
Valley Owes" and 28 side quests in `story.md`. User's rulings: moongates are flat 3D blue shimmering doorways with white
sparkles; runes and gates work while carrying the Crown. Next: chunk 57. No open questions.

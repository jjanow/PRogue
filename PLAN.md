# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a roguelike (Python; a pygame-ce window by default, `curses` in the terminal). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | open chunks and acceptance criteria | before starting a chunk |
| [docs/plan/graphical-tiles.md](docs/plan/graphical-tiles.md) | graphical window, tile generation and release checks | chunks 40–43 (54-55 are in done.md) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks and their commits | when a chunk number comes up |
| [docs/plan/balance-s12.md](docs/plan/balance-s12.md) | chunk 21 part 4 sweeps and commands | rarely |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older session notes | rarely; `git log` too |
| [docs/decisions.md](docs/decisions.md) | short digest of standing rules | at session start |
| [docs/decisions-log.md](docs/decisions-log.md) | the full record of decisions from session 9 on | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

**v0.1.0 released** (2026-12-11). CI runs on version tags. Phase 8 and chunk 21 (`6cbb3cb`) are complete.
The balance baseline (100 slices since chunk 48) passes `python tools/simulate.py check`.
Chunks 32-44 added the four-town valley, composite gear, generated worlds (save 2.20), Booksellers and Recall,
borg gear choices, inventory filters, the pygame-ce window with generated tiles (`tiles/default/`, with
one sign per shop kind) and data packs (`docs/modding.md`, save 2.22); details in `docs/plan/done.md`.
Held movement keys repeat, stopping when something needs attention (session 43).
Chunk 45 (`04c3208`) lets packs run Python scripts against gameplay API version 1: item and spell effects,
`item_used`/`spell_cast` hooks, and per-pack state in saves (2.23). Example: `examples/packs/ember-rites/`.
Chunk 46 (`8144b67`) leaves one record per base ID and makes repeats an error; new balance baseline.
Chunk 47 (`6d3b712`) makes the window the default (`--terminal` for curses), falling back to the terminal when
no window can open; `c010b4a` keeps it off other displays (`x11` when only `DISPLAY` is set).
CI (tags and manual runs) checks on Windows and macOS that the window opens by default (`tools/ci_window_check.py`).
Chunks 48-49 (`b1050bc`, `3305f1b`) speed health and mana regen while resting (Con speeds healing) and cut the
borg's mana rests.
Chunk 50 (`dfd23e5`) gives side dungeons random depth ranges, seals the Crypt's last stair behind one shard per side dungeon
(save 2.24) and has the borg tour the valley; the gold Crown no longer turns into coins.
Chunks 51-54 generate the overworld from elevation, climate and rivers (`classes/overworld.py`), add the World step with
size presets up to 512x384 and custom sizes (save 2.25), and draw it with connected 32-colour tiles.
Chunk 55 gives every other tile the same style and each dungeon theme its own walls. Chunk 56 prunes the tests to 1,643.

## Next, in order

Nothing planned. New chunks start at 57.

## Parked

Nothing.

## Open questions for the user

None.

## Last session

2026-12-21 (fifty-first session). Chunk 55: towns, dungeons, items and figures now share the overworld's Ultima V style,
and each dungeon theme has its own walls. Chunk 56: the test suite went from 2,074 to 1,643 tests (user: too many for a
small game) with 0.1% of covered branches lost. All pass; check +0/-0. No open questions.

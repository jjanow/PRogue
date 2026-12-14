# Backlog: open chunks

The chunks still to do, moved out of PLAN.md (2026-12-09); PLAN.md lists the next ones in order. Chunk numbers never
change: grep `^### Chunk 10 ` here. Finished chunks are in [done.md](done.md). Each chunk lists its goal, the files it
touches, its tests, the docs to update and a "done when" bar.

This plan breaks the remaining work into chunks, each about one commit (or a small PR), ordered so that every chunk builds only on chunks before it. Each chunk lists its goal, the files it touches, its tests, the docs to update and a "done when" bar.

**Acceptance criteria that apply to every chunk** (they are left out of each chunk below):

- `python -m pytest tests/` is green, and new functions and methods have tests in `tests/` that mirror `classes/`.
- Code passes pyright strict, like the rest of the codebase.
- `AGENTS.md` is updated as its maintenance rules require (new files go in "Other Key Classes", new data goes in "Data Files", new fields go in "Adding Content", architecture changes go in "ECS Architecture" or "Game Object").
- `README.md` controls and mechanics reflect any player-visible change.
- Any new persistent state round-trips through `save_manager` (save → load → equal), and older saves load through the existing `version` check.
- New content stays data-driven: if a feature can be expressed in `data/` JSON, it is.

## Modding

### Chunk 45 — Add gameplay scripting for mods

- Choose a runtime that can ship on the supported desktop platforms. Let enabled packs declare scripts in
  their manifests and expose documented, versioned gameplay hooks. Start with item use and spell effects so
  a pack can define behavior beyond the JSON effect vocabulary.
- Route effects and randomness through the same game actions and run RNG used by built-in content. Dispatch
  callbacks in pack order. Give hooks access to run state through the API and keep persistent mod state scoped
  to its pack in the save. Report script errors with the pack and hook that produced them.
- Done when an example mod registers a new scripted effect, works in both frontends, and preserves its state
  through save and load. Tests cover callback order, seeded behavior, and a script error reported at the hook.

## Cleanup and defaults

### Chunk 46 — Remove duplicate base item records

- `data/items/rings.json` lists Ring, Band, Signet, Loop and Seal twice, and `Siege Crossbow` is defined in both
  `missile_weapons.json` and `equipment_expansion.json` with different stats. Keep one record per name: pick the
  Siege Crossbow stats deliberately (compare it with the other crossbows).
- Make a repeated name in base data an error in `data_packs` (the base-duplicate allowance goes) and add a data
  test that every item, monster, material and spell ID is unique.
- Loot and shop odds move, so run `python tools/simulate.py check` and commit a new baseline with the change.
- Done when no base ID repeats, the pack layer rejects base duplicates, saves holding either Siege Crossbow
  still load, and the balance check passes against the new baseline.

### Chunk 47 — Make the graphical window the default

- `progue` (and `./progue.sh`, `progue.cmd`, `python pRoguelike.py`) opens the pygame-ce window; a new
  `--terminal` flag plays in curses. `--tile-size` and `--tileset` apply to the window without `--graphics`,
  which stays as an accepted alias.
- Move pygame-ce from the `graphics` extra into the normal dependencies (keep the extra as an empty alias so
  old install commands work). When pygame-ce is missing or no display can open (SSH, headless), fall back to
  the terminal with a one-line note instead of exiting.
- Update the README (how to run, the terminal option), `docs/smoke-test.md`, the launchers and their tests, the
  release matrix's headless graphics tests, and the CLI tests.
- Done when a fresh `pip install .` opens the window by default on Linux and Windows, `--terminal` plays as
  before, and a run without a display falls back to the terminal with the note.

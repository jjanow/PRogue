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

## Graphical tiles

See [Graphical tiles for PRogue](graphical-tiles.md) for the file touchpoints, tests and acceptance criteria.

### Chunk 42 — Make the window a complete play option

Add the opt-in launcher and share the UI flows, turns and saves across both displays. Done when new and loaded runs
work through the graphical entry point and both displays can open the same saves. Carry forward the pilot's compact
tile size and external tileset option.

### Chunk 43 — Generate, validate and ship the approved tileset

Generate the approved artwork on u2 or u3, review it in play, and package it with semantic IDs and fallbacks. Done
when artwork and fallback coverage pass for all three map contexts in an installed build.

## Modding

### Chunk 44 — Add installable data packs and save compatibility

- Discover packs in a per-user mods directory. Use a versioned manifest with a stable pack ID and version.
  Let users enable packs and set their load order. Use the same packs in the terminal and graphical window.
- Support additions and per-ID overrides for monsters, items, spells, and spawn tables. Resolve references after
  applying enabled packs in order and identify the pack, file, and record in validation and conflict reports.
  Document precedence so players can tell which definition a run will use.
- Record the ordered gameplay pack IDs and versions in new saves. Load older saves as base-game runs.
  When a required pack or compatible version is missing, identify it and preserve the save until the
  player can restore the required pack setup. Include a save migration if the format changes.
- Done when an example pack adds content and overrides existing records from outside the checkout, conflicting
  packs produce a predictable result with a diagnostic, and a seeded modded run survives a save/load round trip
  in either frontend. Tests also cover loading older saves and reporting a missing required pack.

### Chunk 45 — Add gameplay scripting for mods

- Choose a runtime that can ship on the supported desktop platforms. Let enabled packs declare scripts in
  their manifests and expose documented, versioned gameplay hooks. Start with item use and spell effects so
  a pack can define behavior beyond the JSON effect vocabulary.
- Route effects and randomness through the same game actions and run RNG used by built-in content. Dispatch
  callbacks in pack order. Give hooks access to run state through the API and keep persistent mod state scoped
  to its pack in the save. Report script errors with the pack and hook that produced them.
- Done when an example mod registers a new scripted effect, works in both frontends, and preserves its state
  through save and load. Tests cover callback order, seeded behavior, and a script error reported at the hook.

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

### Chunk 40 — Share the map presentation rules

Extract the viewport, map layers and player-visible information into a shared view. Done when curses renders the same
map with the same controls and the view is covered by seeded, visibility and layer-order tests.

### Chunk 41 — Pilot the graphical window and u2/u3 artwork

Prove that a desktop window can draw and control the shared map using a small sample of tiles generated on u2 or u3.
Done when the in-game pilot is ready for a choice of art direction, tile size and first-release asset list.

### Chunk 42 — Make the window a complete play option

Add the opt-in launcher and share the UI flows, turns and saves across both displays. Done when new and loaded runs
work through the graphical entry point and both displays can open the same saves.

### Chunk 43 — Generate, validate and ship the approved tileset

Generate the approved artwork on u2 or u3, review it in play, and package it with semantic IDs and fallbacks. Done
when artwork and fallback coverage pass for all three map contexts in an installed build.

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

### Chunk 33 — Seeded overworld generation

- Generate the overworld from the run seed, with configurable width, height, town count and dungeon count.
- Support worlds wider and taller than the terminal. The viewport follows the player while moving and
  adapts to terminal resizes independently of the generated map.
- Distribute terrain and sites, and guarantee a route from the starting area to every town and dungeon.
- Keep location IDs stable for a generated run so discovery, fast travel, town visits and dungeon caches
  survive save and load. Preserve the world of existing saved runs.
- Done when different seeds produce different connected worlds, the same seed and settings reproduce the
  same world, site counts match the settings, and a player can cross and revisit a map that spans several
  screens horizontally and vertically.

### Chunk 35 — Audit all magic items

- Review every magical equipment effect, artifact, potion, scroll, and spellbook in the item data. Include
  existing items with names or descriptions that imply a magical effect.
- Test each effect through the normal play actions at the depths where players can acquire it. Verify the
  outcome, target, duration, resistances, resource cost, identification text, and save behavior as applicable.
- Fix effects that do nothing, mislead the player, or are too weak to offer a practical use. Check that rarity
  and price reflect what each item can do, and run the balance check after tuning.
- Done when every magic item has a working effect, an accurate description, and a useful situation in play.

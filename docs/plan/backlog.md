# Backlog: open chunks

The chunks still to do, moved out of PLAN.md (2026-12-09); PLAN.md lists the next ones in order. Chunk numbers never
change: grep `^### Chunk 10 ` here. Finished chunks are in [done.md](done.md). Each chunk lists its goal, the files it
touches, its tests, the docs to update and a "done when" bar.

This plan breaks the remaining work into chunks, each about one commit (or a small PR), ordered so that every chunk builds only on chunks before it. Each chunk lists its goal, the files it touches, its tests, the docs to update and a "done when" bar.

**Acceptance criteria that apply to every chunk** (they are left out of each chunk below):

- `python -m pytest tests/` is green, and new functions and methods have tests in `tests/` that mirror `classes/`.
- Code passes pyright strict, like the rest of the codebase.
- `AGENTS.md` is updated as its maintenance rules require (new files go in the "Other Key Classes" table, new data goes in "Data Files", new fields go in "Adding Content" — all in `docs/reference/` — and architecture changes go in the relevant `docs/reference/` file).
- `README.md` controls and mechanics reflect any player-visible change.
- Any new persistent state round-trips through `save_manager` (save → load → equal), and older saves load through the existing `version` check.
- New content stays data-driven: if a feature can be expressed in `data/` JSON, it is.

## Open chunks

Chunks 51-54 give PRogue a generated world (user, session 50: "randomly generated and configurably large",
"fully graphically tiled", "mirror the style of Ultima 5 graphics on the Amiga", "whole world generation like Dwarf
Fortress", "just the geography"). No civilisations, history or legends. They run in parallel against this contract:

- **Terrain:** the glyphs, `WORLD_WALKABLE` and `WORLD_BLOCKED` in `classes/overworld.py`. Rivers (`R`) can be waded.
  Deep water (`=`), mountains (`#`) and peaks (`N`) can't be entered. Trees block sight as before, and so do mountains
  and peaks. No boats, so every site is on the home landmass.
- **Settings:** `OverworldConfig` holds size, site counts and four -2..2 levels. `Game(..., world_config=None)` uses
  `data/game.json` when none is given, which keeps tests, the simulator and the borg on the small world.
- **Tile IDs** (all fall back by dropping the last part, then to the glyph):
  `world.<terrain>` for grass road hill forest tree water marsh sand bridge mountain river scrub savanna tundra snow
  ice jungle taiga badlands deep_water peak town dungeon; `.v1`/`.v2` are cosmetic variants of the open terrains, chosen
  from the coordinates alone. `world.road.<sides>` and `world.river.<sides>` name the connected sides as a subset of
  `nesw` in that order (`ns`, `esw`); `world.bridge.ew` and `world.bridge.ns` name the direction walked.
  `world.town.home`, `world.dungeon.primary` and `world.dungeon.<theme>` (caves crypts forges maze) name sites.
  `player.world` and `world.monster.<name>`, `world.monster.family.<family>`, `world.monster` are the
  overworld figures; monsters then use their normal chain.
- **Shores:** `world.shore.n/e/s/w` (land on that side) and `world.shore.ne/se/sw/nw` (land on that diagonal only) are
  transparent overlays on water. Roads, rivers, bridges, sites, mountains and trees are transparent and lie on the
  neighbouring ground. Neighbour lookups use explored cells only, so art never reveals unexplored land.

- **One list:** `classes/world_tiles.py` holds every ID; the map view and the tileset are both tested against it. A road or
  river with no connected side uses the plain ID.
- **Ownership:** 51 owns `classes/overworld.py`, `classes/game_config.py` and the `overworld` object in `data/game.json`;
  52 adds a separate `world_sizes` list there and owns every rule in `classes/game.py` (sight, walking, encounters) for the
  new glyphs. Stored glyphs never change; 53 maps them to separate display glyphs. `BLOCKING_TILES` in
  `classes/targeting.py` treats `=` as a town counter: 53 makes names and blocking depend on the context.
- **Run length:** every preset keeps five dungeons (the seal needs a shard from each side dungeon). Towns grow with size.

### Chunk 51 - Generate the world's geography

Files: `classes/overworld.py`, `data/game.json`, `data/maps/overworld.json`, `tests/test_overworld.py`.
Elevation from seeded noise, sea level, temperature (latitude and altitude), rainfall (with rain shadow), drainage,
then biomes; rivers follow the surface downhill to the sea or a lake; beaches, foothills, mountains and peaks follow
elevation. Sites sit on suitable reachable land; roads take the cheapest route and bridge rivers. Pure Python, own RNG
stream, same seed and settings give the same world.
Done when 50 seeds at each of several sizes and extreme settings give a valid world (all sites reachable on foot, the
Crypt near home), each setting visibly moves its share of terrain, and 512x512 takes under about 15 s and 140x40 under 0.15 s.
A world too cramped for its sites re-rolls deterministically, then lowers the sea; generation never raises.

### Chunk 52 - Choose the world's size and climate, and make large worlds play well

Files: `pRoguelike.py`, `classes/options.py`, `classes/game.py`, `classes/save_manager.py`, `data/game.json`, tests.
A World step for new runs: size presets (data-driven) or custom width and height, the four levels, and the world seed;
the last choice is remembered. Per-step cost on the overworld must not grow with the map's area.
Done when a run at every preset starts, travels, saves and loads, and a step on 512x512 costs about the same as on 140x40
(tested by counting cells touched, not wall time). Trip hunger and encounters on the default preset are measured and sane.

### Chunk 53 - Present the world with connected tiles

Files: `classes/map_view.py`, `classes/graphics_display.py`, `classes/tileset.py`, `classes/targeting.py`, tests.
Emit the IDs above, shores and ground under transparent tiles; names in look mode; readable terminal glyphs and colours.
Done when every emitted ID is in the list or falls back, and tests show unexplored neighbours never change a tile.

### Chunk 54 - Generate the world tiles in the style of Ultima V on the Amiga

Files: `tools/tiles/`, `tiles/default/`, `tests/` for both.
Original art generated on u2, never copied or traced from the game: chunky low-resolution pixels, one fixed palette of at
most 32 colours from the Amiga's 12-bit range, black outlines and flat dithered texture. Every ID above at 40 and 24 px.
u2 makes only the base textures and figures. Connected roads and rivers, shores and variants are composed from masks in
`tools/tiles/process.py`, so their edges meet.
Done when every listed ID has art at both sizes, tests check the palette and that connecting edges match, and a rendered
sample world has been looked at.

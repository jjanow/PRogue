# PRogue default tileset

The graphical window (`progue --graphics`) draws the map with these tiles at 40 px (default) and 24 px
(`--tile-size 24`). `tileset.json` maps the semantic tile IDs from the shared map view to cells in
`tiles-40.png` and `tiles-24.png`. Its format is documented in the main README under "Replacement tiles".

## Fallbacks

A tile without art of its own uses the next key in its chain, then the map glyph:

- A monster tries `monster.<name>`, then `monster.family.<archetype>`, then `monster`. Giant Rat,
  Skeleton and Malgareth the Hollow King have their own art. Humanoids, undead and animals have family art.
  Abominations and constructs use the generic monster.
- A shopkeeper tries `<context>.shopkeeper.<shop id>` (the shop's sign, such as `town.shopkeeper.armorer`), then
  `<context>.shopkeeper`. A shop added by a mod uses the generic merchant until a tileset gives it a sign.
- Any other ID drops its last dotted part: `dungeon.wall.caves` uses `dungeon.wall`, and `dungeon.door.locked`
  would use `dungeon.door`.
- Herbs, unclassified equipment and other floor items keep their glyphs. An emptied fountain or picked herb bush
  becomes plain floor, as on the terminal.

Sprites with transparent pixels on terrain cells draw over the tile named in `underlays` (the context's floor,
or a counter under a shopkeeper).

## Origin

All tiles were generated on the project's own ComfyUI host (u2) with the `pixel-sprite` workflow of the
`local-llm` tools: Z-Image-Turbo (Apache-2.0) with tarn59's pixel art style LoRA (Apache-2.0), BiRefNet v1 (MIT)
for sprite cut-outs and proper-pixel-art 2.0.0 (MIT) for the pixel grid. The prompt, seed and colour ramp of
every tile are in `tools/tiles/briefs.json` in the source repository, with the masters the atlases are built
from (`python -m tools.tiles.tilegen build`).

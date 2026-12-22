# PRogue default tileset

The graphical window (`progue`) draws the map with these tiles at 40 px (default) and 24 px
(`--tile-size 24`). `tileset.json` maps the semantic tile IDs from the shared map view to cells in
`tiles-40.png` and `tiles-24.png`. Its format is documented in the main README under "Replacement tiles".

## Fallbacks

A tile without art of its own uses the next key in its chain, then the map glyph:

- A monster tries `monster.<name>`, then `monster.family.<archetype>`, then `monster`. Giant Rat, Kobold, Wolf,
  Skeleton and Malgareth the Hollow King have their own art. Humanoids, undead and animals have family art.
  Abominations and constructs use the generic monster.
- On the overworld a monster tries the same names with `world.` in front (`world.monster.<name>` and so on), and the
  player is `player.world`. The bundled tileset gives both places the same figures; another tileset can differ.
- A shopkeeper tries `<context>.shopkeeper.<shop id>` (the shop's sign, such as `town.shopkeeper.armorer`), then
  `<context>.shopkeeper`. A shop added by a mod uses the generic merchant until a tileset gives it a sign.
- A trainer tries `npc.trainer.<trainer id>` (the `id` in `trainers.json`, such as `npc.trainer.healer`), then
  `npc.trainer`, then `npc`. The nine trainers of the game have their own art; one added by a mod looks like other
  townsfolk until a tileset draws it.
- Any other ID drops its last dotted part: `dungeon.wall.halls` uses `dungeon.wall`. The other six dungeon themes
  have walls of their own.
- Herbs, unclassified equipment and other floor items keep their glyphs. An emptied fountain or picked herb bush
  becomes plain floor, as on the terminal.

Sprites with transparent pixels on terrain cells draw over the tile named in `underlays` (the context's floor,
or a counter under a shopkeeper).

## Style

Every tile is chunky pixels, flat colours and dark outlines in the manner of a late-1980s 16-bit home computer RPG. A
40 px tile is a 20x20 grid shown at 2x; a 24 px tile has its own 24x24 reduction of the same master. All of them share
one palette of 32 colours, each from the 4096-colour (12-bit) range:

```text
greys   000 444 777 aaa ddd fff        blues   005 008 22c 48f 9df    teals  144 377
greens  030 050 181 3b2 8e4            olives  551 884 ba3 ee6
earths  310 630 953 c84 eb6 fe9        accents 800 d22 f82 639
```

## Towns and dungeons

- **Walls, paving and boards** are courses of blocks that repeat across the tile, flecked with the shades of a
  generated texture. The crypt, forge, abyss, maze and vault walls recolour the plain dungeon wall; cave walls are
  the overworld's boulders, packed close.
- **Doors, stairs, features, items, signs and figures** are transparent and lie on the floor named in `underlays`.
  Trees stand on grass, in town too.

## World map

- **Ground** (`world.grass`, `world.water` and so on) is opaque: one generated motif scattered over a flat colour,
  with two variants (`.v1`, `.v2`). Motifs that cross an edge wrap round and are the same in all three, so any mix
  of variants joins up.
- **Raised** tiles (tree, mountain, peak, road, river, bridge, towns, dungeons, figures) are transparent and lie on
  whatever ground is below.
- **Roads and rivers** have a tile for each set of connected sides (`world.road.ns`, `world.river.esw`), cut from a
  generated texture with a winding mask. They cross every edge at the same cells: 4 wide plus outline for roads and
  6 for rivers on the 20 grid, 5 and 7 on the 24 grid. `world.bridge.ew` and `.ns` already hold the river below and
  the road on either side, so they suit a road crossing a river that runs straight on.
- **Shores** (`world.shore.n` ... `.nw`) are beach and surf to lay over a water tile. Surf stops short of the corners,
  so neighbouring sides can be drawn together in any order. A corner tile is for land on that diagonal only.

## Origin

All artwork was generated on the project's own ComfyUI host (u2) with the `pixel-sprite` workflow of the
`local-llm` tools: Z-Image-Turbo (Apache-2.0) with tarn59's pixel art style LoRA (Apache-2.0), BiRefNet v1 (MIT)
for sprite cut-outs and proper-pixel-art 2.0.0 (MIT) for the pixel grid. The shores, the courses of blocks
and the road, river and bridge shapes are drawn by `tools/tiles/process.py`. The prompt, seed and colours of every master are in
`tools/tiles/briefs.json` in the source repository, with the masters the atlases are built from
(`python -m tools.tiles.tilegen build`).

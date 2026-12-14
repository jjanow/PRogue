# Chunk 41 tile pilot

This page records the chunk 41 pilot. Chunk 43 shipped the full tileset in
[tiles/default](../../../tiles/default/README.md), which the pilot window now draws. The pilot's own
manifest and 16 to 40 px atlases are kept here as the review record.

Run the review dungeon from a checkout with Python 3.10 or newer.

```sh
python -m pip install pygame-ce==2.5.8
python -m tools.graphics_pilot
```

On Windows, install `windows-curses` as well. Press **F2** to switch between 40 and 24 px tiles and **F3** to
switch between native scale and 2× nearest-neighbor zoom. The pilot opens at 40 px. Use `--tile-size 24` for
compact play. Move with the arrows, keypad, or vi keys. Press
**x** to look, **Tab** and **Shift+Tab** to cycle monsters, **Enter** to describe a tile, and **Esc** to cancel.
Press Esc on the map to close the window. Ctrl+B twice starts the borg, and any gameplay key takes back control.
The sample dungeon uses the normal movement, combat, sight, and targeting rules. Its runs are disposable.

## Review

[40 px style reference](review-40.png) · [24 px at native scale](review-24.png) ·
[16 px at native scale](review-16.png) · [16 and 24 px at 2×](review-zoom.png)

The frames show the same map and target. The room on the right is remembered and the surrounding unexplored
cells are blank. The repeating floor and wall have matched opposing edges. At 16 px the skeleton and potion lose
detail, and the rat is harder to distinguish from the floor. The selected **40 px** style uses cool slate
terrain, restrained floor contrast, and saturated colors for interactive objects and the player.

## Backend

pygame-ce 2.5.8 is the selected development backend for the window. The
[release files](https://pypi.org/project/pygame-ce/2.5.8/#files) provide CPython 3.10–3.15 wheels for Linux x86-64
and Windows x86-64, covering the project's Python floor and its current test matrix. The window draws the
shared map snapshot and sends translated key presses through `Game.handle_input`.

Smoke-tested on Linux with X11 and on native Windows on u2, both with Python 3.14.4. Both windows opened and
resized from 926×570 to 710×450. Checks exercised arrows, keypad, Tab, Shift+Tab, Enter, Ctrl+B, and Escape.
The optional unit tests also check sprite transparency, dimming, integer scaling, and render purity.

## Replace tiles

Put your PNGs beside a `tileset.json` in your own folder and pass the manifest at launch.

```sh
python -m tools.graphics_pilot --tileset /path/to/my-tiles/tileset.json
```

```json
{
  "version": 1,
  "sizes": {
    "40": {
      "player": "hero.png",
      "dungeon.floor": {"image": "dungeon.png", "cell": [0, 0]},
      "monster.giant_rat": "rat.png",
      "item": "generic-item.png"
    }
  }
}
```

The size key gives the tile width and height in pixels. A standalone PNG uses those dimensions.
An atlas cell uses zero-based column and row coordinates in the declared size. Paths are relative to the
manifest. Use alpha transparency for sprites drawn over terrain. The [pilot manifest](tileset.json) has
more examples, and the main README documents the current format.

Use the semantic IDs from the shared map view, such as `dungeon.door.closed`, `item.potion`, and `player`.
An individual monster key uses `monster.` followed by its lowercased name with underscores between words.
The `monster` and `item` keys supply category fallbacks. At each size the pilot checks the replacement pack
first, then the built-in artwork and finally the existing glyph. Missing images, wrong-size standalone
images, and out-of-bounds atlas cells take the same fallback path. Supply entries under both `40` and `24` if
you want your art in both default and compact play. Additional sizes with a usable tile appear in the F2 cycle.

## First-release art plan

Review these batches in order against the 40 px style reference in Chunk 43.

1. Dungeon terrain and navigation include the wall, floor, closed door, open door, locked door, and both stairs.
   Use the base wall art for any theme lacking a dedicated variant.
2. Actors include the player, townsfolk, humanoid, undead, beast, and a generic monster. Give Giant Rat, Skeleton,
   and the crypt's final boss individual art. Unknown monsters use the family or generic art where available.
3. Floor items include the potion, scroll, book, food, gold, ammo, weapon, armour, jewellery, and artifact.
   Features include the found trap, altar, fountain, spent fountain, forge, herb bush, and spent herb bush.
4. Town tiles include the wall, indoor floor, outdoor floor, gate, dungeon entrance, shopkeeper, quest board,
   bank, and counter. Valley tiles include grass, road, bridge, town, dungeon, hill, marsh, forest, tree, water,
   sand, and mountain. Reuse door, bridge, tree, and water art across map contexts where it reads clearly.

Use the existing glyph for categories without dedicated art, and use drawn overlays for targeting.

## Generation record

All seven tiles were generated on the existing u2 ComfyUI service with the `local-llm` pixel-sprite workflow
at `29a3308`. The workflow uses Z-Image-Turbo and tarn59's pixel style LoRA (Apache-2.0) and BiRefNet (MIT) for
sprite cutouts. It generated 1024×1024 images with eight sampling steps. The five cutouts passed through
proper-pixel-art 2.0.0 (MIT) before resizing.

All four atlases use the same art and the column order below. The prompts all begin
with the workflow trigger, “Pixel art style.”

| Column | Tile | Seed | Prompt |
| --- | --- | --- | --- |
| 1 | Slate floor | 4101 | An edge-to-edge seamless square game texture of dark charcoal slate flagstones for a medieval dungeon, directly overhead, low contrast, the entire frame is flat floor, tiny muted cracks, few flat colors, edges tile seamlessly. No border, no lighting gradient, no perspective, no objects. |
| 2 | Stone wall | 4102 | An edge-to-edge square seamless top-down dungeon wall texture, chunky cool blue-gray stone blocks, flat stone masonry graphic, balanced dark outlines, cooler and visibly lighter than black dungeon floor, no objects, no border, simple few colors suited to a 24-pixel video game tile. |
| 3 | Closed door | 4103 | Single closed medieval dungeon door sprite, head-on at a slightly high angle, warm burnt orange oak planks, thick charcoal iron frame and tiny gold latch, big simple shapes for a 24 pixel game tile. Isolated centered full object on pure white, no floor, no shadow, no text. |
| 4 | Player | 4104 | Single tiny game sprite, three-quarter overhead view of a brave human adventurer in a teal hooded cloak with a bright cream face and small iron sword, short compact silhouette, strong dark outline, big simple pixel shapes, readable at 24 pixels. Entire body including boots, isolated centered on pure white, no floor, no shadow, no text. |
| 5 | Giant Rat | 4105 | Single tiny game sprite, three-quarter overhead view of a giant copper-brown rat crawling left, long pink tail curled close to its body, pale tan ears and snout, strong charcoal outline, squat broad silhouette, few colors, readable at 24 pixels. Entire creature isolated centered on pure white, no floor, no shadow, no text. |
| 6 | Skeleton | 4106 | Single tiny game sprite, three-quarter overhead view of a menacing upright ivory skeleton with dark eye sockets and a small rusty shield, strong dark outline, compact skull and body, big simple pixel shapes readable at 24 pixels. Entire creature including feet, centered isolated on pure white, no floor, no shadow, no text. |
| 7 | Potion | 4107 | Single tiny item sprite of a bright magenta potion in a round purple glass bottle with a short neck and yellow cork, three-quarter overhead view, bright ivory glint, strong charcoal outline, compact bold shapes readable at 16 pixels. Entire bottle centered isolated on pure white, no floor, no shadow, no text. |

Pillow 12.1.1 post-processing used the center 360×360 crop of each terrain source, box-filtered to each tile
size. The result was converted to eight grayscale levels, opposite edges averaged, then mapped to a floor
range of `#1b2028` to `#414752` or a wall range of `#293b4a` to `#65879b`. Each cutout was cropped to its
alpha bounds, box-filtered to fit within the tile, quantized to 18 colors with binary alpha, and placed
bottom-center with a one-pixel margin. The rat uses three fewer pixels of height and the potion uses just over
half the tile width.

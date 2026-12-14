# Data packs

A data pack adds or replaces monsters, items, materials, spells and dungeon spawn tables without
touching PRogue's own files. The terminal and the graphical window use the same packs.

## Installing and enabling

1. Run `progue --data-dir` to find your per-user folder.
2. Copy the pack's folder into `mods/` inside it, for example `~/.config/progue/mods/ashen-wilds/`.
3. On the main menu, choose **6) Mods**. Press a pack's letter to enable or disable it. Press
   Shift and the letter to load it one place earlier. Changes are saved to `mods.json` at once.

`progue --mods` prints the installed packs, the enabled load order and the merge report without
starting the game. The main menu also lists any pack problems under the menu.

The repository includes an example pack in `examples/packs/ashen-wilds/`.

## Which definition a run uses

The base game loads first. Then each enabled pack loads in the order shown on the Mods screen.

- A record whose ID matches an earlier record replaces it whole and keeps its place in the list.
  The ID is `name` for monsters, items and materials, `id` for spells, and the theme ID for
  dungeon themes. Item names share one namespace across all `items/` files, and an override
  must stay the same kind of item: consumable, equipment or artifact.
- A record with a new ID is added after the existing ones.
- When two packs define the same ID, the later pack in load order wins. The report lists it as a
  `conflict` and names both packs and the winning file and record.
- Each replacement of a base record is listed as an `override`, with the pack, file and record
  number of the new definition and of the one it replaced.
- A pack with an error, such as a broken file, an unknown reference or a repeated ID inside one
  pack, is left out of the run as a whole. The report names its pack, file and record. The
  other packs still load.

References are checked after every pack is merged. A monster's `items`, `guaranteed_loot`
and `spells` must exist, as must a spellbook's `spell`, an artifact's `base_item`,
`material_type` and `affixes`, an equipment `skill` and `affixes`, and every theme that a band
or special level names. Each potion and scroll kind needs its own unidentified appearance,
which allows 30 potions and 20 scrolls.

## Pack layout

```
my-pack/
├── pack.json
├── monsters/*.json            # lists of monster records, as in data/monsters/
├── items/consumables.json     # consumables (potions, scrolls, spellbooks, food, herbs)
├── items/artifacts.json       # artifacts
├── items/<any other>.json     # equipment and ammunition, as in data/items/
├── materials/materials.json
├── spells.json
└── dungeon_themes.json        # spawn tables
```

Records use the same fields as the base files; see "Adding Content" in the README.
`items/appearances.json`, `items/affixes.json` and other files are not read from packs, and
the report warns about them.

`pack.json` (format 1):

```json
{
  "format": 1,
  "id": "example.ashen-wilds",
  "version": "1.0.0",
  "name": "Ashen Wilds",
  "description": "Optional text."
}
```

`id` is lower-case letters, digits, `.`, `_` and `-`, and must never change. `version` is
`MAJOR.MINOR.PATCH`.

`dungeon_themes.json` in a pack may hold:

- `themes`: themes to add or replace, by ID;
- `special_levels`: entries to add or replace, by `theme`;
- `bands`: a full replacement for the depth bands. A later pack that also sets `bands` wins,
  and the report lists a conflict.

Monsters spawn by `challenge_rating` within the depth's range, weighted by the theme's
`archetypes`. Changing a monster's rating moves it to other depths.

## Saves

A save records the run's packs in load order, with their versions. Loading it switches to that
setup for the run, whatever the Mods screen enables. New runs use the Mods screen's setup.

- A save needs each of its packs installed with the same major version and a version no older
  than the one it was made with. Otherwise the load is refused, the message names the missing
  pack and version, and the save is kept unchanged until the pack is restored.
- Saves from before version 2.22, and saves made with no packs enabled, are base-game runs.
- The load menu shows a save's packs after its description.

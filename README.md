# PRogue

## Overview

PRogue is a traditional roguelike game written in Python. It opens in a graphical window with map tiles (pygame-ce) and also plays in a terminal through `curses`, with the same keyboard controls, menus and saves. The game features procedurally generated dungeons, turn-based combat, a deep equipment and materials system, and multi-level dungeon crawling. It is under active development.

---

## Getting Started

Use Python 3.10 or newer. To run directly from a checkout, install `pygame-ce` for the window, and on **Windows**
also `windows-curses` (the standard Python distribution includes `curses` on **macOS** and **Linux**):

```bash
pip install pygame-ce
pip install windows-curses   # Windows only
```

Launch the game. It opens the window; add `--terminal` to play in the terminal instead:

```bash
python pRoguelike.py
```

Or use the launcher in the repo root, which finds a Python 3.10+ with `curses` and passes any options on, such as `--terminal` (`PYTHON=python3.13 ./progue.sh` picks the interpreter; it can be symlinked onto your `PATH`). On Windows, run `progue.cmd`:

```bash
./progue.sh
```

Or install it as a command (Python 3.10+; this installs `pygame-ce`, and on Windows `windows-curses`, which supports Python up to 3.14 so far, so use 3.14 there) and run `progue`:

```bash
pip install .
progue              # the window
progue --terminal   # the terminal
```

If the window can't open, PRogue plays in the terminal and says why under the main menu. That happens over SSH or on
a Linux session with no X11 or Wayland display, or when `pygame-ce` is missing.

Your files live in one per-user folder, whichever folder you start the game from: `~/.config/progue/` on Linux (or `$XDG_CONFIG_HOME/progue`), `~/Library/Application Support/PRogue` on macOS, `%APPDATA%\PRogue` on Windows. It holds `saves/`, `morgues/`, `scores.json`, `options.json`, and any data packs (`mods/`, `mods.json`); `progue --data-dir` prints where it is. Older versions kept saves, morgues and scores in the folder the game was started from: starting the game from that folder moves them in (a file of the same name already in the per-user folder is never overwritten and the old one stays where it was; old high scores are merged in and the old table renamed `scores.json.imported`).

To uninstall, run `progue --uninstall` (or `python pRoguelike.py --uninstall` in a checkout). It lists what is in the per-user folder, asks once, deletes the folder and then runs `pip uninstall progue` for you. A plain `pip uninstall progue` leaves your saves and scores behind.

For `--terminal`, use a terminal that supports `curses`. An 80-column by 29-row terminal fits the full dungeon and HUD.
The map centers where it fits and scrolls to follow you where it extends past the available space. You can resize
while playing. Below 40×10 the game displays "Terminal too small" and waits for a larger window.

### Mods (data packs)

Data packs add or replace monsters, items, materials, spells and dungeon spawn tables from outside the game's files.
Copy a pack folder into `mods/` in your per-user folder, then enable it and set the load order on the main menu's
**6) Mods** screen. Press a pack's letter to enable or disable it, or Shift and the letter to load it earlier.
`progue --mods` prints the installed packs, the load order, and which records each pack overrides or conflicts on.
Later packs win, and a pack with errors is left out and named. Saves remember their packs: loading one uses the packs it
was made with, and a missing pack is named while the save is kept.

A pack can also run Python scripts that add new item and spell effects through a versioned gameplay API, and keep
its own state in the save. Scripts run with your permissions, so install script packs only from people you trust (a
save loads the packs it was made with). The Mods screen and `progue --mods` mark them ("runs scripts"). A script error
is shown in the message log with the pack that caused it, and the game carries on. See [docs/modding.md](docs/modding.md) and the example packs in
`examples/packs/` (`ashen-wilds` changes data; `ember-rites` adds scripted effects).

### Graphical window

The window is the default. `--graphics` still works and does the same thing. The old `progue[graphics]` extra installs
nothing extra now.

```bash
progue
progue --tile-size 24
progue --world-size huge
progue --world-size 200x120
```

`--world-size` (also with `--terminal`) sets the size the World step of a new run starts from, without changing the
remembered one.

From the checkout you can pass the same options to `./progue.sh`, `progue.cmd` or `python pRoguelike.py`.
The window starts with 40 px tiles. **F2** switches between the 40 px and compact 24 px tiles (and any other size
a replacement tileset adds) and **F3** toggles 2× zoom.
Resize the window to change how much of the map you can see. Closing the window during a run brings up the
quit confirmation. You can save with **Esc**, then **s**, and continue the same run in the terminal or window.

The bundled tileset draws the overworld, towns and dungeons in one style: chunky pixels and one palette of 32
colours, in the manner of a late-1980s 16-bit home computer RPG. Each dungeon theme has its own walls. It covers
dungeon terrain and features, the towns and their services, the overworld, the
player and townsfolk, a hanging sign for each kind of shop, monster families (with their own art for Giant Rats,
Kobolds, Wolves, Skeletons and the Hollow King) and floor item categories. Anything without art, such as herbs, keeps its map glyph. The
[tileset notes](tiles/default/README.md) list the fallbacks and where the art came from.

#### Replacement tiles

Pass `--tileset /path/to/tileset.json` to use your own tiles in the window. Put your PNGs beside the manifest:

```json
{
  "version": 1,
  "sizes": {
    "40": {
      "player": "hero.png",
      "dungeon.floor": {"image": "dungeon.png", "cell": [0, 0]},
      "monster.giant_rat": "rat.png",
      "monster.family.undead": "undead.png"
    }
  },
  "underlays": {"dungeon": "dungeon.floor"}
}
```

A size key gives the tile width and height in pixels. A standalone PNG has exactly that size; an atlas cell
gives zero-based column and row coordinates. Paths are relative to the manifest. Tile IDs are the names the
[bundled manifest](tiles/default/tileset.json) uses, such as `dungeon.door.locked`, `town.bank`, `world.forest`
or `item.scroll`. A tile without art falls back step by step: an ID drops its last dotted part
(`dungeon.wall.caves`, then `dungeon.wall`), and a monster tries `monster.<name>` (lowercase, underscores
between words), then `monster.family.<archetype>` (`animal`, `humanoid`, `undead`, `abomination`,
`construct`), then `monster`. A skill trainer is `npc.trainer.<id>` (the `id` in `trainers.json`), then
`npc.trainer`, then the townsfolk's `npc`. Each key is looked up in your tileset first and then the bundled one, and the
map glyph is the last resort, also when an image is missing or the wrong size. `underlays` names the tile
drawn beneath a terrain sprite's transparent pixels, looked up the same way (here every dungeon sprite gets the
floor). Supply both `40` and `24` entries if you play at both sizes.

The overworld has connected tiles; every one is optional, because an ID without art uses the shorter one:

| Tile IDs | Shows |
| --- | --- |
| `world.<terrain>.v1`, `.v2` | Now and then, another look for open terrain (`grass`, `forest`, `water`, ...) |
| `world.road.<sides>`, `world.river.<sides>` | A road or river joined on those sides, any of `nesw` in that order (`ns`, `esw`) |
| `world.bridge.ew`, `world.bridge.ns` | A bridge walked east-west or north-south |
| `world.shore.n` (`e`, `s`, `w`) and `world.shore.ne` (`se`, `sw`, `nw`) | See-through edges drawn on water with land on that side, or only on that diagonal; used only on water from the same tileset |
| `world.town.home`, `world.dungeon.primary`, `world.dungeon.<theme>` | Millhaven, the Crypt and themed dungeons |
| `player.world`, `world.monster.<name>`, `world.monster.family.<archetype>`, `world.monster` | Figures on the overworld, before the usual ones |

See-through roads, rivers, bridges, sites, trees, mountains and peaks lie on the open terrain around them, and a
bridge on its river; `underlays` applies when that terrain has no art. The full list is in `classes/world_tiles.py`.

In the terminal the overworld's terrain is punctuation, told apart by colour: `~` for water, rivers and marsh, `%` for
trees and forests, `^` for hills and peaks, `#` for mountains, and `.`, `'`, `"` and `_` for open ground. Look (`x`) names it.

### Running the tests

The test suite requires `pytest`:

```bash
pip install pytest
pytest
```

`pytest.ini` configures `testpaths = tests`, so running `pytest` from the repo root is sufficient. To see verbose output or run a single file:

```bash
pytest -v
pytest tests/test_combat_system.py
```

The window tests need `pygame-ce` (installed with the game). They use SDL's dummy video driver and need no desktop.

### Balance check

`python tools/simulate.py check` (about 15 seconds on 12 cores) drops a bot character, levelled and geared the way full bot runs arrive, onto depths 1, 5, 9, 14 and 19 for every class on 4 fixed seeds (100 slices) and lets it play two levels. The runs are reproducible, so it compares each slice with `tools/balance_baseline.json` on the same seed and fails (exit 1) only when the slices that now die or now survive lean one way more than a neutral change would make them. Run it after changing combat, monsters, items, spawns or balance data; when the change is meant to move balance, rerun with `--update-baseline` and commit the new baseline with it. `python tools/simulate.py slices` prints the same death table for any classes, depths and seeds; `runs` still plays whole games for a final look before a release. `python tools/simulate.py pace` (one to three minutes) shows how far each class's skills get over a full run, put together from short recorded floors. A pass means no large shift, not no change: reverting two balance fixes together (caves sight and unique depth) scored z 3.9 against a bar of 3, so one small tweak can pass; compare such a change with `slices` on the depths it touches.

---

## Controls

Keys are set in `data/keybindings.json`; edit that file to rebind any action (single characters or named keys such as `KEY_UP` or `CTRL_W`). The defaults:

| Key | Action |
|-----|--------|
| `h` `j` `k` `l` / arrow keys / numpad `4` `2` `8` `6` | Move west, south, north, east (moving into a monster attacks it) |
| `y` `u` `b` `n` / numpad `7` `9` `1` `3` / Home, PgUp, End, PgDn | Move diagonally (north-west, north-east, south-west, south-east) |
| `5` / numpad centre | Wait one turn |
| `,` | Pick up the item you are standing on; with nothing to pick up, use the altar, fountain, forge or herb bush you stand on |
| `>` / `<` | Go down / up a dungeon staircase. `<` on depth 1 returns you to the overworld |
| Walk onto `M` / `O` | Enter a town / dungeon from the overworld |
| Walk through a town gate (`<`) | Return to the overworld |
| `J` | Fast travel. In town, Tab switches between local services and discovered overworld destinations |
| `o` then a direction | Open a door (walking into a closed door also opens it; a locked door is picked or bashed, see Skills) |
| walk into `$` | Trade with a shopkeeper (opens the shop screen) |
| walk into a townsperson (`t`, `p`) | Hear a rumour; walk into them again at once to trade places |
| walk into `%` / `_` | Open the quest board / the shared Valley Bank |
| walk into a trainer (in a town) | Take lessons from a skill trainer for gold |
| `c` then a direction | Close a door |
| `z` | Auto-explore the level |
| `Ctrl+B` | The borg: the computer plays your character until you press a key (see below) |
| `w` then `<` or `>` | Walk to the up or down staircase (once you have seen it) |
| `r` | Rest until healed |
| `x` | Look: move a cursor to inspect any tile |
| `I` | Examine: pick an item in your pack to read what you know about it (in the inventory, `I` then a letter) |
| `Ctrl+P` / `M` | Message log (scroll back through past messages) |
| `f` | Fire your missile weapon (needs matching ammo in your pack) |
| `t` | Throw an item from your pack |
| `Z` | Cast a spell (opens your spell list) |
| `s` | Search for hidden traps around you (takes a turn) |
| `D` | Disarm a trap you have found next to you (asks for a direction if there are several) |
| `S` | Skills: values, titles, effects and skill points; press a skill's letter to spend points on it, `*` to choose a perk or mastery |
| `a` | Abilities: use an active perk or mastery ability (a letter; aim it if it needs a target), and read what your others do |
| `i` | Inventory: press an item's letter to equip or use it |
| `d` | Drop an item (rebindable like every key) |
| `@` | Character sheet: attributes, skills, combat, effects and deeds. `+`/`-`, Page Up/Down, the arrows or Tab turn the page |
| `Ctrl+W` | Character sheet, open at the combat page |
| `=` | Options: a) auto-pickup gold, b) auto-pickup ammo, c) tutorial hints, d) the `-- more --` prompt, e) walking speed (pause between steps when travelling or auto-exploring, default 5 ms), f) borg speed (pause between borg moves, default 40 ms), g) regenerate levels on entry (default off). Speed settings accept 0–1000 ms. Enter sets the value and Esc cancels. Options are saved in your per-user `options.json` |
| `?` | In-game help (built from `data/keybindings.json`, so it shows your own keys) |
| `Esc` | Save/load menu |
| `Q` | Quit (asks for confirmation) |
| `!` | Debug menu (create items, level up, map the level, jump to the final depth) |

**Holding a movement key** keeps you walking (or attacking) one step per key repeat, in the terminal and in the window. It stops when a new monster comes into view, you get hurt, you change level, you find a trap, or a prompt or screen opens; press the key again to carry on.

**Inventory (`i`), examine (`I`), and drop (`d`).** The pack opens grouped by category, with items alphabetized within each group. Press Tab or Shift+Tab to cycle through the categories you carry, and `0` to show everything. Press `S` to cycle between category, name across all categories, and largest stack first. Names use the appearances you currently know. Your filter and sort carry across these screens for the current play session. Press the displayed letter to use, equip, examine, or drop an item. Use `+`/`.`/PgDn and `-`/`,`/PgUp to change pages, or Esc to close the screen.

**Look (`x`).** A highlighted cursor appears on your own tile. Move it with the movement keys; `Tab` (and `Shift+Tab`) jumps between the monsters you can see, nearest first. The three message lines describe what is under the cursor: the terrain, items you have seen there and, on a visible tile, the monster with whether it is asleep, wandering or hunting you (beyond your Perception's range a sleeping and a wandering monster both read "too far to tell if it sleeps") and a rough health description (unhurt, lightly wounded, wounded, badly wounded, almost dead). A line of `*` shows the straight path from you to the cursor, stopping before the first wall, closed door, tree or shopkeeper. `Enter` (or `x` again) copies the description into the message log; `Esc` closes the cursor. Looking takes no game time.

**Fire (`f`) and throw (`t`).** Both open the look cursor on the nearest visible monster (with none in sight, `f` just says "No target in sight."); `Tab` picks another, `Enter` shoots. Bows shoot arrows, crossbows bolts and slings stones (found in stacks on the floor); the ammo in your pack that fits your equipped missile weapon is your quiver. Each weapon has a range (slings 6, short bows 9, crossbows 10, long bows 12) and the hit chance drops the farther the target is. The missile stops at the first monster or wall on its line, or flies on past the aimed tile to its full range. Ammo that hits breaks 35% of the time (10% on a miss); otherwise it lands where it stopped (joining any pile of the same ammo there) and can be picked up again with `,`. Dropping ammo drops the whole stack. `t` lets you pick any pack item to throw (range 7, less for heavy things): weapons hit for their own damage, and potions shatter and work on the monster they hit (a healing potion heals it). Shooting and throwing make noise and take a turn.

**Shops (walk into a `$`).** The shop screen lists what the keeper sells with prices; press an item's letter to buy one (ammo comes in bundles of 10). `Tab` switches to selling: your pack is listed with what the keeper offers, and a letter sells one item (a whole stack of ammo). `+`/`-` or PgDn/PgUp page through long lists, `Esc` leaves. At the temple the letters pay for a service. Trading takes no game time.

**Message log (`Ctrl+P` or `M`).** Shows up to the last 500 messages, newest at the bottom. Up/Down (or `k`/`j`) scroll a line, PgUp/PgDn (or `-`/`+`/Space) a page, Home/End (or `g`/`G`) jump to the oldest or newest; `Esc`, `q` or `Enter` close it. The same message repeated in a row is shown once with a count, for example `You feel a bit better. (+1 HP) (x3)`. The log is saved with the game.

**More prompt.** When a turn produces more messages than the three message lines hold, they are shown in pages marked `-- more --`: Space or Enter shows the next page, `Esc` skips the rest, and any other key skips the rest and is used as your next command. Turn it off in the options (`=`).

**Confirmations.** The game asks y/n (any other key cancels) before you drink from a fountain you have not used on this level, go down the stairs while Weak, Fainting or Starving, or cast a harmful ball spell whose blast would reach you.

**Auto-pickup.** Walking onto ammo or gold picks it up (both on by default; `=` to change). Every dungeon level has one to three piles of gold (`$`) lying on the floor, worth 5-15 gold per level of depth each (`floor_gold` in `data/game.json`); with gold auto-pickup off, `,` picks a pile up. Gold from kills and quests still goes straight to your purse.

**Monster health colours.** A monster's letter is green at 75% health or more, yellow at 50% or more, red below that and bold red under 25%; the look and targeting lines use the same colour.

**Tutorial hints.** On a first run, one-line tips appear once each as you meet new things (your first monster, low health, hunger, items underfoot and unknown ones, skill points, stairs, the town). Turn them off in the options.

---

## Game Mechanics

### Character Creation

Before entering the dungeon, you create a character through a series of pre-game menus:

1. **Name and gender** — free-text input.
2. **Race** — choose from six races, each with unique stat bonuses and penalties (see Races section).
3. **Class** — choose from five classes (see Classes below); a class sets your starting kit, skills, skill aptitudes, spells, a small stat bonus and some gold.
4. **Background** — what you were before: some skill points on top of the class's, an item and someone in town who knows you (see Backgrounds and Traits).
5. **Stat generation** — choose between:
   - **Random roll** — each of the eight stats is rolled 1–20, then race and class bonuses are applied. You can reroll as many times as you want.
   - **Point buy** — start with all stats at 10 and 20 points to distribute (max 20 per stat). Race and class bonuses are applied after you accept.
6. **Free skill pick** — besides the class skills, pick one more skill (a letter toggles one, Enter accepts) at 100, from the skills your class does not start with. The quick-start character gets a random race, class, background and free pick, and no traits.
7. **Traits** — up to two, or none; each has a benefit and a drawback.
8. **World** — the last step of every new run, Quick Start included. Enter accepts the world you chose last time (at first a medium, temperate one), and a number changes a setting:
   - **Size** — small (140×40), medium (192×128), large (320×224), huge (512×384), or a custom size from 64×32 to 512×512. Larger worlds have more towns. Every preset has five dungeons.
   - **Sea level, temperature, rainfall and ruggedness** — five levels each.
   - **Seed** — a number or any text; blank means a random one, and it is not remembered for the next run. The same seed gives the same world only with the same size and climate. In persistent dungeons, the seed also fixes the layout at each depth, so you can share a run or reproduce a bug. With level regeneration enabled, layouts are drawn from the run's random sequence as you play. The seed is shown on the character sheet (`@`), the end screen and in the morgue file.

Every character also starts with two Food Rations. Starting gear and consumables are identified. Starting equipment has a +0 numeric bonus and carries no curse. The Cleric's Holy Mace deals 1 extra magic damage per hit before resistance.

### Backgrounds and Traits

| Background | Skills | Item | Contact in town and their gift |
|------------|--------|------|--------------------------------|
| Farmhand | Survival +120, Blunt Weapons +80 | 3 Food Rations | Widow Marsh: a Health Potion |
| Deserter | Shields +100, Polearms +100 | Crude Short Spear | Captain Hale of the watch: 80 gold |
| Scribe | Item Lore +200 | 2 Identify scrolls | Brother Anselm: Detect Magic, Identify |
| Smuggler | Stealth +100, Bartering +100 | Crude Hooded Cloak | Pell the tinker: 80 gold |
| Temple Orphan | First Aid +120, Restoration +80 | Cure Light Wounds | Brother Anselm: Remove Curse, Health Potion |
| Miner | Perception +100, Axes +100 | 2 Light scrolls | Old Tom the gatekeeper: Strength Elixir |
| Hedge Witch | Conjuration +100, Survival +100 | 2 Kingsfoil, Mageleaf | Widow Marsh: Antidote, Mana Potion |
| Minstrel | Bartering +120, Perception +80 | Crude Noble Cloak, Wine | Little Wren: Speed Potion |

The contact is one of the townsfolk and walks about in every town. Walk into them to talk: the first time, they give you something. The character sheet names them until then.

| Trait | Benefit | Drawback |
|-------|---------|----------|
| Night Eyes | See 2 tiles farther in corridors and dark rooms | -4 Appearance (worse prices), 25% more fire damage |
| Glass Jaw | +2 defense | 20% more physical damage |
| Iron Stomach | Half damage from poison | Food fills you 30% less |
| Haunted | Sense creatures 4 tiles away, out of sight | 30% louder footsteps |
| Quick Study | 25% more skill practice | 10% less XP from kills |
| Bad Luck | 5 more skill points a level | -1 to hit, in melee and with missiles, and -1 defense |

The character sheet (`@`) shows every number the game uses for you, with what each bonus comes from.

### Classes

Classes live in `data/classes.json`. An aptitude is that skill's cost multiplier for the class (lower learns faster, see Skills); class spells are added to any your race knows.

| Class | Kit | Skills | Aptitudes | Spells | Bonus, gold |
|-------|-----|--------|-----------|--------|-------------|
| Warrior | Crude Arming Sword, Ring Mail, Buckler and Helm; 2 Health Potions | Swords 200, Shields 100, Axes 100, Heavy Armour 100 | Swords, Axes, Shields, Heavy Armour 0.7; Blunt Weapons, Polearms 0.8; Meditation 1.5, magic schools 1.6 | — | +1 Str, +1 Con; 60 gold |
| Ranger | Crude Hunting Bow and 40 Arrows, Short Sword, Padded Armor, Hooded Cloak; 2 Health Potions | Archery 200, Thrown Weapons 100, Stealth 100, Tracking 100 | Archery 0.6, Thrown Weapons, First Aid 0.7, Tracking, Survival 0.6, Stealth, Light Armour 0.8; magic schools 1.4 | — | +1 Dex, +1 Per; 55 gold |
| Mage | Crude Dagger, Robe and Hood; 3 Minor Mana Potions, 1 Health Potion | Evocation 200, Conjuration 100, Meditation 100 | magic schools, Meditation 0.6; Item Lore 0.7; Swords, Axes, Blunt Weapons, Polearms, Shields, Dual Wielding, Heavy Armour, Unarmed 1.5 | Magic Missile, Blink, Mage Armour | +2 Int, +1 Wil; 50 gold |
| Rogue | Two Crude Daggers (one in the off hand), Quilted Chestpiece, Hooded Cloak; Antidote, Health Potion | Stealth 200, Backstab 200, Lockpicking 200, Daggers 100, Dual Wielding 100, Dodging 100 | Stealth, Backstab, Lockpicking, Daggers 0.6; Dodging 0.7; Dual Wielding, Thrown Weapons, Light Armour, Perception, Bartering 0.8; magic schools 1.3, Shields, Heavy Armour 1.4 | — | +2 Dex; 80 gold |
| Cleric | Crude Holy Mace, Ring Mail, Round Shield; 2 Cure Light Wounds scrolls, 1 Minor Mana Potion | Restoration 200, Blunt Weapons 100, Shields 100 | Restoration 0.6, First Aid 0.6, Blunt Weapons 0.7, Shields, Heavy Armour, Meditation 0.8; Swords, Axes, Daggers 1.3, Evocation 1.4 | Minor Healing | +2 Wil; 60 gold |

### Character Stats

Every entity in the game (players and monsters) has eight primary stats:

| Stat | Effect |
|------|--------|
| **Strength** | Each point adds 0.5 to damage output |
| **Dexterity** | Each point adds 0.3 to defense |
| **Constitution** | Each point adds 0.2 to defense; starting max HP = 50 + constitution × 5; natural healing comes one turn sooner per 4 points over 10 (at most 3 turns sooner) |
| **Intelligence** | Max mana (5 + Int + 2 per level past the first), spell power, and the chance to learn a spell from a book. Picking up a potion or scroll you have not identified, you may sense what kind of magic it holds ("You sense that the murky potion holds healing."): 8% per point above 10, at most 90%, rolled once per kind per game |
| **Willpower** | Mana regeneration (0.02 + 0.005 × Wil per turn, three times that while resting), and a chance to resist stat drain from monster attacks and altar curses: 4% per point above 10, at most 60% |
| **Charisma** | Shop prices: each point above 10 takes 3% off what you pay and adds to what you are paid (at most 30% either way) |
| **Appearance** | Shopkeepers favour good looks: each point above 10 takes 1% off shop prices and adds to what you are paid (at most 5% either way), on top of Charisma |
| **Perception** | Sight outside lit rooms (3 tiles at 10, one more per 4 points, 2 to 5; from a room you see one tile less down a corridor), finding traps, and telling whether a monster is asleep: you can tell it is asleep within 6 tiles at Perception 10, one more per 2 points (at least 2); farther off, look says "too far to tell if it sleeps" for a sleeping or wandering monster, and a sleeper is not highlighted |

The status bar at the bottom of the screen shows your current HP, the damage your melee hits do before armor, total defense, character level, XP, mana and location, plus your hunger state (Satiated, Hungry, Weak, Fainting, Starving; nothing when Normal) and every status effect on you ("Poisoned", "Stunned", "Str +3"). What doesn't fit goes on the line below the second one.

### Combat

Combat is turn-based and uses a probabilistic hit system:

1. **Hit chance** — the game computes an attack score (your total damage + weapon accuracy bonus + your weapon skill; a bow or other missile weapon does not count in melee, so without a melee weapon you fight bare-handed for 1–3 base damage (plus your Unarmed skill), and shooting or throwing does not count your melee weapon's bonus; shooting adds the missile weapon's) and a defense score (target's total defense). The difference is fed into a logistic function to produce a hit probability, so a well-matched fight has roughly a 50% hit rate and a large advantage skews it sharply.
2. **Damage roll** — if the attack hits, raw damage is rolled from the weapon's min/max range, then strength and level bonuses are added, plus a ±2 random variance. Armor Class (AC) from equipped pieces is subtracted last; the minimum dealt is 1.
3. **Defeat** — a defeated enemy drops XP, gold (added instantly), and may drop loot items on the ground (5% chance per loot entry, or a 5% chance of a random item if the monster has no predefined loot).

Monsters act on an energy system: each turn you take, every monster gains energy equal to its speed and acts once per 100 energy, so fast monsters can act more than once per turn. Monsters attack automatically when adjacent to you.

### Leveling Up

Defeating a monster awards its base XP multiplied by its level and divided by your level. Fractional XP carries into the next kill. It takes 460 XP to reach level 2, and each subsequent level costs 500 more than the previous one.

- The level-up screen opens when you gain a level. Press the letters for two different stats to raise each by 1.
- You gain 6 maximum HP plus 1 for every 3 points of Constitution. You recover that many HP and carry any remaining damage forward.
- You gain 1 speed on every fourth character level and 20 skill points every level. Spend skill points on the skill screen (`S`).

Every 10 turns the player passively regenerates 1 HP (sooner with First Aid and high Constitution, never more often than every 4 turns). Resting (`r`) repeats turns until you are fully healed; it stops if a monster comes into view or you press a key. Health and mana come back three times as fast while you rest (`rest_regen_multiplier` in `data/game.json`). Armour and jewelry found from depth 3 can carry Mending or Renewal (health each turn) and Clarity or the Wellspring (mana each turn).

### Skills

Every skill (`data/skills.json`) has a value from 0 to 1000, and any character can learn any of them. A skill rises a point at a time by practice, and a point takes 0.4 × (value ÷ 100, rounded down, + 1) × the skill's cost multiplier (most are 1.0; daggers and First Aid 0.8, Dual Wielding and the magic schools 1.2; your class's aptitudes replace these). So the first 100 points take 40 well-matched uses at multiplier 1.0, the next 100 take 80, and so on. A message tells you at every 10 points and at each new title: Novice (0), Apprentice (200), Journeyman (400), Adept (600), Expert (800), Master (900) and Grandmaster (1000).

**You learn from challenges.** Everything you attempt has a difficulty on the same scale of 0 to 1000: 100 + 30 per level for a monster (twice its challenge rating), 100 + 30 per dungeon level for a lock, a trap or a wound, and for a spell halfway between 100 + 80 per spell level and what you cast it at (for healing, the depth).

- You learn most from things between your own value and 100 above it. Something easier teaches less, and nothing at all once it is 120 below your value. Something hopelessly hard (400 above) still teaches 15%.
- Failing teaches half as much as succeeding.
- The same monster, lock or trap teaches 7% less each time you practise on it. Summoned monsters (from traps and fountains) teach nothing.
- A spell needs a purpose: healing a wound, hitting a monster, or a ward or blink with a monster in sight that has noticed you.

Monsters near the bottom of the Crypt (difficulty about 700) carry a skill to about 800. The rest of the way to 1000 takes skill points, saved for that one skill.

Each level gained also gives 20 skill points. Buying 10 points of a skill costs ⌈(value ÷ 100, rounded down, + 1) × cost multiplier × 2⌉ of them. The skill screen (`S`; `+` and `-` turn the page) shows each skill's value, title, a bar toward the next title, the price of 10 more points, and what the skill does for you now. 

**Trainers and skill books.** Every town has two or more trainers (`M`), each teaching two or three skills; between them the towns of a world teach every skill, and which town has whom depends on the run's seed. Walk into a trainer and press a skill's letter to pay for a lesson: 20 points, up to a value of 400. A point costs 2.5 + 1.75 × (value ÷ 100, rounded down, + 1)² gold times the skill's cost multiplier for your class, adjusted like shop prices by Charisma, Appearance and Bartering. At multiplier 1 the first 100 points cost 425 gold, and 300 to 400 costs 3,050. A lesson takes no time.

Skill books (*Treatise on Swords* and so on, one for each skill) lie on some dungeon levels from depth 4, and the Bookseller has one now and then. Reading one (`i`, then its letter) raises its skill by 50, trainers' limit or not, if you have 200 to 800 in it. Outside that range the book says so and stays in your pack. Each kind teaches a character once; sell what you can't use.

Effects grow with every point; the table gives them per 100 points.

| Skill | Effect per 100 points | Practised by |
|-------|-----------------|--------------|
| **Stealth** | Footsteps 7% quieter (down to 30% of the noise at 1000) | Each step with a sleeping monster in view within 6 tiles (less if it wakes) |
| **Backstab** | +25% melee damage against a sleeping or wandering (unaware) monster | Attacking an unaware monster |
| **Daggers**, **Swords**, **Axes**, **Blunt Weapons**, **Polearms** | +1 accuracy and +0.25 damage with a weapon of that kind (each weapon names its skill) | Attacks with such a weapon |
| **Archery** | +1 accuracy and +0.3 damage with bows, crossbows and slings | Shots with a missile weapon |
| **Thrown Weapons** | +1 accuracy and +0.3 damage on anything thrown (javelins and throwing axes also use it in melee) | Throwing at a monster |
| **Dual Wielding** | From 100 a light weapon (weight 3 or less) can go in the empty shield slot while you wield a light weapon; it swings after your main attack each turn at −6 accuracy (0.5 less per 100) for 40% damage (+4% per 100) | Off-hand attacks |
| **Shields** | +0.5 defense while a shield is worn | Each melee attack on you while you wear a shield, mostly those that miss |
| **Lockpicking** | +2 Dexterity when disarming traps; picks locked doors | Disarm attempts, lock attempts (more for a lock opened) |
| **Conjuration**, **Evocation**, **Restoration** | Lowers the chance to fail when studying that school's books by 4 percentage points. Adds 1.5 power to Evocation spells and 0.5 to Conjuration or Restoration spells, rounded down in total | Casting a spell of that school to some purpose |
| **First Aid** | Natural healing every 10 turns, minus 0.6 per 100 points (rounded to whole turns), at least every 4 | Each point healed naturally |
| **Unarmed** | +1 accuracy and +1 damage with bare hands | Attacks without a melee weapon |
| **Light Armour** | +0.25 defense in body armor of weight 12 or less | Each melee attack on you while you wear it |
| **Heavy Armour** | 0.25 more damage absorbed from each hit (rounded down in total) in body armor heavier than 12 | Each melee attack on you while you wear it |
| **Dodging** | +0.25 defense, unless you wear heavy body armor | Each melee attack on you, out of heavy body armor |
| **Perception** | +2 Perception when looking for traps, and a 10% chance to hear what arrives out of sight and from where | Finding a trap (half as much when you walk into it), and monsters that arrive |
| **Meditation** | +0.02 mana per turn (three times that while resting) | Recovering mana, less and less on the same level |
| **Bartering** | 2% off prices, and that much more for what you sell | Every deal, less and less over the same goods |
| **Item Lore** | You know an unknown item on picking it up or putting it on if its worth is within your skill: 100 + 12 × √gold (a 25-gold potion takes 160, a 1,000-gold ring 480) | Handling unknown items |
| **Tracking** | Monsters out of sight within 2 tiles are drawn dimly on the map, and look (`x`) names them | The first sight of each monster, more if you had tracked it |
| **Survival** | 5% less hunger on the overworld, a 0.3% chance per step in the wild to find Wild Berries (you carry two at most this way), and 5% fewer wandering monsters while you rest | Resting (20 turns or more) to the end in the wild or a dungeon, overworld travel, foraging |

**Perks.** At 250, 500, 700 and 1000 in a skill you choose one of two perks, for good. A message tells you when a choice opens; it waits on the skill screen (`S`, then `*`) as long as you like and never interrupts you. A letter marks a perk and Enter takes it. So far the skills in the table below have perks. Some always work; others are abilities you use with `a`, which cost a turn or some mana and need a while before you can use them again. An older character gets the choices for every milestone it has already passed.

| Skill | 250 | 500 | 700 | 1000 |
|-------|-----|-----|-----|------|
| **Swords** | Riposte or Lunge* | Deep Cut or Parry* | Finishing Blow or Flurry* | Perfect Edge or Whirling Blade* |
| **Daggers** | Quick Hands or Open Vein* | Footwork or Twist the Knife | Opportunist or Throat Jab* | Quicksilver or Knife Dance* |
| **Axes** | Cleave or Overhead Chop* | Momentum or Hamstring | Blood Rush or Headlong* | Unstoppable or Rampage* |
| **Blunt Weapons** | Ringing Blows or Dent Armour | Broken Bones or Concussive Blow* | Knockdown or Earthshaker* | Titan's Blow* or Aftershock |
| **Polearms** | Brace or Long Thrust* | Hold at Bay or Hook* | Trip or Wide Sweep* | Phalanx* or Impale |
| **Thrown Weapons** | Snap Throw* or Sure Catch | Volley* or Pin Down | Skirmisher or Heavy Throw* | Steel Rain* or Ricochet |
| **Dual Wielding** | Sinister Edge or Crossed Blades | Follow Through or Cross Cut* | Find the Gap or Break Out* | Endless Rhythm or Eye of the Storm* |
| **Backstab** | Blind Side or Quiet Work | Heartseeker or Dread | Exploit Weakness or Feint* | Death Mark or From Nowhere* |
| **Lockpicking** | Steady Fingers or Salvage | Soft Step or Borrowed Trap* | Weak Points or Hidden Stash | Snares or Master Key |
| **Shields** | Steady Guard or Shield Wall* | Missile Ward or Shield Bash* | Spell Guard or Staggering Block | Bulwark or Unbroken* |
| **Unarmed** | Combination or Hip Throw* | Flying Kick* or Redirect | Pressure Points or Joint Lock* | Hundred Hands or Death Touch* |
| **Light Armour** | Moving Target or Spring Back* | Unburdened or Cut and Run | Never Cornered or Vault* | Wind Dance* or Blur |
| **Heavy Armour** | Planted or Spiked Plates | Grudge or Dig In* | Lined Plates or Shoulder Charge* | Living Fortress or Weight of Iron |
| **Dodging** | Ready Answer or Turnabout* | Fool Me Once or Friendly Fire | Wrong-Foot or Tumble* | Uncanny Dodge or Fool's Dance* |
| **Meditation** | Stillness or Drink the Storm | Flow or Deep Breath* | Clear Focus or Quiet Reserve | Boundless Mind or Transcendence* |
| **Archery** | Long Shot or Aimed Shot* | Pinning Shot* or Double Nock* | Broadheads or Point Blank | Deadeye or Arrow Storm* |
| **Stealth** | Feather Step or Shade | Ambush or Flash Powder* | Vanish* or Shadowstep* | Phantom or Last Shadow |
| **Evocation** | Thrift or Far Reach | Searing or Concussion | Reclaim or Opening Salvo | Twin Cast or Overload* |
| **Conjuration** | Lasting Magic or Slipstream | Hard Shell or Choking Fumes | Answering Shell or Banish* | Bursting Shell or Miasma* |
| **Restoration** | Afterglow or Cleansing | Sanctuary or Desperate Prayer | Radiance or Calm Heart | Reprieve* or Wellspring |
| **First Aid** | Steady Recovery or Quick Binding* | Stimulant* or Field Surgery* | Healer's Touch or Clean Wounds | Second Wind or Last Stand |
| **Perception** | Keen Eyes or Sharp Ears | Size Up* or Trap-Wise | Telling Blow or Anticipation | Foresight or See the Opening |
| **Bartering** | Haggler or Good Salesman | Back Room or On the Slate | Buy Off* or Well Connected | Spoils of War or House Call* |
| **Item Lore** | At a Glance or Loose Grip | Nothing Wasted or Volatile Mix* | Made to Measure or Treasure Sense | Quick Draught or Awaken Arms* |
| **Tracking** | Hunter or Long Nose | Grave Lore or Read the Ground | Lie in Wait or Cover Your Tracks* | Big Game or Quarry* |
| **Survival** | Quiet Camp or Good Provider | Weathered or Good Night's Sleep | Tough as Roots or Hot Meal | Hardened or Too Stubborn to Die |

Perks marked * are abilities. The menus describe each one; they live in `data/perks.json`.

**Masteries.** From level 10 you can choose one mastery, for good. Each joins two skills and needs 150 in both; where several skills are named, your best one counts. A message tells you when you can choose. The choice waits on the skill screen (`S`, then `*`), where you can read about every mastery at any time. The first ability is yours at once, the second when both skills reach 300, the third at 500. They work like perks: abilities marked * are used with `a`, the others always work. A character of level 10 or more from an older save can choose at once.

| Mastery | Skills | From the start | Both at 300 | Both at 500 |
|---------|--------|----------------|-------------|-------------|
| **Spellblade** | Swords, Daggers, Axes or Polearms + Evocation | Spellstrike* | Flowing Steel | Drink Magic |
| **Warden** | Shields + Heavy Armour | Rebuke | Juggernaut* | Hold the Line |
| **Shadow Archer** | Archery + Stealth | From Hiding | Fading Shot* | Silencing Arrow* |
| **Battle Priest** | Blunt Weapons + Restoration | Healing Blows | Fervour | Consecrate* |
| **Duelist** | Swords, Daggers, Axes, Blunt Weapons, Polearms or Unarmed + Dodging | En Garde | Opening | Decisive Thrust* |

The skill screen and the character sheet (`@`) describe each one; they live in `data/masteries.json`.

**Locked doors.** Some treasure rooms have their doors locked (drawn as a yellow `+`; look says "a locked door"). A locked door never stands between the stairs or blocks any other part of the level. Walk into it (or `o`) to work on it; it takes a turn. With Lockpicking of 100 or more you pick the lock: 30% + 3% per point of Dexterity over 10 + 8% per 100 points of Lockpicking − 1% per dungeon level (5% to 95%); a failure makes a little noise. Without Lockpicking, or when bashing is likelier to work, you bash it: 15% + 3% per point of Strength over 10 (5% to 60%), and every try is loud. Monsters can't open locked doors, and auto-explore and auto-walk go around them.

### Hunger, Poison and Other Effects

- **Hunger** rises over time and food lowers it. Weak and Fainting lower Strength and Dexterity, Fainting can make you lose a turn, and Starving deals 1 damage per turn until you eat. A Food Ration keeps you fed for about 1,500 turns (Elven Waybread 2,500, Wild Berries 500), and a level holds one about three times in four. Rates and thresholds live in `data/status.json`.
- **Poison** deals damage each turn until it wears off or an Antidote cures it.
- **Status effects** are timed and work the same on you and on monsters. The status bar names each one on you, and look (`x`) names those on a monster.
  - *Damage and healing:* poison, burning and bleeding hurt each turn (new wounds add to the bleeding); regeneration heals.
  - *Loss of control:* **stunned** and **asleep** creatures lose their turns (any damage wakes a sleeper). A **frightened** one can't strike in melee, and monsters run. A **charmed** one does no harm: a charmed monster fights the others for you until it is hurt. A **confused** one goes and aims in random directions half the time. A **rooted** one can't leave its spot, and a **blind** one sees only what is next to it.
  - *Others:* **slowed** and **chilled** creatures act half as often (chill also costs 4 Dexterity), **hasted** ones more often. A **silenced** one can't cast, an **invisible** one is seen only from the next tile, and a **shielded** one has more defense.
  - Bosses (named monsters) lose control for half as long. When a loss of control ends on a boss or on you, a few **steadfast** turns follow in which no new one takes hold.
- **Resting** stops when you take poison or starvation damage, or when hunger worsens to Weak or beyond.

### Traps

Traps are hidden until you find them, and only found traps are shown on the map (a magenta `^`), described by look (`x`) or avoided by auto-explore and walking to the stairs.

- **Finding traps.** Every turn you have a small chance to notice each hidden trap you can see within 3 tiles; Perception (the stat and the skill) raises it and distance lowers it. Searching (`s`, takes a turn) gives a much better chance for every trap within 2 tiles. A trap you step on is found the hard way.
- **Trap kinds.** A *dart trap* deals a little damage and poisons you. A *trap door* (from level 2) drops you to the next level (on the deepest level it is only a shallow pit). A *teleport trap* (from level 3) moves you somewhere else on the level. An *alarm trap* wakes every monster on the level and sets them hunting you. A *summoning trap* (from level 4) calls up to 3 hunting monsters behind nearby cover. Triggered traps stay armed.
- **Known traps.** Walking into a trap you know of asks you to move again before you step on it. Auto-explore and walking to the stairs route around known traps and stop when a trap is found or goes off.
- **Disarming (`D`).** Works on a found trap under or next to you and takes a turn. The chance rises with Dexterity against the trap's difficulty (darts are easiest, summoning traps hardest); a failed attempt sets the trap off half the time. Traps, their difficulty and the detection and disarm tuning are in `data/traps.json`.

### Dungeon Level Persistence

By default, the dungeon keeps each level when you leave it. Taking the stairs back brings you to the same map with what you explored, the items left on the floor and the monsters still alive. Going up puts you on that level's `>`, going down on its `<`. While you were away, monsters healed (1 HP per 10 turns, or fully for regenerating monsters), poison wore off and they stopped hunting you. On return, the level gets up to three respawn rolls at the configured rate, with newcomers placed behind cover away from the arrival stair.

To generate a fresh layout, enemies, and loot on every dungeon entry, press `=` and turn on **Regenerate levels on entry** (`g`). This applies when you go up, go down, or re-enter a dungeon from the overworld. The game discards the floor and anything you left on it when you leave. Loading a save resumes on the saved floor. Millhaven and the overworld keep their exploration and dropped items in either mode.

### Winning and Death

- **Winning** — the Hollow King's Crypt is 20 levels deep by default (`final_depth` in `data/game.json`). Malgareth the Hollow King (`K`) guards the bottom level and drops the Crown of Millhaven (`&`). Carry it back to Millhaven to win. A seal bars the Crypt's last stair until you have claimed the **seal shard** (`&`) at the bottom of every other dungeon in the valley. Each shard lies in its dungeon's final room with a guard; picking it up conquers that dungeon. The opening message states the goal, and the character screen (`@`) shows how many shards you hold.
- **Permadeath** — when you die, the save slot you last saved to or loaded from is deleted. An end-of-run screen shows cause of death, depth, level, turns, gold and score; Enter or Esc returns to the main menu.
- **Records** — every run (won or lost) writes a morgue file to `morgues/` and a row to the high-score table `scores.json`, both in your per-user folder. Score counts deepest level, character level, gold and XP, with a large bonus for a win.

### Field of View

The game uses Bresenham line-of-sight tracing. Vision rules differ by location:

- **Inside a lit room** — you see the room and, at Perception 10, up to 2 tiles into connected corridors.
- **In a corridor or dark room** — you see tiles within your Perception-based sight radius, 3 tiles at Perception 10. Dark rooms begin at depth 5 and become more common as you descend.

Tiles you have seen before are shown in a dimmed color even when out of sight. Items on the ground are revealed when they enter your field of view and remain visible on explored tiles thereafter.

### Millhaven Valley

New runs start beside Millhaven in a world generated from the run seed. Elevation, temperature, rainfall and drainage shape its coasts, mountain ranges, rivers, deserts, jungles and snowfields. You choose its size and climate in the World step. The map scrolls on both axes and adjusts to the terminal as you resize it. Roads connect every town and dungeon, with bridges over the rivers. Mountains, peaks and deep water cannot be entered; rivers and shallows can be waded. Trees are walkable in towns and on the overworld. Trees, mountains and peaks block line of sight. A monster out of sight and more than 32 steps behind gives up the chase.

Walk onto `M` to enter a town. Every world has Millhaven, Eldercross, Saltmere, and Ridgewatch; larger ones add more. Towns have their own shops, exploration, and dropped items. The bank and quest log are shared. Walk through a town gate (`<`) to return to the world map.

Walk onto `O` to enter a dungeon. Rootwater Caves, the Barrowfield, Ironvein Foundry, and the Drowned Labyrinth have their own themes. Each covers a random range of 3 to 6 depths, drawn from the run seed and spread so that some start near the surface and others deep down (`side_levels_min`/`side_levels_max` under `overworld` in `data/game.json`). Monsters and loot follow the depth, so a dungeon that starts at depth 12 is as dangerous as depth 12 of the Crypt. You enter a dungeon on its first depth, and its `<` there leads back to the entrance. The travel menu (`J`) lists each dungeon's depths and marks conquered ones. The Hollow King's Crypt runs from depth 1 to the bottom and holds the quest artifact. Bring it to Millhaven to win.

Press `J` to choose a discovered destination by letter. In town, the menu opens on local services and the gate. Press Tab to switch to world destinations. Use `+` and `-` to turn pages and Esc to close. Traveling to a world destination from town leads through the gate. Every step takes a turn, and travel stops for encounters or worsening hunger at Weak or below.

Millhaven has enclosed shops, a temple, a tavern, a bank, and a market square with the quest board. Bridges cross the stream. Open a building's door to reach the keeper (`$`) inside. Town exploration and dropped items are restored when you return.

Set `width`, `height`, `town_count`, and `dungeon_count` under `overworld` in `data/game.json` to customize the world used without the World step (tests, the simulator). The World step's presets are the `world_sizes` list in the same file; the entry with `"default": true` is offered first. Dimensions must be integers of at least 4, and the valley needs at least one town and one dungeon. The combined site limit is one per 2×2 block. Settings above that limit use default counts reduced to fit. Additional sites reuse town layouts and side-dungeon themes, with their own names and visits. The same seed and settings reproduce the valley.

### Shops and Gold

Gold buys things. Millhaven has a **General Store** (food, drink, ammo, healing potions and scrolls, light and identify scrolls, cloaks, boots and belts), an **Armorer**, a **Weaponsmith** (weapons, bows, ammo), an **Alchemist** (potions and scrolls), a **Magic Shop** (spellbooks, rings, amulets, magic scrolls) and the **Temple of the Dawn**. Walk into a shopkeeper to trade.

- **Bookseller.** Every town has a market stall selling scrolls and spellbooks. It restocks five Scrolls of Recall per visit at a base price of 10 gold each. Find the Bookseller in the local `J` travel menu.
- **Stock** is restocked every time you come back to town. The usual value cap is 150 gold + 40 per level of the deepest floor reached. Shop equipment is uncursed with a +0 numeric bonus. Named enchanted bases come with their usual effects, which count toward their price. Potions and scrolls you have not identified are still sold under their appearance.
- **Prices** are an item's value (more for a known positive enchantment), adjusted by your Charisma, your Bartering skill and, a little, your Appearance. What a shop pays you is always less than the least you could buy the same thing for, a glass of wine included.
- **Selling** pays half an item's value, a quarter for anything not fully identified (an unknown kind, or equipment whose enchantment or curse you don't know yet). You can never sell an item for as much as the shop charges for it. Artifacts can't be sold. What you sell joins the shop's stock until it restocks.
- **The temple** heals you fully, cures poison, and lifts the curse from everything you wear; it charges nothing if there is nothing to heal, cure or uncurse.
- **Dungeon shops** are rare: a level's shop room has a 35% chance of a keeper ("You hear the clink of coins"), stocked for that depth at a 50% markup. The shop keeps its stock when you leave and come back.

Shop kinds, stock rules, prices and temple services are in `data/shops.json`.

### Town Life

- **Townsfolk** (`t`, `p`, cyan) wander towns. Walk into one to hear a rumour about a unique monster, a trap, a room feature, or a shop. Talking takes no time. Walk into the same person again straight away to trade places. Names, topics and rumour lines are in `data/npcs.json`.
- **The quest board** (`%`, in the market square). Walk into it to see your quests and the notices. A letter `a`-`z` takes a notice, `A`-`Z` gives up one of your quests, `Esc` leaves. You can hold 2 quests at once; the notices change every time you come back to town. Quests are **slay** (kill a named unique; it is sure to appear on the first new level you enter at or below the quest's depth) or **fetch** (bring an item back from a given depth; it lies somewhere on that level, and if you have already been there it is put on the level you left). Walking into the board with a finished quest pays its reward: gold, and for some quests a known +1 or +2 piece of equipment. Your quests and their status are also on the character screen (`@`). Rewards and quest items are in `data/quests.json`.
- **The bank** (`_`) shares deposits across towns. Choose a letter to withdraw that stack, or press Tab to switch to deposits. Press `$` to move all your gold in the direction shown, `+` or `-` to change pages, or Esc to leave. Banking takes no time.
- **Trainers** (`M` in the terminal; in the window each has a look of their own) stand in the streets and teach skills for gold: see Trainers and skill books under Skills. Each town has its own; `J` in a town lists them and walks you there, and Look (`x`) names them.

### Map Generation

Each dungeon level is a fixed 80×23 map. Most are built by binary space partitioning (BSP); caves and mazes have their own layouts (see Dungeon Themes below):

- The map is split recursively into cells (at least 10×8); each cell gets one room 3–9 tiles wide and 3–6 tall, and sibling cells are joined by L-shaped corridors.
- A level is rejected and rebuilt (up to 10 tries, then a simple fallback layout) if corridors take more than 45% of the floor, rooms cover less than 40% of it, or any room cannot be reached from the up staircase. Floor the up staircase can't reach is walled off.
- About 70% of the corridor openings next to rooms get a door (`+`, `/` when open). Doors make noise when opened or closed.
- The up staircase (`<`) is in one room and the down staircase (`>`) in the room farthest from it.
- Hidden traps are scattered over the floor: 2 on level 1, one more every few levels (up to 10), never on the stairs or near where you arrive. See [Traps](#traps).

**Room content types.** Every room is given a type, which decides what spawns in it:

| Type | Contents |
|------|----------|
| Monster den | 2–4 monsters of the same kind |
| Treasure | 2–4 items on the floor |
| Tension | Sealed down to one door and packed with monsters; entering the level shows "You sense a certain tension." |
| Vault | Vault levels only: the largest room, sealed to one locked door, holding 5–8 items and 3–5 sleeping guards |
| Special | One feature: an altar (`A`), a fountain (`~`), a forge (`f`), a patch of herb bushes (`b`) or a trap cluster (2–3 hidden traps). Altars and forges appear from level 4. See Room Features below. |
| Empty | Nothing in particular |
| Shop | Reserved for future shops; currently empty |
| Boss arena | Final level only: the room where the down staircase would be, holding the final boss |

Outside dens, treasure and tension rooms, the level also gets wandering monsters (about one per 45 floor tiles) and items (about one per 35), and sometimes food. In the dungeon, every 100 turns there is a 40% chance that a new monster arrives by the stairs (on or next to a staircase out of your sight; anywhere when you can see them all), awake. The monster pool narrows each level to creatures whose challenge rating matches the current depth.

### Dungeon Themes

Depth changes what the dungeon looks like and who lives there (`data/dungeon_themes.json`). Each level gets a theme when it is first generated; arriving on a themed level shows a line about it, and its walls take the theme's colour.

| Depths | Themes (most likely first) |
|--------|----------------------------|
| 1–3 | The halls: the plain BSP dungeon |
| 4–7 | Caves, or the halls |
| 8–11 | Crypts, or caves |
| 12–15 | Forges, or crypts |
| 16–20 | The abyss, or forges |

- **Caves** (yellow walls): open caverns grown by cellular automata, no doors, rectangular chambers inside them taking the place of rooms. Nothing is lit, but you see by line of sight up to 9 tiles everywhere (or your corridor sight, if longer). More animals, more herbs and fountains, fewer wandering monsters and items (the caves are larger).
- **Crypts** (white walls): small rooms joined by long, narrow corridors, nearly every opening a door. More undead, more tension rooms, altars and trap clusters.
- **Forges** (red walls): more constructs, more special rooms and forges.
- **The abyss** (magenta walls): more abominations, more tension and treasure rooms.

A theme makes its archetype more likely within the depth's challenge-rating pool; it never brings in monsters from another depth, and where the pool has none of that archetype the draw is the usual one.

**Special levels.** From level 3 a level may instead be a **maze** (6%; green walls): a braided labyrinth with a few rooms cut into it and fewer monsters. From level 4 a level may be a **vault level** (6%; cyan walls): a normal level whose largest room is a sealed vault behind a locked door, stocked with items and guarded by sleeping monsters. Special levels never replace level 1 or the final level, and the final level always has rooms for its boss arena.

### Room Features

Walk onto a feature to see what it is, then press `,` to use it (an item lying on the same tile is picked up first). Using a feature takes a turn. Features only exist in the dungeon; the water in Millhaven is just water. What each one does is set in `data/features.json`.

- **Altar (`A`).** `,` opens a menu: `Enter` prays, a letter sacrifices one of that item from your pack. A sacrifice is destroyed but reveals its full nature (kind, enchantment, curse), so you recognise its kind from then on, and it earns piety: 1 point per 50 gold the item is worth, at most 4 per item (cheap things earn nothing; piety caps at 10). Praying is a gamble between a blessing (full heal, full mana, cure poison, remove curse, +1 to a worn item, identify everything you carry, gold) and a curse (a worn item becomes cursed, lose a point of Strength or Constitution, poison, lose gold, a monster approaches from behind cover). The odds start even and each point of piety adds to the blessing side; a prayer spends 3 piety. Each altar answers 2 prayers, then stays silent (you can still sacrifice there).
- **Fountain (`~`).** `,` drinks: usually refreshing water, or healing, mana, a cure, a little food, a temporary Strength or Dexterity boost, a few coins, foul water that poisons you, or a monster approaching from behind cover. A fountain dries up after 1–3 drinks and becomes floor.
- **Forge (`f`).** `,` lists the equipment you wear or carry that can still be improved, with each item's price and risk. Working an item raises its enchantment by 1 for 60 gold plus 40 per point it already has, up to +5; the risk starts at 10 % and rises 12 % per point (at most 80 %). On a failure the gold is spent and the metal resists, cracks (enchantment −1) or turns cursed. Either way you learn the item's enchantment. A forge goes cold after 3 jobs.
- **Herb bush (`b`).** `,` gathers 1–2 herbs and leaves the bush bare: Kingsfoil (heals 20), Bitterroot (cures poison), Mageleaf (10 mana), Trollmoss (+2 Constitution for 40 turns) or Wild Berries (a small meal). Herbs are used from the inventory like potions and never need identifying.

Fountains that have run dry, bare bushes, silent altars and cold forges stay that way when you leave the level and come back, and in saved games.

### Enemies and Monster AI

Monsters are selected from a pool filtered by **challenge rating** relative to dungeon depth. HP, strength, Dexterity, Constitution and attack skill scale with CR. Above CR 1 their base combat stats grow at 55% of the initial rate. Deep-monster bonuses still apply, and uniques and bosses can have fixed stats. The tuning is in `data/game.json`.

**Respawning.** New wanderers can repopulate a dungeon. They enter awake near stairs when possible and may bring pack mates. All new monsters start behind cover from your current position. If there is no eligible tile, that spawn is skipped. In [data/game.json](data/game.json), set `respawn.interval` to the number of turns between rolls and `respawn.chance` to the probability per roll (0–1). Defaults are 100 turns and 0.4. A chance of 0 disables dungeon replenishment.

Each monster is **asleep**, **idle** or **alert**. About 40% start asleep; sleeping monsters close enough for your Perception to tell are drawn in reverse video. They wake to nearby noise (your footsteps, doors, fighting). Idle monsters wander until they see you or hear something loud. Alert monsters shout, which can wake their neighbours, then chase you along a shared distance map of the level and avoid walking through each other. Humanoids, undead and a few clever others open closed doors on the way; animals and most constructs and abominations can't, so a closed door holds them back (a locked one holds everything). Use look (`x`) to check a monster's state.

Some monsters have abilities on top of that (see "Adding Content"):

- **Fast or slow** monsters act more or less than once per turn.
- **Archers** and other ranged monsters shoot from a distance when they can see you and have a clear line to you instead of walking up; nothing else may stand in the way. They may shoot from the dark beyond your own sight.
- **Cowards** flee once badly hurt and come back if they heal; a cornered one still fights. A fleeing monster near a staircase (closer to it than you are) runs for it and leaves the level for good, with whatever it carried or stole.
- **On-hit effects**: some hits poison you, drain a stat for good, or steal gold (the thief then runs; kill it to get the gold back).
- **Packs** spawn together, stay close while wandering, and all join in when one of them spots you: the alarm passes from mate to mate, and a hunting pack member that sees you rouses any mate still idle nearby.
- **Item users** (humanoids): a wandering one picks up healing potions and armour it sees, wears armour better than its own, and drinks a potion when badly hurt. It drops everything it carries when it dies.
- **Resistances** reduce (or, with immunity, cancel) physical or poison damage; a weakness increases it.
- **Regenerating** monsters heal every turn, **invisible** ones only show when right next to you, and some **never sleep**.

There are no monsters in the room you arrive in on a new level. Each monster has its own letter on the map (`w` wolf, `o` goblin or orc, `z` skeleton, ...); use look (`x`) to name it.

**Uniques.** Four named monsters (Grishnak the Cutpurse King, Old Mother Silkweave, Sir Corvin the Unburied and The Clockwork Marksman) can turn up on a level a little shallower than their strength suggests (at most 1.5 challenge rating above the level's usual monsters; "You feel a dreadful presence on this level."). Each carries a valuable artifact and stays dead once killed.

Monster categories found in `data/monsters/`:

| File | Contents |
|------|----------|
| `humanoids.json` | Bandit, Goblin, Kobold, Hobgoblin, Orc Warrior, Barbarian Raider, Gnoll, Dark Elf, Troll, Ogre (CR 0.25–4.0) |
| `animals.json` | Wild animals with low to moderate CR |
| `undead.json` | Undead creatures |
| `constructs.json` | Magical constructs |
| `abominations.json` | High-CR aberrations and boss-tier monsters |

### Items and Equipment

Items on the ground are displayed with ASCII icons:

| Icon | Slot |
|------|------|
| `/` | Weapon |
| `}` | Missile weapon |
| `{` | Ammunition (arrows, bolts, sling stones) |
| `^` | Helmet |
| `[` | Armor |
| `B` | Cloak |
| `)` | Shield |
| `(` | Boots |
| `\|` | Bracers |
| `]` | Gauntlets |
| `:` | Girdle |
| `"` | Amulet |
| `=` | Ring |
| `!` | Potion or drink |
| `?` | Scroll (spellbooks are a cyan `?`) |
| `,` | Food |
| `;` | Herb |
| `&` | Artifact |

**Equipment slots** — the player has 13 slots labeled `a`–`m`:

| Slot | Type |
|------|------|
| a | Weapon |
| b | Missile weapon |
| c | Helmet |
| d | Amulet |
| e | Shield |
| f | Armor |
| g | Cloak |
| h | Girdle |
| i | Gauntlets |
| j | Boots |
| k | Ring (right) |
| l | Ring (left) |
| m | Bracers |

Weapons contribute a damage bonus and an accuracy bonus. All other armor slots contribute a defense bonus and an Armor Class (AC) value that absorbs flat damage per hit. Body armour counts most of its material's power toward defense, a shield about half, and helmets, cloaks, boots, gloves, bracers, belts, rings and amulets a small share (`armour_slot_weights` in `data/game.json`); an enchantment counts in full.

**Consumables** include potions (healing, mana, attribute elixirs, antidotes, speed potions), scrolls (Cure Wounds tiers, Restore Mana, Identify, Remove Curse, Detect Magic, Light), food (Food Ration, Elven Waybread), drinks (Dwarven Ale, Wine), and herbs (Kingsfoil, Bitterroot, Mageleaf, Trollmoss, Wild Berries), gathered from herb bushes and sometimes found as loot. Attribute elixirs grant a temporary boost that wears off after a set number of turns.

- **Speed** and **Greater Speed** potions grant +50 Speed for 40 turns and +100 for 60 turns, respectively. A faster player gives monsters less action energy each turn.
- **Light** extends corridor and doorway sight by up to 3 tiles for 30 turns. **Detect Magic** marks the locations of magical floor items within 8 tiles, including through walls. You still need to identify what you find.
- **Enchanted Lenses** hold one charge of Detect Magic. **Power Crystals** restore 12 mana once. Throw **Toxic Blood** to poison a target for 2 damage per turn for 4 turns before resistance.
- Stronger consumables and higher-level spellbooks enter the random loot pool at the depths set in `data/items/consumables.json`. Shops and named monster drops use their own stock and loot rules.

### Materials, Modifications, and Enchantments

Every piece of gear combines a base item with a material. The base sets the item's slot, weapon damage or armour class, and other properties such as a bow's range. Stronger materials raise weapon power or defense and multiply the base value. The 36 materials include metals, woods, textiles, and jewel materials. A first-floor find can be a plain Copper Dagger. Adamantine and Dragonhide come from the deep dungeon. The depth window favors common materials and occasionally rolls a few tiers higher. Shops follow the ordinary depth limit for their stock.

- **Modifications** are visible when you find the item. Honed weapons deal more damage, balanced weapons hit more reliably, and reinforced armour raises defense. Coated blades poison on a hit. A piece can have more than one modification.
- **Enchantments** begin appearing in random loot at depth 3 and are rare even at the bottom of the crypt. Weapons can burn, freeze, or deal extra magic damage on a hit. A chilled foe gains half its usual action energy and loses 4 Dexterity. Worn armour and jewelry can restore health or mana each turn, or grant extra defense. Elemental effects respect the target's resistances. You can find a piece with both modifications and an enchantment.
- **Fixed effects** come with certain base items. Enchanted amulets and gloves recover mana. Enchanted bracers and girdles increase defense. Holy Maces and Shadow Blades deal magic damage on hit, and Poison Daggers carry a venom coating.
- **Artifacts** are named items with fixed materials and effects. Look for them in guarded vaults, on named monsters, and in the final chambers of the four side dungeons. Reedfang is a venom-coated copper knife from Rootwater Caves. The Undertow is a chilling harpoon from the Drowned Labyrinth. The Crown of Millhaven remains the quest artifact.

Examine an item with `I` and its inventory letter to see its known effects. Use Up/Down or Page Up/Page Down to scroll on a small terminal. Material and effect definitions are in `data/materials/materials.json` and `data/items/affixes.json`. Loot rates are set in `data/game.json`.

### Identification

Most potions, scrolls, rings and amulets start out unidentified. Each game shuffles a table of appearances. A Health Potion might be a "murky potion" in one game and a "milky potion" in the next. Scrolls can appear as "scroll labelled XOTH", and rings and amulets hide their material ("opal signet", "spiral pendant"). Unknown items show their appearance in the inventory, on the floor and in messages. The inventory and examine screen show power and defense bonuses once identified.

- **Using** a potion or scroll identifies its kind for the rest of the game; putting on a ring or amulet identifies its kind at once.
- **Enchantment.** A piece can carry a named magical effect or a numeric bonus such as `+2`. Roughly one in ten ordinary dungeon finds is cursed with a penalty of −1 to −3. Identify a piece or wear it for 50 turns to learn its hidden effects and bonus.
- **Curses.** A cursed item welds itself to you when you put it on: it can't be taken off or swapped until you read a scroll of **Remove Curse**, which lifts the curse from everything you wear (the enchantment stays).
- **Scroll of Identify.** Reading it opens a list of the unidentified items in your pack; pick one to learn its kind, enchantment and curse. `Esc` wastes the scroll.
- **Scroll of Recall.** Read it from the inventory to teleport instantly from a dungeon to the nearest town by straight-line distance on the world map. From a town or the world map, it takes you to the up stair on the last dungeon floor you left. The scroll is sold by name, and reading it before your first dungeon visit keeps it in your pack. Saves remember where to return.
- Your starting kit is known. The debug menu's `r` reveals every item.

### Magic

Spells cost mana, which refills a little every turn. Higher Willpower speeds up recovery, and Mages recover an additional 0.1 mana per turn. Learn spells by reading spellbooks (shown as `?` on the floor, found like other loot). The chance to fail rises with the spell's level and falls with Intelligence and your skill in the spell's school (Conjuration, Evocation, Restoration). A failed study destroys the book. A book for a spell you already know is kept. Elves start knowing Magic Missile, Gnomes and Clerics start with Minor Healing, and Mages start with Magic Missile, Blink and Mage Armour.

Press `Z` to see your spells and pick one by letter. Self spells (healing, Blink, Mage Armour) take effect at once; the others open the targeting cursor like firing. A **bolt** hits the first creature on its line, a **beam** hits every creature along the line up to a wall, and a **ball** flies to the aimed tile (or the first creature in the way) and bursts there, hitting everything within its radius that it can reach, you included. Spell damage counts against monster resistances (fire, cold, poison, magic). Poison Cloud applies poison resistance once per damage tick. Casting takes a turn and makes noise. Spells: Magic Missile, Minor Healing, Blink, Mage Armour, Fire Bolt, Poison Cloud, Frost Ray, Healing and Fireball (`data/spells.json`). Mage Armour raises your defense for 40 turns (more with Intelligence). Saving and loading preserves active wards, potion boosts and magical light with their remaining duration.

Some monsters cast the same spells (Will-o'-Wisps, Dark Elves, Arcane Sentinels, Liches, Mind Flayers, Fire Giants, Pit Lords and Malgareth): they need mana and a clear line, won't throw a fireball at you from point-blank range, and heal themselves when badly hurt. Newly spawned Mind Flayers cast Magic Missile from a 12-mana pool and can drain Intelligence in melee.

### Races

Six playable races are available, each with stat modifiers applied during character creation:

| Race | Bonuses | Penalties |
|------|---------|-----------|
| Human | None | None |
| Elf | +2 Dex, +2 Perception, +1 Appearance | −2 Con, −1 Str |
| Dwarf | +2 Con, +1 Willpower | −1 Cha, −1 Dex |
| Halfling | +2 Dex, +1 Cha | −1 Str, −1 Con |
| Orc | +2 Str, +1 Con | −2 Cha, −1 Int |
| Gnome | +2 Int, +1 Dex | −1 Str, −1 Con |

### Save System

The game supports up to 10 named save slots stored as JSON files in the `saves/` folder of your per-user folder. Saves record the full game state: player stats, class, skills (values, practice, unspent points), inventory, equipment, the identification table (appearances and which kinds you know), the dungeon map, explored/visible tile arrays, all floor items, all live enemies (with the armour and potions they picked up), staircase positions, shops and their stock, room feature uses and piety, the traps and locked doors on each level (traps found or not), every other visited dungeon level (map, explored tiles, items, monsters, traps, stairs, shops, used room features), turn count, the message log, and playtime. The map and boolean grids are compacted to strings before writing. Saves from before version 2.7 had traps drawn into the map as `^`; they load with each of those as a found dart trap. Saves from before 2.8 load with no skills, the skill points of the levels already gained, and no locked doors. Saves from before 2.9 load with no class. Saves from before 2.10 load as never played by the borg. Saves from before 2.11 load with every level in the plain halls theme (the way they were generated). Saves from before 2.12 give their monsters the door and item abilities of their kind. Town life (the bank, your quests, the board's notices and the townsfolk) is saved too; saves from before 2.13 load with an empty bank and no quests, and a save made in town gets the quest board, the bank and the townsfolk. The run seed and the random-number state are saved, so a loaded game continues exactly as it would have; saves from before 2.14 show the seed as unknown. Saves record the run's data packs and their versions (version 2.22); older saves load as base-game runs, and a save whose pack is missing or incompatible is refused with the pack named and left unchanged. Pack scripts' state is saved too (version 2.23). Version 2.24 saves which dungeons you have conquered; older saves load with every side dungeon conquered, so the Crypt is not sealed for runs begun before the seal. Version 2.25 adds the generated world's terrain; older saves keep their valley. Version 2.26 saves skill values from 0 to 1000; in older saves each skill rank becomes 100 points plus the share of the next rank already practised, and unspent skill points are multiplied by 10. Version 2.30 saves your background and traits; characters in older saves have none. Version 2.31 saves your perks; a character from an older save can choose for every milestone it has passed. Version 2.29 saves each town's trainers and the skill books you have learned from; older saves get trainers when they load. Version 2.27 stores all status effects in one list; poison, boosts, burns and chills in older saves carry over with the turns they had left.

Saves are written to a temporary file first and then swapped in, so a crash or power cut while saving leaves the old save intact. If the game crashes, it saves your run to `saves/crash_save.json` in your per-user folder (your own slots are not touched), writes the error to `saves/crash-<date>-<time>.log`, and prints where both went. Load the crash save from the main menu with `2` then `c`; saving it to a slot removes it, and it is deleted if you die playing it. To throw it away, use **3) Manage Save Games**, `d`, then `c`.


From the main menu you can create a new character, start quickly with a random one, load an existing save, manage saves (view details, delete, including the crash save), or open the Mods screen to enable data packs. Mid-game, press `Esc` to reach the save/load menu.

Current saves also track fractional XP, unfinished stat picks, dark rooms, your overworld location and encounters, and visits to individual towns and dungeons. Saves from before the overworld load dungeon levels in the crypt and rebuild old town layouts at Millhaven's gate with the bank, quests, shop stock and floor items carried forward. Saves from the original valley carry existing exploration and floor items into the expanded map.

Version 2.19 saves track equipment modifications and enchantments, ongoing burns and chills, and which artifact caches have been placed. Older gear keeps its material power, bonus, and curse. The four existing artifacts from named monsters become wearable equipment when loaded.

Version 2.20 stores the valley layout and site registry. Changing the generation settings affects new runs. Saves through 2.19 keep their authored valley layout. Version 2.21 also stores the last dungeon floor left for Recall.

### Auto-explore and Auto-walk

- **Auto-explore (`z`)** — the game repeatedly pathfinds to the nearest unexplored tile using a Dijkstra scan of the walkable map, walks there with animation, and stops automatically when a monster enters your field of view or the entire level is explored.
- **The borg (`Ctrl+B`).** The computer plays your character. It walks from Millhaven Valley to the crypt,
  fights, equips gear, eats, spends skill points, and picks level-up stats. Underground it explores, handles
  found traps, and takes the stairs down. It keeps exploring while it can reach unexplored areas, even on
  long floors. If a monster slips out of view during pursuit, it tries to reach the last place it saw it.
  On safe turns, it shops in town or at discovered dungeon counters for supplies and known upgrades,
  sells superseded gear, and pays for useful temple services. At altars it can offer
  superseded gear and prays when the blessing chance is at least 80%. It buys Recall scrolls in town, uses one
  to escape at critical health or bring the Crown back, and can recall to the last dungeon floor after recovering.
  It claims seal shards. When a dungeon is conquered, or it has gone as deep in the Crypt as the seal allows,
  it leaves (by Recall or the stairs) for the shallowest unconquered dungeon it has been deep enough for, or the Crypt.
  After fleeing the same dungeon twice within two character levels, it stays away until it has grown, training
  in the Crypt if every other dungeon is one it fled.
  When it is hungry with nothing to eat it recalls to town, and it stops in Millhaven for food before setting
  out with an empty pack.
  It studies spellbooks it can use and picks attack spells by resistance, reach, and the foes in the area.
  It uses known consumables for recovery, useful combat boosts, curse removal, light, and detection. It also
  identifies items and follows detected loot. When choosing gear, it compares material bonuses, visible mods,
  known enchantments, weapon skills, and armor protection. It considers both hands together when dual-wielding,
  values launchers by the projectiles it can fire, and accounts for recovery and effects such as poison and
  chill. It rechecks the pack after identifying gear, lifting a curse, or finding compatible ammo.
  Set its pace with `=`, then `f`. Press `Ctrl+B`
  twice the first time to accept marking the run as played by the borg. Any key takes control back.
  `tools/simulate.py` uses the same borg for balance runs.
- **Walk to stairs (`w`, then `<` or `>`)** — walks to the chosen staircase with animation, once you have seen it. Any keypress interrupts either auto-movement mode.

---

## File and Folder Structure

```
PRogue/
├── pRoguelike.py          # Entry point, shared main menu, character creation and play loop
├── README.md
├── pytest.ini             # Test runner configuration
├── pyrightconfig.json     # Pyright strict type checking
├── pyproject.toml         # Packaging: `pip install .` installs the `progue` command
├── CHANGELOG.md           # What changed, release by release
├── docs/smoke-test.md     # Manual install-and-play checklist (Linux)
├── docs/modding.md        # Data packs: installing, load order, precedence, pack layout, saves
├── examples/packs/        # Example data packs, one scripted (copy into the per-user mods/ folder)
├── saves/                 # Save game JSON files (save_1.json … save_10.json, crash_save.json and crash logs)
├── tiles/default/         # The bundled tileset: tileset.json and the 40 px and 24 px atlases
├── tools/tiles/           # Tile generation, review renders and the atlas build (development only)
├── tools/simulate.py      # Balance harness: borg runs per class, depth slices, the quick `check`, `perks`, `masteries`, the `pace` of skills, `gold` earned against training prices, duels, levels, shops, altar, skills, spells
├── tools/balance_baseline.json # The `check` baseline: every slice's outcome on the fixed seeds
├── tests/                 # Unit tests, one file per module, e.g.
│   ├── conftest.py            # Shared fixtures (minimal game, mock screen, temp morgue dir)
│   ├── test_combat_system.py  test_end_run.py  test_entity.py
│   ├── test_game.py  test_game_config.py  test_identification.py  test_item.py  test_item_loader.py
│   ├── test_keybindings_loader.py  test_map_generator.py  test_map_view.py  test_message_log.py
│   ├── test_level_state.py  test_monster_loader.py  test_morgue.py
│   ├── test_save_manager.py  test_static_map.py
│   ├── test_effects.py  test_status_system.py  test_systems.py  test_targeting.py  test_victory.py
│   └── test_abilities.py  test_monster_data.py  test_ranged.py  test_shop.py  test_features.py  test_traps.py
│       test_stat_effects.py  test_skill_system.py  test_locks.py  test_class_loader.py  test_backgrounds.py  test_character_sheet.py  test_town.py  test_quests.py
│       test_dungeon_themes.py  test_ecology.py  test_data_packs.py
├── classes/               # All game logic (Python package)
│   ├── game.py            # Core game state, turn loop, level generation, town/dungeon transitions, FOV
│   ├── entity.py          # Entity class used for both the player and monsters; stat/equipment logic
│   ├── ecs.py             # Pure-data ECS component dataclasses (Position, Health, Energy, Stats, …)
│   ├── combat_system.py   # Hit-chance and damage calculation; XP/gold/loot rewards on kill
│   ├── map_generator.py   # BSP, cave and maze level layouts, room content types, vaults, doors, trap-cluster spots, stairs
│   ├── dungeon_themes.py  # Dungeon themes by depth and special levels from data/dungeon_themes.json
│   ├── traps.py           # Hidden traps: types from data/traps.json, detection, search, disarm, effects
│   ├── level_state.py     # Persistent levels: cached LevelState, catch-up for turns spent away
│   ├── static_map_loader.py # Loads hand-made maps (the town) from data/maps/
│   ├── map_view.py        # Shared viewport, terrain, occupants and targeting presentation
│   ├── renderer.py        # Curses drawing for the map, HUD and menus
│   ├── input_handler.py   # Key-to-action dispatch for movement, menus, targeting and game commands
│   ├── keybindings_loader.py # Loads data/keybindings.json over built-in defaults
│   ├── spell_system.py    # Magic: spell data, mana, learning from spellbooks, bolt/beam/ball casting
│   ├── features.py        # Room features: altar prayers and sacrifices, fountains, forges, herb bushes
│   ├── targeting.py       # Targeting cursor: path projection, monster cycling, tile descriptions
│   ├── message_log.py     # Message history: collapses repeats, keeps the last 500 lines, `-- more --` pages
│   ├── rng.py             # The run's seeded random-number generator (all game randomness goes through it)
│   ├── atomic_io.py       # Atomic file writes (temp file + rename) for saves, scores, morgues and options
│   ├── options.py         # Player options in the per-user options.json, including level regeneration
│   ├── item_info.py       # Item descriptions for the examine screen
│   ├── hints.py           # One-time tutorial hints
│   ├── item.py            # Item and Equipment data classes; serialization to/from dict
│   ├── item_loader.py     # Loads consumables, equipment and materials from data/; builds effect lambdas
│   ├── effects.py         # Status effects for the player and monsters: apply, query, remove, tick, time away
│   ├── equipment_affixes.py # Equipment modifications, enchantments and their runtime effects
│   ├── identification.py  # Unidentified appearances, known item kinds, enchantment and curse rolls
│   ├── monster_loader.py  # Loads monster templates from data/monsters/; creates loot lists
│   ├── race_loader.py     # Loads race definitions and stat bonuses from data/races.json
│   ├── class_loader.py    # Character classes from data/classes.json: kit, skills, aptitudes, spells; applied at creation
│   ├── save_manager.py    # JSON save/load/delete for up to 10 slots; compact map serialization
│   ├── data_packs.py      # Data packs: discovery, load order, merging by ID, diagnostics, activation, save checks
│   ├── mods_menu.py       # The main menu's Mods screen: enable packs and set their load order
│   ├── scripting.py       # Pack scripts: gameplay API version 1, effects, hooks, pack state, errors
│   ├── shop.py            # Shops: data/shops.json, prices (Charisma, Appearance), stock by depth, buying, selling, temple
│   ├── town.py            # Town life: townsfolk and rumours (data/npcs.json), the bank, the board and bank screens
│   ├── backgrounds.py     # Backgrounds, traits and the contact in town (data/backgrounds.json, data/traits.json)
│   ├── bonuses.py         # What adds to a number: (source, amount) pairs, trait modifiers, providers
│   ├── character_values.py # Combat and movement numbers as lists of sources
│   ├── character_sheet.py # The @ sheet's pages, made from those lists
│   ├── training.py        # Skill trainers (data/trainers.json) and skill books: who teaches where, prices, placement
│   ├── quests.py          # The quest board: slay and fetch quests (data/quests.json), completion, rewards
│   ├── stat_effects.py    # Perception, Intelligence and Willpower rules: corridor sight, telling sleepers, item hints, drain resistance
│   ├── perks.py           # Perks at skill milestones: modifiers, events, active abilities
│   ├── masteries.py       # Masteries from level 10: two skills, three abilities
│   ├── perk_menu.py       # The abilities menu, and the choice of perks and a mastery
│   ├── skill_system.py    # Skills: data/skills.json, values from practice and points, every skill's effect
│   ├── locks.py           # Locked doors on treasure rooms: placement that never cuts off the stairs
│   ├── morgue.py          # End-of-run score, morgue files and high-score table
│   ├── borg.py            # The borg (Ctrl+B): plays the character; also drives tools/simulate.py
│   ├── game_config.py     # Loads run settings (final depth) from data/game.json
│   ├── systems/           # ECS systems operating on entities each turn
│   │   ├── turn_system.py    # Energy-based turn loop; passive regen; enemy spawning
│   │   ├── ai_system.py      # Enemy AI: sleep/idle/alert states, noise, chasing and melee
│   │   └── status_system.py  # Ticks hunger and the status effects
│   └── __init__.py
└── data/                  # Game data (JSON); edit these to add content without touching code
    ├── keybindings.json    # Key for every action
    ├── races.json          # Playable races, their stat bonuses and starting spells
    ├── classes.json        # Character classes: kit, skills, aptitudes, spells, bonuses, gold; free skill picks
    ├── spells.json         # Spells: school, mana cost, range, targeting, effect, power
    ├── shops.json          # Shop kinds, keepers, stock rules, pricing, temple services, dungeon shops
    ├── npcs.json           # Townsfolk, topics and rumour lines
    ├── quests.json         # Quest board: notices, active limit, rewards, fetch quest items
    ├── features.json       # Room features: altar, fountain, forge and herb bush tables, uses and costs
    ├── skills.json         # Skills, their cost multipliers and every skill and lock tuning number
    ├── backgrounds.json    # Backgrounds: skills, items, contact in town
    ├── traits.json         # Traits: what each changes, for better and worse
    ├── trainers.json       # Skill trainers: name, letter and the skills each teaches
    ├── game.json           # Run settings (final_depth)
    ├── dungeon_themes.json # Themes (layout, monster archetypes, room mix, wall colour), depth bands, special levels
    ├── status.json         # Hunger states and rates, poison defaults
    ├── perks.json          # Perks: skill, milestone, what each does
    ├── masteries.json      # Masteries: two skills, and abilities written like perks
    ├── effects.json        # Status effects: turns, stacking, resistance, what each does, messages
    ├── traps.json          # Trap kinds, detection and disarm tuning, traps per level
    ├── maps/
    │   ├── town.json            # Millhaven layout and services
    │   ├── eldercross.json, saltmere.json, ridgewatch.json
    │   └── overworld.json       # Legacy map, site templates, and encounters
    ├── materials/
    │   └── materials.json       # Material powers and compatible equipment groups
    ├── items/              # Equipment and consumable templates
    │   ├── consumables.json     # Potions, scrolls, food, drinks, herbs and their effects/values
    │   ├── weapons.json         # Melee weapon templates (damage ranges, accuracy, skill)
    │   ├── missile_weapons.json # Ranged weapon templates
    │   ├── armor.json           # Body armor templates
    │   ├── helmets.json         # Helmet templates
    │   ├── shields.json         # Shield templates
    │   ├── boots.json           # Boot templates
    │   ├── gauntlets.json       # Gauntlet templates
    │   ├── bracers.json         # Bracer templates
    │   ├── girdles.json         # Girdle templates
    │   ├── cloaks.json          # Cloak templates
    │   ├── rings.json           # Ring templates
    │   ├── amulets.json         # Amulet templates
    │   ├── misc.json            # Miscellaneous items (monster drops only, not ground loot)
    │   ├── affixes.json         # Modifications, magical effects and generation weights
    │   ├── artifacts.json       # Fixed gear and placements for named artifacts, including the quest item
    │   ├── equipment_expansion.json # Additional base equipment across slots
    │   └── appearances.json     # Unidentified appearances for potions, scrolls, rings and amulets
    └── monsters/           # Monster definitions grouped by archetype
        ├── humanoids.json       # Goblins, orcs, trolls, etc. (CR 0.25–4.0)
        ├── animals.json         # Beasts and wildlife
        ├── undead.json          # Skeletons, zombies, liches, etc.
        ├── constructs.json      # Golems and magical constructs
        ├── abominations.json    # High-CR aberrations and boss creatures
        └── uniques.json         # Unique monsters, including the final boss (never random spawns)
```

### Adding Content

To share content without editing `data/`, put it in a data pack ([docs/modding.md](docs/modding.md)). Effects beyond
the JSON vocabulary can come from the pack's scripts (gameplay API version 1, in the same document).

Because all game data lives in JSON files under `data/`, new content can be added without modifying Python code:

- **New monster**: add an entry to the appropriate file in `data/monsters/` with `name`, `xp`, `gold`, `challenge_rating`, `archetype`, and optionally `items` (a list of item names from `data/items/`). Optional abilities:
  - `speed`: energy per turn (default 100 = one action per turn)
  - `ranged`: `{"damage": {"min": 1, "max": 6}, "range": 7, "ammo_name": "arrow"}`
  - `spells`: a list of spell ids the monster casts
  - `mana`: a fixed mana pool for a caster (default: sized by its Intelligence and level)
  - `on_hit`: a list of `{"effect": "poison", "amount": 2, "duration": 5, "chance": 0.5}`; effects are `poison` (`amount` per turn for `duration` turns), `drain` (lowers `stat` by `amount`) `steal_gold` (up to `amount`) and `status` (the status effect named by `status`, of magnitude `amount`)
  - `flee_below_hp`: flee below this fraction of max health, e.g. `0.25`
  - `resistances`: e.g. `{"physical": 0.5, "poison": 1.0}` (fraction ignored; negative for a weakness)
  - `flags`: any of `regenerates`, `pack`, `invisible`, `never_sleeps`, `opens_doors`, `uses_items`, `boss` (resists loss of control, as named monsters do) (humanoids get `opens_doors` and `uses_items` and undead `opens_doors` from their `archetype`)

  An unknown flag or effect stops the game at load with an error naming the monster.
- **New item**: add an entry to the relevant file in `data/items/` with the required fields (`name`, `slot` or `type`, `body_part`, and stat fields). A weapon or missile weapon also names its `skill` (a skill from `data/skills.json`, e.g. `"Swords"`, `"Archery"`).
- **New skill**: add an entry to `skills` in `data/skills.json` with `name`, `cost_multiplier` and `description` (a magic skill also names its spell `school`). A skill does something only once code reads its value; weapon skills need nothing more than weapons naming them.
- **New perk**: add a record to `data/perks.json` (an example of every kind is in the file; `docs/modding.md` explains the parts).
- **New mastery**: add a record to `data/masteries.json`: two skills and abilities written like perks.
- **New background**: add an entry to `data/backgrounds.json` with `id`, `name`, `description`, `skills` (points added to the class's), `items` (names as in a class kit) and a `contact`: `npc` (a name in `data/npcs.json`), `greeting`, and `items` or `gold`. **New trait**: add to `data/traits.json` an `id`, `name`, `description` and `modifiers`; the keys are `MODIFIERS` in `classes/bonuses.py`, plus `resist_<damage type>`.
- **New trainer**: add an entry to `data/trainers.json` with `id`, `name`, `skills` (skill names) and an optional one-letter `char`. Every trainer is dealt to some town. Prices are `settings.training` in `data/skills.json`. **New skill book**: a consumable with `"effect": "teach_skill"`, `skill`, `value` (points), `from` and `up_to` (the values it can teach), `min_depth` and `"material_type": "book"`; how often books turn up is `skill_books` in `data/game.json`.
- **New status effect**: add a record to `data/effects.json` with an `id` and any of: `label` (status bar), default `turns` and `magnitude`, `stacking` (`max`: the longer turns and the greater magnitude, each on its own; `replace`; `add`: magnitudes add up), `resist` (the resistance that stops it when 1.0; defaults to its `damage` type, else its `id`), `damage` (a damage type, `magnitude` HP a turn) or `heals`, `stat` (the stat its `magnitude` is added to), `stats` (fixed changes), `speed_factor`, `prevents` (`act`, `move`, `melee`, `shoot`, `cast`, `harm` (aimed spells), `see`), `behavior` (`flee`, `serve`, `stumble`), `control` (loss of control: shorter on bosses, then a few steadfast turns), `blocks_control`, `invisible`, `ends_when_hurt`, `clears_when_away` and `text` (`start`, `tick`, `end` and the same with `_other` for monsters, plus `refuse`; `{name}` and `{amount}` are filled in). Spells use it with `"effect": "status", "status": "<id>"` (their `duration` and `power` set turns and magnitude), monsters through `on_hit`. An unknown key or rule stops the game at load.
- **New material**: add an entry to `data/materials/materials.json` with `name` and `power`.
- **New race**: add an entry to `data/races.json` with `name` and `bonuses` (a dict of stat names to integer offsets).
- For a **new class**, add an entry to `classes` in `data/classes.json` with `name`, `description`, `kit` (item names with optional counts as `{"name", "count"}`, and equipment names like `"Crude Arming Sword"` or a bare template name in Crude), `skill_values` (starting values, 1 to 1000; `skills` with ranks 1 to 10, worth 100 each, still works), `aptitudes` (skill cost multipliers), `spells` (spell ids), `bonuses` (stat offsets), and `gold`. Set `mana_regen_bonus` to grant extra mana per player turn. It defaults to zero. An unknown skill, spell, item or stat stops the game at load. `free_skill_picks` at the top sets how many extra skills a new character picks.
- **Town maps** use a `legend` to map symbols to terrain and service spawn tags. Add a town by registering its map filename in a `town` location in `data/maps/overworld.json` and tagging its symbol `location:<id>` with tile `M`.
- **Dungeon entrances** use a `dungeon` location with a unique ID and name. Map its symbol to tile `O` and tag `location:<id>` in the world `legend`. Optional `final_depth` and `theme` fields select its depth limit and dungeon theme. Each dungeon caches its own levels.
- **New dungeon theme**: add an entry to `themes` in `data/dungeon_themes.json` with `name`, `layout` (`rooms`, `caves` or `maze`), `message` (shown on arrival), and optionally `archetypes` (archetype → weight), `rooms` (room type → multiplier on its share; 0 removes it), `features` (special feature → weight), `room_max_w`/`room_max_h`, `corridor_ratio`/`room_coverage` (BSP limits), `door_rate`, `density` (wandering monsters and items), `sight_radius` (line-of-sight radius with no lit rooms; 0 for the usual rules), `wall_colour` and `vault`. Use it in a depth band (`bands`: `from`, `to`, `themes` with weights) or as a special level (`special_levels`: `theme`, `chance`, `min_depth`). Unknown keys or names stop the game at load.
- **New trap**: add an entry to `traps` in `data/traps.json` with `id`, `name`, `effect` (`dart`, `pit`, `teleport`, `alarm` or `summon`), `min_depth`, `weight` and `difficulty`, plus what its effect uses: `damage` (`{"min", "max"}`), `poison_damage` and `poison_turns` (dart), `noise` (alarm), `summon` (`{"min", "max"}`).
- **Rebinding a key**: change the action's list in `data/keybindings.json`.
- **Townsperson or rumour**: add to `npcs` in `data/npcs.json` (`name`, `char`, `topics` from `unique`, `trap`, `feature`, `shop`, `general`), or a line under a topic in `rumours` (`{unique}` and `{depth}`, `{trap}` and `{depth}`, `{shop}` are filled in).
- **Fetch quest**: add `{"name", "giver"}` to `fetch.items` in `data/quests.json`; slay quests come from the uniques in `data/monsters/uniques.json`.
- **Room feature tuning**: edit `data/features.json`. Altar `blessings`/`curses`, fountain `effects` and forge `failures` are weighted tables of `{"effect", "weight", "value", "duration", "stat", "message"}`. Effects: any consumable effect (`heal`, `restore_mana`, `boost_<stat>`, `cure_poison`, `inflict_poison`, `satiate`, `remove_curse`) or `nothing`, `gold`, `lose_gold`, `enchant_worn`, `curse_worn`, `identify_all`, `drain` (needs `stat`), `summon`; forge failures are `nothing`, `lower` or `curse`. Herb bushes list consumable names with weights. An unknown effect stops the game at load.

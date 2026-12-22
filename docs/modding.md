# Data packs

A data pack adds or replaces monsters, items, materials, spells, status effects, perks, masteries and dungeon spawn tables without
touching PRogue's own files. A pack can also carry Python scripts that define new item and spell
effects (see "Scripts" below). The terminal and the graphical window use the same packs.

## Installing and enabling

1. Run `progue --data-dir` to find your per-user folder.
2. Copy the pack's folder into `mods/` inside it, for example `~/.config/progue/mods/ashen-wilds/`.
3. On the main menu, choose **6) Mods**. Press a pack's letter to enable or disable it. Press
   Shift and the letter to load it one place earlier. Changes are saved to `mods.json` at once.

`progue --mods` prints the installed packs, the enabled load order and the merge report without
starting the game. The main menu also lists any pack problems under the menu.

The repository includes two example packs: `examples/packs/ashen-wilds/` (data only) and
`examples/packs/ember-rites/` (scripted effects).

## Which definition a run uses

The base game loads first. Then each enabled pack loads in the order shown on the Mods screen.

- A record whose ID matches an earlier record replaces it whole and keeps its place in the list.
  The ID is `name` for monsters, items and materials, `id` for spells, status effects, perks and masteries, and the theme ID for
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
and `spells` must exist, as must the `status` of a spell or an `on_hit` entry, a spellbook's `spell`, an artifact's `base_item`,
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
├── effects.json               # status effects, as in data/effects.json
├── perks.json                 # perks, as in data/perks.json
├── masteries.json             # masteries, as in data/masteries.json
├── trainers.json              # skill trainers, as in data/trainers.json
├── backgrounds.json           # character backgrounds, as in data/backgrounds.json
├── traits.json                # character traits, as in data/traits.json
├── dungeon_themes.json        # spawn tables
└── scripts/*.py               # optional; listed in pack.json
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
`MAJOR.MINOR.PATCH`. A pack with scripts also sets `"api": 1` (the gameplay API version it was
written for) and `"scripts": ["scripts/main.py"]` (`.py` files inside the pack, run in that order).

`effects.json` holds status effects. A record has an `id` and any of: `label` (status bar), default `turns` and `magnitude`, `stacking` (`max`: the longer turns and the greater magnitude, each on its own; `replace`; `add`: magnitudes add up), `resist` (the resistance that stops it when 1.0; defaults to its `damage` type, else its `id`), `damage` (a damage type, `magnitude` HP a turn) or `heals`, `stat` (the stat its `magnitude` is added to), `stats` (fixed changes), `speed_factor`, `prevents` (`act`, `move`, `melee`, `shoot`, `cast`, `harm` (aimed spells), `see`), `behavior` (`flee`, `serve`, `stumble`), `control` (loss of control: shorter on bosses, then a few steadfast turns), `blocks_control`, `invisible`, `ends_when_hurt`, `clears_when_away` and `text` (`start`, `tick`, `end` and the same with `_other` for monsters, plus `refuse`; `{name}` and `{amount}` are filled in).
A spell applies one with `"effect": "status", "status": "<id>"`, a monster's hit with
`{"effect": "status", "status": "<id>", "amount": 2, "duration": 4}` in `on_hit`. A monster with the
`boss` flag resists loss of control as the named monsters do. The game itself uses the base IDs
(`poison`, `burn`, `chill`, `steadfast`, `haste` and so on), so replace those with care.

`perks.json` holds the perks skills offer at 250, 500, 700 and 1000. A record has an `id`, `name`, `skill`, `milestone`, `description` and at least one of:

- `bonuses`: what it adds to your own numbers, with the keys of traits (below), as `{"add": {"defense": 1.5}, "when": {"shield": true}}`; the character sheet lists them;
- `modifiers`: numbers it changes in a given situation, as `{"modify": "damage", "factor": 1.2, "when": {"skill": "Axes"}}`;
- `triggers`: what happens on an event, as `{"on": "hit", "chance": 0.25, "when": {"attack": "melee"}, "do": [{"do": "status", "status": "bleed", "turns": 4, "magnitude": 2}]}`;
- `active`: a use from the abilities menu, as `{"target": "foe", "range": 1, "mana": 0, "energy": 100, "do": [{"do": "attack", "count": 2}]}` with a `cooldown` in turns on the record.

The base file shows every kind in use, the tables at the top of `classes/perks.py` list them all, and the Mods screen names a word it doesn't know. A pack may add perks to any skill, a third to a milestone included. Choices are permanent; if a save's perk is no longer in the data, that choice opens again.

`masteries.json` holds the masteries a character can choose one of from level 10. A record has an `id`, a `name`, a `description`, `skills` and `abilities`:

- `skills`: two sides, each a skill or a list of skills of which the best counts, as `[["Swords", "Axes"], "Evocation"]`. The skills must exist;
- `abilities`: a list of perk records, each with `at` in place of `skill` and `milestone`: the value both sides need before it opens. The lowest `at` is what choosing the mastery takes. Their IDs must differ from every perk's and every other mastery's abilities.

A mastery is permanent; if a save's mastery is no longer in the data, the choice opens again.

`trainers.json` holds skill trainers: an `id`, a `name`, `skills` (names of the game's skills) and an
optional one-letter `char`. Every trainer stands in some town of the run. In the
window a trainer of yours looks like other townsfolk, unless a tileset has a `npc.trainer.<id>` tile (see
"Replacement tiles" in the README). A skill book is a record in
`items/consumables.json` with `"effect": "teach_skill"`, `skill`, `value` (the points it gives), `up_to` and
optionally `from` (it teaches a reader with a value from `from` to `up_to`, once per character); its
`name` is its ID, and `min_depth` is where it starts to turn up.

`backgrounds.json` holds what a new character was before: an `id`, a `name`, a `description`, `skills` (points
added to the class's), `items` (consumables, or equipment as `"<Material> <Name>"`; an entry is a name or
`{"name", "count"}`) and an optional `contact`: `npc` (the name of one of the game's townsfolk), a `greeting`,
and the `items` and `gold` they give once.

`traits.json` holds traits: an `id`, a `name`, a `description` and `modifiers`, an object of numbers. The game
writes the benefits and drawbacks from them. The keys:

- added to a number: `strength`, `dexterity`, `constitution`, `intelligence`, `willpower`, `charisma`,
  `appearance`, `perception`, `speed`, `attack` (to hit in melee), `damage` (melee), `ranged_attack`,
  `ranged_damage`, `defense`, `armor` (damage absorbed), `dark_sight` and `sensing` (tiles), `trap_sense`,
  `healing_interval` (turns for each HP healed, so less is better), `mana` (a turn), `level_points` (skill points
  a level);
- shares, where 0.25 is 25 % more: `noise` (footsteps), `practice`, `kill_xp`, `food`, and
  `resist_<damage type>` (1 is immune, below 0 takes more).

A save keeps the IDs, so don't rename them.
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
- Pack scripts keep their state in the save (`mod_state`, one object per pack ID). Saves from
  before version 2.23 start with empty state.

## Scripts

Scripts are Python files that the game runs when it loads the pack. **They run with your user's
permissions and are not sandboxed, so install script packs only from people you trust.** The
Mods screen and `progue --mods` mark packs that run scripts.

Each script defines `register(api)`. The game calls it once each time the pack setup is loaded:
at start, when you change the Mods screen, and when you load a save.

```python
def burn(ctx):
    for creature in ctx.creatures_near(ctx.user.x, ctx.user.y, int(ctx.value)):
        if not creature.is_player:
            ctx.damage(creature, ctx.randint(3, 6), 'fire')
    ctx.state['read'] = ctx.state.get('read', 0) + 1

def register(api):
    api.item_effect('cinder_burst', burn, description="Burns monsters within {value} steps.")
```

A consumable record whose `"effect"` is `cinder_burst` now uses `burn`. Its `value` and `duration`
fields reach the script as `ctx.value` and `ctx.duration`.

### Gameplay API version 1

Registration (`api`):

| Call | What it does |
| --- | --- |
| `api.item_effect(name, fn, description='')` | A consumable effect. Using an item whose `effect` is `name` calls `fn(ctx)`. |
| `api.spell_effect(name, fn, description='')` | A spell effect. `fn(ctx)` is called once for each creature the spell reaches (`ctx.target`). |
| `api.on(hook, fn)` | An observer: `item_used` runs after the player uses any consumable, `spell_cast` after any spell is cast, by the player or a monster. |
| `api.version`, `api.pack` | The API version (1) and your pack's ID. |

Effect names are lower-case letters, digits and `_`, and must not be a built-in effect. When two
packs register the same name, the later pack in load order wins and the report lists a conflict.
`description` is shown on the examine screen (`{value}` and `{duration}` are filled in). Every
`effect` a pack's items or spells name must be built-in or registered by a script.

The callback's `ctx`:

| Name | Meaning |
| --- | --- |
| `ctx.player`, `ctx.user`, `ctx.target` | Creatures: the player, whoever used the item or cast the spell, and the creature a spell effect applies to. |
| `ctx.item_name`, `ctx.spell_id`, `ctx.effect`, `ctx.value`, `ctx.duration`, `ctx.power` | What triggered the call. `power` is the rolled spell power. |
| `ctx.depth`, `ctx.turn`, `ctx.in_town`, `ctx.hook`, `ctx.pack` | The run and the call. |
| `ctx.state` | Your pack's saved state: a JSON object. Store only text, numbers, booleans, `None`, lists and objects with text keys. |
| `ctx.creatures_near(x, y, radius, include_player=False)` | Living creatures within `radius` steps, nearest first. |
| `ctx.randint(a, b)`, `ctx.random()`, `ctx.choice(seq)` | The run's random numbers, so a seeded run repeats exactly. Don't use Python's `random` module. |
| `ctx.message(text)` | Add a line to the message log. |
| `ctx.damage(c, n, type='magic')` | Hurt a creature after its resistances; returns the damage dealt. The game credits kills to the player. |
| `ctx.heal(c, n)`, `ctx.restore_mana(c, n)`, `ctx.cure_poison(c)`, `ctx.satiate(n)` | Recovery. `heal` returns the health gained. |
| `ctx.poison(c, damage, turns)` | Poison a creature unless it resists; returns whether it took. |
| `ctx.boost(c, stat, amount, turns)` | A temporary boost to `strength`, `dexterity`, `constitution`, `intelligence`, `speed`, `charisma`, `defense` or `light`. |
| `ctx.apply_effect(c, id, turns=None, magnitude=None)` | Put a status effect on a creature, with its message; returns whether it took. Omitted values come from the effect's record. |
| `ctx.has_effect(c, id)`, `ctx.remove_effect(c, id)` | Whether a status effect is active; end one now (no message). |

A creature `c` has `name`, `x`, `y`, `health`, `max_health`, `mana`, `alive` and `is_player`.
It is read-only, so change creatures through the `ctx` actions.

Calls happen in load order: hooks from earlier packs run first, and within a pack they run in the
order they were registered. A run's state lives only in `ctx.state`. Values kept in a script's
global variables are lost on reload and are not saved.

### Errors

- If a script fails to load (a syntax error, an exception, a bad registration or no `register`),
  the whole pack is left out of the run. The report names the pack and the script.
- If a callback raises, or leaves state that isn't JSON, the message log shows
  `[Mod <pack>] <hook>:<effect> failed: <error>`. The pack's state goes back to what it was
  before the call, and the game carries on. The item is still used up and the spell's mana is
  still spent.

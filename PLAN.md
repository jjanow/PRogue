# PLAN.md — Road to a Fully Playable Roguelike

This plan breaks the remaining work into chunks, each about one commit (or a small PR), ordered so that every chunk builds only on chunks before it. Each chunk lists its goal, the files it touches, its tests, the docs to update and a "done when" bar.

**Acceptance criteria that apply to every chunk** (they are left out of each chunk below):

- `python -m pytest tests/` is green, and new functions and methods have tests in `tests/` that mirror `classes/`.
- Code passes pyright strict, like the rest of the codebase.
- `AGENTS.md` is updated as its maintenance rules require (new files go in "Other Key Classes", new data goes in "Data Files", new fields go in "Adding Content", architecture changes go in "ECS Architecture" or "Game Object").
- `README.md` controls and mechanics reflect any player-visible change.
- Any new persistent state round-trips through `save_manager` (save → load → equal), and older saves load through the existing `version` check.
- New content stays data-driven: if a feature can be expressed in `data/` JSON, it is.

---

## Current State (as of commit 253daa7)

**Working:**
- Character creation: races, random roll or point buy.
- 13-slot equipment, with template + material item generation.
- Consumables with effect lambdas.
- Logistic hit chance and damage/AC combat.
- XP and level-ups.
- BSP dungeon generator that tags room types (den, treasure, tension, special, shop).
- Static town map (Millhaven) with transitions to and from the dungeon.
- Doors: open, close and bump-to-open.
- Energy-based turn system.
- Flow-field pursuit, plus sleep/idle/alert AI driven by noise.
- FOV with explored memory and viewport scrolling.
- Auto-explore, walk-to-stairs and rest.
- Rebindable keys (`data/keybindings.json`).
- 10-slot JSON saves with a version field.
- 428 passing tests.

**Stubbed or missing, which is the backbone of this plan:**

| Gap | Evidence |
|-----|----------|
| No end-of-game loop | `handle_player_death` just sets `quit`, the save survives, and there's no win condition or score screen |
| Hunger never advances | `hunger` exists on `StatusComponent`, but `StatusSystem` only ticks attribute boosts |
| Poison never ticks | Same as hunger: antidotes cure a status that never does damage |
| Missile weapons can't fire | The slot and templates exist, but there's no fire, throw or targeting command |
| Identification is a stub | `Entity.identify_item` returns a string and does nothing else |
| No magic | Mana exists, but there are no spells; the magic schools in `skills.json` are unused |
| Skills are unwired | `data/skills.json` is unused by gameplay |
| Room features are inert | Altar `A`, fountain `~`, forge `f` and herb bush `b` are placeholder tiles; `RoomType.SHOP` has no logic |
| Traps are flat | The only trap effect is 1–6 damage, with no detection or disarming |
| Monsters are thin | Monster JSON has only `name, xp, gold, challenge_rating, items, archetype`: no abilities, ranged attacks, speed or resistances |
| Half the stats do nothing | Int, Wil, Cha, App and Per are tracked but have no effect |
| Levels aren't persistent | `previous_level` regenerates the level instead of restoring it |
| README is stale | It describes room+corridor generation, `0` for auto-explore, 291 tests and four materials files; it omits town, doors, rest and keybindings |

---

## Phase 1 — Close the Core Loop

The game needs a beginning, a death and an ending before anything else counts as "playable".

### Chunk 0 — Sync README to reality
- **Goal:** README describes the game as it exists today.
- **Files:** `README.md`.
- **Changes:**
  - BSP generation and room content types.
  - Town and dungeon transitions.
  - The full controls table from `data/keybindings.json`: `z` explore, `r` rest, `o`/`c` doors, vi-keys.
  - `data/maps/` and the single `materials.json`.
  - `static_map_loader.py` and `keybindings_loader.py` in the file tree.
  - The correct test count.
- **Done when:** Every control and mechanic in README can be verified in-game.

### Chunk 1 — Permadeath, death screen, morgue file
- **Goal:** Dying ends the run for good and records it.
- **Files:** `classes/game.py` (`handle_player_death`), `classes/renderer.py`, `classes/save_manager.py`, `pRoguelike.py`, new `classes/morgue.py`.
- **Changes:**
  - Death screen: cause of death (killer name or "starvation", "trap" and so on), depth, level, turns, gold and score.
  - Delete the active save slot on death.
  - Append a plain-text morgue entry to `morgues/` and a row to a high-score table, `scores.json`.
  - Return to the main menu instead of exiting the process.
  - Track a `killed_by` string on damage sources.
- **Tests:** `tests/test_morgue.py` covers score calculation and morgue formatting; `test_save_manager.py` covers deleting the slot on death.
- **Done when:** Dying shows the death screen, the save is gone, the morgue and score are written, and the main menu returns.

### Chunk 2 — Win condition and victory screen
- **Goal:** A run can be won.
- **Design:**
  - The final depth is configurable via `final_depth` in a new `data/game.json` and defaults to 20.
  - The final level holds a unique boss and a quest artifact (`data/items/artifacts.json`).
  - Returning the artifact to Millhaven wins the game.
- **Files:** `classes/game.py`, `classes/map_generator.py` (a guaranteed boss arena on the final level), `data/monsters/uniques.json`, `data/game.json`, `classes/renderer.py`, `classes/morgue.py`.
- **Changes:** Stop `>` on the final depth. Spawn the boss on the final level. Detect victory on entering town with the artifact. Add a victory screen and a morgue entry flagged as a win.
- **Tests:** Victory detection, final-depth stair blocking, guaranteed boss spawn.
- **Done when:** A debug-assisted run can reach the final depth, kill the boss, return and see the victory screen.

### Chunk 3 — Make hunger and poison real
- **Goal:** The survival clock and damage-over-time actually tick.
- **Files:** `classes/systems/status_system.py`, `classes/ecs.py`, `classes/entity.py`, `classes/renderer.py` (HUD).
- **Changes:**
  - Hunger rises each player turn. It moves through thresholds (Satiated, Normal, Hungry, Weak, Fainting, Starving), and at the bad end it applies penalties and then damage.
  - Poison ticks damage each turn until its duration runs out or it is cured.
  - Food and antidote effects already exist; check that they interact correctly.
  - Show hunger and poison states on the HUD.
  - Tune the hunger rate against how much food spawns.
- **Tests:** `test_systems.py`: hunger thresholds, starvation death sets `killed_by`, poison ticking and expiry, antidote clearing poison.
- **Done when:** A player who never eats eventually starves, and poison visibly drains HP.

---

## Phase 2 — Shared Infrastructure

These are the building blocks that several later systems depend on. Build them once, before the features that use them.

### Chunk 4 — Targeting cursor and look command
- **Goal:** A reusable "pick a tile or monster" mode.
- **Files:** new `classes/targeting.py`, `classes/input_handler.py`, `classes/renderer.py`, `classes/game.py` (a new `targeting_mode` flag and callback), `data/keybindings.json`.
- **Changes:**
  - Move the cursor with the movement keys; Tab cycles through visible monsters; Enter confirms and Esc cancels.
  - Draw the projected path as a Bresenham line that stops at walls.
  - A `look` (`x`) command describes the tile, items and monster under the cursor, including the monster's awake/asleep state and a rough health description.
- **Tests:** `tests/test_targeting.py` covers path projection, the stop-at-wall rule and cycling through visible targets.
- **Done when:** `x` lets you inspect any visible tile.

### Chunk 5 — Message log history
- **Goal:** The player can scroll back through past messages.
- **Files:** `classes/game.py`, `classes/renderer.py`, `data/keybindings.json` (`Ctrl+P` or `M`).
- **Changes:**
  - Cap the stored log at about 500 lines.
  - Collapse repeated messages ("You hit the goblin ×3").
  - Add a pageable log screen.
- **Tests:** Message collapsing and the cap.

### Chunk 6 — Persistent levels (deferred)
- **Goal:** Stairs return you to the same level you left.
- **Files:** `classes/game.py` (`next_level`/`previous_level`), `classes/save_manager.py`.
- **Changes:**
  - Cache each level's map, explored grid, items, enemies and stair positions, keyed by depth.
  - When you return to a level, simulate the elapsed turns cheaply, e.g. with a few ambient spawns.
  - Serialize the cache using the existing compact map format.
  - Bump `SAVE_VERSION` and migrate older saves.
- **Tests:** Descend then ascend restores an identical map and items; save/load round-trips multiple levels.
- **Decision:** Deferred. Levels stay non-persistent for now (stairs regenerate the level); revisit later. Shops and features (Phase 4) work either way.

---

## Phase 3 — Combat Depth

### Chunk 7 — Ranged combat and throwing
- **Goal:** Missile weapons fire, and any item can be thrown.
- **Files:** `classes/combat_system.py`, `classes/game.py`, `classes/item.py` (ammo stacks and a quiver), `data/items/missile_weapons.json` (ammo type and range), new `data/items/ammo.json`, `data/keybindings.json` (`f` fire, `t` throw).
- **Changes:**
  - Fire and throw use the targeting cursor from Chunk 4.
  - Ammo is used up and can be recovered from the floor (with a breakage chance).
  - Hit chance falls off with range.
  - Thrown potions shatter and apply their effect to the target.
  - Ranged attacks make noise.
- **Tests:** Range falloff, ammo use and recovery, the projectile stopping at the first monster or wall.
- **Done when:** A bow-wielding character can clear a level at range.

### Chunk 8 — Monster ability schema
- **Goal:** Monsters can do more than walk up and hit.
- **Files:** `classes/monster_loader.py`, `classes/systems/ai_system.py`, `classes/ecs.py` (a new `AbilitiesComponent`), `data/monsters/*.json`.
- **Changes:** Add optional monster fields:
  - `speed`
  - `ranged` (`{damage, range, ammo_name}`)
  - `spells` (a list of spell ids, which Chunk 11 makes work)
  - `on_hit` effects (poison, drain stat, steal gold)
  - `flee_below_hp` (a fraction)
  - `resistances`
  - `flags`: `regenerates`, `pack`, `invisible`, `never_sleeps`

  The AI uses these: ranged monsters keep their distance, cowards flee, packs move together. Missing fields fall back to today's defaults, so existing JSON keeps working.
- **Tests:** Loader defaults, flee transitions, ranged AI picking a shot over moving in, `on_hit` poison applying.
- **Docs:** Update the "Monster" bullet under "Adding Content" in AGENTS.md.

### Chunk 9 — Monster content pass
- **Goal:** Use the Chunk 8 schema to fill out the roster.
- **Files:** `data/monsters/*.json` only.
- **Changes:**
  - Give every existing monster at least one distinguishing trait.
  - Add monsters so each CR band (0.25 to boss) has at least 4 choices.
  - Add 3–5 out-of-depth uniques with fixed names and guaranteed loot.
- **Tests:** A data validation test: every monster loads, its CR is in range, and its loot item names resolve.

---

## Phase 4 — Items and Economy

### Chunk 10 — Item identification
- **Goal:** Unknown items create risk and discovery.
- **Files:** new `classes/identification.py`, `classes/item.py`, `classes/item_loader.py`, `classes/entity.py` (`identify_item`), `classes/save_manager.py`, new `data/items/appearances.json`.
- **Changes:**
  - Potions, scrolls, rings and amulets get randomized appearances ("murky potion", "scroll labelled XOTH") from a per-game shuffled table that is saved.
  - Using an item identifies its type.
  - Equipment enchantment (+/-) stays hidden until the item is worn for N turns or identified.
  - Scroll of Identify works.
  - Cursed items can't be unequipped until uncursed. Add a Remove Curse scroll.
- **Tests:** The shuffle is deterministic per seed, the mapping survives save/load, using an item identifies it, and cursed items stick.

### Chunk 11 — Magic system
- **Goal:** Mana has a purpose.
- **Files:** new `classes/spell_system.py`, new `data/spells.json`, `classes/entity.py` (known spells), `classes/input_handler.py` (`Z` cast), `classes/renderer.py` (spell menu), `data/items/consumables.json` (spellbooks).
- **Changes:**
  - Spells are data: `school`, `mana_cost`, `range`, `targeting` (self/bolt/ball/beam), `effect`, `power_scaling`.
  - Learn spells from spellbooks; there's a fail chance based on Int vs the spell's level.
  - Int raises spell power and max mana; Wil raises mana regen.
  - Starting kits per race or class may include a spell.
  - Monster `spells` from Chunk 8 use the same system.
- **Tests:** Cost deduction, fail chance, bolt/ball area resolution, a monster casting.

### Chunk 12 — Shops and the gold economy
- **Goal:** Gold buys things.
- **Files:** new `classes/shop.py`, `classes/game.py`, `classes/renderer.py` (buy/sell screen), `data/maps/town.json` (shopkeeper tiles), `classes/map_generator.py` (stock for `RoomType.SHOP`), new `data/shops.json`.
- **Changes:**
  - Town shops: general store, armorer, weaponsmith, alchemist, magic shop. Rare dungeon shops.
  - Stock is generated by depth and restocks on each return to town.
  - Charisma adjusts prices.
  - Selling pays a fraction of an item's value. Shopkeepers buy identified items at full rate and unidentified ones at a discount.
  - A town healer or temple sells cures and remove curse.
- **Tests:** Price calculation including Charisma, stock generation by depth, buying deducting gold, selling.

### Chunk 13 — Room features come alive
- **Goal:** Special rooms reward exploration.
- **Files:** new `classes/features.py`, `classes/game.py` (interact on bump or `,`), `data/features.json`.
- **Changes:**
  - **Altar:** pray for a blessing or a curse (weighted by piety or luck); sacrifice items to reveal their nature.
  - **Fountain:** quaff for a random potion-like effect; it dries up after N uses.
  - **Forge:** pay gold or materials to raise an item's enchantment, with a failure chance.
  - **Herb bush:** gather herbs (new consumables) once.
- **Tests:** Each feature's effect table, use limits, and state saved across save/load.

### Chunk 14 — Trap overhaul
- **Goal:** Traps reward caution.
- **Files:** `classes/game.py`, `classes/map_generator.py`, new `data/traps.json`, `data/keybindings.json` (`s` search, `D` disarm).
- **Changes:**
  - Traps are hidden until found. Perception gives a passive detection chance each turn, and `s` searches actively.
  - Trap types: dart (poison), pit (fall a level), teleport, alarm (loud noise that wakes the level), summon.
  - Disarming uses Dex or Lockpicking.
  - Store traps as entities or an overlay rather than a `^` baked into the map, so hidden traps don't leak through the renderer.
- **Tests:** Detection probability, each trap's effect, disarm success and failure, and hidden traps not being rendered.

---

## Phase 5 — Character Progression

### Chunk 15 — Wire every stat
- **Goal:** No stat is "reserved".
- **Files:** `classes/entity.py`, `classes/combat_system.py`, `classes/game.py` (`update_fov`), `README.md` (stats table).
- **Changes:**
  - **Perception:** corridor sight radius, trap detection, and noticing sleeping monsters.
  - **Intelligence:** spell power and max mana (Chunk 11), and identify-by-use hints.
  - **Willpower:** mana regen and resistance to fear/drain.
  - **Charisma:** shop prices (Chunk 12).
  - **Appearance:** a small reaction modifier, e.g. some monsters become hostile later or shopkeepers give a discount. Keep it light.
- **Tests:** One test per stat effect.

### Chunk 16 — Skills
- **Goal:** `data/skills.json` drives real progression.
- **Files:** new `classes/skill_system.py`, `classes/entity.py` (a `SkillsComponent` in `ecs.py`), `classes/renderer.py` (skill screen), `pRoguelike.py` (choose starting skills).
- **Changes:**
  - Skills gain ranks with use, plus points granted on level-up.
  - Hooks into existing systems:
    - Stealth lowers footstep noise (`FOOTSTEP_NOISE`).
    - Backstab multiplies damage on sleeping or idle targets.
    - Archery boosts ranged hit and damage.
    - Lockpicking opens locked doors and chests (add locked doors to the generator).
    - Magic schools reduce fail chance.
    - Weapon skills add accuracy.
    - Dual Wielding allows an off-hand weapon in the shield slot.
  - Pickpocket can be cut if it doesn't fit.
- **Tests:** Rank gain, each hook's numeric effect.

### Chunk 17 — Character classes
- **Goal:** Distinct starting builds.
- **Files:** new `data/classes.json`, `classes/class_loader.py`, `pRoguelike.py`.
- **Changes:**
  - Pick a class during character creation (e.g. Warrior, Ranger, Mage, Rogue).
  - Each class sets starting kit, skill aptitudes (`cost_multiplier`) and starting spells.
- **Tests:** Loader and starting kit application.

---

## Phase 6 — World Dynamism

### Chunk 18 — Dungeon variety by depth
- **Goal:** Depth feels different, not just harder.
- **Files:** `classes/map_generator.py`, new `data/dungeon_themes.json`.
- **Changes:**
  - Depth bands get themes: caves (a cellular-automata variant), crypts (more undead, narrow corridors), forges (constructs) and the abyss (abominations).
  - Each theme biases monster archetypes, room-type weights and tile flavour.
  - Add occasional special levels: a vault level and a maze.
- **Tests:** Each theme generates valid, connected maps, using the existing connectivity validation.

### Chunk 19 — Monster ecology
- **Goal:** The dungeon behaves like a place.
- **Files:** `classes/systems/ai_system.py`, `classes/systems/turn_system.py`.
- **Changes:**
  - Monsters pick up and use items: they drink healing potions and wear armour they find.
  - Some monsters open doors and others can't.
  - Fleeing monsters use the stairs.
  - Ambient spawns enter from the stairs instead of appearing in place.
  - Packs share alert state.
- **Tests:** Door handling per flag, item pickup, pack alert propagation.

### Chunk 20 — Town life
- **Goal:** Millhaven is a hub, not a waiting room.
- **Files:** `data/maps/town.json`, `classes/game.py`, new `data/npcs.json`.
- **Changes:**
  - NPCs wander and offer rumours (hints about uniques and features).
  - Add a simple quest board: kill a unique, or fetch an item from depth N, for gold or items.
  - Add a stash or bank so players can bank gold or items before a risky dive.
- **Tests:** Quest completion detection, stash persistence.

---

## Phase 7 — Balance, Polish, Release

### Chunk 21 — Balance pass and simulation harness
- **Goal:** A tunable, measurable difficulty curve.
- **Files:** new `tools/simulate.py` (headless bot runs using auto-explore + fight + descend), `data/*.json`.
- **Changes:**
  - Record depth reached, cause of death and turns per level across N seeded runs.
  - Tune XP curve, monster scaling (`_make_enemy`), item drop rates, hunger rate and shop prices until a median bot reaches mid-depth and dies there.
- **Tests:** The simulator runs a short seeded game to completion without exceptions.

### Chunk 22 — Seeds and reproducibility
- **Goal:** Runs can be shared and bugs reproduced.
- **Files:** `classes/game.py`, `pRoguelike.py`, `classes/save_manager.py`.
- **Changes:**
  - A single `random.Random` instance seeded per run, replacing module-level `random` calls.
  - Show the seed on the character sheet and in the morgue file.
  - Let players enter a seed on the new-game screen.
- **Tests:** The same seed produces identical first-level maps and spawns.

### Chunk 23 — UX polish
- **Goal:** Friendly for new players.
- **Changes:**
  - Item descriptions in inventory, via an `examine` key.
  - Confirm before dangerous actions (drinking from an unknown fountain, descending while starving).
  - Auto-pickup options for gold and ammo.
  - Colour-coded health on monsters.
  - A "more" prompt for message overflow.
  - Update the help screen from `keybindings.json` automatically.
  - Optional tutorial hints on the first run.
- **Tests:** The help text is generated from keybindings, and the auto-pickup filter works.

### Chunk 24 — Release hardening
- **Goal:** It runs everywhere and doesn't lose saves.
- **Changes:**
  - Write save files atomically (temp file + rename).
  - Catch exceptions in a crash handler that writes an emergency save and a traceback log.
  - Handle terminal resize events.
  - Run the Windows `windows-curses` smoke test.
  - Package with a `pyproject.toml` entry point.
  - Add a CHANGELOG.
- **Done when:** A fresh clone installs and runs on Linux, macOS and Windows, and a forced exception mid-game leaves a loadable save.

---

## Dependency Summary

```
0 ─ 1 ─ 2 ─ 3                     (core loop; do first, in order)
4 ─┬─ 7 ─────────────┐
   └─ 11 (also 8)    │
5 independent; 6 deferred     │
8 ─ 9                │
10 ─ 12 ─ 13         │
14 needs 15 (Per) or a stub
15 needs 11, 12 for Int/Cha hooks
16 needs 7, 11, 14
17 needs 16
18, 19, 20 after Phase 4
21 after everything gameplay-related; 22 before 21 for reproducible sims
23, 24 last
```

**Minimum "fully playable" milestone:** Chunks 0–4, 7, 10, 11, 12, 15 and 17 (classes need 16 for skill aptitudes; until then they set kit, stats and spells only). Reaching it means the game has a win and a loss, a survival clock, ranged and magic options, identification risk, a gold sink and every stat mattering. Everything after that adds depth and replayability.

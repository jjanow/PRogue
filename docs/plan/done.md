# Done chunks

Finished chunks, moved out of PLAN.md (2026-12-09) verbatim from the plan; grep `^### Chunk 2 `. Built in commits
0517778 (chunk 1), 280b96b and e27a7d3 (chunk 2), 2703d3d (chunk 3), documented in a58e84a (all 2026-10-30); the
plan itself records no playthrough check of the "done when" bars for chunks 1-3. Chunks 0, 4, 5, 6, 7, 8, 9 and 10 (2026-12-10) are below with their commits. Open chunks: [backlog.md](backlog.md).

## Phase 1 — Close the Core Loop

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
- **Built:** 5700ba6 (2026-12-10). Every control in the new table was opened in the running game (pty driver), and the help screen matches it. Also fixed: `0` → `z` for auto-explore, `S` → `Esc` for the save menu, starting kit is Crude Dagger and Crude Robe, spawn cadence (every 100 turns, 40%), going up lands on the down stairs.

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

## Phase 2 — Shared Infrastructure

### Chunk 4 — Targeting cursor and look command
- **Goal:** A reusable "pick a tile or monster" mode.
- **Files:** new `classes/targeting.py`, `classes/input_handler.py`, `classes/renderer.py`, `classes/game.py` (a new `targeting_mode` flag and callback), `data/keybindings.json`.
- **Changes:**
  - Move the cursor with the movement keys; Tab cycles through visible monsters; Enter confirms and Esc cancels.
  - Draw the projected path as a Bresenham line that stops at walls.
  - A `look` (`x`) command describes the tile, items and monster under the cursor, including the monster's awake/asleep state and a rough health description.
- **Tests:** `tests/test_targeting.py` covers path projection, the stop-at-wall rule and cycling through visible targets.
- **Done when:** `x` lets you inspect any visible tile.
- **Built:** 5b78134 (2026-12-10). `Game.start_targeting(prompt, on_confirm, start_at_nearest=True)` is the hook for chunks 7 and 11; Shift+Tab cycles backwards; Enter or `x` confirms. Path stops *before* the blocking tile, so its last point is where a missile lands. Checked in the real game: Tab found a sleeping Goblin on dungeon level 1.

### Chunk 5 — Message log history
- **Goal:** The player can scroll back through past messages.
- **Files:** `classes/game.py`, `classes/renderer.py`, `data/keybindings.json` (`Ctrl+P` or `M`).
- **Changes:**
  - Cap the stored log at about 500 lines.
  - Collapse repeated messages ("You hit the goblin ×3").
  - Add a pageable log screen.
- **Tests:** Message collapsing and the cap.
- **Built:** 5b78134 (2026-12-10). Keys: `Ctrl+P` and `M`. Repeats show as `text (xN)` (ASCII, not ×, for terminals without UTF-8). `MessageLog.version` replaced the length check that the rest loop used to detect new messages. Saves keep the whole log (was the last 10 lines).

### Chunk 6 — Persistent levels
- **Goal:** Stairs return you to the same level you left.
- **Files:** `classes/game.py` (`next_level`/`previous_level`), `classes/save_manager.py`.
- **Changes:**
  - Cache each level's map, explored grid, items, enemies and stair positions, keyed by depth.
  - When you return to a level, simulate the elapsed turns cheaply, e.g. with a few ambient spawns.
  - Serialize the cache using the existing compact map format.
  - Bump `SAVE_VERSION` and migrate older saves.
- **Tests:** Descend then ascend restores an identical map and items; save/load round-trips multiple levels.
- **Decision:** Deferred on 2026-12-09, then built on 2026-12-10 at the user's request. The town is not cached (it is a fixed map that already keeps its explored tiles and dropped items); the final level is cached like any other, so the boss persists with its health. Monsters on a revisited level heal, finish their poison (left at 1 HP at least), drop back from alert to idle, and up to 3 spawn rolls (40% per 100 turns away) add newcomers away from the arrival stair.
- **Built:** d3e1446, 465b030, 4eead2c, 468623c (2026-12-10; `classes/level_state.py`, `SAVE_VERSION` 2.3, `migrate_level_cache`). 26 tests in `tests/test_level_state.py`. Play-tested (pty driver) on the branch: levels 1 and 2 identical after down and up, also after save, quit and reload. On merged main with chunk 10: town and back gave an identical level 1 with a dropped unknown scroll still there under its unknown name; a save with level 1 cached (version 2.3) reloaded in a new process with the appearance table intact; the user's old 2.0 save in slot 1 loads.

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
- **Built:** c005eba (2026-12-10). Keys `f` fire, `t` throw. No separate quiver slot: the quiver is the first pack stack whose `ammo_type` matches the launcher's `launches` (arrow/bolt/stone). Ranges: slings 6, short bows 9, crossbows 10, long bows 12; throw 7 minus weight/3. Hit chance = melee logistic chance x `range_factor` (-6%/tile past the first, floor 25%); damage = ammo roll + launcher roll + dex/2 - armor. Break 35% on hit, 10% on miss. Flight continues past the aimed tile to max range. Thrown potions apply their effect to the monster. Ammo is 3x weighted in the ground loot pool, found in stacks. Covered by tests/test_ranged.py (13 tests).
- **Play-tested:** 2026-12-10 in the real game (pty driver): bow and sling characters cleared rooms and corridors at range on dungeon level 1, with thrown items and potions. Fixes from it in 30ff937: monster-dropped and debug-made launchers had no ammo type or range (could not fire); the debug menu asked for the wrong slot; dropping one arrow duplicated the stack; landing ammo now joins a pile; throw menu paging; potion-on-monster messages; no monsters in the arrival room; ammo glyph `{`. Ranges and breakage felt right and were left as they are. Ranged damage (missile roll + material bonus + dex/2) matches melee damage; overall numbers are for chunk 21.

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
- **Built:** 8c23b12 (2026-12-10). `AbilitiesComponent` on every entity (`classes/ecs.py`, with `RangedAttack`, `OnHitEffect`, `abilities_from_dict`/`abilities_to_dict`, the JSON and save format; unknown flags or effects fail at load). AI states gain `fleeing` (flee below `flee_below_hp`, back once health is twice that, fight when cornered; thieves flee `THIEF_FLEE_TURNS` after stealing). Ranged monsters shoot at 2..range on a clear line with no monster in the way. Packs alert together within 8 tiles and regroup while idle; pack monsters spawn with 1-3 mates. Monsters now tick poison (after resistance) and `regenerates`; a monster poisoned to death credits the player (`Game.enemy_died`). `physical` resistance applies to melee and ranged hits. Invisible monsters show only when adjacent (`targeting.enemy_seen`). All enemies come from `Game._make_enemy_from_template`. Spells are stored only (chunk 11). tests/test_abilities.py (36 tests).

### Chunk 9 — Monster content pass
- **Goal:** Use the Chunk 8 schema to fill out the roster.
- **Files:** `data/monsters/*.json` only.
- **Changes:**
  - Give every existing monster at least one distinguishing trait.
  - Add monsters so each CR band (0.25 to boss) has at least 4 choices.
  - Add 3–5 out-of-depth uniques with fixed names and guaranteed loot.
- **Tests:** A data validation test: every monster loads, its CR is in range, and its loot item names resolve.
- **Built:** 2ee7e8a (2026-12-10). "CR band" is read as the spawn window of each dungeon level (level L draws CR (L-1)x0.5 to Lx0.5+0.5); every level 1-20 now has at least 4 monsters (levels 12-20 used to fall back to the whole roster). All 50 old monsters got traits and their own map letter (`char` now applies to every monster, not just uniques); 22 new monsters (3 early, 19 at CR 5.5-10.5); 4 uniques (Grishnak the Cutpurse King CR 2, Old Mother Silkweave 4, Sir Corvin the Unburied 6.5, The Clockwork Marksman 9) with new artifacts in `data/items/artifacts.json`. Out-of-depth placement needed code: `Game._maybe_spawn_unique` (15% per level, CR up to 2.5 above the level's pool), `slain_uniques` saved. Loot fixes: Bone Knight drops Plate Mail, new misc Phylactery. Related fixes in 421276c (rings could never be worn; misc trophies loaded as equipment). tests/test_monster_data.py.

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
- **Built:** da4ac57, bfbceb0, 5831a22, cdeaffa (2026-12-10; `SAVE_VERSION` 2.2, `migrate_identification`). Rings and amulets are identified by material (`ring:Mithril`); equipment no longer stacks; 18% of forged gear rolls +1..+3, 10% comes out cursed at -1..-3; enchantment shows after 50 turns worn; putting on a cursed item welds it. Old saves mark carried items as known. 39 tests in `tests/test_identification.py`. Play-tested (pty driver): unknown names, reading identifies, names survive save and load; the in-game Identify list and in-game Remove Curse were only unit-tested.
- **Found:** debug menu `d` (amulet) and `i` (gauntlets) never fire, because `Game.handle_input` takes them as drop and inventory first. Saves from before 421276c show misc trophies as "+0 …" equipment.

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
- **Note (2026-12-10):** monsters already carry `spells` (ids) from chunk 8, unused so far; no monster data lists any yet.
- **Built:** 8b32c39 (2026-12-10; `SAVE_VERSION` 2.4, `migrate_spells`). `classes/spell_system.py` + `data/spells.json`: 8 spells (Magic Missile, Minor Healing, Blink, Fire Bolt, Poison Cloud, Frost Ray, Healing, Fireball) with effects damage/heal/poison/teleport. Max mana = 5 + Int + 2 per level past 1 (set at creation and on level-up); regen 0.02 + 0.005 x Wil per turn in `TurnSystem` (rest's +1 mana per 10 turns removed); power = roll + Int x `power_scaling`. Learning fail = 25% - 5% per Int point above 2 x level + 6, clamped 5-95%; a failed study destroys the book, a known spell's book is kept. Ball spells stop at the aimed tile (or the first creature) and can hit the caster. Elves start with Magic Missile, Gnomes with Minor Healing (`races.json` `spells`). One spellbook per spell in `consumables.json` (`material_type` `book`, `?` icon, not hidden by identification). Eight monsters cast (35% per action when a spell is usable; no point-blank fireballs; heal below half health); casters get Int 8 + level. 47 tests in `tests/test_spell_system.py`. Play-tested (pty driver, Elf): `Z` menu, targeting, mana spent, kill credited, HUD mana, save in a scratch slot (2.4, spells kept), the user's 2.0 save loads with 30 mana (read only, not written).
- **Not yet seen in play:** monster casting, spellbooks on the floor, ball and beam spells in the real game (unit-tested only). Spell casting never fails and there is no spell-failure from armor; balance (mana costs, monster cast rate) is untested past dungeon level 1.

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
- **Built:** commits eb5b73f..01d5ddb, fast-forwarded onto main (2026-12-10; `SAVE_VERSION` 2.5, `migrate_shops`). `classes/shop.py`, `data/shops.json`; six town keepers (`$` tiles, walk into them; general store, alchemist, armorer, weaponsmith, temple, magic shop); dungeon shops in 35% of SHOP rooms at 1.5× markup. Charisma factor 1 − (Cha − 10) × 0.03 (0.7..1.3); selling pays 0.5 × value, halved if not fully identified, never above the buy price.
- **Known quirks:** starting gold is 0; unidentified potions are priced by their true kind (prices leak identity); the temple's free curse check marks worn items' curse status known.

### Chunk 13 — Room features come alive
- **Goal:** Special rooms reward exploration.
- **Files:** new `classes/features.py`, `classes/game.py` (interact on bump or `,`), `data/features.json`.
- **Changes:**
  - **Altar:** pray for a blessing or a curse (weighted by piety or luck); sacrifice items to reveal their nature.
  - **Fountain:** quaff for a random potion-like effect; it dries up after N uses.
  - **Forge:** pay gold or materials to raise an item's enchantment, with a failure chance.
  - **Herb bush:** gather herbs (new consumables) once.
- **Tests:** Each feature's effect table, use limits, and state saved across save/load.
- **Built:** branch commits 5028585..acc1276, merged in ce186cb (2026-12-10; `SAVE_VERSION` 2.6, `migrate_features`). `classes/features.py`, `data/features.json`; `,` on a feature tile uses it (no bump: tiles are walkable). Altar: pray (piety-weighted blessing/curse, 2 prayers per altar) or sacrifice (identifies, piety from item value). Fountain 1-3 drinks. Forge: 60 + 40 × enchantment gold, fail 10% + 12%/point, 3 uses. Herb bush: 1-2 herbs (five new `herb` consumables).
- **Known quirks:** piety is not shown in the UI; forge price and risk use the true enchantment (hint on unidentified gear); herbs also drop as random loot.

### Chunk 14 — Trap overhaul
- **Goal:** Traps reward caution.
- **Files:** `classes/game.py`, `classes/map_generator.py`, new `data/traps.json`, `data/keybindings.json` (`s` search, `D` disarm).
- **Changes:**
  - Traps are hidden until found. Perception gives a passive detection chance each turn, and `s` searches actively.
  - Trap types: dart (poison), pit (fall a level), teleport, alarm (loud noise that wakes the level), summon.
  - Disarming uses Dex or Lockpicking.
  - Store traps as entities or an overlay rather than a `^` baked into the map, so hidden traps don't leak through the renderer.
- **Tests:** Detection probability, each trap's effect, disarm success and failure, and hidden traps not being rendered.
- **Built:** branch commits up to 9ca5e58, merged in 4820e76 (2026-12-10; `SAVE_VERSION` 2.7, `migrate_traps` turns old `^` tiles into found dart traps). `classes/traps.py`, `data/traps.json`; traps are an overlay (`Game.traps`). Detection base + 0.03 × (Per − difficulty) − 0.03 × distance (passive 0.05 within 3 each turn, `s` search 0.45 within 2). `D` disarm 0.55 + 0.04 × (Dex − difficulty), failure triggers half the time; `disarm_skill_bonus` is the Lockpicking hook for chunk 16.
- **Known quirks:** monsters never trigger traps; a found trap in a one-wide dead end makes auto-explore stop short.

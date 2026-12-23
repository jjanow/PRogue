# Done chunks

Finished chunks, moved out of PLAN.md (2026-12-09) verbatim from the plan; grep `^### Chunk 2 `. Built in commits
0517778 (chunk 1), 280b96b and e27a7d3 (chunk 2), 2703d3d (chunk 3), documented in a58e84a (all 2026-10-30); the
plan itself records no playthrough check of the "done when" bars for chunks 1-3. Chunks 0 and 4-20 (2026-12-10) are below with their commits. Open chunks: [backlog.md](backlog.md).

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
- **Found in play-test (2026-12-10):** with no melee weapon equipped, `CombatSystem.combat` bashes with the equipped missile weapon at its full damage, and `Entity.damage` adds the missile weapon's bonus to the melee attack score.
- **Decisions (branch `chunk-15`):**
  - Rules live in `classes/stat_effects.py` as module constants (pure functions); Appearance pricing is data in `data/shops.json` `pricing`. Every effect is neutral, with no random roll, at stat 10, except the sleep range. No new saved state, `SAVE_VERSION` stays 2.7.
  - **Perception:** corridor sight radius `clamp(3 + (Per-10)//4, 2, 5)` (3 at 10, 4 at 14, 5 at 18, 2 at 6 or lower); from inside a room corridor tiles are seen one less (`corridor_distance` ≤ radius-1, 2 at 10). Uses `get_stat`, so boosts and penalties count. Trap detection already used Perception (`traps.detection_chance`); it now reads `get_stat('perception')` too. Sleepers: the player can tell a seen monster is asleep within `max(2, 6 + (Per-10)//2)` tiles (Chebyshev); farther off, look says "too far to tell if it sleeps" for an asleep or idle monster alike (alert and fleeing show at any range) and the renderer drops the reverse video. This is the one effect not neutral at 10: sleepers beyond 6 tiles lose their highlight for an average character. Deterministic, so nothing flickers.
  - **Intelligence:** spell power, max mana and the spellbook learning chance were already there (chunk 11). New: picking up a potion or scroll of an unknown kind may print "You sense that the X holds <hint>"; the hint is the effect family (`EFFECT_HINTS`: healing, mana, strengthening, quickening, cure, revealing, light, cleansing, harmful). Chance 8%/point above 10, max 90%. The roll is `crc32(seed:kind)`, fixed per game and kind, so drop/pick-up can't reroll it. No hint on use, since using an item already identifies its kind. The data has no harmful potions or scrolls, so a good/bad hint would always say "good".
  - **Willpower:** mana regen was already there. New: chance to resist stat drain (monster `on_hit` drain and feature `drain` outcomes) of 4%/point above 10, max 60%. No fear effect exists, so none was added.
  - **Charisma:** unchanged (shop prices, chunk 12); tests in `tests/test_shop.py`.
  - **Appearance:** shop price factor `clamp(1 - 0.01·(App-10), 0.95, 1.05)`, multiplied with the Charisma factor for buying, selling and temple services. Sell prices still never reach the buy price. Monster wake chance was not touched.
  - **Launcher bug:** `Entity.melee_weapon` is the `weapon` slot item if it is not a launcher. Melee with only a launcher worn is unarmed (1d3 base). `Entity.damage` (melee attack score) adds only the melee weapon's bonus. The ranged attack score is now `Entity.base_attack` + the launcher's damage and accuracy bonuses, and a wielded melee weapon no longer counts toward shooting or throwing (it used to; e.g. with the starting Crude Dagger the hit score for a shot loses the dagger's bonus and gains the launcher's; throws get neither).
- **Built:** 25913d8..991a67b (2026-12-10). `classes/stat_effects.py`; no save change.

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
- **Decisions (2026-12-10):**
  - Skills kept (16): Stealth, Backstab, Lockpicking, Archery, Thrown Weapons, Dual Wielding, Shields, Daggers, Swords, Axes, Blunt Weapons, Polearms, Conjuration, Evocation, Restoration (the schools in `data/spells.json`), First Aid. Dropped (wishlist): Pickpocket, Fire/Ice/Lightning/Healing/Shielding/Necromantic/Mental Magic, Alchemy, Tracking, Speechcraft, Maces, Hammers, Spears, Flails (folded into Blunt Weapons and Polearms), Crossbows, Bows, Slings (folded into Archery), Light/Medium/Heavy Armor, Camping, Mining, Music, Traps (folded into Lockpicking), Blacksmithing, Swimming.
  - Ranks 0-10. Rank r to r+1 takes `12 × (r+1) × cost_multiplier` practice, or `ceil((r+1) × cost_multiplier / 2)` skill points; 2 points per level gained. The multiplier is the entity's `SkillsComponent.aptitudes` entry if any (chunk 17's class aptitudes), else skills.json's. Practice per event is `settings.gains` (hit 1, backstab hit 3, sneak step 0.5, spell cast 1, lock/disarm attempt 1, lock opened +3, shield block 1, First Aid heal 0.5). Only the player learns (`SkillsComponent.learns`); every hook is neutral and draws no random number at rank 0, so monsters are unaffected.
  - Hook numbers (all in `data/skills.json` settings): Stealth footsteps × (1 − 0.07 × rank), floor 0.3; Backstab damage × (1 + 0.25 × rank) on asleep or idle targets; weapon skill +1 accuracy, +0.25 damage per rank for the weapon's `skill`; Archery and Thrown Weapons +1 accuracy, +0.3 damage per rank (the skill damage is passed to `ranged_attack` as `skill_damage`, outside the hit score, like melee); a school's rank lowers its books' learn fail chance by 0.04 and adds int(0.5 × rank) spell power (no casting failure or mana discount); Lockpicking adds 2 Dex per rank to disarming; Shields +0.5 defense per rank with a shield worn; First Aid regen every 10 − round(0.6 × rank) turns (at least 4).
  - Dual Wielding: from rank 1 a weapon of weight ≤ 3 may go in the shield slot (only into an empty slot via auto-equip, while the main weapon is also ≤ 3; or explicitly onto the shield slot). It attacks after the main hand each turn at −(6 − 0.5 × rank) accuracy for (0.4 + 0.04 × rank) of the damage. No handedness field in the data; the weight threshold is the rule.
  - Weapon → skill is a `skill` field on every weapons.json and missile_weapons.json entry (all missile weapons → Archery; Javelin and Throwing Axe → Thrown Weapons, also in melee); saved weapons without it infer it from the template name.
  - Locked doors are an overlay (`Game.locked_doors`, saved, cached per level), never a new tile. Only treasure rooms (chance 0.6 each) whose whole ring, corners included, has at most 2 floor/door tiles; those become `+` and lock, kept only if reachability from the arrival point loses nothing but the room and the stairs and boss arena stay reachable. Placement runs last in level generation (no shift to earlier random draws) and skips trap tiles. About one level in four gets one. Bumping (or `o`): with Lockpicking rank ≥ 1 pick (0.3 + 0.03 × (Dex − 10) + 0.08 × rank − 0.01 × depth, 5-95 %, failure noise 3) unless bashing has the better chance, otherwise bash (0.15 + 0.03 × (Str − 10), 5-60 %, noise 12 per try), so nobody is stuck. Monsters, the flow field, `find_path`, auto-explore and `safe_path` treat locked doors as walls. No chests.
  - Character creation picks 3 skills at rank 1 (`choose_starting_skills`, random for quick start) through `char_data["skills"]` and `apply_starting_skills`, so chunk 17 can swap in class skills. Skill screen on `S`. Save 2.8 (`migrate_skills`: no ranks, points for levels already gained, no locked doors).
- **Built:** 1fad9dc..e5ca4a5 (2026-12-10; `SAVE_VERSION` 2.8). `classes/skill_system.py`, `classes/locks.py`; pty smoke test: new character with picked skills, skill screen, save and load.
- **Known quirks:** the off-hand weapon is checked only when equipped (it stays if the main hand later becomes heavy or empty); a bumped locked door picks or bashes, whichever is likelier, with no choice; monsters spawned inside a vault stay locked in until it opens; old saves get skill points for levels already gained.

### Chunk 17 — Character classes
- **Goal:** Distinct starting builds.
- **Files:** new `data/classes.json`, `classes/class_loader.py`, `pRoguelike.py`.
- **Changes:**
  - Pick a class during character creation (e.g. Warrior, Ranger, Mage, Rogue).
  - Each class sets starting kit, skill aptitudes (`cost_multiplier`) and starting spells.
- **Tests:** Loader and starting kit application.
- **Decisions (2026-12-10):**
  - Five classes in `data/classes.json`: Warrior (Crude Arming Sword, Ring Mail, Buckler, Helm; Swords 2, Shields 1, Axes 1; weapon and shield aptitudes 0.7-0.8, magic 1.6; +1 Str/Con, 20 gold), Ranger (Crude Hunting Bow, 40 arrows, Short Sword, Padded Armor, Hooded Cloak; Archery 2, Thrown 1, Stealth 1; Archery 0.6; +1 Dex/Per, 15 gold), Mage (Crude Dagger, Robe, Hood, 3 Minor Mana Potions; Evocation 2, Conjuration 1; schools 0.6, weapons and Shields 1.5; Magic Missile and Blink; +2 Int, +1 Wil, 10 gold), Rogue (two Crude Daggers, the second in the off hand; Quilted Chestpiece, Hooded Cloak, Antidote; Stealth/Backstab/Lockpicking 2, Daggers 1, Dual Wielding 1; those at 0.6-0.8; +2 Dex, 40 gold), Cleric (Crude Holy Mace, Ring Mail, Round Shield, 2 Cure Light Wounds, Minor Mana Potion; Restoration 2, Blunt 1, Shields 1; Restoration and First Aid 0.6; Minor Healing; +2 Wil, 25 gold).
  - Kit gear stays Crude (power 1) like the old default kit, so classes differ in kind, not power. Kit names are `"<Material> <Template>"` or a bare template (starter material); equipment is plain +0, uncursed, known; the kit's potion and scroll kinds are the only known kinds. The class kit replaces the default one (`initialize_player` is unchanged; `give_class_kit` clears it and re-adds the starting food).
  - The class's skills replace chunk 16's three starting picks; `free_skill_picks` (1, top of classes.json) more at rank 1 from skills the class lacks (random in quick start). `starting_picks` and `random_starting_skills` were removed.
  - Class stat bonuses are added with race bonuses at creation, so the roll and point-buy screens show final stats. Spells: race then class, no duplicates. `Entity.player_class` on the HUD, character screens, morgue and score rows; save 2.9 (`migrate_class`: empty class, skills kept).
- **Built:** 79e10cb..bb5a0cc (2026-12-10; `SAVE_VERSION` 2.9). `data/classes.json`, `classes/class_loader.py`; pty smoke test: Elf Mage, Human Ranger, Halfling Rogue, Human Mage and a quick start; Blink cast, save and load.

## Phase 6 — World Dynamism

### Chunk 18 — Dungeon variety by depth
- **Goal:** Depth feels different, not just harder.
- **Files:** `classes/map_generator.py`, new `data/dungeon_themes.json`.
- **Changes:**
  - Depth bands get themes: caves (a cellular-automata variant), crypts (more undead, narrow corridors), forges (constructs) and the abyss (abominations).
  - Each theme biases monster archetypes, room-type weights and tile flavour.
  - Add occasional special levels: a vault level and a maze.
- **Tests:** Each theme generates valid, connected maps, using the existing connectivity validation.
- **Decisions (2026-12-10, s11):** details in `docs/decisions-log.md` (s11). Themes halls/caves/crypts/forges/abyss by depth band plus maze and vault special levels (6% each); caves see by line of sight to 7; sealing rewritten for every level; unreachable floor walled off; depth 1 always halls.
- **Built:** be225e0..d3fd634, merged e1b7357 (2026-12-10; save 2.11, `migrate_themes`). The merge also regenerates a vault level whose vault can't be sealed (one seed left it open and unlocked). `classes/dungeon_themes.py`, `data/dungeon_themes.json`, `tests/test_dungeon_themes.py`.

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
- **Decisions (2026-12-10, s11):** details in `docs/decisions-log.md` (s11). Flags `opens_doors`/`uses_items` with archetype defaults (humanoids both, undead doors); door-blind monsters path with closed doors as walls; only healing potions and armour are picked up (cursed armour worn unknowingly); fleeing monsters leave by a stair within 8 steps and are gone for good (never one with guaranteed loot); only the timed ambient spawn arrives by the stairs; packs pass the alarm mate to mate instead of storing a last known position.
- **Built:** d6d9cee..70ab7f8, merged bba71eb (2026-12-10; save 2.12, `migrate_ecology`). `tests/test_ecology.py`.

### Chunk 20 — Town life
- **Goal:** Millhaven is a hub, not a waiting room.
- **Files:** `data/maps/town.json`, `classes/game.py`, new `data/npcs.json`.
- **Changes:**
  - NPCs wander and offer rumours (hints about uniques and features).
  - Add a simple quest board: kill a unique, or fetch an item from depth N, for gold or items.
  - Add a stash or bank so players can bank gold or items before a risky dive.
- **Tests:** Quest completion detection, stash persistence.
- **Decisions (2026-12-10, s11):** details in `docs/decisions-log.md` (s11). Six townsfolk outside `Game.enemies`; bumping talks (no turn), a second bump swaps; quest board `%` and bank `_` open on a bump like shopkeepers; at most 2 active quests from 3 notices; slay (living non-final uniques, brought onto the first new level at their depth) and fetch (a quest item placed at depth N); rewards gold plus a chance of a +1/+2 item, paid at the board; the bank keeps whole stacks and gold for the run.
- **Built:** 606ac25..e98bcdf, merged fa04b0b (2026-12-10; save 2.13, `migrate_town`). `classes/town.py`, `classes/quests.py`, `data/npcs.json`, `data/quests.json`.

## Phase 7 — Balance, Polish, Release

### Chunk 21 part 9 — Mage balance (s24)

- **Built:** `6cbb3cb`. Mage recovers an extra 0.1 mana per player turn. Evocation adds 1.5 spell power
  per rank, rounded down. The changes apply to current and saved characters.
- **Verified:** 18 of 24 Mage trials reached depth 8 from the starting kit within 12,000 turns, up from 2
  on the same seeds. In the standard 540 paired slices, Mage deaths fell from 15 to 10. Outcomes for the
  other classes matched the pre-change runs. The refreshed baseline is in the same commit. Chunk 21 is complete.

### Chunk 21 part 8 — Borg stalls (s23)

- **Built:** `39a510b`. Shopkeeper tiles block routes through the dungeon. A borg that loses sight of a
  monster while closing in makes one attempt to reach the tile where it last saw the monster.
- **Verified:** 1577 tests passed. Mage depth-1 slices for seeds 57 and 187 reached depth 3 in 1703 and
  3071 turns. The 540-slice balance check passed (z +1.4).

### Chunk 21 part 7 — Mind Flayer spell kit (s22)

- **Built:** `d550676`. Newly spawned Mind Flayers cast Magic Missile on a 12-mana pool. Updated the balance
  baseline. Deaths to Mind Flayers fell from 12 to 2 and total deaths from 37 to 18 in 320 paired slices
  starting at depths 12–15. Full `check` passed at z −1.4 against the previous baseline. Details in
  `docs/decisions-log.md` (s22).

### Chunk 21 part 6 — ranged sight, Sir Corvin, Arcane Sentinel, crypt Liches (s17)
- Four parallel lanes. **Ranged:** monsters shoot only with their own line of sight (they may stand beyond the
  player's); the borg keeps moving instead of resting under fire: Mage depth-1 deaths 12 → 0 of 200 (6a71063,
  cc9cc1d, 193a114). **Sir Corvin:** no regeneration, strength 75: depths 8-11 deaths 41 → 31, Corvin 12 → 0
  (e6b6a58). **Arcane Sentinel:** no Frost Ray, fixed 6 mana: Sentinel kills 12 → 2 of 800 (00ed33e, 893c573).
  **Sepulchre Warden** (CR 5.5 undead): crypt Lich share at depths 10-11 44% → 31% (b4ee6e8). Combined check z
  -2.5, baseline updated. Details: `docs/decisions-log.md` (s17).

### Chunk 21 part 5 — the Lich wall and the Mage lag (s15)
- Two parallel lanes. **Lich:** Frost Ray did 74% of its damage (~60 per fight vs 2-11 for CR peers); now
  fireball and healing on a fixed 20 mana (new monster field `mana`), no Frost Ray: slice deaths at depths 8-11
  186 → 101, Lich kills 120 → 31 (052bdb9, 38e26da). **Mage:** bot casting fixes (line check, mana potions,
  Blink escape) and a new spell Mage Armour (`ward` effect) the Mage starts with: mean 6.67 → 7.68, median 8 → 9,
  depth-1 deaths 43 → 26 over 240 paired runs (5b4bda7..2739898). Baseline edc4860. Release sweep: median 9,
  mean 9.38, Lich 18 of 120 deaths. Details: `docs/decisions-log.md` (s15).

### Chunk 21 — Balance pass and simulation harness (parts 1–4)
- **Goal:** A tunable, measurable difficulty curve.
- **Files:** new `tools/simulate.py` (headless bot runs using auto-explore + fight + descend), `data/*.json`.
- **Changes:**
  - Record depth reached, cause of death and turns per level across N seeded runs.
  - Tune XP curve, monster scaling (`_make_enemy`), item drop rates, hunger rate and shop prices until a median bot reaches mid-depth and dies there.
- **Tests:** The simulator runs a short seeded game to completion without exceptions.
- **Found (2026-12-10; fixed in part 2):** the CR formula in `_make_enemy_from_template` explodes deep down: a CR 10 monster on level 20 has about 1300 HP and strength about 540 (hits for ~270), against a final boss with fixed 600 HP and strength 80. Levels 12-20 only spawn such monsters since chunk 9.
- **Part 1 done (2026-12-10, 31ad0ca, 07f9310):** `tools/simulate.py` (probes `runs`, `duel`, `levels`, `shops`,
  `altar`, `skills`, `spells`; `python tools/simulate.py all`); 08ed01a made `update_fov` scan only the player's room
  and doorway reach (85% of bot time; same result, tested). Bot: explores, fights, rests, eats, quaffs, casts, shoots,
  picks up and equips by a simple score, spends skill points; never shops, prays or forges; knows true item names.
- **Findings (30 bot runs, 6 per class, 20k-turn cap, seeds 1-6):**
  - **Food is the top killer:** starvation 16 of 30 deaths, every run ends with no food. A Food Ration is 500
    turns, a level gives about 0.6 food items, bots spend 330 turns per level early and 700-1400 from depth 8.
  - **Wall at depths 7-12:** median depth 7 (Mage) to 11 (Ranger); none past 12. Character level stalls at 12-13
    (XP needed x1.5 per level). Duels with the starting kit at level depth+3: about 50% won at depth 5, 0% from 8.
    Monster median HP 260 at depth 8, 550 at 12, 1290 at 20. Monster deaths: Lich, Arcane Sentinel.
  - **Shields reach rank 10 for every class, the Mage included** (practice on every attack against a shield
    bearer); weapon skills 6-10, Evocation/Restoration 10 by depth 10. Skill gain is too fast.
  - **Starting gold (10-40) buys almost nothing:** cheapest at depth 1: Armorer 50, Magic Shop 30-50, Alchemist
    25-40, Temple services 30-150; only General Store and Weaponsmith items fit.
  - Altar: 50% blessing at piety 0, 86% at max 10; a prayer costs 3, a sacrifice gives 1 per 50 gold (max 4).
    Forge: 3 uses, +0 to +3 for a median 300 gold, may end at -1.
  - Levels: 22-26 monsters per level at every depth, traps 3.5 (depth 1) to 11 (depth 20), locked vaults 0-0.7
    per level, a dungeon shop on about 1 level in 10.
  - Cleric: all 6 runs hit the 20k-turn cap at depth 10-12 (not looked into; self-heal stalemates?). Bots leave
    1.5-3 levels per run without finding the stair within 2500 turns (not looked into).
- **Part 2 first pass (2026-12-10, 8c50cfb):** monster stats from CR alone, food x3 and on 75% of levels,
  35 practice per rank step, Shields only on a block, starting gold 50-80, the bot clears found traps in its way
  (the "no stair" levels and the Cleric turn caps were the bot stopping at a found trap). Final sweep (50 runs,
  10 per class, seeds 1-10): median depth 14 (Mage) to 19.5 (Cleric), boss slain 9 of 50, starvation 5,
  Shields 3-7.5 (Cleric 10), clvl 15-16 at the end. Duels with the starting kit: 100% to depth 3, 45-100% at 8,
  0-30% at 12. Details and the formula reasons: `docs/decisions-log.md` (s9).
- **Part 3 (2026-12-10, session 10):** extra deep monster scaling alone did not move deaths (sweeps 1-3 stayed at
  d13-16). Instrumented runs showed monster melee never landed past depth 1: found gear drew any of the 20
  materials at any depth (Adamantine on level 1), and every worn slot (rings and amulets too) added its full
  material power to defense (defense 100 at depth 3 against monster attack scores of 7-60); only casters hurt
  the bot. Fixes (user chose both): loot materials follow depth, armour defense weighted by slot, monster
  fighting skill (`monster_skill_per_cr`), deep scaling, the borg casts bolts at adjacent foes. Final sweep (50
  runs, 10 per class, 40k-turn cap, no run capped): median death depth Warrior 9.5, Ranger 10.5, Rogue 9,
  Cleric 9, Mage 6.5; deepest 13; Shields 2-6; melee monsters kill again. Numbers and reasons:
  `docs/decisions-log.md` (s10).
- **Findings after part 3:** the Mage lags (median 6.5, deaths at d2-d9); overall median 9 is a little
  shallow of 10-12; 1 depth-1 death in 50; Old Mother Silkweave and Sir Corvin (out-of-depth uniques) are
  frequent killers. Sweep: `python tools/simulate.py runs --classes X --seed 1 --runs 5 --max-turns 40000`
  plus `--seed 6`, ten processes (~20 min).
- **Phase 6 made the bot shallower (s11, first for part 4):** same seeds (`runs --runs 12 --seed 100`, one
  process per class), median death depth W/R/M/Rg/C: base 2d80666 9.5/7/7/8/10.5; chunk 18 alone 9/8/2/8/8.5;
  19 alone 7/8.5/6/8.5/9; 20 alone 8/9/7.5/8/9.5; all three merged (e1b7357) 6/6/6/6/8.5, 13 of 60 deaths at
  d1-3, top killers Arcane Sentinel 13 (ranged, never sleeps; open cave sight at d4-7), Sir Corvin 9. Each
  chunk costs at most ~1 depth alone; together they compound (caves + awake stair arrivals + potion-drinking,
  armoured humanoids). Levers: caves weight or `sight_radius` in 4-7, drop caves from 8-11 (no animals in the
  CR pool at 9-11, so no bias there), stair-arrival spawns asleep or idle, `MONSTER_QUAFF_CHANCE`. Also
  unchecked: Cleric (-1.5 on chunk 18), vault levels since guards sleep, maze danger.
- **The borg (2026-12-10, 8c50cfb):** the bot is now `classes/borg.py`, played in the game with Ctrl+B
  (Angband-style; run record marked `borg_used`, save 2.10). Later ideas: the borg shopping, praying, using
  Identify on purpose, a speed option.
- **Part 4 (2026-12-10/11, session 12):** the s11 "Phase 6 made the bot shallower" was mostly noise: the borg
  remembered items by `id()`, so seeded runs weren't reproducible (fixed, b11419f). Reproducible, pre-Phase-6
  median 8 (mean 7.59) vs 7.03/7.61 after; only the Mage lost (6.5 -> 5.2). Adopted: caves `sight_radius` 7 -> 9
  (cave archers shot from out of view; depth 4-7 deaths 41 -> 21 of 120), `UNIQUE_MAX_OUT_OF_DEPTH` 2.5 -> 1.5
  (depth 1-3 deaths 20 -> 11), the borg clears a found trap on the way to the stair (every starvation death). Final
  240 runs: median 9, mean 8.62, depth 1-3 deaths 36 -> 19, no starvation. No effect: stair arrivals sleeping
  (already idle), quaff chance, crypt weights, Lich CR, fewer caves, unique chance. Merged 424bcb2/f5d58b8 via the
  merge 4301471; sweeps and commands in [balance-s12.md](balance-s12.md).
- **Faster measuring (s12, user asked):** depth slices and `simulate.py check` (6cbe371, fecb5c2): a character
  calibrated to full runs (level `slice_level_for_depth`, every slot in depth material with `slice_enchantment`,
  class skills to 6 (Evocation 10), 3 Health Potions) starts on depth N and plays 2 levels; 5 classes x 9 depths x
  12 seeds in about a minute, compared seed by seed with `tools/balance_baseline.json` by McNemar's sign test.
  Validated: two neutral RNG shifts z 0.3-0.6, reverting the part 4 fixes z 3.9 (fails). `update_fov` caches the
  last visible set (58ca049, same output, bot runs ~1.5x faster).

### Chunk 22 — Seeds and reproducibility
- **Goal:** Runs can be shared and bugs reproduced.
- **Changes:** one seeded `random.Random` per run replacing module-level `random` calls; the seed on the
  character sheet and in the morgue file; a seed prompt on the new-game screen.
- **Tests:** the same seed produces identical first-level maps and spawns.
- **Decisions (2026-12-10, s12):** `docs/decisions-log.md` (s12). `classes/rng.py` behind a `random`-shaped
  module (the diff is import lines); levels seeded per depth; RNG state saved; old saves show the seed as
  unknown; data loaders sorted.
- **Built:** 6ca0ec4..28a167a, merged 2063c1b (save 2.14, `migrate_seed`). Two processes with the same seed play
  the same run (`tests/test_rng.py`); lead fix b11419f made bot runs independent of memory layout.

### Chunk 23 — UX polish
- **Goal:** Friendly for new players.
- **Changes:** examine key, confirmations for dangerous actions, auto-pickup options, colour-coded monster
  health, a "more" prompt, help generated from `keybindings.json`, optional tutorial hints; play-test fixes
  (`f` with nothing in sight, own glyphs for food, herbs, scrolls).
- **Tests:** help text from keybindings, the auto-pickup filter.
- **Decisions (2026-12-10, s12):** `docs/decisions-log.md` (s12). Options in `options.json`, not the save; the
  harness plays with fixed options; scrolls and books share `?` (books cyan).
- **Built:** 35e8a44..6f93705, merged 5418418. `classes/options.py`, `classes/item_info.py`, `classes/hints.py`.

### Chunk 24 — Release hardening
- **Goal:** It runs everywhere and doesn't lose saves.
- **Changes:** atomic save writes, a crash handler with an emergency save and traceback log, terminal resize,
  `pyproject.toml` entry point, CHANGELOG; the tagged release is still open (backlog).
- **Decisions (2026-12-10, s12):** `docs/decisions-log.md` (s12). The crash save is its own file (slot -1); version
  `0.1.0.dev0`; saves stay relative to the working folder; minimum terminal 40x10.
- **Built:** 61402de..93c4c17, merged 56e658e. Checked on Linux: fresh clone, `pip install .`, `progue` in a pty
  (Python 3.10 and 3.12), a forced crash leaves a save that loads from the menu.
- **s13-s14 additions:** options (s13), then saves, morgues and scores (s14) in one per-user folder
  (`classes/paths.py`), old files in the working folder moved in on start; `progue --uninstall` and `--data-dir`.
  Checked in a scratch venv: `pip install`, the move (and a name clash left in place, scores merged), the menu
  showing the notes, `--uninstall` (no → nothing removed; yes → folder deleted, package gone). Decisions:
  `docs/decisions-log.md` (s14). Commit: the s14 wrap commit.
- **Released v0.1.0 (s15):** version 0.1.0, CHANGELOG section, CI on `v*` tags (`.github/workflows/test.yml`:
  install, `progue --data-dir`, tests on Linux/Windows/macOS, latest Python, Windows 3.14; aa2201e, ad015bb), test fixes
  for Python 3.10, macOS and Windows (test-only: case-insensitive disk, `/var` link, 8.3 temp names, path
  separators, the Windows uninstall path), fresh clone checked in a venv; CI green on all three. Tag `v0.1.0`, GitHub release with hand-written notes.

- **Loose ends closed (s16):** Manage Saves lists the crash save and deletes it with `c`
  (`pRoguelike.deletable_save`); the quit prompt goes through `Game.ask_confirm`, so the main loop redraws it
  after a resize (it had its own blocking key loop). The manual Windows `resize_term(0, 0)` check is dropped
  (s13: no manual Windows testing). Decisions: `docs/decisions-log.md` (s16). Commit: the s16 wrap commit.
### Chunk 23 loose ends (s14)
- Floor gold (1-3 piles per level, `floor_gold` in `data/game.json`; gold auto-pickup now has something to do),
  auto-explore's built-in default `z` like `keybindings.json`, the dead `pRoguelike.draw()` removed. `check` z +0.4.
  Decisions: `docs/decisions-log.md` (s14). Commit: the s14 wrap commit.

### Chunk 23 loose ends (s18)
- Speed options: the options screen's walking speed had no letter (digits typed blind) and lived on `Game`, so it
  reset each game. Now `e` walking speed and `f` borg speed (new; was the fixed `BORG_FRAME_MS` 40) open a number
  prompt (0-1000 ms, Enter sets, Esc cancels), shown on the screen, saved in `options.json` (`Options.walk_speed`,
  `borg_speed`); the debug menu's `w`/`p` walk-speed keys are removed. Decisions: `docs/decisions-log.md` (s18).
  Commit: the s18 wrap commit.

## Phase 8 — Pacing and the Wider World

### Chunk 25 — XP by relative level

- **Built in `f4bf59e`.** Monster awards scale by monster level divided by player level. Exact fractional XP
  carries over between kills and through saves. Old saves retain their progress toward the next level.
- The first threshold is 460 XP and each subsequent threshold costs 500 more. A 30-run sweep put median
  character level within one of depth + 1 through depth 10. A level-6 character earns 1⅔ XP for a level-1
  Giant Rat with a base award of 10.

### Chunk 26 — Smaller, more meaningful level-ups

- **Built in `f4bf59e`.** The player picks two different stats each level. Level-ups grant Constitution-based
  HP, preserve the current HP deficit, and increase speed every fourth level. Saves retain pending choices.
- Slower progression is paired with slower combat-stat growth above CR 1. The 30-run sweep had median death depth 11
  against the release reference of 9. The updated balance baseline passes `check`.

### Chunk 27 — Dark rooms deeper down

- **Built in `f4bf59e`.** From depth 5, room darkness limits sight to the corridor radius. The chance grows
  with depth. Cave sight overrides the room rule, and older saves keep their rooms lit.
- A paired 12-seed exploration benchmark cleared every map. Median paired travel increased by 19.5, 7, 66,
  51.5 and 39.5 turns at depths 9, 11, 13, 16 and 19, respectively.

### Chunk 28 — A town that looks like a town

- **Built in `f4bf59e`.** Millhaven has closed buildings, shops and counters, a tavern, a market square, a
  bridged stream and a south gate. Townsfolk wander outside. Verified service access and the gate, and checked
  the terminal views at 80×24 and 100×30.

### Chunk 29 — Overworld

- **Built in `f4bf59e`.** Runs begin on the 140×40 Millhaven Valley map. Locations come from data and each
  dungeon keeps its own levels. Walking and `J` fast travel advance hunger and can produce encounters.
- Verified town and dungeon round trips, arrival on the correct world tile, save migration and persistence,
  fast-travel interruption, a second data-defined dungeon, and the borg reaching depth 1. The artifact still
  wins the run when carried into Millhaven.

## Borg follow-up

### Chunk 30 — Borg shopping, prayer and Identify

- **Built in `45a45cc`.** In town and at discovered dungeon shops, the borg buys supplies and known upgrades,
  sells superseded gear, and pays for useful temple services. At explored altars it sacrifices superseded gear
  if the offerings can raise its blessing chance to at least 80%, then prays. It spends known Identify scrolls
  on unknown inventory items, favoring larger stacks.
- Tests cover normal borg turns, stock and prices, found traps, piety and altar limits, and multi-page Identify
  choices. All 1600 tests pass. The 540-slice balance check found three new Mage survivals and no new deaths.

## Monster spawning

### Chunk 31 — Configurable dungeon respawns behind cover

- **Built in `bf7d099`.** `data/game.json` sets the same respawn interval and chance for time spent on
  and away from a dungeon level. Defaults are 100 turns and 40%, while chance 0 disables replenishment.
  Returns still get up to three rolls.
- Monster placement uses current geometric line of sight. This covers stairs, fallback floor, pack mates,
  new levels, encounters and summons. See the decisions log for session 26.
- 1611 tests and 12 subtests passed. A 320-level generation check covered 64 boss arenas. The 540-slice
  balance check passed with 6 new deaths and 15 new survivals (z = -2.0). Strict Pyright diagnostics
  matched the previous tree.

## Overworld expansion

### Chunk 32 — Valley geography, towns, dungeons and travel

- **Built in `a611036`.** The scrolling valley has mountain passes, forest, a winding river, a lake,
  marshes and dunes. Mountains are the only overworld barriers, and trees are walkable in towns.
- Added Eldercross, Saltmere and Ridgewatch with their own layouts and floor items, and four themed side
  dungeons with individual depth limits. Save version 2.18 carries visits and the revised map forward.
- `J` opens local services in town and discovered world destinations on the overworld. Tab switches
  between the lists in town. Travel advances the usual turns and takes the player through the town gate.
- Verified routes to every site, town and dungeon transitions, older save migration, and menu rendering
  at 40×10 and 80×24. The isolated commit passed 1618 tests, 28 subtests, and the 540-slice balance check.
  Strict Pyright matched the previous tree's 20 diagnostics.

## Equipment and dungeon replay

### Chunk 34 — Composite equipment and artifacts

- **Built in `e684531`.** Equipment uses a base template, a depth-scaled material, and optional physical
  modifications and magical enchantments. Added 38 base items, 16 materials, 24 modifications and enchantments,
  and 16 artifacts. Added equipment effects to melee, missiles, thrown weapons, and worn recovery.
- Artifacts appear in vaults and at side-dungeon finales. Save format 2.19 tracks cache placements, gear effects,
  pre-generated monster drops, and active burns and chills. Older gear keeps its existing bonuses and curses.
- The 540-slice balance check passed against the previous baseline with 39 new deaths and 19 new survivals
  (z = +2.6). The updated baseline reproduced all 540 outcomes. All 1634 tests and 72 subtests pass.
  Strict Pyright has the same 20 diagnostics as before.

### Chunk 36 — Optional dungeon regeneration

- **Built in `e684531`.** `=` then `g` enables fresh layouts, enemies, and loot each time you enter a dungeon
  floor. Persistent levels remain the default. The option keeps fetch quests obtainable when a floor is discarded.

## Seeded valleys and magic items

### Chunk 33 — Seeded overworld generation

- **Built in `0f4e622`.** `data/game.json` configures dimensions and site counts. New worlds keep Millhaven and the Hollow King's
  Crypt, and paths reach every site without passing through another site. Additional sites reuse authored maps
  and dungeon rules and have separate discoveries and visits.
- Save version 2.20 stores the exact terrain and location registry. Older runs keep the authored valley.
  Verified 100 generated worlds across four configurations and crossed, resized, saved, and revisited a
  256×120 world using normal movement and fast travel.

### Chunk 35 — Audit all magic items

- **Built in `0f4e622`.** Tested magical equipment effects, named artifacts, potions, scrolls, trophies, and spellbooks through
  the relevant equip, use, throw, study, and cast actions. Added effects to named equipment and trophies,
  wired Light, Detect Magic, and haste, and corrected Poison Cloud's resistance and item descriptions.
- Stronger consumables and spellbooks enter the random loot pool at configured depths. Save version 2.20
  retains temporary boosts and banked enemy energy.
- The 540-slice comparison with the old baseline passed with 7 new deaths and 5 new survivals (z = +0.6).
  The refreshed baseline reproduced all 540 outcomes. The combined suite passed 1650 tests and 221 subtests.

## Recall and borg magic use

### Chunk 37 — Recall, Booksellers, and borg travel

- **Built in `3adc52d`.** Every town has a Bookseller with five Scrolls of Recall at a base price of 10 gold.
  Reading one in a dungeon sends the player to the nearest town. Reading one outside a dungeon returns the
  player to the up stair on the last dungeon floor they left. Save version 2.21 keeps that destination and
  adds the Bookseller to older town saves.
- The borg buys and uses Recall, studies usable spellbooks, and chooses magic and equipment based on the
  situation. It uses known restorative, temporary boost, and utility items, and checks ammunition when
  choosing a launcher. The exploration time limit applies to balance simulations. Opening a door counts as
  progress on the way to the town gate or down stairs.
- Replayed the affected save from depth 10 to 11 with the same borg instance and an expired exploration timer.
  All 1674 tests and 227 subtests passed. The 540-slice balance check passed with 13 new deaths and 24 new
  survivals against the existing baseline (z = -1.8). Strict Pyright matched the previous tree's 20 diagnostics.

### Chunk 38 — Borg equipment choices

- **Built in `f4f7c8b`.** The borg combines material power, base gear stats, visible physical modifications,
  and known enchantments. It estimates weapon damage per action, including skills, hit chance, and affix
  effects. Armour comparisons account for AC, defense, and recovery. Launcher choices use compatible projectiles.
- Dual wielding compares main-hand, off-hand, and shield combinations. At a counter, the borg picks the
  largest affordable gear upgrade in stock and keeps tradeoff pieces whose effects or duration it would lose.
- All 1681 tests and 227 subtests passed. The 540-slice balance check passed with 12 new deaths and 24 new
  survivals against the existing baseline (z = -2.0). Strict Pyright reported no new diagnostics.

## Inventory

### Chunk 39 — Inventory categories, filters, and sorting

- **Built in `b593889`.** The inventory, examine, and drop screens share category filters and sort by
  category, visible name, or stack size. Item letters match the displayed page after filtering or resizing.
- Verified the inventory and drop flow in a 40×10 curses terminal. All 1687 tests, 241 subtests, and the
  540-slice balance check passed. Strict Pyright diagnostics matched the previous tree.

## Graphical tiles

### Chunk 40 — Share the map presentation rules

- **Built in `ca4bc05`.** Curses draws from the shared map view for the overworld, towns and dungeons. The view
  carries semantic tile IDs, glyphs and display styles for the viewport, with generic item appearances.
- All 1694 tests and 246 subtests passed. Tests cover map contexts, layer order, fog, invisibility, targeting,
  hidden item properties and seeded state. Strict Pyright passed for the changed files. All 300 compared terminal
  frames matched the previous renderer.

### Chunk 41 — Pilot the graphical window and u2/u3 artwork

- **Pilot built in `e46f49f`.** The pygame-ce window draws the shared map view and uses the existing input handler.
  Linux X11 and native Windows smoke tests covered resizing, sprite drawing, and keyboard controls.
- The owner selected 40 px after comparing four native sizes. The pilot keeps 24 px as a compact option and
  supports replacement tilesets through a versioned JSON manifest. See the
  style reference and first-release art plan (removed in session 43; see git history before that session).
- All 1702 tests and 269 subtests passed. Strict Pyright passed for the changed files. A custom manifest with
  a 52 px player sprite loaded through the pilot's command line and drew with transparency.

### Chunk 42 — Make the window a complete play option

- **Built in `322b7e5`.** The optional pygame-ce window uses `progue --graphics` and shares character
  creation, menu content, turns, save and load, and crash recovery with curses. It draws the layered map with
  the pilot tiles, supports external manifests, and asks for confirmation when the window closes during play.
- Resizing and animation polling share the gameplay loop. Letter selections in paged item, shop, bank and
  travel menus follow the available rows. Tests compare seeded turns and save payloads between displays.
- Ran the checkout and installed wheel on Linux X11 and the wheel with native Windows SDL. Both desktop drivers
  opened and resized a real window, completed Quick Start, saved, loaded, and quit normally. The Linux, Windows
  and macOS CI matrix exercises both the base install and the graphics extra.
- All 1,708 tests and 269 subtests passed with graphics installed. The base suite passed with 12 optional
  tests skipped. Strict Pyright passed for the changed Python code.

### Chunk 43 — Generate, validate and ship the tileset

- **Built in `f4aaa64`.** 51 tiles at 40 and 24 px in `tiles/default/` (packaged; 72 tile IDs, aliases share
  cells). Four batches were generated on u2's ComfyUI (pixel-sprite workflow, local-llm `cda31eb`, unchanged
  since `29a3308`), three seeds each, reviewed as contact sheets and on maps. The zombie was regenerated with a
  paler prompt for contrast on the slate floor. The pilot's seven tiles reproduced from their seeds.
- Fallbacks: monster name, `monster.family.<archetype>`, `monster`; other IDs drop their last dotted part
  (`dungeon.wall.<theme>` reaches `dungeon.wall`); then the glyph. The manifest's `underlays` put the context
  floor (or the counter, under a shopkeeper) beneath transparent terrain sprites. Herbs, unclassified equipment
  and other items keep glyphs; a spent fountain or herb bush is floor, as on the terminal.
- `tools/tiles/briefs.json` records the host, models and licences (Apache-2.0 and MIT) and every tile's IDs,
  prompt, seed and colour ramp; `tools/tiles/masters/` holds the accepted sources and `tilegen.py build`
  rebuilds the atlases byte for byte (tested when Pillow is present).
- Verified: valley, town, dungeon and every-tile frames at 40 and 24 px (`tools/tiles/review.py`); a wheel
  installed in a fresh venv and run from outside the checkout drew a save made without a display; a manifest
  with the floor, wall and player removed or broken fell back to glyphs with the rest drawn. Snapshot cost
  0.93 → 0.95 ms per 80×23 frame. 1,718 tests and 829 subtests passed with graphics and Pillow, 1,705 with
  13 skipped without. Strict Pyright passed for the changed code (18 older errors remain in untouched tests).
- **Follow-up (s42): shop signs.** After play-testing, the user found the one merchant sprite on every shop odd and
  chose a hanging sign per shop kind (over distinct keepers or building icons). Batch 5 in `briefs.json`
  (`shop_sign_<id>`, four seeds each on u2) gives `town.shopkeeper.<id>` and `dungeon.shopkeeper.<id>` for all
  seven kinds; `map_view` appends the shop's `kind_id` to a `$` that has a shop, and the generic merchant stays
  the fallback. 58 tiles now.

### Chunk 44 — Add installable data packs and save compatibility

- Discover packs in a per-user mods directory. Use a versioned manifest with a stable pack ID and version.
  Let users enable packs and set their load order. Use the same packs in the terminal and graphical window.
- Support additions and per-ID overrides for monsters, items, spells, and spawn tables. Resolve references after
  applying enabled packs in order and identify the pack, file, and record in validation and conflict reports.
  Document precedence so players can tell which definition a run will use.
- Record the ordered gameplay pack IDs and versions in new saves. Load older saves as base-game runs.
  When a required pack or compatible version is missing, identify it and preserve the save until the
  player can restore the required pack setup. Include a save migration if the format changes.
- Done when an example pack adds content and overrides existing records from outside the checkout, conflicting
  packs produce a predictable result with a diagnostic, and a seeded modded run survives a save/load round trip
  in either frontend. Tests also cover loading older saves and reporting a missing required pack.
- **Built in `6b9d535` and `ab0e548`.** `classes/data_packs.py` discovers packs in `<per-user folder>/mods/`
  (`pack.json` format 1: `id`, `version` MAJOR.MINOR.PATCH, `name`) and reads `mods.json` for the enabled
  IDs in load order. The main menu's **6) Mods** screen (`classes/mods_menu.py`) toggles packs and moves them
  earlier, and `progue --mods` prints the report. Both frontends share the menus.
- Packs merge over `data/` by record ID (`name`; `id` for spells; theme ID, special levels by theme, `bands`
  replaced whole). Every record keeps its pack, file and position. The report lists overrides and conflicts
  (later pack wins) and names the source of every error. Each record is built with the loaders' own builders and
  type-checked, and references are checked after merging. A pack with errors is dropped and the rest reload.
- The content in use is swapped in place (`install_*` in the loaders, everything built first). Saves 2.22 record
  `packs`. Loading switches to that setup or raises `MissingPacksError` naming the pack (the save is untouched,
  and a failed load restores the earlier content). Older saves are base-game runs, and kinds added by a newer
  compatible pack version get unidentified appearances on load.
- Example pack `examples/packs/ashen-wilds/` (new monster, potion, spell and book, theme and special level;
  Goblin and Dagger overrides); `docs/modding.md` is the player and author guide.
- Verified: 1,771 tests with pygame-ce (scratch venv), including terminal and graphical modded save/load,
  conflict order, missing and incompatible packs, and older saves. Strict Pyright was clean on the changed files.
  `simulate.py check` was identical to HEAD. An installed wheel loaded the example pack from a scratch
  `XDG_CONFIG_HOME`.

## Modding, cleanup and defaults (session 44)

### Chunk 45 — Add gameplay scripting for mods

- Choose a runtime that can ship on the supported desktop platforms. Let enabled packs declare scripts in
  their manifests and expose documented, versioned gameplay hooks. Start with item use and spell effects.
- Route effects and randomness through the same game actions and run RNG used by built-in content. Dispatch
  callbacks in pack order, keep persistent mod state scoped to its pack in the save, and report script errors
  with the pack and hook that produced them.
- Done when an example mod registers a new scripted effect, works in both frontends, and preserves its state
  through save and load. Tests cover callback order, seeded behavior, and a script error reported at the hook.
- **Built in `04c3208`.** Runtime: plain Python files from the pack (no new dependency, unsandboxed; the Mods
  screen and `progue --mods` mark "runs scripts"). `pack.json` gains `scripts` (ordered `.py` paths inside the
  pack) and `api` (1). `classes/scripting.py` runs each script in a fresh namespace and calls `register(api)`:
  `item_effect`, `spell_effect`, `on('item_used' | 'spell_cast')`. A load failure drops the pack. Records may
  name registered effects (validated; an unregistered consumable effect is now an error).
- `ScriptContext` gives `Creature` views, the run RNG, actions through game rules (`damage` applies
  resistances; `Game._script_kills` credits kills and handles the player's death) and `state`, saved per pack
  in `Game.mod_state` (save 2.23). Hooks run in load order, then registration order. A raising callback, or
  state that isn't JSON, is reported as `[Mod <pack>] <hook>:<effect> failed: ...` and the pack's state is
  rolled back; the item is still used up. Example: `examples/packs/ember-rites/` (Scroll of Cinders, Ember
  Tithe spell, an item counter). `tests/test_scripting.py` (28 tests) covers order, seeds, errors, saves and
  both frontends (curses loop and the pygame window on the dummy driver). `simulate.py check` identical to HEAD.

### Chunk 46 — Remove duplicate base item records

- One record per name in base data; pick the Siege Crossbow stats deliberately; a repeated base name is an
  error in `data_packs`; a data test checks item, monster, material and spell IDs are unique; new baseline.
- **Built in `8144b67`.** The second Ring/Band/Signet/Loop/Seal block in `rings.json` (identical copies) and
  the `missile_weapons.json` Siege Crossbow (2-8, range 10, the same as every other crossbow there) are gone.
  The kept Siege Crossbow is the expansion record (4-9, range 12, accuracy -1, 78 gold) at weight 8, the
  heaviest crossbow. Saves store equipment stats, so both old crossbows load unchanged
  (`tests/test_data_ids.py`). The check failed at depth 9 (-13, z -3.6); 40 fresh seeds at depth 9 gave 8/200
  deaths on both HEAD and the change, so the baseline was rewritten (HEAD itself had drifted to net -12).

### Chunk 47 — Make the graphical window the default

- `progue`, the launchers and `python pRoguelike.py` open the window; `--terminal` plays in curses;
  pygame-ce becomes a normal dependency; no pygame-ce or no display falls back to the terminal with a note.
- **Built in `6d3b712`.** `--graphics` stays as an alias; `--tile-size`/`--tileset` need no flag and are refused
  with `--terminal`. `run_graphics` returns a reason instead of exiting (`no_display_reason` for Linux without
  `DISPLAY`/`WAYLAND_DISPLAY`/`SDL_VIDEODRIVER`, pygame-ce missing, `pygame.error`); a bad tile option still
  exits with a message. The note goes first under the main menu. The `graphics` extra is an empty alias, and
  the release matrix installs `.` plus a check that `.[graphics]` still installs. Checked in a fresh venv:
  `pip install .` pulled pygame-ce 2.5.8, `progue` opened the window on Xvfb and quit with `4`; with no display,
  under a pty, it played in the terminal and showed the note. A dead `DISPLAY` (`:149`) first opened the window
  on the desktop's Wayland session (SDL falls back to the default socket), so `video_driver_for` now pins
  `x11` on Linux when only `DISPLAY` is set; the rerun fell back with "the window could not open (x11 not
  available)". Windows and macOS were checked in session 45 (`d25e56f`, run 49412309677 dispatched on
  main): the new CI step `tools/ci_window_check.py` goes through `run_graphics` and saw the window open with the
  `windows` driver (Python 3.14) and the `cocoa` driver (3.x); pygame-ce wheels installed on all three legs.
  The same run found `test_tile_assets` importing Pillow through `tilegen` on every leg; the transparency test
  now reads `briefs.json` itself (passes in a Pillow-free venv).

### Chunk 48 — Less resting for mana

- Mana regenerates three times as fast while resting (`rest_mana_multiplier`); the borg rests for mana only below
  a small reserve, to 80%, and never in town; health and mana regen gear stays in the drop pool; the balance
  check shrinks to 100 slices.
- **Built in `b1050bc`.** `rest_until_healed(mana_fraction=)`, `Borg.mana_reserve`/`low_mana`/`rest`,
  `needs_rest(mana=False)` in town. Mage time spent resting 60% → 35% of turns on 2 forced-descent seeds. The
  old 540-slice check read +6/-6 (z 0.0); new 100-slice baseline reproduces exactly. 1,842 tests passed.

### Chunk 49 — Health resting and Constitution regen

- The 3× rest multiplier also covers natural healing (`rest_regen_multiplier`); Constitution shortens the healing
  interval (`stat_effects.constitution_regen_cut`: 1 turn per 4 Con over 10, at most 3; floor 4 with First Aid).
- **Built in `3305f1b`.** Check +4/-2 (z +0.8), new 100-slice baseline. Resting share (2 seeds): Cleric 27% → 14%,
  Mage 35% → 32%, Warrior 19% → 17%. 1,846 tests passed.

### Fix — shifted symbol keys in the window (session 48)

- `?` (help), `@` (character sheet) and any other Shift+symbol binding did nothing in the pygame window: with
  SDL text input off, KEYDOWN's `unicode` is unshifted for symbols. **Fixed in `fc952cd`**: text input stays on
  from window creation; `TEXTINPUT` events are read only by text prompts. Test
  `test_shifted_symbols_reach_the_game`.

### Chunk 50 — Dungeon depth ranges, the seal, the borg's tour (session 49)

- **Built in `dfd23e5`.**

- Side dungeons cover random depth ranges (`side_depth_ranges`, spread over bands, 3-6 levels); you enter on the
  first depth. The Crypt's last stair is sealed until the seal shard at the bottom of every side dungeon is
  claimed (`cleared_dungeons`, save 2.24, older saves unsealed). The goal is told at the start and on the
  character screen. The borg leaves a conquered dungeon for the next, avoids one it fled twice, trains in the
  Crypt, fetches food, and opens locked doors on its way out.
- Bugs found on the tour runs and fixed: the gold Crown turned into 10,000 gold when picked up (`is_gold`); a
  monster could stand on the player's arrival stair of a restored level.
- Tours (seeded, borg from Millhaven, seal on): Mage seed 5 won at turn 46,582 and Cleric seed 7 at 76,802,
  each after all four side dungeons. Balance check +0/-0 (the harness counts side dungeons conquered).

## Generated world (session 50)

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

### Chunks 51-54 - Built (session 50, 2026-12-21)

- 51 `a3514ea`: `generate_overworld` simulates elevation, climate, drainage and rivers, then places sites on the home
  landmass (at most 240 steps from home) and roads. One-off sweep on the merged code: 166 worlds at five sizes, half
  with extreme settings, every site reachable on foot and by road. CPU: 140x40 0.05 s, 192x128 0.2 s, 320x224 0.6 s,
  512x512 2.3 s. Medium trips from home to a site: 18 to 173 steps, median about 57.
- 52 `4b83258`: the World step, `world_sizes` presets, `--world-size`, terrain rules, overworld costs independent of map
  area (`tests/test_large_world.py` counts cells), save 2.25 (no conversion; real 2.24 saves loaded). A 512x384 save is
  819 KB.
- 53 `178697c`: connected tiles, shores, ground under raised tiles, terminal punctuation. Review tool: `python -m
  tools.tiles.review OUT.png --world 192x128 --seed 2 --at 48,64`.
- 54: 37 masters from u2, pieces composed in `tools/tiles/process.py`, 32 colours. `python -m tools.tiles.tilegen scene
  OUT.png` draws a mock map.
- Merged with fixes: roads wander more, run on under the sites they reach, and river mouths carry no stray sand.
- Known: a bridge over the very end of a river shows a short stub of water on the far side. The balance check and the
  tests use the 140x40 world; players start on Medium (192x128).

### Chunk 55 - One art style for every place (session 51, 2026-12-21)

- Every tile goes through the coarse grid (20x20 at 40 px, 24x24 at 24 px) and the one 32-colour `PALETTE` of
  `tools/tiles/process.py`; the older `terrain` and `sprite` kinds are gone. New kinds: `blocks` (walls, paving, boards)
  and `counter`. An asset may borrow another's picture with `master` (six theme walls do).
- The player and monsters use the overworld figures everywhere; nine masters were dropped. New art from u2 for
  doors, stairs, gate, board, every sign, townsfolk, shopkeeper, zombie, Hollow King, features and items.
- Looked at in all seven themes, a town and the overworld.
- `tests/test_tile_assets.py` checks grid, palette and opacity for every tile, and that every theme has its own wall.

### Chunk 56 - Prune the tests (session 51, 2026-12-21)

- 2,074 tests to 1,643, about 2,700 lines fewer. Gone: restated constants and defaults, delegation, weaker duplicates,
  tests that could not fail; near-identical inputs became tables. Every save-migration test stays.
- Evidence: 1,374 of 1,781 test functions ran no branch of their own. After pruning, 22 of 22,003 covered branches are
  lost, 8 of them in `Game.check_collisions`, which only tests called.
- 29 deliberate faults in the code behind the removed tests: 26 caught at once and one by a file left out of that run.
  One was a real loss (floor gold reaching the purse; its test is back), one an older gap (the shout, below).
- Known gaps, older than this chunk: nothing checks that a monster's shout is heard, or that an enemy opening a door
  clears the flow field;
  `test_game_drops_follow_the_level` only tries level 1. Dead code seen: `Game.check_collisions`,
  `MapGenerator.has_tension_room`.

### Chunk 57 - Skills from 0 to 1000

- **Goal:** every skill is a value from 0 to 1000 and rises a point at a time. Learning keeps its present pace.
- **Files:** `data/skills.json`, `classes/skill_system.py`, `classes/ecs.py`, `classes/class_loader.py`, `data/classes.json`,
  `classes/renderer.py` (skill screen), `classes/borg.py`, `classes/save_manager.py`, `tools/simulate.py`.
- **Design:**
  - One old rank is 100 points. Effects read `value / 100` as a fraction, so every `*_per_rank` number keeps its meaning and
    every point counts. Between old ranks this is up to one rank stronger than before, so expect a small upward balance shift.
    Integer hooks (`regen_interval`, `spell_power_bonus`) still round; `can_dual_wield` needs 100.
  - Practice for one point is a hundredth of the old rank's cost: `progress_per_rank / 100 * (value // 100 + 1) * aptitude`.
  - Training points: 20 a level instead of 2. A purchase adds 10 to a skill for the old price of a rank, so 100 points of
    skill cost what a rank did, on the new scale.
  - No cap on the total. Time and aptitude are the limit, so any character may learn anything.
  - Titles by value: Novice 0, Apprentice 200, Journeyman 400, Adept 600, Expert 800, Master 900, Grandmaster 1000.
  - A message at every 10 points and at each title, not at every point. The screen shows value, title, bar and effect.
- **Saves and packs:** a migration turns rank `r` with its progress into `100 * r` plus the earned fraction, and multiplies
  unspent points by 10. A pack class that still gives ranks (1-10) is read as ranks; new data uses `skill_values`.
- **Done when:** at each multiple of 100 every hook gives exactly the old rank's effect, and so does the cost of getting
  there; a real 2.25 save loads, keeping its partial progress; the balance shift is explained and baselined.
- **Built:** 66eb8b5..e5448c8, baseline 49fd9bf (2026-12-22, session 53). Practice cost matches the exact count at every hundred
  for 9 aptitudes; three real 2.25 saves loaded with partial practice kept. Balance check +3/-5 at whole hundreds (z -0.7); starting half a rank
  up, 210 paired slices went from 35 deaths to 26, the expected gain from every point counting.

### Chunk 62 - One system for status effects

- **Goal:** spells, psionics, perks and monsters share timed effects instead of special cases.
- **Files:** `classes/systems/`, `classes/ecs.py`, `data/status.json`, `classes/spell_system.py`, `classes/save_manager.py`.
- **Design:** data-driven effects with duration, stacking rule, resistance, tick and end message: stun, sleep, fear, charm,
  confuse, slow, haste, root, bleed, burn, chill, blind, silence, invisible, regenerate, shielded. Poison and stat boosts move
  onto it. Bosses resist loss of control and gain brief immunity after it, so no chain of stuns is a win.
- **Done when:** old poison and boosts behave exactly as before, each effect works on both the player and monsters, and the
  sidebar shows what is active.
- **Built:** 42ead09..fb1c471, merged f6b4e28 (2026-12-22, session 53). `classes/effects.py`, `data/effects.json`. Balance +0/-0 before and
  after merging 57. 42 seeds of 250 borg decisions matched the old code in state, messages and RNG; 42 real 2.25 saves load the same. Open for
  chunk 64: an effect a monster puts on itself lasts a turn less than stated (as boosts always did); silence doesn't block scrolls.

### Chunk 58 - Learn from challenges, and new skills

- **Needs:** 57.
- **Goal:** what you attempt decides what you learn, as in Ultima Online, and more of play trains something.
- **Design:** each attempt has a difficulty from 0 to 1000 (monster CR, lock depth, spell level). Gain is best near your own
  value, falls to nothing when the task is far too easy, and is small when it is hopeless. Failure teaches too.
  New skills, each with an effect in code: Unarmed, Light Armour, Heavy Armour, Dodging, Perception (secret doors, traps,
  ambushes), Meditation (mana), Bartering (prices), Item Lore (identify by handling), Tracking (shows nearby creatures by
  kind), Survival (travel hunger, foraging, camp safety). Crafting, taming and psionic skills come with their chunks.
- **Guard against grinding:** the same target or the same lock teaches less each time; summoned creatures teach nothing.
- **Done when:** a simulated full run reaches the Crypt's bottom with its main skills at about 600-800 and second ones at
  300-500 (today: rank 6 for most, 10 for Evocation), 1000 takes devotion to one skill or the Rift (chunk 89), and hitting a trivial monster 500 times raises nothing.
- **Built:** 2bc4d64..bf73715, merged f8a13cf (2026-12-22, session 53). `python tools/simulate.py pace` measures the bar: at the Crypt's bottom main
  skills reach 680-810 and second ones mostly 300-600 (Tracking and Perception 200-250 outside the Ranger). Rogue Stealth (310) and
  Cleric Restoration (212) need skill points to reach 680. Six real full runs ended with main skills at 700-836. "Rank 6 for most" above was
  stale: real runs under the old rule ended with 2-4 skills at 1000. Not done: Perception has no secret doors to find (the game has
  none); ranged attacks on you train no defence.

### Chunk 60 - Backgrounds, traits and a full character sheet

- **Needs:** 57.
- **Goal:** two characters of one class start and play differently.
- **Design:** character creation adds a background (Farmhand, Deserter, Scribe, Smuggler, Temple Orphan, Miner, Hedge Witch,
  Minstrel: starting skills, an item, a contact in town) and up to two traits with a drawback each (Night Eyes, Glass Jaw,
  Iron Stomach, Haunted, Quick Study, Bad Luck). Data in `data/backgrounds.json` and `data/traits.json`.
  The `@` screen gets pages: attributes, skills, perks, effects and where each bonus comes from, deeds.
- **Done when:** quick start still takes no extra key, old saves load with "no background", and every number on the sheet
  matches the value combat uses (tested from one source, not recomputed).
- **Built:** a6ca436..2bae736, 4fd595c (2026-12-22, session 53). `classes/backgrounds.py`, `classes/bonuses.py` (append a provider and combat and the
  sheet both count it), `classes/character_values.py`, `classes/character_sheet.py`. Balance +0/-0; the sheet's numbers are tested against real
  blows, shots, sight and healing over 24 characters. Open for chunk 90: how strong the traits are is unmeasured, and the borg's gear
  scoring ignores them.

### Chunk 61 - Trainers and masteries

- **Needs:** 58, 59.
- **Goal:** gold and goals for a mid-game character.
- **Design:** trainers in towns raise a skill for gold, up to 400, each town teaching different ones; skill books found deeper
  give one-time gains above that. At level 10 a character picks a mastery that joins two skills: Spellblade, Warden, Shadow
  Archer, Battle Priest, Duelist, Beastmaster, Artificer, Mindblade (the last three open when their skills exist).
- **Done when:** training prices keep gold scarce in the simulator, and each mastery has three working abilities.
- **Built:** part 1 b0720e4..7ffba82, part 2 ad5b6ba..259d144 merged f462a4c, trainer sprites 1035182 merged with 76dd33d (2026-12-22, session 53). Nine
  trainers, 26 Treatises, five masteries with 15 abilities. Beastmaster, Artificer and Mindblade wait for their skills. The balance measurements still
  open are part of chunk 59 ([perk-balance.md](perk-balance.md)).

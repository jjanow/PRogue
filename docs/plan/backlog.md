# Backlog: open chunks

The chunks still to do, moved out of PLAN.md (2026-12-09); PLAN.md lists the next ones in order. Chunk numbers never
change: grep `^### Chunk 10 ` here. Finished chunks are in [done.md](done.md). Each chunk lists its goal, the files it
touches, its tests, the docs to update and a "done when" bar.

This plan breaks the remaining work into chunks, each about one commit (or a small PR), ordered so that every chunk builds only on chunks before it. Each chunk lists its goal, the files it touches, its tests, the docs to update and a "done when" bar.

**Acceptance criteria that apply to every chunk** (they are left out of each chunk below):

- `python -m pytest tests/` is green, and new functions and methods have tests in `tests/` that mirror `classes/`.
- Code passes pyright strict, like the rest of the codebase.
- `AGENTS.md` is updated as its maintenance rules require (new files go in "Other Key Classes", new data goes in "Data Files", new fields go in "Adding Content", architecture changes go in "ECS Architecture" or "Game Object").
- `README.md` controls and mechanics reflect any player-visible change.
- Any new persistent state round-trips through `save_manager` (save → load → equal), and older saves load through the existing `version` check.
- New content stays data-driven: if a feature can be expressed in `data/` JSON, it is.

## Phase 1 — Close the Core Loop

All Phase 1 chunks are done (done.md).

---

## Phase 2 — Shared Infrastructure

All Phase 2 chunks are done (done.md).

These are the building blocks that several later systems depend on. Build them once, before the features that use them.

---

## Phase 3 — Combat Depth

Chunks 7, 8 and 9 are done (done.md).

---

## Phase 4 — Items and Economy

Chunks 10, 12, 13 and 14 are done (done.md).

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
- **Found in play-test (2026-12-10):** with no melee weapon equipped, `CombatSystem.combat` bashes with the equipped missile weapon at its full damage, and `Entity.damage` adds the missile weapon's bonus to the melee attack score.
- **Decisions (branch `chunk-15`):**
  - Rules live in `classes/stat_effects.py` as module constants (pure functions); Appearance pricing is data in `data/shops.json` `pricing`. Every effect is neutral, with no random roll, at stat 10, except the sleep range. No new saved state, `SAVE_VERSION` stays 2.7.
  - **Perception:** corridor sight radius `clamp(3 + (Per-10)//4, 2, 5)` (3 at 10, 4 at 14, 5 at 18, 2 at 6 or lower); from inside a room corridor tiles are seen one less (`corridor_distance` ≤ radius-1, 2 at 10). Uses `get_stat`, so boosts and penalties count. Trap detection already used Perception (`traps.detection_chance`); it now reads `get_stat('perception')` too. Sleepers: the player can tell a seen monster is asleep within `max(2, 6 + (Per-10)//2)` tiles (Chebyshev); farther off, look says "too far to tell if it sleeps" for an asleep or idle monster alike (alert and fleeing show at any range) and the renderer drops the reverse video. This is the one effect not neutral at 10: sleepers beyond 6 tiles lose their highlight for an average character. Deterministic, so nothing flickers.
  - **Intelligence:** spell power, max mana and the spellbook learning chance were already there (chunk 11). New: picking up a potion or scroll of an unknown kind may print "You sense that the X holds <hint>"; the hint is the effect family (`EFFECT_HINTS`: healing, mana, strengthening, quickening, cure, revealing, light, cleansing, harmful). Chance 8%/point above 10, max 90%. The roll is `crc32(seed:kind)`, fixed per game and kind, so drop/pick-up can't reroll it. No hint on use, since using an item already identifies its kind. The data has no harmful potions or scrolls, so a good/bad hint would always say "good".
  - **Willpower:** mana regen was already there. New: chance to resist stat drain (monster `on_hit` drain and feature `drain` outcomes) of 4%/point above 10, max 60%. No fear effect exists, so none was added.
  - **Charisma:** unchanged (shop prices, chunk 12); tests in `tests/test_shop.py`.
  - **Appearance:** shop price factor `clamp(1 - 0.01·(App-10), 0.95, 1.05)`, multiplied with the Charisma factor for buying, selling and temple services. Sell prices still never reach the buy price. Monster wake chance was not touched.
  - **Launcher bug:** `Entity.melee_weapon` is the `weapon` slot item if it is not a launcher. Melee with only a launcher worn is unarmed (1d3 base). `Entity.damage` (melee attack score) adds only the melee weapon's bonus. The ranged attack score is now `Entity.base_attack` + the launcher's damage and accuracy bonuses, and a wielded melee weapon no longer counts toward shooting or throwing (it used to; e.g. with the starting Crude Dagger the hit score for a shot loses the dagger's bonus and gains the launcher's; throws get neither).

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
- **Found (2026-12-10):** the CR formula in `_make_enemy_from_template` explodes deep down: a CR 10 monster on level 20 has about 1300 HP and strength about 540 (hits for ~270), against a final boss with fixed 600 HP and strength 80. Levels 12-20 only spawn such monsters since chunk 9.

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
- **Found in play-test (2026-12-10):** `f` with no monster in sight opens the cursor on yourself and Enter says "You can't shoot yourself"; say "No target in sight" up front instead. All consumables (food included) share the `!` glyph.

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

## Dependency Summary

```
0 ─ 1 ─ 2 ─ 3                     (core loop; do first, in order)
4 ─┬─ 7 ─────────────┐
   └─ 11 (also 8)    │
5, 6 independent (done)      │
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

# Done chunks

Finished chunks, moved out of PLAN.md (2026-12-09) verbatim from the plan; grep `^### Chunk 2 `. Built in commits
0517778 (chunk 1), 280b96b and e27a7d3 (chunk 2), 2703d3d (chunk 3), documented in a58e84a (all 2026-10-30); the
plan itself records no playthrough check of the "done when" bars for chunks 1-3. Chunks 0, 4 and 5 (2026-12-10) are below with their commits. Open chunks: [backlog.md](backlog.md).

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

### Chunk 7 ` here. Finished chunks are in [done.md](done.md). Each chunk lists its goal, the files it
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

These are the building blocks that several later systems depend on. Build them once, before the features that use them.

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
- **Built:** c005eba (2026-12-10). Keys `f` fire, `t` throw. No separate quiver slot: the quiver is the first pack stack whose `ammo_type` matches the launcher's `launches` (arrow/bolt/stone). Ranges: slings 6, short bows 9, crossbows 10, long bows 12; throw 7 minus weight/3. Hit chance = melee logistic chance x `range_factor` (-6%/tile past the first, floor 25%); damage = ammo roll + launcher roll + dex/2 - armor. Break 35% on hit, 10% on miss. Flight continues past the aimed tile to max range. Thrown potions apply their effect to the monster. Ammo is 3x weighted in the ground loot pool, found in stacks. Covered by tests/test_ranged.py (13 tests); not yet played through in the real game, so "clear a level at range" is unverified there.

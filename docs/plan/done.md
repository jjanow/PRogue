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

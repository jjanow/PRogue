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

Chunks 15, 16 and 17 are done (done.md).

---

## Phase 7 — Balance, Polish, Release

### Chunk 21 — Balance pass and simulation harness
- **Goal:** A tunable, measurable difficulty curve.
- **Done so far:** parts 1-4, in [done.md](done.md) (chunk 21) and `docs/decisions-log.md` (s9-s12); part 4's sweeps in
  [balance-s12.md](balance-s12.md). Bot median death depth 9 (mean 9.4 over 120 runs at the v0.1.0 release, s15), no starvation.
- **How to measure (s12, user):** `python tools/simulate.py check` (about 1 minute): 540 depth slices compared
  per seed with `tools/balance_baseline.json` by a sign test. Run it on changes that touch combat, monsters, items,
  spawns or balance data; update the baseline (`--update-baseline`) only with a change meant to move balance, in
  the same commit. Use `slices` to look at a few depths or classes, paired before/after on the same seeds. Full
  `runs` sweeps only at milestones (a release), never every session.
- **Still open:** (ranged sight, Sir Corvin, Arcane Sentinel and crypt Liches are done, s17: done.md chunk 21 part 6)
  - The Mage still trails (mean 7.7 vs Warrior 9.7) and dies dry of mana deep; 3 starting Health Potions would
    add about +0.2.
  - Mind Flayer (CR 7) has Magic Missile and Frost Ray on its default mana, the kit the Lich and Sentinel lost;
    7 deep kills in the s17 `check`.
  - Borg stalls (6000-turn cap, Mage depth 1): seed 57 paths through a dungeon shopkeeper `$` (`find_path` treats
    it as passable; each bump opens the shop, no turn); seed 187 steps in and out of a Giant Bat's view.
  - Later borg ideas: shopping, praying, using Identify on purpose (the borg speed option is done, s18).

---

## Phase 8 — Pacing and the Wider World

Planned in session 20 (user, 2026-12-11: "the game plays too quickly. Characters level far too fast and levels get
explored too soon"). Pace measured that session (`runs --classes Warrior,Mage --runs 6`): character level on
leaving depth 1 is 4.5, depth 3 is 8, depth 5 is 10, depth 10 is 13; 400-1,300 turns per level to depth 9; a
Warrior run is about 6,500 turns. Bigger dungeon maps (about 132×44) were proposed and **not** taken for now.
Chunks 25 and 26 land together (slower levels with the old gains only make every depth harder).

### Chunk 25 — XP by relative level
- **Goal:** Killing weak monsters stops paying; character level tracks depth (target: about depth + 1, so ~2 after
  depth 1, ~6 after depth 5, ~21-23 at depth 20), instead of depth + 3.5 early.
- **Now:** `Entity.gain_xp` adds the monster's flat `xp` (`LootComponent.xp_reward`); `xp_to_next_level` starts at
  100 and grows ×1.5 per level (`Entity.level_up`).
- **Plan:** scale each kill's XP by the monster against the player, Angband-style (`xp × monster level ÷ player
  level`; monster level from CR, e.g. the depth whose pool it belongs to), keep the fractional remainder (saved),
  and retune the curve so the target pace holds. Numbers go in `data/game.json` (`xp` block), not in code. XP from
  other sources (quests if any, traps disarmed?) checked for the same rule.
- **Files:** `classes/entity.py`, `classes/game_config.py`, `data/game.json`, `classes/game.py` (where kills award
  XP), `classes/save_manager.py` (fraction; version bump and migration), `tools/simulate.py` (duel default level
  "depth + 3" becomes the new pace).
- **Tests:** XP for a monster above, at and below the player's level; fraction carried across kills and a save.
- **Done when:** a `runs` sweep shows character level ≈ depth + 1 (±1) through depth 10, and grinding a depth-1
  monster at level 6 gives little.

### Chunk 26 — Smaller, more meaningful level-ups
- **Goal:** Each level-up is a real choice or a felt step, and total power at a given depth stays playable with
  chunk 25's slower pace.
- **Now:** every level gives +1-2 to all eight stats, +10 HP, a full heal, +1-2 speed (about +18 to every stat and
  ~18 % speed by level 13).
- **Plan (to settle while building, measured):** HP by Constitution; +1 to two stats (class-weighted, or the player
  picks: decide in the chunk); speed only every N levels or not at all; drop or shrink the full heal. Skill points
  per level (`points_per_level`) rechecked. Rules in data (`data/game.json` or `data/classes.json`).
- **Files:** `classes/entity.py` (`level_up`), `classes/skill_system.py` (`grant_level_points`), data files, a
  stat-pick screen in `classes/renderer.py`/`classes/input_handler.py` if the player chooses, `classes/borg.py`
  (picks for the bot), `tools/simulate.py` (`slice_level_for_depth`, `_slice_gear` calibration).
- **Balance:** with chunk 25, retune monsters only if `slices` show a depth band too deadly; commit a new
  `tools/balance_baseline.json` with the change. Bot median death depth should not fall below the s15 release
  (9).
- **Done when:** both chunks in; `check` passes against the new baseline; a `runs` milestone sweep recorded in
  `docs/decisions-log.md`.

### Chunk 27 — Dark rooms deeper down
- **Goal:** Exploring takes longer and carries more tension: from a set depth, rooms are not lit as a whole when
  entered; you see them only within your sight radius.
- **Now:** `Game.update_fov` uses `max(width, height)` as the radius inside a room, so a room is seen whole on entry.
- **Plan:** a chance per room of being dark that grows with depth (`data/game.json` or per theme in
  `data/dungeon_themes.json`: `dark_rooms` from depth / chance per depth), stored per room on the level (saved,
  cached in `LevelState`); in a dark room the radius is the corridor radius (Perception) or a light radius. Light
  sources as items (torch/lantern slot or a light value) are a possible follow-up, not this chunk. The renderer
  shows remembered but unlit room floor dimmed, like corridors. Auto-explore and the borg must still finish levels.
- **Files:** `classes/map_generator.py` or `classes/game.py` (`_generate_random_level`), `classes/game.py`
  (`update_fov`, `_fov_cache` key), `classes/level_state.py`, `classes/save_manager.py` (version bump, older
  saves: all rooms lit), data file, `classes/renderer.py`.
- **Tests:** a dark room shows only tiles within the radius; lit rooms unchanged; FOV cache invalidates on
  entering a dark room; save round-trip; themes with `sight_radius` (caves) unaffected.
- **Done when:** turns per level rise measurably at the dark depths (`runs` per-depth table) and `check` passes or
  the baseline is updated on purpose.

### Chunk 28 — A town that looks like a town
- **Goal:** Millhaven reads as a town: buildings with walls, doors and interiors (shopkeeper behind a counter
  inside), streets, a square with the quest board, a wall or fence with a gate, trees and water placed as parks
  and a stream, not scattered.
- **Now:** `data/maps/town.json` is an 80×23 open field with pairs of five-wide wall stubs, shopkeepers (`$`)
  standing between them, `TTT` tree clumps scattered about, the dungeon `>` in the middle, `fov_mode` `outdoor`.
- **Plan:** redraw the map by hand (still data only where possible): each shop a closed building with a `+` door and
  its keeper inside, the temple, bank and a tavern as buildings, the board in the square, the gate on the edge that
  chunk 29 uses as the way out to the overworld (until then, the dungeon `>` stays in town). Building interiors as
  `rooms` if indoor FOV is wanted (`fov_mode` per area may need code). NPCs wander streets only (`wander_npcs`
  plain floor already). Keep the legend tags (`shop:<id>`, `quest_board`, `bank`, `player_start`,
  `dungeon_entrance`) so `_setup_town_shops`, `town.setup_town` keep working. Saves made in the old town: decide
  on load (the town reloads from `town.json` each visit, so mostly free; check `_town_explored` size/positions and
  `town.add_town_life`).
- **Files:** `data/maps/town.json`, maybe `classes/static_map_loader.py` (mixed FOV), `classes/renderer.py` (new
  tiles, e.g. fence, road, counter), tests that use town coordinates.
- **Tests:** every shop, the bank and the board reachable from `player_start`; every keeper reachable through a
  door; NPC placement still works; the borg leaves town.
- **Done when:** a hand look in the terminal (80×24 and larger) reads as a town, and the suite is green.

### Chunk 29 — Overworld
- **Goal:** The game begins on an overworld map near Millhaven, not in the town. The overworld links the town and
  the dungeon entrance now, and is where more dungeons and quests go later (user: "more dungeons and quests will be
  added later"), so locations are data.
- **Plan:** a hand-made overworld (`data/maps/overworld.json` or a new `data/overworld.json`) of terrain (grass,
  forest, hills, water, roads) with location tiles: Millhaven, the current dungeon's entrance, room for later
  dungeons and quest sites. Walking onto a location enters it; leaving a location returns to its overworld tile.
  New game: the player starts on the overworld next to Millhaven. Win condition unchanged (carry the quest artifact
  into Millhaven). The dungeon entrance moves from the town map to the overworld (the town's `dungeon_entrance` tag
  goes; chunk 28's gate leads out). A location registry in data (id, name, kind `town`/`dungeon`, overworld
  position, map or dungeon settings, `final_depth`), so a second dungeon is data plus its own level cache key
  (today `level_cache` is keyed by depth alone: key by (dungeon id, depth)).
- **Open design questions (settle with the user at the start of the chunk):** overworld size (bigger than 80×23 and
  scrolled, or one screen); does time pass and hunger tick on the overworld, and do monsters wander or ambush
  there; fixed hand-made map or seeded generation around a fixed town; fast travel between known locations.
- **Files:** a new `classes/overworld.py` (location registry, enter/leave), `classes/game.py` (`_travel_to`,
  `enter_dungeon`, `return_to_town`, start of a new game, `level_cache` key), `classes/static_map_loader.py` (map
  size other than 80×23 if chosen), `classes/save_manager.py` (version bump; an older save in town or the dungeon
  keeps working, its dungeon becomes the registry's first dungeon), `classes/renderer.py` (overworld tiles and
  location names, HUD shows where you are), `classes/borg.py` (walk the overworld to the dungeon), `tools/simulate.py`
  (runs start on the overworld or skip it), README.
- **Tests:** new game starts on the overworld beside the town; entering and leaving town and dungeon puts the player
  back on the right overworld tile; a second dungeon defined only in data gets its own levels; old saves load;
  the borg reaches depth 1 from a new game.
- **Done when:** a new game goes overworld → Millhaven → overworld → dungeon and back, saved and loaded at each
  step, and `check` passes (the overworld must not change dungeon balance).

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
18, 19, 20 after Phase 4 (done)
21 after everything gameplay-related; 22 before 21 for reproducible sims (done)
23, 24 last (done)
25 ═ 26 (land together) ─ 27     (pacing; measure with check/slices/runs)
28 ─ 29                           (town redraw, then the overworld uses its gate)
```

**Minimum "fully playable" milestone (reached 2026-12-10, with chunk 17):** Chunks 0–4, 7, 10, 11, 12, 15 and 17. Reaching it means the game has a win and a loss, a survival clock, ranged and magic options, identification risk, a gold sink and every stat mattering. Everything after that adds depth and replayability.

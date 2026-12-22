# Decisions digest

Standing rules, read at session start. The full record with reasons and numbers is
[decisions-log.md](decisions-log.md) (grep by chunk or session); this file changes only when a standing rule does.

- **Randomness:** game code draws only from the run RNG (`from classes import rng as random`); tests seed and
  patch `classes.rng`. Nothing may depend on `id()`, memory addresses or directory order (loaders sort). Persistent
  levels are seeded per depth. Regenerating levels draw from the run RNG, whose state is saved.
  The overworld uses its own stream derived from the run seed and saves its generated terrain and locations.
- **Saves:** every format change bumps `SAVE_VERSION` with a migration; older saves always load.
- **Data-driven:** balance numbers in `data/game.json`, themes in `data/dungeon_themes.json`, content in `data/`.
- **Moddability:** keep game data and assets moddable wherever practical. Prefer documented, versioned formats,
  stable IDs and overrides users can install without editing PRogue's source or built-in files.
  Data packs (chunk 44) override records whole by ID, later pack wins, a broken pack is left out whole, and saves
  pin their packs (`docs/modding.md`). Base data has one record per ID. Pack scripts (chunk 45) are unsandboxed
  Python against the versioned gameplay API (version 1); a script error is reported with its pack and hook and
  never ends a run; script state lives only in the pack's saved `state`.
- **Frontends:** the graphical window is the default; `--terminal` plays in curses, and the game falls back to the
  terminal when no window can open (chunk 47). Both frontends share menus, gameplay and saves.
- **Platforms:** Windows and macOS are checked only by the GitHub CI matrix on a release tag; what a runner
  can't check goes unchecked (user, s45).
- **Equipment:** depth limits material power and ordinary enchantments. Use stable IDs for physical modifications
  and magical enchantments. Named artifacts have fixed effects and separate placements.
- **Balance is measured, not guessed:** `python tools/simulate.py check` (100 slices, about 15 seconds; a
  baseline needs no more runs than that, user s46) on changes to combat,
  monsters, items, spawns or balance data; a baseline update goes in the same commit as a change meant to move
  balance. Full `runs` sweeps only at milestones, not every session (user, s12).
- **Run goal:** carry the Crown of Millhaven (from the Crypt's final boss) into Millhaven. The Crypt's last
  stair stays sealed until the seal shard at the bottom of every side dungeon is claimed (user, s49). Side
  dungeons cover random depth ranges; `dungeon_level` is always the absolute depth.
- **Monster fire:** a monster may shoot or cast from beyond the player's sight, never beyond its own line of
  sight (user, s17).
- **Monster placement:** spawned monsters require cover from the player's current geometric line of sight
  (user, s26).
- **Ranged hit chance** uses the launcher's bonus, never the wielded melee weapon's (user, s12).
- **Player files** (saves, morgues, `scores.json`, `options.json`) live in one per-user folder (`classes/paths.py`),
  never the working folder; `progue --uninstall` removes it (user, s14). Options are not in the save file; the
  harness uses fixed options.
- **Art style:** every tile, in every place, uses the overworld's look: the coarse grid and the one 32-colour palette in
  `tools/tiles/process.py`, original art in the manner of Ultima V on the Amiga (user, s50-51).
- **Tests earn their place** (user, s51): no tests of constants, defaults, delegation or data literals, no repeats of
  what another test asserts, similar inputs in one table. Save migrations and past bugs keep theirs.
- **Crash saves** go to their own file (`EMERGENCY_SLOT`, `saves/crash_save.json`), never a player's slot.

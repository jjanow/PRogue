# Decisions log

The full record of design decisions, newest first; grep by chunk number or session. Older decisions sit in their
chunk's entry in `docs/plan/done.md` (chunk 6's town and final-level choices, chunk 17's classes, ...). A short
digest of standing rules is `docs/decisions.md` (since s12).

## Session 53 (2026-12-22), chunks 57-62

Built two at a time in worktrees (user). Choices made while building (not the user's words; open to change):

- **57:** a purchase is priced by the hundred it starts from (995 to 1000 costs full price). Picking locks and dual wielding
  need 100; the trap disarm bonus counts every point. A class naming a skill in both `skills` and `skill_values` is an error.
  What a rank cost before 2.26 is fixed in the migration, so later tuning can't change old saves.
- **62:** effects live in `data/effects.json`, not `status.json`, so packs can add them. The speed boost is `haste` and the ward
  `shielded`, so neither exists twice. Chill slows the player too (nothing shipped can chill the player). Bosses lose control for half the turns;
  bosses and the player are then `steadfast` for 5 turns. Damage ends sleep and charm; a charmed player may still cast on themselves.
- **58:** skill points cost four times what chunk 57 planned (2 per hundred instead of 0.5, `point_cost_per_rank`), so practice, not
  levelling, decides most of a character. Learning stops 120 below your value; failure teaches half; each repeat on one creature, lock or trap
  teaches 7% less. A spell counts halfway between its own level and its target. Starting skills at 100: Warrior Heavy Armour, Ranger Tracking,
  Mage Meditation, Rogue Dodging, Cleric none. The borg buys no Perception, Bartering, Item Lore, Tracking or Survival.
- **61 part 1:** nine trainers, dealt over the run's towns once (at least two a town, every one somewhere, saved), up to 400. A point costs
  2.5 + 1.75 x rank squared, times aptitude and the shop price factors: a class skill to 400 is about all the gold earned by depth 3, half
  by 5, a quarter to a third by 7. Books give +50 once per kind, for values 200-800, and roll on their own stream (40% a level from depth 4).
  Gold is still plentiful deep down (the borg leaves town at depth 10 with two thirds of its income): for chunk 90.
- **60:** quick start gets a random background (from its own stream) and no traits, because a drawback should be chosen. The contact is an existing
  townsperson with one gift. Numbers come from one place: `character_values` lists sources, combat uses their sum, the sheet shows the list.
  `Ctrl+W` opens the sheet's combat page (the old combat screen is gone). The player's resistances now also count for traps and poison.
- **59:** perks are data (`data/perks.json`): bonuses, modifiers, triggers and abilities, all through one engine. A trigger never runs in the middle
  of an attack and sets off no other perk. A disarmed trap you carry is a status effect. A foe made `off_guard` counts as unaware but teaches no
  Backstab. Bosses can't be banished. Stunned or afraid, you strike back with nothing. The bound is measured at the depths where at
  least 5% of the characters without a perk die (for a Warrior or Cleric only depth 19, for a Mage from 9 on): elsewhere no perk could lower
  deaths by 10 points. Found: past depth 9 monsters' blows almost never land on a geared character (chunk 90).
- **59 part 4:** a character's perks together never leave less than 25% of a hit (`LEAST_TAKEN`), since stacked stances reached 5%. Shops always pay less than
  you could buy the same thing for, whatever your Charisma, Bartering and perks. `On the Slate` lets gold go down to -500. Changes perks make to
  shops draw from their own generator. The borg takes the first perk of a pair, so `check` never plays the second.
- **Trainer tiles** are `npc.trainer.<id>`, falling back to `npc.trainer`, then `npc`; made on u2 in the one art style.
- **61 part 2:** level 10 and 150 in both skills to choose a mastery; its abilities open at 150, 300 and 500 of the lesser skill. A whole mastery is held to a
  single perk's bound (10 points), measured at depths 10 and 19. Abilities are perk records on the same engine. Beastmaster, Artificer and
  Mindblade have no records until their skills exist (chunks 63, 69-73, 67).
- **Save versions follow the merge order**, not the chunk order, so no migration is skipped by a save from in between.
- **Bars the backlog left open:** 58's pace is measured by a probe of short samples over all depths, not by full runs. 59: no single perk moves
  deaths in a depth slice by more than 10 percentage points. 61: training costs at most about half the gold a character earns by that depth.

## Session 52 (2026-12-22), chunks 57-91 planned: the full game

- **Asked for by the user:** character development with skills from 0 to 1000, a main quest, many side quests, crafting,
  Mark and Recall with the mark on a rune as in Ultima Online, psionics, and other fun things, all as chunks.
- **Moongates** (user) "look like flat 3D blue shimmering doorways with white sparkles in them" (chunks 66 and 86).
- **Runes and gates work while carrying the Crown**, and the main quest must be less of a cliche (user, on a first draft
  that blocked them to protect a win on arrival).
- Choices made while planning (not the user's words; open to change):
  - 100 points of skill equal one old rank, so today's balance numbers keep their meaning. No cap on the total.
  - Skills rise by use, with difficulty deciding the gain; training points per level stay.
  - The main quest is "What the Valley Owes" (`docs/plan/story.md`): the Crown seals an agreement that moved four disasters onto a
    forgotten fifth town. From chunk 78 a win is a chosen act (four endings), no longer arriving in Millhaven with the Crown;
    handing it to the council there stays the simple win. This replaces the session 49 win condition when it is built.
  - "Geography only" (session 50) still holds for world generation: the story is authored, and fills roles from the world.
  - Still no boats. Psionics uses its own pool (Focus) and risk (Strain), never mana.

## Session 51 (2026-12-21), chunks 55-56: one style, fewer tests

- **One style everywhere** (user): towns, dungeons, items and figures use the overworld's Ultima V look. This replaces
  session 50's "towns and dungeons keep their tiles". Figures are the same above and below ground.
- **Tests must earn their place** (user: 2,074 "seems like A LOT for such a small game"): no tests for constants,
  dataclass defaults, delegation or data literals, and none that repeat what another test asserts. Similar inputs go
  in one table.

## Session 50 (2026-12-21), chunks 51-54: the generated world

- **Geography only** (user): a Dwarf Fortress-style physical world, with no civilisations, history or legends.
- **Style** (user): the overworld mirrors Ultima V on the Amiga. The art is original, made on u2, never copied or traced:
  a 20x20 grid shown at 2x, one palette of 32 colours from the Amiga's 12-bit range. Towns and dungeons keep their tiles.
- **Every size keeps five dungeons**, because the Crypt's seal needs a shard from each side dungeon; towns grow with size.
- **No boats:** deep water, mountains and peaks can't be entered, so every site is on the home landmass, within 240 steps.
- **Players start on Medium (192x128); `Game()` without a world config stays 140x40**, which keeps tests, the simulator
  and the balance baseline quick and unchanged.
- **Tile art never reveals unexplored land:** neighbour lookups use explored cells only.
- The image model makes base textures and figures only; anything that must join is composed from masks.

## Session 47 (2026-12-14), chunk 49: health resting and stat regen

- **The rest multiplier covers health too** (user): `rest_mana_multiplier` is renamed `rest_regen_multiplier`
  (3); a natural healing tick while resting restores 3 HP instead of 1. Gear regen is still not multiplied.
- **Constitution speeds natural healing** (user: stat bonuses, "nothing vastly overpowering"): one turn off the
  10-turn interval per 4 Con over 10, at most 3 (Con 18: 8 turns, +25% healing; Con 22: 7, +43%), sharing
  First Aid's floor of 4. This keeps HP whole on screen (a fractional per-turn bonus would show decimals).
  Mana already scaled with Willpower (0.02 + 0.005 × Wil: Wil 18 gives +57% over 10), so it is unchanged.
- Balance check +4/-2 (z +0.8), baseline rewritten. Resting share on 2 forced-descent seeds: Cleric 27% → 14%,
  Mage 35% → 32%, Warrior 19% → 17%.

## Session 46 (2026-12-14), chunk 48: mana resting

- **Mana regenerates three times as fast while resting** (user picked this over scaling regen with max mana).
  `rest_mana_multiplier` 3 in `data/game.json` multiplies the Willpower and class regen only, not gear regen,
  and only in `rest_mode` (the `r` rest), so fights are unchanged.
- **The borg rests for mana below a reserve, not at half** (user): three casts of its cheapest damage, poison or
  heal spell, or 30% of its pool, whichever is more (never above 80%); a character with no such spell (only Blink)
  never rests for mana. It rests to full health and 80% mana (`REST_MANA_TARGET`), not to full mana.
  Health rests are unchanged (below 70%, to full).
- **The borg rests in town only for health** (user): a mana shortfall is filled on the way out and by dungeon
  rests. Before: a Mage spent 60% of its turns resting (132 mana rests of about 109 turns over 2 forced-descent
  runs); after: 35% (2 seeds, same probe). Warrior and Cleric rest for health and are unchanged.
- **Regen gear was already in drops**: Mending/Renewal (health) and Clarity/Wellspring (mana) roll on armour,
  shields, helmets and jewelry from depth 3 (Renewal 10, Wellspring 9). A test now keeps both in the pool.
- **The balance check is 100 slices** (user: "you only need 100 runs"): 5 classes, depths 1, 5, 9, 14, 19,
  seeds 1-4, about 15 seconds. The change was neutral on the old 540-slice check (+6/-6, z 0.0) before the
  baseline was rewritten. With 20 slices per depth the per-depth bar (z 3.5) is hard to reach; the total bar
  (z 3) carries the check.

## Session 45 (2026-12-14): open questions answered

- **Windows and macOS are checked only by GitHub runners** (user: no Windows machine; "if we can't check
  something with a Github windows runner, it won't be checked at all"). Chunk 47's window-by-default gets its
  Windows/macOS check from the CI matrix at the next release tag; nothing is checked there by hand.
- **Chunk 46's balance baseline is accepted** (user). The drift `simulate.py check` showed on HEAD before
  session 44 (net -12, z -2.0; old baseline at `50ba7b6`) is not investigated.
- **No chunk 48 for now** (user): the backlog stays empty.
- **The Windows/macOS window check ran by hand dispatch, not a release tag**: the CI rule allows a run for a
  check that can't be done locally, and the user's answer named the GitHub runner as the only way. The check is a
  workflow step (`tools/ci_window_check.py`, Windows and macOS legs only) so every release tag repeats it.
- **Tests never need Pillow**: it is a tile-pipeline tool, not a dependency; tests that need it skip without it
  (`test_tile_assets`).

## Session 44 (2026-12-14), chunks 45-47: mod scripting, unique base IDs, window by default

- **Scripting runtime is plain Python from the pack** (chunk 45). It ships everywhere the game does with no new
  dependency (Lua through lupa would add a native wheel per platform). It is not sandboxed: scripts run with the
  player's permissions. `docs/modding.md` and the README say so, and the Mods screen and `progue --mods` mark
  packs that run scripts. Scripts run from a fresh namespace (`compile`/`exec`, no import cache, no
  `__pycache__` in `mods/`) every time a setup is built, including when the Mods screen shows its report.
- **Gameplay API version 1** is what `scripting.ScriptContext` and `ModAPI` document: item effects, spell
  effects, `item_used`/`spell_cast` observers. Effect names are new names only (a built-in name is refused);
  two packs on one name follow the record rule (later pack wins, reported as a conflict). Manifests name the API
  version (`api`), and a pack needing a newer API is an error.
- **Script errors never end a run.** A callback that raises, or leaves non-JSON state, is reported in the message
  log as `[Mod <pack>] <hook>:<name> failed: ...` and its pack's state is rolled back; the item is still used up
  and the spell's mana spent (effects may already have applied, so refunding could duplicate them). A script that
  fails to load leaves its pack out, like a data error.
- **Pack state lives only in `ctx.state`**, a JSON object per pack ID saved as `mod_state` (save 2.23). Values in a
  script's globals are not saved.
- **Base data has one record per ID** (chunk 46); a repeat is an error in the pack layer. Siege Crossbow keeps the
  expansion stats (4-9, range 12, accuracy -1) at weight 8, so it is the heaviest, hardest-hitting crossbow
  (the old `missile_weapons.json` copy was identical to the other crossbows there).
- **Baseline drift noted.** `simulate.py check` on HEAD before this session already read net -12 (z -2.0) against
  the committed baseline. The new baseline (chunk 46) resets it; depth 9 with 40 fresh seeds matched HEAD.
- **The window is the default frontend** (chunk 47). `--terminal` plays in curses; `--graphics` is an alias.
  When no window can open (pygame-ce missing, no display, `pygame.error`) the game falls back to the terminal
  with a note under the main menu. A bad `--tile-size` or `--tileset` still exits with a message, because the
  player asked for it. Windows was not checked by hand or by CI (no CI run without approval).
- **On Linux with only `DISPLAY` set, the window uses X11 only** (chunk 47). SDL otherwise falls back to a
  Wayland session's default socket when X fails, so a dead display or broken SSH forwarding would open the window
  on the local desktop instead of falling back to the terminal.
- **A spell's `spell_cast` hook kills are credited on every path**, the teleport branch included (review fix).

## Session 43 (2026-12-14), held movement keys, pilot samples removed

- **Held movement keys repeat** (user: "enable continuous movement if I hold down a movement key"). One step per
  key repeat, Angband-style, rather than a run command: the window turns on SDL key repeat (250 ms, then every
  70 ms) and passes repeats only for movement keys while the plain map or the targeting cursor is up, no prompt
  is open and the borg is off (`Game.held_keys_allowed`); a repeat of a released key is dropped so a busy frame
  never overshoots. The terminal repeats keys itself. `Game.step_by_key` disturbs when a monster *newly* comes into
  view (one already in sight does not stop it, so holding a key into a monster keeps attacking), the player is
  hurt, the map changes, a trap is found or a screen or prompt opens: the terminal flushes queued keys
  (`curses.flushinp`), the window ignores repeats until the key is pressed again. Checked with real key holds in
  the window on Xvfb.
- **Removed: images and samples the game does not use** (user). The chunk 41 pilot folder (review frames, 16 to
  40 px pilot atlases and manifest, README) and the `tools/graphics_pilot.py` sample dungeon with its tests are
  gone (history before `953e246`). Kept: `tiles/default/` (the shipped atlases) and `tools/tiles/masters/` (the
  build sources `tests/test_tile_assets.py` rebuilds the atlases from). The TileView and key translation tests
  moved to `tests/test_tile_view.py`.

## Session 42 (2026-12-14), shop signs

- **Chunk 43 follow-up.** The window draws a shopkeeper as its shop's hanging sign (`<context>.shopkeeper.<shop
  id>`), not one shared merchant. The user picked signs over distinct merchants and building icons: the keeper
  stands inside a building already drawn from walls, so a building icon would nest a house in a house. The plain
  `<context>.shopkeeper` merchant remains the fallback (shops added by mods, replacement tilesets).
- Running from a checkout with the system Python needs pygame-ce in that Python; it was installed with
  `pip install --user --break-system-packages pygame-ce` on this machine (Python 3.14 is externally managed).

## Session 41 (2026-12-14), data packs

- **Chunk 44.** Packs live in the per-user `mods/` folder and `mods.json` holds the enabled load order, outside
  saves and options. Pack format 1: a stable lower-case `id` and a MAJOR.MINOR.PATCH `version`.
- Overrides replace a record whole by ID (`name`; `id` for spells; theme ID), keeping its list position so
  seeded draws stay put. New IDs go after the existing records, and the later pack wins. Item names share one
  namespace, and an override may not change an item's kind. Packs may change monsters, items, materials,
  spells and dungeon spawn tables (themes, special levels, whole `bands`). Appearances, affixes, classes,
  races, maps and the rest are not read from packs yet.
- A pack with any error is left out whole, never partly applied. Validation runs the real builders.
- Saves record the ordered pack IDs and versions. Loading a save switches to its packs. A newer installed
  version loads if it has the same major version and is not older. New runs use the Mods screen's setup.
- Base data repeats six item names (five rings appear twice in `rings.json`, and `Siege Crossbow` appears in two
  files with different stats). The pack layer keeps every copy so the base game is unchanged, and a pack
  override replaces all copies. Cleaning the base data would move balance, so it is left for chunk 46 (user, s41).
- The user asked for the graphical window to become the default display (chunk 47), with curses kept behind
  `--terminal`.
- Content is swapped in place in the loader modules rather than threaded through `Game`; read
  `dungeon_themes.THEME_CONFIG` through the module.

## Session 40 (2026-12-14), shipped tileset

- **Chunk 43.** The owner approved the first-release art batches. The window ships only 40 px and 24 px tiles;
  F2 offers those plus any size a replacement tileset adds (the pilot's 16 and 32 px are dropped).
- Monster art is keyed by name, then by template archetype as `monster.family.<archetype>`, then `monster`.
  Abominations and constructs use the generic monster. Theme walls get IDs (`dungeon.wall.<theme>`) with no
  dedicated art yet.
- Spent fountains and herb bushes stay plain floor in the window, matching the terminal; no display-only state.
- Terrain sprites draw over the tile named in the manifest's `underlays`, so packs control what lies beneath.
- The accepted generator inputs (prompts, seeds, colour ramps) and the masters are kept in the repo under
  `tools/tiles/` so the atlases rebuild without a model host; only `tiles/default/` is packaged.

## Session 39 (2026-12-14), map snapshot speed

- **Draw cost matters for the borg.** With `borg_speed` 0 the borg draws every turn, so chunk 40's per-frame
  snapshot cost showed as a 1.7× slower borg (2.78 → 4.82 ms per turn, 2500 turns, seed 11, 120×40).
  Fixed inside the shared snapshot rather than with a terminal-only draw path, which would split the map
  rules in two (user): terrain appearances are cached per look and `MapCell` is a named tuple (3.39 ms).
  A per-appearance curses attribute cache in `TerminalDisplay` gained nothing and was not kept.
- **Timing the borg:** one run per version in the real main loop under a pty, 2500 turns, the character kept
  alive, `XDG_CONFIG_HOME` pointed at a scratch folder so no morgues or scores reach the per-user folder,
  and blocking key reads ending the run instead of waiting.

## Session 38 (2026-12-14), graphical play

- **Chunk 42.** Both displays use the same menu and game loops. The pygame-ce window adapts SDL events to the
  existing keyboard actions and keeps HUD and menus as text. Only the map uses tiles.
- The `graphics` installation extra provides pygame-ce. The wheel includes the pilot atlases, with external
  manifests taking precedence per tile. The save data has no display-specific fields.

## Session 37 (2026-12-14), data packs and scripting

- **Chunks 44–45.** The owner wants scriptable mods alongside moddable data and assets. Build data packs first
  so content overrides and scripts share pack identity, ordering, diagnostics, and save compatibility.
- Plan stable content IDs and documented precedence for pack overrides. Plan a versioned scripting API for
  gameplay behavior with ordered hooks, the run RNG, and pack-scoped persistent state. The scripting runtime
  will be selected when implementing Chunk 45.

## Session 36 (2026-12-14), tile review and moddability

- **Chunk 41.** The owner chose 40 px as the default native tile size and approved keeping 24 px for compact play.
  The 40 px dungeon frame (removed in session 43; see git history before that session) recorded the slate terrain and sprite treatment.
- Keep game data and assets moddable wherever practical. The graphical pilot accepts an external tileset manifest
  with semantic IDs and per-tile overrides. The full window will carry this option forward.

## Session 35 (2026-12-14), graphical dungeon pilot

- **Chunk 41.** Selected pygame-ce for the pilot after checking wheel availability against the supported Python
  versions. The checkout launcher uses the shared map view and existing keyboard input. It runs a disposable
  dungeon with two native tile sizes and integer zoom for review.
- Generated seven tiles with the existing pixel-sprite workflow on u2. The proposed 24 px style and production
  batch order were in the pilot review (removed in session 43; see git history before that session).

## Session 33 (2026-12-14), graphical tiles plan

- **Chunks 40–43.** Add an optional graphical window alongside the default curses interface. Share play rules,
  keyboard controls, player-visible map information and saves between both displays.
- Generate all shipped graphical artwork on u2 or u3. Choose the art style, native tile size and release asset
  list after reviewing a playable sample. See the [graphical tiles plan](plan/graphical-tiles.md).

## Session 32 (2026-12-14), inventory organization

- **Chunk 39.** Group the pack by category by default and alphabetize by the player's visible item name.
  Also offer alphabetical order across categories and largest stack first. Share filter and sort choices
  between inventory, examine, and drop within the play session. Size each page to fit the terminal and use
  its item letters for selection.

## Session 31 (2026-12-14), borg equipment choices

- **Chunk 38.** Rank weapons by expected damage per attack against a reference foe and armour by estimated
  incoming damage avoided plus useful recovery. Discount delayed damage for early kills and status refreshes.
  Use the player's known material and magical bonuses and the weapon's visible modifications. Compare both
  hands together when Dual Wielding is available, keeping cursed gear in place.
- Use the carried projectile stack when scoring a launcher. Buy known equipment only when it improves on
  equipment the borg already has for the slot. Keep spares with a stronger or longer effect for possible use.

## Session 30 (2026-12-14), Recall and borg travel

- **Chunk 37.** Stock Recall by name at every Bookseller. Its base price is 10 gold, with five scrolls
  per restock. Recall chooses the nearest town by straight-line distance from the current dungeon site.
  A return trip lands on the up stair of the last dungeon floor left, including when level regeneration
  is enabled. Save version 2.21 records the destination.
- **Borg.** The balance harness keeps its 2,500-turn exploration cutoff on each floor. The in-game borg
  continues exploring reachable areas. A turn spent opening a door counts as progress toward an exit.

## Session 29 (2026-12-14), seeded valleys and magic items

- **Chunk 33.** Derive the valley stream from the run seed. Keep the authored towns and side-dungeon rules
  as the site templates. Place sites off the connecting roads, with Millhaven and the crypt linked directly.
  Extra sites reuse templates with independent IDs. Store a world snapshot in saves so revised settings or
  a later generator can coexist with existing runs. Saves through 2.19 load the authored valley.
- **Chunk 35.** Light increases corridor and doorway sight, Detect Magic marks nearby magical floor items,
  and haste reduces enemy action energy. Keep temporary boost durations and enemy energy in saves.
  Filter ordinary random consumables and spellbooks by item depth while keeping authored loot and shops
  on their own rules. Fixed magical equipment effects count toward its price.

## Session 28 (2026-12-14), equipment and dungeon replay

- **Chunk 34.** Weapon bases set damage dice, skill, and other inherent properties, and armour bases set AC.
  Material power adds weapon damage or slot-weighted defense. Compatible material groups use weighted depth
  windows. Ordinary named enchantments start at depth 3. Physical modifications are visible on discovery, and
  magical effects use equipment identification. Existing numeric bonuses and curses retain their effects.
- Side-dungeon finales each hold a specific artifact, vaults may roll one from an eligible pool, and the recorded
  placement prevents another copy in the same run. The Crown remains the victory artifact.
- **Chunk 36.** Persistent floors stay the default. With regeneration enabled, the run RNG generates a floor on
  each entry and a discarded fetch item can be placed again at its quest depth.

## Session 27 (2026-12-14), Millhaven Valley expansion

- **Chunk 32.** Keep the 140×40 valley and the positions of Millhaven, the start, and the crypt. Mountains
  alone block overworld movement. Trees block sight and provide encounter cover in the world and are
  walkable in towns. City layouts and four new dungeon sites live in map data.
- Each town keeps its own exploration and floor items. Shops stock on arrival, with a shared bank and
  quest log across the valley. The crypt supplies the quest artifact and Millhaven accepts it. Side
  dungeons end in treasure rooms.
- The town fast travel menu lists local services and the gate. Tab switches to known world sites. World
  travel walks from the current location or through the town gate and stops for encounters, worsening
  hunger, or input. Version 2.18 saves keep each town visit by ID and bring old world saves onto the new map.

## Session 26 (2026-12-14), monster respawns

- **Chunk 31.** Reuse dungeon replenishment and its default cadence. Read `respawn.interval` and
  `respawn.chance` from `data/game.json` for timed rolls and rolls when returning. Zero chance disables
  both. Returning still advances surviving monsters' health and alert state.
- Require an obstructed line from the player for every new monster, even beyond the rendered sight radius.
  A timed spawn prefers an eligible stair and skips the roll's placement when every tile is exposed.
  Summons arrive behind cover within six steps. Overworld trees block sight and give encounters cover.

## Session 25 (2026-12-12), borg shopping, prayer and Identify

- **Chunk 30.** Shop for two meals and two heals, mana restoration for casters, an antidote and a known
  Identify scroll. Buy compatible ammo below ten rounds and known equipment upgrades. Use temple services
  for poison, low health or a known worn curse. Sell only fully identified gear that better worn gear
  supersedes in every compatible slot. Shop on safe turns in town or at a discovered dungeon counter.
- **Prayer.** Use explored altars reachable without crossing found traps. Pray at 80% or better blessing
  odds. Sacrifice fully identified, superseded gear only if there is enough available to reach those odds.
- **Identify.** Read a known scroll only if it has a target. Favor larger unknown stacks, with potions and
  equipment ahead of other items on ties. Finding Identify by experimenting uses the same target selection.
  Combat and incoming fire keep the borg from starting these activities.
- **Verification.** All 1600 tests pass. The 540-slice check had three new Mage survivals and no new deaths
  (z −1.7), passing the existing baseline.

## Session 24 (2026-12-11), Mage balance

- **Chunk 21.** The Mage's class grants 0.1 extra mana per turn, on top of Willpower. Evocation grants
  1.5 power per rank, rounded down. Conjuration and Restoration grant 0.5. The rules read the class and
  skill ranks stored in saves.
- **Starting kit trials.** At seeds 1–24 with a 12,000-turn cap, 2 Mages reached depth 8 before the change,
  13 with faster mana recovery alone, and 18 with both changes. Warriors reached depth 8 in 21 trials.
  Mages were below two mana for 42% of combat decisions before tuning and 27% with both changes.
- **Depth slices.** Mage deaths at starting depths 1, 3, 5, 7 and 9 fell from 7 to 2 in 100 paired slices.
  Across the 540 standard slices, Mage deaths fell from 15 to 10 on the same seeds. All outcome flips
  were Mage slices. The check against the committed baseline passed (z −0.2), and the baseline was refreshed.

## Session 23 (2026-12-11), borg stalls

- **Chunk 21.** Route through walkable terrain and unlocked doors. A shopkeeper can still be the destination
  of a walk. The borg remembers a monster's last visible tile after moving toward it and tries to walk
  there if it loses sight, then resumes normal decisions.
- **Verification.** The historical stalls did not recur on the starting revision. Focused tests cover the
  blocked route and the lost pursuit directly. Both Mage slices reached depth 3 before and after the fix.
  The 540-slice check found six new deaths and two new survivals (z +1.4), passing the existing baseline.

## Session 22 (2026-12-11), Mind Flayer spell kit

- **Chunk 21.** Remove Frost Ray from newly spawned Mind Flayers and reduce their mana pool from 53 to 12.
  A full pool pays for six Magic Missiles. Their melee hits can drain Intelligence. Mind Flayers already
  present in a save keep their saved spells and mana.
- **Verification.** `python tools/simulate.py slices --depths 12,13,14,15 --runs 16` across all five classes
  took deaths to Mind Flayers from 12 to 2 and total deaths from 37 to 18 on the same 320 slices. The 540-slice
  `check` passed against the previous baseline with 2 new deaths and 6 new survivals, all on depth 13 slices
  (z −1.4). The update includes a refreshed baseline.

## Session 21 (2026-12-11), Phase 8 implementation

- **Chunks 25–26.** The player picks two different stats on level-up. XP scales by relative level and carries
  an exact fraction. HP increases by 6 plus one for each full 3 points of Constitution. Speed rises every
  fourth level and skill points stay at two per level. Monster combat stats grow at 55% of their initial rate
  beyond CR 1, with the existing deep-monster multiplier and special overrides.
- **Pacing verification.** `python tools/simulate.py runs --runs 6` across five classes and seeds 1–6 produced
  29 deaths with median death depth 11. Median character levels leaving depths 1–10 were 2, 3, 4, 5, 6, 7, 8, 9,
  9.5 and 10. Reached-depth medians were Warrior 16, Rogue 13, Mage 5.5, Ranger 14.5 and Cleric 9.5. The updated
  540-slice `check` reproduced the baseline with zero outcome flips.
- **Chunk 27.** Room darkness starts at depth 5 with 12% chance, rising 12 percentage points each depth.
  Paired exploration with monsters, items and traps removed cleared all 12 seeds at each sampled depth.
  At depth 13 the median paired change was +66 turns. Median totals were 296 lit and 400 dark.
- **Chunks 28–29.** Use a fixed, hand-drawn scrolling overworld. Time, hunger and encounter rolls apply to
  walking and fast travel. The south gate leads out of Millhaven and taking the up stair at depth 1 returns to
  the crypt entrance. Existing Millhaven quests remain in the primary dungeon and victory requires bringing the
  artifact to town. Old town saves move to the redrawn layout, carrying forward their town state and floor items.

## Session 20 (2026-12-11): pacing and world plan (Phase 8)

- **The game is too fast** (user, s20: "characters level far too fast and levels get explored too soon").
  Measured: `runs --classes Warrior,Mage --runs 6` gives clvl 4.5 / 6.5 / 8 / 10 / 13 leaving depths 1 / 2 / 3 / 5
  / 10, 400-1,300 turns per level to depth 9, a Warrior run ~6,500 turns. Causes: flat XP per kill, every
  level-up +1-2 to all eight stats, +10 HP, full heal, +1-2 speed, and small (80×23) rooms lit whole on entry.
- **Taken (user, s20):** XP by relative level (chunk 25), smaller level-ups (chunk 26; lands with 25), dark rooms
  deeper down (chunk 27). Target pace: character level ≈ depth + 1.
- **Not taken for now:** bigger dungeon maps (~132×44); revisit only if levels still feel thin after 27.
- **World (user, s20):** Millhaven redrawn to look like a town (chunk 28); an overworld where a new game starts
  near Millhaven (chunk 29). More dungeons and quests come later, so overworld locations are data and the level
  cache is keyed per dungeon.

## Session 18 (2026-12-11): speed options

- **Walking and borg speed are player options** in `options.json` (user, s18: couldn't find the speed setting on
  `=`). Lettered like the toggles (`e`, `f`), a number prompt in ms (0-1000), defaults 5 and 40 as before. An
  out-of-range or malformed value in the file falls back to the default. The debug menu's `w`/`p` walk-speed
  keys went: the options screen does the same job and they clamped to a different range (1-100).

## Session 17 (2026-12-11): chunk 21 last items (four parallel agents)

- **Monsters may shoot from beyond the player's sight, never beyond their own** (user, s17). `_try_shoot` now
  also needs `has_line_of_sight` (as monster spells already did); a shot can no longer slip between two wall
  corners. Plain line of sight, not the monster's perception range.
- **The borg does not rest under fire:** for `UNDER_FIRE_TURNS` (15) after a "fires"/"casts" message, with nothing
  in view, it skips resting and trying unknown items and keeps exploring. Mage depth-1 slice deaths 12 → 0 of 200.
- **Sir Corvin** loses `regenerates` (it healed ~290 HP a fight) and gets a fixed strength 75 (about 78 from CR
  6.5). Forced onto depths 9-11 he killed 26 of 120 slices, now 7; depths 8-11 slice deaths 41 → 31, Corvin 12 → 0.
  CR kept so his spawn window and slay-quest depths stay.
- **Arcane Sentinel** loses Frost Ray and gets a fixed 6 mana: without the pool it cast Magic Missile twice as
  often (45.7 → 35.4 damage per encounter); with it 20.9 (Lich ~23). Sentinel kills 12 → 2, depths 6-9 deaths
  114 → 95 of 800.
- **New undead Sepulchre Warden** (CR 5.5, `Y`, slow, physical 0.4, Dex drain, fire weakness) dilutes the
  crypts: Lich share at depths 10-11 44% → 31%.
- Combined `check`: +17/-35, z -2.5 (easier, depth 9 most); baseline updated with the change.

## Session 16 (2026-12-11): chunk 24 loose ends

- **Quit asks through the shared y/n prompt** (`Game.ask_confirm`) instead of its own key loop, so it is redrawn
  after a resize and answered like the other prompts (y quits, any other key says "Never mind.").
- **The crash save can be deleted from Manage Saves** (`c`, the same key that loads it).
- **The Windows `resize_term(0, 0)` hand check is dropped**, under the s13 rule (no manual Windows testing; CI
  covers what it can). Chunk 24 is closed.

## Session 15 (2026-12-11): chunk 21 Lich and Mage (two parallel agents), chunk 24 release

- **Lich (chunk 21):** a game problem, not the bot's. Frost Ray dealt 74% of its damage (a beam at any range
  with no hit roll), about 60 damage per fight against 2-11 for its CR 4-6 peers, and Liches are a quarter to
  half of crypt spawns at depths 9-11. The Cleric survived only through mana-refilled healing (without
  Minor Healing it died in 37 of 96 slices instead of 2). Now: fireball and healing on a fixed 20-mana pool,
  no Frost Ray; CR, bolt and resistances unchanged. Same 480 slices at depths 8-11: deaths 186 → 101, Lich
  kills 120 → 31. New monster JSON field `mana` (fixed pool; default `max_mana_for`), no save change.
- **Mage (chunk 21):** the bot never cast Blink, never drank mana potions and wasted bolts on lines that hit a
  wall (the player's line to a monster is not always the monster's line back). Bot fixes plus a new self
  spell **Mage Armour** (Conjuration 1, 3 mana, `ward` effect: +2 + 0.1 × Int defense for 40 turns through
  the boosts, not saved) that the Mage starts with. Paired Mage runs, seeds 1-240: mean death depth 6.67 → 7.68,
  median 8 → 9, depth-1 deaths 43 → 26. Three starting Health Potions added only +0.19 ± 0.11 on top of
  Mage Armour, so the kit stays at one. Blink escape alone measured +0.08 (kept in the bot).
- **check** on both merged: net -23, z -3.0 (depth 9 -14, depth 11 -6), no class or depth worse; baseline
  updated in edc4860.
- **Found, left open (backlog):** ranged monsters (and spells) hit the player from beyond its sight, and the
  bot rests while a kobold or goblin archer shoots it from the dark (18 of 26 remaining Mage depth-1 deaths);
  Sir Corvin is now the top killer at depths 8-11; Arcane Sentinel still has Frost Ray; Liches are still
  43-50% of crypt spawns at depths 10-11.
- **Release sweep** (120 runs, `runs --runs 12 --seed 100/200 --max-turns 40000` per class, all died): median
  death depth 9, mean 9.38 (s12: 9 and 8.6 over 240); Warrior 10/10.3, Rogue 9/8.7, Mage 9.5/9.0, Ranger 9/8.0,
  Cleric 11/10.8; 6 deaths at depth 1-3. Killers: Lich 18 (s12: 66 of 240), Vampire 11, Sir Corvin 11.
- **Release (chunk 24, user s15):** CI (`.github/workflows/test.yml`) runs only on `v*` tags and by hand:
  `pip install .`, `progue --data-dir` from another folder, the test suite, on Linux, Windows and macOS with
  the latest Python (user: no need to test old versions; `requires-python >= 3.10` stays as the floor, checked
  locally with uv). Windows CI uses 3.14: `windows-curses` has no 3.15 wheel yet (README and release notes
  say so). The first CI runs failed only in tests that assumed Linux paths; fixed in the tests. The tag was
  moved twice before the release existed (no release had been published).

## Session 14 (2026-12-11)

- **All player files in the per-user folder** (user, s14: "all of those should be in the per user folder, too. make
  sure the uninstall accounts for them"): saves, morgues and `scores.json` join `options.json` in
  `paths.user_data_dir()` (the s13 folder, now one folder for everything rather than a config/data split, so one
  delete removes it all). On start, files an older version left in the working directory are **moved** in, not
  copied, so a save deleted at death can't come back from the old copy; nothing in the per-user folder is
  overwritten (a clash stays put and is reported), old scores are merged and the old table renamed
  `scores.json.imported`. The options read-fallback from s13 is gone (the move replaces it). `SaveManager` makes
  its folder at the first save, so a test or the harness never creates it.
- **Uninstall** (s14): there was none; `pip uninstall` can't remove user data. `progue --uninstall` lists the
  folder, asks once, deletes it (only when it is a real directory named `progue`/`PRogue`) and runs
  `python -m pip uninstall -y progue`; on Windows it prints that command instead (the running `progue.exe` is
  locked). `progue --data-dir` prints the folder.
- **Floor gold** (s14, a loose end): 1-3 piles per new dungeon level, 5-15 gold × depth each (`floor_gold` in
  `data/game.json`), drawn `$` (same letter as shopkeepers, which are walls you bump; gold is yellow and walked
  onto). Placed last in level generation, so with a run seed it shifts no earlier draw; the s12 objection (it
  draws from the run RNG) no longer applies since levels are seeded per depth. Kills and quests still pay
  directly. The bot walks to piles; `check` z +0.4 (neutral), baseline kept.
- **Auto-explore default `z`** (s14): the built-in default now matches `keybindings.json`; the test that broke
  only used `z` as an arbitrary override and now uses `v`. The dead `pRoguelike.draw()` is removed.

## Session 13 (2026-12-11)

- **No manual Windows or macOS testing** (user, s13): those goals are dropped from the plan. The only testing on
  those platforms is what a GitHub CI build can do. `docs/smoke-test.md` covers Linux only.
- **Options in a per-user folder** (user, s13): `options.json` moves to `options.user_config_dir()`
  (`%APPDATA%\PRogue`, `~/Library/Application Support/PRogue`, `$XDG_CONFIG_HOME/progue` or `~/.config/progue`),
  no new dependency (no `platformdirs`). An old `options.json` in the working directory is read while the per-user
  file is missing and left in place; the next write goes to the per-user file. Saves, morgues and `scores.json`
  stay in the working folder for now (the open question narrows to those).

## Session 12 (2026-12-10): Phase 7, chunks 22-24 and chunk 21 part 4 (four parallel agents)

- **Ranged hit chance** (chunk 15, user): keep it. Shots use the launcher's bonus, not the wielded melee
  weapon's ("why would ranged chance be affected by a melee weapon instead of the missile weapon being used").
- **Run RNG** (chunk 22): `classes/rng.py` holds one `random.Random` (`RNG`, reseeded in place) with module-level
  aliases of its methods; game code imports `from classes import rng as random`, so the change was import lines
  and existing patch targets kept working. `tests/test_rng.py` fails on `import random` or an unseeded
  `Random()` in game code and on stdlib `random.seed`/`'random.x'` patches in tests.
- **What a seed fixes** (chunk 22): the dungeon. Each new level is generated from `"{seed}:level:{depth}"` and the
  run stream resumes afterwards, so time in town doesn't change level 1. Stat rolls and quick start happen
  before seeding, so the character is not covered; quest-dependent placement can vary. In the harness every
  class gets the same dungeons at a given seed.
- **Saves** (chunk 22): 2.14 stores `seed` and `rng_state` (`getstate()`, restored last), so a reload continues
  identically. Older saves get seed `None` ("unknown"), not a fresh seed that would look like it reproduces the run.
- **Determinism fixes** (s12): data loaders read directories sorted (directory order differed between checkouts);
  unseeded shop stock now uses the run RNG; the borg remembered items and traps by `id()`, and a reused id after
  a free made runs depend on memory layout (a cold bytecode cache changed harness results); it now keeps the
  objects referenced (b11419f).
- **Options** (chunk 23): `options.json` in the working folder (beside `saves/`), not in the save file, so no
  save bump; written atomically on a toggle or a newly seen hint. Auto-pickup of ammo and gold on by default;
  gold never lies on the floor yet (kills and quests pay directly), and adding floor gold was left out because
  it would draw from the run RNG. The harness plays with fixed options (no auto-pickup, hints or more pages),
  since auto-pickup changed seeded results.
- **Keys** (chunk 23): `I` examines (shows only what the player knows), `d` drop and the old hard-coded `i`, `@`,
  `Q` now come from the bindings, so a custom keybindings file using `I` or `d` elsewhere fails with a duplicate.
  The help screen is generated from the loaded bindings.
- **Confirmations** (chunk 23): y/n (any other key cancels) before an unused fountain, `>` while Weak or worse, and
  a harmful ball spell whose burst reaches the caster (same `ball_hits` call as the cast). Raised only from key
  presses; `borg_turn` clears an open one.
- **Glyphs and colours** (chunk 23): food `,`, herbs `;`, scrolls `?`, books cyan `?` (no free symbol that isn't a
  tile or another item), potions and drinks `!`. Monster health colour: green >=75%, yellow >=50%, red, bold red
  <25%.
- **Crash handling** (chunk 24): an exception in play writes `saves/crash_save.json` (slot -1, never a player's
  slot; skipped once the run ended) and `saves/crash-<stamp>.log`, then prints both paths after curses restores
  the terminal. Ctrl+C is not a crash. Load it with main menu `2` then `c`; saving to a slot or dying removes it.
- **Writes** (chunk 24): saves, scores, morgues and options go through `atomic_io` (temp file in the same folder,
  fsync, `os.replace`).
- **Terminal** (chunk 24): minimum 40x10, below it "Terminal too small" and keys and borg turns are ignored; a
  resize interrupts walking or resting.
- **Balance, part 4** (chunk 21): caves `sight_radius` 7 -> 9 (cave archers and casters shoot from 8, so at 7
  they fired from out of view; depth 4-7 deaths halved); `UNIQUE_MAX_OUT_OF_DEPTH` 2.5 -> 1.5 (Silkweave depth 4-6,
  Corvin 9-11, Clockwork Marksman 14-17; slay-quest depths move with them). Rejected as no effect or noise: stair
  arrivals sleeping, `MONSTER_QUAFF_CHANCE`, crypt weights, Lich CR, fewer caves, unique chance; Mage potions
  unproven. The Phase 6 "drop" was mostly the borg's `id()` bug.
- **Measuring balance** (chunk 21, user: "there has to be a better way ... that doesn't take hours"): depth slices
  plus `simulate.py check` against a committed baseline, judged by McNemar's sign test on flipped slices (fails at
  total |z| 3 or one depth's 3.5). Per-cell and per-depth net counts were rejected as the rule: a neutral extra
  random draw per turn moved cells by 4 and a depth by 8. The slice character is calibrated to s12 full runs.
  Full sweeps only at milestones. A change that only reshuffles random draws passes; a baseline update goes in
  the same commit as a change meant to move balance.
- **FOV cache** (s12): `update_fov` reuses the last visible set when position, map contents, rooms (by value, not
  `id()`), Perception and sight are unchanged; harness output byte-identical, bot runs ~1.5x faster.
- **Packaging** (chunk 24): `pyproject.toml`, the repo root installs as package folder `progue`, command
  `progue`, version `0.1.0.dev0` (no tags yet), Python 3.10+, `windows-curses` on Windows only. Saves stay
  relative to the working folder (a per-user data folder is an open question).

## Session 11 (2026-12-10): Phase 6, chunks 18-20 (three parallel agents)

- **Save versions** (s11): chunk 18 themes 2.11 (`migrate_themes`), 19 monster ecology 2.12 (`migrate_ecology`),
  20 town life 2.13 (`migrate_town`); migrations run in that order after `migrate_borg`.
- **Dungeon themes** (chunk 18): bands 1-3 halls; 4-7 caves 3 : halls 1; 8-11 crypts 3 : caves 1; 12-15
  forges 3 : crypts 1; 16-20 abyss 3 : forges 1. Maze (from depth 3) and vault level (from depth 4) 6% each,
  never on depth 1 or the final level; the final level never gets caves, maze or vault. A theme weights the
  archetypes inside the depth's CR pool (never brings in other depths; falls back to uniform). Caves: animals
  x2, no doors or tension rooms, density 0.55, line of sight to 7 (9 since s12) with no lit-room rules. Crypts: undead x4,
  rooms at most 7x4, long corridors, doors 0.9, altars x3. Forges: constructs x4, forges x4. Abyss:
  abominations x4, tension x1.5. Maze: density 0.4. A themed layout that fails 10 tries falls back to halls.
- **Generator changes for every level** (chunk 18): tension rooms and vaults are sealed through an entry that
  keeps every room centre connected, else swap type with a sealable plain room (level attempts that pass:
  ~30% -> ~97%; seeded maps differ from before). Floor the `<` can't reach is walled off. Arrival zone is at
  least the theme's sight radius + 1, and den and tension spawns also keep out of it. A vault level whose vault
  stays open is regenerated (lead, at merge: one seed left it unlocked).
- **Vaults** (chunk 18): `RoomType.VAULT`, always locked when it can be (no random draw), 5-8 items, 3-5
  sleeping guards (unless `never_sleeps`).
- **Monster ecology** (chunk 19): flags `opens_doors`, `uses_items` with archetype defaults (humanoid both,
  undead doors; a few constructs and the Drider/Mind Flayer open doors in JSON). Door-blind monsters path with
  closed doors as walls; locked doors stop all. Item users pick up only healing potions and armour that beats
  their slot (cursed armour too, unrevealed), drink below 40% health (50%/action), seek items within 5 tiles;
  messages only in view, items never identified by it. A fleeing monster heads for a stair within 8 steps
  that is nearer to it than the player is and leaves for good (never one with guaranteed loot; an escaped
  unique is not slain and can return). Only the timed ambient spawn enters by a stair out of view (awake).
  Packs: the alarm passes mate to mate and re-runs each action, instead of a stored last known position.
- **Town life** (chunk 20): six townsfolk outside `Game.enemies`, on plain floor only, wander 0.5/turn,
  rescattered each town arrival; bumping talks without a turn, a second bump the same turn swaps places (so
  they never block auto-walk or the borg). Quest board `%` and bank `_` open on a bump, like shopkeepers; no new
  keys. Max 2 active quests from 3 notices redrawn per arrival. Slay: a living non-final unique, quest depth
  `max(1, ceil(2*CR - UNIQUE_MAX_OUT_OF_DEPTH - 1))`, offered up to max depth + 2, forced onto the first new
  level at or below it; 100 + 60*CR gold, 50% item. Fetch: a 0-gold quest item at depth max-1..max+2 (never
  final); 40 + 25*depth gold, 30% item. Reward items are known +1/+2 equipment for one level deeper. Paid on
  bumping the board. The bank moves whole stacks and all gold, no game time, pack items only, for the run.

## Session 10 (2026-12-10): chunk 21 part 3, deep balance

- **Measure what kills before tuning** (chunk 21). Raising deep monster health and damage (×1.12 to ×1.25 per
  CR past 3-4) moved nothing: all damage past depth 1 came from casters. Judge sweeps by deaths per depth and
  raise `--max-turns` (40k) so turn caps do not hide where runs end.
- **Loot materials follow depth** (user chose, s10): found and dropped equipment draws power `depth` - 4 to
  `depth` + 2 (10% lucky: +4 more), `loot_materials` in `data/game.json`. Shops keep their value cap; class
  kits are unchanged.
- **Armour defense weighted by slot** (user chose, s10): body armour 0.8 of material power, shield 0.4, helmet
  0.2, cloak/boots/gauntlets/bracers 0.15, girdle/amulet/ring 0.1; enchantment counts in full. Saves are
  unchanged (the weight applies when read).
- **Monster fighting skill** `monster_skill_per_cr` 0.5 into `base_damage` (attack score and damage). 3.0 put
  median deaths at depth 1-6, 1.5 at 1-9, 1.0 at 6-9, 0.5 at 6.5-10.5.
- **Deep scaling** kept at ×(1 + 0.12 per CR past 4) health and damage; uniques' JSON overrides still replace it.
- **The borg casts a bolt or beam at an adjacent foe** when it has the mana (a Mage meleed with its dagger at
  full mana and died on depth 1).

## Session 9 (2026-12-10): chunk 21 part 2, the borg

- **Monster stats from challenge rating alone** (chunk 21). The old formula multiplied CR by a depth term, so
  stats grew with depth squared (CR 10 on level 20: about 1300 HP, strength 540) while the player grows
  linearly (+10 HP, about +1.25 attack and defence per level). A level's pool already tracks depth (CR
  `(L-1)/2` to `L/2 + 0.5`), so now: HP `rand(25,45) × CR + 5`, strength `2 × (rand(3,6) + 4 × CR)`, defence
  stats from `rand(0,3) + 2.5 × CR`. Depth 1 stays close to the old numbers (median HP 26, was 21). JSON stat
  overrides (uniques, the final boss) are unchanged.
- **Food** (chunk 21): Food Ration 150 hunger (1,500 turns), Waybread 250, Berries 50; `food_spawn_chance` 0.75.
  0.8 left bots with 7-8 rations at the end; 0.65 brought starvation back.
- **Skill gain** (chunk 21): `progress_per_rank` 35 (was 12). Shields trains only when an attack misses the
  shield bearer (it trained on every attack), `shield_block` 0.3, `first_aid_heal` 0.2.
- **Starting gold** (chunk 21): 50-80 per class (was 10-40), enough for one potion or a cheap armour piece.
- **XP curve kept at ×1.5**: with the new monsters bots reach clvl 15-17 by depth 15-20.
- **The borg is part of the game** (user, s9: "keep this bot functionality in the game and accessible to players
  like Angband does with its Borg"). `classes/borg.py`; `Ctrl+B`, first press per run warns; any key stops it.
  In the game it reads only identified kinds (`knows_all=False`) and never descends without a stair
  (`forced_descent=False`); the harness sets both. A borg-played run is marked (`borg_used` in the save, morgue
  file and score row), like Angband marks borg characters; it is not removed from the score table.
- **Found traps stay a hard stop for auto-explore** (the player decides); the borg alone crosses them through
  `find_nearest_unexplored(cross_traps=True)` (disarm three times, then step over).
- **Wrap procedure** (user, s9): "wrap it" follows goldbox-remaster and grimoire-mods; the steps are in the local
  AGENTS.md.

## Session 48 (2026-12-14): shifted keys in the window

- **SDL text input stays on for the whole session** (`fc952cd`). Turning it off outside prompts left Shift+symbol
  keys unshifted (`?` read as `/`). Accepted cost: an input-method editor may show its candidate box over the
  window for players who use one.

## Session 49 (2026-12-14): dungeon ranges, the seal and the borg's tour (chunk 50)

- **Side dungeons cover random depth ranges** (user: "higher players can have somewhere to go as would lower
  players"). `dungeon_level` stays absolute, so spawns, loot and themes need no change; each `Location` gains
  `first_depth`. Starts are drawn per band (depth 1 to above the main dungeon's last level) so every world has a
  shallow and a deep one; 3-6 levels each; drawn from their own seeded stream so terrain is unchanged. The
  authored valley (older saves) keeps depth 1 starts.
- **Win condition** (user chose "keep it, also require side dungeons"): the Crown of Millhaven from Malgareth on
  the Crypt's last level, carried to Millhaven, still wins; the Crypt's last stair is sealed until the seal shard
  at the bottom of every side dungeon is claimed. Claiming a shard is what "conquered" means (saved as
  `cleared_dungeons`). Saves older than 2.24 count every side dungeon conquered, so their rules don't change
  mid-run. The goal is told in the opening message and on the character screen.
- **The borg tours**: it leaves a conquered dungeon (or the Crypt once it has been as deep as the seal allows) and
  goes to the shallowest unconquered side dungeon it has been deep enough for (first depth at most one past
  `max_depth`), else the Crypt. The balance harness counts every side dungeon conquered, so slices and the
  baseline are unchanged (check +0/-0).
- **The borg doesn't ping-pong into a fight it loses**: fleeing the same dungeon by Recall twice within two
  character levels keeps it away until it grows; with nothing else open it trains in the Crypt. Found on a
  tour run (Warrior, seed 3) recalling back and forth to a crowded depth-17 maze floor for 40,000 turns.
- **Gold artifacts are not coin piles** (bug found on the tour runs): `is_gold` matched any `material_type` `gold`,
  so picking up the Crown of Millhaven paid 10,000 gold and destroyed it, and no run could be won by picking it up.
  Coin piles are now plain gold items that are not artifacts. The harness never noticed: its runs stop at
  `'boss slain'`.
- **A monster on the arrival stair of a restored level is moved aside** (`_clear_player_tile`). A Warrior tour
  stood on the same tile as an Ogre for 175,000 turns, neither able to finish the other.
- **The borg fetches food**: hungry with nothing to eat it recalls to town; leaving for a dungeon with none it
  stops in Millhaven (once per 1,000 turns).

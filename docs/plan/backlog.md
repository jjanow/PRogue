# Backlog: open chunks

The chunks still to do, moved out of PLAN.md (2026-12-09); PLAN.md lists the next ones in order. Chunk numbers never
change: grep `^### Chunk 10 ` here. Finished chunks are in [done.md](done.md). Each chunk lists its goal, the files it
touches, its tests, the docs to update and a "done when" bar.

This plan breaks the remaining work into chunks, each about one commit (or a small PR), ordered so that every chunk builds only on chunks before it. Each chunk lists its goal, the files it touches, its tests, the docs to update and a "done when" bar.

**Acceptance criteria that apply to every chunk** (they are left out of each chunk below):

- `python -m pytest tests/` is green, and new functions and methods have tests in `tests/` that mirror `classes/`.
- Code passes pyright strict, like the rest of the codebase.
- `AGENTS.md` is updated as its maintenance rules require (new files go in the "Other Key Classes" table, new data goes in "Data Files", new fields go in "Adding Content" — all in `docs/reference/` — and architecture changes go in the relevant `docs/reference/` file).
- `README.md` controls and mechanics reflect any player-visible change.
- Any new persistent state round-trips through `save_manager` (save → load → equal), and older saves load through the existing `version` check.
- New content stays data-driven: if a feature can be expressed in `data/` JSON, it is.

## Open chunks

Chunks 57-91 (planned 2026-12-22) add character development, magic, psionics, crafting, quests and world life. They
are in build order, except that 86 (night) goes right after 75 and 80 goes after 85. "Needs" names the chunks
each one really depends on, so the rest can be reordered. The story, the
endings and every named side quest are in [story.md](story.md).

**Rules for all of 57-91**, besides the acceptance criteria above:

- Records use stable IDs and work in data packs (`docs/modding.md` updated with each new record type). An existing pack
  must still load; a changed record format gets a compatibility reader.
- Monsters and players share effects through one code path. New random content at level creation uses its own seeded
  stream, so it doesn't shift the levels that existing seeds give.
- `python tools/simulate.py check` runs on every chunk that touches combat, spawns or items. The borg must not get stuck on
  a new screen, tile or item; chunk 90 teaches it
  to use everything well. A chunk whose bar is measured in the simulator teaches the borg the minimum that bar needs.
- Every new action works in the window and in the terminal, has a key in `data/keybindings.json`, and is in the `?` help.
- New tiles follow the art rules in `docs/decisions.md`.
- **Parts:** most of these are more than one session. Split those into parts under the same number (as chunk 21 was): part 1 is
  the engine with a small working set, then content in batches (about 10 spells or powers, one craft, 3-4 quests, the perks
  of 4-5 skills). Certainly in parts: 58, 59, 61, 63, 64, 68, 71, 77, 79, 80, 85, 88. Each part leaves the game playable.

### Part A: character development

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

### Chunk 59 - Perks at skill milestones

- **Needs:** 57.
- **Goal:** values 250, 500, 700 and 1000 in a skill each offer a choice between two perks (new `data/perks.json`).
- **Examples:** Swords 250 Riposte or Lunge; Archery 500 Pinning Shot or Double Nock; Stealth 700 Vanish or Shadowstep;
  Shields 500 Shield Bash or Missile Ward; Evocation 1000 Twin Cast or Overload; First Aid 500 Field Surgery or Stimulant.
- **Design:** passive perks hook combat, casting and movement through named events. Active ones have an energy or mana cost,
  a cooldown and an entry in a new abilities menu. A pending choice waits on the skill screen and never interrupts a fight.
- **Done when:** every skill has all four milestones with working effects, choices and cooldowns survive a save, and no
  single perk moves a depth slice by more than an agreed bound in the simulator.

### Chunk 60 - Backgrounds, traits and a full character sheet

- **Needs:** 57.
- **Goal:** two characters of one class start and play differently.
- **Design:** character creation adds a background (Farmhand, Deserter, Scribe, Smuggler, Temple Orphan, Miner, Hedge Witch,
  Minstrel: starting skills, an item, a contact in town) and up to two traits with a drawback each (Night Eyes, Glass Jaw,
  Iron Stomach, Haunted, Quick Study, Bad Luck). Data in `data/backgrounds.json` and `data/traits.json`.
  The `@` screen gets pages: attributes, skills, perks, effects and where each bonus comes from, deeds.
- **Done when:** quick start still takes no extra key, old saves load with "no background", and every number on the sheet
  matches the value combat uses (tested from one source, not recomputed).

### Chunk 61 - Trainers and masteries

- **Needs:** 58, 59.
- **Goal:** gold and goals for a mid-game character.
- **Design:** trainers in towns raise a skill for gold, up to 400, each town teaching different ones; skill books found deeper
  give one-time gains above that. At level 10 a character picks a mastery that joins two skills: Spellblade, Warden, Shadow
  Archer, Battle Priest, Duelist, Beastmaster, Artificer, Mindblade (the last three open when their skills exist).
- **Done when:** training prices keep gold scarce in the simulator, and each mastery has three working abilities.

### Part B: groundwork for magic

### Chunk 62 - One system for status effects

- **Goal:** spells, psionics, perks and monsters share timed effects instead of special cases.
- **Files:** `classes/systems/`, `classes/ecs.py`, `data/status.json`, `classes/spell_system.py`, `classes/save_manager.py`.
- **Design:** data-driven effects with duration, stacking rule, resistance, tick and end message: stun, sleep, fear, charm,
  confuse, slow, haste, root, bleed, burn, chill, blind, silence, invisible, regenerate, shielded. Poison and stat boosts move
  onto it. Bosses resist loss of control and gain brief immunity after it, so no chain of stuns is a win.
- **Done when:** old poison and boosts behave exactly as before, each effect works on both the player and monsters, and the
  sidebar shows what is active.

### Chunk 63 - Allies, pets and mounts

- **Needs:** 58, 62.
- **Goal:** creatures that fight for you: tamed, summoned or hired.
- **Design:** a faction on each entity, used by targeting, AI, area damage and movement (bump swaps places). Orders: follow,
  stay, attack, guard. Followers take stairs, recall and gates with you when close. New skill Animal Taming; pets gain levels,
  need food and can die for good. Two permanent followers at most. A horse speeds overworld travel and waits outside dungeons.
  Hirelings cost gold per day at a tavern: a first plain one in each town (keeper, drinks, a singer), which chunk 88 fills out.
- **Done when:** monsters fight allies, kills by allies give reduced XP and no skill, allies never block a corridor for good,
  and a party survives stairs, save and load.

### Part C: magic and psionics

### Chunk 64 - Eight circles of magic

- **Needs:** 57, 62, 63 (summons).
- **Goal:** from 9 spells to about 40, in circles 1-8 like Ultima, with reasons to cast each.
- **Design:** new schools Illusion and Necromancy beside the three. Examples: Light, Detect Life, Unlock, Lightning (chain),
  Wall of Stone, Haste, Slow, Sleep, Invisibility, Mirror Image, Summon Familiar, Raise Skeleton, Life Drain, Cure, Dispel,
  Meteor, Time Stop, Resurrection Ward (saves you once). Casting can fail, from school skill against the circle and heavy
  armour. Optional reagents, gathered or bought, make a spell stronger; no spell needs them.
  The cast menu gets filters by school and nine quick slots.
- **Done when:** every spell has a source (book, shop or quest), monsters may use those marked for them, scripts for API
  version 1 still work, and no circle beats the next one for damage per mana.

### Chunk 65 - Mark and Recall with runes

- **Needs:** 57. (Written against the present spell list, so it can come before 64.)
- **Goal:** Ultima Online's travel magic. **Mark** binds a blank rune to the spot you stand on. **Recall**, cast on a
  marked rune, takes you there.
- **Files:** `data/spells.json`, `classes/spell_system.py`, `classes/item.py`, `classes/game.py` (`_read_recall`),
  `classes/inventory_view.py`, `data/items/misc.json`, `classes/save_manager.py`, `tests/`.
- **Design:**
  - Blank runes are items (Bookseller, Magic Shop, loot). A mark stores place kind, site ID, depth and x, y on that rune.
    A marked rune is its own item (never stacks), shows its place, and can be renamed or marked again.
  - Both are Conjuration, Mark circle 6 and Recall circle 4. They work by skill, and a failure costs mana but not the rune.
  - Marks work in towns, on the overworld and on dungeon levels. Refused only in sealed vaults and on the Crypt's last
    level; recalling or gating out of those is allowed.
  - Recall takes 3 turns to cast; damage breaks it. You land on the marked cell or the nearest free one, clear of traps.
    If that dungeon level was regenerated since (option `regenerate_levels`), you land on its up stair and are told why.
  - A mark needs you to have stood there, so runes can't skip the Crypt's seal.
  - **Runes and gates work while you carry the Crown** (user, 2026-12-22). Until chunk 78 changes the win, entering Millhaven with it
    still wins, so a rune marked there is simply a quick way home from the boss. That is accepted. Every arrival in a town uses the
    same check.
  - Each generated level gets a saved stamp, copied into the mark, since `LevelState` has no identity to compare today.
    Arrival at x, y is new code (`enter_dungeon` only lands on stairs) and handles a cell that is now a wall, door or shop.
  - One "no mark or recall here" hook, for later places too: arena, champion fights, the Mirror Floor, the Rift.
  - Scroll of Recall works as now, and asks for a target only when you carry a marked rune, for characters who can't cast. The borg takes the default. Scroll of Mark
    joins it in shops.
- **Done when:** mark, save, load and recall works for all three place kinds and across dungeons, every refusal explains
  itself and costs nothing, and old Recall scroll behaviour and its tests are unchanged.

### Chunk 66 - Gate Travel and the runebook

- **Needs:** 65.
- **Design:** Gate Travel (circle 7) opens a two-way gate to a marked rune for 30 turns. You and your allies may walk
  through, and so may monsters. A runebook holds 16 marked runes and charges from Recall scrolls; one key opens it, a letter
  goes there.
- **Look (user, 2026-12-22):** moongates look like flat 3D blue shimmering doorways with white sparkles in them. So: a tall, thin
  upright slab of light seen at a slight angle, with a lit edge to give it depth, blue bands moving through it and white sparkles
  that come and go. Gate Travel's gates share this art. Palette blues `n b B c C`, sparkles `W`; transparent around the slab.
- **Animation:** the window has none yet. Add optional frames and a frame time per tile to `tileset.json` (a tileset without
  them still loads), redraw only visible animated cells while waiting for a key, and never spend a turn or touch the run RNG.
  About 6 frames at 40 and 24 px, composed in `tools/tiles/process.py` so the slab stays still while the light moves. An option turns
  motion off (first frame only). The terminal shows a blue glyph that alternates with white, or stays blue with motion off.
- **Done when:** the gate has been looked at moving in the window at both sizes, idle CPU use stays low,
  a gate survives a save, both ends close together, and a monster that follows you keeps its health and state.

### Chunk 67 - Psionics: the system and the Psion

- **Needs:** 57, 62.
- **Goal:** power of the mind that plays unlike magic: no books, no mana, no failure, but strain.
- **Design:** a **Focus** pool from Willpower and Perception. It returns quickly out of combat and slowly in it. Powers can be
  pushed beyond Focus, which adds **Strain**; high Strain risks a nosebleed, confusion or a stunned turn. Most powers can be held
  (upkeep each turn) and are silent, so they work under silence and don't break stealth. Metal helmets halve Focus.
  Five discipline skills (0-1000): Telepathy, Telekinesis, Clairsentience, Psychometabolism, Psychoportation. Powers unlock at
  skill values and grow with them (`data/psionics.json`).
  New class **Psion** (Telepathy or Telekinesis, light gear) with starting kit, borg stat picks and class tests.
- **First powers:** Mind Thrust, Sense Minds, Force Push (into walls and traps for damage), Danger Sense, Body Armour, Dimension Hop.
- **Done when:** a Psion's depth slices land within the spread of the other five classes, and Focus, Strain and held powers
  survive a save.

### Chunk 68 - All five disciplines, wild talents and mind-monsters

- **Needs:** 63, 67. Powers that read secrets or quest clues get their content with chunks 75-80.
- **Design:** about five powers each. Telepathy: Read Thoughts (a monster's state, a townsman's secret), Suggestion,
  Terrify, Dominate. Telekinesis: Pull Item, Throw Object, Crush, Force Wall, Disarm (traps and weapons). Clairsentience: Far
  Sight, Object Reading (identify and lore), Foresee (see enemies' next moves), Read the Past (quest clues). Psychometabolism: Adrenaline,
  Heal Self, Claws, Stone Skin, Feign Death. Psychoportation: Phase Step, Swap Places, Banish, Psychic Anchor.
  Any new character has a small chance of one weak wild talent; a rare crystal can wake one. New monsters: Thought Leech, Brain
  Mole, Grey Whisperer, and a psionic boss used by a side quest. Psychic is a damage type; mindless undead and constructs are immune.
- **Done when:** each power works or explains why not, dominated bosses are impossible, and Psion play differs per discipline.

### Part D: crafting

### Chunk 69 - Gathering materials

- **Needs:** 58.
- **Goal:** the raw goods for crafting, from the world as it is.
- **Design:** Mining (ore veins and gems in dungeon walls and foothills, with a pick), Lumber (forests on the overworld),
  Herbalism (herb bushes and biome plants), Skinning (hide, bone, venom, ectoplasm from kills), and salvaging gear into part of
  its material. Ore follows the depth rules in `data/materials/`. Digging is noisy. A material pouch keeps goods out of the pack
  lists, with light weight. Sites run out and come back slowly.
- **Done when:** gathering never opens a sealed vault or the level's edge, sites persist in saves, and materials sell for so
  little that mining is no gold farm.

### Chunk 70 - Crafting core and blacksmithing

- **Needs:** 69.
- **Goal:** make and improve gear at a station.
- **Design:** `data/recipes.json` (skill, minimum, station, inputs, output, difficulty). Success and quality come from skill
  against difficulty: Shoddy, Plain, Fine, Exceptional, Masterwork (800 or more; carries your name and a title you type).
  Failure costs part of the materials. The craft screen shows what you can make, the chance and what is missing.
  Blacksmithing: weapons, metal armour, repairs of old curses' damage, and adding physical modifications from `affixes.json`.
  Forges in dungeons and at the Weaponsmith both serve.
- **Balance:** crafted gear obeys the depth limit on material power, by the ore it needs. The best craft matches good loot of the
  same depth and never beats named artifacts.
- **Done when:** a crafted item is an ordinary `Equipment` in saves, shops and identification, and no make-and-sell loop profits.

### Chunk 71 - Leather, cloth, bows and jewels

- **Needs:** 70.
- **Design:** Tailoring (leather, cloaks, boots, bags that add pack space), Fletching (bows, arrows with special heads: fire,
  barbed, blunt, rope), Jewelcraft (cut gems, rings, amulets, gem sockets in Fine or better gear), Tinkering (lockpicks, traps you
  set yourself, bombs, a clockwork scout ally).
- **Done when:** each craft has at least 12 recipes spread from 0 to 1000 and useful at its depth, and a player's own traps
  don't harm the player who knows them.

### Chunk 72 - Alchemy and cooking

- **Needs:** 69, 70.
- **Design:** Alchemy: potions, oils for blades, poisons, throwing flasks. Mixing unknown herbs discovers recipes; the result
  follows hidden traits per run (like item appearances), so experiments matter each game. Cooking: meals at a campfire or inn give
  long mild bonuses, one at a time; raw monster meat is a gamble. Safer rest beside a campfire outdoors.
- **Done when:** discovered recipes are listed and saved, no mix gives permanent stats without limit, and food still matters.

### Chunk 73 - Enchanting and inscription

- **Needs:** 64, 65, 66, 70.
- **Design:** Enchanting: break down magic gear for essence and learn its enchantment, then put it on Fine or better gear at an
  altar or the Magic Shop; the existing depth and slot rules hold. Over-reaching can curse the piece. Inscription: scrolls of
  spells you know, blank runes, the runebook, and spellbooks copied for sale. Wands with charges.
- **Done when:** enchanted gear stays inside the affix limits, scroll-making costs more than it sells for, and every curse can
  be removed in the usual ways.

### Part E: quests

### Chunk 74 - A quest engine with stages

- **Goal:** quests with steps, choices and consequences, written as data.
- **Files:** `classes/quests.py` (kept for notice-board jobs), new `classes/story.py`, `data/quests/*.json`, `classes/save_manager.py`.
- **Design:** a quest has stages; a stage has objectives (reach, kill, fetch, deliver, talk, use, craft, escort, skill check,
  wait) and leads to others by result. Conditions read flags, skills, items and
  reputation (a plain per-town number defined here; chunk 82 builds on it). Effects give rewards, set flags, spawn,
  open a way or change a townsman. Needed people and items are placed in the generated world by role ("nearest town but home",
  "a side dungeon's bottom"), from their own seeded stream. A loader check proves that every stage can be reached and finished.
  Named uniques used by a quest are owned by it: placed by the quest, kept out of random spawns, and with a fallback stage when
  that unique is already dead (old saves, or killed early).
- **Done when:** the old slay and fetch jobs work unchanged, a sample three-stage quest with a choice runs from data alone, a
  lost quest item always comes back, and packs can add quests.

### Chunk 75 - Conversations and the journal

- **Needs:** 74.
- **Design:** townsfolk talk through short dialogue trees with replies that depend on skills, background, reputation and quest
  state; rumours stay as small talk. Ask by keyword too (NAME, JOB, BYE and what you've heard of), as in Ultima. More named people
  in every town, including generated ones. The journal (`j` is taken by movement, so its key is chosen here) lists main, side and board
  quests with the current step and where to go; fast travel offers the place once known.
- **Done when:** all dialogue is data, reads well at 80x24, and no conversation can trap or soft-lock the player.

### Chunk 76 - Main quest, act I: A Lucky Town

- **Needs:** 74, 75. Story and stages: [story.md](story.md).
- **Goal:** an ordinary errand for the Crown, and the first signs that the valley's luck has a source.
- **Done when:** a new character can finish act I by about depth 4, the clues work in any order, ignoring them blocks nothing, and
  the text names real places in this run's world.

### Chunk 77 - Main quest, act II: Four Signatures

- **Needs:** 76.
- **Goal:** each side dungeon becomes the disaster its town signed away, with a Remnant to fight or answer. Uses the shards and depth
  ranges of chunk 50. Part 1 is the shared Remnant engine and one dungeon; the other three follow. Adds Harrow's site.
- **Done when:** the four can be done in any order at any depth range, fighting and answering both yield the shard, each has an answer that
  needs no single skill, Harrow has a reachable site in new worlds and in older saves, and older saves with claimed shards
  still get to read those copies.

### Chunk 78 - Main quest, act III: The Crown Above Ground, and four endings

- **Needs:** 65, 70, 77. The Carry ending's play in the Rift comes with chunk 89; until then it ends the run as a win.
- **Goal:** the Crown is the middle of the story. You carry it freely through the valley, by foot, rune or gate, and choose what becomes of
  the agreement: Renew, Default, Share or Carry it.
- **Changes the win:** the win on arrival in `Game.return_to_town` goes. A win is an act at a place: handing the Crown to the council, breaking
  it at a forge, reading the agreement in Harrow, or signing it there. Update the "Run goal" rule in `docs/decisions.md`, the goal text in
  game, the README, and the borg (it hands the Crown over in Millhaven).
- **Parts:** 1 the new win, Malgareth's talk and Renew; 2 Default with its four playable disasters; 3 Share and Carry it.
- **Done when:** entering Millhaven with the Crown by gate, rune, scroll or foot ends nothing, each ending is reachable in a test from a
  prepared state and is written to the run record and scores, every final step asks first, and a player who ignored the story can
  still win by handing over the Crown.

### Chunk 79 - Side quests in the towns

- **Needs:** 58, 68, 70, 75, 86 (some happen at night). The dozen town quests in [story.md](story.md).
- **Done when:** all twelve run from data, at least eight have two real outcomes, each names people and places in this world, and a
  test walks every branch.

### Chunk 80 - Side quests in the wilds and the deep

- **Needs:** 63, 68, 70, 75, 81 (sites), 82 (guilds), 83 (bottles), 85 (bones), 86. The sixteen quests in [story.md](story.md).
- **Design:** some are found, not given: a note on a body, a locked diary, a voice in a well. Two or three chain together.
- **Done when:** all sixteen run from data, a run sees a varied half of them, and a test walks every branch.

### Part F: a livelier world

### Chunk 81 - Places in the wilderness

- **Goal:** reasons to leave the road on Medium and larger worlds.
- **Design:** bandit camps, ruined towers, standing stones, hermits, shrines, monster lairs, wrecked wagons, hot springs, a
  travelling merchant. Small hand-made maps in `data/maps/sites/`, varied by seed, placed by biome and shown once seen. Shrines of
  eight virtues each grant a lasting small blessing for a deed done, not for gold.
- **Done when:** a Medium world has about 25 sites, all on foot from home, saves stay a sane size, and old worlds load without them.

### Chunk 82 - Guilds and reputation

- **Needs:** 58, 75.
- **Design:** reputation per town and for five guilds: the Watch, the Lantern Circle (mages), the Quiet Hand (thieves), the
  Makers (crafters), the Open Eye (psionics). Each has ranks, a short chain of jobs, a trainer, a shop and one signature reward.
  Two conflict (Watch and Quiet Hand). Theft from shops becomes possible, with witnesses, fines and a bounty.
- **Done when:** no guild choice blocks the main quest, and a hated player can always earn a way back.

### Chunk 83 - Treasure maps, fishing and buried things

- **Needs:** 58.
- **Design:** maps in five grades drawn as a patch of the real overworld without a label; dig on the spot and fight what guards
  the chest. Fishing (skill 0-1000) from shores, rivers and dungeon pools: food, odd boots, messages in bottles that start quests, and
  a legendary fish per biome.
- **Done when:** every map points to a reachable cell, and the picture shows only what the finder would have drawn.

### Chunk 84 - A house of your own

- **Needs:** 70.
- **Design:** buy a ruined house in Millhaven and repair it with gold and materials: storage, bed (the rested bonus), crafting
  stations, garden for herbs, trophy wall for boss heads and artifacts, stable. Safe to mark a rune in.
- **Done when:** its contents survive everything a save does, and storage shares the bank's code.

### Chunk 85 - Elite monsters, champions and world bosses

- **Needs:** 62.
- **Design:** elites carry one or two visible traits (Swift, Vampiric, Splitting, Warded, Burning, Mirrored) and better loot.
  A champion altar in a dungeon starts waves that end in a named boss. Six to eight new uniques, each with one trick to learn.
  Two roaming overworld bosses. Bones: a dead hero of yours may appear as a ghost with some of its gear (its
  marked runes go blank, since they name another world).
- **Done when:** the balance check has a new explained baseline, every elite can be told apart on sight, and a champion fight
  can always be left.

### Chunk 86 - Day, night, moons and weather

- **Needs:** 66 (moongates).
- **Design:** a clock with day and night, shown in the sidebar: sight outdoors shrinks at night, shops close, undead roam, some people
  and quests appear only then. Weather by climate: rain, fog, snow, storms, with small effects. Two moons steer the
  moongates: rings of stones near some towns whose destination changes with the moon.
  They use the gate art and animation of chunk 66 (blue shimmering doorway, white sparkles).
- **Done when:** nothing in the main quest waits on a time of day, waiting for morning is one key, and old saves get a clock.

### Chunk 87 - Sound and music

- **Goal:** the window gets sound. The terminal stays silent.
- **Design:** `classes/audio.py` on pygame's mixer, events named in `data/sounds.json` so packs can replace them. Music per place and
  mood (title, overworld, town, each dungeon theme, boss, victory, death) and about 60 effects, made on u2 with the music and sound
  models and picked by ear. Volume options for both, mute key, and no error on a machine without audio.
- **Before building:** check that each model's license allows shipping its output in a public repo; keep the total under about
  30 MB (Ogg); add the file types to the package data.
- **Done when:** the game plays with audio missing, the tests need no sound device, and each event has a sound or is listed as silent.

### Chunk 88 - Tavern games, the arena and bounties

- **Needs:** 63, 75.
- **Design:** a tavern in each town: dice and a card game against people who cheat (Perception and Telepathy notice), drinking, songs
  that hint at secrets, hirelings. An arena with ranked fights, wagers and a champion's belt. Weekly bounties on elites.
- **Done when:** no wager has a positive expected value without skill, and arena fights can't lose quest items.

### Chunk 89 - Codex, deeds and the Rift

- **Needs:** 78.
- **Design:** a codex that fills as you meet monsters, items, places and lore pages. Deeds (achievements) kept per user across runs,
  which open new backgrounds and starting kits, never raw power. After a win, play on: the Rift is an endless dungeon past depth 20
  with changing rules per floor and its own score table. This is where skills reach 1000.
- **Done when:** unlocks are cosmetic or sideways, deeds and scores survive an update, and depth 40 can be generated and played.

### Part G: milestone

### Chunk 90 - The borg and balance for the full game

- **Needs:** the chunks above that have been built.
- **Goal:** the borg uses perks, new spells, psionics, crafting, runes and allies, and does the main quest; then one full balance
  milestone with sweeps for all six classes.
- **Done when:** no class is beyond the agreed spread, main skills land where chunk 58 says, and short tours (90 s, as decided) show
  no dead ends.

### Chunk 91 - Release

- **Goal:** README, `docs/modding.md` and help match the game; a new-player introduction of ten hints; release notes by hand.
- **Done when:** the user approves the version and the tag (the tag starts CI).

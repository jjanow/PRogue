# Changelog

What changed in PRogue, for players, newest first. Before 0.1.0 everything is listed under the
development phases it arrived in.

## Unreleased

### Your character
- **Backgrounds and traits.** A new character picks one of eight backgrounds (starting skills, an
  item, and someone in town who knows you) and up to two traits, each with a drawback. Quick
  Start picks a background for you and still needs no extra key.
- **A full character sheet** (`@`): pages for attributes, combat, skills, effects and deeds,
  showing where every bonus comes from.
- **Skills now run from 0 to 1000** and rise a point at a time, with titles from Novice to
  Grandmaster. Learning keeps its old pace, but every point counts instead of every hundred.
  A level gives 20 skill points, and a purchase adds 10 to a skill, at a higher price than
  before, so practice matters most. The skill screen (`S`)
  shows each value, its title and what it does now. Older saves are converted.
- **Perks.** At 250, 500, 700 and 1000 in a skill you choose one of two perks for good: on the
  skill screen (`S`) press `*`. So far Swords, Daggers, Axes, Blunt Weapons, Polearms, Thrown
  Weapons, Dual Wielding, Shields, Archery, Stealth, Backstab, Lockpicking, Evocation, Conjuration,
  Restoration and First Aid have them. Some always work, others are abilities you use with the
  new `a` key. Characters from older saves can choose at once for every milestone they have
  passed. Other skills get theirs later.
- **Masteries.** From level 10 you choose one of five for good, each joining two skills: Spellblade,
  Warden, Shadow Archer, Battle Priest or Duelist. It needs 150 in both skills and gives three
  abilities, at once and at 300 and 500 in both. Choose it where you choose perks (`S`, then `*`).
  Characters of level 10 or more from older saves can choose at once.
- **You learn from challenges.** An attempt teaches most when it is about as hard as you are
  skilled, nothing when it is far too easy, and failure teaches too. The same monster, lock
  or trap teaches less each time.
- **Ten new skills**: Unarmed, Light Armour, Heavy Armour, Dodging, Perception, Meditation,
  Bartering, Item Lore, Tracking and Survival. `+` and `-` turn the skill screen's pages.
- **Trainers** in the towns teach skills for gold, up to 400; walk into one to see what they
  teach. Each town has different ones. **Treatises**, found from depth 4 on and sometimes at
  the Bookseller, raise a skill further, once each. In the window every trainer has a look of
  their own.
- **The status bar shows every effect on you**, good and bad. Behind it is one new set of rules
  for effects such as stun, fear, sleep and slow, shared by you and the monsters. Bosses shrug
  off loss of control faster, and neither you nor a boss can be held forever. No monster or
  spell in the base game uses the new effects yet; data packs can.

### Controls
- **Hold a movement key to keep walking**, in the terminal and in the window. Each key repeat
  is one step (or one attack). It stops when a new monster comes into view, you get hurt,
  you change level, you find a trap, or a prompt or screen opens; press the key again to
  carry on.

### Running the game
- **Launcher scripts**: `./progue.sh` (Linux, macOS) and `progue.cmd` (Windows) in the
  game folder find a suitable Python (3.10 or newer, with curses) and start the game. Set
  `PYTHON` to choose one; options such as `--data-dir` are passed on.

### Graphical window
- **One art style everywhere.** Towns, dungeons, items and monsters are redrawn to match the
  overworld: chunky pixels in one palette of 32 colours. Each dungeon theme has its own walls
  (brown rock in the caves, dark red brick in the forges, and so on), and you and the monsters
  look the same above and below ground.
- **Each shop has its own sign** in the window: a sack for the General Store, a
  shield for the Armorer, a sword for the Weaponsmith, a flask for the Alchemist, an
  orb for the Magic Shop, a book for the Bookseller and a golden sun for the Temple, instead
  of the same merchant everywhere. Dungeon shops use the same signs.

### Mods
- **Data packs.** Copy a pack into `mods/` in your per-user folder and enable it on the new
  main menu **6) Mods** screen. Press a letter to enable or disable a pack, or Shift and the
  letter to load it earlier. Packs add or replace monsters, items, materials, spells and
  dungeon spawn tables. A later pack wins, and conflicts and broken packs are reported.
  `progue --mods` prints the same report. Saves remember their packs: a save whose pack is
  missing names it and stays safe until you put the pack back. See `docs/modding.md` and the
  example pack in `examples/packs/ashen-wilds/`.

### Monsters
- **New undead: the Sepulchre Warden** (`Y`, depths 10-12, mostly in the crypts). A slow,
  armoured tomb guardian that shrugs off part of every physical blow and can sap your
  Dexterity with its grip; fire hurts it more. Liches are now about a third of crypt monsters
  at depths 10-11 instead of almost half.

### Balance
- **Sir Corvin the Unburied no longer regenerates**, and hits a little softer. He was the top
  killer at depths 8-11, healing almost his whole health back during a fight.
- **The Arcane Sentinel lost Frost Ray** and has only enough mana for two or three Magic
  Missiles a fight.

### Fixes
- **Delete the crash save.** Manage Save Games lists the crash recovery save; delete it with
  `d`, then `c`.
- **The quit question survives a window resize.** Pressing `Q` asks y/n as before, but the
  question is now redrawn if you resize the terminal while it is showing. Any key other than
  `y` cancels.
- **Archers need to see you.** A ranged monster shoots only when it has its own line of sight
  to you (it may still stand in the dark beyond yours); a shot can no longer slip between two
  wall corners it can't see past.
- **The borg doesn't rest under fire.** For a while after a monster shoots or casts, the borg
  keeps moving (exploring, heading for the stairs) instead of resting or trying unknown items,
  so an archer in the dark no longer shoots it down while it rests.

## 0.1.0 (2026-12-11)

The first tagged release.

### Seeds
- **Shareable runs.** After creating a character you can type a seed (a number or any text;
  blank picks one). The same seed and character give the same dungeon levels. The seed is
  shown on the character sheet, the end screen and in the morgue file, and a saved game
  carries on exactly where it left off. Saves from earlier versions load with the seed
  "unknown".

### Easier to play
- **Examine (`I`)** an item to read what you know about it.
- **Confirmations** before drinking from a fountain you haven't tried on this level, going
  down the stairs while Weak or worse, and casting a ball spell whose blast would hit you.
- **Options (`=`):** auto-pickup of ammo (on) and gold, tutorial hints for a first run, and a
  `-- more --` prompt when a turn has more messages than fit. Saved in `options.json` in your
  per-user folder (below).
- **Gold on the floor.** Each dungeon level has one to three piles of gold (`$`), 5-15 gold
  per level of depth each. Walking onto one picks it up (gold auto-pickup, on by default).
- **Auto-explore is `z`** out of the box, also without a `keybindings.json` (it was `0`).
- **Monster letters show their health:** green, yellow, red, bold red when nearly dead.
- The help screen lists your own keys from `keybindings.json`; `d` (drop) and `I` can be
  rebound like every other key.
- Food is `,`, herbs `;`, scrolls `?` (spellbooks a cyan `?`), potions stay `!`.
- `f` with nothing in sight says "No target in sight." instead of aiming at yourself.
- The auto-player (`Ctrl+B`) plays casters better: it only casts when the spell can reach
  its target, drinks a mana potion when it runs dry, Blinks away when badly hurt and puts up
  Mage Armour when a monster closes in.

### Balance
- Caves: you now see 9 tiles (was 7), so cave archers no longer shoot you from the dark.
- Uniques turn up at most 1.5 challenge rating above a level's usual monsters (was 2.5):
  Old Mother Silkweave from depth 4, Sir Corvin from depth 9. Slay quests for them point
  one level deeper.
- **Liches are no longer a wall at depths 8-11.** They lost Frost Ray and have a smaller mana
  pool (20), so they throw a fireball or two and heal once rather than draining you with
  beams; their necrotic bolt is unchanged. Close the distance: a Lich won't throw a fireball
  at you from point-blank range. (Monster files can now set a caster's `mana`.)
- **New spell: Mage Armour** (Conjuration, level 1, 3 mana): raises your defense for 40 turns,
  more with Intelligence. Mages start with it; others can learn it from a Spellbook of Mage
  Armour. The ward ends if you save and reload.

### Release hardening
- **All your files in one per-user folder.** Saves, morgue files, the high-score table and
  options now live in `~/.config/progue/` on Linux (or `$XDG_CONFIG_HOME/progue`),
  `~/Library/Application Support/PRogue` on macOS and `%APPDATA%\PRogue` on Windows, whichever
  folder you start the game from. `progue --data-dir` prints the folder. Starting the game
  from a folder where an earlier build left `saves/`, `morgues/`, `scores.json` or
  `options.json` moves them in; nothing already in the per-user folder is overwritten, and
  old high scores are merged in.
- **Uninstall:** `progue --uninstall` lists your files, asks once, deletes them and runs
  `pip uninstall progue`. A plain `pip uninstall progue` keeps your saves.
- **Install it like any other program.** `pip install .` from a checkout installs a `progue`
  command (Python 3.10 or newer). On Windows, `windows-curses` is installed with it; it has
  no build for Python 3.15 yet, so use Python 3.14 or older there. Running
  `python pRoguelike.py` from a checkout still works.
- **Saves can't be half-written any more.** Save files, the high-score table and morgue files
  are written to a temporary file first and swapped in, so a crash or power cut during a save
  leaves the previous save intact.
- **A crash no longer loses your game.** If the game hits an error, it saves your character to
  a separate crash save (`saves/crash_save.json` in the per-user folder; your own save slots are left alone), writes
  the error report next to it (`saves/crash-<date>-<time>.log`), puts the terminal back to
  normal and tells you where both went. Load the crash save from the main menu: **2) Load
  Existing Save**, then **c) Crash recovery save**. Dying in a game loaded from it deletes it,
  as with any slot, and saving it to one of your slots removes it. Please attach the error
  report when you report the bug.
- **Resizing the terminal works.** The screen redraws at the new size and the map view
  re-centres. Below 40x10 the game shows "Terminal too small" until the window is big enough
  again, instead of crashing; keys do nothing while it shows.
- `CHANGELOG.md` (this file) and a manual test checklist (`docs/smoke-test.md`).

## Phase 6: a living world
- **Dungeon themes by depth:** caves, mazes, crypts and other level styles with their own
  monsters, room mix, wall colour and sight range; rare special levels and sealed vaults.
- **Monster ecology:** humanoids and undead open doors; monsters drink healing potions, pick up
  and wear armour, flee up or down stairs when beaten, and new arrivals come down the stairs.
  Packs stay together and raise the alarm for each other.
- **Town life in Millhaven:** townsfolk who share rumours, a quest board with slay and fetch
  quests for gold and items, and a bank for gold and items.

## Phase 5: character progression
- **Every stat matters:** Perception widens your sight in corridors and spots sleepers,
  Willpower resists drain, Intelligence hints at unknown potions and scrolls, Charisma and
  Appearance change shop prices.
- **Skills:** weapon skills, Stealth, Backstab, Dual Wielding, Lockpicking, First Aid, spell
  schools and more, trained by use and by points from levelling up (`S` opens the skill screen).
  Locked doors can be picked or bashed.
- **Character classes** with their own starting kit, skills, spells and gold, plus free skill
  picks at creation.
- **The borg** (`Ctrl+B`): an auto-player that plays your character until you press a key; runs
  it touched are marked in the high-score table.

## Phase 4: items and economy
- **Item identification:** potions, scrolls, rings and amulets have random appearances each
  game; using or wearing them identifies them; enchantments and curses show over time.
- **Magic:** spellbooks, mana, bolt, beam and ball spells; some monsters cast too (`Z` casts).
- **Shops** in Millhaven and the odd dungeon shop, a temple for healing and curse removal, and
  prices that depend on your Charisma and Appearance.
- **Room features:** altars (sacrifice and pray), fountains, forges and herb bushes.
- **Traps** are hidden until found: search (`s`), disarm (`D`), and a range of trap effects.

## Phase 3: combat depth
- **Ranged combat and throwing:** bows and slings with ammunition, thrown items, a targeting
  cursor.
- **Monster abilities:** ranged attacks, spells, poison, stat drain, gold theft, fleeing,
  resistances, regeneration, invisibility and packs; a full monster content pass and uniques.

## Phase 2: shared groundwork
- **Look and targeting** (`x`), a scrollable **message log**, and **persistent levels**:
  levels you leave stay as you left them when you come back.

## Phase 1: a complete game
- **Permadeath** with a death screen, a morgue file per run and a high-score table.
- **A way to win:** carry the quest artifact from the final depth back to town.
- **Hunger and poison** that matter.

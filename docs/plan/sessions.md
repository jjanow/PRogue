# Session history

Older status notes and the per-session log, moved out of PLAN.md (2026-12-09). Newest first. `git log` has the rest.

## Session 2026-12-22, fifty-second (from PLAN.md "Last session")

2026-12-22 (fifty-second session). Planning only, no game code changed: chunks 57-91 written, with the main quest "What the
Valley Owes" and 28 side quests in `story.md`. User's rulings: moongates are flat 3D blue shimmering doorways with white
sparkles; runes and gates work while carrying the Crown. Next: chunk 57. No open questions.

## Session 2026-12-21, fifty-first (from PLAN.md "Last session")

2026-12-21 (fifty-first session). Chunk 55: towns, dungeons, items and figures now share the overworld's Ultima V style,
and each dungeon theme has its own walls. Chunk 56: the test suite went from 2,074 to 1,643 tests (user: too many for a
small game) with 0.1% of covered branches lost. All pass; check +0/-0. No open questions.

## Session 2026-12-21, fiftieth (from PLAN.md "Last session")

2026-12-21 (fiftieth session). Chunks 51-54, in four parallel lanes: the overworld is now a simulated world (geography
only, user) of a size and climate the player chooses, drawn with connected tiles made on u2 in the style of Ultima V on
the Amiga. 2,074 tests passed; check +0/-0; borg toured Medium and Huge worlds. No open questions.

## Session 2026-12-14, forty-ninth (from PLAN.md "Last session")

2026-12-14 (forty-ninth session). Chunk 50: random depth ranges for side dungeons, the seal on the Crypt's last
stair (one shard per side dungeon; save 2.24), the goal told in game, and a touring borg (retreat memory, food
trips, locked doors). Fixed: the gold Crown turned into coins on pickup (no win was possible), a monster on the
arrival stair. Borg tours from Millhaven: Mage and Cleric won. 1,864 tests passed; check +0/-0. Borg checks now
stay ~90 s (user).

## Session 2026-12-14, forty-eighth (from PLAN.md "Last session")

2026-12-14 (forty-eighth session). Fix `fc952cd`: `?` and `@` did nothing in the window. With SDL text input
off, Shift+/ arrived as `/` and Shift+2 as `2`; text input now stays on (text events ignored outside prompts).
Reproduced and checked with xdotool on Xvfb. 1,847 tests passed.

## Session 2026-12-14, forty-seventh (from PLAN.md "Last session")

2026-12-14 (forty-seventh session). Chunk 49 (`3305f1b`): the 3× rest multiplier now covers health
(`rest_regen_multiplier`), and Constitution shortens the natural healing interval (1 turn per 4 Con over 10, at
most 3). Mana already scaled with Willpower. Check z +0.8, new baseline. Cleric resting 27% → 14% of turns.
1,846 tests passed; strict Pyright clean on changed code.

## Session 2026-12-14, forty-sixth (from PLAN.md "Last session")

2026-12-14 (forty-sixth session). Chunk 48 (`b1050bc`): mana comes back 3× as fast while resting; the borg rests
for mana below a small reserve, to 80%, and never in town (Mage resting 60% → 35% of turns). Regen gear was
already in drops; a test keeps it there. The balance check is now 100 slices (about 15 s) with a new baseline;
the change was neutral on the old 540-slice check. 1,842 tests passed; strict Pyright clean on changed code.

## Session 2026-12-14, forty-fifth (from PLAN.md "Last session")

2026-12-14 (forty-fifth session). Open questions answered: chunk 46's baseline accepted, no chunk 48, Windows
and macOS checked only on GitHub runners. Added a CI step (`tools/ci_window_check.py`); a dispatched run
(49412309677) opened the window with the `windows` and `cocoa` drivers. The same run showed a tile test needing
Pillow on every leg; fixed (`23d707d`). 1,830 tests passed (1,828 + 2 skipped without Pillow); strict Pyright
clean on changed code.

## Session 2026-12-14, forty-fourth (from PLAN.md "Last session")

2026-12-14 (forty-fourth session). Chunks 45-47: Python mod scripting (unsandboxed, API version 1, errors
reported at the hook, state saved), duplicate base items removed (Siege Crossbow kept at 4-9, range 12, weight
8), and the window as the default frontend. Checked a fresh `pip install .` on Xvfb, and the no-display and
dead-display fallbacks under a pty (the second found SDL falling back to the desktop's Wayland socket; Linux
now pins `x11` when only `DISPLAY` is set). 1,827 tests passed; strict Pyright clean on changed code.

## Session 2026-12-14, forty-third (from PLAN.md "Last session")

2026-12-14 (forty-third session). Holding a movement key keeps walking in the window and the terminal, and stops
when a new monster appears, the player is hurt, the map changes, a trap is found or a prompt opens (checked with
real key holds on Xvfb). Removed the chunk 41 pilot review images, pilot atlases and sample dungeon; the shipped
tiles and their masters stay. 1,777 tests passed; strict Pyright clean on changed code.

## Session 2026-12-14, forty-second (from PLAN.md "Last session")

2026-12-14 (forty-second session). The user played the window; the tiles were fine except one merchant for every
shop. Generated seven shop signs on u2 (batch 5, `town.shopkeeper.<shop id>`, merchant as fallback). Installed
pygame-ce for the system Python. 1,772 tests passed; strict Pyright clean on changed code.

## Session 2026-12-14, forty-first (from PLAN.md "Last session")

2026-12-14 (forty-first session). Chunk 44: data packs with a Mods screen, `progue --mods`, merge diagnostics,
validation through the real loaders, an example pack and pinned save packs (2.22). 1,771 tests passed with
pygame-ce; strict Pyright clean on changed code; `simulate.py check` identical to HEAD.

## Session 2026-12-14, fortieth (from PLAN.md "Last session")

2026-12-14 (fortieth session). Chunk 43: generated four art batches on u2 (three seeds per tile, the zombie
redone paler), shipped them with fallback chains and floor underlays, and checked an installed wheel, a missing
asset and a save made without a display. 1,718 tests passed with graphics; strict Pyright clean on changed code.

## Session 2026-12-14, thirty-ninth (from PLAN.md "Last session")

2026-12-14 (thirty-ninth session). The terminal borg had become 1.7× slower since chunk 40's shared map
snapshot (2.78 → 4.82 ms per turn). Shared terrain appearances and named-tuple map cells bring it to 3.39 ms
with the snapshot unchanged (`20152a0`). All 1696 tests passed; Pyright is not installed on this machine.

## Session 2026-12-14, thirty-eighth (from PLAN.md "Last session")

2026-12-14 (thirty-eighth session). Finished the graphical play option with shared character creation, save and
load, menus and turn handling. Verified the checkout and installed wheel, 1,708 tests with graphics enabled,
and real windows on Linux and Windows.

## Session 2026-12-14, thirty-seventh (from PLAN.md "Last session")

2026-12-14 (thirty-seventh session). Added data packs and gameplay scripting to the roadmap after the graphical
release. Planned stable content IDs, explicit load order, conflict reporting, save compatibility, and a versioned
script API with access to the run RNG.

## Session 2026-12-14, thirty-sixth (from PLAN.md "Last session")

2026-12-14 (thirty-sixth session). Compared native 16, 24, 32, and 40 px tiles and selected 40 px by default,
with 24 px for compact play. Added an external tileset manifest and recorded moddable game data and assets
as a standing design principle. All 1702 tests and 269 subtests passed, and strict Pyright passed for the changed files.

## Session 2026-12-14, thirty-fifth (from PLAN.md "Last session")

2026-12-14 (thirty-fifth session). Built the playable dungeon pilot and generated seven sample tiles on u2.
Compared 16 and 24 px at native scale and zoomed in. Smoke-tested Linux X11 and native Windows on u2. All 1698
tests and 260 subtests passed. Strict Pyright reported no issues in the changed Python files. The tile style,
size, and production asset list are ready for owner review.

## Session 2026-12-14, thirty-fourth (from PLAN.md "Last session")

2026-12-14 (thirty-fourth session). Completed the shared map view for all three map contexts. Snapshot tests cover
viewport edges, visibility, targeting, unidentified items and seeded state. All 1694 tests and 246 subtests passed.
Strict Pyright found no issues in the changed Python files. All 300 compared terminal frames matched.

## Session 2026-12-14, thirty-third (from PLAN.md "Last session")

2026-12-14 (thirty-third session). Planned an optional graphical window with shared controls, visibility and saves.
All shipped graphical artwork will come from u2 or u3. The playable pilot will guide the choice of style, tile size
and asset list. Plan links, chunk numbers and formatting verified.

## Session 2026-12-14, thirty-second (from PLAN.md "Last session")

2026-12-14 (thirty-second session). Organized the pack into categories with filters and three sort orders.
Inventory, examine, and drop share the display order and fit item letters to the terminal height. All 1687
tests, 241 subtests, and the 540-slice balance check pass. Strict Pyright diagnostics match the previous tree.

## Session 2026-12-14, thirty-first (from PLAN.md "Last session")

2026-12-14 (thirty-first session). Completed the borg gear comparison update. It weighs visible mods, material
bonuses, and known enchantments against the character's skills and ammunition. All 1681 tests, 227 subtests,
and the 540-slice balance check pass. Strict Pyright reports the same diagnostics as before the change.

## Session 2026-12-14, thirtieth (from PLAN.md "Last session")

2026-12-14 (thirtieth session). Completed Recall, Booksellers, and borg magic use. Fixed premature stops after
long exploration and after opening doors on exit routes. Replayed the affected depth-10 save through the
descent to depth 11. All 1674 tests, 227 subtests, and the 540-slice balance check pass.
Strict Pyright reports the same 20 diagnostics as the previous commit.

## Session 2026-12-14, twenty-ninth (from PLAN.md "Last session")

2026-12-14 (twenty-ninth session). Completed seeded valleys and the magic-item audit. Verified routes on
100 generated worlds and tested travel, resizing, and save compatibility. All 1650 tests, 221 subtests, and
540 balance slices pass. Strict Pyright reports the same 20 pre-existing diagnostics.

## Session 2026-12-14, twenty-eighth (from PLAN.md "Last session")

2026-12-14 (twenty-eighth session). Reworked equipment loot and artifacts and wrapped optional dungeon
regeneration (`e684531`). Added the full magic-item audit as Chunk 35.

## Session 2026-12-14, twenty-seventh (from PLAN.md "Last session")

2026-12-14 (twenty-seventh session). Expanded Millhaven Valley, added town and world travel menus, and
migrated saves to 2.18 (`a611036`). Verified that all sites are reachable and checked both menus at
40×10 and 80×24. Added configurable procedural overworld generation as Chunk 33.

## Session 2026-12-14, twenty-sixth (from PLAN.md "Last session")

2026-12-14 (twenty-sixth session). Finished configurable dungeon respawns and hidden monster placement
(`bf7d099`). The 540-slice check passed against the existing baseline. Verified hidden placement on
320 generated levels, including 64 boss arenas.

## Session 2026-12-12, twenty-fifth (from PLAN.md "Last session")

2026-12-12 (twenty-fifth session). Finished borg shopping, prayer, and deliberate use of Identify (`45a45cc`).
The 540-slice check passed against the existing baseline, with three new Mage survivals and no new deaths.

## Session 2026-12-11, twenty-fourth (from PLAN.md "Last session")

2026-12-11 (twenty-fourth session). The Mage recovers 0.1 extra mana per turn and Evocation grants
1.5 power per rank (`6cbb3cb`). In 24 paired Mage trials from the starting kit, 18 reached depth 8
within 12,000 turns, up from 2. Refreshed the 540-slice balance baseline.

## Session 2026-12-11, twenty-third (from PLAN.md "Last session")

2026-12-11 (twenty-third session). Fixed borg routing through dungeon shopkeepers and pursuit when a
monster slips out of view (`39a510b`). Both targeted Mage slices reached depth 3. The balance check passed
against the existing baseline (z +1.4).

## Session 2026-12-11, twenty-second (from PLAN.md "Last session")

2026-12-11 (twenty-second session). Mind Flayers spawn with Magic Missile and 12 mana (`d550676`). In 320
paired slices starting at depths 12–15, deaths to Mind Flayers fell from 12 to 2 and all deaths from 37 to 18.
Updated the balance baseline.

## Session 2026-12-11, twenty-first (from PLAN.md "Last session")

2026-12-11 (twenty-first session). Completed chunks 25–29 in `f4bf59e`. XP scales by relative level, players
pick two stats at level-up, and dark rooms slow deep exploration. Redrew Millhaven and added the scrolling
valley with timed walking, encounters, and fast travel. Saves migrate to 2.17.

## Session 2026-12-11, twentieth (from PLAN.md "Last session")

2026-12-11 (twentieth session): planning only, nothing implemented. User finds the game too fast; a 12-run
sweep measured it (clvl 4.5 after depth 1, 8 after depth 3; ~6,500-turn Warrior runs). Phase 8 added to
backlog.md: chunks 25-27 (pacing) and 28-29 (town redraw, overworld). Bigger dungeon maps not taken for now.

## Session 2026-12-11, nineteenth (from PLAN.md "Last session")

2026-12-11 (nineteenth session): launcher scripts in the repo root: `progue.sh` (finds Python 3.10+ with
curses or uses `$PYTHON`, follows symlinks, warns under 80 columns, passes arguments on) and `progue.cmd`
for Windows; `tests/test_launcher.py`. README and AGENTS.md updated.

## Session 2026-12-11, eighteenth (from PLAN.md "Last session")

2026-12-11 (eighteenth session): user couldn't find the speed setting on `=` (it had no letter: you typed
digits blind, and it reset every game). Now `e` walking speed and `f` a new borg speed open a number prompt
(0-1000 ms) and both are saved in `options.json`; the debug menu's walk-speed keys `w`/`p` are gone. 1539 tests
pass; pyright unchanged (18).

## Session 2026-12-11, seventeenth (from PLAN.md "Last session")

2026-12-11 (seventeenth session): chunk 21's four open items in four parallel agents. Monsters shoot only with
their own line of sight (user: from beyond the player's sight is fine); the borg keeps moving under fire (Mage
depth-1 deaths 12 → 0 of 200). Sir Corvin: no regeneration, strength 75. Arcane Sentinel: no Frost Ray, 6 mana.
New undead Sepulchre Warden (crypt Lich share 44% → 31%). `check` z -2.5, baseline updated. 1533 tests pass;
pyright unchanged (18).

## Session 2026-12-11, sixteenth (from PLAN.md "Last session")

2026-12-11 (sixteenth session): chunk 24 closed. Manage Saves deletes the crash save (`c`); the quit y/n prompt
goes through `Game.ask_confirm`, so it is redrawn after a resize. The Windows `resize_term` hand check is dropped
(s13 rule). 1523 tests pass; pyright unchanged (18).

## Session 2026-12-11, fifteenth (from PLAN.md "Last session")

2026-12-11 (fifteenth session): chunk 21 in two parallel lanes: the Lich lost Frost Ray and got a fixed 20
mana (new monster field `mana`; depth 8-11 slice deaths 186 → 101); the Mage got Mage Armour (new `ward`
spell effect) and the bot casts sensibly (Mage median 8 → 9). Baseline updated. Chunk 24: CI on tags, latest
Python (user), 3.10 test fix, version 0.1.0 tagged and released with notes.

## Session 2026-12-11, fourteenth (from PLAN.md "Last session")

2026-12-11 (fourteenth session): user answered the open question: saves, morgues and `scores.json` join
options in the per-user folder (`classes/paths.py`; old files in the start folder are moved in), and a new
`progue --uninstall` deletes it and the package. Loose ends done: floor gold, auto-explore default `z`, dead
`draw()` removed. `check` z +0.4. 1506 tests pass; pyright unchanged (18).

## Session 2026-12-11, thirteenth (from PLAN.md "Last session")

2026-12-11 (thirteenth session): user dropped every manual Windows/macOS testing goal (only what a GitHub CI
build can check; `docs/smoke-test.md` is Linux only). `options.json` moved to a per-user config folder
(`options.user_config_dir`, old working-folder file read as a fallback). 1487 tests pass; pyright unchanged (18).

## Session 2026-12-10/11, twelfth (from PLAN.md "Last session")

2026-12-10/11 (twelfth session): Phase 7 in parallel, four agents in worktrees (22 seeds, 23 UX, 24 release, 21
part 4 balance), merged 22 → 24 → 23 → 21. Found and fixed bot runs depending on memory layout (`id()` reuse);
the s11 "Phase 6 drop" was mostly that noise. User asked for faster balance testing than hours of sweeps: depth
slices plus `simulate.py check` (paired seeds, McNemar sign test, ~1 min, validated on neutral and real changes)
and an FOV cache (bot ~1.5x faster). Ranged-hit question answered: keep the launcher bonus.

## Session 2026-12-10, eleventh (from PLAN.md "Last session")

2026-12-10 (eleventh session): Phase 6 in parallel, one agent per chunk in its own worktree (18 themes, 19
ecology, 20 town), merged into main with save versions 2.11-2.13 chained. At merge: a vault level whose vault
can't be sealed is now regenerated. Same-seed bot comparison per chunk found the combined drop (chunk 21 part
4). Merges fa04b0b, bba71eb, e1b7357 and the wrap commit.

## Session 2026-12-10, tenth (from PLAN.md "Last session")

2026-12-10 (tenth session): chunk 21 part 3 in eight sweeps (ten processes, 40k-turn cap). Deep monster
scaling alone moved nothing; instrumented runs found monster melee never landed past depth 1 (any-depth
materials, full material defense per slot). Fixed both (user's choice), added monster fighting skill, the
borg casts bolts at adjacent foes. Commits e7ebfd0 and the wrap commit.

## Session 2026-12-10, ninth (from PLAN.md "Last session")

2026-12-10 (ninth session): chunk 21 part 2, four bot sweeps (two at 30 runs, two at 50, run one process per
class): monster formula, food, skills, gold; found that "no stair" levels and Cleric turn caps were the bot
stopping at a found trap. Made the bot a game feature on the user's request (the borg, Ctrl+B; pty and `screen`
smoke test). Adopted the goldbox/grimoire wrap procedure (AGENTS.md). Commit 8c50cfb.

## Session 2026-12-10, eighth (from PLAN.md "Last session")

2026-12-10 (eighth session): replaced the hand play-test with a simulation harness (chunk 21 part 1):
`tools/simulate.py`, a bot and six probes; two 30-run sweeps (the second after fixing the bot's eating); FOV
bounded to the player's room (bot 5x faster, same result). Commits 08ed01a, 31ad0ca, 07f9310.

## Session 2026-12-10, seventh (from PLAN.md "Last session")

2026-12-10 (seventh session): chunks 15, 16 and 17 built one after another by three agents on branches in the
main checkout, each reviewed (suite, pyright, diff) and fast-forwarded into main; 16 and 17 smoke-tested in a pty
through character creation, save and load (every class created, Mage cast Blink).

## Session 2026-12-10, sixth (from PLAN.md "Last session")

2026-12-10 (sixth session): chunks 12, 13 and 14 built by three agents in parallel worktrees, merged in order
(12 fast-forward, then 13 and 14 with save migrations chained 2.5 → 2.6 → 2.7); merged result smoke-tested
headless (shop, forge and traps on one level through cache, save/load and town return) and launched in a pty.

## Session 2026-12-10, fifth (from PLAN.md "Last session")

2026-12-10 (fifth session): chunk 11 magic built, unit-tested (47 tests) and play-tested in the real game as an
Elf (pty driver; test save in slot 7, deleted; the user's slot 1 save only read).

## Session 2026-12-10, fourth (from PLAN.md "Last session")

2026-12-10 (fourth session): chunks 6 and 10 built by two agents in parallel worktrees, chunk 6 rebased on
chunk 10 (save migrations chained), both merged to main and play-tested together in the real game (pty driver,
scratch only). Found: debug menu `d`/`i` never fire (noted in chunk 10, done.md).

## Session 2026-12-10, third (from PLAN.md "Last session")

2026-12-10 (third session): chunk 7 play-tested and fixed, chunks 8 and 9 built and checked in the running game
(pty driver, scratch only); backlog.md and done.md repaired after the chunk 7 move had put chunk 6 and the
backlog intro into done.md.

## Session 2026-12-10, second (from PLAN.md "Last session")

2026-12-10 (second session): chunk 7 built (c005eba, after WIP 0e8ea80) and unit-tested; not yet run
in the real game (session was short on tokens).

## Session 2026-12-10 (from PLAN.md "Last session")

2026-12-10: chunks 0, 4 and 5 built (5b78134 look cursor and message log, 5700ba6 README) and checked
in the running game through a pty driver; moved to done.md.

## Session 2026-12-09 (from PLAN.md "Last session")

PLAN.md split into this index plus docs/plan/, so a session start reads little; chunks 1-3
moved to done.md. Before that (git log): 2026-11-03 agent rules moved from CLAUDE.md to
AGENTS.md; 2026-10-30 chunks 1-3 built and documented.

## Current State (as of commit 253daa7)

**Working:**
- Character creation: races, random roll or point buy.
- 13-slot equipment, with template + material item generation.
- Consumables with effect lambdas.
- Logistic hit chance and damage/AC combat.
- XP and level-ups.
- BSP dungeon generator that tags room types (den, treasure, tension, special, shop).
- Static town map (Millhaven) with transitions to and from the dungeon.
- Doors: open, close and bump-to-open.
- Energy-based turn system.
- Flow-field pursuit, plus sleep/idle/alert AI driven by noise.
- FOV with explored memory and viewport scrolling.
- Auto-explore, walk-to-stairs and rest.
- Rebindable keys (`data/keybindings.json`).
- 10-slot JSON saves with a version field.
- 428 passing tests.

**Stubbed or missing, which is the backbone of this plan:**

| Gap | Evidence |
|-----|----------|
| No end-of-game loop | `handle_player_death` just sets `quit`, the save survives, and there's no win condition or score screen |
| Hunger never advances | `hunger` exists on `StatusComponent`, but `StatusSystem` only ticks attribute boosts |
| Poison never ticks | Same as hunger: antidotes cure a status that never does damage |
| Missile weapons can't fire | The slot and templates exist, but there's no fire, throw or targeting command |
| Identification is a stub | `Entity.identify_item` returns a string and does nothing else |
| No magic | Mana exists, but there are no spells; the magic schools in `skills.json` are unused |
| Skills are unwired | `data/skills.json` is unused by gameplay |
| Room features are inert | Altar `A`, fountain `~`, forge `f` and herb bush `b` are placeholder tiles; `RoomType.SHOP` has no logic |
| Traps are flat | The only trap effect is 1–6 damage, with no detection or disarming |
| Monsters are thin | Monster JSON has only `name, xp, gold, challenge_rating, items, archetype`: no abilities, ranged attacks, speed or resistances |
| Half the stats do nothing | Int, Wil, Cha, App and Per are tracked but have no effect |
| Levels aren't persistent | `previous_level` regenerates the level instead of restoring it |
| README is stale | It describes room+corridor generation, `0` for auto-explore, 291 tests and four materials files; it omits town, doors, rest and keybindings |

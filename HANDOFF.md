# HANDOFF: chunk 61 part 2, masteries (branch chunk-61b, base 390f28c)

S = /tmp/claude-1000/s/190831977545/scratchpad/c61b. No display or game is running, only the probe below.

## Built (all committed)
- data/masteries.json: Spellblade, Warden, Shadow Archer, Battle Priest, Duelist; 3 abilities each, at 150/300/500 in both skills.
- classes/masteries.py: records, `options`, `choose`, `unlock`, `announce`, the borg's `borg_choice` and `skill_to_raise`.
- classes/perks.py: abilities are perk records in `perks.MASTERED` (not `PERKS`); open ones are in `perks.chosen`. New conditions
  `heavy_armour`, `foes_at_least`, `foes_at_most`. A trigger with `self_has` looks again when it runs (one charge, one blow).
- Menus (`S`, `*`; `a`), `@` sheet, data packs (`masteries.json`), save 2.32, four status effects, README, CHANGELOG, docs/modding.md.
- Borg: picks, buys the missing skill, `heal_for_effect` (Fervour). tools/simulate.py: `masteries` probe.

## Tests
- tests/test_masteries.py: 45 pass at fa0bbb1. test_perks passed (with test_masteries) before 259d144; borg, character_sheet, data_packs,
  save_manager, simulate, combat_system, skill_system, renderer passed before 259d144/abc3339 and were not rerun after them.
  test_keybindings_loader passed after its one failure was fixed. The full suite was never run.
- Pyright: 0 errors on classes, tools and tests/test_masteries.py at 259d144; at abc3339 rerun only on classes/borg.py and
  tests/test_masteries.py (0 errors). tests/test_perks.py last checked at 214ef6c.
- Second opinion: plan and done (S/done-review.txt). Done said "adjust"; it could not open the diff file and read the worktree.
  Taken: Opening's wording, a lesser-skill borg rule (mine, prompted by its kit remark). Not taken: see Pitfalls.

## Probe
- RUNNING, detached (nohup, parent is not my shell): S/all.sh, PID 627540 (S/p3.pid), started 16:38. It runs S/snap3, an export of abc3339;
  its game data and code equal HEAD (only a test changed since). PyPy, 5 jobs, first seed 5001, depths 10 and 19, looks 30/60/160/400.
- Order: battle_priest (done), shadow_archer (running at 17:13), warden, duelist, spellblade. Output S/p3-<id>.txt (written only when that
  mastery ends), progress S/p3-<id>.log, S/p3-done at the end. battle_priest took about 32 minutes on a loaded machine.
- Both arms have both skills at 500 (depth 10) or 740 (depth 19) and no ordinary perks. Whoever knows no spell of a magic side gets one.
- Result so far, battle_priest (Cleric), change in deaths in points:
  - depth 10: 30 runs, 3% die without it, -3.3 (error 3.8), lowest health +20.6; marked `?`
  - depth 19: 400 runs, 12% die without it, -9.7 (error 1.2), lowest health +32.0; marked `?`: under the bound of 10 but not clear of it
  - used at 10/19: Healing Blows 100/100%, Fervour 40/82%, Consecrate 100/100%
- No finished result for the other four. p1 and p2 (older code) were stopped before printing anything.
- S/quick.py: a one-off count of pay-offs in 6 slices a class (S/quick.txt, S/quick3.txt). All 15 abilities did something, except Fervour,
  which never fired before `heal_for_effect` and fired 13 times after. En Garde's and Hold the Line's damage cuts were rare (24 and 7).

## simulate.py check
Run on snap2 (259d144, before `heal_for_effect`), so rerun it on the final code. No baseline committed.
- against the repo's baseline: +2/-3, net -1, z -0.4, ok (S/check-repo.txt)
- against 390f28c itself: +1/-6, net -5, z -1.9, ok (S/check-new.txt); 390f28c against the repo's baseline: +6/-2, z +1.4
- Flips are at depths 9, 14 and 19 only. I take that as the borg getting masteries from level 10; I did not trace single slices.

## Left
1. Read the four other results; tune what is OVER or unclear; rerun those cells.
2. Rerun check, the touched test files and pyright; the full suite after the merge. Delete this file.

## Tune first
Battle Priest: it removes about four fifths of the depth 19 deaths. Healing Blows first (25% chance, 4% of full health; it ran 441 times
in 6 slices against 73 for Consecrate), e.g. 3%, then Consecrate's 6%. This is a guess: single abilities were not measured.

## Pitfalls
- A changed number must change in the description too, and in that ability's scene in tests/test_masteries.py.
- `used` counts set-up as well as pay-off (Flowing Steel, Opening), and not `bonuses`.
- Depth 10 is the most a mastery can do there: a usual level 10 character has 470 and about 325, so not the third ability.
- Stacking with ordinary perks is not measured.
- Opening's 30% covers main and off hand in one attack (the text says so); Fervour's lasts all 6 turns.
- `Game.foes_near` counts unseen monsters too, so En Garde on the sheet can give one away.
- test_perks.py: I changed the "every engine part is used" test and the `* pick` header text; the 59b lane may touch the same lines.
- Help lines must fit half of 80 columns (test_keybindings_loader).

## For docs/decisions-log.md
- A whole mastery moves the deaths of a depth slice by at most 10 points, measured at depths 10 and 19 (orchestrator's decision).
- Level 10 and 150 in both skills to choose; abilities at 150/300/500 of the lesser skill. A side may list several skills, the best counts.
- Beastmaster, Artificer and Mindblade have no records: the loader rejects unknown skills, and abilities can't be tested before the skills' rules exist.
- Abilities are perk records kept apart from `PERKS`; opened ones are stored in `chosen`, so one engine serves both.
- Masteries can be read on the skill screen at any level; the choice is on the same `*` key as perks.
- The borg takes the mastery whose lesser skill is best; from level 10 without one its points go to the nearest one's missing skill.

## Reference files edited (untracked, in this worktree)
docs/reference/: adding-content.md, borg.md, classes.md, data-files.md, ecs.md

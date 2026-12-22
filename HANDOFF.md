# Chunk 59 part 1 handoff
Done and committed: engine, 48 perks, menus, borg, probe, docs, merge of main 4fd595c (save 2.31), whole suite green, pyright clean, `check` with perks off identical to main's baseline.
Running: the perk probe on the merged code (tree `snap6`, fresh seeds 5001+), started by `/tmp/claude-1000/s/190831977545/scratchpad/c59/run2.sh`
(own process group; find it with `ps -eo pid,args | grep run2.sh`). It runs Archery, Stealth, Evocation, First Aid (all perks), then Shields and Swords
(retuned perks only) and writes `r5-<Skill>.txt`/`.log`, then `r5-done`, in that folder. About 12-15 minutes a skill. It uses PyPy (`pypy/` there), whose runs equal CPython's.
Earlier results on the code before the merge: `r3-Swords.txt`, `r4-Shields.txt`, `r4-Swords.txt`. Spell Guard was -13.4 +- 1.3 at depth 19 and is now 17% instead of 30%.
Left: 1. any cell marked OVER: weaken the perk in data/perks.json (number and description), rerun it with `perks --perks ID --seed 9001`. 2. `python tools/simulate.py check --jobs 6 --update-baseline`, commit.
3. Second opinion (`--followup 89dd7466-5529-4be9-b917-caa973b76771`) on the results. 4. Delete this file, remove the scratch folder `c59`, report.

Update: `run3.sh` (same folder) takes over from run2.sh when Archery is done and runs the other skills at depth 19 only (coordinator's call), then writes `r5-done`.
Open: depths 9 and 14 are left out for Stealth, Evocation and First Aid. "Few die above depth 19" was measured for Warrior and Cleric only; Archery (Ranger) still had
17 open cells at the third look, more than its 8 at depth 19. Check the death rates in `r5-Archery.txt` before calling those depths safe.
Leave `pypy/` and `shim/` in the scratch folder for the coordinator.

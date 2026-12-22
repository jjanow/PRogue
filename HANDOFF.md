# Chunk 59 part 1: probe, tuning and baseline handoff
Engine and perks are on main. This branch adds 6df529b (`perks --depths auto`, the default) on top of a merge of main (9b28ee6). tests/test_perks.py and
tests/test_simulate.py pass, pyright on tools and tests/test_simulate.py is clean; the whole suite was NOT run after that merge.
Nothing of this lane is running. Scratch folder: /tmp/claude-1000/s/190831977545/scratchpad/c59 (called S below).

## Results (deaths, percentage points, bound 10; a seed gives the same run only on the same code)
| File in S | Code | Seeds from | What | Verdict |
|---|---|---|---|---|
| r3-Swords.txt | b7258c5 (snap4) | 1 | all 8 | none OVER. At depth 19: Riposte -6.8 +- 1.9 (400 runs), then at 30% chance, now 25%. Parry and Perfect Edge were redesigned since |
| r4-Shields.txt | 2be98a2 (snap5) | 1 | all 8 | OVER: Spell Guard -13.4 +- 1.3 at 19 (30%, now 17%). Near: Bulwark -7.2 +- 1.6 (12%, now 10%), Unbroken -7.7 +- 1.6 (heal 15%, now 12%). The other 5 are inside |
| r4-Swords.txt | 2be98a2 (snap5) | 1 | Parry, Perfect Edge | inside: Parry -1.0 +- 3.0, Perfect Edge -4.2 +- 3.1 (then +10% damage, now +3) |
| r5-Archery.txt | 5b1179c (snap6: main with 58, 60, 61 part 1; before 59 part 3) | 5001 | all 8 | none OVER; largest +3.9 +- 3.7 (Point Blank, depth 9). Ranger deaths without a perk: 1, 2, 6, 11-12, 41% at depths 1, 5, 9, 14, 19 |

All of these ran before part 3 changed the probe's slices (`_slice_gear(..., skill)`, a school's spells), so none is on today's main.
r1, r2, r5-Stealth and r4-Archery are empty or cut off: ignore them. Not measured at all: Stealth, Evocation, First Aid, and the retuned numbers.

## Left
1. Probe Evocation (on merged code only), Stealth, First Aid; Shields `steady_guard,spell_guard,bulwark,unbroken`; Swords `riposte,parry,perfect_edge`.
   `S/run4.sh` does exactly that from S/snap7 (6df529b), seeds 5001+, output S/r6-<Skill>.txt/.log and S/r6-done. It was never started. Start it with
   `setsid nohup S/run4.sh >/dev/null 2>&1 &`, or make a new snapshot (`git archive HEAD | tar -x -C DIR`) if main has moved.
2. Tune what is OVER, or '?' at 400 runs with a change above about 8: number AND description in data/perks.json. Rerun only those, on fresh seeds (`--seed 9001`).
3. `python tools/simulate.py check --jobs 6 --update-baseline`, commit. On 5b1179c with perks off `check` equalled main's baseline; with perks on it was +6/-2 (z +1.4).
4. Second opinion on the results: `second_opinion.sh --followup 89dd7466-5529-4be9-b917-caa973b76771 FILE --cwd WORKTREE`.
5. docs/reference (untracked) in this worktree: adding-content.md and classes.md are main's copies plus one sentence each about `--depths auto`; copy them over.

## Probe with PyPy
    cd SNAPSHOT; SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYTHONPATH=S/shim nice -n 19 ionice -c 3 \
      S/pypy/pypy-3.11.17-linux-x86_64-gnu/bin/pypy3 tools/simulate.py perks --skills Evocation --jobs 6 --seed 5001
Same results as CPython in the comparison made; 0.8 against 1.4 cpu-s a slice once warm, no gain in the first 24 or so slices a process (use CPython for `check`).

## Pitfalls
- Probe a snapshot, never the worktree: workers import the source when they start. Never edit a script while it runs.
- The table prints when a skill is done; progress is in the .log (one line a look). 12 minutes a skill on a quiet machine, over an hour at load 80.
- 'few' and left-out depths don't prove a perk harmless there, only that it can't save 10 points; read 'low'. 'used' counts lookups for modifiers, real uses for actives.
- Many cells are tested, so a few land past 2 errors by chance: confirm an OVER on fresh seeds before retuning.
- Past depth 9 nearly all damage taken is from spells: flat accuracy and defense do nothing there.
- `pgrep -f NAME` in a waiter matches the waiter itself. Other lanes use the same PyPy: check /proc/PID/cwd before stopping anything.
- snap6 and older have no `--depths auto`. Leave pypy/ and shim/ for the coordinator.

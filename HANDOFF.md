# HANDOFF: tuning of perks (59) and masteries (61), branch chunk-tune
T = /tmp/claude-1000/s/190831977545/scratchpad/tune (mine). Bound: 10 points of deaths. Never write the baseline before the coordinator says all perks are in.

## Queue
- `T/q1.jobs` (lines: name|tree|seed|depths|subject|perks), risky first, taken by three detached `T/runner.sh JOBS QUEUE WAIT_FILE` (PIDs in q1.jobs.alive):
  5 processes after Axes (PID 719875, c59b/r2-Axes.txt), 6 after Evocation (PID 711942, c59/r6-Evocation.txt), 5 after c61b/p3-done (warden, duelist, spellblade).
  The loops of c59/run4.sh and c59b/chain2.sh were stopped after those two tables; their other skills are in this queue.
  Output `T/out/NAME.txt` and .log; `q1.jobs.finished` (name, exit code, time); `q1.jobs.done` when all are over. Edit the queue only under
  `flock T/q1.jobs.lock`. `T/probe.py` takes 'auto', 'auto:5,14' or '9,19' as depths, mastery:ID as subject; looks 30/60/160/250/400.
  `T/watch.sh N` (in the background) returns when N jobs are finished or something died.
- Sets `a+b+c` are measured as one perk. Inside the bound and 'low' not worse: write "passed as a set" for each. Otherwise measure them singly.
- Not probed, no effect in a fight: at_a_glance back_room good_provider good_salesman haggler house_call long_nose loose_grip on_the_slate quiet_camp
  read_the_ground salvage spoils_of_war steady_fingers trap_wise treasure_sense well_connected.
- Snapshots: T/snapN, commit in T/snapN.commit.
- Mage slices at depth 19 are slow because of stalemates (an Elder Vampire regenerates and never hits). DON'T end them early: of 32 slices that stood
  still 1000 turns without losing health, 4 still died and 5 finished (144 slices, 65 deaths; T/stale.txt). At 600 turns 7 of 42 died.

## Results
| Set | Code | Seeds | Verdict |
|---|---|---|---|
| Daggers at 9, 19 (6 perks) | d3c65e2 | 1 | inside; Quicksilver at +7 did nothing (-0.2 +- 2.9), now +15, remeasure |
| Daggers twist_the_knife, knife_dance at 9, 19 | 4416e81 | 1 | inside: +1.7 +- 3.0, -2.7 +- 2.8 at 19 |
| Battle Priest | abc3339 | 5001 | -9.7 +- 1.2 at 19; heal now 20% x 3%, Consecrate 5% (was 25% x 4%, 6%), remeasure |
| Shadow Archer | abc3339 | 5001 | inside: -1.1 +- 3.5 at 10, -2.7 +- 3.8 at 19 |
| Warden | abc3339 | 5001 | inside: 0.0 +- 3.4 at 10, -1.9 +- 3.3 at 19 |
| Duelist | abc3339 | 5001 | inside: at 10 only 4% die without it, -1.7 +- 4.2 at 19 |
| Spellblade | abc3339 | 5001 | -3.3 +- 3.1 at 10, -4.8 +- 3.8 at 19 (160 runs, not two errors clear): repeated as Spellblade19, seeds 9001+ |

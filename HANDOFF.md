# HANDOFF: tuning of perks (59) and masteries (61), branch chunk-tune
T = /tmp/claude-1000/s/190831977545/scratchpad/tune (mine). Bound: 10 points of deaths. Never write the baseline before the coordinator says all perks are in.

## Queue
- `T/q1.jobs` (lines: name|tree|seed|depths|subject|perks), taken by three detached `T/runner.sh JOBS QUEUE WAIT_FILE` (PIDs in q1.jobs.alive);
  they start when c59b/r2-done, c59/r6-done and c61b/p3-done appear (5+6+5 processes). Output `T/out/NAME.txt`; `q1.jobs.finished`; `q1.jobs.done` when all are over.
  Edit the queue only under `flock T/q1.jobs.lock`. `T/probe.py` takes 'auto', 'auto:5,14' or '9,19' as depths, and mastery:ID as subject.
- Snapshots: T/snapN, commit in T/snapN.commit. Conjuration and Evocation (Mage): at depth 19 some slices are stalemates (an Elder Vampire that
  regenerates, never hits and is never killed), 6000 turns to the cap. T/stale.py measures whether ending those early could change a death.

## Results
| Set | Code | Seeds | Verdict |
|---|---|---|---|
| Daggers at 9, 19 (6 perks) | d3c65e2 | 1 | inside; Quicksilver at +7 did nothing (-0.2 +- 2.9), now +15, remeasure |
| Daggers twist_the_knife, knife_dance at 9, 19 | 4416e81 | 1 | inside: +1.7 +- 3.0, -2.7 +- 2.8 at 19 |
| Battle Priest | abc3339 | 5001 | -9.7 +- 1.2 at 19; heal now 20% x 3%, Consecrate 5% (was 25% x 4%, 6%), remeasure |

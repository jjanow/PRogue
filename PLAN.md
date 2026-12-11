# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, what is left of chunks 21 and 24, loose ends, the dependency summary | before starting a chunk (grep `^### Chunk 21 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-24 with their commits (21 and 24 in part) | when a chunk number comes up |
| [docs/plan/balance-s12.md](docs/plan/balance-s12.md) | chunk 21 part 4 sweeps and commands | rarely |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older session notes | rarely; `git log` too |
| [docs/decisions.md](docs/decisions.md) | short digest of standing rules | at session start |
| [docs/decisions-log.md](docs/decisions-log.md) | the full record of decisions from session 9 on | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-7 done apart from the open items below; the "fully playable" milestone is reached. Phase 7 (s12): seeded
runs (22, save 2.14), UX polish (23), release hardening (24: atomic saves, crash save, resize, `pip install .` →
`progue`, CHANGELOG), balance part 4 (bot median death depth 9). Balance is now measured with
`python tools/simulate.py check` (about a minute, a sign test against `tools/balance_baseline.json`); full sweeps
only at milestones. 1484 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the 18
errors already on 911506d.

## Next, in order

1. **Chunk 24 rest:** the Windows and macOS runs of `docs/smoke-test.md` (needs those machines), then a first
   tagged release with notes.
2. **Chunk 21 open:** the Lich wall at depths 8-11, the Mage lag (try 3 starting Health Potions with `slices`).
   Measure with `check`/`slices`, not full sweeps.
3. Loose ends in backlog.md (floor gold for auto-pickup, auto-explore default key, the dead `draw()`).

## Parked

Nothing.

## Open questions for the user

- Saves, morgues and `options.json` live in the folder the game starts from, also for the installed `progue`
  command. Keep that, or move them to a per-user data folder?

## Last session

2026-12-10/11 (twelfth session): Phase 7 in parallel, four agents in worktrees (22 seeds, 23 UX, 24 release, 21
part 4 balance), merged 22 → 24 → 23 → 21. Found and fixed bot runs depending on memory layout (`id()` reuse);
the s11 "Phase 6 drop" was mostly that noise. User asked for faster balance testing than hours of sweeps: depth
slices plus `simulate.py check` (paired seeds, McNemar sign test, ~1 min, validated on neutral and real changes)
and an FOV cache (bot ~1.5x faster). Ranged-hit question answered: keep the launcher bonus.

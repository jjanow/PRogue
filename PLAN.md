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
only at milestones. 1487 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the 18
errors already on 911506d.

## Next, in order

1. **Chunk 24 rest:** a first tagged release with notes. Windows and macOS get no manual testing; at most what a
   GitHub CI build can check (install and test suite).
2. **Chunk 21 open:** the Lich wall at depths 8-11, the Mage lag (try 3 starting Health Potions with `slices`).
   Measure with `check`/`slices`, not full sweeps.
3. Loose ends in backlog.md (floor gold for auto-pickup, auto-explore default key, the dead `draw()`).

## Parked

Nothing.

## Open questions for the user

- Options now live in a per-user folder (s13). Saves, morgues and `scores.json` still go in the folder the game
  starts from, also for the installed `progue` command. Move those too?

## Last session

2026-12-11 (thirteenth session): user dropped every manual Windows/macOS testing goal (only what a GitHub CI
build can check; `docs/smoke-test.md` is Linux only). `options.json` moved to a per-user config folder
(`options.user_config_dir`, old working-folder file read as a fallback). 1487 tests pass; pyright unchanged (18).

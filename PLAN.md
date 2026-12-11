# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, what is left of chunk 21, loose ends, the dependency summary | before starting a chunk (grep `^### Chunk 21 `) |
| [docs/plan/done.md](docs/plan/done.md) | finished chunks 0-24 with their commits (21 in parts 1-6) | when a chunk number comes up |
| [docs/plan/balance-s12.md](docs/plan/balance-s12.md) | chunk 21 part 4 sweeps and commands | rarely |
| [docs/plan/sessions.md](docs/plan/sessions.md) | older session notes | rarely; `git log` too |
| [docs/decisions.md](docs/decisions.md) | short digest of standing rules | at session start |
| [docs/decisions-log.md](docs/decisions-log.md) | the full record of decisions from session 9 on | grep by chunk or session |

Chunk numbers never change (chunk 7 stays 7 when it moves between files).

**Repo:** `jjanow/PRogue` (public, the whole repo; no export step). Code rules (tests, pyright strict, AGENTS.md upkeep) are in
`AGENTS.md`.

## Where we are

Phases 1-7 done; **v0.1.0 released** (2026-12-11, CI on `v*` tags: install and tests on Linux, Windows, macOS).
Balance is measured with `python tools/simulate.py check` (about a minute, a sign test against
`tools/balance_baseline.json`); full sweeps only at milestones (release sweep s15: bot median death depth 9,
mean 9.4). All player files live in one per-user folder; `progue --uninstall` removes it and the package.
1533 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on
911506d.

## Next, in order

1. **Chunk 21 open (backlog.md):** Mind Flayer's Frost Ray kit, two borg stalls (shopkeeper path, Giant Bat
   view loop), the Mage trailing (mean 7.7 vs Warrior 9.7). Measure with `check`/`slices`.
2. Later borg ideas: shopping, praying, using Identify on purpose, a speed option.

## Parked

Nothing.

## Open questions for the user

Nothing open.

## Last session

2026-12-11 (seventeenth session): chunk 21's four open items in four parallel agents. Monsters shoot only with
their own line of sight (user: from beyond the player's sight is fine); the borg keeps moving under fire (Mage
depth-1 deaths 12 → 0 of 200). Sir Corvin: no regeneration, strength 75. Arcane Sentinel: no Frost Ray, 6 mana.
New undead Sepulchre Warden (crypt Lich share 44% → 31%). `check` z -2.5, baseline updated. 1533 tests pass;
pyright unchanged (18).

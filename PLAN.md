# PLAN.md — Road to a Fully Playable Roguelike (index)

PRogue is a terminal roguelike (Python + `curses`). This plan breaks the remaining work into chunks, each about one
commit (or a small PR), ordered so that every chunk builds only on chunks before it. **This file is the short index:
keep it under ~5 KB.** Details live in `docs/plan/`; read those only when the work needs them.

| File | What's in it | When to read it |
| --- | --- | --- |
| [docs/plan/backlog.md](docs/plan/backlog.md) | acceptance criteria for every chunk, what is left of chunk 21, Phase 8 (chunks 25-29), the dependency summary | before starting a chunk (grep `^### Chunk 21 `) |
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
1541 tests pass; pyright (`uvx pyright --pythonpath "$(which python)"`) shows only the 18 errors already on
911506d.

## Next, in order

1. **Phase 8, pacing (backlog.md):** chunks 25 (XP by relative level) and 26 (smaller level-ups) together,
   then 27 (dark rooms deeper down). Target character level ≈ depth + 1 (now depth + 3.5 early).
2. **Phase 8, world:** chunk 28 (a town that looks like a town), then 29 (overworld; the game starts beside
   Millhaven; locations in data so more dungeons and quests can follow).
3. **Chunk 21 open:** Mind Flayer's Frost Ray kit, two borg stalls, the Mage trailing. Measure with `check`/`slices`.
4. Later borg ideas: shopping, praying, using Identify on purpose.

## Parked

Nothing.

## Open questions for the user

- Chunk 29 (ask at its start): overworld size (one screen or scrolled), whether time, hunger and monsters run
  there, hand-made or seeded, fast travel.
- Chunk 26: stat gains class-weighted or picked by the player.

## Last session

2026-12-11 (twentieth session): planning only, nothing implemented. User finds the game too fast; a 12-run
sweep measured it (clvl 4.5 after depth 1, 8 after depth 3; ~6,500-turn Warrior runs). Phase 8 added to
backlog.md: chunks 25-27 (pacing) and 28-29 (town redraw, overworld). Bigger dungeon maps not taken for now.

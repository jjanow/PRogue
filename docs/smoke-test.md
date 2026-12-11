# Manual smoke test (Linux)

Run this before a release, by hand or from a pseudo-terminal script. Windows and macOS are not
tested by hand; only what a GitHub CI build can check runs there.

Use a fresh folder each time and a Python 3.10 or newer.

## 1. Install from a fresh clone

```bash
git clone https://github.com/jjanow/PRogue.git progue-test
cd progue-test
python -m venv .venv
. .venv/bin/activate
pip install .
```

- [ ] `pip install .` finishes without errors and does not install `windows-curses`.
- [ ] `pip install pytest` then `python -m pytest tests/ -q` passes (run from the clone).

## 2. Start the installed game

Change to an empty folder outside the clone, then run `progue` (saves, morgues, `scores.json`
and options all go to `~/.config/progue/`; `progue --data-dir` prints it).

- [ ] The main menu shows ("=== PRogue - A Python Roguelike ===").
- [ ] `5` (Quick Start) opens Millhaven: map, `@`, the Health and Level lines under it.
- [ ] Walk around with the arrow keys, the number keys (`8` `2` `4` `6`, diagonals `7` `9`
      `1` `3`) and the number pad (with Num Lock on and off). Open the inventory (`i`) and the
      help (`?`), close them with Esc. Esc closes menus promptly (no long delay).
- [ ] Colours show (walls, shopkeepers `$`, the player in red).
- [ ] Change an option (`=`): it is written to `~/.config/progue/options.json`, not the
      start folder.

## 3. Resize

- [ ] Make the window smaller and larger while on the map: the screen redraws, the map view
      follows the player, nothing crashes.
- [ ] Shrink it below 40x10: "Terminal too small" shows; grow it back and the game returns.
- [ ] Resize with the inventory or help open: the menu redraws, no crash.
- [ ] While "Terminal too small" shows, keys do nothing (the character does not move).
- [ ] Start the game in a small window (about 30x8) and press `5`: the notice shows, no crash.

## 4. Saves

- [ ] `Esc` on the map opens the save/load menu; save to slot 1, then quit (`Q`, `y`).
- [ ] Restart `progue`, `2` Load Existing Save, `1`: the game continues where it was saved.
- [ ] The save files are in `~/.config/progue/saves/`, nothing in the start folder; there is
      no leftover `.save_1.json.*.tmp` file next to them.
- [ ] Put a `saves/save_2.json` and a `scores.json` from an older build in an empty folder and
      start `progue` there: it prints that it moved them, slot 2 loads, the old scores show in
      the table, and the folder has only `scores.json.imported` left.

## 5. Crash recovery

Force a crash: from the clone, with the virtual environment active, run

```bash
python -c "import pRoguelike as p; from classes.game import Game; orig = Game.handle_input; Game.handle_input = lambda self, k: (_ for _ in ()).throw(RuntimeError('test crash')) if k == ord('z') else orig(self, k); p.run_game()"
```

press `5`, then `z`.

- [ ] The terminal comes back in a normal state (echo on, cursor visible, no garbled prompt).
- [ ] The message names `~/.config/progue/saves/crash_save.json` and a `saves/crash-<date>-<time>.log`
      with full paths; both files exist; the log holds the `RuntimeError: test crash`
      traceback.
- [ ] Start the game again, `2`, `c` (Crash recovery save): the crashed game loads.
- [ ] Your own save slots are unchanged.
- [ ] Save the recovered game to a slot (`Esc`): the crash save disappears from the load menu.

## 6. End of a run

- [ ] Die (the debug menu, `!` then `x`, takes you to the final depth quickly): the end screen
      shows, Enter returns to the main menu, a morgue file appears in `~/.config/progue/morgues/`
      and a row in `~/.config/progue/scores.json`.

## 7. Uninstall

- [ ] `progue --uninstall`: it lists `~/.config/progue/` (saves, morgues, scores, options) and
      asks; Enter alone removes nothing.
- [ ] Again, answer `y`: the folder is gone, pip uninstalls the package, `progue` is no longer
      found.

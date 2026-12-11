# Manual smoke test (Windows, macOS, Linux)

Run this on each platform before a release. There is no CI; Linux is checked by hand (a
pseudo-terminal script can drive it), Windows and macOS need a person at a real terminal.

Use a fresh folder each time and a Python 3.10 or newer.

## 1. Install from a fresh clone

```bash
git clone https://github.com/jjanow/PRogue.git progue-test
cd progue-test
python -m venv .venv
# Linux/macOS:
. .venv/bin/activate
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
pip install .
```

- [ ] `pip install .` finishes without errors. On Windows it also installs `windows-curses`
      (`pip show windows-curses`); on Linux and macOS it does not.
- [ ] `pip install pytest` then `python -m pytest tests/ -q` passes (run from the clone).

## 2. Start the installed game

Change to an empty folder outside the clone (saves, morgues and `scores.json` are written to
the folder you start the game from), then run `progue`.

- [ ] The main menu shows ("=== PRogue - A Python Roguelike ===").
- [ ] `5` (Quick Start) opens Millhaven: map, `@`, the Health and Level lines under it.
- [ ] Walk around with the arrow keys, the number keys (`8` `2` `4` `6`, diagonals `7` `9`
      `1` `3`) and the number pad (with Num Lock on and off). Open the inventory (`i`) and the
      help (`?`), close them with Esc. Esc closes menus promptly (no long delay).
- [ ] Colours show (walls, shopkeepers `$`, the player in red).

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
- [ ] The save files are in `saves/` in the folder you started from; there is no leftover
      `.save_1.json.*.tmp` file next to them.

## 5. Crash recovery

Force a crash: from the clone, with the virtual environment active, run

```bash
python -c "import pRoguelike as p; from classes.game import Game; orig = Game.handle_input; Game.handle_input = lambda self, k: (_ for _ in ()).throw(RuntimeError('test crash')) if k == ord('z') else orig(self, k); p.run_game()"
```

press `5`, then `z`.

- [ ] The terminal comes back in a normal state (echo on, cursor visible, no garbled prompt).
- [ ] The message names `saves/crash_save.json` and a `saves/crash-<date>-<time>.log`
      with full paths; both files exist; the log holds the `RuntimeError: test crash`
      traceback.
- [ ] Start the game again, `2`, `c` (Crash recovery save): the crashed game loads.
- [ ] Your own save slots are unchanged.
- [ ] Save the recovered game to a slot (`Esc`): the crash save disappears from the load menu.

## 6. End of a run

- [ ] Die (the debug menu, `!` then `x`, takes you to the final depth quickly): the end screen
      shows, Enter returns to the main menu, a morgue file appears in `morgues/` and a row in
      `scores.json`.

## Notes per platform

- **Windows:** test in Windows Terminal and in the classic console (`conhost`). Check that the
  arrow keys, the number pad and Esc work. Resizing is the least certain part: windows-curses
  (PDCurses) has not been tried, the game calls `resize_term(0, 0)` there on a resize. Check
  that resizing Windows Terminal redraws at the new size and that the classic console, whose
  buffer can be larger than its window, does not draw off-screen.
- **macOS:** test in Terminal.app and iTerm2 with the system Python or a python.org/Homebrew
  Python. Check Esc delay and that the Option key does not leave stray characters.

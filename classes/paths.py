"""Where PRogue keeps the player's files: one per-user folder (``user_data_dir``) for
``options.json``, ``saves/``, ``morgues/`` and ``scores.json``, wherever the game is started
from. Versions before it kept saves, morgues and scores in the working directory;
``import_legacy_files`` moves those in once. ``uninstall`` removes the folder and the package.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

APP_NAME = 'PRogue'
PACKAGE_NAME = 'progue'


def user_data_dir(platform: str | None = None, environ: Mapping[str, str] | None = None,
                  home: str | None = None) -> str:
    """The per-user folder for PRogue's files: ``%APPDATA%\\PRogue`` on Windows,
    ``~/Library/Application Support/PRogue`` on macOS, ``$XDG_CONFIG_HOME/progue`` (default
    ``~/.config/progue``) elsewhere."""
    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    home = os.path.expanduser('~') if home is None else home
    if platform == 'win32':
        base = environ.get('APPDATA') or os.path.join(home, 'AppData', 'Roaming')
        return os.path.join(base, APP_NAME)
    if platform == 'darwin':
        return os.path.join(home, 'Library', 'Application Support', APP_NAME)
    base = environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config')
    return os.path.join(base, APP_NAME.lower())


DATA_DIR = user_data_dir()
SAVES_DIR = os.path.join(DATA_DIR, 'saves')
MORGUE_DIR = os.path.join(DATA_DIR, 'morgues')
SCORES_PATH = os.path.join(DATA_DIR, 'scores.json')
OPTIONS_PATH = os.path.join(DATA_DIR, 'options.json')

# What older versions left in the working directory: (name there, name in the data folder).
LEGACY_FOLDERS = ('saves', 'morgues')
LEGACY_FILES = ('options.json', 'scores.json')


def _read_rows(path: Path) -> list[Any] | None:
    try:
        data: object = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, list) else None  # pyright: ignore[reportUnknownVariableType]


def import_legacy_files(source: str | Path = '.', data_dir: str | Path | None = None) -> list[str]:
    """Move the saves, morgues, scores and options an older version left in ``source`` (the
    working directory) into the data folder. A file is moved only where the data folder has
    none of that name, so nothing there is overwritten; a ``scores.json`` that exists in both
    has the old rows merged in, and the old file is renamed ``scores.json.imported``. Moving
    (not copying) keeps a deleted save from coming back. Emptied folders are removed. Returns
    one line per change, for the player."""
    src = Path(source)
    dest = Path(DATA_DIR if data_dir is None else data_dir)
    if src.resolve() == dest.resolve():
        return []
    notes: list[str] = []
    for folder in LEGACY_FOLDERS:
        old = src / folder
        if not old.is_dir() or old.is_symlink():
            continue
        moved = kept = 0
        for entry in sorted(old.iterdir()):
            if not entry.is_file() or entry.is_symlink():
                continue
            target = dest / folder / entry.name
            if target.exists():
                kept += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(entry), str(target))
            moved += 1
        if moved:
            notes.append(f"Moved {moved} file{'s' if moved != 1 else ''} from {old.resolve()} to {dest / folder}.")
        if kept:
            notes.append(f"Left {kept} file{'s' if kept != 1 else ''} in {old.resolve()}: "
                         f"{dest / folder} already has files of the same name.")
        try:
            old.rmdir()  # only when empty
        except OSError:
            pass
    for name in LEGACY_FILES:
        old = src / name
        if not old.is_file() or old.is_symlink():
            continue
        target = dest / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(target))
            notes.append(f"Moved {old.resolve()} to {target}.")
        elif name == 'scores.json':
            old_rows = _read_rows(old)
            if old_rows is None:
                continue
            from classes.morgue import merge_scores
            merge_scores(old_rows, target)
            old.rename(old.with_name('scores.json.imported'))
            notes.append(f"Merged {old.resolve()} into {target}.")
    return notes


def data_dir_summary(data_dir: str | Path | None = None) -> list[str]:
    """What the data folder holds, one line per entry (a folder with its file count)."""
    root = Path(DATA_DIR if data_dir is None else data_dir)
    if not root.is_dir():
        return []
    lines: list[str] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() and not entry.is_symlink():
            count = sum(1 for p in entry.rglob('*') if p.is_file())
            lines.append(f"  {entry.name}/ ({count} file{'s' if count != 1 else ''})")
        else:
            lines.append(f"  {entry.name}")
    return lines


def is_safe_data_dir(path: str | Path) -> bool:
    """Whether ``path`` looks like PRogue's own folder: named ``progue``/``PRogue``, a real
    directory (not a link), and not the home folder or a filesystem root."""
    p = Path(path)
    if p.name not in (APP_NAME, APP_NAME.lower()) or p.is_symlink() or not p.is_dir():
        return False
    resolved = p.resolve()
    return resolved != Path.home().resolve() and resolved.parent != resolved


def package_installed() -> bool:
    """Whether PRogue was installed as the ``progue`` package (``pip install .``), as opposed
    to run from a checkout."""
    from importlib import metadata
    try:
        metadata.distribution(PACKAGE_NAME)
    except metadata.PackageNotFoundError:
        return False
    return True


def uninstall(ask: Callable[[str], str] = input, out: Callable[[str], None] = print,
              data_dir: str | Path | None = None,
              run: Callable[[list[str]], int] | None = None,
              installed: bool | None = None, platform: str | None = None) -> int:
    """``progue --uninstall``: list the data folder, ask once, delete it, then ``pip uninstall``
    the package (skipped when not installed). On Windows the running ``progue.exe`` is locked,
    so the pip command is printed for the player to run instead. Returns the exit status."""
    root = Path(DATA_DIR if data_dir is None else data_dir)
    installed = package_installed() if installed is None else installed
    has_data = root.is_dir()
    if not has_data and not installed:
        out(f"Nothing to remove: no PRogue files in {root} and the progue package is not installed.")
        return 0
    if has_data:
        if not is_safe_data_dir(root):
            out(f"Refusing to delete {root}: it does not look like PRogue's own folder.")
            return 1
        out(f"PRogue's files (saves, morgues, scores, options) are in {root}:")
        for line in data_dir_summary(root):
            out(line)
    plan = ' and '.join(part for part, on in (("delete these files", has_data),
                                                ("uninstall the progue package", installed)) if on)
    if ask(f"{plan[0].upper()}{plan[1:]}? [y/N] ").strip().lower() not in ('y', 'yes'):
        out("Nothing removed.")
        return 0
    if has_data:
        shutil.rmtree(root)
        out(f"Deleted {root}.")
    if not installed:
        out("The progue package is not installed (running from a checkout); nothing to uninstall.")
        return 0
    command = [sys.executable, '-m', 'pip', 'uninstall', '-y', PACKAGE_NAME]
    if (sys.platform if platform is None else platform) == 'win32':
        out(f"To finish, run: {subprocess.list2cmdline(command)}")
        return 0
    status = run(command) if run is not None else subprocess.call(command)
    if status != 0:
        out(f"pip could not uninstall the package; run: {' '.join(command)}")
        out("(For a pipx install: pipx uninstall progue.)")
        return status
    out("PRogue is uninstalled.")
    out("Old saves/, morgues/ or scores.json left by an earlier version in a folder you "
        "played from are not touched.")
    return 0

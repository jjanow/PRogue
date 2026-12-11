"""Tests for classes/paths.py: the per-user folder, moving old files in, and uninstall."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from classes import paths
from classes.paths import (data_dir_summary, import_legacy_files, is_safe_data_dir,
                           uninstall, user_data_dir)
from classes.save_manager import SaveManager


def test_user_data_dir_per_platform() -> None:
    win = user_data_dir('win32', {'APPDATA': r'C:\Users\a\AppData\Roaming'}, 'C:\\Users\\a')
    assert win.endswith('PRogue') and win.startswith(r'C:\Users\a\AppData\Roaming')
    def posix(platform: str, environ: dict[str, str], home: str) -> str:
        # os.path.join uses backslashes when the test itself runs on Windows.
        return user_data_dir(platform, environ, home).replace('\\', '/')
    assert posix('darwin', {}, '/Users/a') == '/Users/a/Library/Application Support/PRogue'
    assert posix('linux', {}, '/home/a') == '/home/a/.config/progue'
    assert posix('linux', {'XDG_CONFIG_HOME': '/x/cfg'}, '/home/a') == '/x/cfg/progue'
    assert posix('linux', {'XDG_CONFIG_HOME': ''}, '/home/a') == '/home/a/.config/progue'


def test_user_data_dir_defaults_to_this_machine() -> None:
    assert os.path.isabs(user_data_dir())


def test_save_manager_defaults_to_the_per_user_saves_folder(tmp_path: Path) -> None:
    assert paths.SAVES_DIR == str(tmp_path / "saves")  # redirected by conftest
    assert SaveManager().save_dir == tmp_path / "saves"
    assert not (tmp_path / "saves").exists()  # made by the first save, not by opening


def _legacy_tree(root: Path) -> None:
    (root / "saves").mkdir(parents=True)
    (root / "saves" / "save_1.json").write_text("one")
    (root / "saves" / "crash-1.log").write_text("log")
    (root / "morgues").mkdir()
    (root / "morgues" / "Bob.txt").write_text("morgue")
    (root / "options.json").write_text(json.dumps({"more_prompt": False}))
    (root / "scores.json").write_text(json.dumps([{"name": "Old", "score": 5}]))


def test_import_moves_everything_into_an_empty_data_folder(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "progue"
    _legacy_tree(old)
    notes = import_legacy_files(old, new)
    assert (new / "saves" / "save_1.json").read_text() == "one"
    assert (new / "saves" / "crash-1.log").exists()
    assert (new / "morgues" / "Bob.txt").exists()
    assert json.loads((new / "options.json").read_text()) == {"more_prompt": False}
    assert (new / "scores.json").exists()
    assert not (old / "saves").exists() and not (old / "morgues").exists()  # emptied, removed
    assert not (old / "scores.json").exists() and not (old / "options.json").exists()
    assert len(notes) == 4
    assert import_legacy_files(old, new) == []  # nothing left: a second start changes nothing


def test_import_never_overwrites_and_merges_scores(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "progue"
    _legacy_tree(old)
    (new / "saves").mkdir(parents=True)
    (new / "saves" / "save_1.json").write_text("newer")
    (new / "scores.json").write_text(json.dumps([{"name": "New", "score": 1}]))
    notes = import_legacy_files(old, new)
    assert any(n.startswith("Left 1 file") for n in notes)
    assert (new / "saves" / "save_1.json").read_text() == "newer"
    assert (old / "saves" / "save_1.json").read_text() == "one"  # left where it was
    assert (old / "saves").is_dir()
    rows = json.loads((new / "scores.json").read_text())
    assert [r["name"] for r in rows] == ["Old", "New"]  # sorted by score
    assert (old / "scores.json.imported").exists() and not (old / "scores.json").exists()


def test_import_from_the_data_folder_itself_does_nothing(tmp_path: Path) -> None:
    _legacy_tree(tmp_path)
    assert import_legacy_files(tmp_path, tmp_path) == []
    assert (tmp_path / "saves" / "save_1.json").exists()


def test_summary_and_safety_checks(tmp_path: Path) -> None:
    root = tmp_path / "progue"
    _legacy_tree(root)
    lines = data_dir_summary(root)
    assert "  saves/ (2 files)" in lines and "  scores.json" in lines
    assert is_safe_data_dir(root)
    assert not is_safe_data_dir(tmp_path)  # wrong name
    assert not is_safe_data_dir(tmp_path / "missing" / "PRogue")  # missing (not tmp_path / "PRogue":
    # on a case-insensitive disk, as on macOS, that is the "progue" folder above)
    link = tmp_path / "x" / "progue"
    link.parent.mkdir()
    link.symlink_to(root)
    assert not is_safe_data_dir(link)


def test_uninstall_deletes_the_folder_and_runs_pip(tmp_path: Path) -> None:
    root = tmp_path / "progue"
    _legacy_tree(root)
    ran: list[list[str]] = []
    out: list[str] = []
    status = uninstall(ask=lambda _: "y", out=out.append, data_dir=root,
                       run=lambda cmd: ran.append(cmd) or 0, installed=True, platform='linux')
    assert status == 0 and not root.exists()
    assert ran and ran[0][-3:] == ["uninstall", "-y", "progue"]
    assert any("uninstalled" in line for line in out)


def test_uninstall_keeps_everything_unless_confirmed(tmp_path: Path) -> None:
    root = tmp_path / "progue"
    _legacy_tree(root)
    ran: list[list[str]] = []
    status = uninstall(ask=lambda _: "", out=lambda _: None, data_dir=root,
                       run=lambda cmd: ran.append(cmd) or 0, installed=True)
    assert status == 0 and root.exists() and not ran


def test_uninstall_from_a_checkout_only_deletes_the_files(tmp_path: Path) -> None:
    root = tmp_path / "progue"
    _legacy_tree(root)
    ran: list[list[str]] = []
    uninstall(ask=lambda _: "yes", out=lambda _: None, data_dir=root,
              run=lambda cmd: ran.append(cmd) or 0, installed=False)
    assert not root.exists() and not ran


def test_uninstall_refuses_a_folder_that_is_not_progues(tmp_path: Path) -> None:
    other = tmp_path / "documents"
    other.mkdir()
    status = uninstall(ask=lambda _: "y", out=lambda _: None, data_dir=other,
                       run=lambda cmd: 0, installed=True)
    assert status == 1 and other.exists()


def test_uninstall_reports_a_pip_failure(tmp_path: Path) -> None:
    out: list[str] = []
    status = uninstall(ask=lambda _: "y", out=out.append, data_dir=tmp_path / "progue",
                       run=lambda cmd: 3, installed=True, platform='linux')
    assert status == 3 and any("pip uninstall" in line for line in out)


def test_run_game_prints_the_data_folder(capsys: Any) -> None:
    import pRoguelike
    pRoguelike.run_game(['--data-dir'])
    assert capsys.readouterr().out.strip() == paths.DATA_DIR


def test_run_game_rejects_unknown_options(capsys: Any) -> None:
    import pytest
    import pRoguelike
    with pytest.raises(SystemExit) as stop:
        pRoguelike.run_game(['--bogus'])
    assert stop.value.code == 2 and '--uninstall' in capsys.readouterr().out
    with pytest.raises(SystemExit) as stop:
        pRoguelike.run_game(['--help'])
    assert stop.value.code == 0


def test_uninstall_on_windows_prints_the_pip_command(tmp_path: Path) -> None:
    root = tmp_path / "PRogue"
    _legacy_tree(root)
    ran: list[list[str]] = []
    out: list[str] = []
    status = uninstall(ask=lambda _: "y", out=out.append, data_dir=root,
                       run=lambda cmd: ran.append(cmd) or 0, installed=True, platform='win32')
    assert status == 0 and not root.exists() and not ran
    assert any("pip uninstall -y progue" in line for line in out)

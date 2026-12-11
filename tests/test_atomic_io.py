"""Tests for classes/atomic_io.py and the atomic save, morgue and score writes."""
from __future__ import annotations

import json
import os
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import MagicMock, patch

from classes.atomic_io import write_json_atomic, write_text_atomic
from classes.game import Game
from classes.save_manager import EMERGENCY_SAVE_NAME, EMERGENCY_SLOT, SaveManager


class TestWriteTextAtomic(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_writes_new_file(self) -> None:
        path = self.dir / "a.txt"
        write_text_atomic(path, "hello")
        self.assertEqual(path.read_text(encoding="utf-8"), "hello")
        self.assertEqual(os.listdir(self.dir), ["a.txt"])

    def test_replaces_existing_file(self) -> None:
        path = self.dir / "a.txt"
        path.write_text("old", encoding="utf-8")
        write_text_atomic(path, "new")
        self.assertEqual(path.read_text(encoding="utf-8"), "new")

    def test_failed_replace_keeps_old_file_and_removes_temp(self) -> None:
        path = self.dir / "a.txt"
        path.write_text("old", encoding="utf-8")
        with patch("classes.atomic_io.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                write_text_atomic(path, "new")
        self.assertEqual(path.read_text(encoding="utf-8"), "old")
        self.assertEqual(os.listdir(self.dir), ["a.txt"])

    def test_json_serialization_error_leaves_file_alone(self) -> None:
        path = self.dir / "a.json"
        path.write_text("[1]", encoding="utf-8")
        with self.assertRaises(TypeError):
            write_json_atomic(path, {"bad": object()})
        self.assertEqual(path.read_text(encoding="utf-8"), "[1]")
        self.assertEqual(os.listdir(self.dir), ["a.json"])

    @unittest.skipIf(os.name == "nt", "POSIX permission bits")
    def test_keeps_existing_mode_and_new_files_follow_umask(self) -> None:
        path = self.dir / "a.txt"
        path.write_text("old", encoding="utf-8")
        os.chmod(path, 0o640)
        write_text_atomic(path, "new")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        fresh = self.dir / "b.txt"
        write_text_atomic(fresh, "x")
        umask = os.umask(0)
        os.umask(umask)
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o666 & ~umask)

    def test_json_round_trip(self) -> None:
        path = self.dir / "a.json"
        write_json_atomic(path, {"x": [1, 2]})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"x": [1, 2]})


class TestAtomicSave(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 80)
        self.game = Game.create_minimal(24, 80, screen)
        self.manager = SaveManager(save_dir=str(self.dir))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_failed_save_keeps_previous_save(self) -> None:
        self.manager.save_game(self.game, 1)
        before = (self.dir / "save_1.json").read_text()
        self.game.player.name = "Changed"
        with patch("classes.atomic_io.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.manager.save_game(self.game, 1)
        self.assertEqual((self.dir / "save_1.json").read_text(), before)
        self.assertEqual(os.listdir(self.dir), ["save_1.json"])

    def test_emergency_slot_has_its_own_file(self) -> None:
        self.manager.save_game(self.game, EMERGENCY_SLOT)
        self.assertTrue((self.dir / EMERGENCY_SAVE_NAME).exists())
        info: Any = self.manager.get_save_info(EMERGENCY_SLOT)
        self.assertTrue(info["exists"])
        self.assertFalse(self.manager.get_save_info(1)["exists"])
        self.assertTrue(self.manager.delete_save(EMERGENCY_SLOT))
        self.assertFalse((self.dir / EMERGENCY_SAVE_NAME).exists())

    def test_other_slots_still_invalid(self) -> None:
        for slot in (0, -2, 11):
            with self.assertRaises(ValueError):
                self.manager.slot_path(slot)


if __name__ == "__main__":
    unittest.main()

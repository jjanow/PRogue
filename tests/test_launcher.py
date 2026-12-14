"""Tests for the progue.sh launcher in the repo root (POSIX only)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parent.parent / 'progue.sh'


@unittest.skipIf(os.name == 'nt' or shutil.which('sh') is None, 'POSIX shell launcher')
class LauncherTests(unittest.TestCase):
    def run_launcher(self, *args: str, python: str | None = None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, PYTHON=python or sys.executable)
        return subprocess.run(['sh', str(LAUNCHER), *args], capture_output=True, text=True,
                              env=env, timeout=60, check=False)

    def test_passes_arguments_to_the_game(self) -> None:
        result = self.run_launcher('--help')
        self.assertEqual(result.returncode, 0)
        self.assertIn('usage: progue', result.stdout)

    def test_help_offers_the_terminal_option(self) -> None:
        result = self.run_launcher('--help')
        self.assertIn('--terminal', result.stdout)
        self.assertIn('graphical window (the default)', result.stdout)

    def test_passes_terminal_options_through(self) -> None:
        result = self.run_launcher('--terminal', '--tile-size', '24')
        self.assertEqual(result.returncode, 2)
        self.assertIn('not --terminal', result.stderr)

    def test_reports_missing_python(self) -> None:
        result = self.run_launcher('--help', python='no-such-python-for-progue')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Python 3.10 or newer', result.stderr)


if __name__ == '__main__':
    unittest.main()

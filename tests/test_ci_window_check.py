import sys
import unittest
from unittest import mock

from pathlib import Path

import pRoguelike
from tools import ci_window_check


class CiWindowCheckTest(unittest.TestCase):
    def _run(self, reason: str | None, driver: str, platform: str = "win32") -> int:
        def fake_run_graphics(size: int, tileset: Path | None, notes: list[str]) -> str | None:
            if reason is None:
                pRoguelike.main_menu(mock.Mock(), notes)
            return reason

        with mock.patch.object(pRoguelike, "run_graphics", fake_run_graphics), \
                mock.patch.object(pRoguelike, "main_menu", pRoguelike.main_menu), \
                mock.patch("pygame.display.get_driver", return_value=driver), \
                mock.patch.object(sys, "platform", platform), \
                mock.patch("builtins.print"):
            return ci_window_check.main()

    def test_passes_when_the_window_opens_with_the_platform_driver(self) -> None:
        self.assertEqual(self._run(None, "windows"), 0)
        self.assertEqual(self._run(None, "cocoa", "darwin"), 0)

    def test_fails_on_a_terminal_fallback(self) -> None:
        self.assertEqual(self._run("no graphical display is available", "windows"), 1)

    def test_fails_on_another_driver(self) -> None:
        self.assertEqual(self._run(None, "offscreen"), 1)


if __name__ == "__main__":
    unittest.main()

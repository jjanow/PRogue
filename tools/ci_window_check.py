"""CI check: the default frontend opens a real window with the platform's own SDL driver.

Run on a desktop session (the GitHub Windows and macOS runners, or Linux with a display):
``python tools/ci_window_check.py``. It goes through ``run_graphics`` as ``progue`` does, but
closes the window as soon as it is open instead of showing the main menu. Exit status 1 when
the game would have fallen back to the terminal or SDL picked another driver.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pRoguelike  # noqa: E402

EXPECTED_DRIVERS = {"win32": "windows", "darwin": "cocoa"}


def main() -> int:
    import pygame

    seen: list[str] = []

    def opened(display: object, notes: list[str], world_size: object = None) -> None:
        seen.append(pygame.display.get_driver())

    pRoguelike.main_menu = opened  # type: ignore[assignment]
    reason = pRoguelike.run_graphics(24, None, [])
    if reason is not None:
        print(f"The game would fall back to the terminal: {reason}")
        return 1
    expected = EXPECTED_DRIVERS.get(sys.platform, "x11")
    if seen != [expected]:
        print(f"Expected the {expected} driver, got {seen}")
        return 1
    print(f"The window opened with the {expected} driver")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The ``progue`` command line: the window by default, ``--terminal``, and the fallback to the terminal."""
from __future__ import annotations

import sys
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import pRoguelike


def _run(argv: list[str], graphics_result: str | None = None) -> tuple[MagicMock, MagicMock]:
    with patch.object(pRoguelike, 'run_graphics', return_value=graphics_result) as graphics, \
            patch.object(pRoguelike, 'wrapper') as terminal, \
            patch.object(pRoguelike.paths, 'import_legacy_files', return_value=['moved a file']):
        pRoguelike.run_game(argv)
    return graphics, terminal


def test_the_window_is_the_default() -> None:
    graphics, terminal = _run([])
    graphics.assert_called_once_with(40, None, ['moved a file'], None)
    terminal.assert_not_called()


def test_graphics_flag_is_an_alias_and_tile_options_need_no_flag(tmp_path: Any) -> None:
    graphics, _ = _run(['--graphics', '--tile-size', '24'])
    graphics.assert_called_once_with(24, None, ['moved a file'], None)
    manifest = tmp_path / 'tileset.json'
    graphics, _ = _run(['--tileset', str(manifest)])
    graphics.assert_called_once_with(40, manifest, ['moved a file'], None)


def test_terminal_flag_plays_in_curses() -> None:
    graphics, terminal = _run(['--terminal'])
    graphics.assert_not_called()
    terminal.assert_called_once_with(pRoguelike.run_terminal, ['moved a file'], None)


@pytest.mark.parametrize('extra', [['--tile-size', '24'], ['--tileset', 'x.json']])
def test_tile_options_are_refused_with_terminal(extra: list[str], capsys: Any) -> None:
    with pytest.raises(SystemExit) as stop:
        pRoguelike.run_game(['--terminal', *extra])
    assert stop.value.code == 2 and 'not --terminal' in capsys.readouterr().err


def test_terminal_and_graphics_are_exclusive(capsys: Any) -> None:
    with pytest.raises(SystemExit) as stop:
        pRoguelike.run_game(['--terminal', '--graphics'])
    assert stop.value.code == 2


def test_falls_back_to_the_terminal_with_a_note() -> None:
    graphics, terminal = _run([], graphics_result='no graphical display is available')
    graphics.assert_called_once()
    terminal.assert_called_once_with(pRoguelike.run_terminal, [
        'Playing in the terminal: no graphical display is available. Use --terminal to skip the window.',
        'moved a file'], None)


def test_no_display_reason() -> None:
    reason = pRoguelike.no_display_reason
    assert reason({}, 'linux') == 'no graphical display is available'
    assert reason({'DISPLAY': ':0'}, 'linux') is None
    assert reason({'WAYLAND_DISPLAY': 'wayland-0'}, 'linux') is None
    assert reason({'SDL_VIDEODRIVER': 'dummy'}, 'linux') is None
    assert reason({}, 'win32') is None and reason({}, 'darwin') is None


def test_video_driver_pins_x11_when_only_display_is_set() -> None:
    driver = pRoguelike.video_driver_for
    assert driver({'DISPLAY': ':0'}, 'linux') == 'x11'
    assert driver({'DISPLAY': ':0', 'WAYLAND_DISPLAY': 'wayland-0'}, 'linux') is None
    assert driver({'DISPLAY': ':0', 'SDL_VIDEODRIVER': 'dummy'}, 'linux') is None
    assert driver({'WAYLAND_DISPLAY': 'wayland-0'}, 'linux') is None
    assert driver({'DISPLAY': ':0'}, 'darwin') is None


def test_run_graphics_reports_missing_pygame_without_a_window() -> None:
    with patch.object(pRoguelike, 'no_display_reason', return_value=None), \
            patch.dict(sys.modules, {'classes.graphics_display': None}):
        result = pRoguelike.run_graphics(40, None, [])
    assert result is not None and 'pygame-ce is not installed' in result


def test_run_graphics_reports_a_window_that_cannot_open() -> None:
    pygame = pytest.importorskip('pygame')
    with patch.object(pRoguelike, 'no_display_reason', return_value=None), \
            patch('classes.graphics_display.GraphicalDisplay', side_effect=pygame.error('No desktop')), \
            patch('classes.graphics_display.close_graphics') as close, \
            patch.object(pRoguelike, 'main_menu') as menu:
        result = pRoguelike.run_graphics(40, None, [])
    assert result == 'the window could not open (No desktop)'
    close.assert_called_once()
    menu.assert_not_called()


def test_a_bad_tile_option_still_stops_with_a_message() -> None:
    pytest.importorskip('pygame')
    with patch.object(pRoguelike, 'no_display_reason', return_value=None), \
            patch('classes.graphics_display.GraphicalDisplay', side_effect=ValueError('No tiles at 33 px.')), \
            patch('classes.graphics_display.close_graphics'):
        with pytest.raises(SystemExit, match='No tiles at 33 px'):
            pRoguelike.run_graphics(33, None, [])


def test_run_graphics_skips_the_window_without_a_display() -> None:
    with patch.object(pRoguelike, 'no_display_reason', return_value='no graphical display is available'), \
            patch.object(pRoguelike, 'main_menu') as menu:
        assert pRoguelike.run_graphics(40, None, []) == 'no graphical display is available'
    menu.assert_not_called()

"""Shared fixtures for all test modules."""
from __future__ import annotations
from typing import Any
import pytest
from unittest.mock import MagicMock

from classes.entity import Entity
from classes.game import Game
from classes.map_generator import MapGenerator
from classes import morgue
from classes import options
from classes import data_packs, paths, scripting


@pytest.fixture(autouse=True)
def _isolate_run_records(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirect saves, morgue files, the score table and options to a temp dir so tests never
    write into the repo or the per-user folder."""
    monkeypatch.setattr(morgue, "MORGUE_DIR", str(tmp_path / "morgues"))
    monkeypatch.setattr(morgue, "SCORES_PATH", str(tmp_path / "scores.json"))
    monkeypatch.setattr(options, "OPTIONS_PATH", str(tmp_path / "options.json"))
    monkeypatch.setattr(paths, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(paths, "SAVES_DIR", str(tmp_path / "saves"))


@pytest.fixture(autouse=True)
def _restore_base_content() -> Any:
    """A test that installs data packs or pack scripts gets the base game back afterwards."""
    yield
    data_packs.activate_base()
    scripting.install(scripting.Registry())


@pytest.fixture
def mock_stdscr() -> MagicMock:
    mock = MagicMock()
    mock.getmaxyx.return_value = (24, 80)
    return mock


@pytest.fixture
def bare_player() -> Entity:
    """Entity with default stats and no items."""
    return Entity(5, 5, '@', 'TestPlayer', 100, 0, 0)


def _apply_minimal_map(game: Game) -> None:
    """Populate a game instance with a deterministic 10×20 map containing one room."""
    h, w = 10, 20
    game.map = [['#'] * w for _ in range(h)]
    for y in range(2, 7):
        for x in range(2, 12):
            game.map[y][x] = '.'
    game.rooms = [(2, 2, 10, 5)]
    game.height = h
    game.width = w
    game.visible = [[False] * w for _ in range(h)]
    game.explored = [[False] * w for _ in range(h)]
    game.stairs_up_x, game.stairs_up_y = 3, 3
    game.stairs_x, game.stairs_y = 10, 4
    game.player.x, game.player.y = 5, 4
    mg = MapGenerator(24, 80)
    mg.height = h
    mg.width = w
    game.map_generator = mg


@pytest.fixture
def minimal_game(mock_stdscr: Any) -> Game:
    """Minimal Game instance with a hand-crafted map — no curses rendering."""
    game = Game.create_minimal(24, 80, mock_stdscr)
    _apply_minimal_map(game)
    return game

"""Tests for StaticMapLoader, town map loading, and town/dungeon transitions."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from classes.entity import Entity
from classes.game import Game
from classes.item import Item
from classes.save_manager import SaveManager
from classes.static_map_loader import StaticMapLoader


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_TOWN_PATH = Path(__file__).parent.parent / "data" / "maps" / "town.json"


def _make_town_game(mock_stdscr: MagicMock) -> Game:
    """Return a fully-initialised Game starting in town."""
    import curses as real_curses
    real_curses.start_color = lambda: None  # type: ignore[assignment]
    real_curses.init_pair = lambda *a: None  # type: ignore[assignment]
    return Game(21, 80, mock_stdscr, start_in_town=True)


def _apply_dungeon_map(game: Game) -> None:
    """Reconfigure a minimal_game into dungeon mode with valid stair positions."""
    game.in_town = False
    game.dungeon_level = 1
    game.stairs_up_x, game.stairs_up_y = 3, 3
    game.stairs_x, game.stairs_y = 10, 4
    game.map[3][3] = '<'
    game.map[4][10] = '>'
    game.town_cache.clear()


# ---------------------------------------------------------------------------
# StaticMapLoader — format parsing
# ---------------------------------------------------------------------------

class TestStaticMapLoaderBasic:
    def test_legend_substitutes_tile_char(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {
            "tiles": ["#@#"],
            "legend": {"@": {"tile": "."}},
            "fov_mode": "dungeon"
        }
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        grid, _rooms, _spawns, _meta = StaticMapLoader().load(p)
        assert grid[0][1] == '.'

    def test_short_rows_padded_with_walls(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {
            "tiles": ["###", "#."],  # second row is short
            "legend": {},
            "fov_mode": "dungeon"
        }
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        grid, _rooms, _spawns, _meta = StaticMapLoader().load(p)
        assert len(grid[0]) == len(grid[1])
        assert grid[1][2] == '#'  # padded with wall

    def test_multiple_spawn_tags(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {
            "tiles": ["@.>"],
            "legend": {
                "@": {"tile": ".", "tag": "player_start"},
                ">": {"tile": ">", "tag": "dungeon_entrance"},
            },
            "fov_mode": "dungeon"
        }
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        _grid, _rooms, spawns, _meta = StaticMapLoader().load(p)
        assert spawns["player_start"] == (0, 0)
        assert spawns["dungeon_entrance"] == (2, 0)

    def test_auto_detects_stair_down_as_dungeon_entrance(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {
            "tiles": [".>"],
            "legend": {},
            "fov_mode": "dungeon"
        }
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        _grid, _rooms, spawns, _meta = StaticMapLoader().load(p)
        assert spawns.get("dungeon_entrance") == (1, 0)

    def test_enemy_spawning_defaults_to_true(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {"tiles": ["#.#"], "legend": {}, "fov_mode": "dungeon"}
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        _grid, _rooms, _spawns, meta = StaticMapLoader().load(p)
        assert meta["enemy_spawning"] is True


class TestStaticMapLoaderRooms:
    def test_outdoor_creates_single_interior_room(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {
            "tiles": ["####", "#..#", "#..#", "####"],
            "legend": {},
            "fov_mode": "outdoor"
        }
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        _grid, rooms, _spawns, _meta = StaticMapLoader().load(p)
        assert len(rooms) == 1
        assert rooms[0] == (1, 1, 2, 2)  # (x, y, w, h) of interior

    def test_dungeon_mode_uses_explicit_rooms(self, tmp_path: Path) -> None:
        data: dict[str, Any] = {
            "tiles": ["####", "#..#", "####"],
            "legend": {},
            "fov_mode": "dungeon",
            "rooms": [[1, 1, 2, 1]]
        }
        p = tmp_path / "m.json"
        p.write_text(json.dumps(data))
        _grid, rooms, _spawns, _meta = StaticMapLoader().load(p)
        assert rooms == [(1, 1, 2, 1)]


# ---------------------------------------------------------------------------
# Town map file — structure checks
# ---------------------------------------------------------------------------

class TestTownMapFile:
    def test_gate_is_at_the_town_boundary(self) -> None:
        grid, _r, spawns, _m = StaticMapLoader().load(_TOWN_PATH)
        gate_x, gate_y = spawns["town_gate"]
        assert gate_y == len(grid) - 1
        assert grid[gate_y][gate_x] == '<'

    def test_player_start_tile_is_floor(self) -> None:
        grid, _r, spawns, _m = StaticMapLoader().load(_TOWN_PATH)
        px, py = spawns["player_start"]
        assert grid[py][px] == '.'

    def test_outdoor_fov_mode(self) -> None:
        _g, _r, _s, meta = StaticMapLoader().load(_TOWN_PATH)
        assert meta["fov_mode"] == "outdoor"

    def test_town_map_matches_dungeon_dimensions(self) -> None:
        grid, _r, _s, _m = StaticMapLoader().load(_TOWN_PATH)
        assert len(grid) == 23
        assert len(grid[0]) == 80


# ---------------------------------------------------------------------------
# Game initialisation — starts in town
# ---------------------------------------------------------------------------

class TestGameStartsInTown:
    def test_a_new_game_starts_in_a_town_without_stairs_monsters_or_loot(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        _grid, _r, spawns, _m = StaticMapLoader().load(_TOWN_PATH)
        assert game.in_town and game.dungeon_level == 0
        assert (game.player.x, game.player.y) == spawns['player_start']
        assert (game.stairs_x, game.stairs_y) == (None, None)
        assert (game.stairs_up_x, game.stairs_up_y) == (None, None)
        assert len(game.enemies) == 0 and game.allow_enemy_spawning is False
        assert len(game.items) == 0

    def test_trees_are_passable(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        trees = [(x, y) for y, row in enumerate(game.map) for x, tile in enumerate(row) if tile == 'T']
        assert trees and all(game.is_valid_move(x, y) for x, y in trees)


# ---------------------------------------------------------------------------
# use_stairs — town behaviour
# ---------------------------------------------------------------------------

class TestTownTravel:
    def test_down_in_town_does_nothing(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        game.use_stairs('down')
        assert game.in_town

    def test_up_in_town_explains_how_to_leave(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        game.use_stairs('up')
        assert any('town gate' in m.lower() for m in game.messages)


# ---------------------------------------------------------------------------
# use_stairs — dungeon → overworld return (level 1 up-stairs)
# ---------------------------------------------------------------------------

class TestUseStairsDungeonReturn:
    def test_up_from_level_1_returns_to_overworld(self, minimal_game: Game) -> None:
        _apply_dungeon_map(minimal_game)
        assert minimal_game.stairs_up_x is not None and minimal_game.stairs_up_y is not None
        minimal_game.player.x = minimal_game.stairs_up_x
        minimal_game.player.y = minimal_game.stairs_up_y
        minimal_game.use_stairs('up')
        assert minimal_game.in_overworld
        assert minimal_game.dungeon_level == 0

    def test_up_from_level_2_stays_in_the_dungeon(self, minimal_game: Game) -> None:
        _apply_dungeon_map(minimal_game)
        minimal_game.dungeon_level = 2
        assert minimal_game.stairs_up_x is not None and minimal_game.stairs_up_y is not None
        minimal_game.player.x = minimal_game.stairs_up_x
        minimal_game.player.y = minimal_game.stairs_up_y
        minimal_game.use_stairs('up')
        assert minimal_game.in_town is False
        assert minimal_game.in_overworld is False
        assert minimal_game.dungeon_level == 1


# ---------------------------------------------------------------------------
# Town FOV cache — explored grid survives dungeon round-trip
# ---------------------------------------------------------------------------

class TestTownExploredCache:
    def test_explored_restored_on_return_to_town(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        # Explore several tiles, then go to dungeon and back.
        game.explored[7][24] = True
        game.explored[5][10] = True
        game.enter_dungeon()
        game.return_to_town()
        assert game.explored[7][24] is True
        assert game.explored[5][10] is True

    def test_fresh_return_without_prior_explore_does_not_crash(self, minimal_game: Game) -> None:
        """returning to town with no cached state should work fine."""
        _apply_dungeon_map(minimal_game)
        minimal_game.return_to_town()


# ---------------------------------------------------------------------------
# Town item cache — items survive dungeon round-trip
# ---------------------------------------------------------------------------

def test_town_and_dungeon_items_stay_where_they_were_left(mock_stdscr: MagicMock) -> None:
    game = _make_town_game(mock_stdscr)
    game.place_on_floor(Item('Town Sword', None), 5, 5)
    game.enter_dungeon()
    assert not any(i.name == 'Town Sword' for i in game.items)
    game.place_on_floor(Item('Dungeon Loot', None), 3, 3)
    game.return_to_town()
    assert [i.name for i in game.items] == ['Town Sword']


# ---------------------------------------------------------------------------
# enter_dungeon / return_to_town — state checks
# ---------------------------------------------------------------------------

class TestTransitions:
    def test_player_placed_inside_gate_on_return(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        arrival = game.player.x, game.player.y
        game.enter_dungeon()
        game.return_to_town()
        assert (game.player.x, game.player.y) == arrival

    def test_enter_dungeon_clears_enemies(self, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        game.enemies.append(Entity(5, 5, 'E', 'Ghost', 10, 0, 0))
        game.enter_dungeon()
        # Dungeon generates new enemies; but the ghost we added must be gone
        assert not any(e.name == 'Ghost' for e in game.enemies)


# ---------------------------------------------------------------------------
# Save/load round-trips with town state
# ---------------------------------------------------------------------------

class TestSaveLoadTownState:
    def test_town_explored_cache_survives_save_load(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        game = _make_town_game(mock_stdscr)
        # Explore a specific tile, then enter dungeon (caches it).
        game.explored[7][24] = True
        game.enter_dungeon()
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        sm.load_game(loaded, 1)
        assert loaded.town_cache[loaded.world.town_id].explored[7][24]

    @pytest.mark.parametrize("in_dungeon", [False, True])
    def test_allow_enemy_spawning_survives_save_load(
            self, tmp_path: Path, mock_stdscr: MagicMock, in_dungeon: bool) -> None:
        game = _make_town_game(mock_stdscr)
        if in_dungeon:
            game.enter_dungeon()
        assert game.allow_enemy_spawning is in_dungeon
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        sm.load_game(loaded, 1)
        assert loaded.allow_enemy_spawning is in_dungeon

    def test_no_town_cache_in_old_save_does_not_crash(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        """Saves without cached visits should load without error."""
        game = _make_town_game(mock_stdscr)
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(game, 1)
        # Strip the new key to simulate an old save file.
        save_file = tmp_path / "save_1.json"
        data = json.loads(save_file.read_text())
        data['version'] = '2.17'
        data.pop('town_id')
        data['game_state'].pop('town_cache')
        save_file.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        sm.load_game(loaded, 1)  # must not raise
        assert not loaded.town_cache

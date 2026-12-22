"""Locked doors (classes/locks.py) and the Game rules around them."""
from __future__ import annotations

import json
from classes import rng as run_rng
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from classes import skill_system as sk
from classes.game import Game
from classes.locks import place_locks, reachable, room_entries
from classes.map_generator import RoomType
from classes.save_manager import SaveManager
from classes.skill_system import LockSettings
from classes.targeting import describe_tile

ALWAYS = LockSettings(chance=1.0, max_entries=2)


def _grid(rows: list[str]) -> list[list[str]]:
    return [list(row) for row in rows]


# A left room (start), a corridor, and a right room reached only through one door.
_VAULT_MAP = [
    "##############",
    "#...#####....#",
    "#...+...+....#",
    "#...#####....#",
    "##############",
]
_ROOMS = [(1, 1, 3, 3), (9, 1, 4, 3)]


class TestPlaceLocks:
    def test_locks_a_vault_whose_only_way_in_is_a_door(self) -> None:
        grid = _grid(_VAULT_MAP)
        locked = place_locks(grid, _ROOMS, {0: RoomType.EMPTY, 1: RoomType.TREASURE}, [(2, 2)], settings=ALWAYS)
        assert locked == {(8, 2)}
        assert grid[2][8] == '+'
        assert (10, 2) not in reachable(grid, (2, 2), locked)

    def test_floor_entry_becomes_a_door(self) -> None:
        rows = list(_VAULT_MAP)
        rows[2] = "#...+........#"
        grid = _grid(rows)
        locked = place_locks(grid, _ROOMS, {1: RoomType.TREASURE}, [(2, 2)], settings=ALWAYS)
        assert locked == {(8, 2)} and grid[2][8] == '+'

    def test_never_locks_a_room_holding_a_protected_point(self) -> None:
        grid = _grid(_VAULT_MAP)
        assert place_locks(grid, _ROOMS, {1: RoomType.TREASURE}, [(2, 2), (11, 2)], settings=ALWAYS) == set()

    def test_never_cuts_off_anything_but_the_room(self) -> None:
        # The corridor runs on past the vault door to a third room: locking would cut it off.
        rows = [
            "##################",
            "#...#####....#####",
            "#...+.........+..#",
            "#...#####....#####",
            "##################",
        ]
        grid = _grid(rows)
        rooms = [(1, 1, 3, 3), (9, 1, 4, 3), (15, 2, 2, 1)]
        assert place_locks(grid, rooms, {1: RoomType.TREASURE}, [(2, 2)], settings=ALWAYS) == set()

    def test_too_many_entries_or_chance_zero(self) -> None:
        grid = _grid(_VAULT_MAP)
        never = LockSettings(chance=0.0)
        assert place_locks(grid, _ROOMS, {1: RoomType.TREASURE}, [(2, 2)], settings=never) == set()
        one = LockSettings(chance=1.0, max_entries=0)
        assert place_locks(grid, _ROOMS, {1: RoomType.TREASURE}, [(2, 2)], settings=one) == set()

    def test_trap_tiles_never_become_doors(self) -> None:
        grid = _grid(_VAULT_MAP)
        assert place_locks(grid, _ROOMS, {1: RoomType.TREASURE}, [(2, 2)], settings=ALWAYS, avoid=[(8, 2)]) == set()

    def test_room_entries_include_corners(self) -> None:
        rows = list(_VAULT_MAP)
        rows[0] = "########.#####"
        grid = _grid(rows)
        assert sorted(room_entries(grid, _ROOMS[1], _ROOMS) or []) == [(8, 0), (8, 2)]

    def test_stairs_stay_reachable_over_many_seeds(self, mock_stdscr: MagicMock) -> None:
        """With locked doors as walls, both stairs (and the boss arena) stay reachable on real levels."""
        locked_levels = 0
        for seed in range(120):
            run_rng.seed(seed)
            game = Game.create_minimal(24, 80, mock_stdscr)
            game.in_town = False
            game.dungeon_level = 1 + seed % 20
            game._generate_random_level()  # pyright: ignore[reportPrivateUsage]
            reach = reachable(game.map, (game.player.x, game.player.y), game.locked_doors)
            for point in game._lock_protected_points():  # pyright: ignore[reportPrivateUsage]
                assert point in reach, (seed, point)
            for x, y in game.locked_doors:
                assert game.map[y][x] == '+'
            locked_levels += bool(game.locked_doors)
        assert locked_levels > 0


@pytest.fixture
def door_game(minimal_game: Game) -> Game:
    """The minimal map with a locked door east of the player at (6, 4)."""
    game = minimal_game
    game.enemies = []
    game.map[4][6] = '+'
    game.locked_doors = {(6, 4)}
    game.invalidate_flow_field()
    return game


class TestLockedDoorPlay:
    def test_bash_without_lockpicking(self, door_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr('classes.game.random.random', lambda: 0.99)
        door_game.player_move_or_attack(1, 0)
        assert (6, 4) in door_game.locked_doors
        assert "The door holds." in door_game.messages
        assert (door_game.player.x, door_game.player.y) == (5, 4)
        monkeypatch.setattr('classes.game.random.random', lambda: 0.0)
        door_game.player_move_or_attack(1, 0)
        assert (6, 4) not in door_game.locked_doors and door_game.map[4][6] == '/'
        assert "The door bursts open!" in door_game.messages

    def test_bash_is_loud(self, door_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr('classes.game.random.random', lambda: 0.99)
        noises: list[float] = []
        door_game.emit_noise = lambda x, y, level: noises.append(level)  # type: ignore[method-assign]
        door_game.player_move_or_attack(1, 0)
        assert noises == [sk.SETTINGS.locks.bash_noise]

    def test_pick_with_lockpicking_trains_it(self, door_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        hero = door_game.player
        hero.skills.learns = True
        hero.skills.values["Lockpicking"] = 100
        monkeypatch.setattr('classes.game.random.random', lambda: 0.0)
        door_game.open_door(1, 0)
        assert "The lock clicks open." in door_game.messages
        assert door_game.map[4][6] == '/'
        opened = hero.skills.values["Lockpicking"]
        assert opened > 100
        door_game.map[4][6] = '+'
        door_game.locked_doors = {(6, 4)}
        hero.skills.values["Lockpicking"], hero.skills.progress["Lockpicking"] = 100, 0.0
        monkeypatch.setattr('classes.game.random.random', lambda: 0.99)
        door_game.open_door(1, 0)
        assert "You fail to pick the lock." in door_game.messages
        assert 100 < hero.skills.values["Lockpicking"] < opened  # the same lock, and a failure

    def test_pathing_treats_locked_doors_as_walls(self, door_game: Game) -> None:
        game = door_game
        # Wall off the rest of column 6 so the door is the only way east.
        for y in range(len(game.map)):
            if y != 4:
                game.map[y][6] = '#'
        game.invalidate_flow_field()
        dist, _ = game.get_flow_field()
        assert (6, 4) not in dist and (8, 4) not in dist
        assert game.find_path((5, 4), (8, 4)) is None
        game.locked_doors = set()
        game.invalidate_flow_field()
        assert game.find_path((5, 4), (8, 4)) is not None

    def test_look_says_locked(self, door_game: Game) -> None:
        door_game.explored[4][6] = True
        door_game.visible[4][6] = True
        assert "You see a locked door." in describe_tile(door_game, 6, 4)

    def test_locks_round_trip_and_cache(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        run_rng.seed(11)
        game = Game.create_minimal(24, 80, mock_stdscr)
        game.in_town = False
        game.dungeon_level = 1
        game._generate_random_level()  # pyright: ignore[reportPrivateUsage]
        game.locked_doors = {(1, 1)}
        game.next_level()
        assert game.level_cache[(game.dungeon_id, 1)].locked_doors == {(1, 1)}
        game.locked_doors = {(2, 3)}
        SaveManager(save_dir=str(tmp_path)).save_game(game, 1)
        data = json.loads((tmp_path / "save_1.json").read_text())
        assert data['game_state']['locked_doors'] == [[2, 3]]
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.locked_doors == {(2, 3)}
        assert loaded.level_cache[(loaded.dungeon_id, 1)].locked_doors == {(1, 1)}
        loaded.previous_level()
        assert loaded.locked_doors == {(1, 1)}

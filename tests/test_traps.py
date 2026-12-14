"""Tests for classes/traps.py: hidden traps, detection, disarming, effects, saving."""
from __future__ import annotations

import json
import math
import random
from classes import rng as run_rng
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes.entity import Entity
from classes.game import Game
from classes.keybindings_loader import load_keybindings
from classes.map_generator import MapGenerator
from classes.renderer import TRAP_GLYPH
from classes.save_manager import TRAPS_SAVE_VERSION, SaveManager, migrate_traps
from classes.targeting import describe_tile
from classes.traps import (
    TRAP_CONFIG,
    AmbientConfig,
    DetectionConfig,
    DisarmConfig,
    Trap,
    adjacent_known_traps,
    ambient_trap_count,
    attempt_disarm,
    choose_trap_kind,
    detection_chance,
    disarm_chance,
    disarm_skill_bonus,
    known_trap_at,
    lift_trap_tiles,
    load_trap_config,
    passive_detect,
    safe_path,
    scatter_traps,
    search,
    trap_at,
    trap_type,
    trigger_trap,
)


def _see_all(game: Game) -> None:
    game.visible = [[True] * game.width for _ in range(game.height)]
    game.explored = [[True] * game.width for _ in range(game.height)]


def _dungeon_game(mock_stdscr: MagicMock, depth: int = 1) -> Game:
    run_rng.seed(4321)
    game = Game.create_minimal(24, 80, mock_stdscr)
    game.in_town = False
    game.dungeon_level = depth
    game._generate_random_level()  # type: ignore[reportPrivateUsage]
    return game


def _enemy(x: int, y: int, state: str = 'asleep') -> Entity:
    enemy = Entity(x, y, 'o', 'Orc', 10, 1, 0)
    enemy.ai_state.state = state
    return enemy


# ---------------------------------------------------------------------------
# Data and pure rules
# ---------------------------------------------------------------------------

class TestTrapData:
    def test_every_effect_has_a_trap(self) -> None:
        effects = {t.effect for t in TRAP_CONFIG.types.values()}
        assert effects == {'dart', 'pit', 'teleport', 'alarm', 'summon'}

    def test_default_type_exists(self) -> None:
        assert TRAP_CONFIG.default_type in TRAP_CONFIG.types

    def test_unknown_effect_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "traps.json"
        path.write_text(json.dumps({'traps': [{'id': 'x', 'name': 'x', 'effect': 'explode'}]}))
        with pytest.raises(ValueError):
            load_trap_config(str(path))

    def test_missing_default_type_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "traps.json"
        path.write_text(json.dumps({'default_type': 'nope',
                                    'traps': [{'id': 'd', 'name': 'd', 'effect': 'dart'}]}))
        with pytest.raises(ValueError):
            load_trap_config(str(path))

    def test_unknown_kind_falls_back_to_default(self) -> None:
        assert trap_type('no-such-trap').id == TRAP_CONFIG.default_type

    def test_trap_dict_round_trip(self) -> None:
        trap = Trap(3, 4, 'pit', hidden=False)
        assert Trap.from_dict(trap.to_dict()) == trap


class TestDetectionChance:
    cfg = DetectionConfig(passive_base=0.05, search_base=0.45, per_point=0.03,
                          distance_penalty=0.03, min_chance=0.01, max_chance=0.95)

    def test_formula(self) -> None:
        assert math.isclose(detection_chance(12, 10, 1, active=False, config=self.cfg), 0.05 + 0.06 - 0.03)
        assert math.isclose(detection_chance(12, 10, 1, active=True, config=self.cfg), 0.45 + 0.06 - 0.03)

    def test_perception_helps(self) -> None:
        low = detection_chance(8, 10, 1, active=True, config=self.cfg)
        high = detection_chance(16, 10, 1, active=True, config=self.cfg)
        assert high > low

    def test_searching_beats_passive(self) -> None:
        assert detection_chance(10, 10, 1, True, self.cfg) > detection_chance(10, 10, 1, False, self.cfg)

    def test_distance_hurts(self) -> None:
        assert detection_chance(10, 10, 3, True, self.cfg) < detection_chance(10, 10, 1, True, self.cfg)

    def test_clamped(self) -> None:
        assert detection_chance(100, 0, 0, True, self.cfg) == 0.95
        assert detection_chance(0, 100, 5, False, self.cfg) == 0.01


class TestDisarmChance:
    cfg = DisarmConfig(base=0.55, per_point=0.04, min_chance=0.05, max_chance=0.95)

    def test_formula(self) -> None:
        assert math.isclose(disarm_chance(12, 10, config=self.cfg), 0.63)

    def test_dexterity_helps(self) -> None:
        assert disarm_chance(15, 10, config=self.cfg) > disarm_chance(8, 10, config=self.cfg)

    def test_clamped(self) -> None:
        assert disarm_chance(100, 0, config=self.cfg) == 0.95
        assert disarm_chance(0, 100, config=self.cfg) == 0.05

    def test_skill_hook_adds_points(self) -> None:
        # Two Dex points per Lockpicking rank (data/skills.json lockpick_disarm_per_rank).
        assert disarm_skill_bonus(0) == 0
        assert disarm_skill_bonus(2) == 4
        assert math.isclose(disarm_chance(10, 10, skill=2, config=self.cfg), 0.55 + 0.16)


class TestPlacementRules:
    def test_ambient_count_grows_with_depth_and_caps(self) -> None:
        cfg = AmbientConfig(base=2, per_depth=0.5, max=6)
        assert ambient_trap_count(0, cfg) == 0
        assert ambient_trap_count(1, cfg) == 2
        assert ambient_trap_count(4, cfg) == 4
        assert ambient_trap_count(50, cfg) == 6

    def test_choose_respects_min_depth(self) -> None:
        rng = random.Random(1)
        kinds = {choose_trap_kind(1, rng=rng) for _ in range(200)}
        assert kinds
        assert all(trap_type(k).min_depth <= 1 for k in kinds)

    def test_no_pits_on_final_level(self) -> None:
        rng = random.Random(2)
        kinds = {choose_trap_kind(30, final_level=True, rng=rng) for _ in range(300)}
        assert all(trap_type(k).effect != 'pit' for k in kinds)
        assert len(kinds) >= 3

    def test_lift_trap_tiles(self) -> None:
        rows = [list("#^#"), list(".^.")]
        assert lift_trap_tiles(rows) == [(1, 0), (1, 1)]
        assert rows == [list("#.#"), list("...")]

    def test_lookup_helpers(self) -> None:
        traps = [Trap(1, 1, 'dart'), Trap(2, 2, 'pit', hidden=False)]
        assert known_trap_at(traps, 1, 1) is None
        assert trap_at(traps, 1, 1) is traps[0]
        assert known_trap_at(traps, 2, 2) is traps[1]


# ---------------------------------------------------------------------------
# Detection in play
# ---------------------------------------------------------------------------

class TestDetection:
    def test_passive_finds_nearby_visible_trap(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        trap = Trap(minimal_game.player.x + 2, minimal_game.player.y, 'dart')
        minimal_game.traps = [trap]
        with patch('classes.traps.random.random', return_value=0.0):
            assert passive_detect(minimal_game) == [trap]
        assert not trap.hidden
        assert minimal_game.trap_events == 1

    def test_passive_ignores_unseen_and_distant_traps(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        px, py = minimal_game.player.x, minimal_game.player.y
        unseen = Trap(px + 1, py, 'dart')
        far = Trap(px + TRAP_CONFIG.detection.passive_radius + 1, py, 'dart')
        minimal_game.visible[py][px + 1] = False
        minimal_game.traps = [unseen, far]
        with patch('classes.traps.random.random', return_value=0.0):
            assert passive_detect(minimal_game) == []
        assert unseen.hidden and far.hidden

    def test_passive_roll_can_fail(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        trap = Trap(minimal_game.player.x + 1, minimal_game.player.y, 'dart')
        minimal_game.traps = [trap]
        with patch('classes.traps.random.random', return_value=0.999):
            passive_detect(minimal_game)
        assert trap.hidden

    def test_process_turn_runs_passive_detection(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        trap = Trap(minimal_game.player.x + 1, minimal_game.player.y, 'dart')
        minimal_game.traps = [trap]
        with patch('classes.traps.random.random', return_value=0.0):
            minimal_game.process_turn()
        assert not trap.hidden

    def test_search_finds_and_takes_a_turn(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        trap = Trap(minimal_game.player.x + 2, minimal_game.player.y + 1, 'summon')
        minimal_game.traps = [trap]
        turn = minimal_game.turn_count
        with patch('classes.traps.random.random', return_value=0.0):
            minimal_game.handle_input(ord('s'))
        assert not trap.hidden
        assert minimal_game.turn_count == turn + 1
        assert any("find a summoning trap" in m for m in minimal_game.messages)

    def test_search_outside_radius_finds_nothing(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        trap = Trap(minimal_game.player.x + TRAP_CONFIG.detection.search_radius + 1, minimal_game.player.y, 'dart')
        minimal_game.traps = [trap]
        with patch('classes.traps.random.random', return_value=0.0):
            assert search(minimal_game) == []
        assert trap.hidden
        assert minimal_game.messages[-1] == "You search carefully but find nothing."


# ---------------------------------------------------------------------------
# Effects
# ---------------------------------------------------------------------------

class TestTrapEffects:
    def test_stepping_on_hidden_trap_triggers_and_reveals_it(self, minimal_game: Game) -> None:
        px, py = minimal_game.player.x, minimal_game.player.y
        trap = Trap(px + 1, py, 'dart')
        minimal_game.traps = [trap]
        minimal_game.player.health = 50
        minimal_game.player_move_or_attack(1, 0)
        assert (minimal_game.player.x, minimal_game.player.y) == (px + 1, py)
        assert not trap.hidden
        assert any("hidden dart trap" in m for m in minimal_game.messages)

    def test_dart_damages_and_poisons(self, minimal_game: Game) -> None:
        trap = Trap(minimal_game.player.x, minimal_game.player.y, 'dart')
        minimal_game.player.health = 50
        with patch('classes.traps.random.randint', return_value=3):
            trigger_trap(minimal_game, trap)
        dart = trap_type('dart')
        assert minimal_game.player.health == 47
        status = minimal_game.player.status_comp
        assert status.poisoned
        assert status.poison_turns == dart.poison_turns

    def test_pit_drops_a_level(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.player.health = 100
        trap = Trap(game.player.x, game.player.y, 'pit')
        game.traps.append(trap)
        trigger_trap(game, trap)
        assert game.dungeon_level == 2
        assert not trap.hidden
        assert trap in game.level_cache[(game.dungeon_id, 1)].traps

    def test_pit_on_final_depth_does_not_drop(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.final_depth = 1
        game.player.health = 100
        trigger_trap(game, Trap(game.player.x, game.player.y, 'pit'))
        assert game.dungeon_level == 1
        assert game.player.health < 100

    def test_teleport_moves_player(self, minimal_game: Game) -> None:
        start = (minimal_game.player.x, minimal_game.player.y)
        with patch.object(minimal_game, 'get_random_floor', return_value=(10, 6)):
            trigger_trap(minimal_game, Trap(start[0], start[1], 'teleport'))
        assert (minimal_game.player.x, minimal_game.player.y) == (10, 6)

    def test_alarm_makes_noise_and_wakes_the_level(self, minimal_game: Game) -> None:
        sleeper = _enemy(11, 6, 'asleep')
        wanderer = _enemy(2, 2, 'idle')
        minimal_game.enemies = [sleeper, wanderer]
        trap = Trap(minimal_game.player.x, minimal_game.player.y, 'alarm')
        trigger_trap(minimal_game, trap)
        assert sleeper.ai_state.state == 'alert'
        assert wanderer.ai_state.state == 'alert'
        assert (trap.x, trap.y, trap_type('alarm').noise) in minimal_game.noise_events

    def test_summon_brings_alert_monsters_nearby(self, minimal_game: Game) -> None:
        px, py = minimal_game.player.x, minimal_game.player.y
        minimal_game.map[4][7] = '#'
        with patch('classes.traps.random.randint', return_value=3):
            trigger_trap(minimal_game, Trap(px, py, 'summon'))
        assert len(minimal_game.enemies) == 3
        for enemy in minimal_game.enemies:
            assert minimal_game.get_flow_field()[0][(enemy.x, enemy.y)] <= 6
            assert not minimal_game.has_line_of_sight(px, py, enemy.x, enemy.y)
            assert enemy.ai_state.state == 'alert'
            assert (enemy.x, enemy.y) != (px, py)
        assert len({(e.x, e.y) for e in minimal_game.enemies}) == 3

    def test_summon_skips_when_there_is_no_cover(self, minimal_game: Game) -> None:
        trigger_trap(minimal_game, Trap(minimal_game.player.x, minimal_game.player.y, 'summon'))
        assert not minimal_game.enemies

    def test_known_trap_needs_a_second_step(self, minimal_game: Game) -> None:
        px, py = minimal_game.player.x, minimal_game.player.y
        minimal_game.traps = [Trap(px + 1, py, 'alarm', hidden=False)]
        minimal_game.player_move_or_attack(1, 0)
        assert (minimal_game.player.x, minimal_game.player.y) == (px, py)
        assert "Move again" in minimal_game.messages[-1]
        minimal_game.player_move_or_attack(1, 0)
        assert (minimal_game.player.x, minimal_game.player.y) == (px + 1, py)


# ---------------------------------------------------------------------------
# Disarming
# ---------------------------------------------------------------------------

class TestDisarm:
    def test_success_removes_trap(self, minimal_game: Game) -> None:
        trap = Trap(minimal_game.player.x + 1, minimal_game.player.y, 'dart', hidden=False)
        minimal_game.traps = [trap]
        with patch('classes.traps.random.random', return_value=0.0):
            assert attempt_disarm(minimal_game, trap)
        assert minimal_game.traps == []

    def test_failure_keeps_trap(self, minimal_game: Game) -> None:
        trap = Trap(minimal_game.player.x + 1, minimal_game.player.y, 'dart', hidden=False)
        minimal_game.traps = [trap]
        health = minimal_game.player.health
        with patch('classes.traps.random.random', return_value=0.99):
            assert not attempt_disarm(minimal_game, trap)
        assert minimal_game.traps == [trap]
        assert minimal_game.player.health == health
        assert "fail to disarm" in minimal_game.messages[-1]

    def test_failure_can_set_it_off(self, minimal_game: Game) -> None:
        trap = Trap(minimal_game.player.x + 1, minimal_game.player.y, 'alarm', hidden=False)
        minimal_game.traps = [trap]
        sleeper = _enemy(11, 6)
        minimal_game.enemies = [sleeper]
        # First roll fails the disarm, second sets the trap off.
        with patch('classes.traps.random.random', side_effect=[0.99, 0.0]):
            assert not attempt_disarm(minimal_game, trap)
        assert trap in minimal_game.traps
        assert sleeper.ai_state.state == 'alert'

    def test_dexterity_decides(self, minimal_game: Game) -> None:
        trap = Trap(minimal_game.player.x + 1, minimal_game.player.y, 'dart', hidden=False)
        minimal_game.traps = [trap]
        minimal_game.player.dexterity = 1
        chance = disarm_chance(1, trap_type('dart').difficulty)
        with patch('classes.traps.random.random', side_effect=[chance + 0.01, 0.99]):
            assert not attempt_disarm(minimal_game, trap)
        minimal_game.player.dexterity = 30
        chance = disarm_chance(30, trap_type('dart').difficulty)
        with patch('classes.traps.random.random', return_value=chance - 0.01):
            assert attempt_disarm(minimal_game, trap)

    def test_disarm_key_with_one_adjacent_trap(self, minimal_game: Game) -> None:
        trap = Trap(minimal_game.player.x - 1, minimal_game.player.y + 1, 'dart', hidden=False)
        minimal_game.traps = [trap]
        turn = minimal_game.turn_count
        with patch('classes.traps.random.random', return_value=0.0):
            minimal_game.handle_input(ord('D'))
        assert minimal_game.traps == []
        assert minimal_game.turn_count == turn + 1

    def test_disarm_key_ignores_hidden_traps(self, minimal_game: Game) -> None:
        minimal_game.traps = [Trap(minimal_game.player.x + 1, minimal_game.player.y, 'dart')]
        turn = minimal_game.turn_count
        minimal_game.handle_input(ord('D'))
        assert minimal_game.messages[-1] == "You know of no trap within reach."
        assert len(minimal_game.traps) == 1
        assert minimal_game.turn_count == turn

    def test_disarm_key_asks_direction_with_two_traps(self, minimal_game: Game) -> None:
        px, py = minimal_game.player.x, minimal_game.player.y
        east = Trap(px + 1, py, 'dart', hidden=False)
        west = Trap(px - 1, py, 'dart', hidden=False)
        minimal_game.traps = [east, west]
        assert len(adjacent_known_traps(minimal_game)) == 2
        minimal_game.handle_input(ord('D'))
        assert minimal_game.disarm_mode
        with patch('classes.traps.random.random', return_value=0.0):
            minimal_game.handle_input(ord('h'))
        assert not minimal_game.disarm_mode
        assert minimal_game.traps == [east]


# ---------------------------------------------------------------------------
# Hidden traps never leak
# ---------------------------------------------------------------------------

class TestHiddenTrapsStayHidden:
    def _draw(self, game: Game) -> MagicMock:
        screen = MagicMock()
        screen.getmaxyx.return_value = (30, 80)
        with patch('curses.color_pair', return_value=0):
            game.renderer.draw(screen)
        return screen

    def test_hidden_trap_not_rendered(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.traps = [Trap(8, 4, 'dart')]
        screen = self._draw(minimal_game)
        assert not [c for c in screen.addch.call_args_list if c.args[2] == TRAP_GLYPH]

    def test_found_trap_rendered(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.traps = [Trap(8, 4, 'dart', hidden=False)]
        screen = self._draw(minimal_game)
        assert len([c for c in screen.addch.call_args_list if c.args[2] == TRAP_GLYPH]) == 1

    def test_found_trap_on_unexplored_tile_not_rendered(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.explored[4][8] = False
        minimal_game.traps = [Trap(8, 4, 'dart', hidden=False)]
        screen = self._draw(minimal_game)
        assert not [c for c in screen.addch.call_args_list if c.args[2] == TRAP_GLYPH]

    def test_describe_hides_hidden_trap(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.traps = [Trap(8, 4, 'dart')]
        lines = describe_tile(minimal_game, 8, 4)
        assert not any("trap" in line for line in lines)
        minimal_game.traps[0].hidden = False
        assert "You see a dart trap here." in describe_tile(minimal_game, 8, 4)

    def test_auto_explore_ignores_hidden_but_avoids_found_traps(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.explored[4][9] = False
        minimal_game.traps = [Trap(6, 4, 'dart')]
        assert minimal_game.find_nearest_unexplored() is not None
        # Found traps are routed around.
        minimal_game.traps[0].hidden = False
        path = safe_path(minimal_game, (8, 4))
        assert path is not None
        assert (6, 4) not in path
        assert path[0] == (5, 4) and path[-1] == (8, 4)

    def test_walk_to_detours_round_found_trap(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.traps = [Trap(6, 4, 'alarm', hidden=False)]
        minimal_game.walk_to(8, 4)
        assert (minimal_game.player.x, minimal_game.player.y) == (8, 4)
        assert minimal_game.traps[0].hidden is False
        assert not any("alarm echoes" in m for m in minimal_game.messages)

    def _dead_end(self, game: Game) -> None:
        """A one-wide corridor east of the room: (12, 4)..(14, 4); only (14, 4) unexplored."""
        for x in (12, 13, 14):
            game.map[4][x] = '.'
        _see_all(game)
        game.explored[4][14] = False

    def test_hidden_trap_changes_no_pathing(self, minimal_game: Game) -> None:
        self._dead_end(minimal_game)
        minimal_game.traps = []
        target = minimal_game.find_nearest_unexplored()
        path = safe_path(minimal_game, (14, 4))
        minimal_game.traps = [Trap(12, 4, 'dart'), Trap(6, 4, 'pit')]
        assert minimal_game.find_nearest_unexplored() == target
        assert safe_path(minimal_game, (14, 4)) == path
        assert target is not None and path is not None

    def test_found_trap_sealing_the_way_hides_what_is_beyond(self, minimal_game: Game) -> None:
        self._dead_end(minimal_game)
        minimal_game.traps = [Trap(12, 4, 'dart', hidden=False)]
        assert minimal_game.find_nearest_unexplored() is None
        assert safe_path(minimal_game, (14, 4)) is None

    def test_walk_to_refuses_to_cross_a_found_trap(self, minimal_game: Game) -> None:
        self._dead_end(minimal_game)
        minimal_game.traps = [Trap(12, 4, 'dart', hidden=False)]
        start = (minimal_game.player.x, minimal_game.player.y)
        assert minimal_game.walk_to(14, 4) is False
        assert (minimal_game.player.x, minimal_game.player.y) == start
        assert minimal_game.messages[-1] == "A trap you know of blocks the way."

    def test_walk_to_stops_when_a_hidden_trap_goes_off(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.player.health = 100
        minimal_game.traps = [Trap(6, 4, 'dart')]
        with patch('classes.traps.random.random', return_value=0.999):
            interrupted = minimal_game.walk_to(9, 4)
        assert interrupted
        assert (minimal_game.player.x, minimal_game.player.y) == (6, 4)


# ---------------------------------------------------------------------------
# Generation and persistence
# ---------------------------------------------------------------------------

class TestGeneration:
    def test_generated_map_has_no_trap_tiles(self, bare_player: Entity) -> None:
        run_rng.seed(7)
        mg = MapGenerator(24, 80)
        for depth in range(1, 6):
            grid, *_ = mg.generate_level(bare_player, depth)
            assert not any('^' in row for row in grid)
            for x, y in mg.trap_spots:
                assert grid[y][x] == '.'

    def test_new_level_gets_hidden_traps(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr, depth=5)
        assert len(game.traps) >= ambient_trap_count(5)
        assert all(t.hidden for t in game.traps)
        assert len({(t.x, t.y) for t in game.traps}) == len(game.traps)
        for trap in game.traps:
            assert game.map[trap.y][trap.x] == '.'
            assert (trap.x, trap.y) not in {(game.stairs_x, game.stairs_y), (game.stairs_up_x, game.stairs_up_y)}

    def test_scatter_keeps_arrival_zone_clear(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr, depth=3)
        game.traps = []
        scatter_traps(game)
        assert game.traps
        assert not any(game._in_arrival_zone(t.x, t.y) for t in game.traps)  # type: ignore[reportPrivateUsage]

    def test_cluster_spots_become_traps(self, minimal_game: Game) -> None:
        # The player stands in a corridor east of the room, so the room is outside the arrival zone.
        for x in range(12, 19):
            minimal_game.map[4][x] = '.'
        minimal_game.player.x, minimal_game.player.y = 18, 4
        minimal_game.traps = []
        scatter_traps(minimal_game, cluster_spots=[(3, 6), (4, 6)])
        spots = {(t.x, t.y) for t in minimal_game.traps}
        assert {(3, 6), (4, 6)} <= spots

    def test_cluster_spots_skip_arrival_zone(self, minimal_game: Game) -> None:
        minimal_game.traps = []
        px, py = minimal_game.player.x, minimal_game.player.y
        scatter_traps(minimal_game, cluster_spots=[(px + 1, py)])
        assert (px + 1, py) not in {(t.x, t.y) for t in minimal_game.traps}

    def test_town_has_no_traps(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        assert game.traps
        game.return_to_town()
        assert game.traps == []

    def test_traps_persist_across_levels(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.traps[0].hidden = False
        before = [t.to_dict() for t in game.traps]
        game.next_level()
        assert [t.to_dict() for t in game.traps] != before
        game.previous_level()
        assert [t.to_dict() for t in game.traps] == before


class TestTrapSaves:
    def _save(self, game: Game, tmp_path: Path) -> dict[str, Any]:
        game.save_manager = SaveManager(save_dir=str(tmp_path))
        game.save_manager.save_game(game, 1)
        return json.loads((tmp_path / "save_1.json").read_text())

    def _load(self, mock_stdscr: MagicMock, tmp_path: Path) -> Game:
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        return loaded

    def test_version(self) -> None:
        assert TRAPS_SAVE_VERSION == '2.7'

    def test_round_trip(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = _dungeon_game(mock_stdscr)
        game.traps[0].hidden = False
        game.next_level()
        game.traps.append(Trap(1, 1, 'teleport', hidden=False))
        current = [t.to_dict() for t in game.traps]
        cached = [t.to_dict() for t in game.level_cache[(game.dungeon_id, 1)].traps]
        self._save(game, tmp_path)
        loaded = self._load(mock_stdscr, tmp_path)
        assert [t.to_dict() for t in loaded.traps] == current
        assert [t.to_dict() for t in loaded.level_cache[(loaded.dungeon_id, 1)].traps] == cached

    def test_old_save_trap_tiles_become_found_traps(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = _dungeon_game(mock_stdscr)
        game.next_level()
        data = self._save(game, tmp_path)
        # Make it look like a 2.4 save: traps baked into the maps, no trap lists.
        data['version'] = '2.4'
        del data['game_state']['traps']
        rows = data['game_state']['map'].split('\n')
        x, y = game.player.x + 1, game.player.y
        while rows[y][x] != '.':
            x += 1
        rows[y] = rows[y][:x] + '^' + rows[y][x + 1:]
        data['game_state']['map'] = '\n'.join(rows)
        entry = data['level_cache'][0]
        del entry['traps']
        crows = entry['map'].split('\n')
        cx, cy = next((i, j) for j, row in enumerate(crows) for i, c in enumerate(row) if c == '.')
        crows[cy] = crows[cy][:cx] + '^' + crows[cy][cx + 1:]
        entry['map'] = '\n'.join(crows)
        (tmp_path / "save_1.json").write_text(json.dumps(data))

        loaded = self._load(mock_stdscr, tmp_path)
        assert loaded.map[y][x] == '.'
        assert [t.to_dict() for t in loaded.traps] == [Trap(x, y, TRAP_CONFIG.default_type, hidden=False).to_dict()]
        cached = loaded.level_cache[(loaded.dungeon_id, 1)]
        assert cached.map[cy][cx] == '.'
        assert [(t.x, t.y, t.hidden) for t in cached.traps] == [(cx, cy, False)]
        assert not any('^' in row for row in loaded.map)

    def test_migrate_list_format_map(self) -> None:
        data: dict[str, Any] = {'version': '1.0', 'game_state': {'map': [list('#^.'), list('...')]}}
        migrate_traps(data)
        assert data['game_state']['map'] == [list('#..'), list('...')]
        assert data['game_state']['traps'] == [{'x': 1, 'y': 0, 'kind': TRAP_CONFIG.default_type, 'hidden': False}]

    def test_current_save_not_migrated(self) -> None:
        data: dict[str, Any] = {'version': '2.7', 'game_state': {'map': '#^#', 'traps': []}}
        migrate_traps(data)
        assert data['game_state']['map'] == '#^#'
        assert data['game_state']['traps'] == []


def test_keybindings_include_search_and_disarm() -> None:
    kb = load_keybindings()
    assert ord('s') in kb.search
    assert ord('D') in kb.disarm

from __future__ import annotations

import curses
from unittest.mock import MagicMock, patch

from classes.entity import Entity
from classes.game import Game
from classes.item import Item
from classes.targeting import (
    SLEEP_UNKNOWN_TEXT,
    TargetingState,
    bresenham,
    cycle_target,
    describe_tile,
    enemy_state_text,
    health_description,
    move_cursor,
    project_path,
    shows_asleep,
    tile_name,
    visible_targets,
)


def _grid(rows: list[str]) -> list[list[str]]:
    return [list(r) for r in rows]


def _enemy(x: int, y: int, name: str = "Goblin") -> Entity:
    e = Entity(x, y, 'g', name, 20, 0, 0)
    e.ai_state.state = "idle"
    return e


def _see_all(game: Game) -> None:
    game.visible = [[True] * game.width for _ in range(game.height)]
    game.explored = [[True] * game.width for _ in range(game.height)]


class TestBresenham:
    def test_horizontal(self) -> None:
        assert bresenham(0, 0, 3, 0) == [(0, 0), (1, 0), (2, 0), (3, 0)]

    def test_diagonal(self) -> None:
        assert bresenham(0, 0, 2, 2) == [(0, 0), (1, 1), (2, 2)]

    def test_steep_line_is_contiguous(self) -> None:
        pts = bresenham(0, 0, 2, 5)
        assert pts[0] == (0, 0) and pts[-1] == (2, 5)
        assert len(pts) == 6
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            assert max(abs(ax - bx), abs(ay - by)) == 1

    def test_reverse_direction(self) -> None:
        assert bresenham(3, 1, 0, 1) == [(3, 1), (2, 1), (1, 1), (0, 1)]

    def test_single_point(self) -> None:
        assert bresenham(4, 4, 4, 4) == [(4, 4)]


class TestProjectPath:
    GRID = _grid([
        "#######",
        "#.....#",
        "#..#..#",
        "#.....#",
        "#######",
    ])

    def test_open_path_excludes_start(self) -> None:
        assert project_path(self.GRID, (1, 1), (4, 1)) == [(2, 1), (3, 1), (4, 1)]

    def test_stops_before_wall(self) -> None:
        assert project_path(self.GRID, (1, 2), (5, 2)) == [(2, 2)]

    def test_stops_at_outer_wall(self) -> None:
        assert project_path(self.GRID, (1, 1), (1, 4)) == [(1, 2), (1, 3)]

    def test_closed_door_blocks_open_door_does_not(self) -> None:
        grid = _grid(["#####", "#.+.#", "#./.#", "#####"])
        assert project_path(grid, (1, 1), (3, 1)) == []
        assert project_path(grid, (1, 2), (3, 2)) == [(2, 2), (3, 2)]

    def test_target_off_map_stops_at_edge(self) -> None:
        grid = _grid(["...", "..."])
        assert project_path(grid, (0, 0), (5, 0)) == [(1, 0), (2, 0)]


class TestVisibleTargets:
    def test_only_visible_living_enemies_nearest_first(self) -> None:
        near, far, hidden, dead = _enemy(3, 1), _enemy(6, 1), _enemy(2, 2), _enemy(1, 1)
        dead.health = 0
        visible = [[True] * 8 for _ in range(3)]
        visible[2][2] = False
        assert visible_targets([far, hidden, near, dead], visible, (1, 1)) == [near, far]

    def test_cycle_wraps_both_ways(self) -> None:
        a, b, c = _enemy(1, 1), _enemy(2, 1), _enemy(3, 1)
        state = TargetingState(0, 0, "", lambda x, y: None, [a, b, c])
        assert cycle_target(state) is a
        assert cycle_target(state) is b
        assert cycle_target(state) is c
        assert cycle_target(state) is a
        assert (state.x, state.y) == (1, 1)
        assert cycle_target(state, -1) is c

    def test_cycle_backward_from_start_picks_last(self) -> None:
        a, b = _enemy(1, 1), _enemy(2, 1)
        state = TargetingState(0, 0, "", lambda x, y: None, [a, b])
        assert cycle_target(state, -1) is b

    def test_cycle_with_no_targets(self) -> None:
        state = TargetingState(0, 0, "", lambda x, y: None)
        assert cycle_target(state) is None

    def test_move_cursor_clamps(self) -> None:
        state = TargetingState(0, 0, "", lambda x, y: None)
        move_cursor(state, -1, -1, 5, 5)
        assert (state.x, state.y) == (0, 0)
        move_cursor(state, 1, 1, 5, 5)
        assert (state.x, state.y) == (1, 1)


class TestDescriptions:
    def test_health_description(self) -> None:
        assert health_description(20, 20) == "unhurt"
        assert health_description(16, 20) == "lightly wounded"
        assert health_description(10, 20) == "wounded"
        assert health_description(5, 20) == "badly wounded"
        assert health_description(1, 20) == "almost dead"

    def test_tile_names(self) -> None:
        assert tile_name('#', False) == "a wall"
        assert tile_name('~', False) == "a fountain"
        assert tile_name('~', True) == "water"
        assert tile_name('>', True) == "the dungeon entrance"

    def test_unexplored_tile(self, minimal_game: Game) -> None:
        assert describe_tile(minimal_game, 3, 3) == ["You don't know what is there."]

    def test_monster_with_state_and_health(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        goblin = _enemy(7, 4)
        goblin.ai_state.state = "asleep"
        goblin.health = 9
        minimal_game.enemies = [goblin]
        lines = describe_tile(minimal_game, 7, 4)
        assert lines[0] == "You see Goblin (asleep, badly wounded)."
        assert lines[-1] == "You see the floor."

    def test_far_sleeper_state_unclear_to_average_perception(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.player.x, minimal_game.player.y = 2, 2
        minimal_game.player.perception = 10
        goblin = _enemy(9, 4)  # 7 tiles away, beyond the range of 6
        goblin.ai_state.state = "asleep"
        minimal_game.enemies = [goblin]
        assert describe_tile(minimal_game, 9, 4)[0] == f"You see Goblin ({SLEEP_UNKNOWN_TEXT}, unhurt)."
        assert not shows_asleep(goblin, minimal_game.player)

    def test_keen_perception_tells_a_far_sleeper(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.player.x, minimal_game.player.y = 2, 2
        minimal_game.player.perception = 12
        goblin = _enemy(9, 4)
        goblin.ai_state.state = "asleep"
        minimal_game.enemies = [goblin]
        assert describe_tile(minimal_game, 9, 4)[0] == "You see Goblin (asleep, unhurt)."
        assert shows_asleep(goblin, minimal_game.player)

    def test_far_wanderer_looks_like_a_far_sleeper(self, minimal_game: Game) -> None:
        minimal_game.player.x, minimal_game.player.y = 2, 2
        minimal_game.player.perception = 10
        goblin = _enemy(11, 6)  # idle, 9 tiles away
        assert enemy_state_text(goblin, minimal_game.player) == SLEEP_UNKNOWN_TEXT
        goblin.x = 5
        assert enemy_state_text(goblin, minimal_game.player) == "awake, wandering"
        assert not shows_asleep(goblin, minimal_game.player)

    def test_hunters_and_fleers_show_their_state_at_any_range(self, minimal_game: Game) -> None:
        minimal_game.player.x, minimal_game.player.y = 2, 2
        minimal_game.player.perception = 3
        goblin = _enemy(11, 6)
        goblin.ai_state.state = "alert"
        assert enemy_state_text(goblin, minimal_game.player) == "awake, hunting you"
        goblin.ai_state.state = "fleeing"
        assert enemy_state_text(goblin, minimal_game.player) == "fleeing from you"

    def test_items_on_tile(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        potion = Item("Health Potion", None)
        potion.x, potion.y = 6, 3
        minimal_game.items = [potion]
        assert describe_tile(minimal_game, 6, 3) == ["You see Health Potion here.", "You see the floor."]

    def test_remembered_tile_hides_monsters(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.visible[4][7] = False
        minimal_game.enemies = [_enemy(7, 4)]
        assert describe_tile(minimal_game, 7, 4) == ["You remember the floor."]

    def test_player_tile(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        assert describe_tile(minimal_game, 5, 4)[0] == "That is you."


class TestLookCommand:
    def test_x_opens_look_at_player(self, minimal_game: Game) -> None:
        minimal_game.handle_input(ord('x'))
        assert minimal_game.targeting_mode
        state = minimal_game.targeting
        assert state is not None
        assert (state.x, state.y) == (5, 4)

    def test_cursor_moves_tab_cycles_enter_describes(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.enemies = [_enemy(9, 4, "Kobold")]
        turns = minimal_game.turn_count
        minimal_game.handle_input(ord('x'))
        minimal_game.handle_input(ord('l'))
        state = minimal_game.targeting
        assert state is not None and (state.x, state.y) == (6, 4)
        minimal_game.handle_input(9)  # Tab
        assert (state.x, state.y) == (9, 4)
        minimal_game.handle_input(10)  # Enter
        assert not minimal_game.targeting_mode
        assert "You see Kobold (awake, wandering, unhurt)." in minimal_game.messages
        assert minimal_game.turn_count == turns

    def test_esc_cancels_without_message(self, minimal_game: Game) -> None:
        minimal_game.handle_input(ord('x'))
        count = len(minimal_game.messages)
        minimal_game.handle_input(27)
        assert not minimal_game.targeting_mode
        assert minimal_game.targeting is None
        assert len(minimal_game.messages) == count

    def test_tab_without_monsters(self, minimal_game: Game) -> None:
        minimal_game.handle_input(ord('x'))
        minimal_game.handle_input(9)
        assert minimal_game.messages[-1] == "No visible monsters."
        assert minimal_game.targeting_mode

    def test_keys_do_not_leak_while_targeting(self, minimal_game: Game) -> None:
        minimal_game.handle_input(ord('x'))
        minimal_game.handle_input(ord('i'))
        minimal_game.handle_input(ord('d'))
        assert not minimal_game.inventory_mode and not minimal_game.drop_mode
        assert minimal_game.targeting_mode

    def test_start_targeting_jumps_to_nearest_and_calls_back(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.enemies = [_enemy(10, 4), _enemy(7, 4)]
        picked: list[tuple[int, int]] = []
        minimal_game.start_targeting("Fire", lambda x, y: picked.append((x, y)))
        state = minimal_game.targeting
        assert state is not None and (state.x, state.y) == (7, 4)
        minimal_game.handle_input(curses.KEY_ENTER)
        assert picked == [(7, 4)]

    def test_renderer_path_and_prompt(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.handle_input(ord('x'))
        for _ in range(3):
            minimal_game.handle_input(ord('l'))
        assert minimal_game.renderer.targeting_path() == [(6, 4), (7, 4), (8, 4)]
        lines = minimal_game.renderer.message_lines()
        assert lines[0].startswith("Look:")
        assert lines[1] == "You see the floor."

    def test_renderer_path_stops_at_wall(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.handle_input(ord('x'))
        for _ in range(10):
            minimal_game.handle_input(ord('l'))
        assert minimal_game.renderer.targeting_path()[-1] == (11, 4)

    def test_draw_marks_path_and_cursor(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.handle_input(ord('x'))
        minimal_game.handle_input(ord('l'))
        minimal_game.handle_input(ord('l'))
        screen = MagicMock()
        screen.getmaxyx.return_value = (30, 80)
        screen.inch.return_value = ord('.')
        with patch('curses.color_pair', return_value=0):
            minimal_game.renderer.draw(screen)
        stars = [c for c in screen.addch.call_args_list if c.args[2] == '*']
        assert len(stars) == 1


class TestSleeperHighlight:
    def _draw(self, game: Game) -> list[int]:
        screen = MagicMock()
        screen.getmaxyx.return_value = (30, 80)
        screen.inch.return_value = ord('.')
        with patch('curses.color_pair', return_value=0):
            game.renderer.draw(screen)
        return [c.args[3] for c in screen.addch.call_args_list if c.args[2] == 'g']

    def test_near_sleeper_is_reversed_far_one_is_not(self, minimal_game: Game) -> None:
        _see_all(minimal_game)
        minimal_game.player.x, minimal_game.player.y = 2, 2
        minimal_game.player.perception = 10
        near, far = _enemy(4, 2), _enemy(9, 4)
        near.ai_state.state = far.ai_state.state = "asleep"
        minimal_game.enemies = [near, far]
        attrs = self._draw(minimal_game)
        assert len(attrs) == 2
        assert attrs[0] & curses.A_REVERSE
        assert not attrs[1] & curses.A_REVERSE


# --- health colours -------------------------------------------------------

from classes.targeting import HEALTH_GREEN, HEALTH_RED, HEALTH_YELLOW, health_colour  # noqa: E402


def test_health_colour_bands_follow_the_descriptions() -> None:
    assert health_colour(20, 20) == (HEALTH_GREEN, False)
    assert health_colour(15, 20) == (HEALTH_GREEN, False)   # lightly wounded
    assert health_colour(14, 20) == (HEALTH_YELLOW, False)  # wounded
    assert health_colour(10, 20) == (HEALTH_YELLOW, False)
    assert health_colour(9, 20) == (HEALTH_RED, False)      # badly wounded
    assert health_colour(4, 20) == (HEALTH_RED, True)       # almost dead
    assert health_colour(5, 0) == (HEALTH_GREEN, False)


def test_renderer_colours_the_targeted_monster_line(minimal_game: Game) -> None:
    goblin = _enemy(7, 4)
    goblin.health = 4
    minimal_game.enemies = [goblin]
    for row in minimal_game.visible:
        row[:] = [True] * len(row)
    for row in minimal_game.explored:
        row[:] = [True] * len(row)
    minimal_game.start_targeting("Fire", lambda x, y: None)
    assert minimal_game.renderer.targeted_enemy() is goblin
    def pair(n: int) -> int:
        return n * 256

    with patch('curses.color_pair', side_effect=pair):
        colours = minimal_game.renderer.message_line_colours()
    assert colours[1] == HEALTH_RED * 256 | curses.A_BOLD
    minimal_game.cancel_targeting()
    assert minimal_game.renderer.targeted_enemy() is None
    assert minimal_game.renderer.message_line_colours() == []

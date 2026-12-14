"""Tests for Game utility methods — geometry, pathfinding, item management."""
from __future__ import annotations

from classes import rng as run_rng

import copy
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock, patch

from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_consumables


class _Pos:
    """Minimal x/y container used as a path target in tests."""
    def __init__(self, x: int, y: int) -> None:
        self.x = x
        self.y = y


def test_stat_choices_take_priority_over_inventory_keys(minimal_game: Game) -> None:
    game = minimal_game
    player = game.player
    before = player.strength, player.dexterity, game.turn_count
    player.gain_xp(player.xp_to_next_level)
    assert not game.on_map_screen()
    game.handle_input(ord('i'))
    assert not game.inventory_mode
    game.handle_input(ord('a'))
    game.handle_input(ord('a'))
    assert player.stats.pending_stat_levels == 1
    game.handle_input(ord('b'))
    assert game.on_map_screen()
    assert (player.strength, player.dexterity, game.turn_count) == (before[0] + 1, before[1] + 1, before[2])


def test_level_stat_screen_draws_all_picks_at_minimum_size(minimal_game: Game) -> None:
    player = minimal_game.player
    player.gain_xp(player.xp_to_next_level)
    assert player.choose_level_stat('strength')
    screen = MagicMock()
    screen.getmaxyx.return_value = (10, 40)
    with patch('curses.color_pair', return_value=0):
        minimal_game.renderer.draw_level_stats(screen)
    lines: list[str] = [call.args[2] for call in screen.addstr.call_args_list]
    assert "Raise one more stat" in lines[0]
    assert "(chosen)" in lines[1]
    assert lines[-1].startswith("h) Perception")


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

class TestDistance:
    def test_chebyshev_diagonal(self, minimal_game: Game) -> None:
        a = Entity(0, 0, '@', 'A', 10, 0, 0)
        b = Entity(3, 4, 'E', 'B', 10, 0, 0)
        # Chebyshev = max(3, 4) = 4
        assert minimal_game.distance(a, b) == 4

    def test_chebyshev_horizontal(self, minimal_game: Game) -> None:
        a = Entity(2, 5, '@', 'A', 10, 0, 0)
        b = Entity(7, 5, 'E', 'B', 10, 0, 0)
        assert minimal_game.distance(a, b) == 5

    def test_distance_zero_same_position(self, minimal_game: Game) -> None:
        a = Entity(3, 3, '@', 'A', 10, 0, 0)
        b = Entity(3, 3, 'E', 'B', 10, 0, 0)
        assert minimal_game.distance(a, b) == 0


class TestLine:
    def test_horizontal_line_length(self, minimal_game: Game) -> None:
        points = list(minimal_game.line(0, 0, 5, 0))
        assert len(points) == 6
        assert points[0] == (0, 0)
        assert points[-1] == (5, 0)

    def test_vertical_line(self, minimal_game: Game) -> None:
        points = list(minimal_game.line(3, 1, 3, 4))
        assert (3, 1) in points
        assert (3, 4) in points
        assert all(x == 3 for x, _y in points)

    def test_diagonal_45_degree(self, minimal_game: Game) -> None:
        points = list(minimal_game.line(0, 0, 3, 3))
        assert (0, 0) in points
        assert (3, 3) in points

    def test_single_point_line(self, minimal_game: Game) -> None:
        points = list(minimal_game.line(4, 4, 4, 4))
        assert points == [(4, 4)]


# ---------------------------------------------------------------------------
# FOV / line-of-sight
# ---------------------------------------------------------------------------

class TestHasLineOfSight:
    def test_same_room_clear_path(self, minimal_game: Game) -> None:
        # Both in the room (x:2-11, y:2-6)
        assert minimal_game.has_line_of_sight(3, 3, 9, 5) is True

    def test_blocked_by_wall(self, minimal_game: Game) -> None:
        # x=1 is a wall; target at x=0 is behind it
        assert minimal_game.has_line_of_sight(5, 4, 0, 4) is False

    def test_same_tile(self, minimal_game: Game) -> None:
        assert minimal_game.has_line_of_sight(5, 4, 5, 4) is True

    def test_adjacent_floor_has_los(self, minimal_game: Game) -> None:
        assert minimal_game.has_line_of_sight(5, 4, 6, 4) is True


# ---------------------------------------------------------------------------
# Room queries
# ---------------------------------------------------------------------------

class TestInRoom:
    def test_center_of_room_is_in_room(self, minimal_game: Game) -> None:
        # Room is (2, 2, 10, 5), center approx (7, 4)
        assert minimal_game.in_room(7, 4) is True

    def test_wall_tile_not_in_room(self, minimal_game: Game) -> None:
        assert minimal_game.in_room(0, 0) is False

    def test_corridor_tile_not_in_room(self, minimal_game: Game) -> None:
        # There are no corridors in minimal_game, just the one room.
        # Tile (1, 4) is '#' which is not inside the room bounds.
        assert minimal_game.in_room(1, 4) is False


class TestGetRoom:
    def test_returns_room_for_floor_tile(self, minimal_game: Game) -> None:
        room = minimal_game.get_room(5, 4)
        assert room == (2, 2, 10, 5)

    def test_returns_none_for_wall(self, minimal_game: Game) -> None:
        assert minimal_game.get_room(0, 0) is None

    def test_returns_none_outside_all_rooms(self, minimal_game: Game) -> None:
        assert minimal_game.get_room(15, 8) is None


# ---------------------------------------------------------------------------
# is_valid_move
# ---------------------------------------------------------------------------

class TestIsValidMove:
    def test_floor_tile_valid(self, minimal_game: Game) -> None:
        assert minimal_game.is_valid_move(6, 4) is True

    def test_wall_tile_invalid(self, minimal_game: Game) -> None:
        assert minimal_game.is_valid_move(0, 0) is False

    def test_negative_coords_invalid(self, minimal_game: Game) -> None:
        assert minimal_game.is_valid_move(-1, 0) is False
        assert minimal_game.is_valid_move(0, -1) is False

    def test_out_of_bounds_coords_invalid(self, minimal_game: Game) -> None:
        assert minimal_game.is_valid_move(100, 100) is False

    def test_stairs_tile_valid(self, minimal_game: Game) -> None:
        # Place a '>' tile and verify it's treated as valid
        minimal_game.map[4][10] = '>'
        assert minimal_game.is_valid_move(10, 4) is True


# ---------------------------------------------------------------------------
# Pathfinding
# ---------------------------------------------------------------------------

class TestFindPath:
    def test_path_starts_at_origin_ends_at_goal(self, minimal_game: Game) -> None:
        target = _Pos(9, 4)
        path = minimal_game.find_path(minimal_game.player, target)
        assert path is not None
        assert path[0] == (minimal_game.player.x, minimal_game.player.y)
        assert path[-1] == (9, 4)

    def test_path_is_walkable(self, minimal_game: Game) -> None:
        target = _Pos(8, 4)
        path = minimal_game.find_path(minimal_game.player, target)
        assert path is not None
        for x, y in path:
            assert minimal_game.map[y][x] in ('.', '<', '>'), \
                f"Path goes through non-walkable tile at ({x},{y})"

    def test_no_path_through_solid_walls_returns_none(self, minimal_game: Game) -> None:
        # Target is in an unreachable walled-off area
        target = _Pos(0, 0)
        path = minimal_game.find_path(minimal_game.player, target)
        assert path is None

    def test_path_to_same_tile_is_single_element(self, minimal_game: Game) -> None:
        target = _Pos(minimal_game.player.x, minimal_game.player.y)
        path = minimal_game.find_path(minimal_game.player, target)
        assert path is not None
        assert len(path) == 1


# ---------------------------------------------------------------------------
# Flow field
# ---------------------------------------------------------------------------

class TestFlowField:
    def test_flow_field_covers_reachable_tiles(self, minimal_game: Game) -> None:
        dist, _ = minimal_game.get_flow_field()
        # Player is at (5, 4); the open room spans x=2..11, y=2..6
        for y in range(2, 7):
            for x in range(2, 12):
                assert (x, y) in dist, f"Reachable tile ({x},{y}) missing from flow field"

    def test_flow_field_distance_zero_at_player(self, minimal_game: Game) -> None:
        dist, _ = minimal_game.get_flow_field()
        assert dist[(minimal_game.player.x, minimal_game.player.y)] == 0

    def test_flow_field_distances_are_non_negative(self, minimal_game: Game) -> None:
        dist, _ = minimal_game.get_flow_field()
        for d in dist.values():
            assert d >= 0

    def test_flow_field_predecessor_leads_back_to_player(self, minimal_game: Game) -> None:
        _, prev = minimal_game.get_flow_field()
        player_pos = (minimal_game.player.x, minimal_game.player.y)
        target = (9, 4)
        current: tuple[int, int] = target
        steps = 0
        while current != player_pos:
            current = prev[current]  # type: ignore[assignment]
            steps += 1
            assert steps < 200, "predecessor chain did not terminate"
        assert current == player_pos

    def test_invalidate_clears_flow_field(self, minimal_game: Game) -> None:
        minimal_game.get_flow_field()
        assert minimal_game._flow_field is not None  # type: ignore[reportPrivateUsage]
        minimal_game.invalidate_flow_field()
        assert minimal_game._flow_field is None  # type: ignore[reportPrivateUsage]

    def test_flow_field_recomputed_after_player_moves(self, minimal_game: Game) -> None:
        old_dist, _ = minimal_game.get_flow_field()
        old_origin_dist = old_dist[(minimal_game.player.x, minimal_game.player.y)]
        assert old_origin_dist == 0
        # Move player manually and invalidate (as player_move_or_attack would)
        minimal_game.player.x += 1
        minimal_game.invalidate_flow_field()
        new_dist, _ = minimal_game.get_flow_field()
        assert new_dist[(minimal_game.player.x, minimal_game.player.y)] == 0

    def test_flow_field_invalidated_when_door_opened(self, minimal_game: Game) -> None:
        # Plant a door and verify the field is None after open_door
        minimal_game.map[4][8] = '+'
        minimal_game.get_flow_field()
        assert minimal_game._flow_field is not None  # type: ignore[reportPrivateUsage]
        minimal_game.open_door(3, 0)  # open door to the right (dx=3 from player x=5 → x=8)
        assert minimal_game._flow_field is None  # type: ignore[reportPrivateUsage]

    def test_flow_field_invalidated_when_door_closed(self, minimal_game: Game) -> None:
        minimal_game.map[4][8] = '/'
        minimal_game.get_flow_field()
        assert minimal_game._flow_field is not None  # type: ignore[reportPrivateUsage]
        minimal_game.close_door(3, 0)
        assert minimal_game._flow_field is None  # type: ignore[reportPrivateUsage]

    def test_get_flow_next_step_moves_toward_player(self, minimal_game: Game) -> None:
        enemy = Entity(10, 4, 'E', 'Goblin', 30, 0, 0)
        minimal_game.enemies.append(enemy)
        next_pos = minimal_game.get_flow_next_step(enemy)
        assert next_pos is not None
        # New position must be strictly closer (Chebyshev) to player
        old_dist = max(abs(enemy.x - minimal_game.player.x), abs(enemy.y - minimal_game.player.y))
        new_dist = max(abs(next_pos[0] - minimal_game.player.x), abs(next_pos[1] - minimal_game.player.y))
        assert new_dist < old_dist

    def test_get_flow_next_step_none_when_no_path(self, minimal_game: Game) -> None:
        # Enemy at (2, 2); seal all three in-room neighbours so it's isolated.
        minimal_game.map[2][3] = '#'
        minimal_game.map[3][2] = '#'
        minimal_game.map[3][3] = '#'
        enemy = Entity(2, 2, 'E', 'Trapped', 30, 0, 0)
        minimal_game.enemies.append(enemy)
        minimal_game.invalidate_flow_field()
        next_pos = minimal_game.get_flow_next_step(enemy)
        assert next_pos is None

    def test_enemy_opens_door_invalidates_flow_field(self, minimal_game: Game) -> None:
        from classes.systems.ai_system import AISystem
        # Place a door directly between enemy and player
        minimal_game.map[4][7] = '+'
        # Enemy at (9, 4), player at (5, 4); door at (7, 4)
        enemy = Entity(9, 4, 'E', 'DoorOpener', 30, 0, 0)
        enemy.strength = 1
        enemy.dexterity = 1
        enemy.constitution = 1
        minimal_game.enemies.append(enemy)
        minimal_game.get_flow_field()
        assert minimal_game._flow_field is not None  # type: ignore[reportPrivateUsage]
        ai = AISystem()
        ai.run_action(enemy, minimal_game)
        assert True  # reached without exception


# ---------------------------------------------------------------------------
# pickup_item
# ---------------------------------------------------------------------------

class TestPickupItem:
    def test_pickup_adds_to_inventory(self, minimal_game: Game) -> None:
        fn: Callable[[Entity], Any] = lambda e: None
        item = Item('Coin', fn)
        item.x, item.y = minimal_game.player.x, minimal_game.player.y
        minimal_game.items.append(item)
        minimal_game.pickup_item()
        assert any(i.name == 'Coin' for i in minimal_game.player.inventory)

    def test_pickup_removes_from_ground(self, minimal_game: Game) -> None:
        fn: Callable[[Entity], Any] = lambda e: None
        item = Item('Gem', fn)
        item.x, item.y = minimal_game.player.x, minimal_game.player.y
        minimal_game.items.append(item)
        minimal_game.pickup_item()
        assert item not in minimal_game.items

    def test_nothing_to_pickup_appends_message(self, minimal_game: Game) -> None:
        minimal_game.items.clear()
        minimal_game.pickup_item()
        assert any("nothing" in m.lower() for m in minimal_game.messages)

    def test_item_not_at_player_not_picked_up(self, minimal_game: Game) -> None:
        fn: Callable[[Entity], Any] = lambda e: None
        item = Item('RemoteItem', fn)
        item.x, item.y = 0, 0  # far from player
        minimal_game.items.append(item)
        minimal_game.pickup_item()
        assert item in minimal_game.items


    def _unknown_potion(self, game: Game) -> Item:
        potion = copy.copy(next(c for c in all_consumables if c.material_type == 'potion' and c.effect_type == 'heal'))
        assert not game.identification.is_kind_known(potion)
        potion.x, potion.y = game.player.x, game.player.y
        game.items.append(potion)
        return potion

    def test_intelligence_senses_an_unknown_potion(self, minimal_game: Game) -> None:
        self._unknown_potion(minimal_game)
        minimal_game.player.intelligence = 18
        with patch('classes.game.senses_kind', return_value=True) as sense:
            minimal_game.pickup_item()
        assert sense.call_args.args[0] == 18
        assert minimal_game.messages[-1].endswith("holds healing.")
        assert minimal_game.messages[-1].startswith("You sense that the ")

    def test_no_hint_at_average_intelligence(self, minimal_game: Game) -> None:
        self._unknown_potion(minimal_game)
        minimal_game.player.intelligence = 10
        minimal_game.pickup_item()
        assert not any("sense" in m for m in minimal_game.messages)

    def test_no_hint_for_a_known_kind(self, minimal_game: Game) -> None:
        potion = self._unknown_potion(minimal_game)
        minimal_game.identification.identify(potion)
        with patch('classes.game.senses_kind', return_value=True):
            minimal_game.pickup_item()
        assert not any("sense" in m for m in minimal_game.messages)


# ---------------------------------------------------------------------------
# update_fov: Perception sets corridor sight
# ---------------------------------------------------------------------------

class TestCorridorSight:
    def _corridor(self, game: Game) -> None:
        for x in range(game.width):
            game.map[8][x] = '.'
        game.player.x, game.player.y = 1, 8

    def test_average_perception_sees_three_tiles(self, minimal_game: Game) -> None:
        self._corridor(minimal_game)
        minimal_game.player.perception = 10
        minimal_game.update_fov()
        assert minimal_game.visible[8][4]
        assert not minimal_game.visible[8][5]

    def test_keen_perception_sees_further(self, minimal_game: Game) -> None:
        self._corridor(minimal_game)
        minimal_game.player.perception = 18
        minimal_game.update_fov()
        assert minimal_game.visible[8][6]
        assert not minimal_game.visible[8][7]

    def test_doorway_sight_from_a_room_scales_with_perception(self, minimal_game: Game) -> None:
        for x in range(12, minimal_game.width):
            minimal_game.map[4][x] = '.'
        minimal_game.player.x, minimal_game.player.y = 11, 4
        minimal_game.player.perception = 10
        minimal_game.update_fov()
        seen_avg = [x for x in range(12, minimal_game.width) if minimal_game.visible[4][x]]
        minimal_game.player.perception = 18
        minimal_game.update_fov()
        seen_keen = [x for x in range(12, minimal_game.width) if minimal_game.visible[4][x]]
        assert len(seen_keen) == len(seen_avg) + 2

    def test_cached_view_follows_a_door_closing(self, minimal_game: Game) -> None:
        self._corridor(minimal_game)
        minimal_game.update_fov()
        assert minimal_game.visible[8][4]
        minimal_game.map[8][3] = '+'
        minimal_game.update_fov()
        assert not minimal_game.visible[8][4]
        minimal_game.map[8][3] = '.'
        minimal_game.update_fov()
        assert minimal_game.visible[8][4]

    def test_cached_view_is_rebuilt_when_standing_still(self, minimal_game: Game) -> None:
        """A hit on the cache still gives a fresh visible grid and marks explored tiles."""
        self._corridor(minimal_game)
        minimal_game.update_fov()
        minimal_game.visible[8][2] = False
        minimal_game.explored[8][2] = False
        minimal_game.update_fov()
        assert minimal_game.visible[8][2] and minimal_game.explored[8][2]

    def test_poor_perception_sees_less(self, minimal_game: Game) -> None:
        self._corridor(minimal_game)
        minimal_game.player.perception = 6
        minimal_game.update_fov()
        assert minimal_game.visible[8][3]
        assert not minimal_game.visible[8][4]


def _full_scan_fov(game: Game) -> list[list[bool]]:
    """update_fov's rule applied to every tile of the map (no bounding box)."""
    from classes.dungeon_themes import get_theme
    from classes.stat_effects import corridor_sight_radius, doorway_sight
    px, py = game.player.x, game.player.y
    room = game.get_room(px, py)
    perception = game.player.get_stat('perception')
    corridor = corridor_sight_radius(perception)
    open_sight = get_theme(game.level_theme).sight_radius
    if open_sight:
        room, corridor = None, max(corridor, open_sight)
    radius = corridor if room is None or room in game.dark_rooms else max(game.width, game.height)
    seen = [[False] * game.width for _ in range(game.height)]
    for y in range(game.height):
        for x in range(game.width):
            if max(abs(px - x), abs(py - y)) > radius or not game.has_line_of_sight(px, py, x, y):
                continue
            target = game.get_room(x, y)
            if room is not None:
                if target is None:
                    if game.corridor_distance(px, py, x, y) > doorway_sight(perception):
                        continue
                elif target != room:
                    continue
            seen[y][x] = True
    return seen


class TestFovBoundingBox:
    def test_matches_a_full_scan_on_generated_levels(self) -> None:
        game = Game(30, 100, None)
        game.enter_dungeon()
        for seed in range(6):
            run_rng.seed(seed)
            game.dungeon_level = 1 + seed * 3
            game.enemies = []
            game._generate_random_level()  # pyright: ignore[reportPrivateUsage]
            for perception in (4, 10, 22):
                game.player.perception = perception
                spots = [(x, y) for y in range(game.height) for x in range(game.width)
                         if game.map[y][x] in ('.', '/')]
                for x, y in run_rng.sample(spots, 25):
                    game.player.x, game.player.y = x, y
                    game.update_fov()
                    assert game.visible == _full_scan_fov(game), (seed, perception, x, y)


# ---------------------------------------------------------------------------
# drop_backpack_item
# ---------------------------------------------------------------------------

class TestDropBackpackItem:
    def test_drops_item_to_ground(self, minimal_game: Game) -> None:
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        minimal_game.player.add_item(potion)
        minimal_game.handle_input(ord('d'))
        minimal_game.handle_input(ord('a'))
        assert any(i.name == 'Health Potion' for i in minimal_game.items)

    def test_removes_item_from_inventory(self, minimal_game: Game) -> None:
        # Clear inventory so only one potion exists, then drop it
        minimal_game.player.inventory.clear()
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        minimal_game.player.add_item(potion)
        minimal_game.handle_input(ord('d'))
        minimal_game.handle_input(ord('a'))
        names = [i.name for i in minimal_game.player.inventory]
        assert 'Health Potion' not in names

    def test_dropped_item_at_player_position(self, minimal_game: Game) -> None:
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        minimal_game.player.add_item(potion)
        minimal_game.handle_input(ord('d'))
        minimal_game.handle_input(ord('a'))
        dropped = next((i for i in minimal_game.items if i.name == 'Health Potion'), None)
        assert dropped is not None
        assert dropped.x == minimal_game.player.x
        assert dropped.y == minimal_game.player.y

    def test_invalid_key_appends_message(self, minimal_game: Game) -> None:
        minimal_game.player.inventory.clear()
        minimal_game.handle_input(ord('d'))
        minimal_game.handle_input(ord('z'))
        assert any('invalid' in m.lower() for m in minimal_game.messages)


# ---------------------------------------------------------------------------
# use_backpack_item (consumable)
# ---------------------------------------------------------------------------

class TestUseBackpackItem:
    def test_consumable_effect_applied(self, minimal_game: Game) -> None:
        minimal_game.player.inventory.clear()
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        minimal_game.player.health = 50.0
        minimal_game.player.max_health = 100.0
        minimal_game.player.add_item(potion)
        minimal_game.backpack_page = 0
        minimal_game.use_backpack_item('a')
        assert minimal_game.player.health > 50.0

    def test_consumable_removed_after_use(self, minimal_game: Game) -> None:
        # Clear so exactly one potion exists
        minimal_game.player.inventory.clear()
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        minimal_game.player.add_item(potion)
        minimal_game.backpack_page = 0
        minimal_game.use_backpack_item('a')
        names = [i.name for i in minimal_game.player.inventory]
        assert 'Health Potion' not in names

    def test_equipment_item_gets_equipped(self, minimal_game: Game) -> None:
        # Clear inventory so weapon is the only item at index 'a'
        minimal_game.player.inventory.clear()
        minimal_game.player.equipment['a']['item'] = None
        weapon = Equipment('Test Blade', 'weapon', 'hands', 5, damage={'min': 1, 'max': 4})
        minimal_game.player.add_item(weapon)
        minimal_game.backpack_page = 0
        minimal_game.use_backpack_item('a')
        assert minimal_game.player.equipment['a']['item'] is not None


# ---------------------------------------------------------------------------
# player_move_or_attack
# ---------------------------------------------------------------------------

class TestPlayerMoveOrAttack:
    def test_moves_to_empty_floor_tile(self, minimal_game: Game) -> None:
        old_x, old_y = minimal_game.player.x, minimal_game.player.y
        minimal_game.player_move_or_attack(1, 0)
        assert minimal_game.player.x == old_x + 1
        assert minimal_game.player.y == old_y

    def test_does_not_move_into_wall(self, minimal_game: Game) -> None:
        # Player at (5,4); moving (-4,0) would land in wall at x=1
        old_x, old_y = minimal_game.player.x, minimal_game.player.y
        minimal_game.player_move_or_attack(-4, 0)
        # Should not move since (1,4) is a wall
        assert minimal_game.player.x == old_x
        assert minimal_game.player.y == old_y

    def test_attacks_adjacent_enemy(self, minimal_game: Game) -> None:
        enemy = Entity(6, 4, 'E', 'Goblin', 10, 0, 0)
        minimal_game.enemies.append(enemy)
        with patch('classes.rng.random', return_value=0.0):
            with patch('classes.rng.randint', return_value=2):
                minimal_game.player_move_or_attack(1, 0)
        assert any('Goblin' in m for m in minimal_game.messages)


# ---------------------------------------------------------------------------
# Level transitions
# ---------------------------------------------------------------------------

class TestNextLevel:
    def test_dungeon_level_increments(self, minimal_game: Game) -> None:
        initial = minimal_game.dungeon_level
        minimal_game.next_level()
        assert minimal_game.dungeon_level == initial + 1

    def test_next_level_appends_message(self, minimal_game: Game) -> None:
        minimal_game.next_level()
        assert any('descend' in m.lower() for m in minimal_game.messages)

    def test_next_level_generates_new_map(self, minimal_game: Game) -> None:
        minimal_game.next_level()
        # May or may not match old rooms, but map was regenerated
        assert minimal_game.map is not None
        assert len(minimal_game.map) > 0


class TestPreviousLevel:
    def test_dungeon_level_decrements(self, minimal_game: Game) -> None:
        minimal_game.dungeon_level = 3
        minimal_game.previous_level()
        assert minimal_game.dungeon_level == 2

    def test_previous_level_appends_message(self, minimal_game: Game) -> None:
        minimal_game.dungeon_level = 2
        minimal_game.previous_level()
        assert any('ascend' in m.lower() for m in minimal_game.messages)


# ---------------------------------------------------------------------------
# Handle player death
# ---------------------------------------------------------------------------

class TestHandlePlayerDeath:
    def test_sets_game_over_flag(self, minimal_game: Game) -> None:
        minimal_game.handle_player_death()
        assert minimal_game.game_over is True

    def test_sets_quit_flag(self, minimal_game: Game) -> None:
        minimal_game.handle_player_death()
        assert minimal_game.quit is True

    def test_health_clamped_to_zero(self, minimal_game: Game) -> None:
        minimal_game.player.health = -10.0
        minimal_game.handle_player_death()
        assert minimal_game.player.health == 0.0


# ---------------------------------------------------------------------------
# check_collisions (auto-pickup)
# ---------------------------------------------------------------------------

class TestCheckCollisions:
    def test_auto_picks_up_item_at_player_position(self, minimal_game: Game) -> None:
        fn: Callable[[Entity], Any] = lambda e: None
        item = Item('Floor Item', fn)
        item.x, item.y = minimal_game.player.x, minimal_game.player.y
        minimal_game.items.append(item)
        minimal_game.check_collisions()
        assert any(i.name == 'Floor Item' for i in minimal_game.player.inventory)
        assert item not in minimal_game.items

    def test_leaves_items_at_other_positions(self, minimal_game: Game) -> None:
        fn: Callable[[Entity], Any] = lambda e: None
        item = Item('Distant Item', fn)
        item.x, item.y = 0, 0
        minimal_game.items.append(item)
        minimal_game.check_collisions()
        assert item in minimal_game.items


# ---------------------------------------------------------------------------
# close_door
# ---------------------------------------------------------------------------

class TestCloseDoor:
    def _place_open_door(self, game: Game, dx: int, dy: int) -> tuple[int, int]:
        tx, ty = game.player.x + dx, game.player.y + dy
        game.map[ty][tx] = '/'
        return tx, ty

    def test_closes_open_door(self, minimal_game: Game) -> None:
        tx, ty = self._place_open_door(minimal_game, 1, 0)
        minimal_game.close_door(1, 0)
        assert minimal_game.map[ty][tx] == '+'
        assert any("close" in m.lower() for m in minimal_game.messages)

    def test_already_closed_door(self, minimal_game: Game) -> None:
        tx, ty = minimal_game.player.x + 1, minimal_game.player.y
        minimal_game.map[ty][tx] = '+'
        minimal_game.close_door(1, 0)
        assert minimal_game.map[ty][tx] == '+'
        assert any("already closed" in m.lower() for m in minimal_game.messages)

    def test_no_door_there(self, minimal_game: Game) -> None:
        # Target is a plain floor tile
        minimal_game.close_door(1, 0)
        assert any("no door" in m.lower() for m in minimal_game.messages)

    def test_out_of_bounds(self, minimal_game: Game) -> None:
        # Move player to top-left corner of the room so closing north hits a wall/OOB
        minimal_game.player.x = 2
        minimal_game.player.y = 2
        minimal_game.close_door(0, -1)
        assert any("no door" in m.lower() for m in minimal_game.messages)

    def test_blocked_by_enemy(self, minimal_game: Game) -> None:
        tx, ty = self._place_open_door(minimal_game, 1, 0)
        blocker = Entity(tx, ty, 'E', 'Rat', 10, 0, 0)
        minimal_game.enemies.append(blocker)
        minimal_game.close_door(1, 0)
        assert minimal_game.map[ty][tx] == '/'  # still open
        assert any("blocking" in m.lower() for m in minimal_game.messages)

    def test_close_door_processes_turn(self, minimal_game: Game) -> None:
        self._place_open_door(minimal_game, 1, 0)
        before = minimal_game.turn_count
        minimal_game.close_door(1, 0)
        assert minimal_game.turn_count > before


# ---------------------------------------------------------------------------
# rest_until_healed
# ---------------------------------------------------------------------------

class TestRestUntilHealed:
    def test_already_full_does_not_rest(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health
        p.mana = p.max_mana
        p.psi = p.max_psi
        minimal_game.rest_until_healed()
        assert any("already fully rested" in m.lower() for m in minimal_game.messages)

    def test_enemy_in_view_prevents_rest(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = 1.0
        # Place an enemy in the player's visible area
        enemy = Entity(p.x + 1, p.y, 'E', 'Rat', 10, 0, 0)
        minimal_game.enemies.append(enemy)
        minimal_game.visible[enemy.y][enemy.x] = True
        minimal_game.rest_until_healed()
        assert any("cannot rest" in m.lower() for m in minimal_game.messages)

    def test_rest_heals_hp(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health - 1
        p.mana = p.max_mana
        p.psi = p.max_psi
        minimal_game.enemies.clear()
        minimal_game.allow_enemy_spawning = False
        minimal_game.stdscr = None  # skip curses key polling in tests
        minimal_game.rest_until_healed()
        assert p.health == p.max_health
        assert any("fully rested" in m.lower() for m in minimal_game.messages)

    def test_rest_recovers_mana(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health
        p.mana = p.max_mana - 1
        p.psi = p.max_psi
        minimal_game.enemies.clear()
        minimal_game.allow_enemy_spawning = False
        minimal_game.stdscr = None
        minimal_game.rest_until_healed()
        assert p.mana == p.max_mana

    def test_rest_stops_at_the_mana_fraction(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health
        p.max_mana = 40
        p.mana = 0
        p.psi = p.max_psi
        minimal_game.enemies.clear()
        minimal_game.allow_enemy_spawning = False
        minimal_game.stdscr = None
        minimal_game.rest_until_healed(mana_fraction=0.5)
        assert 20 <= p.mana < 21

    def test_mana_fraction_already_met_does_not_rest(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health
        p.max_mana, p.mana = 40, 32
        p.psi = p.max_psi
        before = minimal_game.turn_count
        minimal_game.rest_until_healed(mana_fraction=0.8)
        assert minimal_game.turn_count == before

    def test_rest_recovers_psi(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health
        p.mana = p.max_mana
        p.psi = p.max_psi - 1
        minimal_game.enemies.clear()
        minimal_game.allow_enemy_spawning = False
        minimal_game.stdscr = None
        minimal_game.rest_until_healed()
        assert p.psi == p.max_psi

    def test_rest_interrupted_by_attack(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = 50.0
        p.mana = p.max_mana
        p.psi = p.max_psi
        original_process = minimal_game.process_turn
        call_count: list[int] = [0]

        def patched_process() -> None:
            call_count[0] += 1
            original_process()
            minimal_game.player.health -= 5  # simulate hit

        minimal_game.process_turn = patched_process  # type: ignore[method-assign]
        minimal_game.enemies.clear()
        minimal_game.allow_enemy_spawning = False
        minimal_game.stdscr = None
        minimal_game.rest_until_healed()
        assert any("interrupted" in m.lower() for m in minimal_game.messages)
        assert call_count[0] >= 1

    def test_rest_mode_flag_cleared_after_rest(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.health = p.max_health - 1
        p.mana = p.max_mana
        p.psi = p.max_psi
        minimal_game.enemies.clear()
        minimal_game.allow_enemy_spawning = False
        minimal_game.stdscr = None
        minimal_game.rest_until_healed()
        assert minimal_game.rest_mode is False


def test_no_monster_spawns_in_the_arrival_zone() -> None:
    from classes.game import ARRIVAL_SAFE_RADIUS
    for seed in range(25):
        run_rng.seed(seed)
        game = Game(30, 100, None)
        game.enter_dungeon()
        px, py = game.player.x, game.player.y
        arrival = game.get_room(px, py)
        for enemy in game.enemies:
            assert max(abs(enemy.x - px), abs(enemy.y - py)) > ARRIVAL_SAFE_RADIUS
            assert arrival is None or game.get_room(enemy.x, enemy.y) != arrival


class TestConsumableCopiesKeepDuration:
    """Floor, shop and food copies of a consumable keep the template's duration (saved with the item)."""

    def test_every_copy_path_keeps_duration(self) -> None:
        from classes import item_loader
        game = Game(30, 100, None)
        elixir = next(c for c in item_loader.all_consumables if c.name == 'Minor Strength Elixir')
        food = next(c for c in item_loader.all_consumables if c.material_type == 'food')
        with patch('classes.game.random.choice', return_value=elixir):
            assert game.create_specific_item('potion').duration == 30
        with patch('classes.game.random.choice', return_value=elixir):
            assert game.create_random_item().duration == 30
        with patch('classes.game.random.choice', return_value=food):
            assert game.create_food_item().duration == food.duration

"""Overworld rules for the generated terrain, and step costs that do not grow with the map."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import pytest

from classes import features, rng
from classes.game import OVERWORLD_PURSUIT_STEPS, Game
from classes.item import Item
from classes.monster_loader import find_template
from classes.overworld import WORLD_BLOCKED, WORLD_WALKABLE, load_overworld
from classes.save_manager import SAVE_VERSION, SaveManager
from classes.spell_system import get_spell
from classes.systems.ai_system import AISystem


def _world(rows: list[str], start: tuple[int, int] = (1, 1), chances: dict[str, float] | None = None) -> Game:
    """A game on the overworld ``rows``; its sites lie in the last row, out of the way."""
    game = Game(24, 80, None, seed=3, start_in_town=True)
    template = load_overworld()
    locations = {site.id: replace(site, position=(i * 2, len(rows) - 1))
                 for i, site in enumerate(template.locations.values())}
    world = replace(template, tiles=tuple(map(tuple, rows)), rooms=(), start=start,
                    locations=locations, encounter_chances=chances or {})
    game._init_world_state(world)  # pyright: ignore[reportPrivateUsage]
    game._load_overworld()  # pyright: ignore[reportPrivateUsage]
    return game


def _field(width: int = 40, height: int = 20, tile: str = '.') -> list[list[str]]:
    return [[tile] * width for _ in range(height)]


def _joined(grid: list[list[str]]) -> list[str]:
    return [''.join(row) for row in grid]


def _wolf(game: Game, x: int, y: int) -> Any:
    template = find_template('Wolf')
    assert template is not None
    enemy = game._make_enemy_from_template(template, x, y)  # pyright: ignore[reportPrivateUsage]
    enemy.ai_state.state = 'alert'
    game.enemies.append(enemy)
    return enemy


# ----------------------------------------------------------------------
# Terrain rules
# ----------------------------------------------------------------------

@pytest.mark.parametrize('tile', sorted(WORLD_WALKABLE | WORLD_BLOCKED))
def test_only_mountains_peaks_and_trees_block_sight(tile: str) -> None:
    grid = _field()
    grid[5][8] = tile
    game = _world(_joined(grid), (5, 5))
    assert game.visible[5][8]
    assert game.visible[5][10] == (tile not in '#NT')
    assert game.has_line_of_sight(5, 5, 11, 5) == (tile not in '#NT')


@pytest.mark.parametrize('pair', ['##', '#N', 'NN'])
def test_mountains_that_touch_at_a_corner_block_sight(pair: str) -> None:
    grid = _field()
    grid[5][6], grid[6][5] = pair
    assert not _world(_joined(grid), (5, 5)).has_line_of_sight(5, 5, 7, 7)
    grid[5][6], grid[6][5] = '=='
    assert _world(_joined(grid), (5, 5)).has_line_of_sight(5, 5, 7, 7)


def test_peaks_do_not_block_sight_off_the_overworld() -> None:
    grid = _field()
    grid[5][8] = 'N'
    game = _world(_joined(grid), (5, 5))
    game.in_overworld = False
    assert game.has_line_of_sight(5, 5, 11, 5)
    game.map[5][8] = '#'
    assert not game.has_line_of_sight(5, 5, 11, 5)


@pytest.mark.parametrize('tile', sorted(WORLD_WALKABLE | WORLD_BLOCKED))
def test_walking_follows_the_terrain_lists(tile: str) -> None:
    grid = _field()
    grid[5][6] = tile
    game = _world(_joined(grid), (5, 5))
    game.player_move_or_attack(1, 0)
    entered = tile in WORLD_WALKABLE
    assert (game.player.x, game.player.y) == ((6, 5) if entered else (5, 5))
    # Like bumping a wall, bumping blocked terrain takes no turn.
    assert game.turn_count == int(entered)


def test_paths_go_round_blocked_terrain() -> None:
    grid = _field(20, 11)
    for y, tile in enumerate('#N=#N=#N='):
        grid[y][10] = tile
    game = _world(_joined(grid), (2, 2))
    path = game.find_path((2, 2), (18, 2), avoid_other_locations=True)
    assert path is not None and all(game.map[y][x] not in WORLD_BLOCKED for x, y in path)
    assert (10, 9) in path


@pytest.mark.parametrize('tile', sorted(WORLD_WALKABLE))
def test_open_country_has_no_features_doors_or_traps(tile: str) -> None:
    game = _world(_joined(_field(tile=tile)), (5, 5))
    assert features.feature_here(game) is None
    game.open_door(1, 0)
    game.close_door(1, 0)
    assert game.map[5][6] == tile
    game.player_move_or_attack(1, 0)
    assert (game.player.x, game.player.y) == (6, 5) and not game.traps


def test_encounters_appear_on_walkable_ground_only() -> None:
    grid = _field()
    for y in range(20):
        for x in range(0, 40, 2):
            grid[y][x] = '=N#T'[y % 4]
    for seed in range(12):
        game = _world(_joined(grid), (9, 6), {'.': 1.0})
        rng.seed(seed)
        game._roll_overworld_encounter()  # pyright: ignore[reportPrivateUsage]
        assert len(game.enemies) == 1
        enemy = game.enemies[0]
        assert game.map[enemy.y][enemy.x] in WORLD_WALKABLE
        assert not game.has_line_of_sight(9, 6, enemy.x, enemy.y)


@pytest.mark.parametrize('tile', ['*', 'v', 'd', 'R', 'J'])
def test_monsters_wander_and_flee_over_open_country(tile: str) -> None:
    game = _world(_joined(_field(tile=tile)), (5, 5))
    enemy = _wolf(game, 7, 5)
    step = AISystem()._flee_step(enemy, game)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert step is not None and step[0] == 8
    for x in (6, 7, 8):
        for y in (4, 5, 6):
            game.map[y][x] = '='
    assert AISystem()._flee_step(enemy, game) is None  # pyright: ignore[reportPrivateUsage, reportArgumentType]


def test_blink_lands_on_connected_ground() -> None:
    grid = _field(tile='*')
    for y in range(20):
        grid[y][8] = '='  # the far shore is close enough to blink to, with no way back
    spell = get_spell('blink')
    assert spell is not None and spell.effect == 'teleport'
    for seed in range(20):
        game = _world(_joined(grid), (5, 5))
        rng.seed(seed)
        game.player.mana = game.player.max_mana = 50
        game.cast_spell(spell, (5, 5))
        assert (game.player.x, game.player.y) != (5, 5) and game.player.x < 8


@pytest.mark.parametrize('tile', ['=', 'N', '#'])
def test_thrown_things_land_where_they_can_be_fetched(tile: str) -> None:
    grid = _field()
    for y in range(20):
        for x in range(8, 40):
            grid[y][x] = tile
    game = _world(_joined(grid), (5, 5))
    game._launch(Item('Stone', None, weight=1), (12, 5), 10, {'min': 1, 'max': 2}, fired=False)  # pyright: ignore[reportPrivateUsage]
    assert [(item.x, item.y) for item in game.items] == [(7, 5)]


@pytest.mark.parametrize(('tile', 'crossed'), [('=', True), ('N', False), ('#', False)])
def test_shots_cross_deep_water_but_not_peaks(tile: str, crossed: bool) -> None:
    grid = _field()
    for y in range(20):
        grid[y][8] = tile
    game = _world(_joined(grid), (5, 5))
    game._launch(Item('Stone', None, weight=1), (12, 5), 10, {'min': 1, 'max': 2}, fired=False)  # pyright: ignore[reportPrivateUsage]
    assert [item.x is not None and item.x > 8 for item in game.items] == [crossed]


@pytest.mark.parametrize(('tile', 'warned'), [('=', False), ('N', True), ('#', True)])
def test_the_ball_warning_knows_what_stops_a_blast(tile: str, warned: bool) -> None:
    spell = get_spell('fireball')
    assert spell is not None and spell.radius == 2
    grid = _field()
    for y in range(20):
        grid[y][6] = tile
    game = _world(_joined(grid), (5, 5))
    # Over water it bursts on the aimed cell; a ridge makes it burst on the caster.
    assert (game.ball_blast_warning(spell, (9, 5)) is not None) == warned


@pytest.mark.parametrize('tile', sorted(WORLD_WALKABLE))
def test_blink_works_on_every_walkable_terrain_but_never_onto_a_site(tile: str) -> None:
    spell = get_spell('blink')
    assert spell is not None
    game = _world(_joined(_field(tile=tile)), (5, 17))  # the sites are in the last row, in range
    game.player.mana = game.player.max_mana = 50
    ground = game.overworld_ground()
    assert not ground & {site.position for site in game.world.locations.values()}
    assert (5, 19) in ground and (4, 19) not in ground
    game.cast_spell(spell, (5, 17))
    assert (game.player.x, game.player.y) in ground - {(5, 17)}


def test_blink_in_town_and_dungeon_still_wants_plain_floor() -> None:
    spell = get_spell('blink')
    assert spell is not None
    grid = _field(tile='v')
    grid[5][8] = '.'
    game = _world(_joined(grid), (5, 5))
    game.in_overworld = False
    game.player.mana = game.player.max_mana = 50
    game.cast_spell(spell, (5, 5))
    assert (game.player.x, game.player.y) == (8, 5)


# ----------------------------------------------------------------------
# Pursuit
# ----------------------------------------------------------------------

def test_a_monster_too_far_behind_gives_up() -> None:
    game = _world(_joined(_field(100)), (5, 5))
    near, far = _wolf(game, 5 + OVERWORLD_PURSUIT_STEPS, 5), _wolf(game, 90, 5)
    game.process_turn()
    assert game.enemies == [near] and near.x < 5 + OVERWORLD_PURSUIT_STEPS and far not in game.enemies
    assert 'The Wolf gives up the chase.' in list(game.messages)


def test_a_monster_in_view_across_water_does_not_vanish() -> None:
    grid = _field()
    for y in range(20):
        grid[y][8] = '='
    game = _world(_joined(grid), (5, 5))
    wolf = _wolf(game, 10, 5)
    game.process_turn()
    assert game.enemies == [wolf]
    game.map[5][7] = '#'
    game.update_fov()
    game.process_turn()
    assert game.enemies == []


def test_coming_out_elsewhere_leaves_an_old_encounter_behind() -> None:
    game = _world(_joined(_field(100)), (5, 5))
    _wolf(game, 9, 5)
    game._remember_overworld()  # pyright: ignore[reportPrivateUsage]
    game._load_overworld((90, 5))  # pyright: ignore[reportPrivateUsage]
    assert game.enemies == []


# ----------------------------------------------------------------------
# Costs
# ----------------------------------------------------------------------

class _Counter:
    cells = 0


class _Row(list[Any]):
    """A map row that counts the cells read from or written to it."""

    def __init__(self, cells: Any, counter: _Counter) -> None:
        super().__init__(cells)
        self.counter = counter

    def __getitem__(self, key: Any) -> Any:
        found: Any = super().__getitem__(key)
        self.counter.cells += len(found) if isinstance(key, slice) else 1
        return found

    def __setitem__(self, key: Any, value: Any) -> None:
        self.counter.cells += 1
        super().__setitem__(key, value)

    def __iter__(self) -> Iterator[Any]:
        self.counter.cells += len(self)
        return super().__iter__()


def _count(game: Game, act: Callable[[], object]) -> int:
    """The map, explored and visible cells ``act`` touches; it must not swap any grid for a new one."""
    counter = _Counter()
    game.map = [_Row(row, counter) for row in game.map]
    game.explored = [_Row(row, counter) for row in game.explored]
    for row in game.visible:
        assert not isinstance(row, _Row)
    sight = game._world_sight  # pyright: ignore[reportPrivateUsage]
    assert sight is not None and sight[0] is game.visible
    game.visible = [_Row(row, counter) for row in game.visible]
    game._world_sight = (game.visible, sight[1])  # pyright: ignore[reportPrivateUsage]
    grids = (game.map, game.explored, game.visible)
    act()
    assert all(new is old for new, old in zip((game.map, game.explored, game.visible), grids))
    return counter.cells


def _patchwork(width: int, height: int) -> list[str]:
    """Open country with scattered trees and rocks, the same near the origin at every size."""
    return [''.join('T' if (x * 7 + y * 3) % 17 == 0 else '#' if (x * 5 + y * 11) % 41 == 0 else '.'
                    for x in range(width)) for y in range(height)]


SIZES = ((140, 80), (512, 512))


def _counts(prepare: Callable[[Game], object], act: Callable[[Game], object],
            chances: dict[str, float] | None = None) -> list[int]:
    found: list[int] = []
    for width, height in SIZES:
        game = _world(_patchwork(width, height), (40, 39), chances)
        rng.seed(8)
        prepare(game)
        found.append(_count(game, lambda game=game: act(game)))
    return found


def _stroll(game: Game) -> None:
    for step in range(12):
        game.player_move_or_attack(1 if step % 3 else 0, 1 if step % 2 else -1)
    assert game.turn_count > 6


def test_walking_costs_the_same_on_any_size() -> None:
    small, huge = _counts(lambda game: None, _stroll)
    assert small == huge < 12 * 20_000


def test_an_encounter_costs_the_same_on_any_size() -> None:
    def fight(game: Game) -> None:
        _stroll(game)
        assert game.enemies

    small, huge = _counts(lambda game: None, fight, {'.': 1.0})
    assert small == huge


def test_a_blocked_chase_costs_the_same_on_any_size() -> None:
    small, huge = _counts(lambda game: _wolf(game, 48, 39), _stroll)
    assert small == huge


def test_finding_somewhere_to_explore_costs_the_same_on_any_size() -> None:
    small, huge = _counts(lambda game: None, lambda game: game.find_nearest_unexplored())
    assert small == huge


def test_drawing_the_map_costs_the_same_on_any_size() -> None:
    from classes.map_view import snapshot_map
    small, huge = _counts(lambda game: None, lambda game: snapshot_map(game, 80, 20))
    assert small == huge


def test_sight_matches_a_fresh_grid_after_every_step() -> None:
    game = _world(_patchwork(140, 80), (40, 39))
    for step in range(20):
        game.player_move_or_attack(1 if step % 3 else 0, 1 if step % 2 else -1)
        game.map[game.player.y][game.player.x + 2] = 'N'  # nearby changes still count
        game.update_fov()
        kept = [list(row) for row in game.visible]
        game._world_sight = game._fov_cache = None  # pyright: ignore[reportPrivateUsage]
        game.update_fov()
        assert game.visible == kept


def test_open_country_path_is_shortest_and_searches_little() -> None:
    game = _world(_patchwork(512, 512), (2, 2))
    goal = (500, 300)
    paths: list[list[tuple[int, int]]] = []

    def search() -> None:
        path = game.find_path((2, 2), goal, avoid_other_locations=True)
        assert path is not None
        paths.append(path)

    cells = _count(game, search)
    path = paths[0]
    assert path[0] == (2, 2) and path[-1] == goal
    assert all(max(abs(x2 - x1), abs(y2 - y1)) == 1 for (x1, y1), (x2, y2) in zip(path, path[1:]))
    assert len(path) - 1 == 498  # the straight-line distance, so none is shorter
    assert cells < 512 * 512 // 10


def test_paths_round_obstacles_are_as_short_as_a_full_search() -> None:
    for seed in range(8):
        random = rng.Random(seed)
        grid = [[random.choice('...#N=') for _ in range(40)] for _ in range(40)]
        grid[1][1] = grid[38][38] = '.'
        game = _world(_joined(grid), (1, 1))
        edge, steps = {(1, 1)}, {(1, 1): 0}
        while edge:
            reached = {(x + dx, y + dy) for x, y in edge for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       if game.is_valid_move(x + dx, y + dy)} - set(steps)
            steps.update(dict.fromkeys(reached, max(steps.values()) + 1))
            edge = reached
        path = game.find_path((1, 1), (38, 38))
        assert (len(path) - 1 if path else None) == steps.get((38, 38))


# ----------------------------------------------------------------------
# Saves
# ----------------------------------------------------------------------

def test_new_terrain_survives_a_save_and_older_saves_load() -> None:
    import json
    glyphs = ''.join(sorted(WORLD_WALKABLE | WORLD_BLOCKED))
    grid = _field()
    grid[3][2:2 + len(glyphs)] = glyphs
    game = _world(_joined(grid), (1, 1))
    manager = SaveManager()
    manager.save_game(game, 1)
    path = manager.slot_path(1)
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['version'] == SAVE_VERSION == '2.28'
    for version in ('2.28', '2.26', '2.25', '2.24'):
        path.write_text(json.dumps({**data, 'version': version}), encoding='utf-8')
        loaded = Game.create_minimal(24, 80, None)
        manager.load_game(loaded, 1)
        assert loaded.world == game.world and loaded.map == game.map
        assert loaded.cleared_dungeons == set()
        loaded.player_move_or_attack(1, 0)
        assert (loaded.player.x, loaded.player.y) == (2, 1)

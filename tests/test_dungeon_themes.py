"""Dungeon themes (classes/dungeon_themes.py, data/dungeon_themes.json): loader validation,
theme choice by depth, every theme's layout over many seeds and depths, monster bias, the
vault, arrival messages and the save format."""
from __future__ import annotations

import copy
import json
import random
from classes import rng as run_rng
import shutil
import tempfile
import unittest
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

from classes.borg import Borg
from classes.dungeon_themes import (
    ARCHETYPES,
    DUNGEON_THEMES_PATH,
    FEATURE_KINDS,
    ROOM_KINDS,
    THEME_CONFIG,
    Theme,
    choose_theme,
    get_theme,
    load_theme_config,
    parse_theme_config,
)
from classes.entity import Entity
from classes.game import Game
from classes.game_config import DarkRooms, load_game_config
from classes.map_generator import MapGenerator, RoomType, SpecialFeature
from classes.monster_loader import all_monsters
from classes.save_manager import (
    DARK_ROOMS_SAVE_VERSION, THEMES_SAVE_VERSION, SaveManager, migrate_dark_rooms, migrate_themes,
)
from tools import simulate

FINAL_DEPTH = load_game_config().final_depth
WALKABLE = {'.', '+', '<', '>', '^', 'A', '~', 'f', 'b'}
VALID_TILES = WALKABLE | {'#'}


def _raw() -> dict[str, Any]:
    with open(DUNGEON_THEMES_PATH) as f:
        return json.load(f)


def _reachable(grid: list[list[str]], sx: int, sy: int) -> set[tuple[int, int]]:
    seen = {(sx, sy)}
    q = deque([(sx, sy)])
    while q:
        x, y = q.popleft()
        for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            nx, ny = x + dx, y + dy
            if (
                0 <= ny < len(grid) and 0 <= nx < len(grid[0])
                and (nx, ny) not in seen and grid[ny][nx] in WALKABLE
            ):
                seen.add((nx, ny))
                q.append((nx, ny))
    return seen


def _generate(theme: Theme, depth: int, seed: int, final: bool = False) -> tuple[MapGenerator, Any]:
    run_rng.seed(seed)
    gen = MapGenerator(40, 100)
    player = Entity(0, 0, '@', 'P', 100, 0, 0)
    return gen, gen.generate_level(player, depth, final_level=final, theme=theme)


class NoRandom(random.Random):
    """A generator that fails the test if anything draws from it."""

    def random(self) -> float:
        raise AssertionError("drew a random number")


class TestShippedConfig(unittest.TestCase):
    def test_loads(self) -> None:
        config = load_theme_config()
        self.assertIn(config.default, config.themes)
        for tid in ('caves', 'crypts', 'forges', 'abyss', 'vault', 'maze'):
            self.assertIn(tid, config.themes)

    def test_every_depth_has_a_band(self) -> None:
        for depth in range(1, FINAL_DEPTH + 1):
            self.assertIsNotNone(THEME_CONFIG.band_for(depth), depth)

    def test_depth_one_is_plain(self) -> None:
        band = THEME_CONFIG.band_for(1)
        assert band is not None
        self.assertEqual(list(band.themes), [THEME_CONFIG.default])
        self.assertTrue(all(s.min_depth > 1 for s in THEME_CONFIG.specials))

    def test_archetypes_match_monster_data(self) -> None:
        self.assertEqual(ARCHETYPES, {m.archetype for m in all_monsters if not m.unique})

    def test_room_and_feature_names_match_the_generator(self) -> None:
        self.assertTrue(ROOM_KINDS <= {t.value for t in RoomType})
        self.assertEqual(FEATURE_KINDS, {f.value for f in SpecialFeature})

    def test_band_themes_favour_an_archetype_in_range(self) -> None:
        """Each band's main theme favours an archetype with monsters in every one of its depths'
        CR pools (a secondary theme may not: then the plain pool is drawn)."""
        pool = [m for m in all_monsters if not m.unique]
        for band in THEME_CONFIG.bands:
            for tid in [max(band.themes, key=lambda t: band.themes[t])]:
                theme = THEME_CONFIG.themes[tid]
                for archetype in theme.archetypes:
                    for depth in range(band.min_depth, band.max_depth + 1):
                        lo, hi = max(0.1, (depth - 1) * 0.5), depth * 0.5 + 0.5
                        self.assertTrue(
                            any(m.archetype == archetype and lo <= m.challenge_rating <= hi for m in pool),
                            f"{tid}: no {archetype} at depth {depth}",
                        )

    def test_unknown_theme_id_gives_default(self) -> None:
        self.assertEqual(get_theme('').id, THEME_CONFIG.default)
        self.assertEqual(get_theme('no such theme').id, THEME_CONFIG.default)


class TestValidation(unittest.TestCase):
    def _bad(self, mutate: Callable[[dict[str, Any]], object]) -> None:
        raw = _raw()
        mutate(raw)
        with self.assertRaises(ValueError):
            parse_theme_config(raw)

    def test_unknown_top_level_key(self) -> None:
        self._bad(lambda r: r.update(extra=1))

    def test_unknown_theme_key(self) -> None:
        self._bad(lambda r: r['themes']['caves'].update(colour='red'))

    def test_unknown_layout(self) -> None:
        self._bad(lambda r: r['themes']['caves'].update(layout='hexes'))

    def test_unknown_archetype(self) -> None:
        self._bad(lambda r: r['themes']['crypts'].update(archetypes={'undeads': 2}))

    def test_unknown_room_type(self) -> None:
        self._bad(lambda r: r['themes']['crypts'].update(rooms={'boss_arena': 2}))

    def test_unknown_feature(self) -> None:
        self._bad(lambda r: r['themes']['forges'].update(features={'anvil': 2}))

    def test_unknown_wall_colour(self) -> None:
        self._bad(lambda r: r['themes']['forges'].update(wall_colour='orange'))

    def test_negative_weight(self) -> None:
        self._bad(lambda r: r['themes']['crypts'].update(archetypes={'undead': -1}))

    def test_room_too_big(self) -> None:
        self._bad(lambda r: r['themes']['crypts'].update(room_max_w=12))

    def test_vault_needs_rooms_layout(self) -> None:
        self._bad(lambda r: r['themes']['vault'].update(layout='caves'))

    def test_default_must_be_plain_rooms(self) -> None:
        self._bad(lambda r: r.update(default='caves'))

    def test_unknown_default(self) -> None:
        self._bad(lambda r: r.update(default='nowhere'))

    def test_band_unknown_theme(self) -> None:
        self._bad(lambda r: r['bands'][0]['themes'].update(swamp=1))

    def test_band_unknown_key(self) -> None:
        self._bad(lambda r: r['bands'][0].update(weight=1))

    def test_overlapping_bands(self) -> None:
        self._bad(lambda r: r['bands'].append({'from': 3, 'to': 5, 'themes': {'halls': 1}}))

    def test_band_without_weight(self) -> None:
        self._bad(lambda r: r['bands'][0].update(themes={'halls': 0}))

    def test_special_unknown_theme(self) -> None:
        self._bad(lambda r: r['special_levels'].append({'theme': 'arena', 'chance': 0.1}))

    def test_special_chance_above_one(self) -> None:
        self._bad(lambda r: r['special_levels'][0].update(chance=1.5))

    def test_special_on_depth_one(self) -> None:
        self._bad(lambda r: r['special_levels'][0].update(min_depth=1))


class TestChooseTheme(unittest.TestCase):
    def test_depth_one_draws_nothing(self) -> None:
        self.assertEqual(choose_theme(1, rng=NoRandom()).id, THEME_CONFIG.default)

    def test_final_level_holds_the_boss_arena(self) -> None:
        rng = random.Random(3)
        for _ in range(300):
            self.assertTrue(choose_theme(FINAL_DEPTH, final_level=True, rng=rng).allows_boss_arena)

    def test_specials_never_on_the_final_level(self) -> None:
        raw = _raw()
        for special in raw['special_levels']:
            special['chance'] = 1.0
        config = parse_theme_config(raw)
        theme = choose_theme(FINAL_DEPTH, final_level=True, rng=random.Random(1), config=config)
        self.assertNotIn(theme.id, {s.theme for s in config.specials})
        self.assertEqual(choose_theme(FINAL_DEPTH - 1, rng=random.Random(1), config=config).id,
                         config.specials[0].theme)

    def test_bands_pick_their_themes(self) -> None:
        rng = random.Random(5)
        for band in THEME_CONFIG.bands:
            specials = {s.theme for s in THEME_CONFIG.specials}
            seen = Counter(choose_theme(band.min_depth, rng=rng).id for _ in range(400))
            self.assertTrue(set(seen) <= set(band.themes) | specials, seen)
            main = max(band.themes, key=lambda t: band.themes[t])
            self.assertEqual(seen.most_common(1)[0][0], main)

    def test_outside_every_band_is_default(self) -> None:
        self.assertEqual(choose_theme(FINAL_DEPTH + 50, rng=NoRandom(), config=parse_theme_config(
            {**_raw(), 'special_levels': []})).id, THEME_CONFIG.default)


class TestThemedLevels(unittest.TestCase):
    """Every theme over every depth and several seeds: valid tiles, all floor reachable from
    the up stair, the stairs (or the final boss arena) in place, the theme kept."""

    SEEDS = range(3)

    def _check(self, theme: Theme, depth: int, seed: int, final: bool) -> None:
        gen, (grid, rooms, ux, uy, dx, dy) = _generate(theme, depth, seed, final)
        where = f"{theme.id} depth {depth} seed {seed}"
        self.assertEqual(len(grid), 23, where)
        self.assertTrue(all(len(row) == 80 for row in grid), where)
        self.assertTrue(all(c in VALID_TILES for row in grid for c in row), where)
        self.assertTrue(all(grid[0][x] == grid[22][x] == '#' for x in range(80)), where)
        self.assertEqual(grid[uy][ux], '<', where)
        reached = _reachable(grid, ux, uy)
        floor = {(x, y) for y, row in enumerate(grid) for x, c in enumerate(row) if c in WALKABLE}
        self.assertEqual(floor, reached, f"{where}: unreachable floor")
        for rx, ry, rw, rh in rooms:
            self.assertIn((rx + rw // 2, ry + rh // 2), reached, where)
        if final:
            self.assertFalse(any('>' in row for row in grid), where)
            assert gen.boss_room_idx is not None, where
            self.assertEqual(gen.room_types[gen.boss_room_idx], RoomType.BOSS_ARENA)
            self.assertTrue(gen.theme.allows_boss_arena, where)
        else:
            self.assertEqual(grid[dy][dx], '>', where)
            self.assertEqual(gen.theme.id, theme.id, f"{where}: fell back to {gen.theme.id}")
        for idx, rtype in gen.room_types.items():
            rx, ry, rw, rh = rooms[idx]
            inside = rx <= ux < rx + rw and ry <= uy < ry + rh
            if rtype in (RoomType.TENSION, RoomType.VAULT, RoomType.SHOP):
                self.assertFalse(inside, f"{where}: up stair in a {rtype.value} room")
        if theme.vault and not final:
            self.assertEqual(list(gen.room_types.values()).count(RoomType.VAULT), 1, where)

    def test_every_theme_every_depth(self) -> None:
        for theme in THEME_CONFIG.themes.values():
            for depth in range(1, FINAL_DEPTH + 1):
                for seed in self.SEEDS:
                    self._check(theme, depth, seed, final=depth == FINAL_DEPTH)

    def test_many_seeds_per_theme(self) -> None:
        for theme in THEME_CONFIG.themes.values():
            for seed in range(10, 40):
                self._check(theme, 9, seed, final=False)

    def test_caves_have_no_doors_and_chambers(self) -> None:
        caves = THEME_CONFIG.themes['caves']
        for seed in range(10):
            _gen, (grid, rooms, *_rest) = _generate(caves, 5, seed)
            self.assertFalse(any('+' in row for row in grid))
            self.assertGreaterEqual(len(rooms), 6)
            for rx, ry, rw, rh in rooms:
                self.assertTrue(all(
                    grid[y][x] != '#' for y in range(ry, ry + rh) for x in range(rx, rx + rw)
                ))

    def test_crypt_rooms_are_small(self) -> None:
        crypts = THEME_CONFIG.themes['crypts']
        for seed in range(10):
            _gen, (_grid, rooms, *_rest) = _generate(crypts, 9, seed)
            for _x, _y, rw, rh in rooms:
                self.assertLessEqual(rw, crypts.room_max_w)
                self.assertLessEqual(rh, crypts.room_max_h)

    def test_room_weight_zero_removes_the_type(self) -> None:
        for tid in ('caves', 'maze'):
            for seed in range(10):
                gen, _ = _generate(THEME_CONFIG.themes[tid], 6, seed)
                self.assertNotIn(RoomType.TENSION, gen.room_types.values())

    def test_vault_has_a_single_entry(self) -> None:
        vault = THEME_CONFIG.themes['vault']
        for seed in range(20):
            gen, (grid, rooms, *_rest) = _generate(vault, 8, seed)
            idx = next(i for i, t in gen.room_types.items() if t == RoomType.VAULT)
            rx, ry, rw, rh = rooms[idx]
            ring = [(x, ry - 1) for x in range(rx, rx + rw)] + [(x, ry + rh) for x in range(rx, rx + rw)]
            ring += [(rx - 1, y) for y in range(ry, ry + rh)] + [(rx + rw, y) for y in range(ry, ry + rh)]
            openings = [(x, y) for x, y in ring if grid[y][x] in WALKABLE]
            self.assertEqual(len(openings), 1, f"seed {seed}: {openings}")

    def test_unthemed_generation_is_the_default_theme(self) -> None:
        run_rng.seed(7)
        gen = MapGenerator(40, 100)
        gen.generate_level(Entity(0, 0, '@', 'P', 100, 0, 0), 1)
        self.assertEqual(gen.theme.id, THEME_CONFIG.default)

    def test_final_level_rejects_a_cave_theme(self) -> None:
        gen, _ = _generate(THEME_CONFIG.themes['caves'], FINAL_DEPTH, 1, final=True)
        self.assertEqual(gen.theme.id, THEME_CONFIG.default)
        self.assertIsNotNone(gen.boss_room_idx)


def _game(depth: int, theme_id: str, seed: int = 3) -> Game:
    game = simulate.make_game('Warrior', seed)
    game.in_town = False
    game.dungeon_level = depth
    with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes[theme_id]):
        game._generate_random_level()  # pyright: ignore[reportPrivateUsage]
    return game


class TestGameThemes(unittest.TestCase):
    def test_level_theme_set_on_generation(self) -> None:
        self.assertEqual(_game(9, 'crypts').level_theme, 'crypts')
        self.assertEqual(_game(FINAL_DEPTH, 'abyss').level_theme, 'abyss')

    def test_theme_biases_monster_archetypes(self) -> None:
        game = _game(9, 'halls')
        run_rng.seed(11)
        plain = Counter(game.get_monster_template().archetype for _ in range(600))
        game.level_theme = 'crypts'
        run_rng.seed(11)
        themed = Counter(game.get_monster_template().archetype for _ in range(600))
        self.assertGreater(themed['undead'], plain['undead'] * 2)

    def test_bias_keeps_the_cr_pool(self) -> None:
        game = _game(9, 'crypts')
        lo, hi = max(0.1, 8 * 0.5), 9 * 0.5 + 0.5
        for _ in range(200):
            self.assertTrue(lo <= game.get_monster_template().challenge_rating <= hi)

    def test_archetype_missing_from_pool_falls_back_to_uniform(self) -> None:
        game = _game(1, 'halls')
        only_absent = Theme('x', 'x', archetypes={a: 0.0 for a in ARCHETYPES})
        with patch('classes.game.get_theme', return_value=only_absent):
            names = {game.get_monster_template().name for _ in range(200)}
        self.assertGreater(len(names), 1)

    def test_arrival_message(self) -> None:
        game = simulate.make_game('Warrior', 2)
        game.enter_dungeon()
        with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes['crypts']):
            game.next_level()
        self.assertEqual(game.level_theme, 'crypts')
        self.assertIn(THEME_CONFIG.themes['crypts'].message, list(game.messages))

    def test_town_has_no_theme(self) -> None:
        game = _game(5, 'caves')
        game.return_to_town()
        self.assertEqual(game.level_theme, '')

    def test_cached_level_keeps_its_theme(self) -> None:
        game = simulate.make_game('Warrior', 2)
        with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes['caves']):
            game.enter_dungeon()
        caves_map = copy.deepcopy(game.map)
        with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes['maze']):
            game.next_level()
        self.assertEqual(game.level_theme, 'maze')
        self.assertEqual(game.level_cache[(game.dungeon_id, 1)].theme, 'caves')
        game.previous_level()
        self.assertEqual(game.level_theme, 'caves')
        self.assertEqual(game.map, caves_map)

    def test_caves_see_by_line_of_sight(self) -> None:
        game = _game(5, 'caves')
        radius = THEME_CONFIG.themes['caves'].sight_radius
        self.assertGreater(radius, 3)
        game.player.perception = 10
        game.update_fov()
        px, py = game.player.x, game.player.y
        far = [
            (x, y) for y, row in enumerate(game.visible) for x, seen in enumerate(row)
            if seen and max(abs(x - px), abs(y - py)) > 3
        ]
        self.assertTrue(far)
        self.assertTrue(all(max(abs(x - px), abs(y - py)) <= radius for x, y in far))

    def test_vault_is_stocked_guarded_and_locked(self) -> None:
        for seed in range(5):
            game = _game(8, 'vault', seed)
            idx = next(i for i, t in game.map_generator.room_types.items() if t == RoomType.VAULT)
            rx, ry, rw, rh = game.rooms[idx]

            def inside(x: Any, y: Any) -> bool:
                return rx <= x < rx + rw and ry <= y < ry + rh

            self.assertGreaterEqual(sum(inside(i.x, i.y) for i in game.items), 5)
            self.assertGreaterEqual(sum(inside(e.x, e.y) for e in game.enemies), 3)
            ring = {(x, ry - 1) for x in range(rx, rx + rw)} | {(x, ry + rh) for x in range(rx, rx + rw)}
            ring |= {(rx - 1, y) for y in range(ry, ry + rh)} | {(rx + rw, y) for y in range(ry, ry + rh)}
            self.assertTrue(ring & game.locked_doors, f"seed {seed}: vault not locked")

    def test_sparse_layouts_scale_the_ambient_budget(self) -> None:
        halls = [len(_game(6, 'halls', s).enemies) for s in range(4)]
        caves = [len(_game(6, 'caves', s).enemies) for s in range(4)]
        self.assertLess(sum(caves), sum(halls) * 1.6)

    def test_borg_finds_the_way_down(self) -> None:
        for theme_id in ('caves', 'maze', 'crypts'):
            game = simulate.make_game('Warrior', 5)
            with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes[theme_id]):
                game.enter_dungeon()
                game.enemies = []
                game.allow_enemy_spawning = False
                game.player.max_health = game.player.health = 10_000
                borg = Borg(game)
                stop = None
                for _ in range(4000):
                    if game.dungeon_level > 1 or game.game_over:
                        break
                    game.enemies = []
                    stop = borg.play_turn()
                    if stop is not None:
                        break
            self.assertEqual(game.dungeon_level, 2, f"{theme_id}: borg stopped ({stop})")


class TestDarkRooms(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game.create_minimal(10, 20, None)
        self.room = (2, 2, 10, 5)
        self.game.rooms = [self.room]
        self.game.map = [['#'] * 20 for _ in range(10)]
        self.game.explored = [[False] * 20 for _ in range(10)]
        for y in range(2, 7):
            self.game.map[y][2:12] = ['.'] * 10
        self.game.player.x, self.game.player.y = 2, 4
        self.game.player.perception = 10

    def test_dark_room_sight_uses_corridor_radius_and_remembers_previously_seen_floor(self) -> None:
        game = self.game
        game.update_fov()
        self.assertTrue(game.visible[4][11])
        game.dark_rooms.add(self.room)
        game.update_fov()
        self.assertTrue(game.visible[4][5])
        self.assertFalse(game.visible[4][6])
        self.assertTrue(game.explored[4][11])
        game.player.x = 7
        game.update_fov()
        self.assertTrue(game.visible[4][10])
        self.assertFalse(game.visible[4][11])

    def test_auto_explore_reveals_unseen_floor_inside_a_dark_room(self) -> None:
        game = self.game
        game.explored = [[tile == '#' for tile in row] for row in game.map]
        game.dark_rooms.add(self.room)
        game.update_fov()
        self.assertFalse(game.explored[4][11])
        game.auto_explore()
        self.assertTrue(all(game.explored[y][x] for y in range(2, 7) for x in range(2, 12)))

    def test_open_layout_ignores_dark_room_sight(self) -> None:
        game = self.game
        game.level_theme = 'caves'
        game.update_fov()
        visible = game.visible
        self.assertTrue(visible[4][7])
        game.dark_rooms.add(self.room)
        game.update_fov()
        self.assertEqual(game.visible, visible)

    def test_dark_room_chance_starts_at_the_configured_depth_and_caps(self) -> None:
        self.assertGreater(load_game_config().dark_rooms.chance_at(5), 0)
        rules = DarkRooms(from_depth=5, chance_per_depth=0.25)
        self.assertEqual([rules.chance_at(d) for d in (4, 5, 7, 10)], [0.0, 0.25, 0.75, 1.0])

    def test_only_generated_rooms_on_eligible_depths_are_selected(self) -> None:
        game = self.game
        game.game_config = replace(game.game_config, dark_rooms=DarkRooms(5, 1.0))
        for depth, theme, dark in ((4, '', False), (5, '', True), (5, 'caves', False)):
            with self.subTest(depth=depth, theme=theme):
                game.dungeon_level, game.level_theme = depth, theme
                game._choose_dark_rooms()  # pyright: ignore[reportPrivateUsage]
                self.assertEqual(game.dark_rooms, {self.room} if dark else set())


class TestThemeSaves(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='progue-themes-'))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def _saved_game(self) -> Game:
        game = simulate.make_game('Warrior', 2)
        with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes['caves']):
            game.enter_dungeon()
        with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes['crypts']):
            game.next_level()
        SaveManager(str(self.tmp)).save_game(game, 1)
        return game

    def test_round_trip(self) -> None:
        self._saved_game()
        loaded = Game.create_minimal(24, 80, None)
        SaveManager(str(self.tmp)).load_game(loaded, 1)
        self.assertEqual(loaded.level_theme, 'crypts')
        self.assertEqual(loaded.level_cache[(loaded.dungeon_id, 1)].theme, 'caves')
        loaded.previous_level()
        self.assertEqual(loaded.level_theme, 'caves')

    def test_old_save_gets_the_default_theme(self) -> None:
        self._saved_game()
        path = self.tmp / 'save_1.json'
        data = json.loads(path.read_text())
        data['version'] = '2.10'
        del data['game_state']['theme']
        for entry in data['level_cache']:
            del entry['theme']
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, None)
        SaveManager(str(self.tmp)).load_game(loaded, 1)
        self.assertEqual(loaded.level_theme, '')
        self.assertEqual(loaded.level_cache[(loaded.dungeon_id, 1)].theme, '')
        self.assertEqual(get_theme(loaded.level_theme).id, THEME_CONFIG.default)

    def test_migrate_themes(self) -> None:
        old: dict[str, Any] = {'version': '2.10', 'game_state': {}, 'level_cache': [{'depth': 1}]}
        migrate_themes(old)
        self.assertEqual(old['game_state']['theme'], '')
        self.assertEqual(old['level_cache'][0]['theme'], '')
        current: dict[str, Any] = {
            'version': THEMES_SAVE_VERSION, 'game_state': {'theme': 'abyss'}, 'level_cache': [],
        }
        migrate_themes(current)
        self.assertEqual(current['game_state']['theme'], 'abyss')

    def test_dark_rooms_survive_save_and_revisit(self) -> None:
        game = simulate.make_game('Warrior', 2)
        game.game_config = replace(game.game_config, dark_rooms=DarkRooms(1, 1.0))
        with patch('classes.game.choose_theme', return_value=THEME_CONFIG.themes['crypts']):
            game.enter_dungeon()
            first = game.dark_rooms.copy()
            game.next_level()
        second = game.dark_rooms.copy()
        self.assertTrue(first and second)
        manager = SaveManager(str(self.tmp))
        manager.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, None)
        manager.load_game(loaded, 1)
        self.assertEqual(loaded.dark_rooms, second)
        loaded.previous_level()
        self.assertEqual(loaded.dark_rooms, first)

    def test_migrate_dark_rooms(self) -> None:
        old: dict[str, Any] = {'version': '2.15', 'game_state': {}, 'level_cache': [{'depth': 1}]}
        migrate_dark_rooms(old)
        self.assertEqual(old['game_state']['dark_rooms'], [])
        self.assertEqual(old['level_cache'][0]['dark_rooms'], [])
        current: dict[str, Any] = {
            'version': DARK_ROOMS_SAVE_VERSION, 'game_state': {'dark_rooms': [[1, 1, 5, 3]]},
        }
        migrate_dark_rooms(current)
        self.assertEqual(current['game_state']['dark_rooms'], [[1, 1, 5, 3]])


if __name__ == '__main__':
    unittest.main()

"""Persistent levels: LevelState helpers, the Game level cache and its save format."""
from __future__ import annotations

import json
from dataclasses import replace
from classes import quests, rng as run_rng
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from classes.entity import Entity
from classes.game import Game
from classes.game_config import Respawn
from classes.item import Equipment, Item
from classes.item_loader import all_equipment, all_materials, forge_equipment
from classes.level_state import (
    MAX_RETURN_SPAWNS,
    RETURN_HEAL_TURNS_PER_HP,
    return_spawn_rolls,
    settle_enemies,
)
from classes.options import save_options
from classes.save_manager import SAVE_VERSION, SaveManager, migrate_level_cache

Snapshot = tuple[Any, ...]


def _snapshot(game: Game) -> Snapshot:
    """Everything a returning player should find unchanged on a level (explored only grows:
    arriving on the other stair reveals what is around it)."""
    return (
        [row[:] for row in game.map],
        list(game.rooms),
        sorted((i.name, i.x, i.y) for i in game.items),
        sorted((e.name, e.x, e.y, e.health, e.ai_state.state) for e in game.enemies),
        (game.stairs_x, game.stairs_y, game.stairs_up_x, game.stairs_up_y),
    )


def _enemy(name: str = "Goblin", health: float = 10, max_health: int = 20) -> Entity:
    enemy = Entity(1, 1, 'g', name, max_health, 0, 0)
    enemy.health = health
    return enemy


def _hidden_cursed_sword() -> Equipment:
    """A -2 cursed weapon whose enchantment and curse the player has not learned yet."""
    template = next(e for e in all_equipment if e.slot == 'weapon')
    item = forge_equipment(template, all_materials[5], enchant=False)
    item.enchantment = -2
    item.cursed = True
    item.enchant_known = False
    item.curse_known = False
    return item


def _ident_fields(item: Item) -> tuple[Any, ...]:
    assert isinstance(item, Equipment)
    return (item.name, item.x, item.y, item.enchantment, item.cursed, item.enchant_known, item.curse_known)


def _dungeon_game(mock_stdscr: MagicMock, depth: int = 1) -> Game:
    run_rng.seed(1234)
    game = Game.create_minimal(24, 80, mock_stdscr)
    game.in_town = False
    game.dungeon_level = depth
    game._generate_random_level()  # type: ignore[reportPrivateUsage]
    return game


class TestReturnSpawnRolls:
    def test_no_rolls_for_short_absence(self) -> None:
        assert return_spawn_rolls(0, 5) == 0
        assert return_spawn_rolls(4, 5) == 0

    def test_one_roll_per_interval(self) -> None:
        assert return_spawn_rolls(10, 5) == 2

    def test_capped(self) -> None:
        assert return_spawn_rolls(500, 5) == MAX_RETURN_SPAWNS


class TestSettleEnemies:
    def test_heals_by_elapsed_turns(self) -> None:
        enemy = _enemy(health=5, max_health=20)
        settle_enemies([enemy], 3 * RETURN_HEAL_TURNS_PER_HP)
        assert enemy.health == 8

    def test_heal_capped_at_max(self) -> None:
        enemy = _enemy(health=5, max_health=20)
        settle_enemies([enemy], 1000)
        assert enemy.health == 20

    def test_regenerating_monster_fully_healed(self) -> None:
        enemy = _enemy(health=1, max_health=50)
        enemy.abilities.flags = {'regenerates'}
        settle_enemies([enemy], 1)
        assert enemy.health == 50

    def test_alert_and_fleeing_go_idle_sleepers_stay_asleep(self) -> None:
        alert, fleeing, asleep = _enemy(), _enemy(), _enemy()
        alert.ai_state.state = 'alert'
        fleeing.ai_state.state = 'fleeing'
        fleeing.ai_state.flee_turns = 4
        asleep.ai_state.state = 'asleep'
        settle_enemies([alert, fleeing, asleep], 50)
        assert alert.ai_state.state == 'idle'
        assert fleeing.ai_state.state == 'idle'
        assert fleeing.ai_state.flee_turns == 0
        assert asleep.ai_state.state == 'asleep'

    def test_poison_runs_out_without_killing(self) -> None:
        enemy = _enemy(health=5, max_health=20)
        enemy.status_comp.poisoned = True
        enemy.status_comp.poison_turns = 10
        enemy.status_comp.poison_damage = 3
        settle_enemies([enemy], 10)
        assert enemy.status_comp.poisoned is False
        assert enemy.health == 1 + 10 // RETURN_HEAL_TURNS_PER_HP

    def test_no_elapsed_time_changes_nothing(self) -> None:
        enemy = _enemy(health=5)
        enemy.ai_state.state = 'alert'
        settle_enemies([enemy], 0)
        assert enemy.health == 5
        assert enemy.ai_state.state == 'alert'


class TestStairsReturnToCachedLevel:
    def test_descend_then_ascend_restores_level(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.explored[1][1] = True
        explored_before = [row[:] for row in game.explored]
        before = _snapshot(game)
        game.next_level()
        assert game.dungeon_level == 2
        assert (game.dungeon_id, 1) in game.level_cache
        game.previous_level()
        assert game.dungeon_level == 1
        assert _snapshot(game) == before
        assert all(
            game.explored[y][x]
            for y, row in enumerate(explored_before) for x, cell in enumerate(row) if cell
        )
        assert (game.dungeon_id, 1) not in game.level_cache and (game.dungeon_id, 2) in game.level_cache

    def test_ascend_places_player_on_down_stair(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.next_level()
        game.previous_level()
        assert (game.player.x, game.player.y) == (game.stairs_x, game.stairs_y)

    def test_descend_again_restores_lower_level_on_up_stair(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.next_level()
        lower = _snapshot(game)
        game.previous_level()
        game.next_level()
        assert _snapshot(game) == lower
        assert (game.player.x, game.player.y) == (game.stairs_up_x, game.stairs_up_y)

    def test_cached_equipment_keeps_unknown_enchantment_and_curse(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        sword = _hidden_cursed_sword()
        sword.x, sword.y = game.player.x, game.player.y
        game.items.append(sword)
        expected = _ident_fields(sword)
        game.next_level()
        game.previous_level()
        assert sword in game.items
        assert _ident_fields(sword) == expected

    def test_identification_table_is_per_run_not_per_level(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        table = game.identification
        potion = next(i for i in game.player.inventory if not isinstance(i, Equipment))
        game.identification.identify(potion)
        known = set(table.known)
        appearances = dict(table.appearances)
        game.next_level()
        game.next_level()
        game.previous_level()
        assert game.identification is table
        assert table.known == known
        assert table.appearances == appearances

    def test_items_dropped_on_a_level_stay_there(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        dropped = Item("Marker Stone", None)
        dropped.x, dropped.y = game.player.x, game.player.y
        game.items.append(dropped)
        game.next_level()
        assert dropped not in game.items
        game.previous_level()
        assert dropped in game.items

    def test_ascend_to_unvisited_level_generates_it_on_down_stair(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr, depth=4)
        game.previous_level()
        assert game.dungeon_level == 3
        assert (game.player.x, game.player.y) == (game.stairs_x, game.stairs_y)
        assert (game.dungeon_id, 4) in game.level_cache

    def test_town_round_trip_keeps_level_one(self, mock_stdscr: MagicMock) -> None:
        run_rng.seed(99)
        game = Game.create_minimal(24, 80, mock_stdscr)
        game.in_town = True
        game.dungeon_level = 0
        game.generate_level()
        game.enter_dungeon()
        before = _snapshot(game)
        game.return_to_town()
        assert game.in_town and (game.dungeon_id, 1) in game.level_cache
        game.enter_dungeon()
        assert _snapshot(game) == before
        assert (game.player.x, game.player.y) == (game.stairs_up_x, game.stairs_up_y)

    def test_elapsed_turns_heal_monsters_and_may_spawn(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.game_config = replace(game.game_config, respawn=Respawn(interval=2, chance=1))
        game.enemies.append(_enemy(health=1, max_health=30))
        wounded = game.enemies[-1]
        count = len(game.enemies)
        game.next_level()
        game.turn_count += 300
        game.previous_level()
        assert wounded.health == 30
        assert len(game.enemies) == count + MAX_RETURN_SPAWNS

    def test_return_spawns_keep_clear_of_arrival(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        old = set(map(id, game.enemies))
        game.next_level()
        game.turn_count += 10 * game.game_config.respawn.interval
        with patch('classes.game.random.random', return_value=0.0):
            game.previous_level()
        new = [e for e in game.enemies if id(e) not in old]
        assert new
        assert not any(game._in_arrival_zone(e.x, e.y) for e in new)  # type: ignore[reportPrivateUsage]
        assert all(not game.has_line_of_sight(game.player.x, game.player.y, e.x, e.y) for e in new)

    def test_return_uses_configured_rate(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.game_config = replace(game.game_config, respawn=Respawn(interval=4, chance=1))
        game.next_level()
        game.turn_count += 8
        with patch.object(Game, '_spawn_away_from_player') as spawn:
            game.previous_level()
        assert spawn.call_count == 2

    def test_return_with_zero_chance_still_settles_enemies(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.game_config = replace(game.game_config, respawn=Respawn(interval=1, chance=0))
        wounded = _enemy(health=5)
        game.enemies.append(wounded)
        game.next_level()
        game.turn_count += 10
        with patch('classes.game.random.random') as roll, patch.object(Game, '_spawn_away_from_player') as spawn:
            game.previous_level()
        roll.assert_not_called()
        spawn.assert_not_called()
        assert wounded.health == 6

    def test_debug_descend_caches_current_level_at_its_depth(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        level_one = _snapshot(game)
        game.debug_descend_to_final_depth()
        assert game.dungeon_level == game.final_depth
        assert set(game.level_cache) == {(game.dungeon_id, 1)}
        assert game.level_cache[(game.dungeon_id, 1)].map == level_one[0]

    def test_unique_alive_on_cached_level_is_not_spawned_again(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.enemies.append(_enemy(name="Unique Marker"))
        game.next_level()
        assert "Unique Marker" in game._cached_enemy_names()  # type: ignore[reportPrivateUsage]


class TestRegeneratingLevels:
    def test_stairs_regenerate_layout_monsters_loot_and_exploration(self, mock_stdscr: MagicMock) -> None:
        game = Game(24, 80, mock_stdscr, seed=21)
        game.options.regenerate_levels = True
        game.enter_dungeon()
        original_map, _, original_items, original_enemies, _ = _snapshot(game)
        for row in game.explored:
            row[:] = [True] * len(row)
        dropped = Item('Dropped marker', None)
        game.place_on_floor(dropped, game.player.x, game.player.y)

        assert game.stairs_x is not None and game.stairs_y is not None
        game.player.x, game.player.y = game.stairs_x, game.stairs_y
        game.use_stairs('down')
        assert game.dungeon_level == 2
        lower_map = game.map
        assert (game.player.x, game.player.y) == (game.stairs_up_x, game.stairs_up_y)
        game.use_stairs('up')

        assert game.dungeon_level == 1
        assert (game.player.x, game.player.y) == (game.stairs_x, game.stairs_y)
        returned_map, _, returned_items, returned_enemies, _ = _snapshot(game)
        assert returned_map != original_map
        assert returned_items and returned_items != original_items
        assert returned_enemies and returned_enemies != original_enemies
        assert game.explored == game.visible
        assert dropped not in game.items
        game.use_stairs('down')
        assert game.dungeon_level == 2 and game.map != lower_map
        assert (game.player.x, game.player.y) == (game.stairs_up_x, game.stairs_up_y)
        assert not game.level_cache

    def test_overworld_reentry_regenerates_dungeon(self, mock_stdscr: MagicMock) -> None:
        game = Game(24, 80, mock_stdscr, seed=21)
        game.options.regenerate_levels = True
        site = game.world.locations[game.world.primary_dungeon]
        game.player.x, game.player.y = site.position
        game.use_stairs('down')
        original_map = game.map
        game.use_stairs('up')
        assert game.in_overworld
        game.use_stairs('down')
        assert game.dungeon_level == 1 and game.map != original_map
        assert not game.level_cache

    def test_saved_floor_resumes_and_cached_floor_regenerates(self, mock_stdscr: MagicMock) -> None:
        game = Game(24, 80, mock_stdscr, seed=21)
        game.enter_dungeon()
        upper_map = game.map
        game.next_level()
        assert game.save_manager.save_game(game, 1)
        assert (game.dungeon_id, 1) in game.level_cache
        game.options.regenerate_levels = True
        assert save_options(game.options)

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        assert loaded.save_manager.load_game(loaded, 1)
        assert loaded.options.regenerate_levels
        assert _snapshot(loaded) == _snapshot(game)
        loaded.previous_level()
        new_upper = _snapshot(loaded)
        assert loaded.map != upper_map
        assert not loaded.level_cache

        assert game.save_manager.load_game(game, 1)
        game.previous_level()
        assert _snapshot(game) == new_upper
        game.options.regenerate_levels = False
        game.next_level()
        game.previous_level()
        assert _snapshot(game) == new_upper

    def test_discarded_fetch_item_is_replaced_but_carried_item_is_kept(self, mock_stdscr: MagicMock) -> None:
        game = Game(24, 80, mock_stdscr, seed=21)
        quest = quests.Quest('fetch', "Pell's Lost Toolkit", 1, 50)
        game.town.quests.active = [quest]
        game.enter_dungeon()
        original = next(item for item in game.items if item.name == quest.target)
        game.next_level()
        game.options.regenerate_levels = True

        game.previous_level()
        replacement = next(item for item in game.items if item.name == quest.target)
        assert replacement is not original and quest.placed
        game.next_level()
        assert not quest.placed
        game.previous_level()
        token = next(item for item in game.items if item.name == quest.target)
        game.items.remove(token)
        game.player.add_item(token)
        game.next_level()
        game.previous_level()
        assert quests.is_complete(game, quest) and quest.placed
        assert all(item.name != quest.target for item in game.items)


class TestLevelCacheSave:
    def _game_with_cache(self, mock_stdscr: MagicMock, tmp_path: Path) -> Game:
        game = _dungeon_game(mock_stdscr)
        game.save_manager = SaveManager(save_dir=str(tmp_path))
        game.explored[2][3] = True
        game.next_level()
        game.explored[4][5] = True
        game.turn_count += 7
        game.next_level()
        return game

    def test_round_trips_multiple_cached_levels(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = self._game_with_cache(mock_stdscr, tmp_path)
        assert set(game.level_cache) == {(game.dungeon_id, 1), (game.dungeon_id, 2)}
        expected = {
            depth: (
                state.map, state.rooms, state.explored,
                sorted((i.name, i.x, i.y) for i in state.items),
                sorted((e.name, e.x, e.y, e.health) for e in state.enemies),
                (state.stairs_x, state.stairs_y, state.stairs_up_x, state.stairs_up_y),
                state.left_turn,
            )
            for depth, state in game.level_cache.items()
        }
        game.save_manager.save_game(game, 1)

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        got = {
            depth: (
                state.map, state.rooms, state.explored,
                sorted((i.name, i.x, i.y) for i in state.items),
                sorted((e.name, e.x, e.y, e.health) for e in state.enemies),
                (state.stairs_x, state.stairs_y, state.stairs_up_x, state.stairs_up_y),
                state.left_turn,
            )
            for depth, state in loaded.level_cache.items()
        }
        assert got == expected
        assert loaded.level_cache[(loaded.dungeon_id, 2)].left_turn == 7

    def test_loaded_cache_is_used_by_stairs(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = self._game_with_cache(mock_stdscr, tmp_path)
        level_two_map = [row[:] for row in game.level_cache[(game.dungeon_id, 2)].map]
        game.save_manager.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        loaded.previous_level()
        assert loaded.dungeon_level == 2
        assert loaded.map == level_two_map

    def test_save_writes_current_version(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = self._game_with_cache(mock_stdscr, tmp_path)
        game.save_manager.save_game(game, 1)
        data = json.loads((tmp_path / "save_1.json").read_text())
        assert data['version'] == SAVE_VERSION
        assert [entry['depth'] for entry in data['level_cache']] == [1, 2]
        assert isinstance(data['level_cache'][0]['map'], str)

    def _rewrite_save(self, tmp_path: Path, version: str, drop: tuple[str, ...]) -> None:
        path = tmp_path / "save_1.json"
        data = json.loads(path.read_text())
        data['version'] = version
        for key in drop:
            del data[key]
        path.write_text(json.dumps(data))

    def test_pre_identification_save_gets_both_migrations(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = self._game_with_cache(mock_stdscr, tmp_path)
        game.save_manager.save_game(game, 1)
        self._rewrite_save(tmp_path, '2.0', ('level_cache', 'identification'))

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        assert loaded.level_cache == {}
        assert loaded.player.identification is not None
        assert loaded.map == game.map
        assert loaded.dungeon_level == 3

    def test_identification_save_gets_level_cache_migration_only(
        self, mock_stdscr: MagicMock, tmp_path: Path
    ) -> None:
        game = self._game_with_cache(mock_stdscr, tmp_path)
        saved_table = game.identification.to_dict()
        game.save_manager.save_game(game, 1)
        self._rewrite_save(tmp_path, '2.2', ('level_cache',))

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        assert loaded.level_cache == {}
        assert loaded.identification.to_dict() == saved_table

    def test_cached_floor_items_keep_identification_state(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = _dungeon_game(mock_stdscr)
        sword = _hidden_cursed_sword()
        sword.x, sword.y = game.player.x, game.player.y
        game.items.append(sword)
        expected = _ident_fields(sword)
        game.next_level()
        game.next_level()
        game.save_manager = SaveManager(save_dir=str(tmp_path))
        game.save_manager.save_game(game, 1)

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        cached = loaded.level_cache[(loaded.dungeon_id, 1)]
        assert expected in [_ident_fields(i) for i in cached.items if isinstance(i, Equipment)]
        loaded.previous_level()
        loaded.previous_level()
        assert expected in [_ident_fields(i) for i in loaded.items if isinstance(i, Equipment)]


class TestMigrateLevelCache:
    def test_old_version_gets_empty_cache(self) -> None:
        data: dict[str, Any] = {'version': '2.0', 'level_cache': [{'depth': 1}]}
        migrate_level_cache(data)
        assert data['level_cache'] == []

    def test_missing_version_gets_empty_cache(self) -> None:
        data: dict[str, Any] = {}
        migrate_level_cache(data)
        assert data['level_cache'] == []

    def test_current_version_keeps_cache(self) -> None:
        data: dict[str, Any] = {'version': '2.3', 'level_cache': [{'depth': 1}]}
        migrate_level_cache(data)
        assert data['level_cache'] == [{'depth': 1}]

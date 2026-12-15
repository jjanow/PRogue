"""Tests for the win condition: final depth, boss arena, unique boss, quest artifact, victory."""
from __future__ import annotations

import pytest

from classes import rng as run_rng
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from classes.combat_system import CombatSystem
from classes.entity import Entity
from classes.game import Game
from classes.item import Item
from classes.item_loader import (
    all_artifacts,
    all_equipment,
    all_items,
    all_misc,
    create_artifact,
    is_artifact,
    load_artifacts,
    quest_artifact_names,
)
from classes.map_generator import MapGenerator, RoomType
from classes.monster_loader import (
    all_monsters,
    find_final_boss,
    load_monsters,
    spawnable_monsters,
)
from classes.map_view import ARTIFACT_ICON, item_appearance
from classes.save_manager import SaveManager


def _quest_artifact() -> Item:
    name = next(iter(quest_artifact_names))
    item = create_artifact(name)
    assert item is not None
    return item


@pytest.fixture(autouse=True)
def _seals_broken(request: pytest.FixtureRequest) -> None:
    """These tests reach the main dungeon's last level: claim every side dungeon's shard first."""
    if 'minimal_game' in request.fixturenames:
        game: Game = request.getfixturevalue('minimal_game')
        game.cleared_dungeons = {site.id for site in game.side_dungeons()}


def _boss(game: Game) -> Entity | None:
    boss = find_final_boss(all_monsters)
    assert boss is not None
    return next((e for e in game.enemies if e.name == boss.name), None)


# ---------------------------------------------------------------------------
# Data and loaders
# ---------------------------------------------------------------------------

class TestArtifactData:
    def test_quest_artifact_defined(self) -> None:
        assert quest_artifact_names
        assert all(any(a.name == n for a in all_artifacts) for n in quest_artifact_names)

    def test_artifacts_excluded_from_item_pools(self) -> None:
        names = {a.name for a in all_artifacts}
        for pool in (all_items, all_equipment, all_misc):
            assert not names & {i.name for i in pool}

    def test_create_random_item_never_artifact(self, minimal_game: Game) -> None:
        run_rng.seed(1)
        for _ in range(500):
            assert not is_artifact(minimal_game.create_random_item())

    def test_combat_random_drop_never_artifact(self) -> None:
        run_rng.seed(2)
        cs = CombatSystem()
        for _ in range(500):
            assert not is_artifact(cs.create_random_item())

    def test_create_artifact_unknown_returns_none(self) -> None:
        assert create_artifact("No Such Relic") is None

    def test_create_artifact_returns_fresh_copy(self) -> None:
        a, b = _quest_artifact(), _quest_artifact()
        assert a is not b and a.name == b.name and a.effect is None

    def test_load_artifacts_missing_file(self, tmp_path: Path) -> None:
        assert load_artifacts(str(tmp_path / "none.json")) == ([], set())


class TestUniqueMonsters:
    def test_final_boss_is_unique_with_guaranteed_artifact(self) -> None:
        boss = find_final_boss(all_monsters)
        assert boss is not None
        assert boss.unique
        assert set(boss.guaranteed_loot) & quest_artifact_names
        assert boss.char != 'E'

    def test_spawnable_excludes_uniques(self) -> None:
        pool = spawnable_monsters(all_monsters)
        assert pool and not any(m.unique for m in pool)
        assert len(pool) < len(all_monsters)

    def test_load_monsters_defaults_for_regular_monsters(self) -> None:
        regular = [m for m in load_monsters() if not m.unique]
        assert regular
        for m in regular:
            assert not m.final_boss
            assert m.stat_overrides == {}
            assert m.guaranteed_loot == []

    def test_find_final_boss_none_when_absent(self) -> None:
        assert find_final_boss(spawnable_monsters(all_monsters)) is None

    def test_random_spawn_never_picks_unique(self, minimal_game: Game) -> None:
        run_rng.seed(3)
        # Shallow depths use the CR window; deep depths hit the fallback branch.
        for depth in (1, 5, 14, 20, 40):
            minimal_game.dungeon_level = depth
            for _ in range(200):
                assert not minimal_game.get_monster_template().unique


# ---------------------------------------------------------------------------
# Map generator boss arena
# ---------------------------------------------------------------------------

class TestBossArenaGeneration:
    def test_final_level_has_arena_and_no_down_stairs(self) -> None:
        for seed in range(10):
            run_rng.seed(seed)
            gen = MapGenerator(24, 80)
            player = Entity(0, 0, '@', 'P', 10, 0, 0)
            m, rooms, *_ = gen.generate_level(player, dungeon_level=20, final_level=True)
            assert not any('>' in row for row in m)
            arenas = [i for i, t in gen.room_types.items() if t == RoomType.BOSS_ARENA]
            assert arenas == [gen.boss_room_idx]
            assert gen.boss_room_idx is not None and gen.boss_room_idx not in gen.special_features
            assert 0 <= gen.boss_room_idx < len(rooms)

    def test_normal_level_has_no_arena(self) -> None:
        run_rng.seed(0)
        gen = MapGenerator(24, 80)
        player = Entity(0, 0, '@', 'P', 10, 0, 0)
        m, *_ = gen.generate_level(player, dungeon_level=5)
        assert any('>' in row for row in m)
        assert RoomType.BOSS_ARENA not in gen.room_types.values()
        assert gen.boss_room_idx is None

    def test_fallback_level_final(self) -> None:
        gen = MapGenerator(24, 80)
        player = Entity(0, 0, '@', 'P', 10, 0, 0)
        m, rooms, *_ = gen._fallback_level(player, final_level=True)  # pyright: ignore[reportPrivateUsage]
        assert not any('>' in row for row in m)
        assert gen.room_types[len(rooms) - 1] == RoomType.BOSS_ARENA


# ---------------------------------------------------------------------------
# Final depth in the game
# ---------------------------------------------------------------------------

class TestFinalDepth:
    def test_default_final_depth(self, minimal_game: Game) -> None:
        assert minimal_game.final_depth == 20

    def test_is_final_depth(self, minimal_game: Game) -> None:
        minimal_game.final_depth = 3
        minimal_game.dungeon_level = 2
        assert not minimal_game.is_final_depth()
        minimal_game.dungeon_level = 3
        assert minimal_game.is_final_depth()
        minimal_game.in_town = True
        assert not minimal_game.is_final_depth()

    def test_stairs_down_blocked_on_final_depth(self, minimal_game: Game) -> None:
        minimal_game.final_depth = 1
        minimal_game.player.x, minimal_game.player.y = minimal_game.stairs_x, minimal_game.stairs_y  # type: ignore[assignment]
        minimal_game.use_stairs('down')
        assert minimal_game.dungeon_level == 1
        assert "deepest level" in minimal_game.messages[-1]

    def test_next_level_blocked_on_final_depth(self, minimal_game: Game) -> None:
        minimal_game.final_depth = 1
        minimal_game.next_level()
        assert minimal_game.dungeon_level == 1
        assert "no deeper" in minimal_game.messages[-1]

    def test_walk_to_stairs_down_without_stairs_reports(self, minimal_game: Game) -> None:
        minimal_game.stairs_x = minimal_game.stairs_y = None
        minimal_game.walk_to_stairs('down')
        assert "no stairs leading down" in minimal_game.messages[-1]

    def test_descending_to_final_depth_spawns_boss(self, minimal_game: Game) -> None:
        for seed in range(5):
            run_rng.seed(seed)
            minimal_game.final_depth = 3
            minimal_game.dungeon_level = 2
            minimal_game.next_level()
            assert minimal_game.dungeon_level == 3
            assert minimal_game.stairs_x is None and minimal_game.stairs_y is None
            assert not any('>' in row for row in minimal_game.map)
            boss = _boss(minimal_game)
            assert boss is not None
            idx = minimal_game.map_generator.boss_room_idx
            assert idx is not None
            rx, ry, rw, rh = minimal_game.rooms[idx]
            assert rx <= boss.x < rx + rw and ry <= boss.y < ry + rh
            assert not minimal_game.has_line_of_sight(minimal_game.player.x, minimal_game.player.y, boss.x, boss.y)
            assert set(boss.guaranteed_loot) & quest_artifact_names
            assert boss.ai_state.state != "asleep"

    def test_boss_uses_stat_overrides(self, minimal_game: Game) -> None:
        run_rng.seed(0)
        minimal_game.final_depth = 2
        minimal_game.dungeon_level = 1
        minimal_game.next_level()
        boss = _boss(minimal_game)
        template = find_final_boss(all_monsters)
        assert boss is not None and template is not None
        assert boss.char == template.char
        for key, value in template.stat_overrides.items():
            assert getattr(boss, key) == value

    def test_no_boss_on_normal_level(self, minimal_game: Game) -> None:
        run_rng.seed(0)
        minimal_game.final_depth = 20
        minimal_game.next_level()
        assert _boss(minimal_game) is None
        assert minimal_game.stairs_x is not None

    def test_boss_not_respawned_when_carrying_artifact(self, minimal_game: Game) -> None:
        run_rng.seed(0)
        minimal_game.player.add_item(_quest_artifact())
        minimal_game.final_depth = 2
        minimal_game.dungeon_level = 1
        minimal_game.next_level()
        assert _boss(minimal_game) is None

    def test_boss_falls_back_when_arena_full(self, minimal_game: Game) -> None:
        run_rng.seed(0)
        minimal_game.enemies.clear()
        minimal_game.map[4][8] = '#'
        with patch.object(minimal_game, '_get_room_floor', return_value=[]):
            minimal_game._spawn_boss((2, 2, 10, 5))  # pyright: ignore[reportPrivateUsage]
        assert _boss(minimal_game) is not None

    def test_debug_descend_to_final_depth(self, minimal_game: Game) -> None:
        run_rng.seed(0)
        minimal_game.final_depth = 4
        minimal_game.debug_descend_to_final_depth()
        assert minimal_game.dungeon_level == 4
        assert _boss(minimal_game) is not None


# ---------------------------------------------------------------------------
# Boss loot
# ---------------------------------------------------------------------------

class TestBossDrop:
    def test_player_attack_enemy_drops_guaranteed_loot(self) -> None:
        name = next(iter(quest_artifact_names))
        enemy = Entity(4, 7, 'K', 'Boss', 10, 0, 0)
        enemy.guaranteed_loot = [name]
        player = Entity(0, 0, '@', 'P', 10, 0, 0)
        with patch('classes.combat_system.random.random', return_value=0.99):
            drops = CombatSystem().player_attack_enemy(player, enemy, [])
        assert [d.name for d in drops] == [name]
        assert (drops[0].x, drops[0].y) == (4, 7)

    def test_killing_boss_puts_artifact_on_floor(self, minimal_game: Game) -> None:
        run_rng.seed(0)
        minimal_game.final_depth = 2
        minimal_game.dungeon_level = 1
        minimal_game.next_level()
        boss = _boss(minimal_game)
        assert boss is not None
        minimal_game.items.clear()
        with patch.object(minimal_game.combat_system, 'combat', return_value=True), \
                patch.object(minimal_game, 'process_turn'):
            minimal_game.combat(minimal_game.player, boss)
        assert boss not in minimal_game.enemies
        assert any(i.name in quest_artifact_names and (i.x, i.y) == (boss.x, boss.y)
                   for i in minimal_game.items)

    def test_picking_up_the_gold_crown_keeps_it(self, minimal_game: Game) -> None:
        """The crown is made of gold but is no pile of coins: it goes into the pack."""
        crown = _quest_artifact()
        assert crown.material_type == 'gold'
        money = minimal_game.player.money
        minimal_game.place_on_floor(crown, minimal_game.player.x, minimal_game.player.y)
        minimal_game.pickup_item()
        assert minimal_game.player_has_quest_artifact()
        assert minimal_game.player.money == money


# ---------------------------------------------------------------------------
# Victory
# ---------------------------------------------------------------------------

class TestVictory:
    def test_contract_fields_default(self, minimal_game: Game) -> None:
        assert minimal_game.victory is False
        assert minimal_game.killed_by == ""

    def test_entering_town_with_artifact_wins(self, minimal_game: Game) -> None:
        minimal_game.player.add_item(_quest_artifact())
        with patch.object(minimal_game, 'end_run') as end_run:
            minimal_game.return_to_town()
        end_run.assert_called_once_with(victory=True)

    def test_side_town_keeps_artifact_for_millhaven(self, minimal_game: Game) -> None:
        minimal_game.player.add_item(_quest_artifact())
        with patch.object(minimal_game, 'end_run') as end_run:
            minimal_game.return_to_town('eldercross')
            end_run.assert_not_called()
            assert minimal_game.player_has_quest_artifact()
            minimal_game.return_to_town()
        end_run.assert_called_once_with(victory=True)

    def test_victory_sets_flags(self, minimal_game: Game) -> None:
        minimal_game.player.add_item(_quest_artifact())
        minimal_game.return_to_town()
        assert minimal_game.victory is True
        assert minimal_game.game_over is True

    def test_entering_town_without_artifact_does_not_win(self, minimal_game: Game) -> None:
        with patch.object(minimal_game, 'end_run') as end_run:
            minimal_game.return_to_town()
        end_run.assert_not_called()
        assert minimal_game.victory is False
        assert minimal_game.in_town

    def test_climbing_out_and_returning_to_millhaven_with_artifact_wins(self, minimal_game: Game) -> None:
        minimal_game.world = replace(minimal_game.world, encounter_chances={})
        minimal_game.player.add_item(_quest_artifact())
        minimal_game.player.x, minimal_game.player.y = minimal_game.stairs_up_x, minimal_game.stairs_up_y  # type: ignore[assignment]
        minimal_game.use_stairs('up')
        assert minimal_game.in_overworld
        assert not minimal_game.victory
        minimal_game.walk_to(*minimal_game.world.town.position)
        assert minimal_game.victory is True

    def test_player_has_quest_artifact(self, minimal_game: Game) -> None:
        assert not minimal_game.player_has_quest_artifact()
        minimal_game.player.add_item(_quest_artifact())
        assert minimal_game.player_has_quest_artifact()

    def test_using_artifact_does_not_consume_it(self, minimal_game: Game) -> None:
        art = _quest_artifact()
        minimal_game.player.add_item(art)
        minimal_game.use_item(art)
        assert minimal_game.player_has_quest_artifact()

    def test_artifact_has_distinct_icon(self) -> None:
        assert item_appearance(_quest_artifact()).glyph == ARTIFACT_ICON
        assert ARTIFACT_ICON != '!'


# ---------------------------------------------------------------------------
# Save / load
# ---------------------------------------------------------------------------

class TestVictorySaveLoad:
    def test_boss_and_artifact_round_trip(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        run_rng.seed(0)
        game = Game.create_minimal(24, 80, mock_stdscr)
        game.final_depth = 2
        game.dungeon_level = 1
        game.next_level()
        game.player.add_item(_quest_artifact())
        boss = _boss(game)
        # Boss spawn is suppressed while carrying the artifact; add one manually
        if boss is None:
            template = find_final_boss(all_monsters)
            assert template is not None
            boss = game._make_unique(template, 1, 1)  # pyright: ignore[reportPrivateUsage]
            game.enemies.append(boss)
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(game, 1)

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        sm.load_game(loaded, 1)
        assert loaded.player_has_quest_artifact()
        assert loaded.stairs_x is None
        loaded_boss = next(e for e in loaded.enemies if e.name == boss.name)
        assert loaded_boss.guaranteed_loot == boss.guaranteed_loot
        assert loaded_boss.char == boss.char
        assert loaded_boss.max_health == boss.max_health

    def test_old_enemy_data_defaults_guaranteed_loot(self, tmp_path: Path) -> None:
        sm = SaveManager(save_dir=str(tmp_path))
        enemy = Entity(1, 1, 'E', 'Rat', 5, 0, 0)
        data: list[dict[str, Any]] = sm._serialize_enemies([enemy])  # pyright: ignore[reportPrivateUsage]
        del data[0]['guaranteed_loot']
        loaded = sm._deserialize_enemies(data)  # pyright: ignore[reportPrivateUsage]
        assert loaded[0].guaranteed_loot == []

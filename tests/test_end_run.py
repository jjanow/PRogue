"""Tests for Game.end_run, permadeath and killed_by tracking."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from classes import morgue
from classes.entity import Entity
from classes.game import Game
from classes.save_manager import SaveManager
from classes.systems.ai_system import AISystem
from classes.traps import Trap


def _use_temp_saves(game: Game, tmp_path: Path) -> SaveManager:
    manager = SaveManager(save_dir=str(tmp_path / "saves"))
    game.save_manager = manager
    return manager


def _make_enemy(x: int, y: int, name: str = "Goblin") -> Entity:
    enemy = Entity(x, y, 'g', name, 30.0, 0, 0)
    enemy.strength = 10
    enemy.dexterity = 10
    enemy.constitution = 10
    return enemy


class TestEndRunFlags:
    def test_death_sets_flags(self, minimal_game: Game) -> None:
        minimal_game.end_run(victory=False)
        assert minimal_game.game_over
        assert minimal_game.quit
        assert not minimal_game.victory

    def test_victory_sets_flags(self, minimal_game: Game) -> None:
        minimal_game.end_run(victory=True)
        assert minimal_game.game_over
        assert minimal_game.quit
        assert minimal_game.victory

    def test_new_game_defaults(self, minimal_game: Game) -> None:
        assert minimal_game.killed_by == ""
        assert minimal_game.victory is False
        assert minimal_game.active_save_slot is None

    def test_full_init_defaults(self, mock_stdscr: Any) -> None:
        game = Game(24, 80, mock_stdscr)
        assert game.killed_by == ""
        assert game.victory is False
        assert game.game_over is False


class TestEndRunRecords:
    def test_writes_morgue_and_score(self, minimal_game: Game) -> None:
        minimal_game.killed_by = "Goblin"
        minimal_game.dungeon_level = 3
        minimal_game.player.money = 42
        minimal_game.end_run(victory=False)
        assert minimal_game.morgue_path
        text = Path(minimal_game.morgue_path).read_text(encoding="utf-8")
        assert "Killed by Goblin" in text
        assert "Outcome:   died" in text
        rows = json.loads(Path(morgue.SCORES_PATH).read_text(encoding="utf-8"))
        assert len(rows) == 1
        assert rows[0]["outcome"] == "died"
        assert rows[0]["killed_by"] == "Goblin"
        assert rows[0]["score"] == minimal_game.final_score

    def test_score_matches_compute_score(self, minimal_game: Game) -> None:
        minimal_game.dungeon_level = 5
        minimal_game.player.money = 10
        minimal_game.end_run()
        expected = morgue.compute_score(
            depth=5,
            character_level=minimal_game.player.level,
            gold=10,
            xp=minimal_game.player.xp,
        )
        assert minimal_game.final_score == expected

    def test_victory_recorded_as_won_and_scores_higher(self, minimal_game: Game) -> None:
        minimal_game.end_run(victory=True)
        rows = morgue.load_scores(path=morgue.SCORES_PATH)
        assert rows[0]["outcome"] == "won"
        assert minimal_game.final_score >= morgue.VICTORY_BONUS

    def test_unknown_killer_default(self, minimal_game: Game) -> None:
        minimal_game.end_run(victory=False)
        assert minimal_game.killed_by == "something unknown"

    def test_second_call_is_noop(self, minimal_game: Game) -> None:
        minimal_game.end_run()
        minimal_game.end_run()
        assert len(morgue.load_scores(path=morgue.SCORES_PATH)) == 1
        assert len(list(Path(morgue.MORGUE_DIR).iterdir())) == 1


class TestMaxDepth:
    def test_victory_in_town_records_deepest_level(self, minimal_game: Game) -> None:
        minimal_game.max_depth = 20
        minimal_game.dungeon_level = 0
        minimal_game.in_town = True
        minimal_game.end_run(victory=True)
        rows = json.loads(Path(morgue.SCORES_PATH).read_text(encoding="utf-8"))
        assert rows[0]["depth"] == 20

    def test_score_uses_deepest_level(self, minimal_game: Game) -> None:
        minimal_game.max_depth = 7
        minimal_game.dungeon_level = 2
        minimal_game.end_run(victory=False)
        expected = morgue.compute_score(
            depth=7,
            character_level=minimal_game.player.level,
            gold=minimal_game.player.money,
            xp=minimal_game.player.xp,
            victory=False,
        )
        assert minimal_game.final_score == expected

    def test_next_level_raises_max_depth(self, minimal_game: Game) -> None:
        minimal_game.in_town = False
        minimal_game.dungeon_level = 3
        minimal_game.max_depth = 3
        minimal_game.next_level()
        assert minimal_game.max_depth == 4

    def test_max_depth_round_trips_through_save(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        minimal_game.max_depth = 9
        manager.save_game(minimal_game, 2)
        minimal_game.max_depth = 0
        manager.load_game(minimal_game, 2)
        assert minimal_game.max_depth == 9


class TestPermadeath:
    def test_deletes_active_save_slot(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        manager.save_game(minimal_game, 3)
        minimal_game.active_save_slot = 3
        assert manager.get_save_info(3)['exists']
        minimal_game.end_run()
        assert not manager.get_save_info(3)['exists']
        assert minimal_game.active_save_slot is None

    def test_leaves_other_slots(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        manager.save_game(minimal_game, 2)
        manager.save_game(minimal_game, 3)
        minimal_game.active_save_slot = 3
        minimal_game.end_run()
        assert manager.get_save_info(2)['exists']

    def test_no_active_slot_deletes_nothing(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        manager.save_game(minimal_game, 1)
        minimal_game.end_run()
        assert manager.get_save_info(1)['exists']

    def test_in_game_save_then_death_deletes_slot(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        handler = minimal_game.input_handler
        minimal_game.save_mode = True
        handler.handle_save_input(ord('4'))
        handler.handle_save_input(ord('y'))
        assert manager.get_save_info(4)['exists']
        assert minimal_game.save_slot is None
        assert minimal_game.active_save_slot == 4
        minimal_game.handle_player_death()
        assert not manager.get_save_info(4)['exists']

    def test_in_game_load_sets_active_slot(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        manager.save_game(minimal_game, 5)
        minimal_game.load_mode = True
        minimal_game.input_handler.handle_load_input(ord('5'))
        minimal_game.input_handler.handle_load_input(ord('y'))
        assert minimal_game.active_save_slot == 5

    def test_deleting_active_slot_clears_it(self, minimal_game: Game, tmp_path: Path) -> None:
        manager = _use_temp_saves(minimal_game, tmp_path)
        manager.save_game(minimal_game, 6)
        minimal_game.active_save_slot = 6
        minimal_game.delete_mode = True
        minimal_game.input_handler.handle_delete_input(ord('6'))
        minimal_game.input_handler.handle_delete_input(ord('y'))
        assert minimal_game.active_save_slot is None


class TestHandlePlayerDeath:
    def test_routes_through_end_run(self, minimal_game: Game) -> None:
        with patch.object(Game, 'end_run') as end_run:
            minimal_game.handle_player_death()
        end_run.assert_called_once_with(victory=False)

    def test_clamps_health(self, minimal_game: Game) -> None:
        minimal_game.player.health = -5
        minimal_game.handle_player_death()
        assert minimal_game.player.health == 0
        assert minimal_game.game_over and not minimal_game.victory


class TestKilledBy:
    def test_monster_kill_via_ai(self, minimal_game: Game) -> None:
        enemy = _make_enemy(minimal_game.player.x + 1, minimal_game.player.y, "Cave Troll")
        enemy.ai_state.state = "alert"
        minimal_game.enemies.append(enemy)
        minimal_game.player.health = 1
        with patch('classes.rng.random', return_value=0.0):
            AISystem().run_action(enemy, minimal_game)
        assert minimal_game.game_over
        assert minimal_game.killed_by == "Cave Troll"

    def test_monster_kill_via_game_combat(self, minimal_game: Game) -> None:
        enemy = _make_enemy(minimal_game.player.x + 1, minimal_game.player.y, "Orc")
        minimal_game.player.health = 1
        with patch('classes.rng.random', return_value=0.0):
            minimal_game.combat(enemy, minimal_game.player)
        assert minimal_game.game_over
        assert minimal_game.killed_by == "Orc"

    def test_trap_kill(self, minimal_game: Game) -> None:
        px, py = minimal_game.player.x, minimal_game.player.y
        minimal_game.traps = [Trap(px + 1, py, 'dart')]
        minimal_game.player.health = 1
        with patch('classes.rng.randint', return_value=6):
            minimal_game.player_move_or_attack(1, 0)
        assert minimal_game.game_over
        assert minimal_game.killed_by == "a trap"

    def test_trap_survived_does_not_end_run(self, minimal_game: Game) -> None:
        px, py = minimal_game.player.x, minimal_game.player.y
        minimal_game.traps = [Trap(px + 1, py, 'dart')]
        minimal_game.player.health = 50
        with patch('classes.rng.randint', return_value=1):
            minimal_game.player_move_or_attack(1, 0)
        assert not minimal_game.game_over


class TestEndScreen:
    def test_death_lines(self, minimal_game: Game) -> None:
        minimal_game.killed_by = "Goblin"
        minimal_game.dungeon_level = 2
        minimal_game.end_run(victory=False)
        lines = minimal_game.renderer.end_screen_lines()
        assert lines[0] == "You have died"
        assert any("Killed by Goblin" in line for line in lines)
        assert any(line.startswith("Depth:") and "2" in line for line in lines)
        assert any(line.startswith("Score:") and str(minimal_game.final_score) in line for line in lines)
        assert any("main menu" in line for line in lines)

    def test_victory_title(self, minimal_game: Game) -> None:
        minimal_game.end_run(victory=True)
        assert minimal_game.renderer.end_screen_lines()[0] == "Victory!"

    def test_draw_end_screen_small_terminal(self, minimal_game: Game) -> None:
        minimal_game.end_run()
        screen = MagicMock()
        screen.getmaxyx.return_value = (3, 20)
        with patch('curses.color_pair', return_value=0):
            minimal_game.renderer.draw_end_screen(screen)
        assert screen.addstr.call_count == 3
        for call in screen.addstr.call_args_list:
            assert len(call.args[2]) <= 19


class TestMainLoopReturnsToMenu:
    def test_game_over_shows_end_screen_and_returns_true(self, minimal_game: Game) -> None:
        import pRoguelike
        from classes.display import TerminalDisplay
        minimal_game.end_run()
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 80)
        screen.getch.return_value = 10
        with patch.object(minimal_game.renderer, 'draw'), \
                patch.object(minimal_game.renderer, 'draw_end_screen') as end_screen:
            result = pRoguelike._run_main_loop(screen, minimal_game)  # pyright: ignore[reportPrivateUsage]
        assert result is True
        end_screen.assert_called_once()
        display = end_screen.call_args.args[0]
        assert isinstance(display, TerminalDisplay) and display.window is screen

    def test_plain_quit_returns_false(self, minimal_game: Game) -> None:
        import pRoguelike
        minimal_game.quit = True
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 80)
        with patch.object(minimal_game.renderer, 'draw'), \
                patch.object(minimal_game.renderer, 'draw_end_screen') as end_screen:
            result = pRoguelike._run_main_loop(screen, minimal_game)  # pyright: ignore[reportPrivateUsage]
        assert result is False
        end_screen.assert_not_called()

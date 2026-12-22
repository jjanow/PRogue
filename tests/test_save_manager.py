"""Tests for SaveManager — full save/load round-trips."""
from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from classes.entity import Entity
from classes.game import Game
from classes.game_config import GAME_CONFIG
from classes.item import Equipment
from classes.save_manager import SaveManager, migrate_xp


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _apply_minimal_map(game: Game) -> None:
    """Identical to conftest version — copied here to avoid circular imports."""
    h, w = 10, 20
    game.map = [['#'] * w for _ in range(h)]
    for y in range(2, 7):
        for x in range(2, 12):
            game.map[y][x] = '.'
    game.rooms = [(2, 2, 10, 5)]
    game.height = h
    game.width = w
    game.visible = [[False] * w for _ in range(h)]
    game.explored = [[False] * w for _ in range(h)]
    game.stairs_up_x, game.stairs_up_y = 3, 3
    game.stairs_x, game.stairs_y = 10, 4
    game.player.x, game.player.y = 5, 4
    from classes.map_generator import MapGenerator
    mg = MapGenerator(24, 80)
    mg.height = h
    mg.width = w
    game.map_generator = mg


def make_save_game(mock_stdscr: MagicMock) -> Game:
    game = Game.create_minimal(24, 80, mock_stdscr)
    _apply_minimal_map(game)
    return game


# ---------------------------------------------------------------------------
# save_game / load_game
# ---------------------------------------------------------------------------

class TestLoadGame:
    def _save_and_load(
        self,
        tmp_path: Path,
        mock_stdscr: MagicMock,
        mutate: Callable[[Game], None] | None = None,
    ) -> tuple[Game, Game]:
        """Save a game, optionally mutate it, then load into a fresh instance."""
        save_game = make_save_game(mock_stdscr)
        if mutate:
            mutate(save_game)
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(save_game, slot=1)
        load_game = Game.create_minimal(24, 80, mock_stdscr)
        sm.load_game(load_game, slot=1)
        return save_game, load_game

    def test_player_and_level_state_preserved(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        def mutate(g: Game) -> None:
            p = g.player
            p.name, p.level, p.money = 'Percival', 5, 1234
            p.strength, p.dexterity = 18, 14
            p.max_health, p.health = 150.0, 87.0
            g.dungeon_level, g.turn_count = 7, 314
            g.explored[0][19] = True  # a far corner, out of sight

        def state(g: Game) -> dict[str, Any]:
            p = g.player
            return {
                'name': p.name, 'level': p.level, 'money': p.money, 'strength': p.strength,
                'dexterity': p.dexterity, 'max_health': p.max_health, 'health': p.health,
                'position': (p.x, p.y), 'dungeon_level': g.dungeon_level, 'turn_count': g.turn_count,
                'map': g.map, 'rooms': g.rooms, 'corner_explored': g.explored[0][19],
            }

        saved, loaded = self._save_and_load(tmp_path, mock_stdscr, mutate)
        assert state(saved)['name'] == 'Percival' and state(saved)['position'] == (5, 4)
        assert state(loaded) == state(saved)

    def test_xp_remainder_and_pending_stat_pick_resume_after_load(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        def mutate(g: Game) -> None:
            p = g.player
            p.gain_xp(p.xp_to_next_level)
            assert p.choose_level_stat('strength')
            assert p.gain_xp(1, source_level=1) == 0

        _, loaded = self._save_and_load(tmp_path, mock_stdscr, mutate)
        p = loaded.player
        assert p.stats.xp_remainder == Fraction(1, 2)
        assert p.gain_xp(1, source_level=1) == 1
        assert p.stats.pending_stat_levels == 1
        assert not p.choose_level_stat('strength')
        assert p.choose_level_stat('dexterity')
        assert p.stats.pending_stat_levels == 0

    def test_old_xp_progress_maps_to_new_curve(self) -> None:
        player: dict[str, Any] = {'level': 3, 'xp': 37, 'xp_to_next_level': 225}
        save = {'version': '2.14', 'player': player}
        migrate_xp(save)
        new_threshold = GAME_CONFIG.xp.needed(3)
        assert player['xp_to_next_level'] == new_threshold
        assert player['xp'] + Fraction(*player['xp_remainder']) == Fraction(37 * new_threshold, 225)

    def test_inventory_count_preserved(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        from classes.item_loader import all_consumables
        def mutate(g: Game) -> None:
            hp = next(i for i in all_consumables if i.name == 'Health Potion')
            g.player.inventory.clear()
            g.player.add_item(hp)
            g.player.add_item(hp)
        _, loaded = self._save_and_load(tmp_path, mock_stdscr, mutate)
        hp_in_inv = next((i for i in loaded.player.inventory
                          if i.name == 'Health Potion'), None)
        assert hp_in_inv is not None
        assert loaded.player.inventory[hp_in_inv] == 2

    def test_equipped_weapon_preserved(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        def mutate(g: Game) -> None:
            sword = Equipment('Saved Sword', 'weapon', 'hands', 7,
                              damage={'min': 2, 'max': 8})
            g.player.equipment['a']['item'] = None
            g.player.equip_item(sword)
        _, loaded = self._save_and_load(tmp_path, mock_stdscr, mutate)
        assert loaded.player.equipment['a']['item'] is not None
        assert loaded.player.equipment['a']['item'].name == 'Saved Sword'

    def test_enemy_preserved(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        def mutate(g: Game) -> None:
            enemy = Entity(3, 4, 'E', 'Saved Goblin', 25.0, 0, 0)
            enemy.health = 18.0
            g.enemies.append(enemy)
        _, loaded = self._save_and_load(tmp_path, mock_stdscr, mutate)
        assert len(loaded.enemies) == 1
        assert loaded.enemies[0].name == 'Saved Goblin'
        assert loaded.enemies[0].health == 18.0
        assert loaded.enemies[0].x == 3

    def test_message_log_history_round_trips(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        def mutate(g: Game) -> None:
            g.messages = [f'msg{i}' for i in range(15)]
            g.messages.append('msg14')
        _, loaded = self._save_and_load(tmp_path, mock_stdscr, mutate)
        assert list(loaded.messages) == [f'msg{i}' for i in range(14)] + ['msg14 (x2)']

    def test_load_nonexistent_slot_raises(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        sm = SaveManager(save_dir=str(tmp_path))
        game = Game.create_minimal(24, 80, mock_stdscr)
        with pytest.raises(FileNotFoundError):
            sm.load_game(game, slot=5)


# ---------------------------------------------------------------------------
# delete_save / get_save_info
# ---------------------------------------------------------------------------

class TestDeleteSave:
    def test_delete_removes_file(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        game = make_save_game(mock_stdscr)
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(game, slot=2)
        assert (tmp_path / 'save_2.json').exists()
        assert sm.delete_save(slot=2) is True
        assert not (tmp_path / 'save_2.json').exists()

    def test_delete_returns_false_when_absent(self, tmp_path: Path) -> None:
        sm = SaveManager(save_dir=str(tmp_path))
        assert sm.delete_save(slot=4) is False


class TestGetSaveInfo:
    def test_filled_slot_reports_exists(self, tmp_path: Path, mock_stdscr: MagicMock) -> None:
        game = make_save_game(mock_stdscr)
        game.player.name = 'Aldric'
        game.player.level = 3
        game.dungeon_level = 2
        sm = SaveManager(save_dir=str(tmp_path))
        sm.save_game(game, slot=1)
        info = sm.get_save_info(slot=1)
        assert info['exists'] is True
        assert info['character_name'] == 'Aldric'
        assert info['player_level'] == 3
        assert info['level'] == 2

    def test_get_all_save_info_slot_numbers(self, tmp_path: Path) -> None:
        sm = SaveManager(save_dir=str(tmp_path))
        infos = sm.get_all_save_info()
        slots = [info['slot'] for info in infos]
        assert slots == list(range(1, 11))

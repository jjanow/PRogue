"""Tests for game_config.py — run-wide settings loaded from data/game.json."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from classes.game_config import (
    DEFAULT_FINAL_DEPTH,
    GameConfig,
    OverworldConfig,
    Respawn,
    load_game_config,
)


class TestLoadGameConfig:
    def test_file_values_override_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        cases: list[tuple[dict[str, Any], GameConfig]] = [
            ({"final_depth": 5}, GameConfig(final_depth=5)),
            ({"deep_scaling": {"from_cr": 2, "per_cr": 0.5}},
             GameConfig(deep_scaling_from_cr=2.0, deep_scaling_per_cr=0.5)),
            ({"rest_regen_multiplier": 2.5}, GameConfig(rest_regen_multiplier=2.5)),
            ({"respawn": {"interval": 7, "chance": 0}}, GameConfig(respawn=Respawn(interval=7, chance=0))),
            ({"overworld": {"width": 240, "height": 65, "town_count": 1, "dungeon_count": 12}},
             GameConfig(overworld=OverworldConfig(240, 65, 1, 12))),
        ]
        for data, expected in cases:
            path.write_text(json.dumps(data))
            assert load_game_config(str(path)) == expected, data

    def test_invalid_value_uses_default(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for bad in (0, -3, "deep", True, 2.5):
            path.write_text(json.dumps({"final_depth": bad}))
            assert load_game_config(path).final_depth == DEFAULT_FINAL_DEPTH

    def test_missing_empty_or_unreadable_file_uses_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        assert load_game_config(path) == GameConfig()  # missing
        for text in ("{not json", "[1, 2, 3]", "{}"):
            path.write_text(text)
            assert load_game_config(path) == GameConfig(), text


class TestDeepScaling:
    def test_factor_is_one_up_to_the_threshold_then_linear(self) -> None:
        cfg = GameConfig(deep_scaling_from_cr=4.0, deep_scaling_per_cr=0.1)
        assert cfg.monster_power_factor(0.5) == 1.0
        assert cfg.monster_power_factor(4.0) == 1.0
        assert abs(cfg.monster_power_factor(6.0) - 1.2) < 1e-9
        assert abs(cfg.monster_power_factor(10.0) - 1.6) < 1e-9

    def test_invalid_values_use_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for bad in ({"from_cr": -1, "per_cr": "x"}, {"from_cr": True, "per_cr": None}, [1], "deep"):
            path.write_text(json.dumps({"deep_scaling": bad}))
            cfg = load_game_config(path)
            assert cfg.deep_scaling_from_cr == GameConfig().deep_scaling_from_cr
            assert cfg.deep_scaling_per_cr == GameConfig().deep_scaling_per_cr


class TestProgression:
    def test_progression_values_can_be_overridden(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({
            "xp": {"first_level": 120, "per_level": 20},
            "level_up": {"base_hp": 3, "constitution_per_hp": 2, "speed_interval": 0},
        }))
        cfg = load_game_config(path)
        assert cfg.xp.needed(4) == 180
        assert cfg.level_up.base_hp == 3
        assert cfg.level_up.constitution_per_hp == 2
        assert cfg.level_up.speed_interval == 0


class TestMonsterSkillAndArmour:
    def test_partial_loot_materials_fill_in_defaults(self, tmp_path: Path) -> None:
        from classes.game_config import LootMaterials
        path = tmp_path / "game.json"
        path.write_text(json.dumps({"loot_materials": {"below": 2, "lucky_chance": 7}}))
        cfg = load_game_config(path)
        assert cfg.loot_materials == LootMaterials(below=2, lucky_chance=1.0)

    def test_bad_slot_weight_counts_in_full(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({"armour_slot_weights": {"ring": "x", "helmet": 0.5}}))
        cfg = load_game_config(path)
        assert cfg.armour_weight('ring') == 1.0
        assert cfg.armour_weight('helmet') == 0.5


class TestRespawnConfig:
    def test_invalid_values_use_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for bad in ({"interval": 0, "chance": 1.1}, {"interval": 2.5, "chance": True}, {"interval": True}):
            path.write_text(json.dumps({"respawn": bad}))
            assert load_game_config(path).respawn == Respawn()


class TestOverworldConfig:
    def test_invalid_dimensions_and_counts_use_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / 'game.json'
        path.write_text(json.dumps({'overworld': {'width': 2, 'height': True, 'town_count': 0, 'dungeon_count': 1.5}}))
        assert load_game_config(path).overworld == OverworldConfig()

    def test_overfull_settings_fit_the_map(self, tmp_path: Path) -> None:
        path = tmp_path / 'game.json'
        path.write_text(json.dumps({'overworld': {'width': 4, 'height': 4, 'town_count': 500}}))
        assert load_game_config(path).overworld == OverworldConfig(4, 4, 2, 2)


class TestRestRegenMultiplier:
    def test_missing_or_bad_values_are_neutral(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for data in ({}, {"rest_regen_multiplier": "fast"}, {"rest_regen_multiplier": -2},
                     {"rest_regen_multiplier": 0.5}):
            path.write_text(json.dumps(data))
            assert load_game_config(path).rest_regen_multiplier == 1.0

"""Tests for game_config.py — run-wide settings loaded from data/game.json."""
from __future__ import annotations

import json
from pathlib import Path

from classes.game_config import (
    DEFAULT_FINAL_DEPTH,
    GAME_CONFIG_PATH,
    GameConfig,
    OverworldConfig,
    Respawn,
    load_game_config,
)


class TestLoadGameConfig:
    def test_shipped_file_sets_final_depth_20(self) -> None:
        assert GAME_CONFIG_PATH.exists()
        assert load_game_config().final_depth == 20

    def test_missing_file_uses_defaults(self, tmp_path: Path) -> None:
        cfg = load_game_config(tmp_path / "nope.json")
        assert cfg == GameConfig()
        assert cfg.final_depth == DEFAULT_FINAL_DEPTH == 20

    def test_missing_key_uses_default(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({}))
        assert load_game_config(path).final_depth == DEFAULT_FINAL_DEPTH

    def test_override(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({"final_depth": 5}))
        assert load_game_config(str(path)).final_depth == 5

    def test_invalid_value_uses_default(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for bad in (0, -3, "deep", True, 2.5):
            path.write_text(json.dumps({"final_depth": bad}))
            assert load_game_config(path).final_depth == DEFAULT_FINAL_DEPTH

    def test_malformed_json_uses_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text("{not json")
        assert load_game_config(path) == GameConfig()

    def test_non_object_json_uses_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps([1, 2, 3]))
        assert load_game_config(path) == GameConfig()


class TestDeepScaling:
    def test_shipped_file_sets_deep_scaling(self) -> None:
        cfg = load_game_config()
        assert cfg.deep_scaling_from_cr > 0
        assert cfg.deep_scaling_per_cr > 0

    def test_defaults_are_neutral(self) -> None:
        cfg = GameConfig()
        assert cfg.monster_power_factor(10.0) == 1.0

    def test_factor_is_one_up_to_the_threshold_then_linear(self) -> None:
        cfg = GameConfig(deep_scaling_from_cr=4.0, deep_scaling_per_cr=0.1)
        assert cfg.monster_power_factor(0.5) == 1.0
        assert cfg.monster_power_factor(4.0) == 1.0
        assert abs(cfg.monster_power_factor(6.0) - 1.2) < 1e-9
        assert abs(cfg.monster_power_factor(10.0) - 1.6) < 1e-9

    def test_override(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({"deep_scaling": {"from_cr": 2, "per_cr": 0.5}}))
        cfg = load_game_config(path)
        assert (cfg.deep_scaling_from_cr, cfg.deep_scaling_per_cr) == (2.0, 0.5)

    def test_invalid_values_use_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for bad in ({"from_cr": -1, "per_cr": "x"}, {"from_cr": True, "per_cr": None}, [1], "deep"):
            path.write_text(json.dumps({"deep_scaling": bad}))
            cfg = load_game_config(path)
            assert cfg.deep_scaling_from_cr == GameConfig().deep_scaling_from_cr
            assert cfg.deep_scaling_per_cr == GameConfig().deep_scaling_per_cr


class TestProgression:
    def test_xp_curve_from_shipped_data(self) -> None:
        rules = load_game_config().xp
        assert rules.needed(1) == rules.first_level
        assert rules.needed(3) == rules.first_level + 2 * rules.per_level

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
    def test_shipped_values(self) -> None:
        cfg = load_game_config()
        assert cfg.monster_skill_per_cr > 0
        assert cfg.loot_materials is not None
        assert cfg.armour_weight('armor') <= 1.0

    def test_defaults_are_neutral(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({}))
        cfg = load_game_config(path)
        assert cfg.monster_skill_per_cr == 0
        assert cfg.loot_materials is None
        assert cfg.armour_weight('ring') == 1.0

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
    def test_default_rate(self) -> None:
        assert load_game_config().respawn == GameConfig().respawn == Respawn(interval=100, chance=0.4)

    def test_loads_custom_rate_and_accepts_zero_chance(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({"respawn": {"interval": 7, "chance": 0}}))
        assert load_game_config(path).respawn == Respawn(interval=7, chance=0)

    def test_invalid_values_use_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for bad in ({"interval": 0, "chance": 1.1}, {"interval": 2.5, "chance": True}, {"interval": True}):
            path.write_text(json.dumps({"respawn": bad}))
            assert load_game_config(path).respawn == Respawn()


class TestOverworldConfig:
    def test_dimensions_and_site_counts_can_be_overridden(self, tmp_path: Path) -> None:
        path = tmp_path / 'game.json'
        path.write_text(json.dumps({'overworld': {'width': 240, 'height': 65, 'town_count': 1, 'dungeon_count': 12}}))
        assert load_game_config(path).overworld == OverworldConfig(240, 65, 1, 12)

    def test_invalid_dimensions_and_counts_use_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / 'game.json'
        path.write_text(json.dumps({'overworld': {'width': 2, 'height': True, 'town_count': 0, 'dungeon_count': 1.5}}))
        assert load_game_config(path).overworld == OverworldConfig()

    def test_overfull_settings_fit_the_map(self, tmp_path: Path) -> None:
        path = tmp_path / 'game.json'
        path.write_text(json.dumps({'overworld': {'width': 4, 'height': 4, 'town_count': 500}}))
        assert load_game_config(path).overworld == OverworldConfig(4, 4, 2, 2)


class TestRestRegenMultiplier:
    def test_shipped_value_speeds_resting(self) -> None:
        assert load_game_config().rest_regen_multiplier > 1

    def test_missing_or_bad_values_are_neutral(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        for data in ({}, {"rest_regen_multiplier": "fast"}, {"rest_regen_multiplier": -2},
                     {"rest_regen_multiplier": 0.5}):
            path.write_text(json.dumps(data))
            assert load_game_config(path).rest_regen_multiplier == 1.0

    def test_override(self, tmp_path: Path) -> None:
        path = tmp_path / "game.json"
        path.write_text(json.dumps({"rest_regen_multiplier": 2.5}))
        assert load_game_config(path).rest_regen_multiplier == 2.5

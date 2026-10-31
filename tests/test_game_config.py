"""Tests for game_config.py — run-wide settings loaded from data/game.json."""
from __future__ import annotations

import json
from pathlib import Path

from classes.game_config import (
    DEFAULT_FINAL_DEPTH,
    GAME_CONFIG_PATH,
    GameConfig,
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

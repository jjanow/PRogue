from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_FINAL_DEPTH = 20
GAME_CONFIG_PATH = Path(__file__).parent.parent / "data" / "game.json"


@dataclass(frozen=True)
class GameConfig:
    final_depth: int = DEFAULT_FINAL_DEPTH


def load_game_config(path: Path | str = GAME_CONFIG_PATH) -> GameConfig:
    """Load run-wide settings from ``data/game.json``; missing or invalid values use defaults."""
    try:
        with open(path, 'r') as f:
            raw: Any = json.load(f)
    except (OSError, json.JSONDecodeError):
        return GameConfig()
    if not isinstance(raw, dict):
        return GameConfig()
    data: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    final_depth: Any = data.get('final_depth', DEFAULT_FINAL_DEPTH)
    if isinstance(final_depth, bool) or not isinstance(final_depth, int) or final_depth < 1:
        final_depth = DEFAULT_FINAL_DEPTH
    return GameConfig(final_depth=final_depth)

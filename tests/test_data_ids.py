"""Base data: every record ID is defined once, and saves made before duplicates were removed still load."""
from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from classes import item_loader
from classes.game import Game
from classes.item import Equipment
from classes.save_manager import SaveManager
from tests.conftest import _apply_minimal_map  # pyright: ignore[reportPrivateUsage]

DATA = Path(__file__).parent.parent / 'data'


def _records(*patterns: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for pattern in patterns:
        for path in sorted(DATA.glob(pattern)):
            if path.name in ('appearances.json', 'affixes.json'):
                continue
            data: Any = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, list):
                records.extend(r for r in data if isinstance(r, dict))  # type: ignore[misc]
    return records


def _repeated(values: list[str]) -> list[str]:
    return sorted(name for name, count in Counter(values).items() if count > 1)


def test_every_base_id_is_unique() -> None:
    assert _repeated([r['name'] for r in _records('items/*.json')]) == []  # one namespace for all items
    assert _repeated([r['name'] for r in _records('monsters/*.json')]) == []
    assert _repeated([r['name'] for r in _records('materials/*.json')]) == []
    assert _repeated([r['id'] for r in _records('spells.json')]) == []


def test_loaded_templates_are_unique_too() -> None:
    assert _repeated([i.name for i in item_loader.all_items]) == []


def test_siege_crossbow_is_the_heavy_long_range_crossbow() -> None:
    siege = next(e for e in item_loader.all_equipment if e.name == 'Siege Crossbow')
    assert isinstance(siege, Equipment)
    assert (siege.range, siege.weight, siege.launches) == (12, 8, 'bolt')
    others = [e for e in item_loader.all_equipment if e.launches == 'bolt' and e.name != 'Siege Crossbow']
    assert others and all(e.weight <= siege.weight and e.range <= siege.range for e in others)


def test_saves_with_either_old_siege_crossbow_load(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = Game.create_minimal(24, 80, mock_stdscr)
    _apply_minimal_map(game)
    template = next(e for e in item_loader.all_equipment if e.name == 'Siege Crossbow')
    old_records = (  # the two definitions base data held before chunk 46
        {'damage': {'min': 2, 'max': 8}, 'weight': 8, 'range': 10, 'accuracy_bonus': 0},
        {'damage': {'min': 4, 'max': 9}, 'weight': 6, 'range': 12, 'accuracy_bonus': -1},
    )
    for fields in old_records:
        data = copy.deepcopy(template).to_dict()
        data.update(copy.deepcopy(fields))
        game.player.add_item(Equipment.from_dict(data))
    manager = SaveManager()
    manager.save_game(game, 1)
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    manager.load_game(loaded, 1)
    bows = sorted((i for i in loaded.player.inventory if i.name == 'Siege Crossbow'), key=lambda i: i.weight)
    assert len(bows) == 2
    assert all(isinstance(b, Equipment) for b in bows)
    assert [(b.weight, b.range) for b in bows] == [(6, 12), (8, 10)]
    assert all(b.skill == 'Archery' for b in bows if isinstance(b, Equipment))

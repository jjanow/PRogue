"""Floor gold: piles on new dungeon levels (``Game._scatter_floor_gold``), their config and pickup."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from classes.game import Game
from classes.game_config import FloorGold, load_game_config
from classes.item import make_gold_pile
from classes.options import is_gold
from classes.renderer import Renderer
from tools import simulate


def test_gold_pile_item() -> None:
    pile = make_gold_pile(42)
    assert is_gold(pile) and pile.value == 42 and pile.name == "42 gold pieces"


def test_config_reads_floor_gold(tmp_path: Path) -> None:
    path = tmp_path / "game.json"
    path.write_text(json.dumps({"floor_gold": {"piles_min": 2, "piles_max": 1, "per_depth_min": 4}}))
    cfg = load_game_config(path).floor_gold
    assert cfg == FloorGold(piles_min=2, piles_max=2, per_depth_min=4, per_depth_max=4)
    assert load_game_config(tmp_path / "missing.json").floor_gold == FloorGold()
    shipped = load_game_config().floor_gold
    assert 0 < shipped.piles_min <= shipped.piles_max and 0 < shipped.per_depth_min <= shipped.per_depth_max


def _gold(game: Game) -> list[Any]:
    return [i for i in game.items if is_gold(i)]


def test_new_levels_get_gold_piles_on_plain_floor_away_from_the_arrival() -> None:
    cfg = load_game_config().floor_gold
    game = simulate.make_game('Warrior', 77)
    game.enter_dungeon()
    for _ in range(3):
        piles = _gold(game)
        assert cfg.piles_min <= len(piles) <= cfg.piles_max
        depth = game.dungeon_level
        for pile in piles:
            assert game.map[pile.y][pile.x] == '.'
            assert cfg.per_depth_min * depth <= pile.value <= cfg.per_depth_max * depth
            assert (pile.x, pile.y) not in {(t.x, t.y) for t in game.traps}
            assert not pile.seen
        game.next_level()


def test_same_seed_same_gold() -> None:
    def piles() -> list[tuple[int, int, float]]:
        game = simulate.make_game('Warrior', 5)
        game.enter_dungeon()
        return sorted((p.x, p.y, p.value) for p in _gold(game))
    assert piles() == piles()


def test_no_config_no_gold(minimal_game: Game) -> None:
    minimal_game.game_config = load_game_config("/nonexistent/game.json")
    minimal_game.items = []
    minimal_game._scatter_floor_gold()  # pyright: ignore[reportPrivateUsage]
    assert minimal_game.items == []


def test_auto_pickup_puts_gold_in_the_purse(minimal_game: Game) -> None:
    p = minimal_game.player
    before = p.money
    minimal_game.place_on_floor(make_gold_pile(30), p.x, p.y)
    minimal_game.options.auto_pickup_gold = True
    minimal_game.auto_pickup()
    assert p.money == before + 30 and not _gold(minimal_game)
    assert "You pick up 30 gold." in minimal_game.messages


def test_gold_is_drawn_as_a_dollar_sign(minimal_game: Game) -> None:
    assert Renderer(minimal_game)._icon_for(make_gold_pile(5)) == '$'  # pyright: ignore[reportPrivateUsage]

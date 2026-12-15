"""Player options (classes/options.py) and the auto-pickup filter."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from classes import options as options_module
from classes.game import Game
from classes.item import Item
from classes.item_loader import all_ammo, all_consumables, create_ammo, create_artifact
from classes.options import (
    SPEEDS,
    TOGGLES,
    Options,
    auto_pickup_wanted,
    is_gold,
    load_options,
    save_options,
    speed_option,
)


def _arrows(count: int = 5) -> Item:
    return create_ammo(next(a for a in all_ammo if a.ammo_type == 'arrow'), count)


def _potion() -> Item:
    return next(c for c in all_consumables if c.material_type == 'potion')


def _gold(amount: int = 30) -> Item:
    return Item("Gold", None, value=amount, material_type='gold')


# --- the options file -----------------------------------------------------

def test_defaults_when_the_file_is_missing(tmp_path: Path) -> None:
    opts = load_options(str(tmp_path / "none.json"))
    assert opts == Options()
    assert opts.auto_pickup_ammo and opts.auto_pickup_gold and opts.tutorial_hints and opts.more_prompt
    assert not opts.regenerate_levels


def test_defaults_when_the_file_is_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text("{not json")
    assert load_options(str(path)) == Options()
    path.write_text("[1, 2]")
    assert load_options(str(path)) == Options()


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    path = str(tmp_path / "sub" / "options.json")
    opts = Options(auto_pickup_gold=False, more_prompt=False, walk_speed=0, borg_speed=250,
                   seen_hints={'welcome', 'monster'}, regenerate_levels=True)
    assert save_options(opts, path)
    assert load_options(path) == opts
    assert json.loads(Path(path).read_text())['seen_hints'] == ['monster', 'welcome']


def test_missing_keys_keep_their_defaults(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text(json.dumps({'auto_pickup_ammo': False}))
    opts = load_options(str(path))
    assert not opts.auto_pickup_ammo and opts.auto_pickup_gold and opts.seen_hints == set()
    assert not opts.regenerate_levels


def test_bad_speeds_fall_back_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "options.json"
    path.write_text(json.dumps({'walk_speed': -3, 'borg_speed': "fast"}))
    opts = load_options(str(path))
    assert (opts.walk_speed, opts.borg_speed) == (5, 40)
    path.write_text(json.dumps({'walk_speed': 1001, 'borg_speed': True}))
    opts = load_options(str(path))
    assert (opts.walk_speed, opts.borg_speed) == (5, 40)


def test_set_speed_checks_the_range() -> None:
    opts = Options()
    assert opts.set_speed('walk_speed', '0') == "Walking speed: 0 ms."
    assert opts.walk_speed == 0
    assert opts.set_speed('borg_speed', '1000') == "Borg speed: 1000 ms."
    assert opts.set_speed('borg_speed', '1001') == "Borg speed must be 0-1000 ms."
    assert opts.borg_speed == 1000


def test_speed_letters_follow_the_toggles_and_name_int_options() -> None:
    toggle_letters = {letter for letter, _a, _l in TOGGLES}
    for letter, attr, _label, _what in SPEEDS:
        assert letter not in toggle_letters
        assert isinstance(getattr(Options(), attr), int)
        assert speed_option(letter) == (attr, _label)
    assert speed_option('a') is None


def test_default_path_is_redirected_by_the_test_fixture(tmp_path: Path) -> None:
    assert options_module.OPTIONS_PATH == str(tmp_path / "options.json")
    assert save_options(Options(tutorial_hints=False))
    assert not load_options().tutorial_hints


def test_toggle_flips_and_reports() -> None:
    opts = Options()
    assert opts.toggle('b') == "Auto-pickup ammo: off."
    assert not opts.auto_pickup_ammo
    assert opts.toggle('b') == "Auto-pickup ammo: on."
    assert opts.toggle('z') is None


def test_turning_hints_back_on_shows_them_again() -> None:
    opts = Options(tutorial_hints=False, seen_hints={'welcome'})
    opts.toggle('c')
    assert opts.tutorial_hints and opts.seen_hints == set()


def test_every_toggle_names_a_bool_option() -> None:
    letters = [t[0] for t in TOGGLES]
    assert len(set(letters)) == len(letters)
    for _letter, attr, _label in TOGGLES:
        assert isinstance(getattr(Options(), attr), bool)


# --- the auto-pickup filter ------------------------------------------------

def test_filter_takes_ammo_and_gold_only_when_switched_on() -> None:
    on = Options()
    off = Options(auto_pickup_ammo=False, auto_pickup_gold=False)
    assert auto_pickup_wanted(_arrows(), on)
    assert not auto_pickup_wanted(_arrows(), off)
    assert auto_pickup_wanted(_gold(), on)
    assert not auto_pickup_wanted(_gold(), off)


def test_filter_never_takes_other_items() -> None:
    assert not auto_pickup_wanted(_potion(), Options())


def test_each_switch_is_independent() -> None:
    assert auto_pickup_wanted(_arrows(), Options(auto_pickup_gold=False))
    assert not auto_pickup_wanted(_gold(), Options(auto_pickup_gold=False))
    assert auto_pickup_wanted(_gold(), Options(auto_pickup_ammo=False))


def test_is_gold() -> None:
    assert is_gold(_gold())
    assert not is_gold(_arrows())
    crown = create_artifact('Crown of Millhaven')
    assert crown is not None and crown.material_type == 'gold'
    assert not is_gold(crown)


# --- auto-pickup in the game ------------------------------------------------

def _step_onto(game: Game, item: Item) -> None:
    game.place_on_floor(item, game.player.x + 1, game.player.y)
    with patch.object(game, 'process_turn'):
        game.player_move_or_attack(1, 0)


def test_stepping_on_ammo_picks_it_up(minimal_game: Game) -> None:
    arrows = _arrows(7)
    _step_onto(minimal_game, arrows)
    assert arrows not in minimal_game.items
    assert minimal_game.player.inventory.get(arrows) == 7
    assert any("picked up 7" in m for m in minimal_game.messages)


def test_ammo_stays_when_the_option_is_off(minimal_game: Game) -> None:
    minimal_game.options = Options(auto_pickup_ammo=False)
    arrows = _arrows(7)
    _step_onto(minimal_game, arrows)
    assert arrows in minimal_game.items


def test_stepping_on_a_potion_leaves_it(minimal_game: Game) -> None:
    potion = _potion()
    _step_onto(minimal_game, potion)
    assert potion in minimal_game.items


def test_gold_goes_to_the_purse(minimal_game: Game) -> None:
    before = minimal_game.player.money
    gold = _gold(30)
    _step_onto(minimal_game, gold)
    assert gold not in minimal_game.items
    assert minimal_game.player.money == before + 30
    assert gold not in minimal_game.player.inventory

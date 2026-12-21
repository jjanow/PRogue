"""World size presets, the World step of a new run, and ``--world-size``."""
from __future__ import annotations

import curses
import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import pRoguelike
from classes import options
from classes.display import TEXT_INPUT_BASE
from classes.game import Game
from classes.game_config import OverworldConfig, load_game_config
from classes.save_manager import SaveManager
from classes.world_settings import (
    CLIMATE,
    FALLBACK_SIZES,
    WORLD_SIZES,
    WorldChoice,
    load_world_sizes,
)


def _display(*keys: str | int) -> MagicMock:
    """A display that types ``keys``: a character is a menu key, a longer string is typed text."""
    typed: list[int] = []
    for key in keys:
        if isinstance(key, int):
            typed.append(key)
        elif len(key) == 1:
            typed.append(ord(key))
        else:
            typed.extend(TEXT_INPUT_BASE + ord(char) for char in key)
    display = MagicMock()
    display.getmaxyx.return_value = (24, 80)
    display.read_key.side_effect = typed
    return display


def test_shipped_presets() -> None:
    sizes = [(s.id, s.width, s.height, s.town_count, s.dungeon_count) for s in WORLD_SIZES.presets]
    assert sizes == [('small', 140, 40, 4, 5), ('medium', 192, 128, 6, 5),
                     ('large', 320, 224, 9, 5), ('huge', 512, 384, 12, 5)]
    assert WORLD_SIZES.default.id == 'medium'
    # The bare configuration, which tests, the simulator and the borg use, stays small.
    base = load_game_config().overworld
    assert (base.width, base.height) == (140, 40)


def test_parse_presets_and_custom_sizes() -> None:
    assert WORLD_SIZES.parse(' Large ') is WORLD_SIZES.get('large')
    tiny, wide = WORLD_SIZES.parse('64x32'), WORLD_SIZES.parse('400 X 200')
    assert (tiny.width, tiny.height, tiny.town_count, tiny.dungeon_count) == (64, 32, 4, 5)
    assert (wide.width, wide.height, wide.town_count, wide.id) == (400, 200, 9, '400x200')
    assert WORLD_SIZES.parse('512x512').town_count == 12


@pytest.mark.parametrize('text', ['63x32', '64x31', '513x100', '100x513', '9999999999x40'])
def test_sizes_out_of_range_name_the_limits(text: str) -> None:
    with pytest.raises(ValueError, match='64x32 to 512x512'):
        WORLD_SIZES.parse(text)


@pytest.mark.parametrize('text', ['', 'gigantic', '100', '100x', '-100x40', '10.5x40', '\u0661\u0662\u0663x40'])
def test_unreadable_sizes_name_the_choices(text: str) -> None:
    with pytest.raises(ValueError, match='small, medium, large, huge or WIDTHxHEIGHT'):
        WORLD_SIZES.parse(text)


@pytest.mark.parametrize('raw', [None, [], {}, {'world_sizes': 3}, {'world_sizes': [4, {'id': 'x'}]}])
def test_missing_or_bad_presets_fall_back(raw: Any, tmp_path: Path) -> None:
    path = tmp_path / 'game.json'
    assert load_world_sizes(path).presets == FALLBACK_SIZES
    path.write_text(json.dumps(raw))
    assert load_world_sizes(path).presets == FALLBACK_SIZES


def test_unusable_presets_are_skipped(tmp_path: Path) -> None:
    good = {'id': 'one', 'name': 'One', 'width': 100, 'height': 50, 'town_count': 2, 'dungeon_count': 3}
    path = tmp_path / 'game.json'
    path.write_text(json.dumps({'world_sizes': [
        {**good, 'id': 'wide', 'width': 5000}, {**good, 'id': 'flag', 'height': True},
        {**good, 'id': 'bare', 'town_count': 0}, good, {**good, 'name': 'Again'}]}))
    sizes = load_world_sizes(path)
    assert [size.name for size in sizes.presets] == ['One'] and sizes.default.id == 'one'


def test_choice_config_keeps_the_other_settings() -> None:
    choice = WorldChoice(WORLD_SIZES.parse('huge'), -2, -1, 1, 2)
    assert choice.config(OverworldConfig(side_levels_min=2, side_levels_max=9)) == OverworldConfig(
        512, 384, 12, 5, 2, 9, sea_level=-2, temperature=-1, rainfall=1, ruggedness=2)


def test_options_remember_the_world(tmp_path: Path) -> None:
    path = str(tmp_path / 'o.json')
    choice = WorldChoice(WORLD_SIZES.parse('200x100'), sea_level=2, rainfall=-1)
    options.save_options(options.Options(world=choice), path)
    assert options.load_options(path).world == choice


@pytest.mark.parametrize('raw', [None, 7, [], {}, {'size': 5}, {'size': '9x9', 'sea_level': 3, 'rainfall': True}])
def test_bad_or_old_options_mean_the_default_world(raw: Any) -> None:
    assert options.Options.from_dict({'world': raw}).world == WorldChoice()
    assert options.Options.from_dict({}).world == WorldChoice()


def test_enter_accepts_the_remembered_world() -> None:
    choice = WorldChoice(WORLD_SIZES.parse('small'), temperature=1)
    options.save_options(options.Options(world=choice))
    assert pRoguelike.shape_world(_display(10)) == (choice, None)


def test_world_step_changes_and_remembers_every_setting() -> None:
    display = _display('1', '4', '2', '1', '3', '5', '4', '2', '5', '4', '6', '4242', 10, 10)
    choice, seed = pRoguelike.shape_world(display)
    assert choice == WorldChoice(WORLD_SIZES.parse('huge'), -2, 2, -1, 1) and seed == 4242
    assert options.load_options().world == choice
    # The seed belongs to one run only.
    assert pRoguelike.shape_world(_display(10)) == (choice, None)


def test_custom_size_explains_a_bad_entry_and_asks_again() -> None:
    display = _display('1', '5', '20x20', 10, *[curses.KEY_BACKSPACE] * 5, '200x90', 10, 10)
    choice, _ = pRoguelike.shape_world(display)
    assert (choice.size.width, choice.size.height) == (200, 90)
    shown = [str(call.args[2]) for call in display.addstr.call_args_list]
    assert 'World size must be 64x32 to 512x512.' in shown


def test_every_world_menu_line_fits_eighty_columns() -> None:
    display = _display('1', '5', 'x', 10, 10, *(key for i in range(2, 6) for key in (str(i), '1')), 10)
    pRoguelike.shape_world(display)
    assert max(len(str(call.args[2])) for call in display.addstr.call_args_list) < 79
    assert len(CLIMATE) == 4


def test_command_line_size_is_used_but_not_remembered() -> None:
    small, huge = WORLD_SIZES.parse('small'), WORLD_SIZES.parse('huge')
    options.save_options(options.Options(world=WorldChoice(small)))
    choice, _ = pRoguelike.shape_world(_display('2', '5', 10), huge)
    assert choice == WorldChoice(huge, sea_level=2)
    assert options.load_options().world == WorldChoice(small, sea_level=2)


def test_world_size_argument(capsys: Any) -> None:
    with patch.object(pRoguelike, 'run_graphics', return_value=None) as graphics, \
            patch.object(pRoguelike.paths, 'import_legacy_files', return_value=[]):
        pRoguelike.run_game(['--world-size', '300x100'])
    assert graphics.call_args.args[3] == WORLD_SIZES.parse('300x100')
    with pytest.raises(SystemExit) as stop:
        pRoguelike.run_game(['--world-size', '10x10'])
    assert stop.value.code == 2 and '64x32 to 512x512' in capsys.readouterr().err


@pytest.mark.parametrize('menu_choice', ['1', '5'])
def test_both_kinds_of_new_run_use_the_world_step(menu_choice: str) -> None:
    display = _display(menu_choice, '1', '1', '6', '777', 10, 10)
    character = pRoguelike.generate_random_character()
    with patch.object(pRoguelike, 'character_creation', return_value=character), \
            patch.object(pRoguelike, '_run_main_loop', return_value=False) as play:
        pRoguelike.main_menu(display)
    game: Game = play.call_args.args[1]
    assert (game.width, game.height, game.seed) == (140, 40, 777)
    assert 'Shaping the world...' in [str(call.args[2]) for call in display.addstr.call_args_list]


def test_esc_keeps_a_setting() -> None:
    choice = WorldChoice(WORLD_SIZES.parse('large'), rainfall=2)
    options.save_options(options.Options(world=choice))
    assert pRoguelike.shape_world(_display('1', 27, '4', 27, '1', '5', 10, 10)) == (choice, None)


@pytest.mark.parametrize('name', ['small', 'medium', 'large', 'huge', '64x32', '512x32', '64x512'])
def test_a_run_at_every_size_travels_saves_and_loads(name: str) -> None:
    size = WORLD_SIZES.parse(name)
    base = load_game_config().overworld
    game = Game(24, 80, None, seed=11, world_config=WorldChoice(size).config(base))
    game.world = replace(game.world, encounter_chances={})
    assert (game.width, game.height) == (size.width, size.height)
    kinds = [site.kind for site in game.world.locations.values()]
    assert (kinds.count('town'), kinds.count('dungeon')) == (size.town_count, 5)

    def reload() -> Game:
        SaveManager().save_game(game, 1)
        loaded = Game.create_minimal(24, 80, None)
        SaveManager().load_game(loaded, 1)
        assert loaded.world == game.world and loaded.map == game.map
        assert (loaded.visible, loaded.explored) == (game.visible, game.explored)
        return loaded

    crypt = game.world.locations[game.world.primary_dungeon]
    path = game.find_path(game.world.start, crypt.position, avoid_other_locations=True)
    assert path is not None and len(path) > 2
    for x, y in path[1:3]:
        game.player_move_or_attack(x - game.player.x, y - game.player.y)
    assert game.in_overworld
    game = reload()
    assert (game.player.x, game.player.y) == path[2]
    game.walk_to(*crypt.position)
    assert not game.in_overworld and game.dungeon_id == crypt.id
    game = reload()
    game.leave_location()
    assert (game.player.x, game.player.y) == crypt.position

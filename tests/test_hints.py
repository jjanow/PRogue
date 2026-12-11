"""Tutorial hints (classes/hints.py)."""
from __future__ import annotations

from unittest.mock import MagicMock

from classes.game import Game
from classes.hints import HINT_PREFIX, HINTS, check_hints, due_hint
from classes.keybindings_loader import load_keybindings
from classes.options import Options, load_options


def test_every_hint_fits_one_message_line() -> None:
    kb = load_keybindings()
    for hint in HINTS:
        assert len(HINT_PREFIX + hint.text(kb)) <= 79, hint.id


def test_hint_ids_are_unique() -> None:
    ids = [h.id for h in HINTS]
    assert len(set(ids)) == len(ids)


def test_welcome_comes_first_and_shows_once(minimal_game: Game) -> None:
    text = check_hints(minimal_game)
    assert text is not None and "for the commands" in text
    assert minimal_game.messages[-1] == text
    assert 'welcome' in minimal_game.options.seen_hints
    assert check_hints(minimal_game) != text


def test_one_hint_per_call(minimal_game: Game) -> None:
    minimal_game.player.health = 1  # hurt applies too
    check_hints(minimal_game)
    assert minimal_game.options.seen_hints == {'welcome'}
    check_hints(minimal_game)
    assert minimal_game.options.seen_hints == {'welcome', 'hurt'}


def test_seen_hints_are_saved_to_the_options_file(minimal_game: Game) -> None:
    check_hints(minimal_game)
    assert 'welcome' in load_options().seen_hints


def test_no_hints_when_turned_off(minimal_game: Game) -> None:
    minimal_game.options = Options(tutorial_hints=False)
    before = len(minimal_game.messages)
    assert check_hints(minimal_game) is None
    assert len(minimal_game.messages) == before


def test_no_hints_while_the_borg_plays(minimal_game: Game) -> None:
    minimal_game.borg = MagicMock()
    assert check_hints(minimal_game) is None


def test_nothing_due_once_everything_applicable_was_shown(minimal_game: Game) -> None:
    minimal_game.options.seen_hints = {h.id for h in HINTS}
    assert due_hint(minimal_game) is None
    assert check_hints(minimal_game) is None


def test_item_hint_applies_on_an_item(minimal_game: Game) -> None:
    from classes.item_loader import all_consumables
    minimal_game.options.seen_hints = {h.id for h in HINTS} - {'item_here'}
    assert due_hint(minimal_game) is None
    minimal_game.place_on_floor(all_consumables[0], minimal_game.player.x, minimal_game.player.y)
    hint = due_hint(minimal_game)
    assert hint is not None and hint.id == 'item_here'

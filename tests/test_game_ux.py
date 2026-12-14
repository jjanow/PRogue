"""Game-level UX: yes/no prompts for dangerous actions, examine, fire with no target,
the options and help screens (classes/game.py, input_handler.py, renderer.py)."""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes.entity import Entity
from classes.game import Game
from classes.item_loader import all_ammo, all_consumables, create_ammo
from classes.options import load_options
from classes.spell_system import SPELLS, apply_starting_magic

HUNGER = {'Normal': 100, 'Hungry': 250, 'Weak': 320, 'Fainting': 360, 'Starving': 450}


def _goblin(x: int, y: int) -> Entity:
    e = Entity(x, y, 'g', 'Goblin', 20, 0, 0)
    e.max_health = 20
    return e


def _see_all(game: Game) -> None:
    for grid in (game.visible, game.explored):
        for row in grid:
            row[:] = [True] * len(row)


# --- going down while starving -------------------------------------------------

@pytest.fixture
def on_stairs(minimal_game: Game) -> Game:
    minimal_game.player.x, minimal_game.player.y = minimal_game.stairs_x, minimal_game.stairs_y  # type: ignore[assignment]
    return minimal_game


@pytest.mark.parametrize("state,asks", [
    ('Normal', False), ('Hungry', False), ('Weak', True), ('Fainting', True), ('Starving', True),
])
def test_descent_warning_by_hunger(minimal_game: Game, state: str, asks: bool) -> None:
    minimal_game.player.status_comp.hunger = HUNGER[state]
    assert minimal_game.player.hunger_state_name == state
    assert (minimal_game.descent_warning() is not None) == asks


def test_starving_descent_asks_and_y_goes_down(on_stairs: Game) -> None:
    on_stairs.player.status_comp.hunger = HUNGER['Weak']
    with patch.object(on_stairs, 'next_level') as down, patch.object(on_stairs, 'process_turn') as turn:
        on_stairs.handle_input(ord('>'))
        assert on_stairs.confirm_prompt is not None and not down.called and not turn.called
        assert on_stairs.messages[-1].endswith("(y/n)")
        on_stairs.handle_input(ord('y'))
    assert down.called and turn.call_count == 1
    assert on_stairs.confirm_prompt is None


def test_starving_descent_any_other_key_cancels(on_stairs: Game) -> None:
    on_stairs.player.status_comp.hunger = HUNGER['Starving']
    with patch.object(on_stairs, 'next_level') as down, patch.object(on_stairs, 'process_turn') as turn:
        on_stairs.handle_input(ord('>'))
        on_stairs.handle_input(ord('j'))  # not a move: the prompt eats the key
    assert not down.called and not turn.called
    assert on_stairs.messages[-1] == "Never mind."
    assert (on_stairs.player.x, on_stairs.player.y) == (on_stairs.stairs_x, on_stairs.stairs_y)


def test_fed_descent_does_not_ask(on_stairs: Game) -> None:
    with patch.object(on_stairs, 'next_level') as down, patch.object(on_stairs, 'process_turn') as turn:
        on_stairs.handle_input(ord('>'))
    assert down.called and turn.call_count == 1 and on_stairs.confirm_prompt is None


def test_starving_off_the_stairs_does_not_ask(minimal_game: Game) -> None:
    minimal_game.player.status_comp.hunger = HUNGER['Weak']
    with patch.object(minimal_game, 'process_turn'):
        minimal_game.handle_input(ord('>'))
    assert minimal_game.confirm_prompt is None


# --- unknown fountains -----------------------------------------------------------

@pytest.fixture
def at_fountain(minimal_game: Game) -> Game:
    minimal_game.map[minimal_game.player.y][minimal_game.player.x] = '~'
    minimal_game.items = []
    return minimal_game


def test_unknown_fountain_asks_before_drinking(at_fountain: Game) -> None:
    assert at_fountain.fountain_warning() is not None
    with patch('classes.features.quaff_fountain') as drink, patch.object(at_fountain, 'process_turn'):
        at_fountain.handle_input(ord(','))
        assert at_fountain.confirm_prompt is not None and not drink.called
        at_fountain.handle_input(ord('y'))
    assert drink.called


def test_unknown_fountain_n_cancels(at_fountain: Game) -> None:
    with patch('classes.features.quaff_fountain') as drink, patch.object(at_fountain, 'process_turn') as turn:
        at_fountain.handle_input(ord(','))
        at_fountain.handle_input(ord('n'))
    assert not drink.called and not turn.called


def test_fountain_already_drunk_from_does_not_ask(at_fountain: Game) -> None:
    with patch.object(at_fountain, 'process_turn'):
        at_fountain.handle_input(ord(','))
        at_fountain.handle_input(ord('y'))
    # Still flowing (its state is now known) or dried up (no fountain): no question either way.
    assert at_fountain.fountain_warning() is None


def test_no_fountain_no_question(minimal_game: Game) -> None:
    assert minimal_game.fountain_warning() is None


def test_an_item_on_the_fountain_is_picked_up_without_asking(at_fountain: Game) -> None:
    potion = all_consumables[0]
    at_fountain.place_on_floor(potion, at_fountain.player.x, at_fountain.player.y)
    with patch.object(at_fountain, 'process_turn'):
        at_fountain.handle_input(ord(','))
    assert at_fountain.confirm_prompt is None and potion not in at_fountain.items


# --- a ball spell over the caster ------------------------------------------------------

@pytest.fixture
def mage(minimal_game: Game) -> Game:
    apply_starting_magic(minimal_game.player, ['fireball', 'magic_missile'])
    minimal_game.player.max_mana = minimal_game.player.mana = 50
    minimal_game.enemies = []
    return minimal_game


def test_fireball_next_to_the_caster_asks(mage: Game) -> None:
    goblin = _goblin(mage.player.x + 1, mage.player.y)
    mage.enemies = [goblin]
    assert mage.ball_blast_warning(SPELLS['fireball'], (goblin.x, goblin.y)) is not None


def test_fireball_far_away_does_not_ask(mage: Game) -> None:
    goblin = _goblin(mage.player.x + 5, mage.player.y)
    mage.enemies = [goblin]
    assert mage.ball_blast_warning(SPELLS['fireball'], (goblin.x, goblin.y)) is None


def test_ball_bursting_on_a_creature_in_the_way_asks(mage: Game) -> None:
    # Aimed far, but the ball bursts on the adjacent goblin first.
    mage.enemies = [_goblin(mage.player.x + 1, mage.player.y)]
    assert mage.ball_blast_warning(SPELLS['fireball'], (mage.player.x + 6, mage.player.y)) is not None


def test_bolts_never_ask(mage: Game) -> None:
    mage.enemies = [_goblin(mage.player.x + 1, mage.player.y)]
    assert mage.ball_blast_warning(SPELLS['magic_missile'], (mage.player.x + 1, mage.player.y)) is None


def test_cast_over_self_n_keeps_the_mana(mage: Game) -> None:
    mage.enemies = [_goblin(mage.player.x + 1, mage.player.y)]
    mage._cast_at(SPELLS['fireball'], mage.player.x + 1, mage.player.y)  # pyright: ignore[reportPrivateUsage]
    mage.handle_input(ord('n'))
    assert mage.player.mana == 50


def test_borg_turn_clears_a_waiting_prompt(minimal_game: Game) -> None:
    minimal_game.ask_confirm("Really?", MagicMock())
    minimal_game.borg = MagicMock()
    minimal_game.borg.play_turn.return_value = None
    minimal_game.borg_turn()
    assert minimal_game.confirm_prompt is None


# --- fire with no target ----------------------------------------------------------

def test_fire_with_no_monster_in_sight_says_so(minimal_game: Game) -> None:
    launcher = minimal_game.create_specific_item('missile weapon')
    assert launcher is not None
    minimal_game.player.add_item(launcher)
    minimal_game.player.equip_item(launcher)  # type: ignore[arg-type]
    ammo = create_ammo(next(a for a in all_ammo if a.ammo_type == launcher.launches), 10)  # type: ignore[attr-defined]
    minimal_game.player.add_item(ammo, 10)
    minimal_game.enemies = []
    _see_all(minimal_game)
    minimal_game.start_fire()
    assert not minimal_game.targeting_mode
    assert minimal_game.messages[-1] == "No target in sight."
    minimal_game.enemies = [_goblin(minimal_game.player.x + 3, minimal_game.player.y)]
    minimal_game.start_fire()
    assert minimal_game.targeting_mode


# --- examine -----------------------------------------------------------------------

def test_examine_from_the_map_opens_the_inventory_to_pick(minimal_game: Game) -> None:
    minimal_game.handle_input(ord('I'))
    assert minimal_game.inventory_mode and minimal_game.examine_mode
    minimal_game.handle_input(ord('a'))
    first = minimal_game.player.get_inventory_items()[0][0]
    assert minimal_game.examined_item is first
    lines = minimal_game.renderer.examine_lines()
    assert lines[0].startswith(minimal_game.item_name(first))
    minimal_game.handle_input(ord('x'))  # any key goes back to the inventory
    assert minimal_game.examined_item is None and minimal_game.inventory_mode


def test_examine_does_not_use_the_item(minimal_game: Game) -> None:
    items_before = dict(minimal_game.player.inventory)
    minimal_game.handle_input(ord('i'))
    minimal_game.handle_input(ord('I'))
    minimal_game.handle_input(ord('a'))
    minimal_game.handle_input(27)
    assert dict(minimal_game.player.inventory) == items_before


def test_inventory_esc_leaves_examine_mode(minimal_game: Game) -> None:
    minimal_game.handle_input(ord('I'))
    minimal_game.handle_input(27)
    assert not minimal_game.inventory_mode and not minimal_game.examine_mode


def test_examine_with_an_empty_pack(minimal_game: Game) -> None:
    minimal_game.player.inventory.clear()
    minimal_game.start_examine()
    assert not minimal_game.inventory_mode
    assert minimal_game.messages[-1] == "You are carrying nothing."


def test_inventory_header_names_the_examine_key(minimal_game: Game) -> None:
    assert "I: examine" in minimal_game.renderer.inventory_header()
    minimal_game.examine_mode = True
    assert minimal_game.renderer.inventory_header().startswith("Examine which item?")


# --- options and help screens --------------------------------------------------------

def test_options_letters_toggle_and_save(minimal_game: Game) -> None:
    minimal_game.options_mode = True
    minimal_game.handle_input(ord('b'))
    assert not minimal_game.options.auto_pickup_ammo
    assert minimal_game.messages[-1] == "Auto-pickup ammo: off."
    assert not load_options().auto_pickup_ammo
    assert "b) Auto-pickup ammo: off" in minimal_game.renderer.options_lines()


def test_options_toggle_dungeon_regeneration(minimal_game: Game) -> None:
    minimal_game.handle_input(ord('='))
    assert "g) Regenerate levels on entry: off" in minimal_game.renderer.options_lines()
    minimal_game.handle_input(ord('g'))
    assert minimal_game.options.regenerate_levels and load_options().regenerate_levels
    assert "g) Regenerate levels on entry: on" in minimal_game.renderer.options_lines()
    minimal_game.handle_input(ord('g'))
    assert not minimal_game.options.regenerate_levels and not load_options().regenerate_levels


def test_options_walking_speed_prompt_sets_and_saves(minimal_game: Game) -> None:
    minimal_game.options_mode = True
    for key in (ord('e'), ord('4'), ord('2'), 10):
        minimal_game.handle_input(key)
    assert minimal_game.walk_speed == 42
    assert minimal_game.speed_field is None
    assert load_options().walk_speed == 42
    assert "Walking speed: 42 ms." in minimal_game.renderer.options_lines()
    assert minimal_game.options_mode


def test_options_borg_speed_prompt_and_cancel(minimal_game: Game) -> None:
    minimal_game.options_mode = True
    minimal_game.handle_input(ord('f'))
    assert minimal_game.speed_field == 'borg_speed'
    assert any(line.startswith("Borg speed in ms") for line in minimal_game.renderer.options_lines())
    for key in (ord('9'), 127, ord('1'), ord('5'), 10):
        minimal_game.handle_input(key)
    assert minimal_game.options.borg_speed == 15
    minimal_game.handle_input(ord('f'))
    minimal_game.handle_input(ord('7'))
    minimal_game.handle_input(27)  # cancels the prompt, keeps the screen open
    assert minimal_game.options.borg_speed == 15
    assert minimal_game.options_mode and minimal_game.speed_field is None


def test_options_speed_out_of_range_is_refused(minimal_game: Game) -> None:
    minimal_game.options_mode = True
    for key in (ord('e'), ord('2'), ord('0'), ord('0'), ord('0'), 10):
        minimal_game.handle_input(key)
    assert minimal_game.walk_speed == 5
    assert minimal_game.options_status == "Walking speed must be 0-1000 ms."


def test_options_lines_list_both_speeds(minimal_game: Game) -> None:
    lines = minimal_game.renderer.options_lines()
    assert any(line.startswith("e) Walking speed: 5 ms") for line in lines)
    assert any(line.startswith("f) Borg speed: 40 ms") for line in lines)


def test_help_screen_uses_the_loaded_bindings(minimal_game: Game) -> None:
    lines = minimal_game.renderer.help_screen_lines(80)
    text = "\n".join(lines)
    assert "Auto-explore: z" in text and "Examine an item in the pack: I" in text
    assert all(len(line) < 80 for line in lines)
    narrow = minimal_game.renderer.help_screen_lines(40)
    assert len(narrow) > len(lines)  # one column


def test_drop_key_comes_from_the_bindings(minimal_game: Game) -> None:
    minimal_game.handle_input(ord('d'))
    assert minimal_game.drop_mode


# --- the blast warning matches what the cast does ------------------------------

@pytest.mark.parametrize("goblin_dx,goblin_dy,aim_dx,aim_dy", [
    (1, 0, 1, 0), (2, 0, 2, 0), (3, 0, 3, 0), (2, 1, 2, 1), (1, 0, 5, 0), (4, 0, 6, 0),
    (0, 2, 0, 2), (1, 1, 4, 1), (5, 0, 5, 0), (2, -1, 2, -1),
])
def test_blast_warning_matches_the_cast(
        mage: Game, goblin_dx: int, goblin_dy: int, aim_dx: int, aim_dy: int) -> None:
    from classes.spell_system import cast as resolve_cast
    p = mage.player
    goblin = _goblin(p.x + goblin_dx, p.y + goblin_dy)
    goblin.health = goblin.max_health = 500  # survives, so the hit list is the whole burst
    mage.enemies = [goblin]
    aim = (p.x + aim_dx, p.y + aim_dy)
    warned = mage.ball_blast_warning(SPELLS['fireball'], aim) is not None
    p.health = p.max_health = 10_000
    result = resolve_cast(p, SPELLS['fireball'], aim, mage.map, [p, *mage.enemies], [], player=p)
    assert result is not None
    assert warned == (p in result.hits)


# --- drawing with a mock screen ---------------------------------------------------

def _screen() -> MagicMock:
    screen = MagicMock()
    screen.getmaxyx.return_value = (30, 100)
    screen.inch.return_value = ord('g')
    return screen


def test_draw_colours_a_wounded_monster_by_health(minimal_game: Game) -> None:
    from classes.targeting import HEALTH_RED
    goblin = _goblin(minimal_game.player.x + 2, minimal_game.player.y)
    goblin.health = 3
    minimal_game.enemies = [goblin]
    _see_all(minimal_game)
    screen = _screen()
    with patch('curses.color_pair', side_effect=lambda n: n * 256):  # pyright: ignore[reportUnknownLambdaType]
        minimal_game.renderer.draw(screen)
        glyphs = [c.args for c in screen.addch.call_args_list if c.args[2] == 'g']
        assert glyphs and glyphs[0][3] & (HEALTH_RED * 256)
        minimal_game.start_targeting("Fire", lambda x, y: None)
        minimal_game.renderer.draw(screen)


def test_draw_shows_a_more_page_and_examine_screen(minimal_game: Game) -> None:
    from classes.message_log import MORE_MARKER
    screen = _screen()
    minimal_game.renderer.more_page = ["one", "two", MORE_MARKER]
    with patch('curses.color_pair', return_value=0):
        minimal_game.renderer.draw(screen)
        texts = [c.args[2] for c in screen.addstr.call_args_list]
        assert MORE_MARKER in texts
        minimal_game.examined_item = minimal_game.player.get_inventory_items()[0][0]
        minimal_game.renderer.draw_examine(screen)
    texts = [c.args[2] for c in screen.addstr.call_args_list]
    assert any(t.startswith("Press any key") for t in texts)


def _main() -> Any:
    import importlib
    return importlib.import_module('pRoguelike')


def test_show_more_pages_and_resets(minimal_game: Game) -> None:
    game_main = _main()
    minimal_game.mark_messages_read()
    minimal_game.messages.extend([str(i) for i in range(9)])
    screen = _screen()
    screen.getch.side_effect = [ord(' '), ord(' '), ord(' ')]
    with patch('curses.color_pair', return_value=0), patch.object(minimal_game.renderer, 'draw') as draw:
        game_main._show_more(screen, minimal_game)
    assert draw.call_count == 3  # 9 lines: three pages of two, the last three stay
    assert minimal_game.renderer.more_page is None
    assert minimal_game.take_more_pages() == []


def test_show_more_esc_skips_and_other_keys_are_kept(minimal_game: Game) -> None:
    game_main = _main()
    screen = _screen()
    minimal_game.mark_messages_read()
    minimal_game.messages.extend([str(i) for i in range(9)])
    screen.getch.side_effect = [27]
    with patch.object(minimal_game.renderer, 'draw') as draw, patch('curses.ungetch') as unget:
        game_main._show_more(screen, minimal_game)
    assert draw.call_count == 1 and not unget.called
    minimal_game.messages.extend([str(i) for i in range(9)])
    screen.getch.side_effect = [ord('h')]
    with patch.object(minimal_game.renderer, 'draw'), patch('curses.ungetch') as unget:
        game_main._show_more(screen, minimal_game)
    unget.assert_called_once_with(ord('h'))
    assert minimal_game.renderer.more_page is None


def test_init_colours_sets_nine_pairs() -> None:
    game_main = _main()
    with patch('curses.start_color'), patch('curses.init_pair') as init_pair, \
            patch('curses.set_escdelay', create=True):
        game_main.init_colours()
    assert sorted(c.args[0] for c in init_pair.call_args_list) == list(range(1, 10))


def test_item_colour_marks_books() -> None:
    from classes.map_view import BOOK_COLOUR_PAIR, ITEM_COLOUR_PAIR, item_appearance
    book = next(c for c in all_consumables if c.material_type == 'book')
    potion = next(c for c in all_consumables if c.material_type == 'potion')
    assert item_appearance(book).colour_pair == BOOK_COLOUR_PAIR
    assert item_appearance(potion).colour_pair == ITEM_COLOUR_PAIR


# --- holding a movement key ------------------------------------------------------

def test_step_by_key_moves_without_disturbing_on_a_quiet_step(minimal_game: Game) -> None:
    minimal_game.allow_enemy_spawning = False
    x = minimal_game.player.x
    with patch.object(minimal_game, 'disturb') as disturb:
        minimal_game.step_by_key(1, 0)
    assert minimal_game.player.x == x + 1
    disturb.assert_not_called()


def test_step_by_key_disturbs_when_a_monster_comes_into_view(minimal_game: Game) -> None:
    minimal_game.allow_enemy_spawning = False
    goblin = _goblin(minimal_game.player.x + 3, minimal_game.player.y)
    seen = iter([[], [goblin]])
    with patch.object(minimal_game, 'seen_enemies', side_effect=lambda: next(seen)), \
            patch.object(minimal_game, 'disturb') as disturb:
        minimal_game.step_by_key(1, 0)
    disturb.assert_called_once()


def test_step_by_key_disturbs_when_hurt(minimal_game: Game) -> None:
    minimal_game.allow_enemy_spawning = False

    def hurt(dx: int, dy: int) -> None:
        minimal_game.player.health -= 1

    with patch.object(minimal_game, 'player_move_or_attack', side_effect=hurt), \
            patch.object(minimal_game, 'disturb') as disturb:
        minimal_game.step_by_key(1, 0)
    disturb.assert_called_once()


def test_held_keys_need_the_map_and_no_prompt(minimal_game: Game) -> None:
    assert minimal_game.held_keys_allowed()
    minimal_game.inventory_mode = True
    assert not minimal_game.held_keys_allowed()
    minimal_game.inventory_mode = False
    minimal_game.ask_confirm('Really?', lambda: None)
    assert not minimal_game.held_keys_allowed()


def test_terminal_disturb_flushes_typed_ahead_keys() -> None:
    from classes.display import TerminalDisplay
    with patch('classes.display.curses.flushinp') as flush:
        TerminalDisplay(MagicMock()).disturb()
    flush.assert_called_once()

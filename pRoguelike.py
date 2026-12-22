from __future__ import annotations
import argparse
import os

try:
    import curses
    from curses import wrapper
except ImportError as exc:
    if os.name == 'nt':
        raise ImportError(
            "The 'windows-curses' package is required on Windows. Install it with 'pip install windows-curses'."
        ) from exc
    raise
import sys
import traceback
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from textwrap import wrap
from typing import Any

# Reduce the delay for detecting an isolated ESC key press.
os.environ.setdefault("ESCDELAY", "25")

# Put this file's directory first on the path so 'classes' (and the data/ next to it)
# resolve here, in a checkout and in an installed copy alike.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from classes import backgrounds, bonuses, data_packs, mods_menu, paths
from classes import rng as random

from classes.display import CLOSE_WINDOW, NO_KEY, TEXT_INPUT_BASE, Display, Screen, TerminalDisplay, as_display
from classes.ecs import STAT_NAMES
from classes.game import Game
from classes.game_config import load_game_config
from classes.hints import check_hints
from classes.options import load_options, save_options
from classes.race_loader import Race, all_races
from classes.spell_system import apply_starting_magic
from classes.skill_system import SETTINGS as SKILL_SETTINGS, SKILL_CONFIG, apply_starting_skills
from classes.class_loader import (
    CLASS_CONFIG,
    CharacterClass,
    all_classes,
    apply_class,
    apply_class_bonuses,
    free_pick_options,
    get_class,
    random_free_picks,
)
from classes.save_manager import EMERGENCY_SLOT, SaveManager, SaveInfo
from classes.renderer import draw_safely, terminal_too_small
from classes.world_settings import CLIMATE, WORLD_SIZES, WorldChoice, WorldSize

ENTER_KEYS = (10, 13, curses.KEY_ENTER)

class MenuClosed(Exception):
    """The window was closed outside an active run."""


def draw_menu(screen: Screen, lines: list[str], page: int = 0) -> None:
    screen.clear()
    height, width = screen.getmaxyx()
    capacity = height - 2
    if len(lines) > height:
        end = len(lines) - 2
        page = min(page, end // capacity)
        start = 1 + page * capacity
        lines = [lines[0], *lines[start:start + capacity]]
        screen.addstr(height - 1, 0, "Page Up / Page Down to scroll"[:width - 1])
    for row, line in enumerate(lines):
        screen.addstr(row, 0, line[:width - 1])
    screen.refresh()


def menu_key(display: Display, lines: list[str]) -> int:
    """Draw a menu and read a key, scrolling long menus without changing their shortcuts."""
    page = 0
    while True:
        rows, _ = display.getmaxyx()
        draw_safely(display, lambda screen: draw_menu(screen, lines, page))
        key = display.read_key()
        if key == CLOSE_WINDOW:
            raise MenuClosed
        if key == curses.KEY_RESIZE:
            display.resize()
        elif not terminal_too_small(display):
            if len(lines) > rows and key in (curses.KEY_PPAGE, curses.KEY_NPAGE):
                last = (len(lines) - 2) // (rows - 2)
                page = max(0, min(last, page + (1 if key == curses.KEY_NPAGE else -1)))
            else:
                return key


def menu_text(display: Display, title: str, prompt: str) -> str:
    """Enter a name, gender or seed in either display."""
    value = ""
    while True:
        _, width = display.getmaxyx()
        tail = max(0, width - len(prompt) - 2)
        lines = [title, "", f"{prompt}{value[-tail:] if tail else ''}_"]
        draw_safely(display, lambda screen: draw_menu(screen, lines))
        key = display.read_key(text=True)
        if key == CLOSE_WINDOW:
            raise MenuClosed
        if key == curses.KEY_RESIZE:
            display.resize()
        elif not terminal_too_small(display):
            if key in ENTER_KEYS:
                return value
            if key in (8, 127, curses.KEY_BACKSPACE):
                value = value[:-1]
            elif key >= TEXT_INPUT_BASE:
                value += chr(key - TEXT_INPUT_BASE)


def choose_option(display: Display, prompt: str, options: list[str], keep: int | None = None) -> int:
    """The index of the option picked by number; Esc returns ``keep`` when one is given."""
    lines = [prompt, "", *(f"  {idx}) {name}" for idx, name in enumerate(options, 1))]
    while True:
        key = menu_key(display, lines)
        if key == 27 and keep is not None:
            return keep
        choice = key - ord('1')
        if 0 <= choice < len(options):
            return choice


def point_buy(
    display: Display,
    stats: dict[str, int],
    bonuses: dict[str, int],
    remaining: int = 20,
) -> dict[str, int]:
    attributes = list(stats)
    selected = 0
    while True:
        lines = ["Point Buy - Arrows adjust, Enter accepts"]
        for idx, attr in enumerate(attributes):
            marker = "->" if idx == selected else "  "
            base = stats[attr]
            bonus = bonuses.get(attr, 0)
            total = max(1, base + bonus)
            lines.append(f"{marker} {attr.title():<12}: {base:2d} {bonus:+2d} = {total:2d}")
        lines.append(f"Remaining points: {remaining}")
        key = menu_key(display, lines)
        attr = attributes[selected]
        if key == curses.KEY_UP:
            selected = (selected - 1) % len(attributes)
        elif key == curses.KEY_DOWN:
            selected = (selected + 1) % len(attributes)
        elif key == curses.KEY_RIGHT and remaining > 0 and stats[attr] < 20:
            stats[attr] += 1
            remaining -= 1
        elif key == curses.KEY_LEFT and stats[attr] > 1:
            stats[attr] -= 1
            remaining += 1
        elif key in ENTER_KEYS:
            return stats


def choose_free_skills(display: Display, cls: CharacterClass, background_id: str = '') -> list[str]:
    """Pick extra skills with letter keys from the ones the class does not start with."""
    names = free_pick_options(cls)
    picks = min(CLASS_CONFIG.free_skill_picks, len(names))
    chosen: list[str] = []
    background = backgrounds.BACKGROUNDS.get(background_id)
    while picks > 0:
        class_skills = ", ".join(f"{name} {value}" for name, value in cls.skill_values.items())
        lines = [
            f"{cls.name} skills: {class_skills}",
            *([f"{background.name}: " + ', '.join(f"{name} +{value}" for name, value in background.skills.items())]
              if background is not None else []),
            f"Choose {picks} more at {SKILL_SETTINGS.starting_value}. Letters toggle, Enter accepts.",
            f"Chosen: {len(chosen)}/{picks}",
        ]
        for idx, name in enumerate(names):
            mark = "*" if name in chosen else " "
            desc = SKILL_CONFIG.skills[name].description
            lines.append(f"  {chr(97 + idx)}) [{mark}] {name:<15} {desc}")
        key = menu_key(display, lines)
        if key in ENTER_KEYS and len(chosen) == picks:
            break
        index = letter_index(key, len(names))
        if index is not None:
            name = names[index]
            if name in chosen:
                chosen.remove(name)
            elif len(chosen) < picks:
                chosen.append(name)
    return chosen


def letter_index(key: int, count: int) -> int | None:
    """Which of ``count`` lettered lines ``key`` picks, in either case."""
    if ord('A') <= key <= ord('Z'):
        key += ord('a') - ord('A')
    index = key - ord('a')
    return index if 0 <= index < count else None


def _indented(display: Display, text: str, indent: int) -> list[str]:
    return wrap(text, max(20, display.getmaxyx()[1] - 1), initial_indent=' ' * indent, subsequent_indent=' ' * (indent + 2))


def choose_background(display: Display) -> str:
    """The ID of the background picked by letter: what each starts with and whom it knows in town."""
    options = list(backgrounds.BACKGROUNDS.values())
    lines = ["Choose Background"]
    for idx, background in enumerate(options):
        knows = f". Knows {background.contact.npc}" if background.contact is not None else ""
        lines += [f"  {chr(97 + idx)}) {background.name:<14} {background.description}",
                  *_indented(display, f"{background.summary()}{knows}", 5)]
    while True:
        index = letter_index(menu_key(display, lines), len(options))
        if index is not None:
            return options[index].id


def choose_traits(display: Display) -> list[str]:
    """The IDs of up to ``MAX_TRAITS`` traits; none is fine."""
    options = list(backgrounds.TRAITS.values())
    chosen: list[str] = []
    while True:
        lines = [f"Choose up to {backgrounds.MAX_TRAITS} traits, or none. Letters toggle, Enter accepts.",
                 f"Chosen: {len(chosen)}/{backgrounds.MAX_TRAITS}"]
        for idx, trait in enumerate(options):
            good, bad = bonuses.describe_all(trait.modifiers)
            lines += [f"  {chr(97 + idx)}) [{'*' if trait.id in chosen else ' '}] {trait.name:<13} {trait.description}",
                      *_indented(display, '; but '.join(part for part in (good, bad) if part), 9)]
        key = menu_key(display, lines)
        if key in ENTER_KEYS:
            return chosen
        index = letter_index(key, len(options))
        if index is None:
            continue
        trait_id = options[index].id
        if trait_id in chosen:
            chosen.remove(trait_id)
        elif len(chosen) < backgrounds.MAX_TRAITS:
            chosen.append(trait_id)


def combined_bonuses(race: Race, cls: CharacterClass) -> dict[str, int]:
    """Race plus class stat bonuses."""
    bonuses = dict(race.bonuses)
    for stat, bonus in cls.bonuses.items():
        bonuses[stat] = bonuses.get(stat, 0) + bonus
    return bonuses


def character_creation(display: Display) -> dict[str, Any]:
    """Use the same character creation flow in the terminal and window."""
    name = menu_text(display, "Character Creation", "Name: ")
    gender = menu_text(display, "Character Creation", "Gender: ")
    sexes = ["Male", "Female", "Other"]
    sex = sexes[choose_option(display, "Choose Sex", sexes)]
    race = all_races[choose_option(display, "Choose Race", [race.name for race in all_races])]
    cls = all_classes[choose_option(display, "Choose Class", [f"{c.name:<8} {c.description}" for c in all_classes])]
    background = choose_background(display)
    stat_bonuses = combined_bonuses(race, cls)

    methods = ["Choose stat generation", "", "  r) Random roll", "  p) Point buy"]
    while (method := menu_key(display, methods)) not in map(ord, "rRpP"):
        pass

    if method in (ord('p'), ord('P')):
        base_stats = point_buy(display, dict.fromkeys(STAT_NAMES, 10), stat_bonuses)
    else:
        while True:
            base_stats = {attr: random.randint(1, 20) for attr in STAT_NAMES}
            lines = ["Rolled stats (base + race and class bonus = total)"]
            for attr, base in base_stats.items():
                bonus = stat_bonuses.get(attr, 0)
                total = max(1, base + bonus)
                lines.append(f"  {attr.title():<12}: {base:2d} {bonus:+2d} = {total:2d}")
            lines.append("Press r to reroll or another key to accept")
            if menu_key(display, lines) not in (ord('r'), ord('R')):
                break

    skills = choose_free_skills(display, cls, background)
    traits = choose_traits(display)
    return {
        "name": name,
        "gender": gender,
        "sex": sex,
        "race": race.name,
        "class": cls.name,
        "stats": {attr: max(1, base + stat_bonuses.get(attr, 0)) for attr, base in base_stats.items()},
        "skills": skills,
        "background": background,
        "traits": traits,
    }


def choose_world_size(display: Display, current: WorldSize) -> WorldSize:
    """A preset, or a typed width and height; Esc or a blank size keeps ``current``."""
    options = [*(size.label() for size in WORLD_SIZES.presets), "Custom"]
    choice = choose_option(display, "World Size", options, keep=-1)
    if choice < 0:
        return current
    if choice < len(WORLD_SIZES.presets):
        return WORLD_SIZES.presets[choice]
    title = "Custom World Size"
    while True:
        text = menu_text(display, title, "Width x height, such as 200x120: ")
        if not text.strip():
            return current
        try:
            return WORLD_SIZES.parse(text)
        except ValueError as error:
            title = str(error)


def shape_world(display: Display, world_size: WorldSize | None = None) -> tuple[WorldChoice, int | None]:
    """The World step of a new run: the size, the climate and the run's seed (None: a random one).

    It starts from the last choice, which Enter accepts, and remembers the new one.
    ``world_size`` (``--world-size``) replaces the remembered size without being remembered."""
    options = load_options()
    remembered = options.world
    choice = remembered if world_size is None else replace(remembered, size=world_size)
    size_chosen = False
    seed: int | None = None
    while True:
        rows = [("Size", choice.size.label()),
                *((label, levels[choice.level(setting) + 2]) for setting, label, levels in CLIMATE),
                ("Seed", "random" if seed is None else str(seed))]
        key = menu_key(display, ["World - Enter accepts, a number changes a setting", "",
                                 *(f"  {idx}) {label:<12} {value}" for idx, (label, value) in enumerate(rows, 1))])
        if key in ENTER_KEYS:
            break
        index = key - ord('1')
        if index == 0:
            size = choose_world_size(display, choice.size)
            size_chosen = size_chosen or size != choice.size
            choice = replace(choice, size=size)
        elif 1 <= index <= len(CLIMATE):
            setting, label, levels = CLIMATE[index - 1]
            choice = choice.with_level(setting, choose_option(
                display, label, list(levels), keep=choice.level(setting) + 2) - 2)
        elif index == len(CLIMATE) + 1:
            seed = random.parse_seed(menu_text(
                display, "The same seed, world and character give the same dungeon.",
                "Seed (blank for a random one): ",
            ))
    keep = choice if world_size is None or size_chosen else replace(choice, size=remembered.size)
    if keep != remembered:
        options.world = keep
        save_options(options)
    return choice, seed


# Keys that turn a "more" page; Esc skips the rest. Any other key also skips the rest and
# is kept for the game (a key that interrupted a walk, or one typed ahead).
MORE_KEYS = (ord(' '), 10, 13, curses.KEY_ENTER)


def _show_more(stdscr: Screen, game: Game) -> None:
    """Page through new messages without losing the next gameplay key."""
    display = as_display(stdscr)
    pages = game.take_more_pages()
    try:
        for page in pages:
            game.renderer.more_page = page
            while True:
                draw_safely(stdscr, game.renderer.draw)
                key = display.read_key()
                if key != curses.KEY_RESIZE:
                    break
                display.resize()
                if terminal_too_small(display):
                    return
            if key in MORE_KEYS:
                continue
            if key not in (27, NO_KEY):
                display.put_back(key)
            break
    finally:
        game.renderer.more_page = None


def _draw_screen(stdscr: Screen, game: Game) -> None:
    """Draw the screen for the current mode (the map unless a menu or screen is open)."""
    if game.player.stats.pending_stat_levels and game.borg is None:
        game.renderer.draw_level_stats(stdscr)
    elif game.message_log_mode:
        game.renderer.draw_message_log(stdscr)
    elif game.character_stats_mode:
        game.renderer.draw_character_stats_screen(stdscr)
    elif game.examined_item is not None:
        game.renderer.draw_examine(stdscr)
    elif game.inventory_mode or game.drop_mode:
        game.renderer.draw_inventory(stdscr)
    elif game.backpack_mode:
        game.renderer.draw_backpack(stdscr)
    elif game.throw_mode:
        game.renderer.draw_drop_interface(stdscr, "Throw which item?")
    elif game.shop_mode:
        game.renderer.draw_shop(stdscr)
    elif game.spell_mode:
        game.renderer.draw_spell_menu(stdscr)
    elif game.skills_mode:
        game.renderer.draw_skill_screen(stdscr)
    elif game.ability_mode:
        game.renderer.draw_ability_menu(stdscr)
    elif game.identify_mode:
        game.renderer.draw_drop_interface(stdscr, "Identify which item?", game.identify_candidates())
    elif game.feature_menu is not None:
        game.renderer.draw_feature_menu(stdscr)
    elif game.town_menu is not None:
        game.renderer.draw_town_menu(stdscr)
    elif game.travel_mode:
        game.renderer.draw_travel_menu(stdscr)
    elif game.options_mode:
        game.renderer.draw_options_menu(stdscr)
    elif game.save_load_menu_mode:
        game.renderer.draw_save_load_menu(stdscr)
    elif game.help_mode:
        game.renderer.draw_help_menu(stdscr)
    elif game.debug_mode:
        game.renderer.draw_debug_menu(stdscr)
    elif game.save_mode:
        game.renderer.draw_save_screen(stdscr)
    elif game.load_mode:
        game.renderer.draw_load_screen(stdscr)
    elif game.delete_mode:
        game.renderer.draw_delete_screen(stdscr)
    else:
        game.renderer.draw(stdscr)


class GameCrashed(Exception):
    """An exception escaped the main loop; the crash handler wrote what it could."""

    def __init__(self, save_path: Path | None, log_path: Path | None, error: BaseException) -> None:
        super().__init__(f"PRogue crashed: {error!r}")
        self.save_path = save_path
        self.log_path = log_path
        self.error = error

    def report(self) -> str:
        """What to tell the player once the terminal is back to normal."""
        lines = [f"PRogue crashed: {type(self.error).__name__}: {self.error}"]
        if self.save_path is not None:
            lines.append(f"Your game was saved to {self.save_path}.")
            lines.append("Load it from the main menu: 2) Load Existing Save, then c) Crash recovery save.")
        else:
            lines.append("The game could not be saved.")
        if self.log_path is not None:
            lines.append(f"The error report is in {self.log_path}; please include it with a bug report.")
        return "\n".join(lines)


def write_crash_report(game: Game, error: BaseException) -> tuple[Path | None, Path | None]:
    """Write the emergency save (the crash save file, never a player's slot; skipped once the
    run is over) and a traceback log next to the saves. Returns their paths (``None`` if a
    write failed); never raises."""
    save_manager: SaveManager = game.save_manager
    trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    save_path: Path | None = None
    save_note = "not written: the run was over"
    if not game.game_over:
        try:
            save_manager.save_game(game, EMERGENCY_SLOT)
            save_path = save_manager.slot_path(EMERGENCY_SLOT).absolute()
            save_note = str(save_path)
        except Exception:
            save_note = "failed:\n" + traceback.format_exc()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_file = (save_manager.save_dir / f"crash-{stamp}.log").absolute()
    log = (f"PRogue crash at {datetime.now().isoformat()}\n"
           f"Python {sys.version.split()[0]} on {sys.platform}\n"
           f"Dungeon level {game.dungeon_level}, turn {game.turn_count}, "
           f"slot {game.active_save_slot}\n"
           f"Emergency save: {save_note}\n\n{trace}")
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text(log, encoding="utf-8")
    except Exception:
        return save_path, None
    return save_path, log_file


def _run_main_loop(stdscr: Screen, game: Game) -> bool:
    """Run the main game loop.

    Returns ``True`` when the run ended (death or victory) so the caller can
    return to the main menu, ``False`` when the player quit. An exception from the
    game writes an emergency save and a traceback log and raises ``GameCrashed``.
    """
    try:
        return _play(as_display(stdscr), game)
    except Exception as error:
        save_path, log_path = write_crash_report(game, error)
        raise GameCrashed(save_path, log_path, error) from error


def _play(display: Display, game: Game) -> bool:
    closing = False
    movement_keys = frozenset(game.input_handler.direction_keys())
    previous_prompt = None
    while not game.quit:
        if closing and game.confirm_prompt is not None:
            _, width = display.getmaxyx()
            lines = [*wrap(game.confirm_prompt.question, max(1, width - 1)), "", "y) Quit    n) Keep playing"]
            draw_safely(display, lambda screen: draw_menu(screen, lines))
        else:
            if game.on_map_screen():
                _show_more(display, game)
            draw_safely(display, lambda screen: _draw_screen(screen, game))

        timeout = game.options.borg_speed if game.borg is not None else -1
        display.repeat_keys = movement_keys if not closing and game.held_keys_allowed() else frozenset()
        key = display.read_key(timeout)
        display.repeat_keys = frozenset()
        if key == CLOSE_WINDOW:
            if not closing:
                if game.borg is not None:
                    game.stop_borg("You take back control.")
                previous_prompt = game.confirm_prompt
                game.input_handler.handle_quit()
                closing = True
            continue
        if key == curses.KEY_RESIZE:
            display.resize()
            game.resize_menus()
            continue
        if terminal_too_small(display):
            continue  # the game is hidden behind the resize notice
        if closing:
            game.handle_confirm_key(key)
            if game.quit:
                display.put_back(CLOSE_WINDOW)
            else:
                game.confirm_prompt = previous_prompt
            closing = False
            continue
        if game.borg is not None:
            if key == NO_KEY:
                game.borg_turn()
            else:
                game.stop_borg("You take back control.")
            continue

        if not game.player.stats.pending_stat_levels and game.debug_mode and key == 27:
            game.debug_mode = False
        elif game.handle_input(key):
            break

        if not game.quit and game.on_map_screen() and game.confirm_prompt is None:
            check_hints(game)

    if game.game_over:
        while True:
            draw_safely(display, game.renderer.draw_end_screen)
            key = display.read_key()
            if key == curses.KEY_RESIZE:
                display.resize()
            elif key in (*ENTER_KEYS, 27):
                break
            elif key == CLOSE_WINDOW:
                display.put_back(key)
                break
    return game.game_over


def init_colours() -> None:
    """Start colour and set up the colour pairs the renderer uses (1-9)."""
    curses.start_color()
    if hasattr(curses, "set_escdelay"):
        curses.set_escdelay(25)
    curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_BLACK)
    curses.init_pair(2, curses.COLOR_RED, curses.COLOR_BLACK)
    curses.init_pair(3, curses.COLOR_GREEN, curses.COLOR_BLACK)
    curses.init_pair(4, curses.COLOR_YELLOW, curses.COLOR_BLACK)
    curses.init_pair(5, curses.COLOR_BLUE, curses.COLOR_BLACK)
    curses.init_pair(6, curses.COLOR_CYAN, curses.COLOR_BLACK)
    curses.init_pair(7, curses.COLOR_MAGENTA, curses.COLOR_BLACK)
    curses.init_pair(8, curses.COLOR_GREEN, curses.COLOR_BLACK)
    curses.init_pair(9, curses.COLOR_CYAN, curses.COLOR_BLACK)


def main(display: Display, char_data: dict[str, Any]) -> bool:
    # A new run uses the packs the Mods screen enables (a loaded save may have switched them).
    data_packs.activate_configured()
    height, width = display.getmaxyx()
    seed = char_data.get("seed")
    world: WorldChoice | None = char_data.get("world")
    if world is not None:
        draw_safely(display, lambda screen: draw_menu(screen, ["Shaping the world..."]))
    game = Game(height - 3, width, display, seed=int(seed) if seed is not None else random.new_seed(),
                world_config=world.config(load_game_config().overworld) if world is not None else None)
    game.player.name = char_data.get("name", game.player.name)
    game.player.gender = char_data.get("gender", "")
    game.player.sex = char_data.get("sex", "")
    game.player.race = char_data.get("race", "")
    for stat, value in char_data.get("stats", {}).items():
        if hasattr(game.player, stat):
            setattr(game.player, stat, value)

    game.player.max_health = 50 + game.player.constitution * 5
    game.player.health = game.player.max_health
    race = next((r for r in all_races if r.name == game.player.race), None)
    race_spells = race.spells if race is not None else []
    free_picks = [str(s) for s in char_data.get("skills", [])]
    cls = get_class(str(char_data.get("class", "")))
    if cls is not None:
        apply_class(game.player, cls, race_spells, free_picks)
    else:
        apply_starting_magic(game.player, race_spells)
        apply_starting_skills(game.player, free_picks)
    backgrounds.apply_background(game.player, str(char_data.get("background", "")))
    backgrounds.apply_traits(game.player, [str(t) for t in char_data.get("traits", [])])
    contact = backgrounds.waiting_contact(game.player)
    if contact is not None:
        game.messages.append(f"You know someone in town: {contact.npc}.")

    return _run_main_loop(display, game)


def deletable_save(save_manager: SaveManager, choice: str) -> tuple[int, SaveInfo] | None:
    """The slot and info of the existing save the Manage Saves delete menu key ``choice``
    names: ``1``-``9`` or ``0`` a slot, ``c`` the crash save (``EMERGENCY_SLOT``); ``None`` for any
    other key or an empty slot."""
    if choice.lower() == "c":
        slot = EMERGENCY_SLOT
    elif choice in '1234567890' and len(choice) == 1:
        slot = 10 if choice == '0' else int(choice)
        if slot > save_manager.max_slots:
            return None
    else:
        return None
    info = save_manager.get_save_info(slot)
    return (slot, info) if info['exists'] else None


def generate_random_character() -> dict[str, Any]:
    """Generate a fully randomized character without any prompts."""
    _first_names: list[str] = [
        "Aric", "Bran", "Cael", "Dorn", "Eryn", "Fael", "Gorn", "Hael",
        "Idris", "Jorn", "Kael", "Lorn", "Mira", "Nael", "Oren", "Pell",
        "Rael", "Sera", "Tael", "Urik", "Vael", "Wren", "Xael", "Yorn",
        "Zael", "Aldric", "Brynn", "Caius", "Delia", "Eamon",
    ]
    _sex_options: list[str] = ["Male", "Female", "Other"]
    name = random.choice(_first_names)
    sex = random.choice(_sex_options)
    gender = sex
    race: Race = random.choice(all_races)
    cls: CharacterClass = random.choice(all_classes)

    base_stats: dict[str, int] = {attr: random.randint(1, 20) for attr in STAT_NAMES}
    stats: dict[str, int] = apply_class_bonuses({
        attr: max(1, base_stats[attr] + race.bonuses.get(attr, 0))
        for attr in STAT_NAMES
    }, cls)

    character: dict[str, Any] = {
        "name": name,
        "gender": gender,
        "sex": sex,
        "race": race.name,
        "class": cls.name,
        "stats": stats,
        "skills": random_free_picks(cls),
    }
    # No traits: each has a drawback, which is the player's to choose.
    character["background"] = backgrounds.quick_background(str(character))
    return character

def _save_choice(display: Display, manager: SaveManager, *, delete: bool = False) -> tuple[int, SaveInfo] | None:
    lines = ["Delete Save Game" if delete else "Load Game", ""]
    saves = manager.get_all_save_info()
    crash = manager.get_save_info(EMERGENCY_SLOT)
    for save in saves:
        if save["exists"]:
            lines.append(f"  {save['slot'] % 10}) {_save_description(save)}")
    if crash["exists"]:
        lines.append(f"  c) Crash recovery save: {_save_description(crash)}")
    if len(lines) == 2:
        menu_key(display, [*lines, "No save games found.", "", "Press any key to return."])
        return None
    lines.extend(["", "Esc returns to the main menu."])
    while (key := menu_key(display, lines)) != 27:
        if 0 <= key <= 127 and (chosen := deletable_save(manager, chr(key))) is not None:
            return chosen
    return None


def _save_description(save: SaveInfo) -> str:
    mods = save.get('mods', 'base game')
    return (f"{save['character_name']} - Level {save['player_level']} ({save['location']})"
            f"  {save['timestamp']}" + ("" if mods == 'base game' else f"  [mods: {mods}]"))


def _manage_saves(display: Display) -> None:
    manager = SaveManager()
    while True:
        lines = ["Manage Save Games", ""]
        for save in manager.get_all_save_info():
            label = f"{_save_description(save)}  [{save['playtime']} s]" if save["exists"] else "Empty slot"
            lines.append(f"  {save['slot'] % 10}) {label}")
        crash = manager.get_save_info(EMERGENCY_SLOT)
        if crash["exists"]:
            lines.append(f"  c) Crash recovery save: {_save_description(crash)}")
        key = menu_key(display, [*lines, "", "d) Delete a save game   Esc or 0) Return"])
        if key in (27, ord('0')):
            return
        if key not in (ord('d'), ord('D')):
            continue
        chosen = _save_choice(display, manager, delete=True)
        if chosen is None:
            continue
        slot, save = chosen
        key = menu_key(display, [f"Delete {save['character_name']}? This action cannot be undone.",
                                 "", "y) Delete   n) Cancel"])
        if key in (ord('y'), ord('Y')):
            try:
                manager.delete_save(slot)
                message = "Save game deleted."
            except Exception as error:
                message = f"Error deleting save: {error}"
            menu_key(display, [message, "", "Press any key to continue."])


def load_existing_game(display: Display, slot: int) -> None:
    height, width = display.getmaxyx()
    game = Game.create_minimal(height - 3, width, display)
    try:
        game.save_manager.load_game(game, slot)
    except data_packs.MissingPacksError as error:
        menu_key(display, [*error.problems, "",
                           "The save was kept. Install the pack in the mods folder and load it again.",
                           "", "Press any key to return to the main menu."])
        return
    except Exception as error:
        menu_key(display, [f"Error loading save: {error}", "", "Press any key to return to the main menu."])
        return
    game.save_slot = None if slot == EMERGENCY_SLOT else slot
    game.active_save_slot = slot
    _run_main_loop(display, game)


def mods_screen(display: Display) -> None:
    """Enable data packs and set their load order; each change is saved to mods.json."""
    installed, notes = data_packs.discover_packs()
    enabled = data_packs.load_settings()
    while True:
        report = mods_menu.setup_report(installed, enabled, notes)
        key = menu_key(display, mods_menu.mods_lines(installed, enabled, report))
        if key == 27:
            return
        changed = mods_menu.handle_mods_key(key, installed, enabled)
        if changed is not None:
            enabled = changed
            data_packs.save_settings(enabled)


def pack_notes() -> list[str]:
    """Problems with the enabled packs, for the main menu."""
    packs, notes = data_packs.configured_packs()
    try:
        content = data_packs.build_content(packs)
    except ValueError as error:
        return [f"Mods: {error}"]
    problems = [*notes, *(d for d in content.diagnostics if d.level in ('error', 'conflict', 'warning'))]
    return [f"Mods: {d}" for d in problems]


def main_menu(display: Display, notes: list[str] | None = None, world_size: WorldSize | None = None) -> None:
    lines = [
        "PRogue", "",
        "  1) Create New Character",
        "  2) Load Existing Save",
        "  3) Manage Save Games",
        "  4) Quit",
        "  5) Quick Start (Random Character)",
        "  6) Mods",
    ]
    notes = [*(notes or []), *pack_notes()]
    pending = ["", *notes] if notes else []
    try:
        while True:
            choice = menu_key(display, lines + pending)
            pending = []
            if choice in (ord('4'), 27):
                return
            if choice in (ord('1'), ord('5')):
                character = character_creation(display) if choice == ord('1') else generate_random_character()
                character["world"], character["seed"] = shape_world(display, world_size)
                if not main(display, character):
                    return
            elif choice == ord('2'):
                chosen = _save_choice(display, SaveManager())
                if chosen is not None:
                    load_existing_game(display, chosen[0])
            elif choice == ord('3'):
                _manage_saves(display)
            elif choice == ord('6'):
                mods_screen(display)
    except MenuClosed:
        return


def run_terminal(window: curses.window, notes: list[str], world_size: WorldSize | None = None) -> None:
    init_colours()
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    main_menu(TerminalDisplay(window), notes, world_size)


def no_display_reason(environ: Mapping[str, str] | None = None, platform: str | None = None) -> str | None:
    """Why no window can open here without trying (a Linux session with no X11 or Wayland
    display, such as SSH), or ``None``."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    if (platform.startswith("linux") and not environ.get("SDL_VIDEODRIVER")
            and not environ.get("DISPLAY") and not environ.get("WAYLAND_DISPLAY")):
        return "no graphical display is available"
    return None


def video_driver_for(environ: Mapping[str, str], platform: str) -> str | None:
    """The SDL video driver to insist on, or ``None`` to let SDL choose. On Linux with only
    ``DISPLAY`` set, SDL would fall back to a Wayland session's default socket when X11 fails
    (a dead display, broken SSH forwarding) and open the window on that desktop instead."""
    if (platform.startswith("linux") and environ.get("DISPLAY") and not environ.get("WAYLAND_DISPLAY")
            and not environ.get("SDL_VIDEODRIVER")):
        return "x11"
    return None


def run_graphics(size: int, tileset: Path | None, notes: list[str],
                 world_size: WorldSize | None = None) -> str | None:
    """Play in the window. Returns why it could not open (pygame-ce missing, no display) so the
    caller can fall back to the terminal; ``None`` once a game in the window has ended."""
    reason = no_display_reason()
    if reason is not None:
        return reason
    driver = video_driver_for(os.environ, sys.platform)
    if driver is not None:
        os.environ["SDL_VIDEODRIVER"] = driver
    try:
        from classes.graphics_display import GraphicalDisplay, close_graphics, pygame
    except ImportError:
        return 'pygame-ce is not installed (pip install pygame-ce)'
    try:
        try:
            display = GraphicalDisplay(size, tileset)
        except pygame.error as error:
            return f"the window could not open ({error})"
        except (OSError, ValueError) as error:
            raise SystemExit(f"Could not open the PRogue window: {error}") from error
        main_menu(display, notes, world_size)
        return None
    finally:
        close_graphics()


def terminal_fallback_note(reason: str) -> str:
    return f"Playing in the terminal: {reason}. Use --terminal to skip the window."


def mods_report() -> list[str]:
    """``progue --mods``: installed packs, the enabled load order and every diagnostic, including
    which pack's record each override uses."""
    installed, notes = data_packs.discover_packs()
    enabled = data_packs.load_settings()
    lines = [f"Mods folder: {data_packs.mods_dir()}"]
    for pack in installed.values():
        state = f"enabled, #{enabled.index(pack.id) + 1}" if pack.id in enabled else "disabled"
        scripts = ", runs scripts" if pack.scripts else ""
        lines.append(f"  {pack.id} {pack.version}  {pack.name}  ({state}{scripts})")
    if not installed:
        lines.append("  No packs installed.")
    return [*lines, *mods_menu.setup_report(installed, enabled, notes)]


def world_size_argument(text: str) -> WorldSize:
    try:
        return WORLD_SIZES.parse(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def run_game(argv: list[str] | None = None) -> None:
    """Console entry point for both displays."""
    parser = argparse.ArgumentParser(prog="progue", description="Play PRogue in a graphical window or the terminal.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--terminal", action="store_true", help="play in the terminal (curses) instead of the window")
    modes.add_argument("--graphics", action="store_true", help="open the graphical window (the default)")
    modes.add_argument("--data-dir", action="store_true", help="print the per-user data folder")
    modes.add_argument("--mods", action="store_true", help="list installed data packs and check the enabled ones")
    modes.add_argument("--uninstall", action="store_true", help="delete user data and uninstall PRogue (asks first)")
    parser.add_argument("--tile-size", type=int, help="native tile size in pixels (default 40, compact 24)")
    parser.add_argument("--tileset", type=Path, help="JSON manifest for replacement tiles")
    parser.add_argument("--world-size", type=world_size_argument, metavar="PRESET|WxH",
                        help=f"world size for new runs: {', '.join(s.id for s in WORLD_SIZES.presets)}, or 200x120")
    args = parser.parse_args(argv)
    if args.terminal and (args.tile_size is not None or args.tileset is not None):
        parser.error("--tile-size and --tileset apply to the window, not --terminal")
    if args.tile_size is not None and args.tile_size < 1:
        parser.error("--tile-size must be positive")
    if args.uninstall:
        sys.exit(paths.uninstall())
    if args.data_dir:
        print(paths.DATA_DIR)
        return
    if args.mods:
        print("\n".join(mods_report()))
        return
    notes = paths.import_legacy_files()
    try:
        if not args.terminal:
            reason = run_graphics(args.tile_size or 40, args.tileset, notes, args.world_size)
            if reason is None:
                return
            notes = [terminal_fallback_note(reason), *notes]
        wrapper(run_terminal, notes, args.world_size)
    except GameCrashed as crash:
        print(crash.report(), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    run_game()

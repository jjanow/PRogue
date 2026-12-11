from __future__ import annotations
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
from datetime import datetime
from pathlib import Path
from typing import Any

# Windows compatibility: use msvcrt for single key input
if os.name == 'nt':
    import msvcrt
else:
    import tty
    import termios

# Reduce the delay for detecting an isolated ESC key press.
os.environ.setdefault("ESCDELAY", "25")

# Put this file's directory first on the path so 'classes' (and the data/ next to it)
# resolve here, in a checkout and in an installed copy alike.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from classes import paths
from classes import rng as random

from classes.game import Game
from classes.hints import check_hints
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
from curses import KEY_NPAGE, KEY_PPAGE

def clear_screen() -> None:
    """Clear the terminal screen."""
    os.system('cls' if os.name == 'nt' else 'clear')


def get_single_key() -> str:
    """Wait for a single keypress and return the pressed character."""
    if os.name == 'nt':
        ch = msvcrt.getch()
        if ch in b"\x00\xe0":
            ch = msvcrt.getch()
        return ch.decode("utf-8", errors="ignore")
    else:
        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            ch = sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        return ch


def choose_option_single_click(prompt: str, options: list[str]) -> str:
    """Display options and return the selected one using a single key press."""
    while True:
        clear_screen()
        print(prompt)
        for idx, opt in enumerate(options, 1):
            print(f"  {idx}) {opt}")
        ch = get_single_key()
        if ch.isdigit():
            sel = int(ch) - 1
            if 0 <= sel < len(options):
                clear_screen()
                return options[sel]


def point_buy_curses(
    stdscr: curses.window,
    stats: dict[str, int],
    race_bonuses: dict[str, int],
    total_points: int = 20,
) -> dict[str, int]:
    curses.curs_set(0)
    attributes: list[str] = list(stats.keys())
    selected = 0
    remaining = total_points
    def draw_point_buy(screen: curses.window) -> None:
        screen.clear()
        screen.addstr(0, 0, "Point Buy - Arrows adjust, Enter to accept")
        for idx, attr in enumerate(attributes):
            marker = "->" if idx == selected else "  "
            base: int = stats[attr]
            bonus: int = race_bonuses.get(attr, 0)
            total: int = max(1, base + bonus)
            screen.addstr(idx + 2, 0,
                          f"{marker} {attr.title():<12}: {base:2d} {bonus:+2d} = {total:2d}")
        screen.addstr(len(attributes) + 3, 0, f"Remaining Points: {remaining:2d}")
        screen.refresh()

    while True:
        draw_safely(stdscr, draw_point_buy)
        key: int = stdscr.getch()
        if key == curses.KEY_RESIZE:
            _handle_resize(stdscr)
        elif key == curses.KEY_UP:
            selected = (selected - 1) % len(attributes)
        elif key == curses.KEY_DOWN:
            selected = (selected + 1) % len(attributes)
        elif key == curses.KEY_RIGHT:
            if remaining > 0 and stats[attributes[selected]] < 20:
                stats[attributes[selected]] += 1
                remaining -= 1
        elif key == curses.KEY_LEFT:
            if stats[attributes[selected]] > 1:
                stats[attributes[selected]] -= 1
                remaining += 1
        elif key in (10, 13):
            break
    return stats


def choose_class() -> CharacterClass:
    """Pick a class with a single key; each line shows its description."""
    while True:
        clear_screen()
        print("Choose Class:")
        for idx, cls in enumerate(all_classes, 1):
            print(f"  {idx}) {cls.name:<8} {cls.description}")
        ch = get_single_key()
        if ch.isdigit():
            sel = int(ch) - 1
            if 0 <= sel < len(all_classes):
                clear_screen()
                return all_classes[sel]


def choose_free_skills(cls: CharacterClass) -> list[str]:
    """Pick ``free_skill_picks`` extra skills (rank ``starting_rank`` each) with letter keys,
    from the skills ``cls`` does not start with."""
    names = free_pick_options(cls)
    picks = min(CLASS_CONFIG.free_skill_picks, len(names))
    chosen: list[str] = []
    while picks > 0:
        clear_screen()
        class_skills = ", ".join(f"{name} {rank}" for name, rank in cls.skills.items())
        print(f"{cls.name} skills: {class_skills}")
        print(f"Choose {picks} more skill(s) at rank {SKILL_SETTINGS.starting_rank} "
              "(a letter toggles a skill, Enter accepts):")
        for idx, name in enumerate(names):
            mark = "*" if name in chosen else " "
            desc = SKILL_CONFIG.skills[name].description
            print(f"  {chr(97 + idx)}) [{mark}] {name:<15} {desc}")
        print(f"Chosen: {len(chosen)}/{picks}")
        ch = get_single_key()
        if ch in ("\r", "\n"):
            if len(chosen) == picks:
                break
            continue
        index = ord(ch.lower()) - 97 if len(ch) == 1 else -1
        if 0 <= index < len(names):
            name = names[index]
            if name in chosen:
                chosen.remove(name)
            elif len(chosen) < picks:
                chosen.append(name)
    clear_screen()
    return chosen


def combined_bonuses(race: Race, cls: CharacterClass) -> dict[str, int]:
    """Race plus class stat bonuses."""
    bonuses = dict(race.bonuses)
    for stat, bonus in cls.bonuses.items():
        bonuses[stat] = bonuses.get(stat, 0) + bonus
    return bonuses


def character_creation_cli() -> dict[str, Any]:
    """Simple command line character creation before launching curses."""
    clear_screen()
    print("=== Character Creation ===")
    name = input("Name: ")
    clear_screen()
    gender = input("Gender: ")
    clear_screen()
    sex_options = ["Male", "Female", "Other"]
    sex = choose_option_single_click("Choose Sex:", sex_options)
    clear_screen()

    race_name = choose_option_single_click(
        "Choose Race:", [r.name for r in all_races]
    )
    race: Race = next(r for r in all_races if r.name == race_name)
    clear_screen()

    cls = choose_class()
    bonuses = combined_bonuses(race, cls)

    attributes = [
        "strength",
        "dexterity",
        "constitution",
        "intelligence",
        "willpower",
        "charisma",
        "appearance",
        "perception",
    ]

    clear_screen()
    print("Choose stat generation:")
    print("  r) Random roll")
    print("  p) Point buy")
    while True:
        method = get_single_key().lower()
        if method in ("r", "p"):
            break

    stats: dict[str, int] = {}
    if method.startswith("r"):
        while True:
            clear_screen()
            base_stats = {attr: random.randint(1, 20) for attr in attributes}
            stats = {}
            print("Rolled stats (base + race and class bonus = total):")
            for attr in attributes:
                base = base_stats[attr]
                bonus = bonuses.get(attr, 0)
                total = max(1, base + bonus)
                stats[attr] = total
                print(f"  {attr.title():<12}: {base:2d} + {bonus:+2d} = {total:2d}")
            print("Press 'r' to reroll or any other key to accept")
            choice = get_single_key().lower()
            if choice != "r":
                clear_screen()
                break
    else:
        stats = {attr: 10 for attr in attributes}
        stats = wrapper(point_buy_curses, stats, bonuses, 20)

        for attr in attributes:
            stats[attr] = max(1, stats[attr] + bonuses.get(attr, 0))

    skills = choose_free_skills(cls)
    seed = ask_seed()

    return {
        "name": name,
        "gender": gender,
        "sex": sex,
        "race": race.name,
        "class": cls.name,
        "stats": stats,
        "skills": skills,
        "seed": seed,
    }


def ask_seed() -> int:
    """The run seed: what the player types (a number, or any text), a random one when blank."""
    clear_screen()
    print("Run seed: the same seed and character give the same dungeon.")
    seed = random.parse_seed(input("Seed (blank for a random one): "))
    return random.new_seed() if seed is None else seed


# Keys that turn a "more" page; Esc skips the rest. Any other key also skips the rest and
# is kept for the game (a key that interrupted a walk, or one typed ahead).
MORE_KEYS = (ord(' '), 10, 13, curses.KEY_ENTER)


def _show_more(stdscr: curses.window, game: Game) -> None:
    """Page through messages that did not fit under the HUD, a "-- more --" page at a
    time (Space or Enter for the next page, Esc skips the rest; the whole log stays in
    the message log screen)."""
    pages = game.take_more_pages()
    try:
        for page in pages:
            game.renderer.more_page = page
            draw_safely(stdscr, game.renderer.draw)
            key = stdscr.getch()
            if key in MORE_KEYS:
                continue
            if key not in (27, -1):
                curses.ungetch(key)
            break
    finally:
        game.renderer.more_page = None


def _draw_screen(stdscr: curses.window, game: Game) -> None:
    """Draw the screen for the current mode (the map unless a menu or screen is open)."""
    if game.player.stats.pending_stat_levels and game.borg is None:
        game.renderer.draw_level_stats(stdscr)
    elif game.message_log_mode:
        game.renderer.draw_message_log(stdscr)
    elif game.character_stats_mode:
        game.renderer.draw_character_stats_screen(stdscr)
    elif game.combat_stats_mode:
        game.renderer.draw_combat_stats_screen(stdscr)
    elif game.examined_item is not None:
        game.renderer.draw_examine(stdscr)
    elif game.inventory_mode:
        game.renderer.draw_inventory(stdscr)
    elif game.backpack_mode:
        game.renderer.draw_backpack(stdscr)
    elif game.drop_mode:
        game.renderer.draw_drop_interface(stdscr)
    elif game.throw_mode:
        game.renderer.draw_drop_interface(stdscr, "Throw which item?")
    elif game.shop_mode:
        game.renderer.draw_shop(stdscr)
    elif game.spell_mode:
        game.renderer.draw_spell_menu(stdscr)
    elif game.skills_mode:
        game.renderer.draw_skill_screen(stdscr)
    elif game.identify_mode:
        game.renderer.draw_drop_interface(stdscr, "Identify which item?", game.identify_candidates())
    elif game.feature_menu is not None:
        game.renderer.draw_feature_menu(stdscr)
    elif game.town_menu is not None:
        game.renderer.draw_town_menu(stdscr)
    elif game.overworld_travel_mode:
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


def _handle_resize(stdscr: curses.window) -> None:
    """After ``KEY_RESIZE``: pick up the new size; the next frame redraws and re-clamps the viewport.

    ncurses has already resized the screen; PDCurses (windows-curses) needs ``resize_term(0, 0)``."""
    try:
        if os.name == 'nt' and hasattr(curses, "resize_term"):
            curses.resize_term(0, 0)
        if hasattr(curses, "update_lines_cols"):
            curses.update_lines_cols()
    except curses.error:
        pass
    stdscr.clear()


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


def _run_main_loop(stdscr: curses.window, game: Game) -> bool:
    """Run the main game loop.

    Returns ``True`` when the run ended (death or victory) so the caller can
    return to the main menu, ``False`` when the player quit. An exception from the
    game writes an emergency save and a traceback log and raises ``GameCrashed``.
    """
    try:
        return _play(stdscr, game)
    except Exception as error:
        save_path, log_path = write_crash_report(game, error)
        raise GameCrashed(save_path, log_path, error) from error


def _play(stdscr: curses.window, game: Game) -> bool:
    while True:
        if game.on_map_screen():
            _show_more(stdscr, game)
        draw_safely(stdscr, lambda screen: _draw_screen(screen, game))

        if game.quit:
            break

        if game.borg is not None:
            # The borg plays: any key takes back control, else it makes one decision a frame.
            stdscr.timeout(game.options.borg_speed)
            key: int = stdscr.getch()
            stdscr.timeout(-1)
            if key == curses.KEY_RESIZE:
                _handle_resize(stdscr)
            elif key != -1:
                game.stop_borg("You take back control.")
            elif not terminal_too_small(stdscr):
                game.borg_turn()
            continue

        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            _handle_resize(stdscr)
            continue
        if terminal_too_small(stdscr):
            continue  # the game is hidden behind the notice: no blind moves
        if game.player.stats.pending_stat_levels:
            game.handle_input(key)
        elif game.debug_mode and key == 27:
            game.debug_mode = False
        elif game.inventory_mode and game.examined_item is None:
            if key in (ord('+'), ord('.'), KEY_NPAGE):
                game.inventory_page = min(
                    game.inventory_page + 1,
                    (len(game.player.inventory) - 1) // game.items_per_page,
                )
            elif key in (ord('-'), ord(','), KEY_PPAGE):
                game.inventory_page = max(0, game.inventory_page - 1)
            elif game.handle_input(key):
                break
        elif game.handle_input(key):
            break

        if game.quit:
            break
        if game.on_map_screen() and game.confirm_prompt is None:
            check_hints(game)

    if game.game_over:
        stdscr.nodelay(False)
        draw_safely(stdscr, game.renderer.draw_end_screen)
        while True:
            key = stdscr.getch()
            if key == curses.KEY_RESIZE:
                _handle_resize(stdscr)
                draw_safely(stdscr, game.renderer.draw_end_screen)
            elif key in (10, 13, curses.KEY_ENTER, 27):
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


def main(stdscr: curses.window, char_data: dict[str, Any]) -> bool:
    init_colours()

    height, width = stdscr.getmaxyx()
    seed = char_data.get("seed")
    game = Game(height - 3, width, stdscr, seed=int(seed) if seed is not None else random.new_seed())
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

    return _run_main_loop(stdscr, game)


def deletable_save(save_manager: SaveManager, choice: str) -> tuple[int, SaveInfo] | None:
    """The slot and info of the existing save the Manage Saves delete menu key ``choice``
    names: ``1``-``9`` a slot, ``c`` the crash save (``EMERGENCY_SLOT``); ``None`` for any
    other key or an empty slot."""
    if choice.lower() == "c":
        slot = EMERGENCY_SLOT
    elif choice.isdigit() and 1 <= int(choice) <= save_manager.max_slots:
        slot = int(choice)
    else:
        return None
    info = save_manager.get_save_info(slot)
    return (slot, info) if info['exists'] else None


def main_menu(notes: list[str] | None = None) -> None:
    """The text-mode main menu: new character, load, manage saves, quick start. ``notes``
    (files moved into the per-user folder) are shown under the menu the first time."""
    pending = list(notes or [])
    def show_intro_menu() -> str:
        """Show the main intro menu with options to create, load, or manage saves."""
        while True:
            clear_screen()
            print("=== PRogue - A Python Roguelike ===")
            print()
            print("Choose an option:")
            print("  1) Create New Character")
            print("  2) Load Existing Save")
            print("  3) Manage Save Games")
            print("  4) Quit")
            print("  5) Quick Start (Random Character)")
            print()
            for note in pending:
                print(note)
            if pending:
                print()
                pending.clear()

            choice = get_single_key()

            if choice == "1":
                return "create"
            elif choice == "2":
                return "load"
            elif choice == "3":
                return "manage"
            elif choice == "4":
                return "quit"
            elif choice == "5":
                return "random"

    def generate_random_character() -> dict[str, Any]:
        """Generate a fully randomized character without any prompts."""
        _first_names: list[str] = [
            "Aric", "Bran", "Cael", "Dorn", "Eryn", "Fael", "Gorn", "Hael",
            "Idris", "Jorn", "Kael", "Lorn", "Mira", "Nael", "Oren", "Pell",
            "Rael", "Sera", "Tael", "Urik", "Vael", "Wren", "Xael", "Yorn",
            "Zael", "Aldric", "Brynn", "Caius", "Delia", "Eamon",
        ]
        _sex_options: list[str] = ["Male", "Female", "Other"]
        _attributes: list[str] = [
            "strength", "dexterity", "constitution", "intelligence",
            "willpower", "charisma", "appearance", "perception",
        ]

        name = random.choice(_first_names)
        sex = random.choice(_sex_options)
        gender = sex
        race: Race = random.choice(all_races)
        cls: CharacterClass = random.choice(all_classes)

        base_stats: dict[str, int] = {attr: random.randint(1, 20) for attr in _attributes}
        stats: dict[str, int] = apply_class_bonuses({
            attr: max(1, base_stats[attr] + race.bonuses.get(attr, 0))
            for attr in _attributes
        }, cls)

        return {
            "name": name,
            "gender": gender,
            "sex": sex,
            "race": race.name,
            "class": cls.name,
            "stats": stats,
            "skills": random_free_picks(cls),
        }

    def show_load_menu() -> int | None:
        """Show menu to select a save slot to load."""
        save_manager = SaveManager()
        saves = save_manager.get_all_save_info()

        while True:
            clear_screen()
            print("=== Load Game ===")
            print()

            crash_save = save_manager.get_save_info(EMERGENCY_SLOT)
            available_saves: list[SaveInfo] = []
            for save in saves:
                if save['exists']:
                    available_saves.append(save)
                    print(f"  {save['slot']}) {save['character_name']} - Level {save['player_level']} ({save['location']})")
                    print(f"      Last played: {save['timestamp']}")
                    print()

            if crash_save['exists']:
                print(f"  c) Crash recovery save: {crash_save['character_name']} - "
                      f"Level {crash_save['player_level']} ({crash_save['location']})")
                print(f"      Saved: {crash_save['timestamp']}")
                print()

            if not available_saves and not crash_save['exists']:
                print("  No save games found.")
                print()
                print("Press any key to return to main menu...")
                get_single_key()
                return None

            print("  0) Return to main menu")
            print()
            print("Select a save slot to load:")

            choice = get_single_key()
            if choice == "0":
                return None
            if choice.lower() == "c" and crash_save['exists']:
                return EMERGENCY_SLOT

            if choice.isdigit():
                slot = int(choice)
                if 1 <= slot <= 10:
                    save_info = save_manager.get_save_info(slot)
                    if save_info['exists']:
                        return slot

            print("Invalid selection. Press any key to continue...")
            get_single_key()

    def show_manage_menu() -> None:
        """Show menu to manage save games (delete, view details)."""
        save_manager = SaveManager()

        while True:
            saves = save_manager.get_all_save_info()
            clear_screen()
            print("=== Manage Save Games ===")
            print()

            for save in saves:
                if save['exists']:
                    print(f"  {save['slot']}) {save['character_name']} - Level {save['player_level']} ({save['location']})")
                    print(f"      Last played: {save['timestamp']}")
                    print(f"      Playtime: {save['playtime']} seconds")
                    print()
                else:
                    print(f"  {save['slot']}) Empty slot")
                    print()

            crash_save = save_manager.get_save_info(EMERGENCY_SLOT)
            if crash_save['exists']:
                print(f"  c) Crash recovery save: {crash_save['character_name']} - "
                      f"Level {crash_save['player_level']} ({crash_save['location']})")
                print(f"      Saved: {crash_save['timestamp']}")
                print()

            print("Options:")
            print("  d) Delete a save game")
            print("  0) Return to main menu")
            print()

            choice = get_single_key().lower()

            if choice == "0":
                return
            elif choice == "d":
                show_delete_menu(save_manager, saves)

    def show_delete_menu(save_manager: SaveManager, saves: list[SaveInfo]) -> None:
        """Show menu to delete a save game."""
        while True:
            clear_screen()
            print("=== Delete Save Game ===")
            print()

            existing_saves = [save for save in saves if save['exists']]
            crash_save = save_manager.get_save_info(EMERGENCY_SLOT)

            if not existing_saves and not crash_save['exists']:
                print("No save games to delete.")
                print()
                print("Press any key to continue...")
                get_single_key()
                return

            for save in existing_saves:
                print(f"  {save['slot']}) {save['character_name']} - Level {save['player_level']}")
            if crash_save['exists']:
                print(f"  c) Crash recovery save: {crash_save['character_name']} - "
                      f"Level {crash_save['player_level']}")

            print()
            print("  0) Cancel")
            print()
            print("Select a save to delete:")

            choice = get_single_key()
            if choice == "0":
                return

            chosen = deletable_save(save_manager, choice)
            if chosen is not None:
                slot, save_info = chosen
                clear_screen()
                print(f"Are you sure you want to delete {save_info['character_name']}?")
                print("This action cannot be undone!")
                print()
                print("  y) Yes, delete")
                print("  n) No, cancel")
                print()

                confirm = get_single_key().lower()
                if confirm == "y":
                    try:
                        save_manager.delete_save(slot)
                        print("Save game deleted successfully!")
                    except Exception as e:
                        print(f"Error deleting save: {e}")
                    print()
                    print("Press any key to continue...")
                    get_single_key()
                return

            print("Invalid selection. Press any key to continue...")
            get_single_key()

    def load_existing_game(slot: int) -> None:
        """Load an existing game from a save slot."""
        def run_loaded_game(stdscr: curses.window) -> None:
            init_colours()

            height, width = stdscr.getmaxyx()
            game = Game.create_minimal(height - 3, width, stdscr)

            save_manager = SaveManager()
            try:
                save_manager.load_game(game, slot)
            except Exception as e:
                def draw_load_error(screen: curses.window) -> None:
                    screen.clear()
                    screen.addstr(0, 0, f"Error loading save: {e}"[:max(0, width - 1)])
                    screen.addstr(2, 0, "Press any key to return to main menu..."[:max(0, width - 1)])
                    screen.refresh()

                draw_safely(stdscr, draw_load_error)
                while stdscr.getch() == curses.KEY_RESIZE:
                    _handle_resize(stdscr)
                    draw_safely(stdscr, draw_load_error)
                return
            # A crash save plays on as its own slot (death deletes it); the in-game save
            # menu starts with no slot picked.
            game.save_slot = None if slot == EMERGENCY_SLOT else slot
            game.active_save_slot = slot
            _run_main_loop(stdscr, game)

        wrapper(run_loaded_game)

    # Main program loop
    while True:
        choice = show_intro_menu()

        if choice == "random":
            char_data = generate_random_character()
            print(f"Starting as {char_data['name']} the {char_data['race']} {char_data['class']}...")

            def run(stdscr: curses.window) -> bool:
                return main(stdscr, char_data)

            if wrapper(run):
                continue
            print("Thanks for playing!")
            break

        elif choice == "create":
            char_data = character_creation_cli()

            def run(stdscr: curses.window) -> bool:
                return main(stdscr, char_data)

            if wrapper(run):
                continue
            print("Thanks for playing!")
            break

        elif choice == "load":
            slot = show_load_menu()
            if slot is not None:
                load_existing_game(slot)

        elif choice == "manage":
            show_manage_menu()

        elif choice == "quit":
            print("Thanks for playing!")
            break


USAGE = """usage: progue [--uninstall | --data-dir | --help]

  (no option)   play
  --data-dir    print the folder that holds saves, morgues, scores and options
  --uninstall   delete that folder and uninstall the progue package (asks first)"""


def run_game(argv: list[str] | None = None) -> None:
    """Console entry point (``progue``): the main menu, plus the crash report once the
    terminal is restored. Files an older version left in the working directory are moved
    into the per-user folder first."""
    args = sys.argv[1:] if argv is None else argv
    if args:
        if args == ['--uninstall']:
            sys.exit(paths.uninstall())
        if args == ['--data-dir']:
            print(paths.DATA_DIR)
            return
        print(USAGE)
        sys.exit(0 if args[0] in ('-h', '--help') else 2)
    notes = paths.import_legacy_files()
    try:
        main_menu(notes)
    except GameCrashed as crash:
        print(crash.report(), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    run_game()

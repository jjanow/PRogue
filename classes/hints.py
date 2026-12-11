"""Tutorial hints: one-line tips shown the first time something comes up.

Each hint is shown once, ever (``Options.seen_hints`` in ``options.json``), and none while
the borg plays or when the ``tutorial_hints`` option is off. The main loop calls
``check_hints`` after each key, so a hint never interrupts a turn being resolved.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from classes.identification import kind_of
from classes.keybindings_loader import Keybindings, first_key
from classes.options import save_options

if TYPE_CHECKING:
    from classes.game import Game

HINT_PREFIX = "Hint: "


@dataclass(frozen=True)
class Hint:
    id: str
    applies: Callable[[Game], bool]
    text: Callable[[Keybindings], str]


def _monster_in_sight(game: Game) -> bool:
    return game.any_enemy_seen()


def _item_here(game: Game) -> bool:
    return any((i.x, i.y) == (game.player.x, game.player.y) for i in game.items)


def _stairs_seen(game: Game) -> bool:
    x, y = game.stairs_x, game.stairs_y
    return x is not None and y is not None and bool(game.visible) and game.visible[y][x]


def _hungry(game: Game) -> bool:
    return game.player.hunger_state_name in ('Hungry', 'Weak', 'Fainting', 'Starving')


def _hurt(game: Game) -> bool:
    return game.player.health < game.player.max_health * 0.5


def _skill_points(game: Game) -> bool:
    return game.player.skills.points > 0


def _unknown_item(game: Game) -> bool:
    ident = game.identification
    return any(kind_of(item) is not None and not ident.is_kind_known(item)
               for item, _ in game.player.get_inventory_items())


def _in_town(game: Game) -> bool:
    return game.in_town


# In priority order: the first one that applies and was not shown yet is shown.
HINTS: tuple[Hint, ...] = (
    Hint('welcome', lambda g: True, lambda kb: (
        f"Press {first_key(kb.help)} for the commands; turn hints off in the options "
        f"({first_key(kb.options)}).")),
    Hint('hurt', _hurt, lambda kb: (
        f"Hurt? Rest with {first_key(kb.rest)} when nothing is near, or drink a healing potion.")),
    Hint('monster', _monster_in_sight, lambda kb: (
        f"Walk into a monster to attack; {first_key(kb.look)} looks. Its colour shows its health.")),
    Hint('hungry', _hungry, lambda kb: (
        f"You are getting hungry. Eat food from your inventory ({first_key(kb.inventory)}).")),
    Hint('item_here', _item_here, lambda kb: (
        f"Press {first_key(kb.pickup)} to pick up what is here; {first_key(kb.examine)} describes "
        f"what you carry.")),
    Hint('unknown_item', _unknown_item, lambda kb: (
        "Unknown potions and scrolls are identified by using them.")),
    Hint('skill_points', _skill_points, lambda kb: (
        f"You have skill points to spend: press {first_key(kb.skills)}.")),
    Hint('stairs', _stairs_seen, lambda kb: (
        f"> leads down: stand on it and press {first_key(kb.stairs_down)}, "
        f"or {first_key(kb.walk_mode)} then > to walk there.")),
    Hint('town', _in_town, lambda kb: (
        "Bump shopkeepers ($) to trade, folk to talk, the board (%) for quests.")),
)


def due_hint(game: Game) -> Hint | None:
    """The first hint that applies now and has not been shown, or None."""
    seen = game.options.seen_hints
    for hint in HINTS:
        if hint.id not in seen and hint.applies(game):
            return hint
    return None


def check_hints(game: Game) -> str | None:
    """Show at most one due hint as a message (and remember it); returns its text."""
    if not game.options.tutorial_hints or game.borg is not None or game.game_over:
        return None
    hint = due_hint(game)
    if hint is None:
        return None
    text = HINT_PREFIX + hint.text(game.input_handler.kb)
    game.options.seen_hints.add(hint.id)
    save_options(game.options)
    game.messages.append(text)
    return text

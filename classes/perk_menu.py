"""The abilities menu (use an active perk, read the others) and the perk choice on the skill screen.

Keys and text only; the rules are in ``classes/perks.py``. ``Renderer`` draws the lines, so both
screens look the same in the window and in the terminal.
"""
from __future__ import annotations

import textwrap
from curses import KEY_DOWN, KEY_NPAGE, KEY_PPAGE, KEY_UP
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from classes import perks
from classes.ecs import ACTION_COST
from classes.perks import Perk
from classes.targeting import visible_targets

if TYPE_CHECKING:
    from classes.game import Game

# Opens the perk choice from the skill screen, whose letters spend points.
CHOOSE_KEY = ord('*')
ESCAPE = 27
ENTER = frozenset({10, 13})
# A perk in the abilities menu: a line for its name and cost, two for its description at 80 columns.
ROWS_PER_PERK = 3
MAX_ROWS = 26 * ROWS_PER_PERK


@dataclass
class PerkChoice:
    """The slot on show (an index into ``perks.pending``) and the perk marked, not yet taken."""
    slot: int = 0
    marked: Optional[int] = None


# ----------------------------------------------------------------------
# Choosing
# ----------------------------------------------------------------------

def handle_choice_key(game: Game, key: int) -> None:
    """``*`` opens the first pending choice; a letter marks a perk, Enter takes the marked one
    for good, up and down go through the pending choices, Escape goes back to the skills."""
    waiting = perks.pending(game.player)
    choice = game.perk_choice
    if choice is None:
        if waiting:
            game.perk_choice = PerkChoice()
        else:
            game.messages.append("You have no perk to choose.")
        return
    if key == ESCAPE or not waiting:
        game.perk_choice = None
        return
    if key in (KEY_UP, KEY_DOWN):
        game.perk_choice = PerkChoice((choice.slot + (1 if key == KEY_DOWN else -1)) % len(waiting))
        return
    offered = perks.options(*waiting[choice.slot])
    if 0 <= key - ord('a') < len(offered):
        choice.marked = key - ord('a')
    elif key in ENTER and choice.marked is not None:
        perk = offered[choice.marked]
        perks.choose(game.player, perk.id)
        game.messages.append(f"You learn {perk.name}.")
        game.perk_choice = PerkChoice() if perks.pending(game.player) else None


def choice_lines(game: Game, width: int) -> tuple[str, list[str]]:
    """Header and lines of the perk choice."""
    waiting = perks.pending(game.player)
    choice = game.perk_choice
    if choice is None or not waiting:
        return "No perk to choose.", []
    skill, milestone = waiting[choice.slot]
    header = f"Perk for {skill} {milestone}: a letter marks one, Enter takes it for good, escape goes back"
    lines: list[str] = []
    for i, perk in enumerate(perks.options(skill, milestone)):
        marked = '   <- Enter takes this one' if i == choice.marked else ''
        lines.append(f"{chr(97 + i)}) {perk.name}{cost_text(perk)}{marked}")
        lines += textwrap.wrap(perk.description, max(20, width - 5), initial_indent='   ', subsequent_indent='   ')
        lines.append('')
    if len(waiting) > 1:
        lines.append(f"Choice {choice.slot + 1} of {len(waiting)}: Up and Down show the others.")
    return header, lines


# ----------------------------------------------------------------------
# Abilities
# ----------------------------------------------------------------------

def cost_text(perk: Perk) -> str:
    """What using the perk costs, in brackets; nothing for one that is always at work."""
    active = perk.active
    if active is None:
        return ''
    turns = active.energy // ACTION_COST
    parts = ["no time" if turns == 0 else f"{turns} turn{'s' if turns > 1 else ''}"]
    if active.mana:
        parts.append(f"{active.mana} mana")
    if active.range:
        parts.append(f"range {active.range}")
    parts.append(f"every {perk.cooldown} turns")
    return f" ({', '.join(parts)})"


def _entries(game: Game) -> list[Perk]:
    """The menu's perks: those to use first, then the ones always at work."""
    owned = perks.owned(game.player)
    return [p for p in owned if p.active is not None] + [p for p in owned if p.active is None]


def ability_page_size(game: Game) -> int:
    """Perks on one page: each takes up to ``ROWS_PER_PERK`` rows."""
    return max(1, game.menu_page_size(MAX_ROWS, 3) // ROWS_PER_PERK)


def ability_lines(game: Game, width: int) -> tuple[str, list[str]]:
    """Header and the perks of the page on show, each with its description under it."""
    entries = _entries(game)
    size = ability_page_size(game)
    pages = max(1, -(-len(entries) // size))
    page = min(game.backpack_page, pages - 1)
    p = game.player
    header = f"Abilities: a letter uses one, escape exits.  Mana: {int(p.mana)}/{int(p.max_mana)}"
    if pages > 1:
        header += f"  Page {page + 1}/{pages} (+/-)"
    if not entries:
        return header, ["You have no perks. Skills offer them at 250, 500, 700 and 1000."]
    lines: list[str] = []
    for i, perk in enumerate(entries[page * size:(page + 1) * size]):
        key = f"{chr(97 + i)})" if perk.active is not None else ' -'
        turns = p.perks.cooldowns.get(perk.id, 0)
        state = f" [ready in {turns}]" if turns else ''
        lines.append(f"{key} {perk.name}{cost_text(perk)}{state}")
        lines += textwrap.wrap(perk.description, max(20, width - 5), initial_indent='   ', subsequent_indent='   ')
    return header, lines


def open_abilities(game: Game) -> None:
    game.ability_mode = True
    game.backpack_page = 0


def handle_ability_key(game: Game, key: int) -> None:
    size = ability_page_size(game)
    entries = _entries(game)
    if key == ESCAPE:
        game.ability_mode = False
        return
    if key in (ord('+'), ord('='), KEY_NPAGE):
        game.backpack_page = min(game.backpack_page + 1, max(0, (len(entries) - 1) // size))
        return
    if key in (ord('-'), KEY_PPAGE):
        game.backpack_page = max(0, game.backpack_page - 1)
        return
    index = key - ord('a')
    if not 0 <= index < size or index + game.backpack_page * size >= len(entries):
        return
    perk = entries[index + game.backpack_page * size]
    game.ability_mode = False
    start_ability(game, perk)


def start_ability(game: Game, perk: Perk) -> None:
    """Use a perk picked from the menu, after aiming if it needs a target."""
    reason = perks.refusal(game, perk)
    active = perk.active
    if reason or active is None:
        game.messages.append(reason)
        return
    if active.target == 'self':
        perks.use(game, perk)
        return
    foes = active.target == 'foe'
    if foes and not visible_targets(game.enemies, game.visible, (game.player.x, game.player.y)):
        game.messages.append("No target in sight.")
        return
    prompt = (f"{perk.name} (range {active.range}): Tab for monsters, Enter to use, Esc to cancel." if foes else
              f"{perk.name} (range {active.range}): move the cursor, Enter to use, Esc to cancel.")
    game.start_targeting(prompt, lambda x, y: _use_at(game, perk, (x, y)), start_at_nearest=foes)


def _use_at(game: Game, perk: Perk, aim: tuple[int, int]) -> None:
    perks.use(game, perk, aim)

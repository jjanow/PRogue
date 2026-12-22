"""The abilities menu (use an active perk, read the others) and the choice of perks and a
mastery on the skill screen.

Keys and text only; the rules are in ``classes/perks.py`` and ``classes/masteries.py``. ``Renderer`` draws the lines, so both
screens look the same in the window and in the terminal.
"""
from __future__ import annotations

import textwrap
from collections.abc import Sequence
from curses import KEY_DOWN, KEY_NPAGE, KEY_PPAGE, KEY_UP
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from classes import masteries, perks, skill_system
from classes.ecs import ACTION_COST
from classes.masteries import Mastery
from classes.perks import Perk
from classes.targeting import visible_targets

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game

# Opens the choice of perks and a mastery from the skill screen, whose letters spend points.
CHOOSE_KEY = ord('*')
ESCAPE = 27
ENTER = frozenset({10, 13})
# A perk in the abilities menu: a line for its name and cost, two for its description at 80 columns.
ROWS_PER_PERK = 3
MAX_ROWS = 26 * ROWS_PER_PERK


# Stands for the mastery among the choices the screen goes through.
MASTERY = ('', 0)


@dataclass
class PerkChoice:
    """The choice on show (an index into ``_choices``) and what is marked in it, not yet taken."""
    slot: int = 0
    marked: Optional[int] = None


# ----------------------------------------------------------------------
# Choosing
# ----------------------------------------------------------------------

def _choices(player: Entity) -> list[tuple[str, int]]:
    """What the screen shows: the mastery first while it can be chosen, then the pending perks. A
    character without a mastery can read about them at any time, after its perks."""
    waiting = perks.pending(player)
    if masteries.options(player):
        return [MASTERY, *waiting]
    readable = player.skills.learns and masteries.of(player) is None and masteries.MASTERIES
    return [*waiting, MASTERY] if readable else waiting


def choice_open(player: Entity) -> bool:
    """True if a perk or the mastery can be chosen now."""
    return bool(perks.pending(player) or masteries.options(player))


def _listed(player: Entity) -> list[Mastery]:
    """Every mastery, those on offer first."""
    offered = masteries.options(player)
    return offered + [m for m in masteries.MASTERIES.values() if m not in offered]


def handle_choice_key(game: Game, key: int) -> None:
    """``*`` opens the first choice; a letter marks a perk or opens a mastery to read, Enter takes
    the marked one for good, up and down go through the choices, Escape goes back."""
    player = game.player
    shown = _choices(player)
    choice = game.perk_choice
    if choice is None:
        if shown:
            game.perk_choice = PerkChoice()
        else:
            game.messages.append("You have no perk or mastery to choose.")
        return
    if key == ESCAPE or not shown:
        reading = shown and shown[choice.slot] == MASTERY and choice.marked is not None
        game.perk_choice = PerkChoice(choice.slot) if reading else None
        return
    if key in (KEY_UP, KEY_DOWN):
        game.perk_choice = PerkChoice((choice.slot + (1 if key == KEY_DOWN else -1)) % len(shown))
        return
    if shown[choice.slot] == MASTERY:
        listed: list[Mastery] | list[Perk] = _listed(player)
    else:
        listed = perks.options(*shown[choice.slot])
    if 0 <= key - ord('a') < len(listed):
        choice.marked = key - ord('a')
    elif key in ENTER and choice.marked is not None:
        picked = listed[choice.marked]
        if isinstance(picked, Perk):
            taken = perks.choose(player, picked.id)
            line = f"You learn {picked.name}."
        else:
            taken = masteries.choose(player, picked.id)
            line = f"You are a {picked.name} now."
        if taken:
            game.messages.append(line)
            game.perk_choice = PerkChoice() if choice_open(player) else None


def _wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, max(20, width - 5), initial_indent='   ', subsequent_indent='   ')


def side_text(side: Sequence[str]) -> str:
    """A side of a mastery in words: "Archery", "Swords or Daggers"."""
    return ' or '.join(part for part in (', '.join(side[:-1]), side[-1]) if part)


def lacks_text(player: Entity, mastery: Mastery) -> str:
    """What keeps the player from choosing ``mastery``, or ''."""
    short = [f"{side_text(side)} {mastery.needs} (yours: {skill_system.value(player, masteries.best(player, side))})"
             for side in mastery.skills if skill_system.value(player, masteries.best(player, side)) < mastery.needs]
    if player.level < masteries.LEVEL:
        short.insert(0, f"level {masteries.LEVEL}")
    return ', '.join(short)


def mastery_lines(player: Entity, mastery: Mastery, width: int) -> list[str]:
    """A mastery's abilities, each with when it opens."""
    names = ' and '.join(side_text(side) for side in mastery.skills)
    lines = [*_wrap(f"{names}. {mastery.description}", width), '']
    for ability in mastery.abilities:
        when = "from the start" if ability.milestone == mastery.needs else f"at {ability.milestone} in both skills"
        lines.append(f"{ability.name}{cost_text(ability)}: {when}")
        lines += _wrap(ability.description, width)
    return lines


def _mastery_choice_lines(player: Entity, marked: Optional[int], width: int) -> tuple[str, list[str]]:
    listed = _listed(player)
    lines: list[str] = []
    if marked is not None:
        mastery = listed[marked]
        lacking = lacks_text(player, mastery)
        lines = mastery_lines(player, mastery, width)
        if lacking:
            return f"{mastery.name}: not yet, Esc back", [*lines, '', *_wrap(f"Needs {lacking}.", width)]
        return f"{mastery.name}: Enter takes it for good, there is only one; Esc back", lines
    for i, mastery in enumerate(listed):
        lacking = lacks_text(player, mastery)
        if lacking:
            lines += textwrap.wrap(f"{chr(97 + i)}) {mastery.name}: needs {lacking}", max(20, width - 2),
                                   subsequent_indent='   ')
            continue
        skills = ', '.join(f"{skill} {skill_system.value(player, skill)}"
                           for skill in (masteries.best(player, side) for side in mastery.skills))
        lines += [f"{chr(97 + i)}) {mastery.name} ({skills})", *_wrap(mastery.description, width)]
    return "Mastery, one for good: a letter shows what it gives, Esc back", lines


def choice_lines(game: Game, width: int) -> tuple[str, list[str]]:
    """Header and lines of the choice on show."""
    shown = _choices(game.player)
    choice = game.perk_choice
    if choice is None or not shown:
        return "Nothing to choose.", []
    lines: list[str] = []
    if shown[choice.slot] == MASTERY:
        header, lines = _mastery_choice_lines(game.player, choice.marked, width)
    else:
        skill, milestone = shown[choice.slot]
        header = f"Perk for {skill} {milestone}: letter marks, Enter takes it for good, Esc back"
        for i, perk in enumerate(perks.options(skill, milestone)):
            marked = '   <- Enter takes this one' if i == choice.marked else ''
            lines += [f"{chr(97 + i)}) {perk.name}{cost_text(perk)}{marked}", *_wrap(perk.description, width), '']
    if len(shown) > 1:
        lines.append(f"Choice {choice.slot + 1} of {len(shown)}: Up and Down show the others.")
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
        return header, ["You have no perks. Skills offer them at 250, 500, 700 and 1000; a mastery comes at level 10."]
    lines: list[str] = []
    for i, perk in enumerate(entries[page * size:(page + 1) * size]):
        key = f"{chr(97 + i)})" if perk.active is not None else ' -'
        turns = p.perks.cooldowns.get(perk.id, 0)
        state = f" [ready in {turns}]" if turns else ''
        lines.append(f"{key} {perk.name}{cost_text(perk)}{state}")
        lines += _wrap(perk.description, width)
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

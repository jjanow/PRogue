"""The character sheet (``@``): pages of lines, drawn by ``Renderer.draw_character_stats_screen``.

``PAGES`` lists the pages in order, each a title and a function ``(game, width) -> lines``; a page longer than
the screen is split. To add a page, add an entry. A line that starts in the first column is a heading.

No number is worked out here. An ``Entry`` holds a value the game itself uses with the sources it is the
sum of, both from the functions combat and movement call (``classes/character_values.py``,
``classes/skill_system.py``). ``attribute_entries``, ``combat_entries`` and ``other_entries`` give them all.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from textwrap import wrap
from typing import TYPE_CHECKING, NamedTuple

from classes import backgrounds, bonuses, character_values as values, effects, masteries, perk_menu, perks, skill_system
from classes.bonuses import Source, total
from classes.ecs import STAT_NAMES
from classes.equipment_affixes import gear_recovery
from classes.morgue import seed_text
from classes.quests import active_quest_lines
from classes.spell_system import mana_regen_per_turn
from classes.stat_effects import drain_resist_chance, sleep_notice_range

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game

COMBAT_PAGE = "Combat"
LABEL_WIDTH = 20
VALUE_WIDTH = 8
# Keeps a source and its number on one line when wrapping; shown as a space.
_GLUE = '\0'


def _no_sources() -> list[Source]:
    return []


@dataclass(frozen=True)
class Entry:
    """One number: ``value`` as the game uses it, how it is written, and the ``sources`` it is the sum of."""
    label: str
    value: float
    text: str
    sources: list[Source] = field(default_factory=_no_sources)
    note: str = ""
    share: bool = False


class Page(NamedTuple):
    title: str
    lines: list[str]


def _number(value: float) -> str:
    return f"{round(value, 2):g}"


def _entry(label: str, sources: list[Source], note: str = "") -> Entry:
    value = total(sources)
    return Entry(label, value, _number(value), sources, note)


def _share_entry(label: str, sources: list[Source]) -> Entry:
    value = total(sources)
    return Entry(label, value, f"{100 * value:.0f}%", sources, share=True)


# ----------------------------------------------------------------------
# The numbers
# ----------------------------------------------------------------------

def attribute_entries(player: Entity) -> list[Entry]:
    return [_entry(stat.capitalize(), values.stat_sources(player, stat)) for stat in (*STAT_NAMES, 'speed')]


def combat_entries(game: Game) -> list[tuple[str, list[Entry]]]:
    """Every combat number, under a heading for each way to fight and for defense."""
    player = game.player
    groups: list[tuple[str, list[Entry]]] = []
    hands = [(player.melee_weapon, False)] + ([(player.offhand_weapon, True)] if player.offhand_weapon else [])
    for weapon, offhand in hands:
        low, high = values.weapon_dice(weapon)
        damage = values.melee_damage_range(player, weapon, offhand)
        note = f"roll {low}-{high}, +/-{values.DAMAGE_SWING}"
        if offhand:
            note += f", {100 * skill_system.offhand_modifiers(player)[1]:.0f}% of"
        bonus = values.damage_sources(player, weapon)
        title = "Off hand" if offhand else "Melee"
        groups.append((f"{title}: {player.item_name(weapon) if weapon else 'bare hands'}", [
            _entry("To hit", values.attack_sources(player, weapon, offhand)),
            Entry("Damage", total(bonus), f"{damage[0]}-{damage[1]}", bonus, note)]))
    launcher, quiver = game.missile_weapon(), game.quiver()
    if launcher is not None:
        bonus = values.ranged_damage_sources(player, launcher)
        text, note = _number(total(bonus)), "added to the roll"
        if quiver is not None:
            low, high = values.missile_dice(values.shot_dice(quiver[0], launcher))
            text, note = '-'.join(str(values.shot(roll, total(bonus))) for roll in (low, high)), f"roll {low}-{high}"
        groups.append((f"Shooting: {player.item_name(launcher)}", [
            _entry("To hit, near", values.ranged_attack_sources(player, launcher)),
            Entry("Damage", total(bonus), text, bonus, note)]))
    groups.append(("Throwing: something that is no weapon", [
        _entry("To hit, near", values.ranged_attack_sources(player, None, fired=False)),
        _entry("Damage bonus", values.ranged_damage_sources(player, None, fired=False))]))
    defending = [
        Entry("Defense", player.defense, _number(player.defense), values.defense_sources(player)),
        Entry("Damage absorbed", player.armor, _number(player.armor), values.armor_sources(player))]
    for kind in values.damage_types(player):
        if sources := values.resistance_sources(player, kind):
            defending.append(_share_entry(f"{kind.capitalize()} resist", sources))
    groups.append(("Defending", defending))
    return groups


def other_entries(game: Game) -> list[Entry]:
    """Recovery, senses and learning."""
    player = game.player
    healing = skill_system.regen_sources(player)
    willpower = player.get_stat('willpower')
    hp, mana = gear_recovery(player)
    entries = [
        Entry("Turns per HP healed", total(healing), _number(total(healing)), healing),
        _entry("Mana a turn", [("Willpower", mana_regen_per_turn(willpower)), *values.mana_bonus_sources(player)]),
    ]
    if hp or mana:
        entries.append(Entry("Gear recovery", hp, f"{hp:g} HP", note=f"and {mana:g} mana a turn"))
    entries += [
        _entry("Sight in the dark", values.sight_sources(player, game.open_sight)),
        _entry("Senses creatures", skill_system.sensing_sources(player), "tiles off, out of sight"),
        _entry("Finds traps", values.trap_sense_sources(player)),
        Entry("Sees sleepers", sleep_notice_range(player.get_stat('perception')),
              _number(sleep_notice_range(player.get_stat('perception'))), note="tiles off"),
        Entry("Resists drain", drain_resist_chance(willpower), f"{100 * drain_resist_chance(willpower):.0f}%",
              note="chance, from Willpower"),
        _share_entry("Footstep noise", skill_system.noise_sources(player)),
        _share_entry("Skill practice", bonuses.share_sources(player, 'practice')),
        _share_entry("XP from kills", bonuses.share_sources(player, 'kill_xp')),
        _share_entry("Food's worth", bonuses.share_sources(player, 'food')),
        _entry("Skill points a level", skill_system.level_point_sources(player)),
    ]
    return entries


# ----------------------------------------------------------------------
# As lines
# ----------------------------------------------------------------------

def _source_text(player: Entity, entry: Entry) -> str:
    """The note and the sources that count ("Base 5, Strength +6"); nothing when there is only a base."""
    parts = [(source, amount) for source, amount in entry.sources if round(amount, 2)]
    texts: list[str] = []
    if len(parts) > 1 or (parts and parts[0][0] != "Base"):
        for source, amount in parts:
            name = source if isinstance(source, str) else f"[{player.item_name(source)}]"
            shown = f"{100 * amount:+.0f}%" if entry.share else f"{round(amount, 2):+g}"
            texts.append(f"{name.replace(' ', _GLUE)}{_GLUE}{shown.lstrip('+') if source == 'Base' else shown}")
    listed = ', '.join(texts)
    return f"{entry.note}: {listed}" if entry.note and listed else entry.note or listed


def entry_lines(player: Entity, entry: Entry, width: int) -> list[str]:
    start = f"  {entry.label:<{LABEL_WIDTH}}{entry.text:>{VALUE_WIDTH}}  "
    rows = wrap(_source_text(player, entry), max(20, width - 1 - len(start))) or ['']
    rows = [row.replace(_GLUE, ' ') for row in rows]
    return [(start + rows[0]).rstrip(), *(' ' * len(start) + row for row in rows[1:])]


def _all_lines(player: Entity, entries: list[Entry], width: int) -> list[str]:
    return [line for entry in entries for line in entry_lines(player, entry, width)]


def _pairs(rows: list[tuple[str, str]], width: int) -> list[str]:
    """Facts in two columns."""
    half = (width - 1) // 2
    return [f"  {left}"[:half - 1].ljust(half) + right[:width - 1 - half] for left, right in rows]


def _wrapped(text: str, width: int, indent: str = '  ') -> list[str]:
    return wrap(text, width - 1, initial_indent=indent, subsequent_indent=indent + '  ')


def _character_page(game: Game, width: int) -> list[str]:
    p = game.player
    background = backgrounds.of(p)
    mastery = masteries.of(p)
    traits = ', '.join(trait.name for trait in backgrounds.traits_of(p))
    lines = _pairs([
        (f"Name: {p.name.title()}", f"Class: {p.player_class or 'None'}{f' ({mastery.name})' if mastery else ''}"),
        (f"Race: {p.race or 'Unknown'}", f"Sex: {p.sex or 'Unknown'}  Gender: {(p.gender or 'Unknown').title()}"),
        (f"Background: {background.name if background else 'None'}", f"Traits: {traits or 'None'}"),
        (f"Level: {p.level}  XP: {p.xp}/{p.xp_to_next_level}", f"Money: {p.money} gold"),
        (f"HP: {p.health:g}/{p.max_health:g}", f"Mana: {int(p.mana)}/{int(p.max_mana)}  Psi: {p.psi:g}/{p.max_psi:g}"),
        (f"Hunger: {p.hunger_state_name} ({p.hunger})", f"Seed: {seed_text(game.seed)}"),
    ], width)
    contact = backgrounds.waiting_contact(p)
    if contact is not None:
        lines += _wrapped(f"{contact.npc}, whom you meet in any town, has something for you.", width)
    lines += ["", "Attributes"]
    lines += _all_lines(p, attribute_entries(p), width)
    pace = effects.monster_time_scale(p)
    if pace != 1:
        lines.append(f"  Monsters act {pace:.2f} times for each of your turns.")
    return lines


def _skills_page(game: Game, width: int) -> list[str]:
    p = game.player
    names = sorted((n for n in skill_system.skill_names() if skill_system.value(p, n)),
                   key=lambda n: -skill_system.value(p, n))
    lines = [f"Trained (unspent points: {p.skills.points}, spend them on the skill screen)"]
    for name in names:
        lines.append(f"  {name:<16}{skill_system.value(p, name):>5}  {skill_system.title(p, name):<13}"
                     f"{skill_system.effect_text(p, name)}")
    untrained = [n for n in skill_system.skill_names() if n not in names]
    if untrained:
        lines += ["", "Untrained", *_wrapped(', '.join(untrained), width)]
    return lines


def _combat_page(game: Game, width: int) -> list[str]:
    lines: list[str] = []
    for heading, entries in combat_entries(game):
        lines += [heading, *_all_lines(game.player, entries, width)]
    return lines


def _effects_page(game: Game, width: int) -> list[str]:
    p = game.player
    lines = ["Status effects"]
    for active in p.status_comp.effects.values():
        name = effects.effect_name(effects.EFFECTS[active.id])
        lines.append(f"  {name:<{LABEL_WIDTH}}{active.turns:>{VALUE_WIDTH}} turns left")
    if not p.status_comp.effects:
        lines.append("  None")
    for trait in backgrounds.traits_of(p):
        good, bad = bonuses.describe_all(trait.modifiers)
        lines += [f"{trait.name}", *_wrapped(trait.description, width),
                  *_wrapped('; '.join(part for part in (good, bad) if part), width)]
    return [*lines, "Recovery, senses and learning", *_all_lines(p, other_entries(game), width)]


def _perks_page(game: Game, width: int) -> list[str]:
    """The mastery and perks chosen, what they do, and the choices that wait."""
    p = game.player
    mastery = masteries.of(p)
    if mastery is None:
        lines = [f"Mastery: none (one from level {masteries.LEVEL}; {chr(perk_menu.CHOOSE_KEY)} on the skill screen lists them)"]
    else:
        lines = [f"Mastery: {mastery.name}", *perk_menu.mastery_lines(p, mastery, width)]
    lines += ["", "Perks"]
    chosen = [perk for perk in perks.owned(p) if not perk.mastery]
    for perk in chosen:
        lines.append(f"  {perk.name} ({perk.skill} {perk.milestone}){perk_menu.cost_text(perk)}")
        lines += _wrapped(perk.description, width, '    ')
    if not chosen:
        lines.append("  None")
    waiting = perks.pending(p)
    if waiting:
        lines += ["", f"To choose ({chr(perk_menu.CHOOSE_KEY)} on the skill screen)"]
        lines += [f"  {skill} {milestone}: {' or '.join(perk.name for perk in perks.options(skill, milestone))}"
                  for skill, milestone in waiting]
    offered = masteries.options(p)
    if offered:
        lines += ["", f"Masteries to choose from: {', '.join(m.name for m in offered)}"]
    return lines


def _deeds_page(game: Game, width: int) -> list[str]:
    """What the game keeps a record of."""
    locations = game.world.locations
    conquered = [locations[d].name for d in sorted(game.cleared_dungeons) if d in locations]
    quests = game.town.quests
    lines = ["Deeds",
             f"  Turns played: {game.turn_count}",
             f"  Deepest level reached: {game.max_depth or 'none yet'}"]
    lines += _wrapped(f"Dungeons conquered: {', '.join(conquered) or 'none yet'}", width)
    lines += _wrapped(f"Named monsters slain: {', '.join(sorted(game.slain_uniques)) or 'none yet'}", width)
    lines += [f"  Quests completed: {quests.completed}",
              f"  Skill books learned from: {len(game.player.skills.books_read)}", "", "Quests"]
    return lines + [f"  {line}" for line in game.main_quest_lines() + active_quest_lines(game)]


PAGES: list[tuple[str, Callable[['Game', int], list[str]]]] = [
    ("Character", _character_page),
    ("Skills", _skills_page),
    (COMBAT_PAGE, _combat_page),
    ("Perks", _perks_page),
    ("Effects", _effects_page),
    ("Deeds", _deeds_page),
]


def sheet_pages(game: Game, height: int | None = None, width: int | None = None) -> list[Page]:
    """Every page as it fits on the screen: a longer one goes on under the same title."""
    if height is None or width is None:
        rows, cols = game.stdscr.getmaxyx() if game.stdscr is not None else (24, 80)
        height, width = height or rows, width or cols
    room = max(1, height - 2)
    pages: list[Page] = []
    for title, build in PAGES:
        lines = build(game, width)
        pages += [Page(title, lines[start:start + room]) for start in range(0, max(1, len(lines)), room)]
    return pages

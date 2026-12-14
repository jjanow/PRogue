from __future__ import annotations

import curses
from textwrap import wrap
from typing import TYPE_CHECKING

from classes.ecs import STAT_NAMES
from classes.inventory_view import Category, INVENTORY_LIST_START
from classes.item import Equipment, Item
from classes.item_loader import is_artifact, spellbook_spells
from classes.message_log import log_window, plural
from classes.morgue import seed_text
from classes.save_manager import SaveInfo
from classes.shop import SHOP_PAGE_SIZE, SHOPKEEPER_TILE, sell_offer
from classes.town import BANK_TILE, BOARD_TILE, BRIDGE_TILE, COUNTER_TILE, INDOOR_FLOOR
from classes import skill_system
from classes.dungeon_themes import get_theme
from classes.spell_system import get_spell
from classes.item_info import describe_item
from classes.keybindings_loader import HELP_NOTES, first_key, help_lines
from classes.message_log import MORE_MARKER
from classes.options import SPEED_MAX, SPEEDS, TOGGLES
from classes.overworld import (
    BRIDGE_TILE as WORLD_BRIDGE_TILE, DUNGEON_TILE, FOREST_TILE, HILL_TILE, MARSH_TILE, MOUNTAIN_TILE,
    ROAD_TILE, SAND_TILE, TOWN_TILE, TRAVEL_PAGE_SIZE, TREE_TILE, WATER_TILE,
)
from classes.targeting import describe_tile, enemy_seen, health_colour, project_path, shows_asleep

if TYPE_CHECKING:
    from collections.abc import Callable

    from classes.entity import Entity
    from classes.game import Game

# Below this size (rows, columns) the game shows a "terminal too small" notice instead.
MIN_TERMINAL_ROWS = 10
MIN_TERMINAL_COLS = 40


def terminal_too_small(stdscr: curses.window) -> bool:
    height, width = stdscr.getmaxyx()
    return height < MIN_TERMINAL_ROWS or width < MIN_TERMINAL_COLS


def draw_too_small(stdscr: curses.window) -> None:
    """Ask for a bigger terminal, as far as the screen allows (never raises ``curses.error``)."""
    height, width = stdscr.getmaxyx()
    lines = ["Terminal too small.",
             f"Need {MIN_TERMINAL_COLS}x{MIN_TERMINAL_ROWS}, have {width}x{height}."]
    try:
        stdscr.erase()
        for row, text in enumerate(lines[:max(0, height)]):
            stdscr.addstr(row, 0, text[:max(0, width - 1)])
        stdscr.refresh()
    except curses.error:
        pass


def draw_safely(stdscr: curses.window, draw: Callable[[curses.window], None]) -> None:
    """Run one screen's ``draw``: on a terminal below the minimum show the notice instead, and
    treat a ``curses.error`` (text past the edge of a shrunken screen) as a clipped frame."""
    if terminal_too_small(stdscr):
        draw_too_small(stdscr)
        return
    try:
        draw(stdscr)
    except curses.error:
        try:
            stdscr.refresh()
        except curses.error:
            pass


ITEM_ICONS = {
    'weapon': '/',
    'missile weapon': '}',
    'helmet': '^',
    'armor': '[',
    'cloak': 'B',
    'shield': ')',
    'boots': '(',
    'bracers': '|',
    'gauntlets': ']',
    'girdle': ':',
    'amulet': '"',
    'ring (right)': '=',
    'ring (left)': '=',
}

ARTIFACT_ICON = '&'
BOOK_ICON = '?'
AMMO_ICON = '{'
# Consumables by material type; anything else is a potion-like '!'. Scrolls and
# spellbooks share '?' (books drawn cyan, as in Angband).
CONSUMABLE_ICONS = {
    'potion': '!',
    'drink': '!',
    'scroll': '?',
    'book': BOOK_ICON,
    'food': ',',
    'herb': ';',
    'gold': '$',
}
DEFAULT_CONSUMABLE_ICON = '!'
# Item colour pairs: yellow, books cyan.
ITEM_COLOUR_PAIR = 4
BOOK_COLOUR_PAIR = 6
# A found trap: '^' in magenta (helmets are '^' in yellow).
TRAP_GLYPH = '^'
TRAP_COLOR_PAIR = 7

class Renderer:
    def __init__(self, game: Game) -> None:
        self.game = game
        # The message page shown while a "more" prompt waits for a key (pRoguelike's main loop).
        self.more_page: list[str] | None = None

    def _icon_for(self, item: Item) -> str:
        if is_artifact(item):
            return ARTIFACT_ICON
        if isinstance(item, Equipment):
            return ITEM_ICONS.get(item.slot, '?')
        if item.is_ammo:
            return AMMO_ICON
        return CONSUMABLE_ICONS.get(item.material_type or '', DEFAULT_CONSUMABLE_ICON)

    @staticmethod
    def _item_colour(item: Item) -> int:
        return BOOK_COLOUR_PAIR if item.material_type == 'book' and not isinstance(item, Equipment) else ITEM_COLOUR_PAIR

    def _format_item_stats(self, item: Item) -> str:
        info: list[str] = []
        if isinstance(item, Equipment):
            equipped: Equipment | None = None
            for _slot_key, slot in self.game.player.equipment.items():
                if slot['name'] == item.slot:
                    equipped = slot['item']
                    break
            if item.damage is not None:
                dmg = (
                    f"{item.damage.get('min',0)}-{item.damage.get('max',0)}"
                    if isinstance(item.damage, dict)
                    else str(item.damage)
                )
                if equipped and equipped.damage is not None:
                    eqd = (
                        f"{equipped.damage.get('min',0)}-{equipped.damage.get('max',0)}"
                        if isinstance(equipped.damage, dict)
                        else str(equipped.damage)
                    )
                    info.append(f"DMG {eqd}->{dmg}")
                else:
                    info.append(f"DMG {dmg}")
            if item.ac:
                if equipped and equipped.ac:
                    info.append(f"AC {equipped.ac}->{item.ac}")
                else:
                    info.append(f"AC {item.ac}")
            if item.attack_accuracy:
                if equipped and equipped.attack_accuracy:
                    info.append(f"ACC {equipped.attack_accuracy:g}->{item.attack_accuracy:g}")
                else:
                    info.append(f"ACC {item.attack_accuracy:g}")
            ident = self.game.identification
            if ident.is_kind_known(item) and item.enchant_known:
                label, bonus = ('Power', item.damage_bonus) if item.is_weapon else ('Def', item.defense_bonus)
                if equipped is not None and ident.is_kind_known(equipped) and equipped.enchant_known:
                    previous = equipped.damage_bonus if item.is_weapon else equipped.defense_bonus
                    info.append(f"{label} {previous:g}->{bonus:g}")
                elif bonus:
                    info.append(f"{label} {bonus:+g}")
            info.append(f"WT {item.weight}")
        elif not self.game.identification.is_kind_known(item):
            info.append(f"WT {item.weight}")
        else:
            if getattr(item, 'effect_type', None) == 'heal':
                info.append(f"Heal {item.value}")
            elif item.effect_type == 'learn_spell':
                spell = get_spell(spellbook_spells.get(item.name, ''))
                if spell is not None:
                    info.append(f"Teaches {spell.name} (level {spell.level}, {spell.mana_cost} mana)")
            elif getattr(item, 'effect_type', None) == 'restore_mana':
                info.append(f"Mana {item.value}")
            else_effect: str = getattr(item, 'effect_type', '') or ''
            if else_effect.startswith('boost_'):
                stat = else_effect.split('_', 1)[1].title()
                info.append(f"+{item.value} {stat}")
            info.append(f"WT {item.weight}")
        return ' '.join(info)

    def draw(self, stdscr: curses.window) -> None:
        """The map screen with the HUD; safe on any terminal size (see ``draw_safely``)."""
        draw_safely(stdscr, self._draw_map_screen)

    def _draw_map_screen(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        # Rows available for the map viewport (6 rows reserved for status + messages)
        vp_h = max(1, height - 6)
        vp_w = max(1, width)

        map_grid = self.game.map
        map_h = len(map_grid)
        map_w = len(map_grid[0]) if map_grid else 0

        # Camera: keep player centred, clamped to map bounds
        px, py = self.game.player.x, self.game.player.y
        cam_x = max(0, min(px - vp_w // 2, map_w - vp_w)) if map_w > vp_w else 0
        cam_y = max(0, min(py - vp_h // 2, map_h - vp_h)) if map_h > vp_h else 0

        # Centre the map in the viewport when it is smaller than the terminal
        off_x = (vp_w - map_w) // 2 if map_w < vp_w else 0
        off_y = (vp_h - map_h) // 2 if map_h < vp_h else 0

        # Wall colour is the level theme's flavour (the town keeps the default).
        wall_pair = get_theme('' if self.game.in_town else self.game.level_theme).wall_pair

        for sy in range(min(vp_h, map_h)):
            my = sy + cam_y
            for sx in range(min(vp_w, map_w)):
                mx = sx + cam_x
                if not self.game.explored[my][mx]:
                    stdscr.addch(sy + off_y, sx + off_x, ' ')
                    continue

                visible = self.game.visible[my][mx]
                attr = curses.A_NORMAL if visible else curses.A_DIM
                cell = map_grid[my][mx]

                if self.game.in_overworld:
                    pair = {TOWN_TILE: 6, DUNGEON_TILE: 4, ROAD_TILE: 6, HILL_TILE: 4, MARSH_TILE: 3,
                            FOREST_TILE: 8, TREE_TILE: 8, WATER_TILE: 9, SAND_TILE: 4,
                            MOUNTAIN_TILE: 1, WORLD_BRIDGE_TILE: 6}.get(cell, 1)
                    bold = curses.A_BOLD if cell in (TOWN_TILE, DUNGEON_TILE) else 0
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(pair) | attr | bold)
                elif cell == '#':
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(wall_pair) | attr)
                elif cell in ('+',):
                    locked = (mx, my) in self.game.locked_doors
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(4 if locked else 6) | attr)
                elif cell == '/':
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(6) | attr)
                elif cell == 'T':
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(8) | attr)
                elif cell == SHOPKEEPER_TILE:
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(4) | curses.A_BOLD | attr)
                elif cell in (BOARD_TILE, BANK_TILE) and self.game.in_town:
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(6) | curses.A_BOLD | attr)
                elif cell in (BRIDGE_TILE, COUNTER_TILE) and self.game.in_town:
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(6) | attr)
                elif cell == '~':
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(9) | attr)
                elif cell == INDOOR_FLOOR and self.game.in_town:
                    stdscr.addch(sy + off_y, sx + off_x, '.', curses.color_pair(1) | attr)
                else:
                    stdscr.addch(sy + off_y, sx + off_x, cell, curses.color_pair(1) | attr)

        # Found traps only; hidden ones are never drawn.
        for trap in self.game.traps:
            if trap.hidden or not self.game.explored[trap.y][trap.x]:
                continue
            sy, sx = trap.y - cam_y, trap.x - cam_x
            if not (0 <= sy < vp_h and 0 <= sx < vp_w):
                continue
            attr = curses.A_NORMAL if self.game.visible[trap.y][trap.x] else curses.A_DIM
            stdscr.addch(sy + off_y, sx + off_x, TRAP_GLYPH, curses.color_pair(TRAP_COLOR_PAIR) | attr)

        for item in self.game.items:
            iy, ix = item.y, item.x
            if iy is None or ix is None:
                continue
            sy, sx = iy - cam_y, ix - cam_x
            if not (0 <= sy < vp_h and 0 <= sx < vp_w):
                continue
            if not (
                self.game.visible[iy][ix]
                or (item.seen and self.game.explored[iy][ix])
            ):
                continue
            icon = self._icon_for(item)
            attr = curses.A_NORMAL if self.game.visible[iy][ix] else curses.A_DIM
            stdscr.addch(sy + off_y, sx + off_x, icon, curses.color_pair(self._item_colour(item)) | attr)

        if self.game.in_town:
            for npc in self.game.town.npcs:
                sy, sx = npc.y - cam_y, npc.x - cam_x
                if 0 <= sy < vp_h and 0 <= sx < vp_w and self.game.visible[npc.y][npc.x]:
                    stdscr.addch(sy + off_y, sx + off_x, npc.char, curses.color_pair(6))

        origin = (self.game.player.x, self.game.player.y)
        for enemy in self.game.enemies:
            sy, sx = enemy.y - cam_y, enemy.x - cam_x
            if (
                0 <= sy < vp_h
                and 0 <= sx < vp_w
                and enemy_seen(enemy, self.game.visible, origin)
            ):
                pair, bold = health_colour(enemy.health, enemy.max_health)
                attr = curses.color_pair(pair) | (curses.A_BOLD if bold else 0)
                if shows_asleep(enemy, self.game.player):
                    attr |= curses.A_REVERSE
                stdscr.addch(sy + off_y, sx + off_x, enemy.char, attr)

        py_s, px_s = self.game.player.y - cam_y, self.game.player.x - cam_x
        if 0 <= py_s < vp_h and 0 <= px_s < vp_w:
            stdscr.addch(py_s + off_y, px_s + off_x, self.game.player.char, curses.color_pair(2))

        targeting = self.game.targeting if self.game.targeting_mode else None
        if targeting is not None:
            def to_screen(mx: int, my: int) -> tuple[int, int] | None:
                sy, sx = my - cam_y, mx - cam_x
                if 0 <= sy < vp_h and 0 <= sx < vp_w and sy < map_h and sx < map_w:
                    return sy + off_y, sx + off_x
                return None

            for tx, ty in self.targeting_path()[:-1]:
                pos = to_screen(tx, ty)
                if pos is not None:
                    stdscr.addch(pos[0], pos[1], '*', curses.color_pair(6))
            pos = to_screen(targeting.x, targeting.y)
            if pos is not None:
                ch = stdscr.inch(pos[0], pos[1]) & 0xFF
                target = self.targeted_enemy()
                pair = 4 if target is None else health_colour(target.health, target.max_health)[0]
                stdscr.addch(pos[0], pos[1], chr(ch) if ch else ' ', curses.color_pair(pair) | curses.A_REVERSE)

        # Status bar
        health_line = f"Health: {self.game.player.health}/{self.game.player.max_health} | Damage: {self.game.player.damage:.1f} | Defense: {self.game.player.defense:.1f}"
        stdscr.addstr(height - 6, 0, health_line[:width - 1])
        col = len(health_line)
        for label in self.status_labels():
            text = f" | {label}"
            if col + len(text) >= width:
                break
            stdscr.addstr(height - 6, col, text, curses.color_pair(4))
            col += len(text)
        location = self.game.location_name
        p = self.game.player
        # With a class, "Warrior Lv 12" keeps the line inside 80 columns.
        level_part = f"{p.player_class} Lv {p.level}" if p.player_class else f"Level: {p.level}"
        level_line = (f"{level_part} | XP: {p.xp}/{p.xp_to_next_level} | "
                      f"Mana: {int(p.mana)}/{int(p.max_mana)} | Location: {location}")
        stdscr.addstr(height - 5, 0, level_line[:width - 1])

        if self.game.borg is not None:
            stdscr.addstr(height - 4, 0, "The borg is playing (any key takes back control)"[:width - 1],
                          curses.color_pair(6))
        elif self.game.rest_mode:
            stdscr.addstr(height - 4, 0, "Resting..."[:width - 1], curses.color_pair(6))

        colours = self.message_line_colours()
        for i, message in enumerate(self.message_lines()):
            if height - 3 + i < height:
                stdscr.addstr(height - 3 + i, 0, str(message)[:width - 1], colours[i] if i < len(colours) else 0)

        stdscr.refresh()

    def targeting_path(self) -> list[tuple[int, int]]:
        """The projected path from the player to the targeting cursor (empty when not targeting)."""
        state = self.game.targeting
        if not self.game.targeting_mode or state is None:
            return []
        start = (self.game.player.x, self.game.player.y)
        return project_path(self.game.map, start, (state.x, state.y))

    def targeted_enemy(self) -> Entity | None:
        """The monster the player sees under the targeting cursor, if any."""
        state = self.game.targeting
        if not self.game.targeting_mode or state is None:
            return None
        origin = (self.game.player.x, self.game.player.y)
        return next((e for e in self.game.enemies
                     if (e.x, e.y) == (state.x, state.y) and self.game.visible[e.y][e.x]
                     and enemy_seen(e, self.game.visible, origin)), None)

    def message_lines(self) -> list[str]:
        """The three lines under the HUD: a "more" page, the prompt and description when
        targeting, else recent messages."""
        if self.more_page is not None:
            return self.more_page
        state = self.game.targeting
        if self.game.targeting_mode and state is not None:
            return ([state.prompt] + describe_tile(self.game, state.x, state.y))[:3]
        return [str(m) for m in self.game.messages[-3:]]

    def message_line_colours(self) -> list[int]:
        """Curses attributes for ``message_lines``: when targeting a monster, its line (the
        second) in its health colour; a "more" marker in reverse video."""
        if self.more_page is not None:
            return [curses.A_REVERSE if line == MORE_MARKER else 0 for line in self.more_page]
        target = self.targeted_enemy()
        if target is None:
            return []
        pair, bold = health_colour(target.health, target.max_health)
        return [0, curses.color_pair(pair) | (curses.A_BOLD if bold else 0)]

    def message_log_lines(self, page: int) -> list[str]:
        """The slice of the message history shown on one log page."""
        messages = self.game.messages
        start, end = log_window(len(messages), page, self.game.message_log_offset)
        return [str(m) for m in messages[start:end]]

    def draw_message_log(self, stdscr: curses.window) -> None:
        """Full-screen, pageable message history (newest at the bottom)."""
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        page = max(1, height - 2)
        total = len(self.game.messages)
        header = "Message log (Up/Down scroll, PgUp/PgDn page, Home/End, Esc to close)"
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        lines = self.message_log_lines(page)
        for i, line in enumerate(lines, start=1):
            stdscr.addstr(i, 0, line[:width - 1], curses.color_pair(4))
        start, end = log_window(total, page, self.game.message_log_offset)
        footer = f"Lines {start + 1}-{end} of {total}" if total else "No messages yet."
        stdscr.addstr(height - 1, 0, footer[:width - 1], curses.color_pair(7))
        stdscr.refresh()

    def status_labels(self) -> list[str]:
        """HUD labels for the player's current conditions."""
        labels: list[str] = []
        state = self.game.player.hunger_state_name
        if state != "Normal":
            labels.append(state)
        if self.game.player.poisoned:
            labels.append("Poisoned")
        status = self.game.player.status_comp
        if status.burn_turns:
            labels.append("Burning")
        if status.freeze_turns:
            labels.append("Chilled")
        if 'speed' in status.boosts:
            labels.append("Hasted")
        if 'light' in status.boosts:
            labels.append("Lit")
        return labels

    def inventory_header(self) -> str:
        if self.game.drop_mode:
            return "Drop which item?  a-z: select"
        examine = first_key(self.game.input_handler.kb.examine)
        if self.game.examine_mode:
            return "Examine which item?  a-z: select"
        return f"Inventory  a-z: use/equip  {examine}: examine"

    def draw_inventory(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        view = self.game.inventory_view
        pages = self.game.inventory_pages(height)
        rows = pages[view.page]

        category = view.category.value if view.category is not None else "All"
        status = f"Filter: {category}  Sort: {view.sort_order.value}"
        headings = (self.inventory_header(), "Tab/Shift+Tab: filter  0: all  S: sort", status)
        for i, heading in enumerate(headings):
            stdscr.addstr(i, 0, heading[:width-1], curses.color_pair(7))
        if not rows:
            message = "No items match this filter." if self.game.player.inventory else "Your pack is empty."
            stdscr.addstr(INVENTORY_LIST_START, 0, message[:width-1], curses.color_pair(4))

        letter = ord('a')
        for i, row in enumerate(rows, start=INVENTORY_LIST_START):
            if isinstance(row, Category):
                stdscr.addstr(i, 0, row.value[:width-1], curses.color_pair(7) | curses.A_BOLD)
                continue

            name_part = f"{chr(letter)}) {row.name} [{row.count}] "
            letter += 1
            stdscr.addstr(i, 0, name_part[:width-1], curses.color_pair(4))
            start_col = len(name_part)
            if start_col < width - 1:
                stdscr.addstr(
                    i,
                    start_col,
                    self._format_item_stats(row.item)[:width - 1 - start_col],
                    curses.color_pair(6),
                )

        footer = f"Page {view.page + 1}/{len(pages)}  +/-: page  Esc: close"
        stdscr.addstr(height - 1, 0, footer[:width-1], curses.color_pair(7))

        stdscr.refresh()

    def draw_character_screen(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        header = "Character Information (press escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        # Left column: Basic Info
        left_column: list[str] = [
            f"Name: {self.game.player.name.title()}",
            f"Class: {self.game.player.player_class or 'None'}",
            f"Level: {self.game.player.level}",
            f"XP: {self.game.player.xp}/{self.game.player.xp_to_next_level}",
            "",
            f"Health: {self.game.player.health}/{self.game.player.max_health}",
            f"Mana: {int(self.game.player.mana)}/{int(self.game.player.max_mana)}",
            f"Psi: {self.game.player.psi}/{self.game.player.max_psi}",
            "",
            f"Base Damage: {self.game.player.base_damage}",
            f"Base Defense: {self.game.player.base_defense}",
            f"Total Damage: {self.game.player.damage:.1f}",
            f"Total Defense: {self.game.player.defense:.1f}",
            "",
            f"Money: {self.game.player.money} gold",
            f"Seed: {seed_text(self.game.seed)}",
        ]

        # Right column: ADOM-style stats
        right_column: list[str] = [
            f"Strength: {self.game.player.strength}",
            f"Dexterity: {self.game.player.dexterity}",
            f"Constitution: {self.game.player.constitution}",
            f"Intelligence: {self.game.player.intelligence}",
            f"Willpower: {self.game.player.willpower}",
            f"Charisma: {self.game.player.charisma}",
            "",
            f"Appearance: {self.game.player.appearance}",
            f"Perception: {self.game.player.perception}",
            "",
            f"Speed: {self.game.player.speed}",
        ]

        # Calculate column widths
        left_width = max(len(line) for line in left_column)
        right_width = max(len(line) for line in right_column)
        total_width = left_width + right_width + 4  # 4 for padding

        # Adjust if total width is greater than screen width
        if total_width > width:
            excess = total_width - width
            left_width = max(20, left_width - excess // 2)
            right_width = max(20, right_width - excess // 2)

        # Draw left column
        for i, line in enumerate(left_column, start=2):
            if i >= height:
                break
            stdscr.addstr(i, 0, line[:left_width])

        # Draw right column
        for i, line in enumerate(right_column, start=2):
            if i >= height:
                break
            stdscr.addstr(i, left_width + 2, line[:right_width])

        stdscr.refresh()

    def draw_backpack(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        header = "Backpack Items (press '+' for next page, '-' for previous page, escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        backpack_items = self.game.player.get_inventory_items()
        items_per_page = self.game.items_per_page
        start_index = self.game.backpack_page * items_per_page
        end_index = start_index + items_per_page

        for i, (item, count) in enumerate(backpack_items[start_index:end_index], start=0):
            key = chr(97 + i)  # a-z
            item_str = f"{key}) {self.game.item_name(item)} [{count}]"
            stdscr.addstr(i + 2, 0, item_str[:width-1], curses.color_pair(4))

        total_pages = (len(backpack_items) - 1) // items_per_page + 1
        footer = f"Page {self.game.backpack_page + 1}/{total_pages}"
        stdscr.addstr(height - 1, 0, footer[:width-1], curses.color_pair(7))

        stdscr.refresh()

    def draw_drop_interface(
        self,
        stdscr: curses.window,
        title: str = "Drop Items",
        items: list[tuple[Item, int]] | None = None,
    ) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        header = f"{title} (press '+' for next page, '-' for previous page, escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        backpack_items = items if items is not None else self.game.player.get_inventory_items()
        items_per_page = self.game.items_per_page
        start_index = self.game.backpack_page * items_per_page
        end_index = start_index + items_per_page

        for i, (item, count) in enumerate(backpack_items[start_index:end_index], start=0):
            key = chr(97 + i)  # a-z
            item_str = f"{key}) {self.game.item_name(item)} [{count}]"
            stdscr.addstr(i + 2, 0, item_str[:width-1], curses.color_pair(4))

        total_pages = (len(backpack_items) - 1) // items_per_page + 1
        footer = f"Page {self.game.backpack_page + 1}/{total_pages}"
        stdscr.addstr(height - 1, 0, footer[:width-1], curses.color_pair(7))

        stdscr.refresh()

    def shop_screen_lines(self) -> tuple[str, list[str], str]:
        """The shop screen: header, one line per entry on the current page, and the key help."""
        game = self.game
        shop = game.active_shop
        if shop is None:
            return "", [], ""
        player = game.player
        charisma = player.get_stat('charisma')
        appearance = player.get_stat('appearance')
        keeper = shop.kind.keeper
        lines: list[str] = []
        start = game.shop_page * SHOP_PAGE_SIZE
        if shop.kind.is_temple:
            header = f"{shop.name} ({keeper})  Gold: {player.money}"
            for i, service in enumerate(shop.kind.services[:SHOP_PAGE_SIZE]):
                lines.append(f"{chr(97 + i)}) {service.name:<40} {shop.service_price(service, charisma, appearance):>6} gold")
            return header, lines, "a-z: pay for a service   Esc: leave"
        if game.shop_selling:
            header = f"{shop.name} ({keeper}) - Sell  Gold: {player.money}"
            items = player.get_inventory_items()[start:start + SHOP_PAGE_SIZE]
            for i, (item, count) in enumerate(items):
                name = game.item_name(item)
                if count > 1:
                    name = f"{name} x{count}"
                sold = count if item.is_ammo else 1
                offer = "won't buy" if is_artifact(item) else f"{sell_offer(item, sold, player):>6} gold"
                lines.append(f"{chr(97 + i)}) {name:<40} {offer}")
            if not lines:
                lines.append("You have nothing to sell.")
            return header, lines, "a-z: sell   Tab: buy   +/-: page   Esc: leave"
        header = f"{shop.name} ({keeper}) - Buy  Gold: {player.money}"
        for i, entry in enumerate(shop.stock[start:start + SHOP_PAGE_SIZE]):
            name = game.item_name(entry.item)
            unit = shop.unit_count(entry)
            label = f"{unit} {plural(name, unit)}" if unit > 1 else name
            if entry.count > unit:
                label = f"{label} [{entry.count} left]"
            lines.append(f"{chr(97 + i)}) {label:<40} {shop.price_of(entry, charisma, appearance):>6} gold")
        if not lines:
            lines.append("The shelves are bare.")
        return header, lines, "a-z: buy   Tab: sell   +/-: page   Esc: leave"

    def draw_shop(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        header, lines, help_line = self.shop_screen_lines()
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        for i, line in enumerate(lines):
            if i + 2 >= height - 2:
                break
            stdscr.addstr(i + 2, 0, line[:width - 1], curses.color_pair(4))
        if self.game.messages and height > 3:
            stdscr.addstr(height - 2, 0, str(self.game.messages[-1])[:width - 1])
        stdscr.addstr(height - 1, 0, help_line[:width - 1], curses.color_pair(7))
        stdscr.refresh()

    def draw_town_menu(self, stdscr: curses.window) -> None:
        """The quest board or the bank (classes/town.py)."""
        from classes.town import town_menu_lines
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        header, lines, help_line = town_menu_lines(self.game)
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        for i, line in enumerate(lines):
            if i + 2 >= height - 2:
                break
            stdscr.addstr(i + 2, 0, line[:width - 1], curses.color_pair(4))
        if self.game.messages and height > 3:
            stdscr.addstr(height - 2, 0, str(self.game.messages[-1])[:width - 1])
        stdscr.addstr(height - 1, 0, help_line[:width - 1], curses.color_pair(7))
        stdscr.refresh()

    def draw_feature_menu(self, stdscr: curses.window) -> None:
        """The altar (pray or sacrifice) or forge (improve an item) menu."""
        from classes.features import feature_menu_lines, feature_menu_title
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        header = f"{feature_menu_title(self.game)} (+/- page, escape to cancel)"
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        for i, line in enumerate(feature_menu_lines(self.game)):
            if i + 2 >= height:
                break
            stdscr.addstr(i + 2, 0, line[:width - 1], curses.color_pair(4))
        stdscr.refresh()

    def spell_menu_lines(self) -> list[str]:
        """One line per known spell: key, name, mana cost, targeting and range."""
        lines: list[str] = []
        for i, spell_id in enumerate(self.game.player.known_spells[:26]):
            spell = get_spell(spell_id)
            if spell is None:
                continue
            reach = "self" if spell.targeting == 'self' else f"{spell.targeting}, range {spell.range}"
            if spell.radius:
                reach += f", radius {spell.radius}"
            lines.append(f"{chr(97 + i)}) {spell.name:<16} {spell.mana_cost:>2} mana  ({spell.school}, {reach})")
        return lines

    def draw_spell_menu(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        p = self.game.player
        header = f"Cast which spell? (escape to cancel)  Mana: {int(p.mana)}/{int(p.max_mana)}"
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        for i, line in enumerate(self.spell_menu_lines()):
            if i + 2 >= height:
                break
            stdscr.addstr(i + 2, 0, line[:width - 1], curses.color_pair(4))
        stdscr.refresh()

    def skill_screen_lines(self) -> tuple[str, list[str]]:
        """Header and one line per skill: key, name, rank, practice toward the next rank, point cost."""
        p = self.game.player
        header = f"Skills: a letter spends skill points, escape exits.  Unspent points: {p.skills.points}"
        lines: list[str] = []
        for i, name in enumerate(skill_system.skill_names()[:26]):
            r = skill_system.rank(p, name)
            if r >= skill_system.SETTINGS.max_rank:
                practice, cost = "max", "-"
            else:
                done = p.skills.progress.get(name, 0.0)
                practice = f"{int(100 * done / skill_system.progress_needed(p, name)):>3}%"
                cost = str(skill_system.point_cost(p, name))
            lines.append(f"{chr(97 + i)}) {name:<15} rank {r:>2}  practice {practice:>4}  cost {cost:>2}")
        return header, lines

    def draw_skill_screen(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        header, lines = self.skill_screen_lines()
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        descriptions = skill_system.SKILL_CONFIG.skills
        names = skill_system.skill_names()
        for i, line in enumerate(lines):
            if i + 2 >= height - 2:
                break
            text = f"{line}  {descriptions[names[i]].description}"
            stdscr.addstr(i + 2, 0, text[:width - 1], curses.color_pair(4))
        last = self.game.messages[-1] if len(self.game.messages) else ""
        if height > 2:
            stdscr.addstr(height - 1, 0, last[:width - 1], curses.color_pair(6))
        stdscr.refresh()

    def draw_level_stats(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        player = self.game.player
        level = player.level - player.stats.pending_stat_levels + 1
        chosen = player.stats.first_stat_pick
        count = 'two' if chosen is None else 'one more'
        header = f"Level {level} | Raise {count} stat" + ('s' if chosen is None else '')
        stdscr.addstr(0, 0, header[:width - 1], curses.color_pair(7))
        for index, stat in enumerate(STAT_NAMES[:max(0, height - 2)]):
            key = chr(ord('a') + index)
            value: int = getattr(player, stat)
            text = f"{key}) {stat.title():<12} {value:>2}"
            text += ' (chosen)' if stat == chosen else f" -> {value + 1}"
            style = curses.A_DIM if stat == chosen else curses.color_pair(4)
            stdscr.addstr(index + 2, 0, text[:width - 1], style)
        stdscr.refresh()

    def draw_equipment_screen(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, _width = stdscr.getmaxyx()

        stdscr.addstr(0, 0, "Equipment:", curses.color_pair(7))
        for i, (key, slot) in enumerate(self.game.player.equipment.items()):
            item = slot['item']
            item_name = self.game.item_name(item) if item else "Empty"
            stdscr.addstr(i + 2, 0, f"{key}: {slot['name']}: {item_name}")

            # Display equippable items for each slot
            equippable_items: list[Equipment] = [item for item in self.game.player.inventory if isinstance(item, Equipment) and item.slot == slot['name']]
            if equippable_items:
                stdscr.addstr(i + 2, 40, f"Equippable: {', '.join(self.game.item_name(item) for item in equippable_items)}")

        stdscr.addstr(height - 1, 0, "Press the letter of a slot to equip an item, or 'q' to exit", curses.color_pair(7))
        stdscr.refresh()

    def draw_character_stats_screen(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        header = "Character Stats (press escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        # Attribute Scores
        attributes: list[str] = [
            f"Strength: {self.game.player.strength}",
            f"Learning: {self.game.player.intelligence}",
            f"Willpower: {self.game.player.willpower}",
            f"Dexterity: {self.game.player.dexterity}",
            f"Toughness: {self.game.player.constitution}",
            f"Charisma: {self.game.player.charisma}",
            f"Appearance: {self.game.player.appearance}",
            f"Mana: {int(self.game.player.mana)}/{int(self.game.player.max_mana)}",
            f"Perception: {self.game.player.perception}",
        ]

        # Miscellaneous Data
        misc_data: list[str] = [
            f"Name: {self.game.player.name.title()}",
            f"Gender: {getattr(self.game.player, 'gender', 'Unknown').title()}",
            f"Sex: {getattr(self.game.player, 'sex', 'Unknown')}",
            f"Race: {getattr(self.game.player, 'race', 'Unknown')}",
            f"Class: {self.game.player.player_class or 'None'}",
            f"HP: {self.game.player.health}/{self.game.player.max_health}",
            f"PP: {self.game.player.psi}/{self.game.player.max_psi}",
            f"Speed: {self.game.player.speed}",
            f"Money: {self.game.player.money} gold",
            f"Seed: {seed_text(self.game.seed)}",
        ]

        # Equipment Data
        equipment_lines: list[str] = [
            f"{slot['name'].title()}: {self.game.item_name(slot['item']) if slot['item'] else 'Empty'}"
            for slot in self.game.player.equipment.values()
        ]

        left_lines: list[str] = attributes + [""] + misc_data
        left_width = width // 2 - 2

        for i, line in enumerate(left_lines, start=2):
            if i >= height:
                break
            stdscr.addstr(i, 0, line[:left_width])

        right_start = 1
        stdscr.addstr(right_start, width // 2, "Equipment:", curses.color_pair(7))
        for i, line in enumerate(equipment_lines, start=right_start + 1):
            if i >= height:
                break
            stdscr.addstr(i, width // 2, line[:width // 2 - 1])

        quest_row = right_start + len(equipment_lines) + 2
        if quest_row < height:
            stdscr.addstr(quest_row, width // 2, "Quests:", curses.color_pair(7))
            from classes.quests import active_quest_lines
            for i, line in enumerate(active_quest_lines(self.game) or ["none"], start=quest_row + 1):
                if i >= height:
                    break
                stdscr.addstr(i, width // 2, line[:width // 2 - 1])

        stdscr.refresh()

    def draw_debug_menu(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        menu_text: list[str] = [
            "Debug Menu (press escape to exit):",
            "",
            "Item Creation:",
            "a) Create weapon",
            "b) Create missile weapon",
            "c) Create helmet",
            "d) Create amulet",
            "e) Create shield",
            "f) Create armor",
            "g) Create cloak",
            "h) Create girdle",
            "i) Create gauntlets",
            "j) Create boots",
            "k) Create ring",
            "l) Create bracers",
            "m) Create potion",
            "",
            "Game Functions:",
            "n) Map current level",
            "o) Level up player",
            "s) Spawn random item",
            "r) Reveal all items",
            "x) Descend to final depth",
            "",
            "Debug Functions:",
            "t) Add 1000 time units",
        ]

        for i, line in enumerate(menu_text):
            if i >= height - 1:  # Leave room for potential messages
                break
            if line == "":
                continue  # Skip empty lines if we're running out of space
            color = curses.color_pair(7) if i == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width-1], color)

        stdscr.refresh()

    def draw_options_menu(self, stdscr: curses.window) -> None:
        stdscr.clear()
        _height, width = stdscr.getmaxyx()
        for i, line in enumerate(self.options_lines()):
            color = curses.color_pair(7) if i == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width-1], color)
        stdscr.refresh()

    def options_lines(self) -> list[str]:
        """The options in key order, followed by the prompt or the last change."""
        game = self.game
        options = game.options
        entries: list[str] = []
        for letter, attr, label in TOGGLES:
            entries.append(f"{letter}) {label}: {'on' if getattr(options, attr) else 'off'}")
        for letter, attr, label, what in SPEEDS:
            entries.append(f"{letter}) {label}: {getattr(options, attr)} ms ({what})")
        lines = ["Options (a letter changes one, Esc to exit; saved for every game):", *sorted(entries)]
        if game.speed_field is not None:
            label = next(label for _k, a, label, _w in SPEEDS if a == game.speed_field)
            lines.append(f"{label} in ms (0-{SPEED_MAX}), Enter to set, Esc to cancel: "
                         f"{game.speed_input}_")
        elif game.options_status:
            lines.append(game.options_status)
        lines.append("Press ESC on the map for save/load operations")
        return lines

    def draw_save_screen(self, stdscr: curses.window) -> None:
        """Draw the save game screen."""
        stdscr.clear()
        _height, width = stdscr.getmaxyx()

        header = "Save Game (press escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        if self.game.save_slot is None:
            saves: list[SaveInfo] = self.game.save_info_cache or self.game.save_manager.get_all_save_info()
            stdscr.addstr(2, 0, "Select a save slot (1-0):", curses.color_pair(4))

            for i, save in enumerate(saves, 1):
                exists = save['exists']
                assert isinstance(exists, bool)
                if exists:
                    timestamp = save['timestamp']
                    assert isinstance(timestamp, str)
                    timestamp = timestamp[:19] if timestamp != 'Unknown' else 'Unknown'
                    character_name = save['character_name']
                    player_level = save['player_level']
                    location = save['location']
                    line = f"{i}) {character_name} - Level {player_level} ({location}) - {timestamp}"
                else:
                    line = f"{i}) Empty slot"

                color = curses.color_pair(4)
                if i == 10:
                    stdscr.addstr(i + 2, 0, f"0) {line[3:]}", color)
                else:
                    stdscr.addstr(i + 2, 0, line, color)
        else:
            # Confirm save
            save_info = self.game.save_manager.get_save_info(self.game.save_slot)
            exists = save_info['exists']
            assert isinstance(exists, bool)
            if exists:
                stdscr.addstr(2, 0, f"Overwrite save slot {self.game.save_slot}?", curses.color_pair(4))
                stdscr.addstr(3, 0, f"Character: {save_info['character_name']}", curses.color_pair(4))
                stdscr.addstr(4, 0, f"Level: {save_info['player_level']} ({save_info['location']})", curses.color_pair(4))
            else:
                stdscr.addstr(2, 0, f"Save to slot {self.game.save_slot}?", curses.color_pair(4))

            stdscr.addstr(6, 0, "Press Y to confirm, N to cancel", curses.color_pair(4))

        stdscr.refresh()

    def draw_load_screen(self, stdscr: curses.window) -> None:
        """Draw the load game screen."""
        stdscr.clear()
        _height, width = stdscr.getmaxyx()

        header = "Load Game (press escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        if self.game.save_slot is None:
            saves: list[SaveInfo] = self.game.save_info_cache or self.game.save_manager.get_all_save_info()
            stdscr.addstr(2, 0, "Select a save slot to load (1-0):", curses.color_pair(4))

            for i, save in enumerate(saves, 1):
                exists = save['exists']
                assert isinstance(exists, bool)
                if exists:
                    timestamp = save['timestamp']
                    assert isinstance(timestamp, str)
                    timestamp = timestamp[:19] if timestamp != 'Unknown' else 'Unknown'
                    character_name = save['character_name']
                    player_level = save['player_level']
                    location = save['location']
                    line = f"{i}) {character_name} - Level {player_level} ({location}) - {timestamp}"
                    color = curses.color_pair(4)
                else:
                    line = f"{i}) Empty slot"
                    color = curses.color_pair(6)

                if i == 10:
                    stdscr.addstr(i + 2, 0, f"0) {line[3:]}", color)
                else:
                    stdscr.addstr(i + 2, 0, line, color)
        else:
            # Confirm load
            save_info = self.game.save_manager.get_save_info(self.game.save_slot)
            exists = save_info['exists']
            assert isinstance(exists, bool)
            if exists:
                stdscr.addstr(2, 0, f"Load save slot {self.game.save_slot}?", curses.color_pair(4))
                stdscr.addstr(3, 0, f"Character: {save_info['character_name']}", curses.color_pair(4))
                stdscr.addstr(4, 0, f"Level: {save_info['player_level']} ({save_info['location']})", curses.color_pair(4))
                stdscr.addstr(6, 0, "Press Y to confirm, N to cancel", curses.color_pair(4))
            else:
                stdscr.addstr(2, 0, f"Save slot {self.game.save_slot} is empty!", curses.color_pair(3))
                stdscr.addstr(4, 0, "Press any key to continue", curses.color_pair(4))

        stdscr.refresh()

    def draw_delete_screen(self, stdscr: curses.window) -> None:
        """Draw the delete save screen."""
        stdscr.clear()
        _height, width = stdscr.getmaxyx()

        header = "Delete Save (press escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        if self.game.save_slot is None:
            saves: list[SaveInfo] = self.game.save_info_cache or self.game.save_manager.get_all_save_info()
            stdscr.addstr(2, 0, "Select a save slot to delete (1-0):", curses.color_pair(4))

            for i, save in enumerate(saves, 1):
                exists = save['exists']
                assert isinstance(exists, bool)
                if exists:
                    timestamp = save['timestamp']
                    assert isinstance(timestamp, str)
                    timestamp = timestamp[:19] if timestamp != 'Unknown' else 'Unknown'
                    character_name = save['character_name']
                    player_level = save['player_level']
                    location = save['location']
                    line = f"{i}) {character_name} - Level {player_level} ({location}) - {timestamp}"
                    color = curses.color_pair(4)
                else:
                    line = f"{i}) Empty slot"
                    color = curses.color_pair(6)

                if i == 10:
                    stdscr.addstr(i + 2, 0, f"0) {line[3:]}", color)
                else:
                    stdscr.addstr(i + 2, 0, line, color)
        else:
            # Confirm delete
            save_info = self.game.save_manager.get_save_info(self.game.save_slot)
            exists = save_info['exists']
            assert isinstance(exists, bool)
            if exists:
                stdscr.addstr(2, 0, f"Delete save slot {self.game.save_slot}?", curses.color_pair(3))
                stdscr.addstr(3, 0, f"Character: {save_info['character_name']}", curses.color_pair(4))
                stdscr.addstr(4, 0, f"Level: {save_info['player_level']} ({save_info['location']})", curses.color_pair(4))
                stdscr.addstr(6, 0, "Press Y to confirm, N to cancel", curses.color_pair(4))
            else:
                stdscr.addstr(2, 0, f"Save slot {self.game.save_slot} is already empty!", curses.color_pair(3))
                stdscr.addstr(4, 0, "Press any key to continue", curses.color_pair(4))

        stdscr.refresh()

    def draw_save_load_menu(self, stdscr: curses.window) -> None:
        """Draw the save/load menu accessed by pressing ESC."""
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        header = "Save/Load Menu (press escape to exit)"
        stdscr.addstr(0, 0, header[:width-1], curses.color_pair(7))

        lines: list[str] = [
            "",
            "s) Save game",
            "l) Load game",
            "d) Delete save",
            "",
            "Press the letter of your choice or ESC to exit."
        ]

        for i, line in enumerate(lines):
            if i >= height:
                break
            color = curses.color_pair(7) if i == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width-1], color)

        stdscr.refresh()

    def end_screen_lines(self) -> list[str]:
        """Return the text lines of the end-of-run screen."""
        game = self.game
        player = game.player
        if game.victory:
            title = "Victory!"
            fate = "You escaped the dungeon alive."
        else:
            title = "You have died"
            fate = f"Killed by {game.killed_by or 'something unknown'} on dungeon level {game.dungeon_level}."
        lines: list[str] = [
            title,
            "",
            f"{player.name} the {player.race} {player.player_class}".strip(),
            fate,
            "",
            f"Depth:  {game.dungeon_level}",
            f"Level:  {player.level}",
            f"Turns:  {game.turn_count}",
            f"Gold:   {player.money}",
            f"Score:  {game.final_score}",
            f"Seed:   {seed_text(game.seed)}",
        ]
        if game.morgue_path:
            lines.extend(["", f"Morgue file: {game.morgue_path}"])
        lines.extend(["", "Press Enter to return to the main menu."])
        return lines

    def draw_end_screen(self, stdscr: curses.window) -> None:
        """Draw the end-of-run (death or victory) summary screen."""
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        title_color = curses.color_pair(3) if self.game.victory else curses.color_pair(2)
        for i, line in enumerate(self.end_screen_lines()):
            if i >= height:
                break
            color = title_color | curses.A_BOLD if i == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width - 1], color)
        stdscr.refresh()

    def travel_menu_lines(self) -> list[str]:
        game = self.game
        if game.travel_local:
            title = f'Fast travel · {game.location_name}'
            names = [name for name, _ in game.town_travel_destinations()]
        else:
            title = 'Fast travel · Overworld'
            names = [site.name for site in game.known_destinations()]
        controls = ['Esc Back']
        if game.in_town:
            controls.append('Tab ' + ('Overworld' if game.travel_local else 'Town'))
        if len(names) > TRAVEL_PAGE_SIZE:
            controls.append('+/- Page')
        start = game.travel_page * TRAVEL_PAGE_SIZE
        choices = [f'{chr(97 + index)}) {name}'
                   for index, name in enumerate(names[start:start + TRAVEL_PAGE_SIZE])]
        return [title, '   '.join(controls), *(choices or ['No destinations discovered.'])]

    def draw_travel_menu(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        for row, line in enumerate(self.travel_menu_lines()[:height]):
            stdscr.addstr(row, 0, line[:width - 1], curses.color_pair(6 if row == 0 else 1))
        stdscr.refresh()

    def help_screen_lines(self, width: int) -> list[str]:
        """The help screen, generated from the loaded key bindings: the commands in two
        columns when the screen is wide enough, then the notes."""
        commands = help_lines(self.game.input_handler.kb)
        col = max(len(c) for c in commands) + 2
        lines = ["Help (Esc or q to exit):"]
        if width >= 2 * col:
            half = (len(commands) + 1) // 2
            left, right = commands[:half], commands[half:]
            for i, text in enumerate(left):
                other = right[i] if i < len(right) else ""
                lines.append(f"{text:<{col}}{other}".rstrip())
        else:
            lines += commands
        lines.append("")
        lines += HELP_NOTES
        return lines

    def draw_help_menu(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        for i, line in enumerate(self.help_screen_lines(width)):
            if i >= height:
                break
            color = curses.color_pair(7) if i == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width-1], color)
        stdscr.refresh()

    def examine_lines(self) -> list[str]:
        """The examine screen for the item picked with the examine key."""
        item = self.game.examined_item
        if item is None:
            return []
        count = self.game.player.inventory.get(item, 1)
        return describe_item(self.game.player, item, count)

    def draw_examine(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        lines = self.examine_display_lines(width)
        page = height - 1
        offset = min(self.game.examine_offset, max(0, len(lines) - page))
        for i, line in enumerate(lines[offset:offset + page]):
            color = curses.color_pair(7) if i + offset == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width - 1], color)
        footer = "Up/Down scroll, Esc back" if len(lines) > page else "Press any key to go back."
        stdscr.addstr(height - 1, 0, footer[:width - 1], curses.color_pair(7))
        stdscr.refresh()

    def examine_display_lines(self, width: int) -> list[str]:
        return [part for line in self.examine_lines() for part in wrap(line, max(1, width - 1)) or ['']]

    def draw_combat_stats_screen(self, stdscr: curses.window) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()

        dmg_lines: list[str] = ["Combat Stats (press escape to exit):", "", "Damage Breakdown:"]
        for src, val in self.game.player.damage_breakdown():
            dmg_lines.append(f"  {src}: {val:.1f}")
        dmg_lines.append(f"  Total Damage: {self.game.player.damage:.1f}")

        def_lines: list[str] = ["", "Defense Breakdown:"]
        for src, val in self.game.player.defense_breakdown():
            def_lines.append(f"  {src}: {val:.1f}")
        def_lines.append(f"  Total Defense: {self.game.player.defense:.1f}")

        lines: list[str] = dmg_lines + def_lines

        for i, line in enumerate(lines):
            if i >= height:
                break
            color = curses.color_pair(7) if i == 0 else curses.color_pair(4)
            stdscr.addstr(i, 0, line[:width-1], color)

        stdscr.refresh()

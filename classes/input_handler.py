from __future__ import annotations

import curses
from typing import TYPE_CHECKING

from classes.item import Equipment
from classes.keybindings_loader import Keybindings, load_keybindings
from classes.message_log import clamp_offset, plural
from classes.options import save_options
from classes.save_manager import EMERGENCY_SLOT
from classes.shop import SHOP_PAGE_SIZE, buy, buy_service, sell
from classes.targeting import cycle_target, move_cursor

_ENTER_KEYS = (10, 13, curses.KEY_ENTER)
_TAB = 9

if TYPE_CHECKING:
    from classes.game import Game


class InputHandler:
    def __init__(self, game: Game, keybindings: Keybindings | None = None) -> None:
        self.game = game
        self.kb: Keybindings = keybindings if keybindings is not None else load_keybindings()

    def direction_keys(self) -> dict[int, tuple[int, int]]:
        """Movement keys mapped to their (dx, dy) step."""
        kb = self.kb
        keys: dict[int, tuple[int, int]] = {}
        for codes, step in (
            (kb.move_n, (0, -1)), (kb.move_s, (0, 1)), (kb.move_w, (-1, 0)), (kb.move_e, (1, 0)),
            (kb.move_nw, (-1, -1)), (kb.move_ne, (1, -1)), (kb.move_sw, (-1, 1)), (kb.move_se, (1, 1)),
        ):
            for k in codes:
                keys[k] = step
        return keys

    def handle_targeting_input(self, key: int) -> None:
        """Cursor keys move, Tab/Shift+Tab cycle visible monsters, Enter confirms, Esc cancels."""
        state = self.game.targeting
        if state is None:
            self.game.targeting_mode = False
            return
        if key == 27:
            self.game.cancel_targeting()
        elif key in _ENTER_KEYS or key in self.kb.look:
            self.game.confirm_targeting()
        elif key == _TAB:
            if cycle_target(state) is None:
                self.game.messages.append("No visible monsters.")
        elif key == curses.KEY_BTAB:
            if cycle_target(state, -1) is None:
                self.game.messages.append("No visible monsters.")
        else:
            step = self.direction_keys().get(key)
            if step is not None:
                move_cursor(state, step[0], step[1], self.game.width, self.game.height)

    def message_log_page_size(self) -> int:
        return max(1, self.game.screen_height - 2)

    def handle_message_log_input(self, key: int) -> None:
        """Scroll the message history; Esc, q or Enter closes it."""
        game = self.game
        page = self.message_log_page_size()
        total = len(game.messages)
        if key in (27, ord('q')) or key in _ENTER_KEYS or key in self.kb.message_log:
            game.message_log_mode = False
            game.message_log_offset = 0
            return
        offset = game.message_log_offset
        if key in (curses.KEY_PPAGE, ord('-')):
            offset += page
        elif key in (curses.KEY_NPAGE, ord('+'), ord(' ')):
            offset -= page
        elif key in (curses.KEY_HOME, ord('g')):
            offset = total
        elif key in (curses.KEY_END, ord('G')):
            offset = 0
        elif key in self.kb.move_n:
            offset += 1
        elif key in self.kb.move_s:
            offset -= 1
        game.message_log_offset = clamp_offset(offset, total, page)

    def handle_shop_input(self, key: int) -> None:
        """Shop screen: a-z buys (or sells, or pays for a temple service), Tab switches between
        buying and selling, +/- or PgDn/PgUp page, Esc leaves."""
        game = self.game
        shop = game.active_shop
        if shop is None or key == 27:
            game.close_shop()
            return
        if key == _TAB and not shop.kind.is_temple:
            game.shop_selling = not game.shop_selling
            game.shop_page = 0
            return
        total = len(game.player.inventory) if game.shop_selling else len(shop.stock)
        last_page = max(0, (total - 1) // SHOP_PAGE_SIZE)
        if key in (curses.KEY_NPAGE, ord('+'), ord('=')):
            game.shop_page = min(game.shop_page + 1, last_page)
            return
        if key in (curses.KEY_PPAGE, ord('-')):
            game.shop_page = max(0, game.shop_page - 1)
            return
        if not ord('a') <= key <= ord('z'):
            return
        index = key - ord('a') + game.shop_page * SHOP_PAGE_SIZE
        player = game.player
        if shop.kind.is_temple:
            game.messages.append(buy_service(shop, key - ord('a'), player))
        elif game.shop_selling:
            items = player.get_inventory_items()
            if 0 <= index < len(items):
                game.messages.append(sell(shop, items[index][0], player))
        else:
            game.messages.append(buy(shop, index, player))
        total = len(player.inventory) if game.shop_selling else len(shop.stock)
        game.shop_page = min(game.shop_page, max(0, (total - 1) // SHOP_PAGE_SIZE))

    def handle_input(self, key: int) -> bool:
        if self.game.targeting_mode:
            self.handle_targeting_input(key)
            return False

        if self.game.shop_mode:
            self.handle_shop_input(key)
            return False

        if self.game.message_log_mode:
            self.handle_message_log_input(key)
            return False

        if self.game.debug_mode:
            self.handle_debug_input(key)
            return False  # Don't exit the game

        if self.game.help_mode:
            self.handle_help_input(key)
            return False

        if self.game.options_mode:
            self.handle_options_input(key)
            return False

        if self.game.save_load_menu_mode:
            self.handle_save_load_menu_input(key)
            return False

        if self.game.save_mode:
            self.handle_save_input(key)
            return False

        if self.game.load_mode:
            self.handle_load_input(key)
            return False

        if self.game.delete_mode:
            self.handle_delete_input(key)
            return False

        if self.game.inventory_mode:
            self.handle_inventory_input(key)
        elif self.game.backpack_mode:
            self.handle_backpack_input(key)
        elif self.game.character_screen_mode:
            self.handle_character_screen_input(key)
        elif self.game.character_stats_mode:
            self.handle_character_stats_input(key)
        elif self.game.combat_stats_mode:
            self.handle_combat_stats_input(key)
        elif key in self.kb.inventory:
            self.game.inventory_mode = True
            self.game.inventory_page = 0
        elif key in self.kb.character_stats:
            self.game.open_character_stats_screen()
        elif key in self.kb.quit:
            return self.handle_quit()
        elif key in self.kb.debug:
            self.game.debug_mode = True
        elif key == 27:  # ESC key — not rebindable
            self.game.save_load_menu_mode = True
        else:
            self.handle_main_game_input(key)
        return False  # Don't exit the game

    def handle_main_game_input(self, key: int) -> None:
        if self.game.disarm_mode:
            self.game.disarm_mode = False
            if key == 27:  # ESC cancels
                return
            step = (0, 0) if key in self.kb.wait else self.direction_keys().get(key)
            if step is None:
                self.game.messages.append("Disarm cancelled.")
            else:
                self.game.disarm_in_direction(*step)
            return

        if self.game.open_mode or self.game.close_mode:
            closing = self.game.close_mode
            self.game.open_mode = False
            self.game.close_mode = False
            if key == 27:  # ESC cancels
                return
            step = self.direction_keys().get(key)
            if step is None:
                self.game.messages.append("Close cancelled." if closing else "Open cancelled.")
            elif closing:
                self.game.close_door(*step)
            else:
                self.game.open_door(*step)
            return

        if self.game.walk_mode:
            if key in self.kb.stairs_up:
                sup_y = self.game.stairs_up_y
                sup_x = self.game.stairs_up_x
                if sup_y is not None and sup_x is not None and not self.game.explored[sup_y][sup_x]:
                    self.game.messages.append("You don't know where the upstairs are.")
                else:
                    self.game.walk_to_stairs('up')
                self.game.walk_mode = False
                return
            elif key in self.kb.stairs_down:
                sdn_y = self.game.stairs_y
                sdn_x = self.game.stairs_x
                if sdn_y is not None and sdn_x is not None and not self.game.explored[sdn_y][sdn_x]:
                    self.game.messages.append("You don't know where the downstairs are.")
                else:
                    self.game.walk_to_stairs('down')
                self.game.walk_mode = False
                return
            else:
                self.game.walk_mode = False

        if key in self.kb.combat_stats:
            self.game.open_combat_stats_screen()
            return

        if key in self.kb.open_door:
            self.game.open_mode = True
            self.game.messages.append("Open in which direction?")
            return

        if key in self.kb.close_door:
            self.game.close_mode = True
            self.game.messages.append("Close in which direction?")
            return

        if key in self.kb.walk_mode:
            sdn_y = self.game.stairs_y
            sdn_x = self.game.stairs_x
            sup_y = self.game.stairs_up_y
            sup_x = self.game.stairs_up_x
            if not (
                (sdn_y is not None and sdn_x is not None and self.game.explored[sdn_y][sdn_x]) or
                (sup_y is not None and sup_x is not None and self.game.explored[sup_y][sup_x])
            ):
                self.game.messages.append("You haven't found any stairs yet.")
            else:
                self.game.walk_mode = True
                self.game.messages.append("Walk to stairs: < or >")
            return

        if key in self.kb.look:
            self.game.start_look()
            return

        if key in self.kb.message_log:
            self.game.open_message_log()
            return

        if key in self.kb.fire:
            self.game.start_fire()
            return

        if key in self.kb.throw:
            self.game.start_throw()
            return

        if key in self.kb.cast:
            self.game.start_cast()
            return

        if key in self.kb.search:
            self.game.search_for_traps()
            return

        if key in self.kb.disarm:
            self.game.start_disarm()
            return

        if key in self.kb.skills:
            self.game.open_skill_screen()
            return

        if key in self.kb.auto_explore:
            self.game.auto_explore()
            return

        if key in self.kb.borg:
            self.game.toggle_borg()
            return

        if key in self.kb.rest:
            self.game.rest_until_healed()
            return

        if key in self.kb.options:
            self.game.options_mode = True
            return
        if key in self.kb.help:
            self.game.help_mode = True
            return

        movement_keys = self.direction_keys()

        if key in movement_keys:
            dx, dy = movement_keys[key]
            self.game.player_move_or_attack(dx, dy)
            return

        if key in self.kb.wait:
            self.game.process_turn()
            return

        if key in self.kb.examine:
            self.game.start_examine()
            return

        if key in self.kb.pickup:
            self.game.pickup_by_key()  # asks before an unknown fountain; takes the turn itself
            return

        if key in self.kb.stairs_down:
            self.game.descend_by_key()  # asks first when starving; takes the turn itself
            return

        if key in self.kb.inventory:
            self.game.open_inventory()
        elif key in self.kb.stairs_up:
            self.game.use_stairs('up')
        else:
            return  # Invalid key, don't process the turn

        self.game.process_turn()

    def handle_quit(self) -> bool:
        self.game.messages.append("Are you sure you want to quit? Your character will be lost! (Y/N)")
        stdscr = self.game.stdscr
        assert stdscr is not None
        self.game.renderer.draw(stdscr)  # Use the renderer to draw
        while True:
            key = stdscr.getch()
            if key in [ord('Y'), ord('y')]:
                return True  # Signal to quit the game
            elif key in [ord('N'), ord('n'), 27]:  # 'N', 'n', or ESC
                self.game.messages.pop()  # Remove the confirmation message
                return False  # Don't quit, continue the game

    def handle_inventory_input(self, key: int) -> None:
        """Handle key presses while the inventory screen is open.

        Pressing the letter of an item will equip it if possible or use it
        otherwise. Page navigation is handled with '+' and '-'.  Press ESC
        to leave the inventory."""

        inventory_items = self.game.player.get_inventory_items()
        max_pages = (len(inventory_items) - 1) // self.game.items_per_page

        if key == 27:  # ESC key
            self.game.inventory_mode = False
            self.game.examine_mode = False
            return

        if key in self.kb.examine:
            self.game.start_examine()
            return

        if key in [ord('+'), ord('='), curses.KEY_NPAGE]:
            self.game.inventory_page = min(self.game.inventory_page + 1, max_pages)
        elif key in [ord('-'), curses.KEY_PPAGE]:
            self.game.inventory_page = max(0, self.game.inventory_page - 1)
        elif 97 <= key <= 122 and self.game.examine_mode:
            self.game.examine_inventory_letter(key)
        elif 97 <= key <= 122:  # a-z
            index = key - ord('a') + self.game.inventory_page * self.game.items_per_page
            if 0 <= index < len(inventory_items):
                item, _ = inventory_items[index]
                if isinstance(item, Equipment):
                    self.game.equip_item(item)
                else:
                    self.game.use_item(item)
            else:
                self.game.messages.append("Invalid item.")

    def handle_character_screen_input(self, key: int) -> None:
        if key == 27:  # ESC key
            self.game.character_screen_mode = False

    def handle_equipment_input(self, key: int) -> None:
        if key == 27:  # ESC key
            self.game.equipment_mode = False
            self.game.equipment_slot = None
            return

        if self.game.equipment_slot is None:
            if 97 <= key <= 109:  # 'a' to 'm'
                self.game.equipment_slot = chr(key)
        else:
            if key in [ord('+'), ord('=')]:
                eq_page: int = getattr(self.game, 'equipment_page', 0)
                setattr(self.game, 'equipment_page', eq_page + 1)
            elif key == ord('-'):
                eq_page = getattr(self.game, 'equipment_page', 0)
                setattr(self.game, 'equipment_page', max(0, eq_page - 1))
            elif 97 <= key <= 122:  # 'a' to 'z'
                self.game.equip_item(chr(key))
            self.game.equipment_slot = None

    def handle_character_stats_input(self, key: int) -> None:
        if key == 27:  # ESC key
            self.game.character_stats_mode = False

    def handle_combat_stats_input(self, key: int) -> None:
        if key == 27:  # ESC key
            self.game.combat_stats_mode = False

    def handle_backpack_input(self, key: int) -> None:
        if key == 27:  # ESC key
            self.game.backpack_mode = False
        elif key in [ord('+'), ord('=')]:
            self.game.backpack_page += 1
        elif key == ord('-'):
            self.game.backpack_page = max(0, self.game.backpack_page - 1)
        elif 97 <= key <= 122:  # a-z
            self.game.use_backpack_item(chr(key))

    def handle_options_input(self, key: int) -> None:
        if key == 27:  # ESC key
            self.game.options_mode = False
            self.game.speed_input = ""
            return

        if key == 10:  # Enter key
            if self.game.speed_input:
                try:
                    new_speed = int(self.game.speed_input)
                    if 0 <= new_speed <= 1000:
                        self.game.walk_speed = new_speed
                        self.game.messages.append(f"Walking speed set to {new_speed} ms.")
                    else:
                        self.game.messages.append("Speed must be between 0 and 1000 ms.")
                except ValueError:
                    self.game.messages.append("Invalid speed value.")
                self.game.speed_input = ""
            return

        if ord('a') <= key <= ord('z'):
            message = self.game.options.toggle(chr(key))
            if message is not None:
                save_options(self.game.options)
                self.game.messages.append(message)
            return

        # Handle speed input
        if 48 <= key <= 57:  # 0-9
            self.game.speed_input += chr(key)
        elif key == 8 or key == 127:  # Backspace
            self.game.speed_input = self.game.speed_input[:-1]

    def handle_help_input(self, key: int) -> None:
        if key in (27, ord('q')):
            self.game.help_mode = False

    def handle_debug_input(self, key: int) -> None:
        # Handle debug menu options
        if key == 27:  # ESC key
            self.game.debug_mode = False
        elif key == ord('a'):  # Create weapon
            item = self.game.create_specific_item('weapon')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('b'):  # Create missile weapon and a stack of its ammo
            item = self.game.create_specific_item('missile weapon')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
                ammo = self.game.create_ammo_for(item)
                if ammo is not None:
                    self.game.player.add_item(ammo, ammo.quantity)
                    self.game.messages.append(f"Created {ammo.quantity} {plural(ammo.name, ammo.quantity)} in your inventory.")
        elif key == ord('c'):  # Create helmet
            item = self.game.create_specific_item('helmet')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('d'):  # Create amulet
            item = self.game.create_specific_item('amulet')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('e'):  # Create shield
            item = self.game.create_specific_item('shield')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('f'):  # Create armor
            item = self.game.create_specific_item('armor')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('g'):  # Create cloak
            item = self.game.create_specific_item('cloak')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('h'):  # Create girdle
            item = self.game.create_specific_item('girdle')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('i'):  # Create gauntlets
            item = self.game.create_specific_item('gauntlets')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('j'):  # Create boots
            item = self.game.create_specific_item('boots')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('k'):  # Create ring
            item = self.game.create_specific_item('ring')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('l'):  # Create bracers
            item = self.game.create_specific_item('bracers')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('m'):  # Create potion
            item = self.game.create_specific_item('potion')
            if item:
                self.game.player.add_item(item)
                self.game.messages.append(f"Created {item.name} in your inventory.")
        elif key == ord('n'):  # Map level
            self.game.map_current_level()
        elif key == ord('o'):  # Level up
            self.game.level_up_player()
        elif key == ord('r'):  # Identify every item kind and the pack
            self.game.debug_reveal_items()
        elif key == ord('x'):  # Descend to final depth
            self.game.debug_descend_to_final_depth()
        elif key == ord('s'):  # Spawn random item (legacy)
            self.game.spawn_item_in_inventory()
        elif key == ord('t'):  # Add time
            self.game.time += 1000
            self.game.messages.append("Added 1000 time units.")
        elif key == ord('w'):  # Decrease walk speed
            self.game.walk_speed = max(1, self.game.walk_speed - 1)
            self.game.messages.append(f"Walk speed decreased to {self.game.walk_speed} ms.")
        elif key == ord('p'):  # Increase walk speed
            self.game.walk_speed = min(100, self.game.walk_speed + 1)
            self.game.messages.append(f"Walk speed increased to {self.game.walk_speed} ms.")

    def _clear_save_mode(self, mode_attr: str) -> None:
        setattr(self.game, mode_attr, False)
        self.game.save_slot = None
        self.game.save_info_cache = None

    def handle_save_input(self, key: int) -> None:
        """Handle input for save game mode."""
        if key == 27:
            self._clear_save_mode('save_mode')
            return

        if self.game.save_slot is None:
            if 49 <= key <= 57:
                self.game.save_slot = key - ord('0')
            elif key == ord('0'):
                self.game.save_slot = 10
        else:
            if key in (ord('y'), ord('Y')):
                try:
                    self.game.save_manager.save_game(self.game, self.game.save_slot)
                    if self.game.active_save_slot == EMERGENCY_SLOT:
                        # Playing on from the crash save: it is stale once saved to a slot.
                        self.game.save_manager.delete_save(EMERGENCY_SLOT)
                    self.game.active_save_slot = self.game.save_slot
                    self.game.messages.append(f"Game saved to slot {self.game.save_slot}.")
                except Exception as e:
                    self.game.messages.append(f"Failed to save game: {e}")
                self._clear_save_mode('save_mode')
            elif key in (ord('n'), ord('N'), 27):
                self._clear_save_mode('save_mode')

    def handle_load_input(self, key: int) -> None:
        """Handle input for load game mode."""
        if key == 27:
            self._clear_save_mode('load_mode')
            return

        if self.game.save_slot is None:
            if 49 <= key <= 57:
                self.game.save_slot = key - ord('0')
            elif key == ord('0'):
                self.game.save_slot = 10
        else:
            if key in (ord('y'), ord('Y')):
                try:
                    self.game.save_manager.load_game(self.game, self.game.save_slot)
                    self.game.active_save_slot = self.game.save_slot
                    self.game.messages.append(f"Game loaded from slot {self.game.save_slot}.")
                except Exception as e:
                    self.game.messages.append(f"Failed to load game: {e}")
                self._clear_save_mode('load_mode')
            elif key in (ord('n'), ord('N'), 27):
                self._clear_save_mode('load_mode')

    def handle_delete_input(self, key: int) -> None:
        """Handle input for delete save mode."""
        if key == 27:
            self._clear_save_mode('delete_mode')
            return

        if self.game.save_slot is None:
            if 49 <= key <= 57:
                self.game.save_slot = key - ord('0')
            elif key == ord('0'):
                self.game.save_slot = 10
        else:
            if key in (ord('y'), ord('Y')):
                try:
                    if self.game.active_save_slot == self.game.save_slot:
                        self.game.active_save_slot = None
                    if self.game.save_manager.delete_save(self.game.save_slot):
                        self.game.messages.append(f"Save slot {self.game.save_slot} deleted.")
                    else:
                        self.game.messages.append(f"Save slot {self.game.save_slot} was already empty.")
                except Exception as e:
                    self.game.messages.append(f"Failed to delete save: {e}")
                self._clear_save_mode('delete_mode')
            elif key in (ord('n'), ord('N'), 27):
                self._clear_save_mode('delete_mode')

    def handle_save_load_menu_input(self, key: int) -> None:
        """Handle input for the save/load menu accessed by pressing ESC."""
        if key == 27:  # ESC key
            self.game.save_load_menu_mode = False
            return

        if key == ord('s'):
            self.game.save_mode = True
            self.game.save_load_menu_mode = False
            self.game.save_info_cache = self.game.save_manager.get_all_save_info()
            return

        if key == ord('l'):
            self.game.load_mode = True
            self.game.save_load_menu_mode = False
            self.game.save_info_cache = self.game.save_manager.get_all_save_info()
            return

        if key == ord('d'):
            self.game.delete_mode = True
            self.game.save_load_menu_mode = False
            self.game.save_info_cache = self.game.save_manager.get_all_save_info()
            return

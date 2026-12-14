from __future__ import annotations

import curses
import unittest
from unittest.mock import MagicMock, patch

from classes.game import Game
from classes.identification import Identification
from classes.inventory_view import Category, InventoryEntry, InventoryView, SortOrder, category_of
from classes.item import Equipment, Item
from pRoguelike import _draw_screen  # pyright: ignore[reportPrivateUsage]


class TestInventoryView(unittest.TestCase):
    def test_visible_item_types_define_the_categories(self) -> None:
        for slot, category in (
            ("weapon", Category.WEAPONS), ("missile weapon", Category.WEAPONS),
            ("shield", Category.ARMOUR), ("boots", Category.ARMOUR),
            ("ring", Category.JEWELLERY), ("amulet", Category.JEWELLERY),
        ):
            with self.subTest(slot=slot):
                self.assertEqual(category_of(Equipment(slot, slot, "", 0)), category)
        for material, category in (
            ("potion", Category.POTIONS), ("scroll", Category.SCROLLS), ("food", Category.FOOD),
            ("drink", Category.FOOD), ("herb", Category.FOOD), ("book", Category.BOOKS),
            ("crystal", Category.OTHER), (None, Category.OTHER),
        ):
            with self.subTest(material=material):
                self.assertEqual(category_of(Item("Item", None, material_type=material)), category)
        arrow = Item("Arrow", None, material_type="wood")
        arrow.ammo_type = "arrow"
        self.assertEqual(category_of(arrow), Category.AMMO)

    def test_group_heading_repeats_and_page_letters_stop_at_z(self) -> None:
        view = InventoryView()
        items = [(Item(f"Rock {i:02}", None), 1) for i in range(28)]
        pages = view.pages(items, lambda item: item.name, 40, 50)
        self.assertEqual([len(page) for page in pages], [27, 3])
        self.assertTrue(all(page[0] == Category.OTHER for page in pages))
        self.assertEqual(
            [row.item for page in pages for row in page if isinstance(row, InventoryEntry)],
            [item for item, _ in items],
        )


class TestPackScreens(unittest.TestCase):
    def setUp(self) -> None:
        self.screen = MagicMock()
        self.screen.getmaxyx.return_value = (24, 80)
        self.game = Game.create_minimal(24, 80, self.screen)
        for slot in self.game.player.get_equipped_items():
            self.game.player.unequip_item(slot)
        self.game.player.inventory.clear()

    def text_lines(self) -> list[str]:
        self.screen.addstr.reset_mock()
        with patch("curses.color_pair", return_value=0):
            _draw_screen(self.screen, self.game)
        return [call.args[2].strip() for call in self.screen.addstr.call_args_list if call.args[1] == 0]

    def test_filters_and_sorting_use_visible_names_and_keep_pack_order(self) -> None:
        flask = Item("A secret potion", None, material_type="potion")
        vial = Item("Z secret potion", None, material_type="potion")
        sword = Equipment("Sword", "weapon", "hands", 0)
        sword.enchant_known = False
        self.game.player.identification = Identification({flask.name: "yellow", vial.name: "blue"})
        for item, count in ((flask, 3), (sword, 1), (vial, 2)):
            self.game.player.add_item(item, count)
        original = self.game.player.get_inventory_items()

        self.game.handle_input(ord('i'))
        self.assertEqual(self.text_lines()[3:8], [
            "Weapons", "a) Sword [1]", "Potions", "b) blue potion [2]", "c) yellow potion [3]",
        ])
        self.game.handle_input(9)
        self.assertIn("Filter: Weapons  Sort: Category", self.text_lines())
        self.game.handle_input(9)
        self.assertIn("Filter: Potions  Sort: Category", self.text_lines())
        self.game.handle_input(curses.KEY_BTAB)
        self.assertIn("Filter: Weapons  Sort: Category", self.text_lines())
        self.game.handle_input(ord('0'))
        self.game.handle_input(ord('S'))
        self.assertEqual(self.text_lines()[3:6], [
            "a) blue potion [2]", "b) Sword [1]", "c) yellow potion [3]",
        ])
        self.game.handle_input(ord('S'))
        self.assertEqual(self.text_lines()[3:6], [
            "a) yellow potion [3]", "b) blue potion [2]", "c) Sword [1]",
        ])
        self.assertEqual(self.game.inventory_view.sort_order, SortOrder.QUANTITY)
        self.assertEqual(self.game.player.get_inventory_items(), original)
        self.assertEqual(self.game.turn_count, 0)

    def test_use_examine_and_drop_match_the_displayed_letter(self) -> None:
        sword = Equipment("Sword", "weapon", "hands", 0, damage=3)
        shield = Equipment("Shield", "shield", "hands", 0)
        sword.enchant_known = shield.enchant_known = False
        self.game.player.add_item(shield)
        self.game.player.add_item(sword)
        self.game.handle_input(ord('I'))
        self.game.handle_input(9)  # Weapons only
        self.assertIn("a) Sword [1]", self.text_lines())
        self.game.handle_input(ord('a'))
        self.assertIs(self.game.examined_item, sword)
        self.game.handle_input(27)
        self.game.handle_input(ord('I'))
        self.game.handle_input(ord('a'))
        self.assertIs(self.game.player.melee_weapon, sword)
        self.assertIn("No items match this filter.", self.text_lines())
        self.game.handle_input(27)

        self.game.handle_input(ord('d'))
        self.assertIn("Filter: Weapons  Sort: Category", self.text_lines())
        self.game.handle_input(ord('0'))
        self.assertIn("a) Shield [1]", self.text_lines())
        self.game.handle_input(ord('a'))
        self.assertEqual([item.name for item in self.game.items], ["Shield"])
        self.assertFalse(self.game.drop_mode)

    def test_short_terminal_letters_and_navigation_stay_within_the_page(self) -> None:
        for i in range(7):
            self.game.player.add_item(Item(f"Pebble {i}", None))
        self.screen.getmaxyx.return_value = (10, 40)
        self.game.handle_input(ord('I'))
        lines = self.text_lines()
        self.assertIn("e) Pebble 4 [1]", lines)
        self.assertNotIn("f) Pebble 5 [1]", lines)
        self.assertIn("Page 1/2", lines[-1])
        self.assertTrue(all(0 <= call.args[0] < 10 for call in self.screen.addstr.call_args_list))
        self.game.handle_input(ord('f'))
        self.assertIsNone(self.game.examined_item)
        self.game.handle_input(ord('.'))
        self.assertIn("a) Pebble 5 [1]", self.text_lines())
        self.game.handle_input(ord(','))
        self.assertEqual(self.game.inventory_view.page, 0)
        self.game.handle_input(curses.KEY_NPAGE)
        self.screen.getmaxyx.return_value = (24, 80)
        self.assertIn("Page 1/1", self.text_lines()[-1])
        self.game.handle_input(ord('a'))
        self.assertEqual(self.game.examined_item.name if self.game.examined_item else None, "Pebble 0")

    def test_empty_pack_stays_on_page_one(self) -> None:
        self.game.handle_input(ord('i'))
        for key in (9, ord('+'), curses.KEY_PPAGE, ord('a')):
            self.game.handle_input(key)
        lines = self.text_lines()
        self.assertIn("Your pack is empty.", lines)
        self.assertIn("Page 1/1", lines[-1])
        self.assertEqual(self.game.messages[-1], "Invalid item.")

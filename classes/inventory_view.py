"""Categories, sorting and page layout for the pack screens."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from classes.item import Equipment, Item


class Category(Enum):
    WEAPONS = "Weapons"
    ARMOUR = "Armour"
    JEWELLERY = "Jewellery"
    AMMO = "Ammunition"
    POTIONS = "Potions"
    SCROLLS = "Scrolls"
    FOOD = "Food & herbs"
    BOOKS = "Spellbooks"
    OTHER = "Other"


class SortOrder(Enum):
    CATEGORY = "Category"
    NAME = "Name"
    QUANTITY = "Quantity"


CATEGORIES = list(Category)
SORT_ORDERS = list(SortOrder)
# The title, controls, filter/sort status and page footer each get a row.
INVENTORY_LIST_START = 3

_CONSUMABLE_CATEGORIES = {
    "potion": Category.POTIONS,
    "scroll": Category.SCROLLS,
    "food": Category.FOOD,
    "drink": Category.FOOD,
    "herb": Category.FOOD,
    "book": Category.BOOKS,
}


def category_of(item: Item) -> Category:
    if isinstance(item, Equipment):
        if item.is_weapon:
            return Category.WEAPONS
        if item.slot in ("ring", "amulet"):
            return Category.JEWELLERY
        return Category.ARMOUR
    if item.is_ammo:
        return Category.AMMO
    return _CONSUMABLE_CATEGORIES.get(item.material_type or "", Category.OTHER)


@dataclass(frozen=True)
class InventoryEntry:
    item: Item
    count: int
    name: str
    category: Category


InventoryRows = list[Category | InventoryEntry]


@dataclass
class InventoryView:
    category: Category | None = None
    sort_order: SortOrder = SortOrder.CATEGORY
    page: int = 0

    def cycle_category(self, items: list[tuple[Item, int]], step: int) -> None:
        available = {category_of(item) for item, _ in items}
        choices: list[Category | None] = [None, *CATEGORIES]
        index = choices.index(self.category)
        for offset in range(1, len(choices) + 1):
            choice = choices[(index + step * offset) % len(choices)]
            if choice is None or choice in available:
                self.category = choice
                self.page = 0
                return

    def pages(
        self,
        items: list[tuple[Item, int]],
        item_name: Callable[[Item], str],
        height: int,
        item_limit: int,
    ) -> list[InventoryRows]:
        entries = [InventoryEntry(item, count, item_name(item), category_of(item)) for item, count in items]
        if self.category is not None:
            entries = [entry for entry in entries if entry.category == self.category]
        entries.sort(key=lambda entry: entry.name.casefold())
        if self.sort_order == SortOrder.QUANTITY:
            entries.sort(key=lambda entry: entry.count, reverse=True)
        grouped = self.sort_order == SortOrder.CATEGORY and self.category is None
        if grouped:
            entries.sort(key=lambda entry: CATEGORIES.index(entry.category))

        row_limit = max(2, height - INVENTORY_LIST_START - 1)
        item_limit = min(26, max(1, item_limit))
        rows: InventoryRows = []
        pages: list[InventoryRows] = [rows]
        previous: Category | None = None
        item_count = 0
        for entry in entries:
            heading = grouped and previous != entry.category
            rows_needed = 2 if heading else 1
            if len(rows) + rows_needed > row_limit or item_count == item_limit:
                rows = []
                pages.append(rows)
                item_count = 0
                heading = grouped
            if heading:
                rows.append(entry.category)
            rows.append(entry)
            previous = entry.category
            item_count += 1
        self.page = min(self.page, len(pages) - 1)
        return pages

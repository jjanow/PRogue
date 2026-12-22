"""Shops and the gold economy.

Shop kinds, pricing and the stock rules live in ``data/shops.json``. A ``Shop`` is one
shopkeeper on the current map (the ``SHOPKEEPER_TILE``, opened by walking into it): town
shops are stocked from ``Game.max_depth`` and restocked each time the town map loads, a
rare dungeon shop is stocked from its level's depth and sells at a markup. Prices are not
stored: they come from an item's value, the shop's markup and the player's Charisma (and,
a little, Appearance) each time they are shown, so a Charisma boost shows at once.
"""
from __future__ import annotations

import json
import math
from classes import rng as random
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from classes import effects, perks, skill_system
from classes.item import Equipment, Item
from classes.item_loader import (
    all_ammo,
    all_consumables,
    all_equipment,
    materials_for,
    create_ammo,
    forge_equipment,
    is_artifact,
    shop_only_consumables,
)

if TYPE_CHECKING:
    from classes.entity import Entity

SHOPS_PATH = Path(__file__).parent.parent / "data" / "shops.json"
# The map tile of a shopkeeper: impassable, walking into it opens the shop.
SHOPKEEPER_TILE = '$'
BOOKSHOP_ID = 'bookshop'
# A "shop:<shop id>" spawn tag marks a town shopkeeper.
TOWN_SHOP_TAG_PREFIX = "shop:"

STOCK_KINDS = frozenset({'consumable', 'equipment', 'ammo'})
SERVICE_EFFECTS = frozenset({'heal', 'cure_poison', 'remove_curse'})
# Lines per page of the shop screen (one letter each).
SHOP_PAGE_SIZE = 26


@dataclass(frozen=True)
class Pricing:
    buy_markup: float = 1.0
    sell_fraction: float = 0.5
    unidentified_sell_factor: float = 0.5
    charisma_base: int = 10
    charisma_step: float = 0.03
    min_charisma_factor: float = 0.7
    max_charisma_factor: float = 1.3
    appearance_base: int = 10
    appearance_step: float = 0.01
    min_appearance_factor: float = 0.95
    max_appearance_factor: float = 1.05
    enchantment_value: float = 0.25


@dataclass(frozen=True)
class StockRule:
    """One kind of goods a shop carries: ``kind`` plus optional filters, picked by ``weight``."""
    kind: str
    slots: tuple[str, ...] = ()
    material_types: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()
    weight: float = 1.0


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    effect: str
    price: int


@dataclass(frozen=True)
class ShopKind:
    id: str
    name: str
    keeper: str
    stock_size: tuple[int, int] = (0, 0)
    stock: tuple[StockRule, ...] = ()
    services: tuple[Service, ...] = ()
    fixed_stock: tuple[tuple[str, int], ...] = ()

    @property
    def is_temple(self) -> bool:
        """A shop that sells services (healing, curing) and no goods."""
        return bool(self.services)


@dataclass(frozen=True)
class ShopConfig:
    pricing: Pricing
    value_cap_base: float
    value_cap_per_depth: float
    ammo_bundle: int
    dungeon_chance: float
    dungeon_markup: float
    dungeon_kinds: tuple[str, ...]
    kinds: dict[str, ShopKind]


def _str_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    values: list[Any] = cast(list[Any], raw)
    return tuple(str(v) for v in values)


def load_shop_config(path: str | Path = SHOPS_PATH) -> ShopConfig:
    """Read ``data/shops.json``; unknown stock kinds, service effects or shop ids raise ``ValueError``."""
    with open(path, 'r') as f:
        data: dict[str, Any] = json.load(f)
    pricing_raw: dict[str, Any] = data.get('pricing', {})
    defaults = Pricing()
    pricing = Pricing(
        buy_markup=float(pricing_raw.get('buy_markup', defaults.buy_markup)),
        sell_fraction=float(pricing_raw.get('sell_fraction', defaults.sell_fraction)),
        unidentified_sell_factor=float(
            pricing_raw.get('unidentified_sell_factor', defaults.unidentified_sell_factor)),
        charisma_base=int(pricing_raw.get('charisma_base', defaults.charisma_base)),
        charisma_step=float(pricing_raw.get('charisma_step', defaults.charisma_step)),
        min_charisma_factor=float(pricing_raw.get('min_charisma_factor', defaults.min_charisma_factor)),
        max_charisma_factor=float(pricing_raw.get('max_charisma_factor', defaults.max_charisma_factor)),
        appearance_base=int(pricing_raw.get('appearance_base', defaults.appearance_base)),
        appearance_step=float(pricing_raw.get('appearance_step', defaults.appearance_step)),
        min_appearance_factor=float(pricing_raw.get('min_appearance_factor', defaults.min_appearance_factor)),
        max_appearance_factor=float(pricing_raw.get('max_appearance_factor', defaults.max_appearance_factor)),
        enchantment_value=float(pricing_raw.get('enchantment_value', defaults.enchantment_value)),
    )
    kinds: dict[str, ShopKind] = {}
    consumable_names = {item.name for item in all_consumables}
    for raw in data.get('shops', []):
        shop_id = str(raw['id'])
        rules: list[StockRule] = []
        for rule in raw.get('stock', []):
            kind = str(rule['kind'])
            if kind not in STOCK_KINDS:
                raise ValueError(f"Shop {shop_id}: unknown stock kind {kind!r}")
            rules.append(StockRule(
                kind=kind,
                slots=_str_tuple(rule.get('slots')),
                material_types=_str_tuple(rule.get('material_types')),
                effects=_str_tuple(rule.get('effects')),
                weight=float(rule.get('weight', 1.0)),
            ))
        services: list[Service] = []
        for svc in raw.get('services', []):
            effect = str(svc['effect'])
            if effect not in SERVICE_EFFECTS:
                raise ValueError(f"Shop {shop_id}: unknown service effect {effect!r}")
            services.append(Service(str(svc['id']), str(svc['name']), effect, int(svc['price'])))
        lo, hi = raw.get('stock_size', [0, 0])
        fixed_stock: list[tuple[str, int]] = []
        for name, count in raw.get('fixed_stock', {}).items():
            if name not in consumable_names or not isinstance(count, int) or count < 1:
                raise ValueError(f"Shop {shop_id}: invalid fixed stock entry {name!r}")
            fixed_stock.append((name, count))
        kinds[shop_id] = ShopKind(
            id=shop_id,
            name=str(raw['name']),
            keeper=str(raw.get('keeper', 'the shopkeeper')),
            stock_size=(int(lo), int(hi)),
            stock=tuple(rules),
            services=tuple(services),
            fixed_stock=tuple(fixed_stock),
        )
    cap: dict[str, Any] = data.get('stock_value_cap', {})
    dungeon: dict[str, Any] = data.get('dungeon_shop', {})
    dungeon_kinds = _str_tuple(dungeon.get('kinds', []))
    for kind_id in dungeon_kinds:
        if kind_id not in kinds:
            raise ValueError(f"dungeon_shop.kinds: unknown shop {kind_id!r}")
    return ShopConfig(
        pricing=pricing,
        value_cap_base=float(cap.get('base', 150)),
        value_cap_per_depth=float(cap.get('per_depth', 40)),
        ammo_bundle=int(data.get('ammo_bundle', 10)),
        dungeon_chance=float(dungeon.get('chance', 0.0)),
        dungeon_markup=float(dungeon.get('markup', 1.0)),
        dungeon_kinds=dungeon_kinds,
        kinds=kinds,
    )


SHOP_CONFIG = load_shop_config()


# ----------------------------------------------------------------------
# Prices
# ----------------------------------------------------------------------

def charisma_factor(charisma: float, pricing: Pricing = SHOP_CONFIG.pricing) -> float:
    """Multiplier on buy prices: below 1 for a charming buyer, above 1 for a boor (clamped)."""
    factor = 1.0 - (charisma - pricing.charisma_base) * pricing.charisma_step
    return max(pricing.min_charisma_factor, min(pricing.max_charisma_factor, factor))


def appearance_factor(appearance: float, pricing: Pricing = SHOP_CONFIG.pricing) -> float:
    """A smaller multiplier on buy prices from looks: shopkeepers favour a handsome customer (clamped)."""
    factor = 1.0 - (appearance - pricing.appearance_base) * pricing.appearance_step
    return max(pricing.min_appearance_factor, min(pricing.max_appearance_factor, factor))


def price_factor(charisma: float, appearance: float | None = None,
                 pricing: Pricing = SHOP_CONFIG.pricing) -> float:
    """The combined Charisma and Appearance multiplier (``None`` Appearance counts as neutral)."""
    looks = pricing.appearance_base if appearance is None else appearance
    return charisma_factor(charisma, pricing) * appearance_factor(looks, pricing)


def item_value(item: Item, count: int = 1, pricing: Pricing = SHOP_CONFIG.pricing) -> float:
    """What ``count`` of ``item`` are worth: its gold value, more for a known positive enchantment."""
    value = float(item.gold_value)
    if isinstance(item, Equipment):
        if item.enchant_known:
            value *= max(0.1, 1.0 + pricing.enchantment_value * item.enchantment)
        value += sum(a.value for a in item.affixes if a.kind == 'mod' or item.enchant_known)
    return value * count


def buy_price(value: float, charisma: float, markup: float = 1.0,
              pricing: Pricing = SHOP_CONFIG.pricing, appearance: float | None = None,
              bargain: float = 1.0) -> int:
    """Gold the player pays for goods worth ``value`` (at least 1); ``bargain`` is the Bartering factor."""
    factor = price_factor(charisma, appearance, pricing) * bargain
    return max(1, math.ceil(value * pricing.buy_markup * markup * factor - 1e-9))


def sell_price(value: float, charisma: float, identified: bool,
               pricing: Pricing = SHOP_CONFIG.pricing, appearance: float | None = None,
               bargain: float = 1.0, share: float = 1.0, lowest: int | None = None) -> int:
    """Gold the player gets for goods worth ``value``: a fraction of it, less when unidentified.

    Charisma, Appearance and Bartering help here too, and ``share`` multiplies the offer, but the result
    stays below ``lowest``, the least the player could buy the same goods for (by default today's price),
    so buying and selling back can't make money.
    """
    factor = price_factor(charisma, appearance, pricing) * bargain
    fraction = pricing.sell_fraction * (1.0 if identified else pricing.unidentified_sell_factor)
    price = math.floor(value * fraction * (2.0 - factor) * share)
    if value <= 0:
        return 0
    if lowest is None:
        lowest = buy_price(value, charisma, 1.0, pricing, appearance, bargain)
    return max(0, min(price, lowest - 1))


def stock_value_cap(depth: int, config: ShopConfig = SHOP_CONFIG) -> float:
    """The most a stock item may be worth at ``depth``: deeper shops carry better goods."""
    return config.value_cap_base + config.value_cap_per_depth * max(0, depth)


# ----------------------------------------------------------------------
# Stock
# ----------------------------------------------------------------------

@dataclass
class StockEntry:
    item: Item
    count: int = 1


def clone_item(item: Item) -> Item:
    """A separate copy of a plain item (its effect rebuilt from the saved form)."""
    copy = Item.from_dict(item.to_dict())
    copy.x = copy.y = None
    return copy


def _consumable_pool(rule: StockRule) -> list[Item]:
    return [
        c for c in all_consumables
        if c.name not in shop_only_consumables
        and (not rule.material_types or c.material_type in rule.material_types)
        and (not rule.effects or c.effect_type in rule.effects)
    ]


def _equipment_pool(rule: StockRule) -> list[Equipment]:
    return [e for e in all_equipment if not rule.slots or e.slot in rule.slots]


def _affordable(pool: list[Item], cap: float) -> list[Item]:
    """The items worth at most ``cap``, or the cheapest one when none is."""
    within = [i for i in pool if i.gold_value <= cap]
    if within or not pool:
        return within
    return [min(pool, key=lambda i: i.gold_value)]


def _make_stock_item(rule: StockRule, cap: float, rng: random.Random, config: ShopConfig,
                     depth: int) -> StockEntry | None:
    if rule.kind == 'ammo':
        pool: list[Item] = _affordable(list(all_ammo), cap)
        if not pool:
            return None
        template = rng.choice(pool)
        return StockEntry(create_ammo(template), config.ammo_bundle * rng.randint(1, 3))
    if rule.kind == 'equipment':
        equipment = _equipment_pool(rule)
        if not equipment:
            return None
        template = rng.choice(equipment)
        from classes.game_config import GAME_CONFIG
        window = GAME_CONFIG.loot_materials
        top = window.power_range(depth)[1] if window is not None else float('inf')
        compatible = materials_for(template)
        affix_value = sum(affix.value for affix in template.affixes)
        materials = [m for m in compatible if m.power <= top
                     and template.gold_value * m.value_multiplier + affix_value <= cap]
        if not materials:
            materials = [min(compatible, key=lambda m: m.value_multiplier)]
        # Shop equipment is honest: plain +0, uncursed, and known to be.
        return StockEntry(forge_equipment(template, rng.choice(materials), rng=rng, enchant=False))
    pool = _affordable(list(_consumable_pool(rule)), cap)
    if not pool:
        return None
    return StockEntry(clone_item(rng.choice(pool)), rng.randint(1, 3))


def add_to_stock(stock: list[StockEntry], item: Item, count: int = 1) -> None:
    """Add goods to a stock list; plain items and ammo join an entry of the same name."""
    if not isinstance(item, Equipment):
        for entry in stock:
            if not isinstance(entry.item, Equipment) and entry.item.name == item.name:
                entry.count += count
                return
    stock.append(StockEntry(item, count))


def generate_stock(kind: ShopKind, depth: int, rng: random.Random | None = None,
                   config: ShopConfig = SHOP_CONFIG, customer: Entity | None = None) -> list[StockEntry]:
    """Fixed supplies plus random stock selected for the given depth, and for the perks of ``customer``."""
    rng = rng or random.RNG
    stock = [StockEntry(clone_item(next(c for c in all_consumables if c.name == name)), count)
             for name, count in kind.fixed_stock]
    if not kind.stock:
        return stock
    cap, more = stock_value_cap(depth, config), 0
    if customer is not None:
        cap, more = perks.modify(customer, 'stock_worth', cap), int(perks.modify(customer, 'stock', 0))
    lo, hi = kind.stock_size
    weights = [rule.weight for rule in kind.stock]
    for _ in range(rng.randint(lo, max(lo, hi)) + more):
        rule = rng.choices(kind.stock, weights=weights)[0]
        entry = _make_stock_item(rule, cap, rng, config, depth)
        if entry is not None:
            add_to_stock(stock, entry.item, entry.count)
    return stock


# ----------------------------------------------------------------------
# Shops
# ----------------------------------------------------------------------

@dataclass
class Shop:
    """One shopkeeper on the map and what they have for sale."""
    kind_id: str
    x: int
    y: int
    depth: int = 1
    markup: float = 1.0
    stock: list[StockEntry] = field(default_factory=lambda: [])

    @property
    def kind(self) -> ShopKind:
        return SHOP_CONFIG.kinds[self.kind_id]

    @property
    def name(self) -> str:
        return self.kind.name

    def restock(self, depth: int, rng: random.Random | None = None, customer: Entity | None = None) -> None:
        """Replace the stock with a fresh one for ``depth``."""
        self.depth = depth
        self.stock = generate_stock(self.kind, depth, rng, customer=customer)

    def unit_count(self, entry: StockEntry) -> int:
        """How many pieces one purchase of ``entry`` hands over (a bundle of ammo, else one)."""
        if entry.item.is_ammo:
            return min(entry.count, SHOP_CONFIG.ammo_bundle)
        return 1

    def price_of(self, entry: StockEntry, charisma: float, appearance: float | None = None,
                 bargain: float = 1.0) -> int:
        """Price of one purchase of ``entry``."""
        return buy_price(item_value(entry.item, self.unit_count(entry)), charisma, self.markup,
                         appearance=appearance, bargain=bargain)

    def service_price(self, service: Service, charisma: float, appearance: float | None = None,
                      bargain: float = 1.0) -> int:
        return buy_price(service.price, charisma, self.markup, appearance=appearance, bargain=bargain)

    def to_dict(self) -> dict[str, Any]:
        return {
            'kind': self.kind_id,
            'x': self.x,
            'y': self.y,
            'depth': self.depth,
            'markup': self.markup,
            'stock': [dict(entry.item.to_dict(), count=entry.count) for entry in self.stock],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Shop:
        stock: list[StockEntry] = []
        for raw in data.get('stock', []):
            item: Item = Equipment.from_dict(raw) if raw.get('slot') else Item.from_dict(raw)
            stock.append(StockEntry(item, int(raw.get('count', 1))))
        kind_id = str(data['kind'])
        if kind_id not in SHOP_CONFIG.kinds:
            raise ValueError(f"Saved shop of unknown kind {kind_id!r}")
        return cls(kind_id, int(data['x']), int(data['y']), int(data.get('depth', 1)),
                   float(data.get('markup', 1.0)), stock)


def make_shop(kind_id: str, x: int, y: int, depth: int, markup: float = 1.0,
              rng: random.Random | None = None, customer: Entity | None = None) -> Shop:
    """A stocked shop of ``kind_id`` with its keeper at (x, y); ``customer`` is the player it is stocked for."""
    shop = Shop(kind_id, x, y, depth, markup)
    shop.restock(depth, rng, customer)
    return shop


def shopkeeper_spot(room: tuple[int, int, int, int], grid: list[list[str]]) -> tuple[int, int] | None:
    """A floor tile in ``room`` whose eight neighbours are all floor, nearest the centre.

    Putting the (impassable) shopkeeper there can't cut the room or block a door.
    """
    rx, ry, rw, rh = room
    cx, cy = rx + rw // 2, ry + rh // 2
    candidates: list[tuple[int, int]] = []
    for y in range(ry + 1, ry + rh - 1):
        for x in range(rx + 1, rx + rw - 1):
            if all(
                0 <= y + dy < len(grid) and 0 <= x + dx < len(grid[y + dy])
                and grid[y + dy][x + dx] == '.'
                for dy in (-1, 0, 1) for dx in (-1, 0, 1)
            ):
                candidates.append((x, y))
    if not candidates:
        return None
    return min(candidates, key=lambda p: (abs(p[0] - cx) + abs(p[1] - cy), p[1], p[0]))


# ----------------------------------------------------------------------
# Transactions (each returns the message to show; nothing changes on refusal)
# ----------------------------------------------------------------------

def _charisma(player: Entity) -> float:
    return player.get_stat('charisma')


def _appearance(player: Entity) -> float:
    return player.get_stat('appearance')


def _haggle(player: Entity, goods: str, price: int) -> str:
    """Practice in Bartering for a deal over ``goods``: the message to add to the shop's, if any."""
    return ''.join(f" {line}" for line in skill_system.practice(
        player, skill_system.BARTERING, 'bargain', skill_system.worth_difficulty(price), goods))


def buy(shop: Shop, index: int, player: Entity) -> str:
    """The player buys one purchase of stock entry ``index`` (a bundle of ammo, else one item)."""
    if not 0 <= index < len(shop.stock):
        return "There is nothing like that for sale."
    entry = shop.stock[index]
    price = shop.price_of(entry, _charisma(player), _appearance(player), perks.bargain(player))
    name = player.item_name(entry.item)
    if purse(player) < price:
        return f"You can't afford the {name} ({price} gold; you have {player.money})."
    count = shop.unit_count(entry)
    if isinstance(entry.item, Equipment):
        bought: Item = entry.item
    elif entry.item.is_ammo:
        bought = create_ammo(entry.item, count)
    else:
        bought = clone_item(entry.item)
    entry.count -= count
    if entry.count <= 0:
        shop.stock.remove(entry)
    player.money -= price
    player.add_item(bought, count)
    what = f"{count} {name}" if count > 1 else f"the {name}"
    return f"You buy {what} for {price} gold." + _haggle(player, bought.name, price)


def purse(player: Entity) -> int:
    """What the player can pay with: their gold, and what a perk lets them owe."""
    return player.money + int(perks.modify(player, 'credit', 0))


# The most a drink adds to Charisma for a while.
_DRINK = max((float(i.value or 0) for i in all_consumables if i.effect_type == 'boost_charisma'), default=0.0)


def sell_offer(item: Item, count: int, player: Entity, charisma: float | None = None) -> int:
    """What a shopkeeper pays for ``count`` of ``item`` (full rate only once it is fully identified), always
    less than the player could buy it for with a drink that raises Charisma. ``charisma`` replaces the player's."""
    value, looks = item_value(item, count), _appearance(player)
    charm = _charisma(player) if charisma is None else charisma
    sober = _charisma(player) - player.status_comp.magnitude(effects.boost_id('charisma'))
    pricing = SHOP_CONFIG.pricing
    if player.identification is not None and not player.identification.is_fully_known(item):
        pricing = replace(pricing, unidentified_sell_factor=min(1.0, perks.modify(
            player, 'unknown_sale', pricing.unidentified_sell_factor)))
        identified = False
    else:
        identified = True
    return sell_price(value, charm, identified, pricing, looks, skill_system.bargain_factor(player),
                      perks.modify(player, 'selling', 1),
                      buy_price(value, max(charm, sober + _DRINK), appearance=looks, bargain=perks.bargain(player)))


def sell(shop: Shop, item: Item, player: Entity) -> str:
    """The player sells ``item`` from their pack: a whole stack of ammo, else one piece."""
    if shop.kind.is_temple:
        return f"{shop.kind.keeper} does not buy goods."
    held = player.inventory.get(item, 0)
    if held <= 0:
        return "You don't have that."
    name = player.item_name(item)
    if is_artifact(item):
        return f"{shop.kind.keeper} won't take the {name}: it is beyond price."
    count = held if item.is_ammo else 1
    price = sell_offer(item, count, player)
    if count == held:
        del player.inventory[item]
    else:
        player.inventory[item] -= count
    if isinstance(item, Equipment):
        goods: Item = item
    elif item.is_ammo:
        goods = create_ammo(item, count)
    else:
        goods = clone_item(item)
    add_to_stock(shop.stock, goods, count)
    player.money += price
    what = f"{count} {name}" if count > 1 else f"the {name}"
    return f"You sell {what} for {price} gold." + _haggle(player, item.name, price)


def buy_service(shop: Shop, index: int, player: Entity) -> str:
    """The player pays for temple service ``index``; there is no charge when it would do nothing."""
    services = shop.kind.services
    if not 0 <= index < len(services):
        return "There is no such service."
    service = services[index]
    price = shop.service_price(service, _charisma(player), _appearance(player), perks.bargain(player))
    worn = [slot['item'] for slot in player.equipment.values() if slot['item'] is not None]
    if service.effect == 'heal' and player.health >= player.max_health:
        return "You are not hurt."
    if service.effect == 'cure_poison' and not player.poisoned:
        return "You are not poisoned."
    if service.effect == 'remove_curse' and not any(item.cursed for item in worn):
        for item in worn:
            item.curse_known = True
        return f"{shop.kind.keeper} finds no curse on anything you wear."
    if purse(player) < price:
        return f"You can't afford that ({price} gold; you have {player.money})."
    player.money -= price
    if service.effect == 'heal':
        player.health = player.max_health
        result = "You feel completely healed."
    elif service.effect == 'cure_poison':
        result = player.cure_poison()
    else:
        result = player.remove_curse()
    return f"You pay {price} gold. {result}"

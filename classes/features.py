"""Room features: altars, fountains, forges and herb bushes (``data/features.json``).

The map generator places a feature's tile (``A`` altar, ``~`` fountain, ``f`` forge,
``b`` herb bush) in special rooms. Standing on one and pressing ``,`` uses it. A
feature's state (uses left) lives in ``Game.features`` keyed by position and is created
on first use from the data file, so levels and saves from before features have none.
A fountain that runs dry and a picked herb bush turn into their ``spent_tile`` (floor).

The pure parts (tables, weights, costs, rolls) take an optional ``random.Random`` so
tests can fix the outcome; the ``Game``-facing functions apply results and messages.
"""
from __future__ import annotations

import json
import os
from classes import rng as random
from collections.abc import Sequence
from curses import KEY_ENTER, KEY_NPAGE, KEY_PPAGE
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from classes.item import Equipment, Item
from classes.item_loader import all_consumables, create_effect, is_artifact
from classes.message_log import with_article
from classes.stat_effects import resists_drain

if TYPE_CHECKING:
    from classes.game import Game

FEATURES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'features.json')

# Map tile -> feature kind (only in the dungeon: in town '~' is plain water).
FEATURE_TILES: dict[str, str] = {
    'A': 'altar',
    '~': 'fountain',
    'f': 'forge',
    'b': 'herb_bush',
}

# Effects applied to the player through item_loader.create_effect (same as consumables).
ENTITY_EFFECTS = frozenset({
    'heal', 'restore_mana', 'boost_strength', 'boost_dexterity', 'boost_constitution',
    'boost_intelligence', 'boost_speed', 'boost_charisma', 'cure_poison', 'inflict_poison',
    'satiate', 'remove_curse',
})
# Effects resolved here because they need the game (gold, gear, monsters).
GAME_EFFECTS = frozenset({
    'nothing', 'gold', 'lose_gold', 'enchant_worn', 'curse_worn', 'identify_all', 'drain', 'summon',
})
OUTCOME_EFFECTS = ENTITY_EFFECTS | GAME_EFFECTS
# What a failed forging does to the item (gold is spent either way).
FORGE_FAILURES = frozenset({'nothing', 'lower', 'curse'})
DRAINABLE_STATS = frozenset({
    'strength', 'dexterity', 'constitution', 'intelligence', 'willpower', 'charisma', 'perception',
})

ENTER_KEYS = (10, 13, KEY_ENTER)
ESCAPE_KEY = 27
PAGE_DOWN_KEYS = (ord('+'), ord('='), KEY_NPAGE)
PAGE_UP_KEYS = (ord('-'), KEY_PPAGE)


@dataclass(frozen=True)
class Outcome:
    """One row of a weighted effect table."""
    effect: str
    weight: float
    value: float = 0.0
    duration: int = 0
    stat: str = ''
    message: str = ''


@dataclass(frozen=True)
class AltarConfig:
    name: str
    prayers: int
    blessing_weight: float
    curse_weight: float
    blessing_weight_per_piety: float
    max_piety: int
    piety_per_prayer: int
    sacrifice_piety: int
    sacrifice_gold_per_piety: int
    max_sacrifice_piety: int
    blessings: tuple[Outcome, ...]
    curses: tuple[Outcome, ...]


@dataclass(frozen=True)
class FountainConfig:
    name: str
    uses_min: int
    uses_max: int
    spent_tile: str
    spent_message: str
    effects: tuple[Outcome, ...]


@dataclass(frozen=True)
class ForgeConfig:
    name: str
    uses: int
    base_cost: int
    cost_per_enchantment: int
    max_enchantment: int
    base_fail: float
    fail_per_enchantment: float
    max_fail: float
    failures: tuple[Outcome, ...]


@dataclass(frozen=True)
class HerbBushConfig:
    name: str
    spent_tile: str
    count_min: int
    count_max: int
    herbs: tuple[tuple[str, float], ...]  # (consumable name, weight)


@dataclass(frozen=True)
class FeaturesConfig:
    altar: AltarConfig
    fountain: FountainConfig
    forge: ForgeConfig
    herb_bush: HerbBushConfig

    def name_of(self, kind: str) -> str:
        return {
            'altar': self.altar.name,
            'fountain': self.fountain.name,
            'forge': self.forge.name,
            'herb_bush': self.herb_bush.name,
        }.get(kind, kind)


@dataclass
class FeatureState:
    """A used feature: what it is and how many uses it has left."""
    kind: str
    uses_left: int

    def to_dict(self, x: int, y: int) -> dict[str, Any]:
        return {'x': x, 'y': y, 'kind': self.kind, 'uses_left': self.uses_left}


@dataclass(frozen=True)
class FeatureMenu:
    """The open altar (sacrifice) or forge item menu and the feature's position."""
    kind: str
    x: int
    y: int


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------

def _parse_outcome(data: dict[str, Any], allowed: frozenset[str], where: str) -> Outcome:
    effect = str(data['effect'])
    if effect not in allowed:
        raise ValueError(f"{where}: unknown effect '{effect}'")
    stat = str(data.get('stat', ''))
    if effect == 'drain' and stat not in DRAINABLE_STATS:
        raise ValueError(f"{where}: drain needs a stat, got '{stat}'")
    weight = float(data.get('weight', 1))
    if weight <= 0:
        raise ValueError(f"{where}: weight must be positive")
    return Outcome(
        effect=effect,
        weight=weight,
        value=float(data.get('value', 0)),
        duration=int(data.get('duration', 0)),
        stat=stat,
        message=str(data.get('message', '')),
    )


def _parse_table(raw: list[dict[str, Any]], allowed: frozenset[str], where: str) -> tuple[Outcome, ...]:
    if not raw:
        raise ValueError(f"{where}: empty effect table")
    return tuple(_parse_outcome(entry, allowed, where) for entry in raw)


def parse_features(data: dict[str, Any]) -> FeaturesConfig:
    altar: dict[str, Any] = data['altar']
    fountain: dict[str, Any] = data['fountain']
    forge: dict[str, Any] = data['forge']
    bush: dict[str, Any] = data['herb_bush']
    raw_herbs: list[dict[str, Any]] = bush['herbs']
    if not raw_herbs:
        raise ValueError("herb_bush: no herbs")
    herb_rows = tuple((str(h['item']), float(h.get('weight', 1))) for h in raw_herbs)
    uses_min = int(fountain.get('uses_min', 1))
    uses_max = int(fountain.get('uses_max', uses_min))
    if uses_min < 1 or uses_max < uses_min:
        raise ValueError("fountain: need 1 <= uses_min <= uses_max")
    count_min = int(bush.get('count_min', 1))
    count_max = int(bush.get('count_max', count_min))
    if count_min < 1 or count_max < count_min:
        raise ValueError("herb_bush: need 1 <= count_min <= count_max")
    return FeaturesConfig(
        altar=AltarConfig(
            name=str(altar.get('name', 'altar')),
            prayers=int(altar.get('prayers', 1)),
            blessing_weight=float(altar.get('blessing_weight', 1)),
            curse_weight=float(altar.get('curse_weight', 1)),
            blessing_weight_per_piety=float(altar.get('blessing_weight_per_piety', 1)),
            max_piety=int(altar.get('max_piety', 10)),
            piety_per_prayer=int(altar.get('piety_per_prayer', 3)),
            sacrifice_piety=int(altar.get('sacrifice_piety', 1)),
            sacrifice_gold_per_piety=max(1, int(altar.get('sacrifice_gold_per_piety', 100))),
            max_sacrifice_piety=int(altar.get('max_sacrifice_piety', 3)),
            blessings=_parse_table(altar['blessings'], OUTCOME_EFFECTS, 'altar blessings'),
            curses=_parse_table(altar['curses'], OUTCOME_EFFECTS, 'altar curses'),
        ),
        fountain=FountainConfig(
            name=str(fountain.get('name', 'fountain')),
            uses_min=uses_min,
            uses_max=uses_max,
            spent_tile=str(fountain.get('spent_tile', '.')),
            spent_message=str(fountain.get('spent_message', 'The fountain dries up.')),
            effects=_parse_table(fountain['effects'], OUTCOME_EFFECTS, 'fountain'),
        ),
        forge=ForgeConfig(
            name=str(forge.get('name', 'forge')),
            uses=int(forge.get('uses', 3)),
            base_cost=int(forge['base_cost']),
            cost_per_enchantment=int(forge.get('cost_per_enchantment', 0)),
            max_enchantment=int(forge.get('max_enchantment', 5)),
            base_fail=float(forge.get('base_fail', 0.1)),
            fail_per_enchantment=float(forge.get('fail_per_enchantment', 0.0)),
            max_fail=float(forge.get('max_fail', 0.9)),
            failures=_parse_table(forge['failures'], FORGE_FAILURES, 'forge failures'),
        ),
        herb_bush=HerbBushConfig(
            name=str(bush.get('name', 'herb bush')),
            spent_tile=str(bush.get('spent_tile', '.')),
            count_min=count_min,
            count_max=count_max,
            herbs=herb_rows,
        ),
    )


def load_features(path: str = FEATURES_PATH) -> FeaturesConfig:
    with open(path, 'r') as f:
        raw: dict[str, Any] = json.load(f)
    return parse_features(raw)


FEATURES: FeaturesConfig = load_features()


# ----------------------------------------------------------------------
# Pure rules
# ----------------------------------------------------------------------

def feature_kind(tile: str, in_town: bool) -> Optional[str]:
    """The feature kind a map tile stands for, or None (no features in town)."""
    if in_town:
        return None
    return FEATURE_TILES.get(tile)


def new_feature_state(kind: str, config: FeaturesConfig = FEATURES,
                      rng: Optional[random.Random] = None) -> FeatureState:
    """Fresh state for a feature nobody has used yet."""
    r = rng if rng is not None else random
    if kind == 'altar':
        return FeatureState(kind, config.altar.prayers)
    if kind == 'fountain':
        return FeatureState(kind, r.randint(config.fountain.uses_min, config.fountain.uses_max))
    if kind == 'forge':
        return FeatureState(kind, config.forge.uses)
    if kind == 'herb_bush':
        return FeatureState(kind, 1)
    raise ValueError(f"Unknown feature kind '{kind}'")


def choose_outcome(table: Sequence[Outcome], rng: Optional[random.Random] = None) -> Outcome:
    r = rng if rng is not None else random
    return r.choices(list(table), weights=[o.weight for o in table], k=1)[0]


def prayer_weights(piety: int, altar: AltarConfig) -> tuple[float, float]:
    """(blessing weight, curse weight): each point of piety adds to the blessing side."""
    return altar.blessing_weight + max(0, piety) * altar.blessing_weight_per_piety, altar.curse_weight


def blessing_chance(piety: int, altar: AltarConfig) -> float:
    bless, curse = prayer_weights(piety, altar)
    return bless / (bless + curse)


def roll_prayer(piety: int, altar: AltarConfig,
                rng: Optional[random.Random] = None) -> tuple[bool, Outcome]:
    """``(blessed, outcome)``: blessing or curse by piety, then a row from that table."""
    r = rng if rng is not None else random
    blessed = r.random() < blessing_chance(piety, altar)
    return blessed, choose_outcome(altar.blessings if blessed else altar.curses, rng)


def sacrifice_piety(item: Item, altar: AltarConfig) -> int:
    """Piety gained for sacrificing ``item``: a base plus a point per so much gold of value."""
    bonus = int(item.gold_value) // altar.sacrifice_gold_per_piety
    return min(altar.max_sacrifice_piety, altar.sacrifice_piety + bonus)


def forge_cost(item: Equipment, forge: ForgeConfig) -> int:
    return forge.base_cost + forge.cost_per_enchantment * max(0, item.enchantment)


def forge_fail_chance(item: Equipment, forge: ForgeConfig) -> float:
    return min(forge.max_fail, forge.base_fail + forge.fail_per_enchantment * max(0, item.enchantment))


def can_forge(item: Equipment, forge: ForgeConfig) -> bool:
    return item.enchantment < forge.max_enchantment


def roll_forge(item: Equipment, forge: ForgeConfig,
               rng: Optional[random.Random] = None) -> Optional[Outcome]:
    """Work ``item`` at the forge: ``None`` on success (+1), else the failure row applied.

    Success raises the enchantment by one; ``lower`` drops it by the row's value and
    ``curse`` curses the item. Either way the smith now knows the item's enchantment.
    """
    r = rng if rng is not None else random
    item.enchant_known = True
    if r.random() >= forge_fail_chance(item, forge):
        item.enchantment += 1
        return None
    failure = choose_outcome(forge.failures, rng)
    if failure.effect == 'lower':
        item.enchantment -= max(1, int(failure.value))
    elif failure.effect == 'curse':
        item.cursed = True
        item.curse_known = True
    return failure


def roll_herbs(bush: HerbBushConfig, rng: Optional[random.Random] = None) -> list[str]:
    """Names of the herbs one bush yields."""
    r = rng if rng is not None else random
    count = r.randint(bush.count_min, bush.count_max)
    names = [name for name, _ in bush.herbs]
    weights = [w for _, w in bush.herbs]
    return r.choices(names, weights=weights, k=count)


def make_consumable(name: str) -> Optional[Item]:
    """A fresh copy of the consumable called ``name``."""
    template = next((c for c in all_consumables if c.name == name), None)
    if template is None:
        return None
    return Item(
        template.name,
        template.effect,
        template.duration,
        value=template.value,
        weight=template.weight,
        effect_type=template.effect_type,
        gold_value=template.gold_value,
        material_type=template.material_type,
    )


def feature_states_to_list(states: dict[tuple[int, int], FeatureState]) -> list[dict[str, Any]]:
    return [state.to_dict(x, y) for (x, y), state in sorted(states.items())]


def feature_states_from_list(entries: list[dict[str, Any]]) -> dict[tuple[int, int], FeatureState]:
    states: dict[tuple[int, int], FeatureState] = {}
    for entry in entries:
        kind = str(entry['kind'])
        if kind not in FEATURE_TILES.values():
            raise ValueError(f"Unknown feature kind '{kind}'")
        states[(int(entry['x']), int(entry['y']))] = FeatureState(kind, int(entry['uses_left']))
    return states


# ----------------------------------------------------------------------
# Game-facing
# ----------------------------------------------------------------------

def _worn_equipment(game: Game) -> list[Equipment]:
    return [slot['item'] for slot in game.player.equipment.values() if slot['item'] is not None]


def apply_outcome(game: Game, outcome: Outcome, rng: Optional[random.Random] = None) -> str:
    """Apply one table row to the player; returns the message to show (flavour + result)."""
    r = rng if rng is not None else random
    player = game.player
    effect = outcome.effect
    result = ''
    if effect in ENTITY_EFFECTS:
        result = str(create_effect(effect, outcome.value, outcome.duration)(player))
    elif effect == 'gold':
        amount = r.randint(max(1, int(outcome.value) // 2), max(1, int(outcome.value)))
        game.gain_gold(amount)
        result = f"(+{amount} gold)"
    elif effect == 'lose_gold':
        amount = min(player.money, r.randint(max(1, int(outcome.value) // 2), max(1, int(outcome.value))))
        player.money -= amount
        result = f"(-{amount} gold)" if amount else ''
    elif effect == 'enchant_worn':
        worn = _worn_equipment(game)
        if worn:
            item = r.choice(worn)
            item.enchantment += max(1, int(outcome.value))
            item.enchant_known = True
            result = f"Your {game.item_name(item)} feels stronger."
    elif effect == 'curse_worn':
        worn = [i for i in _worn_equipment(game) if not i.cursed]
        if worn:
            item = r.choice(worn)
            item.cursed = True
            item.curse_known = True
            result = f"Your {game.item_name(item)} is cursed!"
    elif effect == 'identify_all':
        ident = game.identification
        for item in list(player.inventory) + _worn_equipment(game):
            ident.identify_fully(item)
        result = "You know everything you carry."
    elif effect == 'drain':
        stat = outcome.stat
        if resists_drain(player.get_stat('willpower'), rng):
            return ' '.join(part for part in (outcome.message, "You resist the drain.") if part)
        before = int(getattr(player, stat))
        setattr(player, stat, max(1, before - max(1, int(outcome.value))))
        result = f"(-{before - int(getattr(player, stat))} {stat.capitalize()})"
    elif effect == 'summon':
        result = _summon(game, max(1, int(outcome.value)), r)
    return ' '.join(part for part in (outcome.message, result) if part)


def _summon(game: Game, count: int, rng: random.Random | Any) -> str:
    """Put ``count`` level-appropriate monsters, awake, next to the player."""
    px, py = game.player.x, game.player.y
    free = [
        (px + dx, py + dy)
        for dy in (-1, 0, 1) for dx in (-1, 0, 1)
        if (dx or dy) and game.is_valid_move(px + dx, py + dy)
        and not any(e.x == px + dx and e.y == py + dy for e in game.enemies)
    ]
    rng.shuffle(free)
    names: list[str] = []
    for x, y in free[:count]:
        enemy = game._make_enemy(x, y)  # pyright: ignore[reportPrivateUsage]
        enemy.ai_state.state = 'alert'
        game.enemies.append(enemy)
        names.append(enemy.name)
    if not names:
        return ''
    return f"{with_article(names[0]).capitalize()} appears!" if len(names) == 1 else f"{len(names)} monsters appear!"


def feature_here(game: Game) -> Optional[tuple[int, int, str]]:
    """(x, y, kind) of the feature under the player, if any."""
    x, y = game.player.x, game.player.y
    if not (0 <= y < len(game.map) and 0 <= x < len(game.map[y])):
        return None
    kind = feature_kind(game.map[y][x], game.in_town)
    return None if kind is None else (x, y, kind)


def feature_state(game: Game, x: int, y: int, kind: str,
                  rng: Optional[random.Random] = None) -> FeatureState:
    """The state of the feature at (x, y), created on first use."""
    state = game.features.get((x, y))
    if state is None or state.kind != kind:
        state = new_feature_state(kind, FEATURES, rng)
        game.features[(x, y)] = state
    return state


def announce_feature(game: Game) -> None:
    """Message for stepping onto a feature."""
    here = feature_here(game)
    if here is None:
        return
    x, y, kind = here
    state = game.features.get((x, y))
    hints = {
        'altar': "There is an altar here. Press , to pray or sacrifice.",
        'fountain': "There is a fountain here. Press , to drink.",
        'forge': "There is a forge here. Press , to work an item.",
        'herb_bush': "There is a herb bush here. Press , to gather herbs.",
    }
    if kind == 'forge' and state is not None and state.uses_left <= 0:
        game.messages.append("There is a cold forge here.")
    elif kind == 'altar' and state is not None and state.uses_left <= 0:
        game.messages.append("There is a silent altar here. Press , to sacrifice.")
    else:
        game.messages.append(hints[kind])


def use_feature(game: Game, rng: Optional[random.Random] = None) -> bool:
    """Use the feature under the player (``,`` with nothing to pick up). False if there is none."""
    here = feature_here(game)
    if here is None:
        return False
    x, y, kind = here
    if kind == 'fountain':
        quaff_fountain(game, x, y, rng)
    elif kind == 'herb_bush':
        gather_herbs(game, x, y, rng)
    elif kind == 'altar':
        open_feature_menu(game, FeatureMenu('altar', x, y))
    elif kind == 'forge':
        state = feature_state(game, x, y, kind, rng)
        if state.uses_left <= 0:
            game.messages.append("The forge has gone cold.")
        elif not feature_menu_items(game, FeatureMenu('forge', x, y)):
            game.messages.append("You have nothing the forge can improve.")
        else:
            open_feature_menu(game, FeatureMenu('forge', x, y))
    return True


def quaff_fountain(game: Game, x: int, y: int, rng: Optional[random.Random] = None) -> None:
    cfg = FEATURES.fountain
    state = feature_state(game, x, y, 'fountain', rng)
    outcome = choose_outcome(cfg.effects, rng)
    game.messages.append(f"You drink from the fountain. {apply_outcome(game, outcome, rng)}".strip())
    state.uses_left -= 1
    if state.uses_left <= 0:
        game.map[y][x] = cfg.spent_tile
        del game.features[(x, y)]
        game.messages.append(cfg.spent_message)
    game.process_turn()


def gather_herbs(game: Game, x: int, y: int, rng: Optional[random.Random] = None) -> None:
    cfg = FEATURES.herb_bush
    gathered: list[str] = []
    for name in roll_herbs(cfg, rng):
        herb = make_consumable(name)
        if herb is not None:
            game.player.add_item(herb)
            gathered.append(name)
    game.map[y][x] = cfg.spent_tile
    game.features.pop((x, y), None)
    if gathered:
        game.messages.append(f"You gather {', '.join(gathered)}.")
    else:
        game.messages.append("The bush has nothing left worth taking.")
    game.process_turn()


def pray(game: Game, x: int, y: int, rng: Optional[random.Random] = None) -> None:
    cfg = FEATURES.altar
    state = feature_state(game, x, y, 'altar', rng)
    if state.uses_left <= 0:
        game.messages.append("You pray, but the altar is silent.")
        return
    blessed, outcome = roll_prayer(game.piety, cfg, rng)
    state.uses_left -= 1
    game.piety = max(0, game.piety - cfg.piety_per_prayer)
    verdict = "The gods are pleased." if blessed else "The gods are angered!"
    game.messages.append(f"You pray at the altar. {verdict} {apply_outcome(game, outcome, rng)}".strip())
    game.process_turn()


def sacrifice(game: Game, item: Item) -> None:
    """Burn one ``item`` on the altar: its full nature (and its kind) is revealed, piety rises."""
    cfg = FEATURES.altar
    name_before = game.item_name(item)
    if not game.player.remove_item(item):
        return
    game.identification.identify_fully(item)
    gained = min(sacrifice_piety(item, cfg), max(0, cfg.max_piety - game.piety))
    game.piety += gained
    true = game.item_name(item)
    reveal = f" It was {with_article(true)}." if true != name_before else ''
    favour = " You feel the gods' favour." if gained else " The gods are indifferent."
    game.messages.append(f"You sacrifice the {name_before}.{reveal}{favour}")
    game.process_turn()


def forge_item(game: Game, x: int, y: int, item: Equipment,
               rng: Optional[random.Random] = None) -> None:
    cfg = FEATURES.forge
    state = feature_state(game, x, y, 'forge', rng)
    if state.uses_left <= 0:
        game.messages.append("The forge has gone cold.")
        return
    if not can_forge(item, cfg):
        game.messages.append(f"The {game.item_name(item)} can be improved no further.")
        return
    cost = forge_cost(item, cfg)
    if game.player.money < cost:
        game.messages.append(f"You need {cost} gold to work the {game.item_name(item)}.")
        return
    game.player.money -= cost
    state.uses_left -= 1
    failure = roll_forge(item, cfg, rng)
    if failure is None:
        game.messages.append(f"You pay {cost} gold. The hammer rings true: {game.item_name(item)}.")
    else:
        game.messages.append(f"You pay {cost} gold. {failure.message} ({game.item_name(item)})")
    if state.uses_left <= 0:
        game.messages.append("The forge's fire dies down.")
    game.process_turn()


# ----------------------------------------------------------------------
# Item menu (altar sacrifice, forge)
# ----------------------------------------------------------------------

def open_feature_menu(game: Game, menu: FeatureMenu) -> None:
    game.feature_menu = menu
    game.backpack_page = 0


def feature_menu_items(game: Game, menu: Optional[FeatureMenu] = None) -> list[tuple[Item, int]]:
    """The items the open menu offers: inventory for the altar, improvable gear for the forge."""
    menu = menu if menu is not None else game.feature_menu
    if menu is None:
        return []
    if menu.kind == 'altar':
        return [(i, n) for i, n in game.player.get_inventory_items() if not is_artifact(i)]
    gear: list[Equipment] = _worn_equipment(game) + [
        i for i, _ in game.player.get_inventory_items() if isinstance(i, Equipment)
    ]
    return [(i, 1) for i in gear if can_forge(i, FEATURES.forge)]


def feature_menu_title(game: Game) -> str:
    menu = game.feature_menu
    if menu is None:
        return ''
    if menu.kind == 'altar':
        return "Altar: Enter to pray, or a letter to sacrifice that item"
    return f"Forge: improve which item? (you have {game.player.money} gold)"


def feature_menu_lines(game: Game) -> list[str]:
    """One line per item on the current page of the menu."""
    menu = game.feature_menu
    if menu is None:
        return []
    items = feature_menu_items(game)
    start = game.backpack_page * game.items_per_page
    worn = {id(i) for i in _worn_equipment(game)}
    lines: list[str] = []
    for i, (item, count) in enumerate(items[start:start + game.items_per_page]):
        key = chr(ord('a') + i)
        name = game.item_name(item)
        if menu.kind == 'forge' and isinstance(item, Equipment):
            cfg = FEATURES.forge
            where = " (worn)" if id(item) in worn else ''
            risk = int(round(forge_fail_chance(item, cfg) * 100))
            lines.append(f"{key}) {name}{where} - {forge_cost(item, cfg)} gold, {risk}% risk")
        else:
            lines.append(f"{key}) {name} [{count}]")
    return lines


def handle_feature_menu_key(game: Game, key: int, rng: Optional[random.Random] = None) -> None:
    menu = game.feature_menu
    if menu is None:
        return
    items = feature_menu_items(game)
    if key == ESCAPE_KEY:
        game.feature_menu = None
        return
    if key in PAGE_DOWN_KEYS:
        game.backpack_page = min(game.backpack_page + 1, max(0, (len(items) - 1) // game.items_per_page))
        return
    if key in PAGE_UP_KEYS:
        game.backpack_page = max(0, game.backpack_page - 1)
        return
    if menu.kind == 'altar' and key in ENTER_KEYS:
        game.feature_menu = None
        pray(game, menu.x, menu.y, rng)
        return
    if not ord('a') <= key <= ord('z'):
        return
    index = key - ord('a') + game.backpack_page * game.items_per_page
    if not 0 <= index < len(items):
        return
    item = items[index][0]
    game.feature_menu = None
    if menu.kind == 'altar':
        sacrifice(game, item)
    elif isinstance(item, Equipment):
        forge_item(game, menu.x, menu.y, item, rng)

"""The quest board in Millhaven (chunk 20): slay a unique, or fetch an item from depth N.

Offers come from ``data/quests.json`` and are drawn afresh on every return to town. The
player holds at most ``max_active`` quests; they are tracked in ``QuestLog`` (part of
``TownState``, saved) and paid out at the board. A hunted unique always appears on the first
new level at or below its quest depth; a fetch item is placed on its depth when that level is
generated (or into the cached level when the player has already been there).
"""
from __future__ import annotations

import json
import math
import os
from classes import rng as random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from classes.item import Equipment, Item
from classes.item_loader import all_equipment, forge_equipment
from classes.monster_loader import MonsterTemplate, all_monsters

if TYPE_CHECKING:
    from classes.game import Game

QUESTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'quests.json')

QUEST_KINDS = frozenset({'slay', 'fetch'})
# Material type of a fetch quest's item: no effect, not identifiable, worth nothing to shops.
QUEST_ITEM_MATERIAL = 'quest'


@dataclass(frozen=True)
class FetchItem:
    name: str
    giver: str


@dataclass(frozen=True)
class QuestConfig:
    max_active: int = 2
    offers: int = 3
    slay_base_gold: int = 100
    slay_gold_per_cr: int = 60
    slay_item_chance: float = 0.5
    slay_weight: float = 1.0
    fetch_base_gold: int = 40
    fetch_gold_per_depth: int = 25
    fetch_item_chance: float = 0.3
    fetch_weight: float = 2.0
    fetch_depth_above: int = 2
    fetch_items: tuple[FetchItem, ...] = ()


def parse_quest_config(data: dict[str, Any]) -> QuestConfig:
    slay: dict[str, Any] = data.get('slay', {})
    fetch: dict[str, Any] = data.get('fetch', {})
    items = tuple(FetchItem(str(e['name']), str(e.get('giver', 'a villager'))) for e in fetch.get('items', []))
    names = [i.name for i in items]
    if len(names) != len(set(names)):
        raise ValueError("quests.json: fetch item names must be unique")
    return QuestConfig(
        max_active=int(data.get('max_active', 2)),
        offers=int(data.get('offers', 3)),
        slay_base_gold=int(slay.get('base_gold', 100)),
        slay_gold_per_cr=int(slay.get('gold_per_cr', 60)),
        slay_item_chance=float(slay.get('item_chance', 0.5)),
        slay_weight=float(slay.get('weight', 1)),
        fetch_base_gold=int(fetch.get('base_gold', 40)),
        fetch_gold_per_depth=int(fetch.get('gold_per_depth', 25)),
        fetch_item_chance=float(fetch.get('item_chance', 0.3)),
        fetch_weight=float(fetch.get('weight', 2)),
        fetch_depth_above=int(fetch.get('depth_above', 2)),
        fetch_items=items,
    )


def load_quest_config(path: str = QUESTS_PATH) -> QuestConfig:
    with open(path) as f:
        return parse_quest_config(json.load(f))


QUEST_CONFIG = load_quest_config()


@dataclass
class Quest:
    """One quest: ``kind`` 'slay' (``target`` is a unique's name) or 'fetch' (``target`` is the
    item to bring back from ``depth``)."""
    kind: str
    target: str
    depth: int
    reward_gold: int
    reward_item: bool = False
    giver: str = ""
    # Fetch: the item has been put on its level.
    placed: bool = False

    def title(self) -> str:
        if self.kind == 'slay':
            return f"Slay {self.target} (around depth {self.depth})"
        return f"Bring back {self.target} from depth {self.depth} for {self.giver}"

    def short_title(self) -> str:
        if self.kind == 'slay':
            return f"Slay {self.target} (depth {self.depth}+)"
        return f"Find {self.target} (depth {self.depth})"

    def reward_text(self) -> str:
        return f"{self.reward_gold} gold" + (" and an item" if self.reward_item else "")

    def to_dict(self) -> dict[str, Any]:
        return {
            'kind': self.kind, 'target': self.target, 'depth': self.depth,
            'reward_gold': self.reward_gold, 'reward_item': self.reward_item,
            'giver': self.giver, 'placed': self.placed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Quest:
        kind = str(data['kind'])
        if kind not in QUEST_KINDS:
            raise ValueError(f"unknown quest kind {kind!r}")
        return cls(kind, str(data['target']), int(data['depth']), int(data['reward_gold']),
                   bool(data.get('reward_item', False)), str(data.get('giver', '')),
                   bool(data.get('placed', False)))


def _no_quests() -> list[Quest]:
    return []


@dataclass
class QuestLog:
    """The board's current offers, the player's active quests and how many were completed."""
    offers: list[Quest] = field(default_factory=_no_quests)
    active: list[Quest] = field(default_factory=_no_quests)
    completed: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {'offers': [q.to_dict() for q in self.offers],
                'active': [q.to_dict() for q in self.active],
                'completed': self.completed}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> QuestLog:
        return cls([Quest.from_dict(q) for q in data.get('offers', [])],
                   [Quest.from_dict(q) for q in data.get('active', [])],
                   int(data.get('completed', 0)))


# ----------------------------------------------------------------------
# Pure rules
# ----------------------------------------------------------------------

def unique_depth(challenge_rating: float, out_of_depth: Optional[float] = None) -> int:
    """The depth a unique of ``challenge_rating`` is hunted at: the middle of the depths where
    ``Game._maybe_spawn_unique`` can place it (level pool's top CR below it by at most
    ``UNIQUE_MAX_OUT_OF_DEPTH``), at least 1."""
    if out_of_depth is None:
        from classes.game import UNIQUE_MAX_OUT_OF_DEPTH
        out_of_depth = UNIQUE_MAX_OUT_OF_DEPTH
    # A level L's pool tops out at L*0.5+0.5; the unique fits for L in (2CR-2OOD-1, 2CR-1).
    return max(1, math.ceil(2 * challenge_rating - out_of_depth - 1))


def huntable_uniques(slain: set[str], taken: set[str]) -> list[MonsterTemplate]:
    """Uniques a slay quest can name: alive, not the final boss, not already hunted."""
    return [m for m in all_monsters
            if m.unique and not m.final_boss and m.name not in slain and m.name not in taken]


def make_quest_item(name: str) -> Item:
    """The item a fetch quest asks for."""
    return Item(name, None, weight=1, gold_value=0, material_type=QUEST_ITEM_MATERIAL)


def is_quest_item(item: Item) -> bool:
    return item.material_type == QUEST_ITEM_MATERIAL and not isinstance(item, Equipment)


def generate_offers(game: Game, rng: Optional[random.Random] = None,
                    config: QuestConfig = QUEST_CONFIG) -> list[Quest]:
    """Up to ``config.offers`` new notices, none repeating an active quest's target. Slay
    quests name uniques hunted no deeper than ``fetch_depth_above`` past the deepest level
    reached; fetch quests ask for an item from a depth near it (never the final depth)."""
    r = rng or random
    log = game.town.quests
    reach = max(1, game.max_depth) + config.fetch_depth_above
    taken = {q.target for q in log.active}
    offers: list[Quest] = []
    for _ in range(config.offers):
        slay_pool = [m for m in huntable_uniques(game.slain_uniques, taken)
                     if unique_depth(m.challenge_rating) <= reach]
        fetch_pool = [i for i in config.fetch_items if i.name not in taken]
        kinds: list[str] = []
        weights: list[float] = []
        if slay_pool and config.slay_weight > 0:
            kinds.append('slay')
            weights.append(config.slay_weight)
        if fetch_pool and config.fetch_weight > 0:
            kinds.append('fetch')
            weights.append(config.fetch_weight)
        if not kinds:
            break
        kind = r.choices(kinds, weights)[0]
        if kind == 'slay':
            m = r.choice(slay_pool)
            depth = unique_depth(m.challenge_rating)
            gold = config.slay_base_gold + int(config.slay_gold_per_cr * m.challenge_rating)
            quest = Quest('slay', m.name, depth, gold, r.random() < config.slay_item_chance,
                          giver="the watch")
        else:
            item = r.choice(fetch_pool)
            primary = game.world.locations[game.world.primary_dungeon]
            final_depth = primary.final_depth or game.game_config.final_depth
            top = max(1, min(reach, final_depth - 1))
            low = max(1, min(top, game.max_depth - 1))
            depth = r.randint(low, top)
            gold = config.fetch_base_gold + config.fetch_gold_per_depth * depth
            quest = Quest('fetch', item.name, depth, gold, r.random() < config.fetch_item_chance,
                          giver=item.giver)
        taken.add(quest.target)
        offers.append(quest)
    return offers


def refresh_offers(game: Game, rng: Optional[random.Random] = None) -> None:
    """New notices on the board (a return to town, or a new game)."""
    game.town.quests.offers = generate_offers(game, rng)


def is_complete(game: Game, quest: Quest) -> bool:
    """Slay: the unique is dead. Fetch: the player carries the item."""
    if quest.kind == 'slay':
        return quest.target in game.slain_uniques
    return any(is_quest_item(item) and item.name == quest.target for item in game.player.inventory)


def quest_status(game: Game, quest: Quest) -> str:
    if quest.kind == 'slay':
        return "slain: claim at the board" if is_complete(game, quest) else "hunting"
    if is_complete(game, quest):
        return "found: claim at the board"
    return "searching"


def active_quest_lines(game: Game) -> list[str]:
    """Two short lines per active quest, name then status (the character screen)."""
    lines: list[str] = []
    for quest in game.town.quests.active:
        lines += [quest.short_title(), f"  {quest_status(game, quest)}"]
    return lines


# ----------------------------------------------------------------------
# Board actions
# ----------------------------------------------------------------------

def accept(game: Game, index: int, config: QuestConfig = QUEST_CONFIG,
           rng: Optional[random.Random] = None) -> str:
    log = game.town.quests
    if not 0 <= index < len(log.offers):
        return "There is no such notice."
    if len(log.active) >= config.max_active:
        return f"You can take on at most {config.max_active} quests at once."
    quest = log.offers.pop(index)
    log.active.append(quest)
    if quest.kind == 'fetch':
        _place_in_cached_level(game, quest, rng)
    return f"You take the notice: {quest.title()}."


def abandon(game: Game, index: int) -> str:
    log = game.town.quests
    if not 0 <= index < len(log.active):
        return "You have no such quest."
    quest = log.active.pop(index)
    return f"You give up: {quest.title()}."


def reward_item(depth: int, rng: Optional[random.Random] = None) -> Optional[Equipment]:
    """A known, slightly enchanted piece of equipment from the quest's depth (one deeper)."""
    r = rng or random
    if not all_equipment:
        return None
    item = forge_equipment(r.choice(all_equipment), rng=rng, enchant=False, depth=depth + 1)
    item.enchantment = r.randint(1, 2)
    item.cursed = False
    item.enchant_known = True
    item.curse_known = True
    return item


def claim_completed(game: Game, rng: Optional[random.Random] = None) -> list[str]:
    """Pay out every completed active quest (opening the board does this)."""
    log = game.town.quests
    messages: list[str] = []
    for quest in [q for q in log.active if is_complete(game, q)]:
        if quest.kind == 'fetch':
            token = next(i for i in game.player.inventory if is_quest_item(i) and i.name == quest.target)
            game.player.remove_item(token)
        log.active.remove(quest)
        log.completed += 1
        game.player.money += quest.reward_gold
        text = f"Quest complete: {quest.title()}. You receive {quest.reward_gold} gold"
        if quest.reward_item:
            item = reward_item(quest.depth, rng)
            if item is not None:
                game.player.add_item(item)
                game.identification.identify_fully(item)
                text += f" and {game.item_name(item)}"
        messages.append(text + ".")
    return messages


# ----------------------------------------------------------------------
# Dungeon hooks
# ----------------------------------------------------------------------

def _free_floor(game: Game, map_grid: list[list[str]], taken: set[tuple[int, int]],
                rng: random.Random | Any) -> Optional[tuple[int, int]]:
    tiles = [(x, y) for y, row in enumerate(map_grid) for x, ch in enumerate(row)
             if ch == '.' and (x, y) not in taken]
    return rng.choice(tiles) if tiles else None


def _place_in_cached_level(game: Game, quest: Quest, rng: Optional[random.Random] = None) -> None:
    """A fetch quest for a depth the player has already visited: the item goes on that level."""
    state = game.level_cache.get((game.world.primary_dungeon, quest.depth))
    if state is None or quest.placed:
        return
    taken = {(e.x, e.y) for e in state.enemies}
    for pos in (state.stairs_x, state.stairs_y), (state.stairs_up_x, state.stairs_up_y):
        if pos[0] is not None and pos[1] is not None:
            taken.add((pos[0], pos[1]))
    spot = _free_floor(game, state.map, taken, rng or random)
    if spot is None:
        return
    item = make_quest_item(quest.target)
    item.x, item.y = spot
    state.items.append(item)
    quest.placed = True


def on_level_discarded(game: Game, items: list[Item]) -> None:
    """Return lost fetch items to their quest depths when the floor holding them is discarded."""
    lost = {item.name for item in items if is_quest_item(item)}
    for quest in game.town.quests.active:
        if quest.kind == 'fetch' and quest.target in lost and not is_complete(game, quest):
            quest.placed = False
            _place_in_cached_level(game, quest)


def on_new_level(game: Game, rng: Optional[random.Random] = None) -> None:
    """A freshly generated dungeon level: place fetch items for this depth, and bring a hunted
    unique onto the first new level at or below its quest depth (unless it lives elsewhere)."""
    if game.dungeon_id != game.world.primary_dungeon:
        return
    r = rng or random
    present = {e.name for e in game.enemies}
    present |= {e.name for state in game.level_cache.values() for e in state.enemies}
    occupied = {(e.x, e.y) for e in game.enemies}
    tiles = [(x, y) for rx, ry, rw, rh in game.rooms
             for y in range(ry, ry + rh) for x in range(rx, rx + rw)
             if game.map[y][x] == '.' and (x, y) not in occupied
             and not game._in_arrival_zone(x, y)]  # pyright: ignore[reportPrivateUsage]
    for quest in game.town.quests.active:
        if not tiles:
            return
        if quest.kind == 'fetch' and quest.depth == game.dungeon_level and not quest.placed:
            x, y = r.choice(tiles)
            item = make_quest_item(quest.target)
            item.x, item.y = x, y
            game.items.append(item)
            quest.placed = True
            game.messages.append(f"You sense that {quest.target} is somewhere on this level.")
        elif (quest.kind == 'slay' and game.dungeon_level >= quest.depth
              and quest.target not in game.slain_uniques and quest.target not in present):
            template = next((m for m in all_monsters if m.name == quest.target), None)
            if template is None:
                continue
            hidden = game.monster_spawn_tiles(tiles)
            if not hidden:
                continue
            x, y = r.choice(hidden)
            tiles.remove((x, y))
            game.enemies.append(game._make_unique(template, x, y))  # pyright: ignore[reportPrivateUsage]
            present.add(quest.target)
            game.messages.append(f"You feel that {quest.target} is near.")

"""Wandering townsfolk, quest boards and the shared bank.

``TownState`` (``Game.town``, saved) holds the NPCs, the bank's gold and items and the quest
log (classes/quests.py). NPCs are not monsters: they live here, not in ``Game.enemies``, so
nothing can attack them. Walking into one talks (a rumour from ``data/npcs.json``, no turn);
walking into the same one again right away swaps places. The quest board (``BOARD_TILE``) and
the bank counter (``BANK_TILE``) are impassable tiles placed by ``quest_board``/``bank`` spawn
tags in town maps. Walking into one opens its menu (``TownMenu``). A trainer (``classes/training.py``)
is an NPC with a ``trainer`` ID: it stands still, is walked around, and opens a menu of lessons.
"""
from __future__ import annotations

import json
import os
from classes import rng as random
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from textwrap import wrap
from typing import TYPE_CHECKING, Any, Optional

from curses import KEY_NPAGE, KEY_PPAGE

from classes import backgrounds, quests, skill_system, training
from classes.quests import QuestLog
from classes.item import Equipment, Item
from classes.shop import SHOP_CONFIG
from classes.static_map_loader import StaticMapLoader
from classes.targeting import chebyshev
from classes.traps import TRAP_CONFIG

if TYPE_CHECKING:
    from classes.game import Game

NPCS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'npcs.json')
TOWN_MAP_PATH = Path(__file__).parent.parent / "data" / "maps" / "town.json"

BOARD_TILE = '%'
BANK_TILE = '_'
BRIDGE_TILE = '-'
COUNTER_TILE = '='
INDOOR_FLOOR = ','
WALKABLE_TILES = frozenset({'.', INDOOR_FLOOR, BRIDGE_TILE, '<', '>', '/', 'T'})
RUMOUR_TOPICS = frozenset({'unique', 'trap', 'feature', 'shop', 'general'})

_TAB = 9
_ESCAPE = 27
_PAGE_DOWN = (ord('+'), ord('='), KEY_NPAGE)
_PAGE_UP = (ord('-'), KEY_PPAGE)
_DIRECTIONS = [(0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]


@dataclass(frozen=True)
class NpcKind:
    name: str
    char: str
    topics: tuple[str, ...]


@dataclass(frozen=True)
class NpcConfig:
    wander_chance: float
    npcs: tuple[NpcKind, ...]
    rumours: dict[str, tuple[str, ...]]


def parse_npc_config(data: dict[str, Any]) -> NpcConfig:
    rumours: dict[str, tuple[str, ...]] = {}
    for topic, lines in data.get('rumours', {}).items():
        if topic not in RUMOUR_TOPICS:
            raise ValueError(f"npcs.json: unknown rumour topic {topic!r}")
        rumours[topic] = tuple(str(line) for line in lines)
    kinds: list[NpcKind] = []
    for entry in data.get('npcs', []):
        topics = tuple(str(t) for t in entry.get('topics', ['general']))
        for topic in topics:
            if topic not in rumours:
                raise ValueError(f"npcs.json: {entry['name']} talks about {topic!r}, which has no rumours")
        char = str(entry.get('char', 't'))
        if len(char) != 1:
            raise ValueError(f"npcs.json: {entry['name']} needs a one-letter char")
        kinds.append(NpcKind(str(entry['name']), char, topics))
    return NpcConfig(float(data.get('wander_chance', 0.5)), tuple(kinds), rumours)


def load_npc_config(path: str = NPCS_PATH) -> NpcConfig:
    with open(path) as f:
        return parse_npc_config(json.load(f))


NPC_CONFIG = load_npc_config()


@dataclass
class Npc:
    name: str
    char: str
    x: int
    y: int
    topics: tuple[str, ...] = ('general',)
    trainer: str = ''  # its ID in ``training.TRAINERS``, '' for ordinary townsfolk

    def to_dict(self) -> dict[str, Any]:
        return {'name': self.name, 'char': self.char, 'x': self.x, 'y': self.y, 'topics': list(self.topics),
                'trainer': self.trainer}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Npc:
        return cls(str(data['name']), str(data.get('char', 't')), int(data['x']), int(data['y']),
                   tuple(str(t) for t in data.get('topics', ['general'])), str(data.get('trainer', '')))


def _items_to_list(items: Counter[Item]) -> list[dict[str, Any]]:
    return [{**item.to_dict(), 'count': count} for item, count in items.items()]


def _items_from_list(entries: list[dict[str, Any]]) -> Counter[Item]:
    items: Counter[Item] = Counter()
    for data in entries:
        item: Item = Equipment.from_dict(data) if data.get('slot') else Item.from_dict(data)
        item.x = item.y = None
        items[item] += int(data.get('count', 1))
    return items


def _no_npcs() -> list[Npc]:
    return []


def _no_trainers() -> dict[str, list[str]]:
    return {}


def _no_items() -> Counter[Item]:
    return Counter()


@dataclass
class TownState:
    """The current townsfolk and the shared bank and quest log (saved)."""
    npcs: list[Npc] = field(default_factory=_no_npcs)
    bank_gold: int = 0
    bank_items: Counter[Item] = field(default_factory=_no_items)
    quests: QuestLog = field(default_factory=QuestLog)
    # The NPC just talked to: (x, y, turn). Walking into it again on the same turn swaps places.
    talked: Optional[tuple[int, int, int]] = None
    # Town ID -> the IDs of its trainers (``training.deal``).
    trainers: dict[str, list[str]] = field(default_factory=_no_trainers)

    def to_dict(self) -> dict[str, Any]:
        return {
            'npcs': [npc.to_dict() for npc in self.npcs],
            'bank_gold': self.bank_gold,
            'bank_items': _items_to_list(self.bank_items),
            'quests': self.quests.to_dict(),
            'trainers': {town: list(ids) for town, ids in self.trainers.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TownState:
        return cls(
            [Npc.from_dict(n) for n in data.get('npcs', [])],
            int(data.get('bank_gold', 0)),
            _items_from_list(data.get('bank_items', [])),
            QuestLog.from_dict(data.get('quests', {})),
            trainers={str(town): [str(t) for t in ids] for town, ids in data.get('trainers', {}).items()},
        )


@dataclass
class TownVisit:
    explored: list[list[bool]]
    items: list[Item]


@dataclass
class TownMenu:
    """The open quest board (``kind`` 'board'), bank ('bank') or trainer ('trainer') screen."""
    kind: str
    depositing: bool = False
    page: int = 0
    trainer: str = ''


# ----------------------------------------------------------------------
# NPCs
# ----------------------------------------------------------------------

def npc_at(game: Game, x: int, y: int) -> Optional[Npc]:
    if not game.in_town:
        return None
    return next((n for n in game.town.npcs if (n.x, n.y) == (x, y)), None)


def _free_for_npc(game: Game, x: int, y: int) -> bool:
    """Streets and squares are marked with '.', while indoor floors use ','."""
    return (0 <= y < len(game.map) and 0 <= x < len(game.map[y]) and game.map[y][x] == '.'
            and (x, y) != (game.player.x, game.player.y)
            and not any((n.x, n.y) == (x, y) for n in game.town.npcs))


def place_npcs(game: Game, rng: Optional[random.Random] = None, config: NpcConfig = NPC_CONFIG) -> None:
    """Scatter townsfolk outside, away from the player and the dungeon entrance."""
    r = rng or random
    game.town.npcs = []
    keep_clear = [(game.player.x, game.player.y)]
    if game.stairs_x is not None and game.stairs_y is not None:
        keep_clear.append((game.stairs_x, game.stairs_y))
    tiles = [(x, y) for y, row in enumerate(game.map) for x, ch in enumerate(row)
             if ch == '.' and all(max(abs(x - cx), abs(y - cy)) > 2 for cx, cy in keep_clear)]
    for kind in config.npcs:
        if not tiles:
            break
        x, y = r.choice(tiles)
        tiles.remove((x, y))
        game.town.npcs.append(Npc(kind.name, kind.char, x, y, kind.topics))


def trainer_spots(game: Game) -> set[tuple[int, int]]:
    """Where trainers stand in the town the player is in; walking routes go round them."""
    return {(n.x, n.y) for n in game.town.npcs if n.trainer} if game.in_town else set()


def _trainer_tiles(game: Game) -> list[tuple[int, int]]:
    """Street tiles for trainers, best first, in an order that depends only on the run and the town:
    open on all sides (so nobody is walled in) before the rest, away from the gate and stairs."""
    keep_clear = [game.town_gate] if game.town_gate is not None else []
    if game.stairs_x is not None and game.stairs_y is not None:
        keep_clear.append((game.stairs_x, game.stairs_y))
    tiles = [(x, y) for y, row in enumerate(game.map) for x, ch in enumerate(row)
             if ch == '.' and all(max(abs(x - cx), abs(y - cy)) > 2 for cx, cy in keep_clear)]
    training.stream(game, f'trainers:{game.town_id}').shuffle(tiles)
    streets = set(tiles)
    return sorted(tiles, key=lambda t: any((t[0] + dx, t[1] + dy) not in streets for dx, dy in _DIRECTIONS))


def place_trainers(game: Game) -> None:
    """Put this town's trainers in the street, a few steps apart. Townsfolk in the way step aside, so
    they are scattered as they would be without trainers. Only the player standing on a trainer's tile
    (Recall, an older save) moves that trainer, until the next visit."""
    folk = game.town.npcs = [n for n in game.town.npcs if not n.trainer]
    tiles = [t for t in _trainer_tiles(game) if t != (game.player.x, game.player.y)]
    for trainer_id in training.deal(game).get(game.town_id, []):
        spot = next((t for t in tiles if all(chebyshev(t, other) > 3 for other in trainer_spots(game))), None)
        if spot is None:
            break
        trainer = training.TRAINERS[trainer_id]
        for npc in folk:
            if (npc.x, npc.y) == spot:
                aside = [t for t in tiles if t != spot and _free_for_npc(game, *t)]
                if aside:
                    npc.x, npc.y = min(aside, key=lambda t: chebyshev(t, (npc.x, npc.y)))
        game.town.npcs.append(Npc(trainer.name, trainer.char, *spot, trainer=trainer.id))
    game.invalidate_flow_field()


def wander_npcs(game: Game, rng: Optional[random.Random] = None, config: NpcConfig = NPC_CONFIG) -> None:
    """Each NPC may take one random step onto free floor (once per player turn in town)."""
    r = rng or random
    for npc in game.town.npcs:
        if npc.trainer:
            continue
        if r.random() >= config.wander_chance:
            continue
        dx, dy = r.choice(_DIRECTIONS)
        if _free_for_npc(game, npc.x + dx, npc.y + dy):
            npc.x, npc.y = npc.x + dx, npc.y + dy


def _rumour_values(game: Game, rng: random.Random | Any) -> dict[str, Optional[dict[str, Any]]]:
    """Placeholder values per topic; ``None`` when the topic has nothing to say right now."""
    alive = quests.huntable_uniques(game.slain_uniques, set())
    unique = rng.choice(alive) if alive else None
    traps = list(TRAP_CONFIG.types.values())
    trap = rng.choice(traps) if traps else None
    shops = [k.name for k in SHOP_CONFIG.kinds.values() if not k.is_temple]
    return {
        'unique': {'unique': unique.name, 'depth': quests.unique_depth(unique.challenge_rating)} if unique else None,
        'trap': {'trap': trap.name, 'depth': trap.min_depth} if trap else None,
        'shop': {'shop': rng.choice(shops)} if shops else None,
        'feature': {},
        'general': {},
    }


def make_rumour(game: Game, topics: tuple[str, ...], rng: Optional[random.Random] = None,
                config: NpcConfig = NPC_CONFIG) -> str:
    """A rumour on one of ``topics`` with its placeholders filled from the game's data."""
    r = rng or random
    values = _rumour_values(game, r)
    usable = [t for t in topics if values.get(t) is not None and config.rumours.get(t)]
    if not usable:
        usable = [t for t in ('general', 'feature') if config.rumours.get(t)]
    if not usable:
        return "Nice weather today."
    topic = r.choice(usable)
    return r.choice(config.rumours[topic]).format(**(values[topic] or {}))


def bump_npc(game: Game, npc: Npc, rng: Optional[random.Random] = None) -> None:
    """Walking into an NPC: talk (no turn), or swap places if it was just talked to. A trainer opens
    the lessons."""
    if npc.trainer in training.TRAINERS:
        game.messages.append(f"{npc.name} looks you over. \"Gold first, then sweat.\"")
        game.town_menu = TownMenu('trainer', trainer=npc.trainer)
        return
    if game.town.talked == (npc.x, npc.y, game.turn_count):
        game.town.talked = None
        px, py = game.player.x, game.player.y
        game.player.x, game.player.y = npc.x, npc.y
        npc.x, npc.y = px, py
        game.messages.append(f"You trade places with {npc.name}.")
        game.invalidate_flow_field()
        game.process_turn()
        return
    game.town.talked = (npc.x, npc.y, game.turn_count)
    # The contact from the player's background has a gift instead of a rumour, once.
    game.messages.extend(backgrounds.meet_contact(game.player, npc.name)
                         or [f"{npc.name} says: \"{make_rumour(game, npc.topics, rng)}\""])


# ----------------------------------------------------------------------
# Town setup
# ----------------------------------------------------------------------

def setup_town(game: Game, spawns: dict[str, tuple[int, int]], rng: Optional[random.Random] = None) -> None:
    """On every arrival in town: stamp the board and bank, scatter the NPCs, place the trainers, post
    new notices."""
    for tag, tile in (('quest_board', BOARD_TILE), ('bank', BANK_TILE)):
        if tag in spawns:
            x, y = spawns[tag]
            game.map[y][x] = tile
    game.town.talked = None
    place_npcs(game, rng)
    place_trainers(game)
    quests.refresh_offers(game, rng)


def add_town_life(game: Game) -> None:
    """Board, bank and NPCs for a town map saved before town life existed."""
    _, _, spawns, _ = StaticMapLoader().load(TOWN_MAP_PATH)
    setup_town(game, spawns)


# ----------------------------------------------------------------------
# Board and bank menus
# ----------------------------------------------------------------------

def open_board(game: Game) -> None:
    game.messages.extend(quests.claim_completed(game))
    game.town_menu = TownMenu('board')


def open_bank(game: Game) -> None:
    game.town_menu = TownMenu('bank')
    game.messages.append("The banker nods. Your goods are safe here while you are below.")


def deposit_gold(game: Game) -> str:
    amount = game.player.money
    if amount <= 0:
        return "You have no gold to deposit."
    game.player.money = 0
    game.town.bank_gold += amount
    return f"You deposit {amount} gold."


def withdraw_gold(game: Game) -> str:
    amount = game.town.bank_gold
    if amount <= 0:
        return "You have no gold in the bank."
    game.town.bank_gold = 0
    game.player.money += amount
    return f"You withdraw {amount} gold."


def deposit_item(game: Game, item: Item) -> str:
    """Move a whole stack from the pack into the bank."""
    count = game.player.inventory.get(item, 0)
    if count <= 0:
        return "You don't have that."
    del game.player.inventory[item]
    game.town.bank_items[item] += count
    return f"You deposit {game.item_name(item)}" + (f" x{count}." if count > 1 else ".")


def withdraw_item(game: Game, item: Item) -> str:
    """Move a whole stack from the bank into the pack."""
    count = game.town.bank_items.get(item, 0)
    if count <= 0:
        return "That is not in the bank."
    del game.town.bank_items[item]
    game.player.add_item(item, count)
    return f"You take out {game.item_name(item)}" + (f" x{count}." if count > 1 else ".")


def _bank_list(game: Game, menu: TownMenu) -> list[tuple[Item, int]]:
    return game.player.get_inventory_items() if menu.depositing else list(game.town.bank_items.items())


def handle_town_menu_key(game: Game, key: int) -> None:
    menu = game.town_menu
    if menu is None:
        return
    if key == _ESCAPE:
        game.town_menu = None
        return
    if menu.kind == 'board':
        if ord('a') <= key <= ord('z'):
            game.messages.append(quests.accept(game, key - ord('a')))
        elif ord('A') <= key <= ord('Z'):
            game.messages.append(quests.abandon(game, key - ord('A')))
        return
    if menu.kind == 'trainer':
        skills = training.TRAINERS[menu.trainer].skills
        if 0 <= key - ord('a') < len(skills):
            game.messages.append(training.train(game.player, skills[key - ord('a')]))
        return
    if key == _TAB:
        menu.depositing = not menu.depositing
        menu.page = 0
        return
    if key == ord('$'):
        game.messages.append(deposit_gold(game) if menu.depositing else withdraw_gold(game))
        return
    entries = _bank_list(game, menu)
    page_size = game.shop_page_size
    last_page = max(0, (len(entries) - 1) // page_size)
    if key in _PAGE_DOWN:
        menu.page = min(menu.page + 1, last_page)
        return
    if key in _PAGE_UP:
        menu.page = max(0, menu.page - 1)
        return
    if not ord('a') <= key < ord('a') + page_size:
        return
    index = key - ord('a') + menu.page * page_size
    if not 0 <= index < len(entries):
        return
    item = entries[index][0]
    game.messages.append(deposit_item(game, item) if menu.depositing else withdraw_item(game, item))
    remaining = len(_bank_list(game, menu))
    menu.page = min(menu.page, max(0, (remaining - 1) // page_size))


def town_menu_lines(game: Game) -> tuple[str, list[str], str]:
    """Header, body lines and key help for the open board or bank screen."""
    menu = game.town_menu
    if menu is None:
        return "", [], ""
    if menu.kind == 'board':
        log = game.town.quests
        header = f"{game.location_name} notice board  (quests completed: {log.completed})"
        lines = [f"Your quests ({len(log.active)}/{quests.QUEST_CONFIG.max_active}):"]
        for i, quest in enumerate(log.active):
            lines.append(f"  {chr(ord('A') + i)}) {quest.title()}")
            lines.append(f"     {quests.quest_status(game, quest)}; reward {quest.reward_text()}")
        if not log.active:
            lines.append("  none")
        lines += ["", "Notices:"]
        for i, quest in enumerate(log.offers):
            lines.append(f"  {chr(ord('a') + i)}) {quest.title()}")
            lines.append(f"     reward {quest.reward_text()}")
        if not log.offers:
            lines.append("  The board is bare; come back after your next trip below.")
        return header, lines, "a-z: take a notice   A-Z: give up a quest   Esc: leave"
    if menu.kind == 'trainer':
        trainer, player = training.TRAINERS[menu.trainer], game.player
        header = f"{trainer.name}   Carried: {player.money} gold"
        lines = []
        for i, skill in enumerate(trainer.skills):
            points, price = training.lesson_points(player, skill), training.lesson_price(player, skill)
            offer = f"+{points} for {price} gold" if points else "nothing left to teach"
            lines.append(f"{chr(ord('a') + i)}) {skill} {skill_system.value(player, skill)}: {offer}")
            lines += [f"     {line}" for line in wrap(skill_system.SKILL_CONFIG.skills[skill].description, 74)]
        lines += ["", f"Trainers teach up to {skill_system.SETTINGS.training.max_value}. "
                      "Practice and skill books go further."]
        return header, lines, "a-z: pay for a lesson   Esc: leave"
    mode = "Deposit" if menu.depositing else "Withdraw"
    header = f"Valley Bank - {mode}   Carried: {game.player.money} gold   Banked: {game.town.bank_gold} gold"
    start = menu.page * game.shop_page_size
    lines: list[str] = []
    for i, (item, count) in enumerate(_bank_list(game, menu)[start:start + game.shop_page_size]):
        name = game.item_name(item)
        lines.append(f"{chr(ord('a') + i)}) {name}" + (f" x{count}" if count > 1 else ""))
    if not lines:
        lines.append("Your pack is empty." if menu.depositing else "Nothing is stored here yet.")
    other = "withdraw" if menu.depositing else "deposit"
    verb = "deposit" if menu.depositing else "withdraw"
    return header, lines, f"a-z: {verb}   $: {verb} all gold   Tab: {other}   +/-: page   Esc: leave"

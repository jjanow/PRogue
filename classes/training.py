"""Skill trainers in towns and skill books: what they teach, whom, and what a lesson costs.

``data/trainers.json`` lists the trainers (``TRAINERS``; data packs may add or replace some by ID).
``deal`` spreads them over the run's towns once (``TownState.trainers``, saved): every trainer is in
some town, no two of the same in one, at least ``per_town`` each. A trainer stands in the street as an
``Npc`` with a ``trainer`` ID (``classes/town.py`` places it and shows its menu) and gives lessons of
``lesson`` points up to ``max_value`` for gold. A point costs ``point_base + point_growth * rank ** 2``,
``rank`` counting from 1, times the learner's aptitude and the shops' Charisma, Appearance and Bartering factors.

A skill book (a consumable with the effect ``teach_skill``, ``item_loader.skill_books``) raises its skill
by its ``value`` once per character, and only from ``from`` to ``up_to``; otherwise it is refused and
kept. Books are not in the random item pools: ``place_book`` and ``stock_books`` roll for them on
streams of their own (``game.json`` ``skill_books``), so levels and shops stay as their seed made them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Sequence

from classes import rng as random
from classes import perks, skill_system
from classes.item_loader import all_consumables, consumable_min_depths, skill_books
from classes.shop import BOOKSHOP_ID, add_to_stock, buy_price, clone_item, purse

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game
    from classes.item import Item

TRAINERS_PATH = Path(__file__).parent.parent / 'data' / 'trainers.json'
_KEYS = frozenset({'id', 'name', 'char', 'skills'})


@dataclass(frozen=True)
class Trainer:
    id: str
    name: str
    char: str
    skills: tuple[str, ...]


def parse_trainer(data: dict[str, Any]) -> Trainer:
    """One trainer from its JSON record; ``ValueError`` for an unknown key or skill."""
    skills = tuple(str(s) for s in data['skills'])
    trainer = Trainer(str(data['id']), str(data['name']), str(data.get('char', 'M')), skills)
    problems = [f"unknown keys {sorted(set(data) - _KEYS)}"] if set(data) - _KEYS else []
    unknown = [s for s in skills if s not in skill_system.SKILL_CONFIG.skills]
    if unknown:
        problems.append(f"unknown skills {unknown}")
    if not isinstance(data['skills'], list) or not skills or len(set(skills)) != len(skills):
        problems.append("skills must be a list of different skills")
    if len(trainer.char) != 1:
        problems.append("char must be one letter")
    if problems:
        raise ValueError(f"Trainer {trainer.id!r}: {'; '.join(problems)}")
    return trainer


def trainers_from_records(raw: Sequence[dict[str, Any]]) -> dict[str, Trainer]:
    return {str(entry['id']): parse_trainer(entry) for entry in raw}


def _load_trainers() -> dict[str, Trainer]:
    with open(TRAINERS_PATH, encoding='utf-8') as f:
        return trainers_from_records(json.load(f))


TRAINERS: dict[str, Trainer] = _load_trainers()


def install_trainers(trainers: dict[str, Trainer]) -> None:
    """Replace the trainers in use, in place (data packs)."""
    TRAINERS.clear()
    TRAINERS.update(trainers)


# ----------------------------------------------------------------------
# Which town has which trainers
# ----------------------------------------------------------------------

def stream(game: Game, name: str) -> random.Random:
    """A generator of its own for ``name`` in this run; nothing it draws moves the run RNG. A run
    without a known seed (saved before 2.14) uses the seed of its item appearances."""
    return random.Random(f"{game.seed if game.seed is not None else game.identification.seed}:{name}")


def deal(game: Game) -> dict[str, list[str]]:
    """The trainers of every town, dealt out where they are missing: a trainer who is nowhere goes to
    the town with the fewest, then towns with under ``per_town`` get more. A complete deal stays as it is."""
    towns = sorted(site.id for site in game.world.locations.values() if site.kind == 'town')
    dealt = {town: [t for t in game.town.trainers.get(town, ()) if t in TRAINERS] for town in towns}
    rng = stream(game, 'trainers')
    order = sorted(TRAINERS)
    rng.shuffle(order)
    rng.shuffle(towns)

    def places(trainer: str) -> int:
        return sum(trainer in there for there in dealt.values())

    for trainer in order:
        if not places(trainer):
            min((dealt[town] for town in towns), key=len).append(trainer)
    for town in towns:
        while len(dealt[town]) < min(skill_system.SETTINGS.training.per_town, len(order)):
            dealt[town].append(min((t for t in order if t not in dealt[town]), key=places))
    game.town.trainers = dealt
    return dealt


# ----------------------------------------------------------------------
# Lessons
# ----------------------------------------------------------------------

def lesson_points(entity: Entity, name: str) -> int:
    """Points the next lesson in ``name`` gives: 0 when a trainer has nothing more to teach."""
    rules = skill_system.SETTINGS.training
    return max(0, min(rules.lesson, rules.max_value - skill_system.value(entity, name)))


def lesson_price(entity: Entity, name: str) -> int:
    """Gold for the next lesson: every point at the price of the rank it belongs to."""
    rules = skill_system.SETTINGS.training
    start = skill_system.value(entity, name)
    worth = sum(rules.point_base + rules.point_growth * (point // skill_system.RANK_POINTS + 1) ** 2
                for point in range(start, start + lesson_points(entity, name)))
    return buy_price(worth * skill_system.cost_multiplier(entity, name), entity.get_stat('charisma'),
                     appearance=entity.get_stat('appearance'), bargain=perks.bargain(entity))


def train(entity: Entity, name: str) -> str:
    """Pay for one lesson; returns the message to show. Nothing changes on a refusal."""
    if name not in skill_system.SKILL_CONFIG.skills:
        return "There is no such skill."
    points = lesson_points(entity, name)
    if points <= 0:
        return f"Your {name} is past what a trainer can teach. Practice and books may take you further."
    price = lesson_price(entity, name)
    if purse(entity) < price:
        return f"You can't afford a lesson in {name} ({price} gold; you have {purse(entity)})."
    entity.money -= price
    skill_system.raise_value(entity, name, points)
    return f"You pay {price} gold. Your {name} skill rises to {skill_system.value(entity, name)}!"


# ----------------------------------------------------------------------
# Skill books
# ----------------------------------------------------------------------

def book_refusal(entity: Entity, item: Item) -> Optional[str]:
    """Why ``entity`` can't learn from the skill book ``item`` now, or None when it can."""
    book = skill_books.get(item.name)
    if book is None:
        return f"The {item.name} makes no sense to you."
    if item.name in entity.skills.books_read:
        return f"You have learned all the {item.name} can teach you."
    points = skill_system.value(entity, book.skill)
    if points < book.lowest:
        return (f"The {item.name} is beyond you: it needs {book.lowest} in {book.skill}, "
                f"and you have {points}.")
    if points > book.highest:
        return f"The {item.name} holds nothing new for you: you know more of {book.skill} than its author."
    return None


def read_book(entity: Entity, item: Item) -> str:
    """Learn from a skill book that ``book_refusal`` allows, once per character."""
    book = skill_books[item.name]
    entity.skills.books_read.add(item.name)
    skill_system.raise_value(entity, book.skill, book.points)
    return f"Your {book.skill} skill rises to {skill_system.value(entity, book.skill)}!"


def _roll_book(rng: random.Random, chance: float, depth: int) -> Optional[Item]:
    if rng.random() >= chance:
        return None
    names = sorted(name for name in skill_books if consumable_min_depths.get(name, 1) <= depth)
    if not names:
        return None
    name = rng.choice(names)
    return clone_item(next(item for item in all_consumables if item.name == name))


def place_book(game: Game) -> None:
    """Maybe leave a skill book on a floor tile of the new dungeon level, away from other things."""
    rng = stream(game, f'skill-books:{game.dungeon_id}:{game.dungeon_level}')
    book = _roll_book(rng, game.game_config.skill_books.level_chance, game.dungeon_level)
    if book is None:
        return
    taken = {(thing.x, thing.y) for thing in (*game.items, *game.traps, game.player)}
    taken |= {(game.stairs_x, game.stairs_y), (game.stairs_up_x, game.stairs_up_y)}
    spots = [(x, y) for rx, ry, rw, rh in game.rooms for y in range(ry, ry + rh) for x in range(rx, rx + rw)
             if game.map[y][x] == '.' and (x, y) not in taken]
    if spots:
        book.x, book.y = rng.choice(spots)
        game.items.append(book)


def stock_books(game: Game) -> None:
    """The Bookseller here may have a skill book: the same one until the player has been deeper."""
    depth = max(1, game.max_depth)
    rng = stream(game, f'skill-books:{game.town_id}:{depth}')
    book = _roll_book(rng, game.game_config.skill_books.shop_chance, depth)
    shop = next((s for s in game.shops.values() if s.kind_id == BOOKSHOP_ID), None)
    if book is not None and shop is not None and book.name not in game.player.skills.books_read:
        add_to_stock(shop.stock, book)

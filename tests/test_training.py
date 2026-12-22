"""Trainers and skill books (classes/training.py): the deal, lessons, prices, placement, saves and the borg."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from classes import data_packs, rng, skill_system, training
from classes.borg import Borg
from classes.entity import Entity
from classes.game import Game
from classes.item import Item
from classes.item_info import describe_item
from classes.item_loader import all_consumables, consumables_for_depth, skill_books
from classes.save_manager import SaveManager
from classes.shop import BOOKSHOP_ID, clone_item, sell
from classes.targeting import describe_tile
from classes.town import Npc, place_npcs, place_trainers, town_menu_lines, wander_npcs

BOOK = 'Treatise on Swords'


def _game(seed: int = 5) -> Game:
    stdscr = MagicMock()
    stdscr.getmaxyx.return_value = (30, 100)
    return Game(30, 100, stdscr, seed=seed, start_in_town=True)


def _learner(value: int = 0, money: int = 0, skill: str = 'Swords') -> Entity:
    player = Entity(0, 0, '@', 'Hero', 1, 0, 0)
    player.skills.learns = True
    player.skills.values[skill] = value
    player.charisma = player.appearance = 10
    player.money = money
    return player


def _book(name: str = BOOK) -> Item:
    return clone_item(next(i for i in all_consumables if i.name == name))


def _trainers(game: Game) -> list[Npc]:
    return [npc for npc in game.town.npcs if npc.trainer]


def _no_deal(_game: Game) -> dict[str, list[str]]:
    return {}


# --- which town teaches what --------------------------------------------------

def test_base_trainers_and_books_cover_every_skill() -> None:
    names = set(skill_system.skill_names())
    assert {s for t in training.TRAINERS.values() for s in t.skills} == names
    assert {book.skill for book in skill_books.values()} == names


@pytest.mark.parametrize('towns', [1, 4, 6, 12])
def test_every_trainer_is_dealt_to_some_town(towns: int) -> None:
    game = _game()
    sites = {f't{i}': MagicMock(id=f't{i}', kind='town') for i in range(towns)}
    game.world = MagicMock(locations=sites)
    game.town.trainers = {}
    dealt = training.deal(game)
    assert {t for there in dealt.values() for t in there} == set(training.TRAINERS)
    assert all(len(set(there)) == len(there) >= 2 for there in dealt.values())
    game.seed = 99  # a complete deal is never dealt again
    assert training.deal(game) == dealt


def test_deal_keeps_what_was_dealt_when_the_trainers_change(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _game()
    before = {town: list(there) for town, there in game.town.trainers.items()}
    changed = {k: v for k, v in training.TRAINERS.items() if k != 'healer'}
    changed['oracle'] = training.Trainer('oracle', 'The oracle', 'M', ('Perception',))
    monkeypatch.setattr(training, 'TRAINERS', changed)
    after = training.deal(game)
    assert any('oracle' in there for there in after.values())
    for town, there in before.items():
        assert set(there) - {'healer'} <= set(after[town])


# --- trainers in the street ----------------------------------------------------

def test_trainers_leave_the_run_rng_and_townsfolk_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _game()
    spots = {(npc.trainer, npc.x, npc.y) for npc in _trainers(game)}
    folk = [(n.name, n.x, n.y) for n in game.town.npcs if not n.trainer]
    state = rng.getstate()
    game.return_to_town()  # the townsfolk scatter again; trainers stay put
    assert {(npc.trainer, npc.x, npc.y) for npc in _trainers(game)} == spots
    after = rng.getstate()
    rng.setstate(state)
    monkeypatch.setattr(training, 'deal', _no_deal)
    game.return_to_town()
    assert rng.getstate() == after
    other = _game()
    assert [(n.name, n.x, n.y) for n in other.town.npcs] == folk


def test_trainers_stand_still_and_are_walked_around() -> None:
    game = _game()
    spots = [(npc.x, npc.y) for npc in _trainers(game)]
    assert spots
    for _ in range(30):
        wander_npcs(game)
    assert [(npc.x, npc.y) for npc in _trainers(game)] == spots
    assert not set(spots) & set(game.get_flow_field()[0])
    for spot in spots:
        assert game.find_path(game.player, spot) is not None
        for _, point in game.town_travel_destinations():
            path = game.find_path(game.player, point)
            assert path is not None
            assert spot not in path or spot == point


@pytest.mark.parametrize('seed', range(1, 5))
def test_every_town_has_its_trainers_and_nothing_is_cut_off(seed: int) -> None:
    game = _game(seed)
    for town in game.town.trainers:
        game.return_to_town(town)
        assert [npc.trainer for npc in _trainers(game)] == game.town.trainers[town]
        for name, point in game.town_travel_destinations():
            assert game.find_path(game.player, point) is not None, (town, name)


def test_a_townsperson_on_a_trainers_tile_steps_aside() -> None:
    game = _game()
    trainer = _trainers(game)[0]
    place_npcs(game)
    game.town.npcs[0].x, game.town.npcs[0].y = trainer.x, trainer.y
    place_trainers(game)
    assert (trainer.trainer, trainer.x, trainer.y) in {(n.trainer, n.x, n.y) for n in _trainers(game)}
    assert len({(n.x, n.y) for n in game.town.npcs}) == len(game.town.npcs)


def test_walking_into_a_trainer_opens_lessons() -> None:
    game = _game()
    npc = _trainers(game)[0]
    game.player.x, game.player.y = npc.x - 1, npc.y
    game.visible[npc.y][npc.x] = game.explored[npc.y][npc.x] = True
    assert any('Walk into them to train' in line for line in describe_tile(game, npc.x, npc.y))
    turn = game.turn_count
    game.player_move_or_attack(1, 0)
    assert game.town_menu is not None and game.town_menu.kind == 'trainer'
    skill = training.TRAINERS[npc.trainer].skills[0]
    game.player.money, before = 10_000, skill_system.value(game.player, skill)
    game.handle_input(ord('a'))
    assert skill_system.value(game.player, skill) == before + 20
    header, lines, _ = town_menu_lines(game)
    assert npc.name in header and any(line.startswith(f'a) {skill} {before + 20}: +20 for') for line in lines)
    game.handle_input(ord('z'))  # no such lesson
    game.handle_input(27)
    assert game.town_menu is None and game.turn_count == turn


# --- lessons ---------------------------------------------------------------------

def test_lesson_price_follows_rank_talent_and_bargaining() -> None:
    assert training.lesson_price(_learner(0), 'Swords') == 85          # 20 * (2.5 + 1.75)
    assert training.lesson_price(_learner(300), 'Swords') == 610       # 20 * (2.5 + 1.75 * 16)
    assert training.lesson_price(_learner(90), 'Swords') == 138        # ten points in each rank
    assert training.lesson_price(_learner(390), 'Swords') == 305       # only the ten that are left
    gifted = _learner(0)
    gifted.skills.aptitudes['Swords'] = 0.6
    assert training.lesson_price(gifted, 'Swords') == 51
    haggler = _learner(0)
    haggler.skills.values['Bartering'] = 500
    assert training.lesson_price(haggler, 'Swords') < 85


@pytest.mark.parametrize('value, money, gained, spent', [
    (0, 85, 20, 85), (0, 84, 0, 0), (390, 5000, 10, 305), (400, 5000, 0, 0), (650, 5000, 0, 0)])
def test_train(value: int, money: int, gained: int, spent: int) -> None:
    player = _learner(value, money)
    player.skills.progress['Swords'] = 0.1
    training.train(player, 'Swords')
    assert (skill_system.value(player, 'Swords') - value, money - player.money) == (gained, spent)
    assert player.skills.progress['Swords'] == 0.1


# --- skill books -------------------------------------------------------------------

@pytest.mark.parametrize('value, teaches', [(199, False), (200, True), (800, True), (801, False)])
def test_a_book_is_kept_outside_its_range(value: int, teaches: bool) -> None:
    game = _game()
    game.player.skills.values['Swords'] = value
    book = _book()
    game.player.add_item(book)
    game.use_item(book)
    assert skill_system.value(game.player, 'Swords') == value + 50 * teaches
    assert (book in game.player.inventory) is not teaches


def test_each_kind_of_book_teaches_once() -> None:
    game = _game()
    game.player.skills.values['Swords'] = 300
    game.player.add_item(_book(), 2)
    for _ in range(2):
        game.use_item(_book())
    assert skill_system.value(game.player, 'Swords') == 350
    assert game.player.inventory[_book()] == 1
    assert any('learned all' in line for line in describe_item(game.player, _book()))
    shop = next(s for s in game.shops.values() if s.kind_id == BOOKSHOP_ID)
    money = game.player.money
    sell(shop, _book(), game.player)
    assert game.player.money > money


def test_books_come_from_their_own_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not any(i.name in skill_books for i in consumables_for_depth(20))

    def level(depth: int) -> tuple[list[Any], list[str], object]:
        game = _game()
        game.enter_dungeon()
        game._travel_to(depth, 'down')  # pyright: ignore[reportPrivateUsage]
        books = [i.name for i in game.items if i.name in skill_books]
        return [(i.name, i.x, i.y) for i in game.items if i.name not in skill_books], books, rng.getstate()

    depths = range(4, 12)
    found = {d: level(d) for d in depths}
    assert any(books for _, books, _ in found.values())
    monkeypatch.setattr(training, 'place_book', _no_deal)
    for depth in depths:
        plain, books, state = level(depth)
        assert (plain, state) == (found[depth][0], found[depth][2]) and not books


def test_the_bookseller_keeps_a_book_until_the_player_goes_deeper() -> None:
    game = _game()

    def stocked(depth: int) -> list[str]:
        game.max_depth = depth
        game.return_to_town()
        shop = next(s for s in game.shops.values() if s.kind_id == BOOKSHOP_ID)
        return [entry.item.name for entry in shop.stock if entry.item.name in skill_books]

    by_depth = {depth: stocked(depth) for depth in range(1, 15)}
    assert not any(by_depth[d] for d in (1, 2, 3))
    depth, names = next((d, names) for d, names in by_depth.items() if names)
    assert stocked(depth) == names
    game.player.skills.books_read.update(names)
    assert stocked(depth) == []


# --- saves, packs, the borg -----------------------------------------------------------

def _resave(manager: SaveManager, game: Game, version: str | None) -> Game:
    assert manager.save_game(game, 1)
    if version is not None:
        path = manager.slot_path(1)
        data = json.loads(path.read_text(encoding='utf-8'))
        data['version'] = version
        data['player']['skills'].pop('books_read')
        data['town'].pop('trainers')
        data['town']['npcs'] = [n for n in data['town']['npcs'] if not n.pop('trainer')]
        path.write_text(json.dumps(data), encoding='utf-8')
    loaded = _game(1)
    assert manager.load_game(loaded, 1)
    return loaded


@pytest.mark.parametrize('version', [None, '2.28'])
def test_trainers_and_books_read_in_saves(version: str | None) -> None:
    game = _game()
    game.player.skills.books_read.add(BOOK)
    state = rng.getstate()
    loaded = _resave(SaveManager(), game, version)
    assert loaded.town.trainers == game.town.trainers
    assert [n.to_dict() for n in _trainers(loaded)] == [n.to_dict() for n in _trainers(game)]
    assert loaded.player.skills.books_read == (set() if version else {BOOK})
    assert rng.getstate() == state


def _pack(root: Path, files: dict[str, Any]) -> data_packs.Content:
    folder = root / 'school'
    for name, records in {'pack.json': {'format': 1, 'id': 'school', 'version': '1.0.0', 'name': 'School'},
                          **files}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(json.dumps(records), encoding='utf-8')
    return data_packs.build_content([data_packs.read_manifest(folder)])


def test_packs_add_and_replace_trainers_and_books(tmp_path: Path) -> None:
    record = {'name': 'Primer on Swords', 'effect': 'teach_skill', 'skill': 'Swords', 'value': 20, 'up_to': 150,
              'material_type': 'book'}
    content = _pack(tmp_path, {
        'trainers.json': [{'id': 'oracle', 'name': 'The oracle', 'skills': ['Perception']},
                          {'id': 'healer', 'name': 'Doctor Vane', 'skills': ['First Aid']}],
        'items/consumables.json': [record]})
    try:
        data_packs.apply_content(content)
        assert training.TRAINERS['oracle'].skills == ('Perception',)
        assert training.TRAINERS['healer'].name == 'Doctor Vane'
        assert skill_books['Primer on Swords'].highest == 150
    finally:
        data_packs.activate_base()
    assert 'oracle' not in training.TRAINERS


@pytest.mark.parametrize('files', [
    {'trainers.json': [{'id': 'x', 'name': 'X', 'skills': ['Juggling']}]},
    {'trainers.json': [{'id': 'x', 'name': 'X', 'skills': 'Swords'}]},
    {'items/consumables.json': [{'name': 'B', 'effect': 'teach_skill', 'skill': 'Juggling', 'value': 5, 'up_to': 9}]},
    {'items/consumables.json': [{'name': 'B', 'effect': 'teach_skill', 'skill': 'Swords', 'value': 5, 'from': 9,
                                 'up_to': 8}]},
])
def test_a_pack_with_a_bad_trainer_or_book_is_left_out(tmp_path: Path, files: dict[str, Any]) -> None:
    content = _pack(tmp_path, files)
    assert not content.packs


def test_the_borg_trains_with_half_its_purse_and_leaves() -> None:
    game = _game()
    skill = next(s for t in game.town.trainers[game.town_id] for s in training.TRAINERS[t].skills
                 if s not in ('Bartering', 'Perception', 'Survival', 'Item Lore', 'Tracking', 'Meditation'))
    game.player.skills.values = {skill: 100}
    game.player.money = 3000
    borg = Borg(game)
    for _ in range(400):
        if not borg.train_if_useful():
            break
    assert skill_system.value(game.player, skill) > 100
    assert training.lesson_price(game.player, skill) * 2 > game.player.money > 0
    assert game.town_menu is None
    assert borg.leave_town() is None


def test_the_borg_gets_past_a_townsperson_on_its_way_out() -> None:
    game = _game()
    borg = Borg(game)
    assert game.town_gate is not None
    path = game.find_path(game.player, game.town_gate)
    assert path is not None and len(path) > 2
    folk = next(npc for npc in game.town.npcs if not npc.trainer)
    folk.x, folk.y = path[1]
    assert borg.leave_town() is None  # talks, which takes no turn
    assert (game.player.x, game.player.y) == path[0]
    assert borg.leave_town() is None
    assert (game.player.x, game.player.y) != path[0]

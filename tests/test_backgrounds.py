"""Backgrounds, traits and the contact in town."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import pRoguelike
from classes import backgrounds as bg, bonuses, effects, rng, skill_system as sk, town
from classes.class_loader import all_classes, apply_class, kit_item_exists
from classes.entity import Entity
from classes.game import Game
from classes.save_manager import SaveManager
from classes.systems.status_system import StatusSystem


def _player(*traits: str) -> Entity:
    player = Entity(5, 5, '@', 'Hero', 100, 0, 0)
    player.skills.learns = True
    bg.apply_traits(player, traits)
    return player


def test_shipped_records_name_real_items_and_townsfolk() -> None:
    folk = {npc.name for npc in town.NPC_CONFIG.npcs}
    for background in bg.BACKGROUNDS.values():
        assert background.skills and background.items and background.contact is not None
        assert background.contact.npc in folk
        for entry in (*background.items, *background.contact.items):
            assert kit_item_exists(entry.name), entry
    for trait in bg.TRAITS.values():
        assert all(bonuses.describe_all(trait.modifiers)), f"{trait.name} needs a benefit and a drawback"


@pytest.mark.parametrize("record, message", [
    ({'id': 'x', 'name': 'X', 'modifiers': {'luck': 1}}, "unknown modifier 'luck'"),
    ({'id': 'x', 'name': 'X', 'modifiers': {'defense': 0}}, "other than 0"),
    ({'id': 'x', 'name': 'X', 'modifiers': {'dark_sight': 0.5}}, "whole number"),
    ({'id': 'x', 'name': 'X', 'modifiers': {'food': -1}}, "above -1"),
    ({'id': 'x', 'name': 'X', 'modifiers': {}}, "missing"),
    ({'id': 'x', 'name': 'X', 'modifiers': {'defense': 1}, 'cost': 1}, "unknown keys"),
])
def test_bad_traits_are_refused(record: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        bg.parse_trait(record)


@pytest.mark.parametrize("change, message", [
    ({'skills': {'Juggling': 50}}, "unknown skill"),
    ({'skills': {'Stealth': 0}}, "out of range"),
    ({'gold': 5}, "unknown keys"),
    ({'items': [{'name': 'Wine', 'count': 0}]}, "at least 1"),
    ({'contact': {'npc': 'Widow Marsh', 'greeting': 'Hello.'}}, "gives nothing"),
])
def test_bad_backgrounds_are_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        bg.parse_background({'id': 'x', 'name': 'X', **change})


def test_background_adds_to_the_class(minimal_game: Game) -> None:
    player = minimal_game.player
    apply_class(player, next(c for c in all_classes if c.name == 'Warrior'))
    shields = sk.value(player, 'Shields')
    bg.apply_background(player, 'deserter')
    assert sk.value(player, 'Shields') == shields + 100 and sk.value(player, 'Polearms') == 100
    assert any(item.name.endswith('Short Spear') for item in player.inventory)


def test_traits_are_known_different_and_at_most_two() -> None:
    player = _player('haunted', 'nonsense', 'haunted', 'bad_luck', 'night_eyes')
    assert player.char_info.traits == ['haunted', 'bad_luck']


def test_no_trait_changes_nothing() -> None:
    player = _player()
    assert not any(bonuses.extra_sources(player, key) for key in (*bonuses.MODIFIERS, 'resist_poison'))


def test_iron_stomach_halves_poison_and_food() -> None:
    lost: list[float] = []
    eaten: list[int] = []
    for player in (_player(), _player('iron_stomach')):
        player.hunger = 200
        player.satiate(100)
        eaten.append(200 - player.hunger)
        effects.apply(player, effects.POISON, 3, 1)
        StatusSystem().update(player, [])
        lost.append(100 - player.health)
    assert lost == [1, 0.5] and eaten == [100, 70]


def test_shares_never_go_below_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def curse(entity: Entity, key: str) -> list[bonuses.Source]:
        return [('Curse', -3)] if key in ('food', 'kill_xp', 'practice') else []

    monkeypatch.setattr(bonuses, 'PROVIDERS', [curse])
    player = _player()
    player.hunger = 200
    player.satiate(100)
    assert player.hunger == 200 and player.gain_xp(100, source_level=1) == 0
    assert sk.practice(player, 'Swords', 'weapon_hit') == []


def test_glass_jaw_and_night_eyes_take_more_damage() -> None:
    assert _player('glass_jaw').resisted('physical', 10) == 12
    assert _player('night_eyes').resisted('fire', 8) == 10


def test_haunted_senses_without_training_tracking(minimal_game: Game) -> None:
    game = minimal_game
    rat = Entity(game.player.x + 3, game.player.y, 'r', 'rat', 5, 0, 0)
    game.enemies = [rat]
    assert game.tracked_enemies() == []
    bg.apply_traits(game.player, ['haunted'])
    assert game.tracked_enemies() == [rat]
    assert sk.tracking_radius(game.player) == 0


# ----------------------------------------------------------------------
# The contact
# ----------------------------------------------------------------------

def test_contact_gives_once(minimal_game: Game) -> None:
    game = minimal_game
    game.in_town = True
    bg.apply_background(game.player, 'deserter')
    hale = town.Npc('Captain Hale of the watch', 'p', 6, 5)
    wren = town.Npc('Little Wren', 't', 4, 5)
    gold = game.player.money
    town.bump_npc(game, wren)
    assert game.player.money == gold
    town.bump_npc(game, hale)
    assert game.player.money == gold + 80 and bg.waiting_contact(game.player) is None
    assert any('80 gold' in message for message in game.messages)
    game.turn_count += 1
    town.bump_npc(game, hale)
    assert game.player.money == gold + 80


# ----------------------------------------------------------------------
# Saves
# ----------------------------------------------------------------------

def test_saves_keep_background_traits_and_the_met_contact(minimal_game: Game, mock_stdscr: MagicMock) -> None:
    import json
    player = minimal_game.player
    bg.apply_background(player, 'miner')
    bg.apply_traits(player, ['quick_study', 'glass_jaw'])
    player.char_info.contact_met = True
    manager = SaveManager()
    minimal_game.save_manager = manager
    manager.save_game(minimal_game, 1)
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    manager.load_game(loaded, 1)
    info = loaded.player.char_info
    assert (info.background, info.traits, info.contact_met) == ('miner', ['quick_study', 'glass_jaw'], True)

    path = Path(manager.slot_path(1))
    data = json.loads(path.read_text(encoding='utf-8'))
    data['version'] = '2.29'
    for key in ('background', 'traits', 'contact_met'):
        del data['player'][key]
    path.write_text(json.dumps(data), encoding='utf-8')
    manager.load_game(loaded, 1)
    info = loaded.player.char_info
    assert (info.background, info.traits, info.contact_met) == ('', [], False)


# ----------------------------------------------------------------------
# Character creation
# ----------------------------------------------------------------------

def test_quick_start_background_moves_no_other_draw() -> None:
    rng.seed(11)
    character = pRoguelike.generate_random_character()
    after = rng.random()
    assert character['background'] in bg.BACKGROUNDS and 'traits' not in character
    rng.seed(11)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(bg, 'quick_background', lambda character: '')  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
        plain = pRoguelike.generate_random_character()
    assert rng.random() == after and {**plain, 'background': character['background']} == character
    drawn: set[str] = set()
    for _ in range(100):
        drawn.add(pRoguelike.generate_random_character()['background'])
    assert drawn == set(bg.BACKGROUNDS)


def test_trait_menu_toggles_up_to_two(monkeypatch: pytest.MonkeyPatch, mock_stdscr: MagicMock) -> None:
    keys = iter([ord('a'), ord('B'), ord('c'), ord('a'), ord('c'), 13])
    monkeypatch.setattr(pRoguelike, 'menu_key', lambda display, lines: next(keys))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    ids = list(bg.TRAITS)
    assert pRoguelike.choose_traits(mock_stdscr) == [ids[1], ids[2]]

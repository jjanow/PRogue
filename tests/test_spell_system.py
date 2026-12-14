"""Tests for the magic system (chunk 11): spell data, learning, mana, area resolution and casting."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pytest

from classes.entity import Entity
from classes.game import Game
from classes.item_info import describe_item
from classes.item_loader import consumable_min_depths, consumables_for_depth
from classes.item_loader import all_consumables, spellbook_spells
from classes.keybindings_loader import load_keybindings
from classes.monster_loader import all_monsters
from classes.race_loader import all_races
from classes.save_manager import SaveManager, migrate_spells
from classes.spell_system import (
    LEARN_MAX_FAIL,
    LEARN_MIN_FAIL,
    SPELLS,
    Spell,
    apply_starting_magic,
    ball_hits,
    beam_hits,
    bolt_hits,
    burst_tiles,
    cast,
    get_spell,
    learn_fail_chance,
    learn_spell,
    load_spells,
    mana_regen_per_turn,
    max_mana_for,
    regenerate_mana,
    spell_power,
)
from classes.systems.ai_system import AISystem
from classes.systems.status_system import StatusSystem
from tests.test_save_manager import make_save_game


def _grid() -> list[list[str]]:
    grid = [['.'] * 14 for _ in range(7)]
    grid[3][11] = '#'
    return grid


def _creature(x: int, y: int, name: str = "goblin", health: float = 50) -> Entity:
    return Entity(x, y, 'g', name, health, 0, 0)


def _spell(**overrides: Any) -> Spell:
    base: dict[str, Any] = dict(
        id='test', name='Test Bolt', school='evocation', level=1, mana_cost=3, range=8,
        targeting='bolt', effect='damage', power_min=5, power_max=5, power_scaling=0.0,
    )
    base.update(overrides)
    return Spell(**base)


class _FixedRng(random.Random):
    """``random()`` returns ``value``; ``randint`` the low end; ``choice`` the first."""

    def __init__(self, value: float) -> None:
        super().__init__(0)
        self.value = value

    def random(self) -> float:
        return self.value

    def randint(self, a: int, b: int) -> int:
        return a

    def choice(self, seq: Any) -> Any:
        return seq[0]


# --- data -----------------------------------------------------------------

def test_spell_data_loads_with_every_targeting_kind() -> None:
    assert {s.targeting for s in SPELLS.values()} == {'self', 'bolt', 'ball', 'beam'}
    for spell in SPELLS.values():
        assert spell.mana_cost > 0 and spell.level >= 1
        assert spell.power_min <= spell.power_max
        if spell.targeting == 'ball':
            assert spell.radius >= 1


@pytest.mark.parametrize("field,value", [("targeting", "cone"), ("effect", "summon")])
def test_loader_rejects_unknown_kinds(tmp_path: Path, field: str, value: str) -> None:
    entry: dict[str, Any] = {"id": "x", "name": "X", "mana_cost": 1, "targeting": "bolt", "effect": "damage"}
    entry[field] = value
    path = tmp_path / "spells.json"
    path.write_text(json.dumps([entry]))
    with pytest.raises(ValueError):
        load_spells(str(path))


def test_loader_rejects_duplicate_ids(tmp_path: Path) -> None:
    entry = {"id": "x", "name": "X", "mana_cost": 1, "targeting": "bolt", "effect": "damage"}
    path = tmp_path / "spells.json"
    path.write_text(json.dumps([entry, entry]))
    with pytest.raises(ValueError):
        load_spells(str(path))


def test_every_spell_has_a_spellbook() -> None:
    assert set(spellbook_spells.values()) == set(SPELLS)
    books = [c for c in all_consumables if c.effect_type == 'learn_spell']
    assert {spellbook_spells[b.name] for b in books} == set(SPELLS)
    assert all(b.material_type == 'book' for b in books)


def test_monster_and_race_spells_exist() -> None:
    monster_spells = {s for m in all_monsters for s in m.abilities.spells}
    assert monster_spells, "some monsters should cast"
    assert monster_spells <= set(SPELLS)
    race_spells = {s for r in all_races for s in r.spells}
    assert race_spells and race_spells <= set(SPELLS)


def test_cast_key_defaults_to_capital_z() -> None:
    assert ord('Z') in load_keybindings().cast


# --- stats ----------------------------------------------------------------

def test_max_mana_grows_with_int_and_level() -> None:
    assert max_mana_for(10, 1) == 15
    assert max_mana_for(14, 1) > max_mana_for(10, 1)
    assert max_mana_for(10, 3) == max_mana_for(10, 1) + 4


def test_willpower_raises_mana_regen() -> None:
    low, high = _creature(0, 0), _creature(0, 0)
    low.willpower, high.willpower = 5, 20
    for e in (low, high):
        e.max_mana, e.mana = 20, 0
        regenerate_mana(e)
    assert high.mana > low.mana > 0
    assert abs(high.mana - mana_regen_per_turn(20)) < 1e-9


def test_regen_stops_at_max() -> None:
    e = _creature(0, 0)
    e.max_mana, e.mana = 10, 9.99
    regenerate_mana(e)
    assert e.mana == 10


def test_int_raises_spell_power() -> None:
    spell = _spell(power_scaling=0.5)
    dull, bright = _creature(0, 0), _creature(0, 0)
    dull.intelligence, bright.intelligence = 6, 20
    rng = _FixedRng(0.0)
    assert spell_power(spell, bright, rng) == 5 + 10
    assert spell_power(spell, dull, rng) == 5 + 3


def test_level_up_raises_max_mana() -> None:
    e = _creature(0, 0)
    apply_starting_magic(e, [])
    before = e.max_mana
    e.mana = 1
    e.level_up()
    assert e.max_mana > before
    assert e.mana == 1 + e.max_mana - before


def test_starting_magic_sets_mana_and_skips_unknown_spells() -> None:
    e = _creature(0, 0)
    e.intelligence = 16
    apply_starting_magic(e, ['magic_missile', 'no_such_spell'])
    assert e.max_mana == e.mana == max_mana_for(16, 1)
    assert e.known_spells == ['magic_missile']


# --- learning -------------------------------------------------------------

def test_learn_fail_chance_falls_with_int_and_rises_with_level() -> None:
    assert learn_fail_chance(10, 1) < learn_fail_chance(10, 5)
    assert learn_fail_chance(18, 5) < learn_fail_chance(10, 5)
    assert learn_fail_chance(100, 1) == LEARN_MIN_FAIL
    assert learn_fail_chance(1, 20) == LEARN_MAX_FAIL


def test_learning_succeeds_on_a_good_roll_and_fails_on_a_bad_one() -> None:
    spell = SPELLS['fireball']
    reader = _creature(0, 0)
    chance = learn_fail_chance(reader.intelligence, spell.level)
    ok, _ = learn_spell(reader, spell, _FixedRng(chance - 0.01))
    assert not ok and reader.known_spells == []
    ok, msg = learn_spell(reader, spell, _FixedRng(chance + 0.01))
    assert ok and reader.known_spells == ['fireball'] and 'Fireball' in msg


def test_known_spell_is_not_learned_twice() -> None:
    reader = _creature(0, 0)
    reader.known_spells = ['magic_missile']
    ok, msg = learn_spell(reader, SPELLS['magic_missile'], _FixedRng(0.99))
    assert not ok and "already know" in msg and reader.known_spells == ['magic_missile']


# --- area resolution ------------------------------------------------------

def test_bolt_hits_only_the_first_creature() -> None:
    near, far = _creature(4, 3), _creature(7, 3)
    _, hits = bolt_hits(_grid(), (1, 3), (7, 3), [far, near], 10)
    assert hits == [near]


def test_beam_hits_every_creature_up_to_the_wall() -> None:
    a, b, behind = _creature(4, 3), _creature(7, 3), _creature(12, 3)
    path, hits = beam_hits(_grid(), (1, 3), (4, 3), [behind, b, a], 20)
    assert hits == [a, b]
    assert path[-1] == (10, 3)


def test_beam_respects_range() -> None:
    a, b = _creature(3, 3), _creature(8, 3)
    _, hits = beam_hits(_grid(), (1, 3), (3, 3), [a, b], 4)
    assert hits == [a]


def test_ball_bursts_at_aim_and_catches_everything_in_radius() -> None:
    center = (6, 3)
    inside = [_creature(5, 2), _creature(7, 4), _creature(6, 1)]
    outside = _creature(9, 3)
    burst_at, hits = ball_hits(_grid(), (1, 3), center, [*inside, outside], 10, 2)
    assert burst_at == center
    assert set(map(id, hits)) == set(map(id, inside))


def test_ball_stops_at_the_first_creature_in_its_path() -> None:
    blocker = _creature(3, 3)
    _, hits = ball_hits(_grid(), (1, 3), (8, 3), [blocker], 10, 1)
    assert hits == [blocker]


def test_ball_can_catch_the_caster() -> None:
    caster = _creature(1, 3, "mage")
    target = _creature(2, 3)
    _, hits = ball_hits(_grid(), (1, 3), (2, 3), [caster, target], 8, 1)
    assert caster in hits and target in hits


def test_burst_does_not_go_through_walls() -> None:
    grid = _grid()
    for y in range(7):
        grid[y][8] = '#'
    tiles = burst_tiles(grid, (7, 3), 2)
    assert (9, 3) not in tiles and (6, 3) in tiles


# --- casting --------------------------------------------------------------

def test_cast_deducts_mana_and_damages() -> None:
    caster, target = _creature(1, 3, "mage"), _creature(5, 3)
    caster.mana = 10
    messages: list[str] = []
    result = cast(caster, _spell(), (5, 3), _grid(), [caster, target], messages, rng=_FixedRng(0.0))
    assert result is not None and result.hits == [target]
    assert caster.mana == 7
    assert target.health == 45


def test_cast_without_mana_does_nothing() -> None:
    caster, target = _creature(1, 3, "mage"), _creature(5, 3)
    caster.mana = 2
    messages: list[str] = []
    result = cast(caster, _spell(), (5, 3), _grid(), [target], messages, player=caster)
    assert result is None
    assert caster.mana == 2 and target.health == 50
    assert "enough mana" in messages[-1]


def test_cast_reports_kills_and_resistance_applies() -> None:
    caster = _creature(1, 3, "mage")
    weak, fireproof = _creature(4, 3, health=3), _creature(5, 3)
    fireproof.abilities.resistances = {'fire': 1.0}
    beam = _spell(targeting='beam', damage_type='fire')
    result = cast(caster, beam, (4, 3), _grid(), [weak, fireproof], [], rng=_FixedRng(0.0))
    assert result is not None and result.killed == [weak]
    assert fireproof.health == 50


def test_self_heal_and_poison_ball() -> None:
    caster = _creature(1, 3, "mage")
    caster.health = 10
    heal = _spell(targeting='self', effect='heal', power_min=8, power_max=8)
    cast(caster, heal, (1, 3), _grid(), [caster], [], rng=_FixedRng(0.0))
    assert caster.health == 18
    victim = _creature(6, 3)
    cloud = _spell(targeting='ball', effect='poison', radius=1, power_min=2, power_max=2, duration=4)
    cast(caster, cloud, (6, 3), _grid(), [caster, victim], [], rng=_FixedRng(0.0))
    assert victim.status_comp.poisoned and victim.status_comp.poison_turns == 4
    assert not caster.status_comp.poisoned


def test_blink_moves_the_caster_to_a_free_tile() -> None:
    caster = _creature(5, 3, "mage")
    other = _creature(3, 1)
    blink = SPELLS['blink']
    caster.mana = 20
    cast(caster, blink, (5, 3), _grid(), [caster, other], [], rng=_FixedRng(0.0))
    assert (caster.x, caster.y) != (5, 3)
    assert (caster.x, caster.y) != (other.x, other.y)
    assert _grid()[caster.y][caster.x] == '.'


def test_ward_raises_defense_for_its_duration() -> None:
    caster = _creature(5, 3, "mage")
    base = caster.defense
    ward = _spell(targeting='self', effect='ward', power_min=4, power_max=4, duration=3)
    messages: list[str] = []
    cast(caster, ward, (5, 3), _grid(), [caster], messages, player=caster, rng=_FixedRng(0.0))
    assert caster.ward_defense == 4
    assert caster.defense == round(base + 4, 1)
    assert ("Ward", 4.0) in caster.defense_breakdown()
    assert "+4 defense for 3 turns" in messages[-1]
    status = StatusSystem()
    for _ in range(3):
        status.update(caster, messages)
    assert caster.ward_defense == 0 and caster.defense == base


class TestSpellbooksInPlay(TestCase):
    def test_every_book_teaches_a_working_spell_at_its_loot_depth(self) -> None:
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 80)
        for book in (item for item in all_consumables if item.name in spellbook_spells):
            spell = SPELLS[spellbook_spells[book.name]]
            with self.subTest(spell=spell.id):
                game = make_save_game(screen)
                game.allow_enemy_spawning = False
                game.dungeon_level = consumable_min_depths.get(book.name, 1)
                self.assertIn(book, consumables_for_depth(game.dungeon_level))
                self.assertIn(spell.description, describe_item(game.player, book))
                player = game.player
                player.inventory.clear()
                player.known_spells = []
                player.mana = player.max_mana = 100
                player.health = 10
                origin = (player.x, player.y)
                player.add_item(book)
                game.open_inventory()
                with patch('classes.rng.random', return_value=0.99):
                    game.handle_input(ord('a'))
                self.assertEqual(player.known_spells, [spell.id])
                self.assertNotIn(book, player.inventory)
                game.handle_input(27)

                target = _creature(8, 4, 'Target')
                second = _creature(9, 4, 'Second target')
                if spell.effect == 'poison':
                    target.abilities.resistances['poison'] = 0.5
                    second.abilities.resistances['poison'] = 1.0
                game.enemies = [] if spell.targeting == 'self' else [target, second]
                game.update_fov()
                expected_power = spell_power(spell, player, _FixedRng(0.0))
                with patch('classes.rng.randint', side_effect=_FixedRng(0.0).randint), \
                        patch.object(game.ai_system, 'run_action'):
                    game.handle_input(ord('Z'))
                    game.handle_input(ord('a'))
                    if spell.targeting != 'self':
                        game.handle_input(9)
                        game.handle_input(10)
                self.assertAlmostEqual(player.mana, 100 - spell.mana_cost + mana_regen_per_turn(player.willpower))

                if spell.effect == 'heal':
                    self.assertEqual(player.health, 10 + expected_power)
                elif spell.effect == 'ward':
                    self.assertEqual(player.ward_defense, expected_power)
                    self.assertEqual(player.status_comp.boosts['defense']['duration'], spell.duration - 1)
                elif spell.effect == 'teleport':
                    self.assertNotEqual((player.x, player.y), origin)
                elif spell.effect == 'poison':
                    self.assertEqual(target.status_comp.poison_turns, spell.duration - 1)
                    self.assertEqual(target.health, target.max_health - round(expected_power / 2))
                    self.assertFalse(second.poisoned)
                else:
                    self.assertLess(target.health, target.max_health)
                    self.assertEqual(second.health < second.max_health, spell.targeting in ('beam', 'ball'))


def test_mage_armour_is_a_self_ward() -> None:
    spell = SPELLS['mage_armour']
    assert spell.targeting == 'self' and spell.effect == 'ward' and spell.duration > 0


# --- in the game ----------------------------------------------------------

@pytest.fixture
def mage(minimal_game: Game) -> Game:
    game = minimal_game
    apply_starting_magic(game.player, ['magic_missile', 'minor_healing', 'fireball'])
    game.player.max_mana = game.player.mana = 50
    game.enemies = []
    game.items = []
    return game


def test_cast_without_spells_says_so(minimal_game: Game) -> None:
    minimal_game.player.known_spells = []
    minimal_game.start_cast()
    assert not minimal_game.spell_mode
    assert "don't know any spells" in minimal_game.messages[-1]


def test_cast_key_opens_menu_and_letter_opens_targeting(mage: Game) -> None:
    mage.handle_input(ord('Z'))
    assert mage.spell_mode
    assert mage.renderer.spell_menu_lines()[0].startswith("a) Magic Missile")
    mage.handle_input(ord('a'))
    assert not mage.spell_mode and mage.targeting_mode


def test_self_spell_casts_at_once(mage: Game) -> None:
    mage.player.health = 10
    mage.start_cast()
    with patch.object(mage, 'process_turn') as turn:
        mage.handle_input(ord('b'))
    assert mage.player.health > 10
    assert turn.called and not mage.targeting_mode


def test_too_little_mana_refuses_before_targeting(mage: Game) -> None:
    mage.player.mana = 1
    mage.start_cast()
    mage.handle_input(ord('a'))
    assert not mage.targeting_mode
    assert "You need 2 mana" in mage.messages[-1]


def test_player_spell_kills_and_credits(mage: Game) -> None:
    goblin = _creature(9, 4, health=1)
    goblin.xp_reward = 7
    mage.enemies.append(goblin)
    xp_before = mage.player.xp
    with patch.object(mage, 'process_turn'):
        mage._cast_at(SPELLS['magic_missile'], 9, 4)  # pyright: ignore[reportPrivateUsage]
    assert goblin not in mage.enemies
    assert mage.player.xp > xp_before
    assert mage.player.mana == 50 - SPELLS['magic_missile'].mana_cost


def test_own_fireball_can_kill_the_player(mage: Game) -> None:
    mage.player.health = 1
    with patch.object(mage, 'handle_player_death') as death:
        mage._cast_at(SPELLS['fireball'], mage.player.x + 1, mage.player.y)  # pyright: ignore[reportPrivateUsage]
        assert mage.confirm_prompt is not None  # the caster is inside the blast: asked first
        mage.handle_confirm_key(ord('y'))
    assert death.called and mage.killed_by == "their own Fireball"


def test_reading_a_spellbook_teaches_the_spell(mage: Game) -> None:
    book = next(c for c in all_consumables if spellbook_spells.get(c.name) == 'frost_ray')
    mage.player.add_item(book)
    with patch('classes.rng.random', return_value=0.99):
        mage.use_item(book)
    assert 'frost_ray' in mage.player.known_spells
    assert book not in mage.player.inventory


def test_failed_study_loses_the_book(mage: Game) -> None:
    book = next(c for c in all_consumables if spellbook_spells.get(c.name) == 'frost_ray')
    mage.player.add_item(book)
    with patch('classes.rng.random', return_value=0.0):
        mage.use_item(book)
    assert 'frost_ray' not in mage.player.known_spells
    assert book not in mage.player.inventory


def test_known_spellbook_is_kept(mage: Game) -> None:
    book = next(c for c in all_consumables if spellbook_spells.get(c.name) == 'magic_missile')
    mage.player.add_item(book)
    mage.use_item(book)
    assert book in mage.player.inventory
    assert "already know" in mage.messages[-1]


def test_turns_regenerate_mana(mage: Game) -> None:
    mage.player.mana = 0
    mage.allow_enemy_spawning = False
    for _ in range(20):
        mage.process_turn()
    assert abs(mage.player.mana - 20 * mana_regen_per_turn(mage.player.willpower)) < 1e-9


def test_mage_recovers_extra_mana_on_player_turns(mage: Game) -> None:
    mage.player.player_class = 'Mage'
    mage.player.mana = 0
    mage.allow_enemy_spawning = False
    mage.process_turn()
    expected = mana_regen_per_turn(mage.player.willpower) + 0.1
    assert abs(mage.player.mana - expected) < 1e-9


# --- monsters -------------------------------------------------------------

def _caster(game: Game, spells: list[str], x: int = 9, y: int = 4) -> Entity:
    enemy = _creature(x, y, "lich")
    enemy.ai_state.state = "alert"
    enemy.abilities.spells = spells
    enemy.max_mana = enemy.mana = 30
    game.enemies.append(enemy)
    return enemy


def test_monster_casts_a_bolt_at_the_player(mage: Game) -> None:
    lich = _caster(mage, ['fire_bolt'])
    health = mage.player.health
    with patch('classes.rng.random', return_value=0.0):
        AISystem().run_action(lich, mage)  # type: ignore[arg-type]
    assert mage.player.health < health
    assert lich.mana == 30 - SPELLS['fire_bolt'].mana_cost
    assert "The lich casts Fire Bolt." in mage.messages
    assert (lich.x, lich.y) == (9, 4)


def test_monster_will_not_fireball_when_adjacent(mage: Game) -> None:
    lich = _caster(mage, ['fireball'], x=mage.player.x + 1, y=mage.player.y)
    assert AISystem().usable_spells(lich, mage) == []  # type: ignore[arg-type]


def test_monster_heals_itself_when_hurt(mage: Game) -> None:
    lich = _caster(mage, ['healing'])
    assert AISystem().usable_spells(lich, mage) == []  # type: ignore[arg-type]
    lich.health = 10
    with patch('classes.rng.random', return_value=0.0):
        AISystem().run_action(lich, mage)  # type: ignore[arg-type]
    assert lich.health > 10


def test_monster_without_mana_does_not_cast(mage: Game) -> None:
    lich = _caster(mage, ['fire_bolt'])
    lich.mana = 1
    assert AISystem().usable_spells(lich, mage) == []  # type: ignore[arg-type]


def test_monster_spell_can_kill_the_player(mage: Game) -> None:
    lich = _caster(mage, ['fire_bolt'])
    mage.player.health = 1
    with patch('classes.rng.random', return_value=0.0), patch.object(mage, 'handle_player_death') as death:
        AISystem().run_action(lich, mage)  # type: ignore[arg-type]
    assert death.called and mage.killed_by == "lich"


def test_spawned_casters_get_int_and_mana(minimal_game: Game) -> None:
    template = next(m for m in all_monsters if m.abilities.spells)
    enemy = minimal_game._make_enemy_from_template(template, 5, 5)  # pyright: ignore[reportPrivateUsage]
    assert enemy.intelligence == 8 + enemy.level
    assert enemy.max_mana == enemy.mana == max_mana_for(enemy.intelligence, enemy.level)
    assert get_spell(enemy.abilities.spells[0]) is not None


# --- saves ----------------------------------------------------------------

def test_known_spells_survive_save_and_load(mage: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
    SaveManager(str(tmp_path)).save_game(mage, 1)
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    SaveManager(str(tmp_path)).load_game(loaded, 1)
    assert loaded.player.known_spells == ['magic_missile', 'minor_healing', 'fireball']
    assert loaded.player.max_mana == 50


def test_old_save_migration_adds_spells_and_raises_mana() -> None:
    data: dict[str, Any] = {'version': '2.3', 'player': {
        'max_mana': 10, 'mana': 4, 'intelligence': 14, 'level': 3,
    }}
    migrate_spells(data)
    player = data['player']
    assert player['known_spells'] == []
    assert player['max_mana'] == max_mana_for(14, 3)
    assert player['mana'] == 4 + max_mana_for(14, 3) - 10


def test_current_save_is_not_migrated() -> None:
    data: dict[str, Any] = {'version': '2.4', 'player': {
        'max_mana': 10, 'mana': 4, 'intelligence': 14, 'level': 3, 'known_spells': ['blink'],
    }}
    migrate_spells(data)
    assert data['player']['known_spells'] == ['blink'] and data['player']['max_mana'] == 10


def test_regen_multiplier_scales_willpower_and_class_regen() -> None:
    e = _creature(0, 0)
    e.max_mana, e.mana = 100, 0
    regenerate_mana(e, bonus=0.1, multiplier=3)
    assert abs(e.mana - 3 * (mana_regen_per_turn(e.get_stat('willpower')) + 0.1)) < 1e-9


def test_resting_multiplies_mana_regen(mage: Game) -> None:
    mage.player.mana = 0
    mage.allow_enemy_spawning = False
    mage.rest_mode = True
    mage.process_turn()
    multiplier = mage.game_config.rest_regen_multiplier
    assert multiplier > 1
    assert abs(mage.player.mana - multiplier * mana_regen_per_turn(mage.player.willpower)) < 1e-9

"""Tests for hunger and poison in StatusSystem, plus their wiring into turns, rest, HUD and saves."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from classes.entity import Entity
from classes.game import Game
from classes.item_loader import all_consumables, create_effect
from classes.save_manager import SaveManager
from classes.spell_system import SPELLS
from classes.systems.status_system import (
    STATUS_CONFIG,
    HungerState,
    StatusConfig,
    StatusSystem,
    StatusTickResult,
    hunger_stat_penalty,
    hunger_state,
    load_status_config,
)
from tests.conftest import _apply_minimal_map  # pyright: ignore[reportPrivateUsage]


def make_config(turns_per_point: int = 1) -> StatusConfig:
    return StatusConfig(
        turns_per_point=turns_per_point,
        penalized_stats=['strength', 'dexterity'],
        states=[
            HungerState('Satiated', 0),
            HungerState('Normal', 10),
            HungerState('Hungry', 20, message="You are getting hungry."),
            HungerState('Weak', 30, stat_penalty=2, message="You feel weak."),
            HungerState('Fainting', 40, stat_penalty=4, faint_chance=0.5),
            HungerState('Starving', 50, stat_penalty=4, damage=1),
        ],
        poison_default_damage=1.0,
        poison_default_duration=5,
    )


def make_entity(health: float = 50) -> Entity:
    return Entity(0, 0, '@', 'Tester', health, 0, 0)


def make_game() -> Game:
    stdscr = MagicMock()
    stdscr.getmaxyx.return_value = (24, 80)
    game = Game.create_minimal(24, 80, stdscr)
    _apply_minimal_map(game)
    game.enemies.clear()
    game.allow_enemy_spawning = False
    return game


def state_min(name: str) -> int:
    return next(s.min for s in STATUS_CONFIG.states if s.name == name)


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

class TestStatusConfig(unittest.TestCase):
    def test_data_file_defines_all_hunger_states_in_order(self) -> None:
        names = [s.name for s in STATUS_CONFIG.states]
        self.assertEqual(names, ['Satiated', 'Normal', 'Hungry', 'Weak', 'Fainting', 'Starving'])
        mins = [s.min for s in STATUS_CONFIG.states]
        self.assertEqual(mins, sorted(mins))

    def test_only_bad_states_have_penalties(self) -> None:
        by_name = {s.name: s for s in STATUS_CONFIG.states}
        for name in ('Satiated', 'Normal', 'Hungry'):
            self.assertFalse(by_name[name].has_penalty)
        self.assertGreater(by_name['Weak'].stat_penalty, 0)
        self.assertGreater(by_name['Fainting'].faint_chance, 0)
        self.assertGreater(by_name['Starving'].damage, 0)

    def test_missing_file_uses_defaults(self) -> None:
        config = load_status_config(Path('/nonexistent/status.json'))
        self.assertEqual(config.turns_per_point, 10)
        self.assertEqual(len(config.states), 1)

    def test_loads_custom_file(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'status.json'
            path.write_text(json.dumps({
                'hunger': {
                    'turns_per_point': 3,
                    'states': [{'name': 'B', 'min': 5, 'damage': 2}, {'name': 'A', 'min': 0}],
                },
                'poison': {'default_damage': 4, 'default_duration': 7},
            }))
            config = load_status_config(path)
        self.assertEqual(config.turns_per_point, 3)
        self.assertEqual([s.name for s in config.states], ['A', 'B'])
        self.assertEqual(config.states[1].damage, 2.0)
        self.assertEqual(config.poison_default_damage, 4.0)
        self.assertEqual(config.poison_default_duration, 7)


# ---------------------------------------------------------------------------
# Hunger thresholds and penalties
# ---------------------------------------------------------------------------

class TestHungerState(unittest.TestCase):
    def test_each_threshold_transition(self) -> None:
        config = make_config()
        expected = [
            (0, 'Satiated'), (9, 'Satiated'), (10, 'Normal'), (19, 'Normal'),
            (20, 'Hungry'), (30, 'Weak'), (40, 'Fainting'), (50, 'Starving'), (999, 'Starving'),
        ]
        for hunger, name in expected:
            self.assertEqual(hunger_state(hunger, config).name, name, hunger)

    def test_stat_penalty_only_for_penalized_stats(self) -> None:
        config = make_config()
        self.assertEqual(hunger_stat_penalty(30, 'strength', config), 2)
        self.assertEqual(hunger_stat_penalty(40, 'dexterity', config), 4)
        self.assertEqual(hunger_stat_penalty(30, 'charisma', config), 0)
        self.assertEqual(hunger_stat_penalty(20, 'strength', config), 0)

    def test_weak_lowers_get_stat_and_damage(self) -> None:
        e = make_entity()
        e.strength = 10
        before_damage = e.damage
        e.hunger = state_min('Weak')
        penalty = next(s.stat_penalty for s in STATUS_CONFIG.states if s.name == 'Weak')
        self.assertEqual(e.get_stat('strength'), 10 - penalty)
        self.assertLess(e.damage, before_damage)

    def test_penalty_stacks_with_boost(self) -> None:
        e = make_entity()
        e.strength = 10
        e.apply_temporary_boost('strength', 3, 5)
        e.hunger = state_min('Weak')
        penalty = next(s.stat_penalty for s in STATUS_CONFIG.states if s.name == 'Weak')
        self.assertEqual(e.get_stat('strength'), 13 - penalty)

    def test_hunger_state_name_property(self) -> None:
        e = make_entity()
        e.hunger = state_min('Hungry')
        self.assertEqual(e.hunger_state_name, 'Hungry')


class TestHungerTick(unittest.TestCase):
    def test_hunger_rises_once_per_point_interval(self) -> None:
        ss = StatusSystem(make_config(turns_per_point=3))
        e = make_entity()
        for _ in range(2):
            ss.update(e, [])
        self.assertEqual(e.hunger, 0)
        ss.update(e, [])
        self.assertEqual(e.hunger, 1)
        self.assertEqual(e.status_comp.hunger_ticks, 0)

    def test_hunger_rises_every_turn_at_rate_one(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity()
        for _ in range(5):
            ss.update(e, [])
        self.assertEqual(e.hunger, 5)

    def test_worsening_reports_transition_and_message(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity()
        e.hunger = 19
        messages: list[str] = []
        result = ss.update(e, messages)
        self.assertEqual(result.old_state, 'Normal')
        self.assertEqual(result.new_state, 'Hungry')
        self.assertTrue(result.hunger_worsened)
        self.assertFalse(result.new_state_penalized)
        self.assertIn("You are getting hungry.", messages)

    def test_no_transition_no_message(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity()
        e.hunger = 12
        messages: list[str] = []
        result = ss.update(e, messages)
        self.assertFalse(result.hunger_worsened)
        self.assertEqual(messages, [])

    def test_starving_deals_damage(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity(health=10)
        e.hunger = 50
        with patch('classes.systems.status_system.random.random', return_value=0.99):
            result = ss.update(e, [])
        self.assertEqual(e.health, 9)
        self.assertEqual(result.damage, 1)
        self.assertEqual(result.cause, 'starvation')

    def test_fainting_can_faint(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity()
        e.hunger = 40
        with patch('classes.systems.status_system.random.random', return_value=0.0):
            self.assertTrue(ss.update(e, []).fainted)
        with patch('classes.systems.status_system.random.random', return_value=0.99):
            self.assertFalse(ss.update(e, []).fainted)

    def test_non_fainting_state_never_faints(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity()
        e.hunger = 30
        with patch('classes.systems.status_system.random.random', return_value=0.0):
            self.assertFalse(ss.update(e, []).fainted)

    def test_never_eating_eventually_starves(self) -> None:
        ss = StatusSystem()
        e = make_entity(health=20)
        turns = 0
        with patch('classes.systems.status_system.random.random', return_value=0.99):
            while e.health > 0 and turns < 100_000:
                ss.update(e, [])
                turns += 1
        self.assertEqual(e.health, 0)
        self.assertEqual(e.hunger_state_name, 'Starving')


class TestFood(unittest.TestCase):
    def test_food_ration_reduces_hunger(self) -> None:
        e = make_entity()
        ration = next(i for i in all_consumables if i.name == 'Food Ration')
        e.add_item(ration)
        e.hunger = state_min('Weak')
        e.use_item(ration)
        self.assertEqual(e.hunger, state_min('Weak') - int(ration.value or 0))

    def test_eating_restores_better_state(self) -> None:
        e = make_entity()
        e.hunger = state_min('Starving')
        e.satiate(1000)
        self.assertEqual(e.hunger_state_name, 'Satiated')
        self.assertEqual(e.get_stat('strength'), e.strength)

    def test_player_starts_with_configured_food(self) -> None:
        e = make_entity()
        e.initialize_player()
        for name, count in STATUS_CONFIG.starting_food.items():
            item = next(i for i in e.inventory if i.name == name)
            self.assertEqual(e.inventory[item], count)

    def test_create_food_item_returns_food(self) -> None:
        game = make_game()
        food = game.create_food_item()
        self.assertIsNotNone(food)
        assert food is not None
        self.assertEqual(food.material_type, 'food')


# ---------------------------------------------------------------------------
# Poison
# ---------------------------------------------------------------------------

class TestPoison(unittest.TestCase):
    def test_poison_ticks_damage_until_expiry(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity(health=20)
        e.apply_poison(2, 3)
        for expected in (18, 16, 14):
            result = ss.update(e, [])
            self.assertEqual(e.health, expected)
            self.assertEqual(result.cause, 'poison')
        self.assertFalse(e.poisoned)
        messages: list[str] = []
        ss.update(e, messages)
        self.assertEqual(e.health, 14)
        self.assertNotIn('poison', ' '.join(messages).lower())

    def test_expiry_message(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity()
        e.apply_poison(1, 1)
        messages: list[str] = []
        ss.update(e, messages)
        self.assertIn("The poison wears off.", messages)

    def test_stronger_poison_wins_when_stacking(self) -> None:
        e = make_entity()
        e.apply_poison(1, 10)
        e.apply_poison(3, 2)
        self.assertEqual(e.status_comp.poison_damage, 3)
        self.assertEqual(e.status_comp.poison_turns, 10)

    def test_poisoned_setter_uses_default_strength(self) -> None:
        e = make_entity()
        e.poisoned = True
        self.assertTrue(e.poisoned)
        self.assertEqual(e.status_comp.poison_turns, STATUS_CONFIG.poison_default_duration)
        self.assertEqual(e.status_comp.poison_damage, STATUS_CONFIG.poison_default_damage)

    def test_antidote_clears_poison(self) -> None:
        e = make_entity()
        antidote = next(i for i in all_consumables if i.name == 'Antidote')
        e.add_item(antidote)
        e.apply_poison(2, 8)
        e.use_item(antidote)
        self.assertFalse(e.poisoned)
        self.assertEqual(e.status_comp.poison_turns, 0)
        self.assertEqual(e.status_comp.poison_damage, 0)

    def test_cured_poison_stops_ticking(self) -> None:
        ss = StatusSystem(make_config())
        e = make_entity(health=20)
        e.apply_poison(2, 8)
        e.cure_poison()
        ss.update(e, [])
        self.assertEqual(e.health, 20)

    def test_inflict_poison_effect(self) -> None:
        e = make_entity()
        create_effect('inflict_poison', 2, 6)(e)
        self.assertTrue(e.poisoned)
        self.assertEqual(e.status_comp.poison_turns, 6)


# ---------------------------------------------------------------------------
# Turn processing and death routing
# ---------------------------------------------------------------------------

class TestTurnIntegration(unittest.TestCase):
    def test_contract_fields_initialised(self) -> None:
        game = make_game()
        self.assertEqual(game.killed_by, "")
        self.assertFalse(game.victory)

    def test_process_turn_ticks_hunger(self) -> None:
        game = make_game()
        game.player.status_comp.hunger_ticks = STATUS_CONFIG.turns_per_point - 1
        game.process_turn()
        self.assertEqual(game.player.hunger, 1)

    def test_wait_key_ticks_poison(self) -> None:
        game = make_game()
        game.player.apply_poison(3, 5)
        hp = game.player.health
        game.process_turn()
        self.assertEqual(game.player.health, hp - 3)

    def test_starvation_death_sets_killed_by_and_routes_death(self) -> None:
        game = make_game()
        game.player.health = 1
        game.player.hunger = state_min('Starving')
        with patch.object(game, 'handle_player_death') as death, \
                patch('classes.systems.status_system.random.random', return_value=0.99):
            game.process_turn()
        self.assertEqual(game.killed_by, 'starvation')
        death.assert_called_once()

    def test_poison_death_sets_killed_by_and_routes_death(self) -> None:
        game = make_game()
        game.player.health = 1
        game.player.apply_poison(5, 5)
        with patch.object(game, 'handle_player_death') as death:
            game.process_turn()
        self.assertEqual(game.killed_by, 'poison')
        death.assert_called_once()

    def test_already_dead_player_not_attributed_to_status(self) -> None:
        game = make_game()
        game.player.health = 0
        game.player.apply_poison(1, 5)
        with patch.object(game, 'handle_player_death') as death:
            game.process_turn()
        self.assertEqual(game.killed_by, '')
        death.assert_not_called()

    def test_faint_gives_enemies_extra_tick(self) -> None:
        game = make_game()
        game.player.hunger = state_min('Fainting')
        with patch.object(game.turn_system, '_run_enemies', return_value=True) as run, \
                patch('classes.systems.status_system.random.random', return_value=0.0):
            result = game.process_turn()
        self.assertTrue(result.fainted)
        self.assertEqual(run.call_count, 2)

    def test_no_faint_single_enemy_tick(self) -> None:
        game = make_game()
        with patch.object(game.turn_system, '_run_enemies', return_value=True) as run:
            game.process_turn()
        self.assertEqual(run.call_count, 1)


# ---------------------------------------------------------------------------
# Rest interruption
# ---------------------------------------------------------------------------

class TestRestInterruption(unittest.TestCase):
    def _resting_game(self) -> Game:
        game = make_game()
        game.stdscr = None
        p = game.player
        p.health = p.max_health - 5
        p.mana = p.max_mana
        p.psi = p.max_psi
        return game

    def test_poison_interrupts_rest_even_when_regen_offsets_damage(self) -> None:
        game = self._resting_game()
        game.turn_count = 9  # next turn regenerates 1 HP, cancelling 1 poison damage
        game.player.apply_poison(1, 50)
        game.rest_until_healed()
        self.assertEqual(game.turn_count, 10)
        self.assertTrue(any('interrupted' in m.lower() for m in game.messages))

    def test_worsening_to_weak_interrupts_rest(self) -> None:
        game = self._resting_game()
        game.player.hunger = state_min('Weak') - 1
        game.player.status_comp.hunger_ticks = STATUS_CONFIG.turns_per_point - 1
        game.rest_until_healed()
        self.assertEqual(game.player.hunger_state_name, 'Weak')
        self.assertEqual(game.turn_count, 1)
        self.assertTrue(any('interrupted' in m.lower() for m in game.messages))

    def test_worsening_to_hungry_does_not_interrupt_rest(self) -> None:
        game = self._resting_game()
        game.player.health = game.player.max_health - 1
        game.turn_count = 9
        game.player.hunger = state_min('Hungry') - 1
        game.player.status_comp.hunger_ticks = STATUS_CONFIG.turns_per_point - 1
        game.rest_until_healed()
        self.assertEqual(game.player.hunger_state_name, 'Hungry')
        self.assertTrue(any('fully rested' in m.lower() for m in game.messages))

    def test_interrupts_rest_property(self) -> None:
        self.assertFalse(StatusTickResult().interrupts_rest)
        self.assertTrue(StatusTickResult(damage=1).interrupts_rest)
        self.assertTrue(StatusTickResult(fainted=True).interrupts_rest)
        self.assertFalse(StatusTickResult(hunger_worsened=True).interrupts_rest)
        self.assertTrue(StatusTickResult(hunger_worsened=True, new_state_penalized=True).interrupts_rest)


# ---------------------------------------------------------------------------
# HUD
# ---------------------------------------------------------------------------

class TestHudLabels(unittest.TestCase):
    def test_normal_unpoisoned_shows_nothing(self) -> None:
        game = make_game()
        game.player.hunger = state_min('Normal')
        self.assertEqual(game.renderer.status_labels(), [])

    def test_shows_hunger_state_and_poison(self) -> None:
        game = make_game()
        game.player.hunger = state_min('Weak')
        game.player.apply_poison(1, 5)
        self.assertEqual(game.renderer.status_labels(), ['Weak', 'Poisoned'])

    def test_shows_satiated(self) -> None:
        game = make_game()
        game.player.hunger = 0
        self.assertEqual(game.renderer.status_labels(), ['Satiated'])


# ---------------------------------------------------------------------------
# Save / load
# ---------------------------------------------------------------------------

class TestStatusSaveLoad(unittest.TestCase):
    def test_active_elixirs_light_and_spell_wards_keep_their_remaining_turns(self) -> None:
        game = make_game()
        game.player.mana = game.player.max_mana = 50
        player = game.player
        for name in ('Light', 'Speed Potion', 'Minor Strength Elixir'):
            [item] = (item for item in all_consumables if item.name == name)
            player.add_item(item)
            game.use_item(item)
        game.cast_spell(SPELLS['mage_armour'], (player.x, player.y))
        monster = Entity(9, 4, 'g', 'Target', 50, 0, 0)
        monster.apply_temporary_boost('defense', 2, 3)
        game.enemies.append(monster)
        game.process_turn()
        self.assertGreater(monster.energy_comp.energy, 0)
        game.save_manager.save_game(game, 1)
        loaded = make_game()
        game.save_manager.load_game(loaded, 1)
        self.assertEqual(loaded.player.status_comp.boosts, player.status_comp.boosts)
        self.assertEqual(loaded.enemies[0].status_comp.boosts, monster.status_comp.boosts)
        self.assertEqual(loaded.enemies[0].energy_comp.energy, monster.energy_comp.energy)
        for _ in range(2):
            loaded.process_turn()
        self.assertEqual(loaded.enemies[0].ward_defense, 0)

    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            sm = SaveManager(save_dir=d)
            game = make_game()
            s = game.player.status_comp
            s.hunger = 321
            s.hunger_ticks = 4
            game.player.apply_poison(2.5, 7)
            sm.save_game(game, 1)

            loaded = make_game()
            sm.load_game(loaded, 1)
            ls = loaded.player.status_comp
            self.assertEqual(ls.hunger, 321)
            self.assertEqual(ls.hunger_ticks, 4)
            self.assertTrue(ls.poisoned)
            self.assertEqual(ls.poison_turns, 7)
            self.assertEqual(ls.poison_damage, 2.5)

    def test_old_save_without_status_loads_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            sm = SaveManager(save_dir=d)
            game = make_game()
            sm.save_game(game, 1)
            path = Path(d) / 'save_1.json'
            data = json.loads(path.read_text())
            del data['player']['status']
            path.write_text(json.dumps(data))

            loaded = make_game()
            loaded.player.hunger = 99
            loaded.player.apply_poison(1, 3)
            sm.load_game(loaded, 1)
            self.assertEqual(loaded.player.hunger, 0)
            self.assertFalse(loaded.player.poisoned)
            self.assertEqual(loaded.player.status_comp.poison_turns, 0)


if __name__ == '__main__':
    unittest.main()

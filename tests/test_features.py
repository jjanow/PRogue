"""Room features (classes/features.py): effect tables, use limits, the forge, and saved state."""
from __future__ import annotations

import copy
import json
import random
from classes import rng as run_rng
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes import features as ft
from classes.features import (
    FEATURES,
    ENTITY_EFFECTS,
    FeatureMenu,
    FeatureState,
    Outcome,
    apply_outcome,
    blessing_chance,
    can_forge,
    choose_outcome,
    feature_kind,
    feature_menu_items,
    feature_menu_lines,
    feature_states_from_list,
    feature_states_to_list,
    forge_cost,
    forge_fail_chance,
    load_features,
    make_consumable,
    new_feature_state,
    parse_features,
    prayer_weights,
    roll_forge,
    roll_herbs,
    roll_prayer,
    sacrifice_piety,
)
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, all_materials, create_effect, forge_equipment
from classes.save_manager import FEATURES_SAVE_VERSION, SAVE_VERSION, SaveManager, migrate_features

ENTER = 10
ESC = 27


class FixedRng(random.Random):
    """``random()`` always returns ``value``: fixes every weighted choice and chance roll."""

    def __init__(self, value: float) -> None:
        super().__init__(0)
        self.value = value

    def random(self) -> float:
        return self.value


class Rolls(random.Random):
    """``random()`` returns the given values in order."""

    def __new__(cls, *values: float) -> 'Rolls':
        # Python 3.10's Random.__new__ takes at most one argument, so pass none.
        return super().__new__(cls)

    def __init__(self, *values: float) -> None:
        super().__init__(0)
        self.values = list(values)

    def random(self) -> float:
        return self.values.pop(0)


def _raw() -> dict[str, Any]:
    with open(ft.FEATURES_PATH) as f:
        data: dict[str, Any] = json.load(f)
    return data


def _sword(enchantment: int = 0) -> Equipment:
    template = next(e for e in all_equipment if e.slot == 'weapon')
    item = forge_equipment(template, all_materials[2], enchant=False)
    item.enchantment = enchantment
    return item


def _on_feature(game: Game, tile: str) -> tuple[int, int]:
    game.allow_enemy_spawning = False
    x, y = game.player.x, game.player.y
    game.map[y][x] = tile
    return x, y


# ----------------------------------------------------------------------
# Data
# ----------------------------------------------------------------------

class TestLoading:
    def test_real_data_loads(self) -> None:
        cfg = load_features()
        assert cfg.altar.blessings and cfg.altar.curses
        assert cfg.fountain.effects
        assert cfg.forge.failures
        assert cfg.herb_bush.herbs

    def test_unknown_effect_raises(self) -> None:
        data = _raw()
        data['fountain']['effects'].append({'effect': 'explode', 'weight': 1})
        with pytest.raises(ValueError):
            parse_features(data)

    def test_unknown_forge_failure_raises(self) -> None:
        data = _raw()
        data['forge']['failures'] = [{'effect': 'heal', 'weight': 1}]
        with pytest.raises(ValueError):
            parse_features(data)

    def test_drain_needs_a_stat(self) -> None:
        data = _raw()
        data['altar']['curses'] = [{'effect': 'drain', 'value': 1}]
        with pytest.raises(ValueError):
            parse_features(data)

    def test_empty_table_raises(self) -> None:
        data = _raw()
        data['altar']['blessings'] = []
        with pytest.raises(ValueError):
            parse_features(data)

    def test_bad_fountain_uses_raise(self) -> None:
        data = _raw()
        data['fountain']['uses_min'] = 3
        data['fountain']['uses_max'] = 2
        with pytest.raises(ValueError):
            parse_features(data)

    def test_every_herb_is_a_herb_consumable(self) -> None:
        names = {c.name: c for c in all_consumables}
        for herb, _ in FEATURES.herb_bush.herbs:
            assert herb in names
            assert names[herb].material_type == 'herb'

    def test_entity_effects_are_known_consumable_effects(self) -> None:
        player = Game.create_minimal(24, 80, MagicMock(getmaxyx=MagicMock(return_value=(24, 80)))).player
        for effect in ENTITY_EFFECTS:
            assert not str(create_effect(effect, 1, 1)(player)).startswith("Unknown effect")


# ----------------------------------------------------------------------
# Pure rules
# ----------------------------------------------------------------------

class TestRules:
    def test_feature_kind(self) -> None:
        assert feature_kind('A', False) == 'altar'
        assert feature_kind('~', False) == 'fountain'
        assert feature_kind('f', False) == 'forge'
        assert feature_kind('b', False) == 'herb_bush'
        assert feature_kind('.', False) is None
        assert feature_kind('~', True) is None  # town water

    def test_new_state_uses(self) -> None:
        assert new_feature_state('altar').uses_left == FEATURES.altar.prayers
        assert new_feature_state('forge').uses_left == FEATURES.forge.uses
        assert new_feature_state('herb_bush').uses_left == 1
        for seed in range(20):
            uses = new_feature_state('fountain', rng=random.Random(seed)).uses_left
            assert FEATURES.fountain.uses_min <= uses <= FEATURES.fountain.uses_max
        with pytest.raises(ValueError):
            new_feature_state('throne')

    def test_choose_outcome_follows_weights(self) -> None:
        table = (Outcome('nothing', 1), Outcome('gold', 3))
        assert choose_outcome(table, FixedRng(0.0)).effect == 'nothing'
        assert choose_outcome(table, FixedRng(0.3)).effect == 'gold'
        rng = random.Random(5)
        picks = [choose_outcome(table, rng).effect for _ in range(2000)]
        assert 0.65 < picks.count('gold') / 2000 < 0.85

    def test_piety_raises_blessing_chance(self) -> None:
        altar = FEATURES.altar
        assert prayer_weights(0, altar) == (altar.blessing_weight, altar.curse_weight)
        assert blessing_chance(5, altar) > blessing_chance(0, altar)
        assert blessing_chance(-3, altar) == blessing_chance(0, altar)

    def test_roll_prayer_uses_the_right_table(self) -> None:
        altar = FEATURES.altar
        blessed, outcome = roll_prayer(0, altar, FixedRng(0.0))
        assert blessed and outcome in altar.blessings
        blessed, outcome = roll_prayer(0, altar, FixedRng(0.99))
        assert not blessed and outcome in altar.curses

    def test_sacrifice_piety(self) -> None:
        altar = FEATURES.altar
        cheap = Item("Rock", None, gold_value=0)
        rich = Item("Crown", None, gold_value=10_000)
        mid = Item("Ring", None, gold_value=altar.sacrifice_gold_per_piety)
        arrow = Item("Arrow", None, gold_value=1)
        assert sacrifice_piety(cheap, altar) == altar.sacrifice_piety
        assert sacrifice_piety(arrow, altar) == altar.sacrifice_piety
        assert sacrifice_piety(mid, altar) == altar.sacrifice_piety + 1
        assert sacrifice_piety(rich, altar) == altar.max_sacrifice_piety

    def test_forge_cost_and_risk_rise_with_enchantment(self) -> None:
        forge = FEATURES.forge
        assert forge_cost(_sword(0), forge) == forge.base_cost
        assert forge_cost(_sword(2), forge) == forge.base_cost + 2 * forge.cost_per_enchantment
        assert forge_cost(_sword(-2), forge) == forge.base_cost
        assert forge_fail_chance(_sword(2), forge) > forge_fail_chance(_sword(0), forge)
        assert forge_fail_chance(_sword(100), forge) == forge.max_fail
        assert can_forge(_sword(forge.max_enchantment - 1), forge)
        assert not can_forge(_sword(forge.max_enchantment), forge)

    def test_roll_forge_success(self) -> None:
        sword = _sword(1)
        sword.enchant_known = False
        assert roll_forge(sword, FEATURES.forge, FixedRng(0.99)) is None
        assert sword.enchantment == 2
        assert sword.enchant_known

    def test_roll_forge_failures(self) -> None:
        forge = FEATURES.forge
        total = sum(o.weight for o in forge.failures)
        start = 0.0
        for row in forge.failures:
            # First roll fails the check, second lands in the middle of this failure row.
            target = (start + row.weight / 2) / total
            start += row.weight
            sword = _sword(0)
            result = roll_forge(sword, forge, Rolls(0.0, target))
            assert result is not None and result.effect == row.effect
            if row.effect == 'lower':
                assert sword.enchantment == -max(1, int(row.value))
            elif row.effect == 'curse':
                assert sword.cursed and sword.curse_known
            else:
                assert sword.enchantment == 0 and not sword.cursed

    def test_roll_herbs(self) -> None:
        bush = FEATURES.herb_bush
        names = {n for n, _ in bush.herbs}
        for seed in range(20):
            herbs = roll_herbs(bush, random.Random(seed))
            assert bush.count_min <= len(herbs) <= bush.count_max
            assert set(herbs) <= names

    def test_make_consumable(self) -> None:
        herb = make_consumable("Kingsfoil")
        assert herb is not None and herb.effect_type == 'heal' and herb.effect is not None
        assert make_consumable("No Such Thing") is None

    def test_state_list_round_trip(self) -> None:
        states = {(3, 4): FeatureState('fountain', 2), (1, 1): FeatureState('altar', 0)}
        assert feature_states_from_list(feature_states_to_list(states)) == states
        with pytest.raises(ValueError):
            feature_states_from_list([{'x': 1, 'y': 1, 'kind': 'throne', 'uses_left': 1}])


# ----------------------------------------------------------------------
# Outcomes applied to a game
# ----------------------------------------------------------------------

class TestApplyOutcome:
    def test_heal(self, minimal_game: Game) -> None:
        minimal_game.player.health = 1
        msg = apply_outcome(minimal_game, Outcome('heal', 1, value=10, message="Ahh."))
        assert minimal_game.player.health == 11
        assert msg.startswith("Ahh.")

    def test_nothing(self, minimal_game: Game) -> None:
        assert apply_outcome(minimal_game, Outcome('nothing', 1, message="Cool.")) == "Cool."

    def test_gold_and_lose_gold(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.money = 0
        apply_outcome(minimal_game, Outcome('gold', 1, value=40), random.Random(1))
        assert 20 <= p.money <= 40
        p.money = 10
        apply_outcome(minimal_game, Outcome('lose_gold', 1, value=50), random.Random(1))
        assert p.money == 0

    def test_enchant_and_curse_worn(self, minimal_game: Game) -> None:
        worn = [s['item'] for s in minimal_game.player.equipment.values() if s['item'] is not None]
        assert worn
        before = sum(i.enchantment for i in worn)
        apply_outcome(minimal_game, Outcome('enchant_worn', 1, value=1))
        assert sum(i.enchantment for i in worn) == before + 1
        apply_outcome(minimal_game, Outcome('curse_worn', 1))
        assert any(i.cursed and i.curse_known for i in worn)

    def test_identify_all(self, minimal_game: Game) -> None:
        potion = next(c for c in all_consumables if c.material_type == 'potion')
        minimal_game.player.add_item(potion)
        assert not minimal_game.identification.is_kind_known(potion)
        apply_outcome(minimal_game, Outcome('identify_all', 1))
        assert minimal_game.identification.is_kind_known(potion)

    def test_drain(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.strength = 10
        apply_outcome(minimal_game, Outcome('drain', 1, value=2, stat='strength'))
        assert p.strength == 8
        p.strength = 1
        apply_outcome(minimal_game, Outcome('drain', 1, value=2, stat='strength'))
        assert p.strength == 1

    def test_willpower_can_resist_drain(self, minimal_game: Game) -> None:
        p = minimal_game.player
        p.strength = 10
        p.willpower = 25  # 60 % to resist
        rng = MagicMock()
        rng.random.return_value = 0.59
        message = apply_outcome(minimal_game, Outcome('drain', 1, value=2, stat='strength'), rng)
        assert p.strength == 10
        assert "resist" in message
        rng.random.return_value = 0.61
        apply_outcome(minimal_game, Outcome('drain', 1, value=2, stat='strength'), rng)
        assert p.strength == 8

    def test_summon_puts_awake_monster_next_to_player(self, minimal_game: Game) -> None:
        minimal_game.enemies = []
        msg = apply_outcome(minimal_game, Outcome('summon', 1, value=1))
        assert len(minimal_game.enemies) == 1
        enemy = minimal_game.enemies[0]
        assert max(abs(enemy.x - minimal_game.player.x), abs(enemy.y - minimal_game.player.y)) == 1
        assert enemy.ai_state.state == 'alert'
        assert "appears" in msg


# ----------------------------------------------------------------------
# Using features in a game
# ----------------------------------------------------------------------

class TestFountain:
    def test_quaff_until_dry(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, '~')
        minimal_game.features[(x, y)] = FeatureState('fountain', 2)
        minimal_game.pickup_item()
        assert minimal_game.features[(x, y)].uses_left == 1
        assert any(line.startswith("You drink from the fountain.") for line in minimal_game.messages)
        minimal_game.pickup_item()
        assert minimal_game.map[y][x] == FEATURES.fountain.spent_tile
        assert (x, y) not in minimal_game.features
        assert FEATURES.fountain.spent_message in minimal_game.messages
        minimal_game.pickup_item()
        assert minimal_game.messages[-1] == "There's nothing here to pick up."

    def test_first_use_creates_state(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, '~')
        run_rng.seed(3)
        minimal_game.pickup_item()
        if minimal_game.map[y][x] == '~':
            assert minimal_game.features[(x, y)].uses_left < FEATURES.fountain.uses_max

    def test_takes_a_turn(self, minimal_game: Game) -> None:
        _on_feature(minimal_game, '~')
        turn = minimal_game.turn_count
        minimal_game.pickup_item()
        assert minimal_game.turn_count == turn + 1

    def test_town_water_is_not_a_fountain(self, minimal_game: Game) -> None:
        _on_feature(minimal_game, '~')
        minimal_game.in_town = True
        minimal_game.pickup_item()
        assert minimal_game.messages[-1] == "There's nothing here to pick up."


class TestHerbBush:
    def test_gather_once(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'b')
        herb_names = {n for n, _ in FEATURES.herb_bush.herbs}
        before = sum(n for i, n in minimal_game.player.inventory.items() if i.name in herb_names)
        minimal_game.pickup_item()
        after = sum(n for i, n in minimal_game.player.inventory.items() if i.name in herb_names)
        assert FEATURES.herb_bush.count_min <= after - before <= FEATURES.herb_bush.count_max
        assert minimal_game.map[y][x] == FEATURES.herb_bush.spent_tile
        assert minimal_game.messages[-1].startswith("You gather")
        minimal_game.pickup_item()
        assert minimal_game.messages[-1] == "There's nothing here to pick up."

    def test_item_on_the_tile_is_picked_up_first(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'b')
        rock = Item("Rock", None)
        rock.x, rock.y = x, y
        minimal_game.items.append(rock)
        minimal_game.pickup_item()
        assert minimal_game.map[y][x] == 'b'
        assert rock in minimal_game.player.inventory


class TestAltar:
    def test_comma_opens_menu_and_escape_closes(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'A')
        minimal_game.pickup_item()
        assert minimal_game.feature_menu == FeatureMenu('altar', x, y)
        turn = minimal_game.turn_count
        minimal_game.handle_input(ESC)
        assert minimal_game.feature_menu is None
        assert minimal_game.turn_count == turn

    def test_pray_uses_up_prayers_and_piety(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        x, y = _on_feature(minimal_game, 'A')
        def quiet(table: Any, rng: Any = None) -> Outcome:
            return Outcome('nothing', 1)

        monkeypatch.setattr(ft, 'choose_outcome', quiet)
        minimal_game.piety = 5
        for _ in range(FEATURES.altar.prayers):
            minimal_game.pickup_item()
            minimal_game.handle_input(ENTER)
            assert minimal_game.feature_menu is None
        assert minimal_game.features[(x, y)].uses_left == 0
        assert minimal_game.piety == max(0, 5 - FEATURES.altar.prayers * FEATURES.altar.piety_per_prayer)
        turn = minimal_game.turn_count
        minimal_game.pickup_item()
        minimal_game.handle_input(ENTER)
        assert minimal_game.messages[-1] == "You pray, but the altar is silent."
        assert minimal_game.turn_count == turn

    def test_prayer_messages(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'A')
        minimal_game.player.health = 1
        ft.pray(minimal_game, x, y, FixedRng(0.0))  # blessing, first row (heal)
        assert "The gods are pleased." in minimal_game.messages[-1]
        assert minimal_game.player.health == minimal_game.player.max_health

    def test_sacrifice_reveals_and_raises_piety(self, minimal_game: Game) -> None:
        _on_feature(minimal_game, 'A')
        p = minimal_game.player
        p.inventory.clear()
        potion = next(c for c in all_consumables if c.material_type == 'potion')
        p.add_item(potion, 2)
        hidden = minimal_game.item_name(potion)
        minimal_game.pickup_item()
        assert feature_menu_items(minimal_game) == [(potion, 2)]
        minimal_game.handle_input(ord('a'))
        assert p.inventory[potion] == 1
        assert minimal_game.identification.is_kind_known(potion)
        assert minimal_game.piety == sacrifice_piety(potion, FEATURES.altar)
        assert f"You sacrifice the {hidden}. It was" in minimal_game.messages[-1]

    def test_piety_is_capped(self, minimal_game: Game) -> None:
        _on_feature(minimal_game, 'A')
        minimal_game.piety = FEATURES.altar.max_piety
        rock = Item("Rock", None, gold_value=10_000)
        minimal_game.player.add_item(rock)
        ft.sacrifice(minimal_game, rock)
        assert minimal_game.piety == FEATURES.altar.max_piety
        assert "indifferent" in minimal_game.messages[-1]

    def test_artifacts_cannot_be_sacrificed(self, minimal_game: Game) -> None:
        from classes.item_loader import all_artifacts
        _on_feature(minimal_game, 'A')
        minimal_game.player.add_item(all_artifacts[0])
        minimal_game.pickup_item()
        assert all(i is not all_artifacts[0] for i, _ in feature_menu_items(minimal_game))


class TestForge:
    def test_menu_lists_worn_gear_with_cost(self, minimal_game: Game) -> None:
        _on_feature(minimal_game, 'f')
        minimal_game.pickup_item()
        assert minimal_game.feature_menu is not None and minimal_game.feature_menu.kind == 'forge'
        lines = feature_menu_lines(minimal_game)
        assert lines and "(worn)" in lines[0] and "gold" in lines[0] and "% risk" in lines[0]

    def test_not_enough_gold(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'f')
        sword = _sword(0)
        minimal_game.player.money = 0
        ft.forge_item(minimal_game, x, y, sword)
        assert sword.enchantment == 0
        assert "You need" in minimal_game.messages[-1]

    def test_success_through_menu(self, minimal_game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
        _on_feature(minimal_game, 'f')
        p = minimal_game.player
        p.inventory.clear()
        sword = _sword(0)
        p.add_item(sword)
        p.money = 1000
        monkeypatch.setattr(ft.random, 'random', lambda: 0.99)
        minimal_game.pickup_item()
        items = feature_menu_items(minimal_game)
        index = next(i for i, (item, _) in enumerate(items) if item is sword)
        minimal_game.handle_input(ord('a') + index)
        assert sword.enchantment == 1
        assert p.money == 1000 - FEATURES.forge.base_cost
        assert "rings true" in minimal_game.messages[-1]

    def test_failure_costs_gold(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'f')
        sword = _sword(0)
        minimal_game.player.money = 1000
        ft.forge_item(minimal_game, x, y, sword, FixedRng(0.0))  # fails, first failure row
        assert minimal_game.player.money == 1000 - FEATURES.forge.base_cost
        assert sword.enchantment <= 0

    def test_forge_goes_cold(self, minimal_game: Game) -> None:
        x, y = _on_feature(minimal_game, 'f')
        minimal_game.player.money = 100_000
        sword = _sword(0)
        for _ in range(FEATURES.forge.uses):
            ft.forge_item(minimal_game, x, y, sword, FixedRng(0.99))
        assert minimal_game.features[(x, y)].uses_left == 0
        money = minimal_game.player.money
        ft.forge_item(minimal_game, x, y, sword, FixedRng(0.99))
        assert minimal_game.player.money == money
        minimal_game.pickup_item()
        assert minimal_game.feature_menu is None
        assert minimal_game.messages[-1].startswith("The forge has gone cold.")

    def test_maxed_item_not_offered(self, minimal_game: Game) -> None:
        _on_feature(minimal_game, 'f')
        sword = _sword(FEATURES.forge.max_enchantment)
        minimal_game.player.add_item(sword)
        assert all(i is not sword for i, _ in feature_menu_items(minimal_game, FeatureMenu('forge', 0, 0)))


class TestAnnounce:
    def test_stepping_on_a_feature_says_so(self, minimal_game: Game) -> None:
        minimal_game.allow_enemy_spawning = False
        x, y = minimal_game.player.x + 1, minimal_game.player.y
        minimal_game.map[y][x] = 'A'
        minimal_game.player_move_or_attack(1, 0)
        assert (minimal_game.player.x, minimal_game.player.y) == (x, y)
        assert any("altar" in m for m in minimal_game.messages[-3:])

    def test_draw_feature_menu(self, minimal_game: Game, mock_stdscr: MagicMock) -> None:
        _on_feature(minimal_game, 'f')
        minimal_game.pickup_item()
        with patch('curses.color_pair', return_value=0):
            minimal_game.renderer.draw_feature_menu(mock_stdscr)
        assert mock_stdscr.addstr.called


# ----------------------------------------------------------------------
# Persistence
# ----------------------------------------------------------------------

def _dungeon_game(mock_stdscr: MagicMock) -> Game:
    run_rng.seed(4321)
    game = Game.create_minimal(24, 80, mock_stdscr)
    game.in_town = False
    game.dungeon_level = 1
    game._generate_random_level()  # type: ignore[reportPrivateUsage]
    return game


class TestPersistence:
    def test_level_change_keeps_feature_state(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.features[(5, 5)] = FeatureState('fountain', 1)
        game.next_level()
        assert game.features == {}
        assert game.level_cache[(game.dungeon_id, 1)].features == {(5, 5): FeatureState('fountain', 1)}
        game.previous_level()
        assert game.features == {(5, 5): FeatureState('fountain', 1)}

    def test_town_trip_keeps_feature_state(self, mock_stdscr: MagicMock) -> None:
        game = _dungeon_game(mock_stdscr)
        game.features[(2, 3)] = FeatureState('altar', 0)
        game.return_to_town()
        assert game.features == {}
        game.enter_dungeon()
        assert game.features == {(2, 3): FeatureState('altar', 0)}

    def test_save_round_trip(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = _dungeon_game(mock_stdscr)
        game.save_manager = SaveManager(save_dir=str(tmp_path))
        game.features[(5, 5)] = FeatureState('forge', 1)
        game.next_level()
        game.features[(7, 8)] = FeatureState('altar', 0)
        game.features[(9, 2)] = FeatureState('fountain', 2)
        game.piety = 4
        current = copy.deepcopy(game.features)
        cached = copy.deepcopy(game.level_cache[(game.dungeon_id, 1)].features)
        game.save_manager.save_game(game, 1)
        data = json.loads((tmp_path / "save_1.json").read_text())
        assert data['version'] == SAVE_VERSION
        assert tuple(map(int, SAVE_VERSION.split('.'))) >= tuple(map(int, FEATURES_SAVE_VERSION.split('.')))

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        assert loaded.features == current
        assert loaded.level_cache[(loaded.dungeon_id, 1)].features == cached
        assert loaded.piety == 4
        assert loaded.feature_menu is None

    def test_old_save_loads_with_default_state(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = _dungeon_game(mock_stdscr)
        game.save_manager = SaveManager(save_dir=str(tmp_path))
        game.features[(5, 5)] = FeatureState('forge', 1)
        game.next_level()
        game.features[(1, 1)] = FeatureState('altar', 0)
        game.piety = 3
        game.save_manager.save_game(game, 1)
        path = tmp_path / "save_1.json"
        data = json.loads(path.read_text())
        data['version'] = '2.4'
        del data['features']
        del data['piety']
        for entry in data['level_cache']:
            del entry['features']
        path.write_text(json.dumps(data))

        loaded = Game.create_minimal(24, 80, mock_stdscr)
        loaded.piety = 9
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        assert loaded.features == {}
        assert loaded.piety == 0
        assert loaded.level_cache[(loaded.dungeon_id, 1)].features == {}
        assert loaded.map == game.map


class TestMigrateFeatures:
    def test_old_version_gets_defaults(self) -> None:
        data: dict[str, Any] = {'version': '2.4', 'level_cache': [{'depth': 1}], 'features': [{'x': 1}]}
        migrate_features(data)
        assert data['features'] == [] and data['piety'] == 0
        assert data['level_cache'][0]['features'] == []

    def test_missing_key_gets_defaults(self) -> None:
        data: dict[str, Any] = {'version': '2.6'}
        migrate_features(data)
        assert data['features'] == [] and data['piety'] == 0

    def test_current_version_kept(self) -> None:
        entry = {'x': 1, 'y': 2, 'kind': 'altar', 'uses_left': 0}
        data: dict[str, Any] = {'version': '2.6', 'features': [entry], 'piety': 2, 'level_cache': []}
        migrate_features(data)
        assert data['features'] == [entry] and data['piety'] == 2

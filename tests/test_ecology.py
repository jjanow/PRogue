"""Monster ecology (chunk 19): doors per flag, item pickup and use, pack alarms, stair escape
and stair arrivals, and the save format for what monsters carry."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes.ecs import ARCHETYPE_FLAGS, MONSTER_FLAGS
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import create_effect
from classes.monster_loader import MonsterTemplate, all_monsters, find_template
from classes.save_manager import (
    ECOLOGY_SAVE_VERSION, SAVE_VERSION, SaveManager, migrate_ecology,
)
from classes.systems.ai_system import AISystem, PACK_ALERT_RADIUS


def _monster(x: int, y: int, name: str = 'Goblin', health: float = 30, flags: set[str] | None = None) -> Entity:
    e = Entity(x, y, 'g', name, float(health), 0, 0)
    e.strength = e.dexterity = e.constitution = 5
    e.abilities.flags = set(flags or ())
    return e


def _potion(value: int = 20) -> Item:
    return Item("Health Potion", create_effect('heal', value, None), value=value,
                effect_type='heal', material_type='potion')


def _armour(slot: str = 'helmet', enchantment: int = 2) -> Equipment:
    piece = Equipment(f"Test {slot}", slot, 'head', 0)
    piece.enchantment = enchantment
    return piece


def _place(game: Game, item: Item, x: int, y: int) -> Item:
    item.x, item.y = x, y
    game.items.append(item)
    return item


# ---------------------------------------------------------------------------
# Flags
# ---------------------------------------------------------------------------

class TestFlags(unittest.TestCase):
    def test_new_flags_are_known(self) -> None:
        self.assertIn('opens_doors', MONSTER_FLAGS)
        self.assertIn('uses_items', MONSTER_FLAGS)
        for flags in ARCHETYPE_FLAGS.values():
            self.assertLessEqual(flags, MONSTER_FLAGS)

    def test_archetype_defaults(self) -> None:
        human = MonsterTemplate('H', 0, 0, [], 1, 'humanoid')
        beast = MonsterTemplate('B', 0, 0, [], 1, 'animal')
        dead = MonsterTemplate('U', 0, 0, [], 1, 'undead')
        self.assertTrue({'opens_doors', 'uses_items'} <= human.abilities.flags)
        self.assertEqual(set(), beast.abilities.flags & {'opens_doors', 'uses_items'})
        self.assertIn('opens_doors', dead.abilities.flags)
        self.assertNotIn('uses_items', dead.abilities.flags)

    def test_loaded_monsters(self) -> None:
        for m in all_monsters:
            if m.archetype == 'animal':
                self.assertNotIn('opens_doors', m.abilities.flags, m.name)
            if m.archetype == 'humanoid':
                self.assertIn('uses_items', m.abilities.flags, m.name)
        drider = find_template('Drider')
        assert drider is not None
        self.assertIn('opens_doors', drider.abilities.flags)
        self.assertIsNone(find_template('No Such Monster'))


# ---------------------------------------------------------------------------
# Doors
# ---------------------------------------------------------------------------

def _door_between(game: Game) -> tuple[int, int]:
    """Wall off column 7 of the minimal room except a closed door at (7, 4)."""
    for y in range(2, 7):
        game.map[y][7] = '#'
    game.map[4][7] = '+'
    game.invalidate_flow_field()
    return 7, 4


class TestDoors:
    def test_opener_opens_the_door(self, minimal_game: Game) -> None:
        _door_between(minimal_game)
        enemy = _monster(8, 4, flags={'opens_doors'})
        enemy.ai_state.state = 'alert'
        minimal_game.enemies.append(enemy)
        AISystem().run_action(enemy, minimal_game)
        assert minimal_game.map[4][7] == '/'

    def test_non_opener_treats_door_as_wall(self, minimal_game: Game) -> None:
        _door_between(minimal_game)
        enemy = _monster(8, 4, name='Wolf')
        enemy.ai_state.state = 'alert'
        minimal_game.enemies.append(enemy)
        assert minimal_game.get_flow_next_step(enemy) is None
        for _ in range(5):
            AISystem().run_action(enemy, minimal_game)
        assert minimal_game.map[4][7] == '+'
        assert enemy.x >= 8

    def test_non_opener_walks_through_open_door(self, minimal_game: Game) -> None:
        _door_between(minimal_game)
        minimal_game.map[4][7] = '/'
        minimal_game.invalidate_flow_field()
        enemy = _monster(8, 4, name='Wolf')
        assert minimal_game.get_flow_next_step(enemy) == (7, 4)

    def test_locked_door_closed_to_openers(self, minimal_game: Game) -> None:
        _door_between(minimal_game)
        minimal_game.locked_doors = {(7, 4)}
        minimal_game.invalidate_flow_field()
        enemy = _monster(8, 4, flags={'opens_doors'})
        assert minimal_game.get_flow_next_step(enemy) is None

    def test_invalidate_clears_both_fields(self, minimal_game: Game) -> None:
        minimal_game.get_flow_field()
        minimal_game.get_flow_field(doors=False)
        minimal_game.invalidate_flow_field()
        assert minimal_game._flow_field is None  # pyright: ignore[reportPrivateUsage]
        assert minimal_game._doorless_flow_field is None  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------

class TestMonsterItems(unittest.TestCase):
    def test_wants_healing_potion_and_better_armour(self) -> None:
        e = _monster(0, 0, flags={'uses_items'})
        self.assertTrue(e.monster_wants(_potion()))
        self.assertFalse(e.monster_wants(Item("Rat Tail", None)))
        self.assertTrue(e.monster_wants(_armour(enchantment=2)))
        weapon = Equipment("Sword", 'weapon', 'hands', 5)
        self.assertFalse(e.monster_wants(weapon))
        e.monster_take(_armour(enchantment=3))
        self.assertFalse(e.monster_wants(_armour(enchantment=2)))
        self.assertTrue(e.monster_wants(_armour(enchantment=4)))

    def test_take_armour_wears_it_and_keeps_the_old(self) -> None:
        e = _monster(0, 0)
        before = e.defense
        old = _armour(enchantment=1)
        self.assertIsNone(e.monster_take(old))
        self.assertAlmostEqual(e.defense, before + 1)
        new = _armour(enchantment=3)
        self.assertIs(e.monster_take(new), old)
        self.assertIn(old, e.inventory)
        self.assertAlmostEqual(e.defense, before + 3)

    def test_carried_items_empties_and_splits_stacks(self) -> None:
        e = _monster(0, 0)
        e.monster_take(_armour())
        e.monster_take(_potion())
        e.monster_take(_potion())
        dropped = e.carried_items()
        self.assertEqual(3, len(dropped))
        self.assertEqual(2, sum(1 for i in dropped if i.name == "Health Potion"))
        self.assertEqual(0, len(e.inventory))
        self.assertTrue(all(slot['item'] is None for slot in e.equipment.values()))

    def test_healing_potion_strongest_first(self) -> None:
        e = _monster(0, 0)
        self.assertIsNone(e.healing_potion())
        e.monster_take(_potion(10))
        strong = Item("Greater Health Potion", create_effect('heal', 60, None), value=60,
                      effect_type='heal', material_type='potion')
        e.monster_take(strong)
        self.assertIs(e.healing_potion(), strong)


class TestItemAI:
    def test_idle_user_picks_up_potion_underfoot(self, minimal_game: Game) -> None:
        enemy = _monster(9, 5, flags={'uses_items'})
        enemy.perception = 1  # does not spot the player
        minimal_game.enemies.append(enemy)
        potion = _place(minimal_game, _potion(), 9, 5)
        with patch('classes.systems.ai_system.random.random', return_value=0.0):
            AISystem().run_action(enemy, minimal_game)
        assert potion not in minimal_game.items
        assert potion in enemy.inventory

    def test_idle_user_puts_on_armour(self, minimal_game: Game) -> None:
        enemy = _monster(9, 5, flags={'uses_items'})
        enemy.perception = 1
        minimal_game.enemies.append(enemy)
        helm = _place(minimal_game, _armour(), 9, 5)
        with patch('classes.systems.ai_system.random.random', return_value=0.0):
            AISystem().run_action(enemy, minimal_game)
        assert any(slot['item'] is helm for slot in enemy.equipment.values())

    def test_idle_user_walks_to_seen_item(self, minimal_game: Game) -> None:
        enemy = _monster(10, 6, flags={'uses_items'})
        enemy.perception = 1
        minimal_game.enemies.append(enemy)
        _place(minimal_game, _potion(), 8, 6)
        AISystem().run_action(enemy, minimal_game)
        assert (enemy.x, enemy.y) == (9, 6)

    def test_animal_ignores_items(self, minimal_game: Game) -> None:
        enemy = _monster(9, 5, name='Wolf')
        enemy.perception = 1
        minimal_game.enemies.append(enemy)
        potion = _place(minimal_game, _potion(), 9, 5)
        with patch('classes.systems.ai_system.random.random', return_value=0.0):
            AISystem().run_action(enemy, minimal_game)
        assert potion in minimal_game.items

    def test_hurt_user_drinks_potion(self, minimal_game: Game) -> None:
        enemy = _monster(9, 5, health=40, flags={'uses_items'})
        enemy.health = 5
        enemy.monster_take(_potion(20))
        enemy.ai_state.state = 'alert'
        minimal_game.enemies.append(enemy)
        with patch('classes.systems.ai_system.random.random', return_value=0.0):
            AISystem().run_action(enemy, minimal_game)
        assert enemy.health == 25
        assert enemy.healing_potion() is None

    def test_healthy_user_keeps_potion(self, minimal_game: Game) -> None:
        enemy = _monster(9, 5, health=40, flags={'uses_items'})
        enemy.monster_take(_potion(20))
        enemy.ai_state.state = 'alert'
        minimal_game.enemies.append(enemy)
        with patch('classes.systems.ai_system.random.random', return_value=0.0):
            AISystem().run_action(enemy, minimal_game)
        assert enemy.healing_potion() is not None

    def test_carried_items_drop_on_death(self, minimal_game: Game) -> None:
        enemy = _monster(6, 4, health=1, flags={'uses_items'})
        helm = _armour()
        enemy.monster_take(helm)
        enemy.monster_take(_potion())
        minimal_game.enemies.append(enemy)
        minimal_game._enemy_defeated(minimal_game.player, enemy)  # pyright: ignore[reportPrivateUsage]
        here = [i for i in minimal_game.items if (i.x, i.y) == (6, 4)]
        assert helm in here
        assert any(i.name == "Health Potion" for i in here)

    def test_drop_carried_on_friendly_fire_death(self, minimal_game: Game) -> None:
        enemy = _monster(6, 4)
        enemy.monster_take(_potion())
        minimal_game.drop_carried(enemy)
        assert any(i.name == "Health Potion" and (i.x, i.y) == (6, 4) for i in minimal_game.items)


# ---------------------------------------------------------------------------
# Packs
# ---------------------------------------------------------------------------

class TestPackAlert:
    def test_alarm_chains_through_the_pack(self, minimal_game: Game) -> None:
        # A row of wolves each within PACK_ALERT_RADIUS of the next, the far end out of the
        # first one's reach: the alarm passes along the chain.
        minimal_game.map = [['.'] * 40 for _ in range(10)]
        minimal_game.width, minimal_game.height = 40, 10
        minimal_game.visible = [[False] * 40 for _ in range(10)]
        wolves = [_monster(2 + i * PACK_ALERT_RADIUS, 8, name='Wolf', flags={'pack'}) for i in range(4)]
        for w in wolves:
            w.ai_state.state = 'asleep'
            minimal_game.enemies.append(w)
        wolves[0].ai_state.state = 'idle'
        AISystem()._become_alert(wolves[0], minimal_game)  # pyright: ignore[reportPrivateUsage]
        assert all(w.ai_state.state == 'alert' for w in wolves)

    def test_alert_member_seeing_player_alerts_idle_mates(self, minimal_game: Game) -> None:
        hunter = _monster(8, 4, name='Wolf', flags={'pack'})
        hunter.ai_state.state = 'alert'
        late = _monster(10, 6, name='Wolf', flags={'pack'})
        late.ai_state.state = 'idle'
        other = _monster(11, 2, name='Goblin', flags={'pack'})
        other.ai_state.state = 'idle'
        minimal_game.enemies.extend([hunter, late, other])
        AISystem().run_action(hunter, minimal_game)
        assert late.ai_state.state == 'alert'
        assert other.ai_state.state == 'idle'  # not the same pack


# ---------------------------------------------------------------------------
# Stairs
# ---------------------------------------------------------------------------

class TestStairEscape:
    def test_fleeing_monster_on_stair_leaves(self, minimal_game: Game) -> None:
        minimal_game.map[4][10] = '>'
        enemy = _monster(10, 4)
        enemy.ai_state.state = 'fleeing'
        enemy.ai_state.flee_turns = 5
        minimal_game.enemies.append(enemy)
        AISystem().run_action(enemy, minimal_game)
        assert enemy not in minimal_game.enemies

    def test_fleeing_monster_heads_for_stair(self, minimal_game: Game) -> None:
        minimal_game.map[4][10] = '>'
        enemy = _monster(8, 4)
        enemy.ai_state.state = 'fleeing'
        enemy.ai_state.flee_turns = 5
        minimal_game.enemies.append(enemy)
        AISystem().run_action(enemy, minimal_game)
        assert (enemy.x, enemy.y) in {(9, 3), (9, 4), (9, 5)}

    def test_no_escape_past_the_player(self, minimal_game: Game) -> None:
        # The stair is behind the player: the monster flees the other way.
        minimal_game.map[3][3] = '<'
        enemy = _monster(7, 4)
        enemy.ai_state.state = 'fleeing'
        enemy.ai_state.flee_turns = 5
        minimal_game.enemies.append(enemy)
        AISystem().run_action(enemy, minimal_game)
        assert enemy.x >= 7

    def test_quest_carrier_never_leaves(self, minimal_game: Game) -> None:
        minimal_game.map[4][10] = '>'
        enemy = _monster(10, 4)
        enemy.guaranteed_loot = ['Crown']
        enemy.ai_state.state = 'fleeing'
        enemy.ai_state.flee_turns = 5
        minimal_game.enemies.append(enemy)
        AISystem().run_action(enemy, minimal_game)
        assert enemy in minimal_game.enemies

    def test_escaped_fast_monster_acts_no_more(self, minimal_game: Game) -> None:
        minimal_game.map[4][10] = '>'
        enemy = _monster(10, 4)
        enemy.speed = 300
        enemy.ai_state.state = 'fleeing'
        enemy.ai_state.flee_turns = 5
        minimal_game.enemies = [enemy]
        with patch.object(AISystem, 'run_action', wraps=minimal_game.turn_system.ai_system.run_action) as run:
            minimal_game.turn_system._run_enemies(minimal_game)  # pyright: ignore[reportPrivateUsage]
        assert run.call_count == 1
        assert enemy not in minimal_game.enemies


class TestStairArrivals:
    def test_arrival_on_or_next_to_a_stair(self, minimal_game: Game) -> None:
        minimal_game.map[3][3] = '<'
        minimal_game.map[4][10] = '>'
        minimal_game.map[4][8] = '#'
        minimal_game.enemies = []
        minimal_game.spawn_from_stairs()
        assert minimal_game.enemies
        first = minimal_game.enemies[0]
        near = [
            max(abs(first.x - sx), abs(first.y - sy))
            for sx, sy in ((3, 3), (10, 4))
        ]
        assert min(near) <= 1
        assert (first.x, first.y) == (10, 4)
        assert first.ai_state.state == 'idle'

    def test_arrival_avoids_visible_stairs_with_stale_fov(self, minimal_game: Game) -> None:
        minimal_game.map[3][3] = '<'
        minimal_game.map[4][10] = '>'
        minimal_game.map[4][8] = '#'
        assert not any(map(any, minimal_game.visible))
        for _ in range(10):
            spot = minimal_game._stair_entry_spot()  # pyright: ignore[reportPrivateUsage]
            assert spot is not None
            assert max(abs(spot[0] - 10), abs(spot[1] - 4)) <= 1

    def test_falls_back_to_hidden_floor_when_stairs_are_visible(self, minimal_game: Game) -> None:
        minimal_game.stairs_x = minimal_game.stairs_y = None
        minimal_game.map[3][3] = '<'
        minimal_game.map[4][8] = '+'
        assert minimal_game._stair_entry_spot() is None  # pyright: ignore[reportPrivateUsage]
        minimal_game.spawn_from_stairs()
        assert minimal_game.enemies
        px, py = minimal_game.player.x, minimal_game.player.y
        assert all(not minimal_game.has_line_of_sight(px, py, e.x, e.y) for e in minimal_game.enemies)

    def test_skips_open_room_even_when_caches_show_no_visible_tiles(self, minimal_game: Game) -> None:
        assert not any(map(any, minimal_game.visible))
        minimal_game.spawn_from_stairs()
        assert not minimal_game.enemies

    def test_pack_mates_stay_behind_cover(self, minimal_game: Game) -> None:
        minimal_game.rooms = []
        for y in range(3, 6):
            minimal_game.map[y][12] = '.'
        minimal_game.map[4][9] = '#'
        minimal_game.stairs_x, minimal_game.stairs_y = 11, 4
        minimal_game.map[4][11] = '>'
        wolf = find_template('Wolf')
        assert wolf is not None
        with patch.object(Game, 'get_monster_template', return_value=wolf), \
                patch('classes.rng.randint', return_value=3):
            minimal_game.spawn_from_stairs()
        assert len(minimal_game.enemies) > 1
        assert all(e.y == 4 and e.x in (11, 12) for e in minimal_game.enemies)

    def test_turn_system_spawns_from_stairs(self, minimal_game: Game) -> None:
        minimal_game.turn_count = 99
        minimal_game.last_spawn_turn = 0
        with patch.object(Game, 'spawn_from_stairs') as spawn, \
                patch('classes.systems.turn_system.random.random', return_value=0.0):
            minimal_game.turn_system.process(minimal_game)
        spawn.assert_called_once()


# ---------------------------------------------------------------------------
# Saves
# ---------------------------------------------------------------------------

class TestEcologySaves:
    def test_version(self) -> None:
        assert ECOLOGY_SAVE_VERSION == '2.12'
        assert tuple(map(int, SAVE_VERSION.split('.'))) >= (2, 12)

    def test_round_trip_keeps_carried_items_and_flags(self, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        game = Game.create_minimal(24, 80, mock_stdscr)
        game.save_manager = SaveManager(str(tmp_path))
        enemy = _monster(3, 3, flags={'uses_items', 'opens_doors'})
        helm = _armour(enchantment=3)
        enemy.monster_take(helm)
        enemy.monster_take(_potion(20))
        game.enemies = [enemy]
        game.save_manager.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(str(tmp_path)).load_game(loaded, 1)
        (back,) = loaded.enemies
        assert {'uses_items', 'opens_doors'} <= back.abilities.flags
        worn = [s['item'] for s in back.equipment.values() if s['item'] is not None]
        assert len(worn) == 1 and worn[0].enchantment == 3
        potion = back.healing_potion()
        assert potion is not None and potion.effect is not None
        back.health = 1
        potion.effect(back)
        assert back.health == 21

    def test_migration_adds_template_flags(self) -> None:
        data: dict[str, Any] = {
            'version': '2.10',
            'game_state': {'enemies': [
                {'name': 'Goblin', 'abilities': {'flags': ['pack']}},
                {'name': 'Wolf', 'abilities': {'flags': ['pack']}},
                {'name': 'Unknown Thing'},
            ]},
            'level_cache': [{'enemies': [{'name': 'Zombie', 'abilities': {}}]}],
        }
        migrate_ecology(data)
        goblin, wolf, unknown = data['game_state']['enemies']
        assert goblin['abilities']['flags'] == ['opens_doors', 'pack', 'uses_items']
        assert wolf['abilities']['flags'] == ['pack']
        assert 'abilities' not in unknown
        assert data['level_cache'][0]['enemies'][0]['abilities']['flags'] == ['opens_doors']

    def test_migration_skips_current_saves(self) -> None:
        data: dict[str, Any] = {
            'version': ECOLOGY_SAVE_VERSION,
            'game_state': {'enemies': [{'name': 'Goblin', 'abilities': {}}]},
        }
        before = json.dumps(data)
        migrate_ecology(data)
        assert json.dumps(data) == before


if __name__ == '__main__':
    pytest.main([__file__])

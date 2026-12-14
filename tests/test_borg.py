"""The borg (classes/borg.py): Ctrl+B in the game, the bot of tools/simulate.py."""
from __future__ import annotations

from classes import rng as run_rng
from copy import copy
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import TestCase
from unittest.mock import MagicMock, patch

from classes import morgue
from classes.borg import MANA_RESERVE_CASTS, REST_MANA_TARGET, UNDER_FIRE_TURNS, Borg, chebyshev
from classes.entity import Entity
from classes.equipment_affixes import AFFIXES
from classes.game import Game
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, all_misc, create_artifact, forge_equipment, materials_for
from classes.keybindings_loader import load_keybindings
from classes.save_manager import BORG_SAVE_VERSION, SaveManager, migrate_borg
from classes.shop import SHOPKEEPER_TILE
from classes.traps import Trap
from tools import simulate


def _game(class_name: str = 'Warrior', seed: int = 4) -> Game:
    return simulate.make_game(class_name, seed)


def _potion(name: str = 'Healing Potion') -> Item:
    return Item(name, None, value=20, effect_type='heal', material_type='potion')


class TestRecentMagic(TestCase):
    def _item(self, game: Game, name: str, count: int = 1) -> Item:
        item = next(item for item in [*all_consumables, *all_misc] if item.name == name)
        game.identification.identify(item)
        game.player.add_item(item, count)
        return item

    def _arena(self) -> Game:
        game = Game.create_minimal(5, 14, None)
        game.player.x, game.player.y = 1, 2
        game.player.inventory.clear()
        game.allow_enemy_spawning = False
        game.map = [list('##############'), *[list('#............#') for _ in range(3)],
                    list('##############')]
        game.visible = [[True] * game.width for _ in range(game.height)]
        game.explored = [[False] * game.width for _ in range(game.height)]
        return game

    def test_recalls_to_safety_then_returns_to_the_same_dungeon_floor(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.next_level()
        site = game.dungeon_id
        game.player.inventory.clear()
        scroll = self._item(game, 'Scroll of Recall', 2)
        game.player.health = game.player.max_health * 0.2
        game.messages.append("The archer fires an arrow.")
        game.borg = bot = Borg(game)
        game.messages.append("The archer fires another arrow.")
        game.borg_turn()
        assert game.in_town
        assert game.last_dungeon_visit == (site, 2)
        assert game.player.inventory[scroll] == 1 and not bot.under_fire()
        game.player.health = game.player.max_health
        game.player.money = 0
        game.borg_turn()
        assert (game.dungeon_id, game.dungeon_level) == (site, 2)
        assert scroll not in game.player.inventory

    def test_recall_waits_for_a_destination_and_a_reason_to_leave(self) -> None:
        game = _game()
        scroll = self._item(game, 'Scroll of Recall')
        bot = Borg(game)
        assert not bot.recall_if_useful()
        game.enter_dungeon()
        assert not bot.recall_if_useful(threatened=True)
        assert game.player.inventory[scroll] == 1

    def test_returns_the_crown_to_win_after_recall(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.enemies.clear()
        crown = create_artifact('Crown of Millhaven')
        assert crown is not None
        game.player.add_item(crown)
        self._item(game, 'Scroll of Recall')
        game.borg = Borg(game)
        for _ in range(10):
            if game.game_over:
                break
            game.borg_turn()
        assert game.victory

    def test_studies_a_book_then_uses_the_new_spell_against_an_immune_foe(self) -> None:
        game = self._arena()
        p = game.player
        p.intelligence = 20
        p.mana = p.max_mana = 20
        p.known_spells = ['magic_missile']
        book = self._item(game, 'Spellbook of Fire Bolt')
        bot = Borg(game)
        with patch('classes.rng.random', return_value=0.99):
            bot.step()
        assert book not in p.inventory and 'fire_bolt' in p.known_spells
        enemy = Entity(4, 2, 'X', 'Test foe', 100, 0, 0)
        enemy.abilities.resistances = {'magic': 1}
        game.enemies = [enemy]
        game.update_fov()
        bot.step()
        assert "You cast Fire Bolt." in game.messages
        assert enemy.health < 100

    def test_prefers_a_beam_through_two_foes_and_avoids_blast_damage(self) -> None:
        game = self._arena()
        p = game.player
        p.mana = p.max_mana = 20
        p.known_spells = ['magic_missile', 'fireball', 'frost_ray']
        near = Entity(2, 2, 'X', 'Near foe', 100, 0, 0)
        far = Entity(4, 2, 'X', 'Far foe', 100, 0, 0)
        game.enemies = [near, far]
        with patch.object(game, 'process_turn'):
            Borg(game).step()
        assert "You cast Frost Ray." in game.messages
        assert near.health < 100 and far.health < 100
        assert p.health == p.max_health

    def test_uses_safe_area_spells_and_does_not_reapply_existing_poison(self) -> None:
        for spell, message in [('fireball', 'Fireball'), ('poison_cloud', 'Poison Cloud')]:
            with self.subTest(spell=spell):
                game = self._arena()
                p = game.player
                p.mana = p.max_mana = 20
                p.known_spells = [spell]
                game.enemies = [Entity(5, y, 'X', 'Test foe', 100, 0, 0) for y in (1, 2, 3)]
                with patch.object(game, 'process_turn'):
                    bot = Borg(game)
                    bot.step()
                    assert f"You cast {message}." in game.messages
                    if spell == 'poison_cloud':
                        assert all(enemy.poisoned for enemy in game.enemies)
                        bot.step()
                        assert bot.result.casts == 1

    def test_throws_toxic_blood_only_on_a_clear_shot_at_a_susceptible_foe(self) -> None:
        game = self._arena()
        blood = self._item(game, 'Toxic Blood')
        enemy = Entity(5, 2, 'X', 'Test foe', 100, 0, 0)
        game.enemies = [enemy]
        bot = Borg(game)
        with patch.object(game, 'process_turn'), patch.object(game, 'player_move_or_attack'):
            enemy.abilities.resistances = {'poison': 1}
            bot.fight([enemy])
            assert blood in game.player.inventory
            enemy.abilities.resistances.clear()
            game.map[2][3] = '#'
            bot.fight([enemy])
            assert blood in game.player.inventory
            game.map[2][3] = '.'
            bot.fight([enemy])
        assert enemy.poisoned and blood not in game.player.inventory

    def test_throws_a_spare_harpoon_without_unequipping_the_main_weapon(self) -> None:
        game = self._arena()
        weapon = game.player.melee_weapon
        harpoon = copy(next(item for item in all_equipment if item.name == 'Harpoon'))
        game.player.add_item(harpoon)
        enemy = Entity(5, 2, 'X', 'Test foe', 100, 0, 0)
        game.enemies = [enemy]
        Borg(game).step()
        assert f"You throw the {game.item_name(harpoon)}." in game.messages
        assert harpoon not in game.player.inventory and game.player.melee_weapon is weapon

    def test_switches_to_a_launcher_with_ammo_and_checks_the_shot(self) -> None:
        game = self._arena()
        p = game.player
        bow = copy(next(i for i in all_equipment if i.name == 'Horsebow'))
        crossbow = copy(next(i for i in all_equipment if i.name == 'Hand Crossbow'))
        bolts = next(i for i in all_misc if i.ammo_type == 'bolt')
        p.equip_item(bow)
        p.add_item(crossbow)
        p.add_item(bolts, 2)
        bot = Borg(game)
        assert bot.equip_from_pack() and game.missile_weapon() is crossbow
        enemy = Entity(5, 2, 'X', 'Test foe', 100, 0, 0)
        game.enemies = [enemy]
        with patch.object(game, 'process_turn'), patch.object(game, 'player_move_or_attack'):
            game.map[2][3] = '#'
            bot.fight([enemy])
            assert p.inventory[bolts] == 2
            game.map[2][3] = '.'
            bot.fight([enemy])
            assert p.inventory[bolts] == 1

    def test_uses_light_and_detected_loot_while_exploring(self) -> None:
        game = self._arena()
        light = self._item(game, 'Light')
        lens = self._item(game, 'Enchanted Lens')
        game.map[2][4] = '#'
        loot = copy(next(item for item in all_consumables if item.name == 'Health Potion'))
        game.place_on_floor(loot, 6, 2)
        game.update_fov()
        assert not game.visible[2][6] and not game.explored[2][6]
        bot = Borg(game)
        assert bot.use_utility()
        assert 'light' in game.player.temporary_boosts and light not in game.player.inventory
        assert bot.use_utility()
        assert lens not in game.player.inventory
        assert not game.visible[2][6] and game.explored[2][6]
        assert bot.nearby_item() == (loot, 6, 2)

    def test_removes_a_curse_and_equips_a_magical_upgrade_from_the_pack(self) -> None:
        game = self._arena()
        cloak = Equipment('Cursed cloak', 'cloak', 'shoulders', 1)
        cloak.cursed = True
        game.player.equip_item(cloak)
        mantle = create_artifact("Gravewarden's Mantle")
        assert isinstance(mantle, Equipment)
        game.player.add_item(mantle)
        scroll = self._item(game, 'Remove Curse')
        bot = Borg(game)
        bot.step()
        assert not cloak.cursed and scroll not in game.player.inventory
        bot.step()
        assert mantle in game.player.get_equipped_items().values()
        assert mantle.affix_power('health_regen') > 0

    def test_replaces_the_weaker_ring_even_when_it_is_in_the_second_slot(self) -> None:
        game = self._arena()
        right = Equipment('Strong ring', 'ring', 'finger', 100)
        left = Equipment('Weak ring', 'ring', 'finger', 1)
        game.player.equip_item(right)
        game.player.equip_item(left)
        new = create_artifact('The Violet Seal')
        assert isinstance(new, Equipment)
        game.player.add_item(new)
        assert Borg(game).equip_from_pack()
        assert game.player.get_equipped_items()['k'] is right
        assert game.player.get_equipped_items()['l'] is new

    def test_compares_material_power_accuracy_and_magic_when_picking_up_a_weapon(self) -> None:
        game = self._arena()
        player = game.player
        base = next(item for item in all_equipment if item.name == 'Estoc')
        materials = materials_for(base)
        low = min(materials, key=lambda material: material.power)
        high = next(material for material in materials if material.power == low.power + 2)
        plain = forge_equipment(base, high, enchant=False)
        improved = forge_equipment(base, low, enchant=False)
        improved.enchantment = 1
        assert improved.add_affix(AFFIXES['balanced'])
        assert improved.add_affix(AFFIXES['rime'])
        player.equip_item(plain)
        game.place_on_floor(improved, player.x, player.y)

        assert Borg(game).pick_up_here()
        assert player.melee_weapon is improved

    def test_uses_visible_mods_and_rechecks_magic_after_identification(self) -> None:
        game = self._arena()
        player = game.player
        plain = Equipment('Plain sword', 'weapon', 'hand', 1, damage=6)
        modded = Equipment('Honed sword', 'weapon', 'hand', 1, damage=6)
        hidden = Equipment('Unknown sword', 'weapon', 'hand', 1, damage=6)
        assert modded.add_affix(AFFIXES['honed'])
        assert hidden.add_affix(AFFIXES['starfire'])
        hidden.enchantment = 4
        hidden.enchant_known = modded.enchant_known = False
        player.equip_item(plain)
        player.add_item(hidden)
        player.add_item(modded)
        bot = Borg(game)

        assert bot.equip_from_pack() and player.melee_weapon is modded
        assert not bot.equip_from_pack()
        game.identification.identify_fully(hidden)
        assert bot.equip_from_pack() and player.melee_weapon is hidden

    def test_compares_two_stocked_launchers_using_their_projectiles(self) -> None:
        game = self._arena()
        player = game.player
        bow = Equipment('Bow', 'missile weapon', 'hands', 2, damage={'min': 2, 'max': 4})
        crossbow = Equipment('Crossbow', 'missile weapon', 'hands', 1, damage={'min': 1, 'max': 3})
        bow.launches, crossbow.launches = 'arrow', 'bolt'
        bow.range = crossbow.range = 8
        arrow = Item('Arrow', None)
        bolt = Item('Heavy bolt', None)
        arrow.ammo_type, bolt.ammo_type = 'arrow', 'bolt'
        bolt.ammo_damage = {'min': 9, 'max': 11}
        player.equip_item(bow)
        for item in (crossbow, arrow, bolt):
            player.add_item(item)

        bot = Borg(game)
        assert bot.equip_from_pack() and game.missile_weapon() is crossbow
        player.remove_item(bolt)
        assert bot.equip_from_pack() and game.missile_weapon() is bow

    def test_upgrades_an_occupied_offhand_and_counts_shield_skill(self) -> None:
        game = self._arena()
        player = game.player
        player.skills.ranks['Dual Wielding'] = 1
        player.skills.ranks['Shields'] = 10
        main = Equipment('Main weapon', 'weapon', 'hand', 25, damage=10)
        dagger = Equipment('Dagger', 'weapon', 'hand', 1, damage=2)
        crafted = Equipment('Crafted dagger', 'weapon', 'hand', 2, damage=3)
        assert crafted.add_affix(AFFIXES['rime'])
        shield = Equipment('Shield', 'shield', 'arm', 8, ac=4)
        player.equip(main, 'a')
        player.equip(dagger, 'e')
        player.add_item(crafted)
        bot = Borg(game)

        assert bot.equip_from_pack() and player.offhand_weapon is crafted
        assert player.melee_weapon is main
        player.add_item(shield)
        assert bot.equip_from_pack() and player.worn_shield is shield

    def test_reassigns_both_weapons_when_magic_is_better_in_the_offhand(self) -> None:
        game = self._arena()
        player = game.player
        player.skills.ranks['Dual Wielding'] = 1
        physical = Equipment('Physical blade', 'weapon', 'hand', 3, damage=14, accuracy_bonus=5)
        magical = Equipment('Magical blade', 'weapon', 'hand', 3, damage=3, accuracy_bonus=5)
        assert magical.add_affix(AFFIXES['starfire'])
        player.equip(magical, 'a')
        player.equip(physical, 'e')
        physical.cursed = True
        bot = Borg(game)

        assert not bot.equip_from_pack()
        physical.cursed = False
        assert bot.equip_from_pack()
        assert player.melee_weapon is physical and player.offhand_weapon is magical
        assert physical not in player.inventory and magical not in player.inventory
        assert not bot.equip_from_pack()

    def test_prefers_longer_poison_without_discarding_it_for_raw_damage(self) -> None:
        game = self._arena()
        player = game.player
        short = Equipment('Short poison', 'weapon', 'hand', 0, damage=4)
        long = Equipment('Long poison', 'weapon', 'hand', 0, damage=4)
        assert short.add_affix(replace(AFFIXES['venom_coat'], turns=1))
        assert long.add_affix(AFFIXES['venom_coat'])
        player.equip_item(short)
        player.add_item(long)
        bot = Borg(game)

        assert bot.equip_from_pack() and player.melee_weapon is long
        bigger = Equipment('Bigger weapon', 'weapon', 'hand', 4, damage=10)
        assert bigger.add_affix(replace(AFFIXES['venom_coat'], power=2, turns=1))
        player.add_item(bigger)
        assert bot.equip_from_pack() and player.melee_weapon is bigger
        superseded = bot._superseded_equipment  # pyright: ignore[reportPrivateUsage]
        assert superseded(short) and not superseded(long)

    def test_uses_a_speed_potion_before_a_dangerous_fight_without_replacing_the_boost(self) -> None:
        game = self._arena()
        potion = self._item(game, 'Speed Potion', 2)
        game.enemies = [Entity(5, 2, 'X', 'Test foe', 1000, 0, 0)]
        bot = Borg(game)
        bot.step()
        assert 'speed' in game.player.temporary_boosts and game.player.inventory[potion] == 1
        assert not bot.boost_for_fight(game.enemies)

    def test_uses_the_smallest_sufficient_restoratives(self) -> None:
        game = self._arena()
        p = game.player
        major = self._item(game, 'Major Health Potion')
        minor = self._item(game, 'Minor Health Potion')
        p.max_health, p.health = 20, 5
        bot = Borg(game)
        assert bot.heal_if_low(0.35)
        assert minor not in p.inventory and major in p.inventory
        crystal = self._item(game, 'Power Crystal')
        major_mana = self._item(game, 'Major Mana Potion')
        p.known_spells, p.mana, p.max_mana = ['magic_missile'], 0, 12
        assert bot.restore_mana_if_dry()
        assert crystal not in p.inventory and major_mana in p.inventory


class TestToggle:
    def test_first_press_warns_second_starts_third_stops(self) -> None:
        game = _game()
        game.toggle_borg()
        assert game.borg is None and game.borg_confirm and not game.borg_used
        assert "Ctrl+B again" in game.messages[-1]
        game.toggle_borg()
        assert isinstance(game.borg, Borg) and game.borg_used and not game.borg_confirm
        game.toggle_borg()
        assert game.borg is None
        assert game.messages[-1] == "You take back control."

    def test_no_warning_once_the_borg_has_played(self) -> None:
        game = _game()
        game.borg_used = True
        game.toggle_borg()
        assert game.borg is not None

    def test_ctrl_b_is_the_default_key(self) -> None:
        assert 2 in load_keybindings().borg


class TestPlay:
    def test_borg_reaches_dungeon_from_overworld_start(self) -> None:
        game = Game(24, 80, None, seed=6)
        assert game.in_overworld
        game.player.money = 60
        bot = Borg(game)
        for _ in range(50):
            assert bot.play_turn() is None
            if game.dungeon_level == 1:
                break
        assert game.dungeon_level == 1
        assert not game.in_overworld
        assert sum(count for item, count in game.player.get_inventory_items() if item.effect_type == 'recall') == 2

    def test_borg_finishes_level_stat_choices(self) -> None:
        game = _game('Mage')
        player = game.player
        before = player.intelligence
        player.gain_xp(player.xp_to_next_level)
        assert player.choose_level_stat('constitution')
        Borg.spend_stat_picks(player)
        assert player.stats.pending_stat_levels == 0
        assert player.intelligence == before + 1

    def test_borg_leaves_town_and_plays_without_errors(self) -> None:
        game = _game('Mage', seed=6)
        assert game.in_town
        game.borg_used = True
        game.toggle_borg()
        for _ in range(400):
            if game.borg is None or game.game_over:
                break
            game.borg_turn()
        assert not game.in_town
        assert game.turn_count > 0

    def test_borg_turn_reports_why_it_stops(self) -> None:
        game = _game()
        game.borg_used = True
        game.toggle_borg()
        assert game.borg is not None
        game.borg.play_turn = lambda: 'no way down found'  # type: ignore[method-assign]
        game.borg_turn()
        assert game.borg is None
        assert game.messages[-1] == "The borg stops: no way down found."

    def test_play_turn_without_a_stair_stops_in_game_but_drops_in_the_harness(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.enemies = []
        game.stairs_x = game.stairs_y = None
        for y, row in enumerate(game.explored):
            for x in range(len(row)):
                game.explored[y][x] = True
        game.items = []
        assert Borg(game).step() == 'no way down found'
        depth = game.dungeon_level
        assert Borg(game, forced_descent=True).step() is None
        assert game.dungeon_level == depth + 1


class TestBorgTravel(TestCase):
    def setUp(self) -> None:
        self.game = game = Game.create_minimal(3, 10, None)
        game.in_town = game.in_overworld = False
        game.dungeon_level = 1
        game.player.x, game.player.y = 1, 1
        game.map = [list(row) for row in ('##########', '#.+.....>#', '##########')]
        game.explored = [[True] * game.width for _ in range(game.height)]
        game.visible = [[True] * game.width for _ in range(game.height)]
        game.allow_enemy_spawning = False
        game.stairs_x, game.stairs_y = 8, 1

    def test_live_borg_keeps_exploring_after_the_simulation_cutoff(self) -> None:
        game = self.game
        for row in game.explored:
            row[4:] = [False] * 6
        game.borg = Borg(game, turns_per_level=0)
        with patch.object(game, 'next_level') as descend:
            game.borg_turn()
            self.assertEqual(game.turn_count, 1)
            self.assertFalse(game.explored[1][8])
            for _ in range(10):
                game.borg_turn()
                self.assertIsNotNone(game.borg)
                if descend.called:
                    break
        descend.assert_called_once()
        self.assertEqual((game.player.x, game.player.y), (8, 1))

    def test_harness_can_still_force_descent_after_the_cutoff(self) -> None:
        game = self.game
        for row in game.explored:
            row[4:] = [False] * 6
        bot = Borg(game, forced_descent=True, turns_per_level=0)
        with patch.object(game, 'next_level') as descend:
            self.assertIsNone(bot.play_turn())
            self.assertEqual(game.turn_count, 1)
            self.assertFalse(game.explored[1][8])
            self.assertIsNone(bot.play_turn())
        descend.assert_called_once()
        self.assertEqual(bot.result.forced_descents, 1)

    def test_borg_keeps_walking_to_the_stairs_after_opening_a_door(self) -> None:
        game = self.game
        game.borg = Borg(game)
        with patch.object(game, 'next_level') as descend:
            game.borg_turn()
            self.assertEqual(game.map[1][2], '/')
            self.assertEqual((game.player.x, game.player.y), (1, 1))
            self.assertIsNotNone(game.borg)
            game.borg_turn()
        descend.assert_called_once()

    def test_borg_keeps_walking_to_the_town_gate_after_opening_a_door(self) -> None:
        game = self.game
        game.in_town, game.dungeon_level = True, 0
        game.town_gate = (8, 1)
        game.map[1][8] = '.'
        game.borg = Borg(game)
        with patch.object(game, 'leave_location') as leave:
            game.borg_turn()
            self.assertEqual(game.map[1][2], '/')
            self.assertEqual((game.player.x, game.player.y), (1, 1))
            self.assertIsNotNone(game.borg)
            game.borg_turn()
        leave.assert_called_once()


class TestBorgIdentify(TestCase):
    def setUp(self) -> None:
        self.game = _game()
        self.game.enter_dungeon()
        self.game.enemies.clear()
        self.game.allow_enemy_spawning = False
        self.game.player.inventory.clear()
        self.scroll = next(item for item in all_consumables if item.effect_type == 'identify')
        self.game.identification.identify(self.scroll)
        self.game.player.add_item(self.scroll, 2)

    def test_uses_known_scroll_on_the_larger_unknown_stack(self) -> None:
        game = self.game
        game.items_per_page = 1
        one = _potion('Speed Potion')
        stack = _potion('Greater Speed Potion')
        for item, count in ((one, 1), (stack, 3)):
            game.identification.known.discard(item.name)
            game.player.add_item(item, count)
        self.assertFalse(game.identification.is_fully_known(stack))
        turn = game.turn_count

        self.assertTrue(Borg(game).identify_if_useful())

        self.assertEqual(game.player.inventory[self.scroll], 1)
        self.assertEqual(game.turn_count, turn + 1)
        self.assertTrue(game.identification.is_fully_known(stack))
        self.assertFalse(game.identification.is_kind_known(one))
        self.assertFalse(game.identify_mode)

    def test_saves_scroll_with_no_target(self) -> None:
        self.assertFalse(Borg(self.game).identify_if_useful())
        self.assertEqual(self.game.player.inventory[self.scroll], 2)

    def test_borg_turn_uses_identify_only_when_safe(self) -> None:
        game = self.game
        game.items.clear()
        potion = _potion('Speed Potion')
        game.identification.known.discard(potion.name)
        game.player.add_item(potion)
        game.borg = Borg(game)
        game.messages.append('The Kobold Archer fires at you!')

        game.borg_turn()

        self.assertEqual(game.player.inventory[self.scroll], 2)
        self.assertFalse(game.identification.is_kind_known(potion))
        game.turn_count += UNDER_FIRE_TURNS
        game.borg_turn()

        self.assertEqual(game.player.inventory[self.scroll], 1)
        self.assertTrue(game.identification.is_kind_known(potion))

    def test_deliberate_use_respects_identification_knowledge(self) -> None:
        game = self.game
        potion = _potion('Speed Potion')
        game.identification.known.discard(potion.name)
        game.player.add_item(potion)
        self.assertFalse(Borg(game, knows_all=True).identify_if_useful())
        game.identification.known.discard(self.scroll.name)
        self.assertFalse(Borg(game).identify_if_useful())
        self.assertEqual(game.player.inventory[self.scroll], 2)

    def test_experiment_with_an_unknown_identify_scroll_uses_the_same_targeting(self) -> None:
        game = self.game
        game.identification.known.discard(self.scroll.name)
        one = _potion('Speed Potion')
        stack = _potion('Greater Speed Potion')
        for item, count in ((one, 1), (stack, 2)):
            game.identification.known.discard(item.name)
            game.player.add_item(item, count)

        self.assertTrue(Borg(game).try_unknown())

        self.assertTrue(game.identification.is_fully_known(stack))
        self.assertFalse(game.identification.is_kind_known(one))
        self.assertFalse(game.identify_mode)


class TestKnowledge:
    def _unknown_potion(self, game: Game) -> Item:
        """Empty the pack of potions and add one potion of a kind the player does not know."""
        for item in [i for i in game.player.inventory if i.material_type == 'potion']:
            del game.player.inventory[item]
        potions = {c.name for c in all_consumables if c.material_type == 'potion'}
        potion = _potion(next(k for k in game.identification.appearances if k in potions))
        game.identification.known.discard(potion.name)
        game.player.add_item(potion)
        return potion

    def test_in_game_borg_uses_only_known_kinds(self) -> None:
        game = _game()
        game.enter_dungeon()
        potion = self._unknown_potion(game)
        assert Borg(game)._find(lambda i: i.effect_type == 'heal') is None  # pyright: ignore[reportPrivateUsage]
        assert Borg(game, knows_all=True)._find(lambda i: i.effect_type == 'heal') is potion  # pyright: ignore[reportPrivateUsage]
        game.identification.known.add(potion.name)
        assert Borg(game)._find(lambda i: i.effect_type == 'heal') is potion  # pyright: ignore[reportPrivateUsage]

    def test_tries_an_unknown_potion_once_when_safe(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.enemies = []
        potion = self._unknown_potion(game)
        borg = Borg(game)
        assert not game.identification.is_kind_known(potion)
        assert borg.try_unknown()
        assert not borg.try_unknown()  # one try per item

    def test_never_tries_unknowns_when_it_knows_everything(self) -> None:
        game = _game()
        game.enter_dungeon()
        assert not Borg(game, knows_all=True).try_unknown()


class TestPrayer(TestCase):
    def _altar_game(self, altar_x: int = 1) -> Game:
        game = _game()
        game.enter_dungeon()
        game.allow_enemy_spawning = False
        game.enemies = []
        game.items = []
        game.map = [['#'] * game.width for _ in range(game.height)]
        game.explored = [[False] * game.width for _ in range(game.height)]
        for x in range(1, 6):
            game.map[1][x] = '.'
            game.explored[1][x] = True
        game.map[1][altar_x] = 'A'
        game.player.x, game.player.y = 1, 1
        game.traps = []
        game.locked_doors = set()
        game.features.clear()
        game.invalidate_flow_field()
        return game

    def test_prays_with_favorable_odds_and_skips_a_silent_altar(self) -> None:
        from classes.features import FEATURES, FeatureState

        game = self._altar_game()
        game.piety = FEATURES.altar.max_piety
        game.features[(1, 1)] = FeatureState('altar', 1)
        borg = Borg(game)
        turn = game.turn_count
        assert borg.pray_if_safe()
        assert game.features[(1, 1)].uses_left == 0
        assert game.piety == FEATURES.altar.max_piety - FEATURES.altar.piety_per_prayer
        assert game.turn_count == turn + 1
        assert not borg.pray_if_safe()
        assert game.turn_count == turn + 1

    def test_sacrifices_only_superseded_gear_to_reach_favorable_odds(self) -> None:
        from classes.item import Equipment

        game = self._altar_game()
        player = game.player
        worn = Equipment('Worn armour', 'armor', 'body', 0, ac=4)
        spare = Equipment('Old armour', 'armor', 'body', 0, ac=2, gold_value=200)
        second = Equipment('Spare armour', 'armor', 'body', 0, ac=1, gold_value=100)
        better = Equipment('Better armour', 'armor', 'body', 0, ac=5, gold_value=200)
        unknown = Equipment('Unknown armour', 'armor', 'body', 0, ac=1, gold_value=500)
        unknown.enchant_known = False
        player.equipment['f']['item'] = worn
        for item in (spare, second, better, unknown):
            player.add_item(item)

        borg = Borg(game)
        assert borg.pray_if_safe() and game.piety == 4
        assert spare not in player.inventory
        assert borg.pray_if_safe() and game.piety == 6
        assert second not in player.inventory
        assert better in player.inventory and unknown in player.inventory
        assert player.equipment['f']['item'] is worn
        assert borg.pray_if_safe() and game.piety == 3

    def test_keeps_gear_when_offerings_alone_would_leave_low_piety(self) -> None:
        from classes.item import Equipment

        game = self._altar_game()
        game.player.equipment['f']['item'] = Equipment('Worn armour', 'armor', 'body', 0, ac=4)
        spare = Equipment('Old armour', 'armor', 'body', 0, ac=1, gold_value=200)
        game.player.add_item(spare)
        borg = Borg(game)
        turn = game.turn_count
        assert not borg.pray_if_safe()
        assert spare in game.player.inventory
        assert game.piety == 0
        assert game.turn_count == turn

    def test_keeps_a_spare_ring_while_another_ring_slot_is_empty(self) -> None:
        from classes.item import Equipment

        game = self._altar_game()
        player = game.player
        ring = Equipment('Spare ring', 'ring', 'finger', 0, ac=1)
        player.equipment['k']['item'] = Equipment('Worn ring', 'ring', 'finger', 0, ac=4)
        player.add_item(ring)
        borg = Borg(game)
        superseded = borg._superseded_equipment  # pyright: ignore[reportPrivateUsage]
        assert not superseded(ring)
        player.equipment['l']['item'] = Equipment('Other ring', 'ring', 'finger', 0, ac=3)
        assert superseded(ring)

    def test_walks_only_toward_reachable_discovered_altars(self) -> None:
        from classes.features import FEATURES

        game = self._altar_game(altar_x=4)
        game.piety = FEATURES.altar.max_piety
        game.explored[1][4] = False
        borg = Borg(game)
        assert not borg.pray_if_safe()
        game.explored[1][4] = True
        game.traps = [Trap(3, 1, 'dart', hidden=False)]
        assert not borg.pray_if_safe()
        assert game.player.x == 1
        game.traps = []
        for x in (2, 3, 4):
            assert borg.pray_if_safe()
            assert game.player.x == x
        assert game.features.get((4, 1)) is None
        assert borg.pray_if_safe()
        assert game.features[(4, 1)].uses_left == FEATURES.altar.prayers - 1

    def test_borg_turn_passes_up_a_prayer_while_under_fire(self) -> None:
        from classes.features import FEATURES

        game = self._altar_game()
        game.piety = FEATURES.altar.max_piety
        game.borg = Borg(game)
        game.messages.append('The Goblin fires an arrow at you!')
        game.borg_turn()
        assert game.piety == FEATURES.altar.max_piety
        assert (1, 1) not in game.features


class TestShopping(TestCase):
    def _shop_game(self, kind: str = 'general_store', *, x: int = 2, in_town: bool = False) -> Game:
        from classes.shop import Shop

        game = Game.create_minimal(5, 12, None)
        game.in_town = in_town
        game.allow_enemy_spawning = False
        game.map = [['#'] * game.width for _ in range(game.height)]
        game.visible = [[False] * game.width for _ in range(game.height)]
        game.explored = [[False] * game.width for _ in range(game.height)]
        game.player.x, game.player.y = 1, 1
        game.player.money = 100
        game.player.inventory.clear()
        for i in range(1, x):
            game.map[1][i] = '.'
        game.map[1][x] = SHOPKEEPER_TILE
        game.shops[(x, 1)] = Shop(kind, x, 1)
        game.explored[1][x] = True
        return game

    def test_walks_to_town_shop_and_buys_two_meals(self) -> None:
        from classes.shop import StockEntry
        from classes.town import Npc

        game = self._shop_game(x=3, in_town=True)
        shop = game.shops[(3, 1)]
        food = Item('Food Ration', None, effect_type='satiate', material_type='food', gold_value=10)
        shop.stock = [StockEntry(food, 3)]
        game.town.npcs = [Npc('Fred', 'f', 2, 1)]
        game.borg = bot = Borg(game)
        game.borg_turn()
        assert (game.player.x, game.player.y) == (1, 1) and game.town.talked is not None
        game.borg_turn()
        assert (game.player.x, game.player.y) == (2, 1)
        turn = game.turn_count
        game.borg_turn()
        game.borg_turn()
        assert game.player.inventory[food] == 2 and shop.stock[0].count == 1
        assert game.player.money < 100 and game.turn_count == turn
        assert not game.shop_mode and game.active_shop is None
        assert not bot.shop_if_safe()

    def test_unknown_consumable_is_only_bought_by_harness(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game('alchemist')
        potion = next(i for i in all_consumables if i.name == 'Health Potion')
        game.identification.known.discard(potion.name)
        game.shops[(2, 1)].stock = [StockEntry(potion)]
        assert not Borg(game).shop_if_safe()
        assert Borg(game, knows_all=True).shop_if_safe()
        assert game.player.inventory[potion] == 1

    def test_buys_a_learnable_book_once_and_saves_an_unusable_book(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game('bookshop', in_town=True)
        p = game.player
        p.max_mana = 8
        p.intelligence = 20
        p.known_spells = []
        book = next(item for item in all_consumables if item.name == 'Spellbook of Fire Bolt')
        fireball = next(item for item in all_consumables if item.name == 'Spellbook of Fireball')
        shop = game.shops[(2, 1)]
        shop.stock = [StockEntry(fireball), StockEntry(book, 2)]
        p.money = 1000
        bot = Borg(game)
        assert bot.shop_if_safe() and p.inventory[book] == 1
        assert not bot.shop_if_safe()
        with patch('classes.rng.random', return_value=0.99):
            assert bot.study_if_useful()
        assert not bot.shop_if_safe() and 'fire_bolt' in p.known_spells

    def test_drinks_wine_for_a_discount_at_the_counter(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game('bookshop', in_town=True)
        p = game.player
        wine = next(item for item in all_consumables if item.name == 'Wine')
        recall = next(item for item in all_consumables if item.effect_type == 'recall')
        shop = game.shops[(2, 1)]
        shop.markup = 2
        shop.stock = [StockEntry(recall)]
        p.add_item(wine)
        p.charisma = 10
        start = p.money
        price = shop.price_of(shop.stock[0], p.get_stat('charisma'), p.get_stat('appearance'))
        bot = Borg(game)
        assert bot.shop_if_safe() and wine not in p.inventory and p.money == start
        assert bot.shop_if_safe() and p.inventory[recall] == 1 and start - p.money < price

    def test_harness_leaves_identify_scrolls_in_stock(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game('magic_shop')
        scroll = next(i for i in all_consumables if i.effect_type == 'identify')
        game.identification.identify(scroll)
        game.shops[(2, 1)].stock = [StockEntry(scroll)]
        assert not Borg(game, knows_all=True).shop_if_safe()
        assert Borg(game).shop_if_safe()

    def test_buys_ammo_only_for_equipped_launcher_when_low(self) -> None:
        from classes.item import Equipment
        from classes.item_loader import all_ammo
        from classes.shop import SHOP_CONFIG, StockEntry

        game = self._shop_game('weaponsmith')
        arrows = next(i for i in all_ammo if i.ammo_type == 'arrow')
        bolts = next(i for i in all_ammo if i.ammo_type == 'bolt')
        shop = game.shops[(2, 1)]
        shop.stock = [StockEntry(bolts, 30), StockEntry(arrows, 30)]
        bot = Borg(game)
        assert not bot.shop_if_safe()
        bow = Equipment('Bow', 'missile weapon', 'hand', 2)
        bow.launches = 'arrow'
        game.player.equip_item(bow)
        game.player.money = 1000
        assert bot.shop_if_safe()
        assert game.player.inventory[arrows] == SHOP_CONFIG.ammo_bundle
        assert game.player.inventory[bolts] == 0 and not bot.shop_if_safe()

    def test_buys_and_equips_known_upgrade_then_sells_superseded_gear(self) -> None:
        from classes.item import Equipment
        from classes.shop import StockEntry

        game = self._shop_game('armorer')
        shop = game.shops[(2, 1)]
        worn = Equipment('Old Mail', 'armor', 'body', 2, gold_value=10)
        better = Equipment('New Mail', 'armor', 'body', 4, gold_value=30)
        cursed = Equipment('Cursed Mail', 'armor', 'body', 100, gold_value=1)
        cursed.cursed = True
        shop.stock = [StockEntry(cursed), StockEntry(better)]
        game.player.equip_item(worn)
        bot = Borg(game)
        assert bot.shop_if_safe()
        assert better in game.player.get_equipped_items().values()
        assert worn in game.player.inventory
        assert bot.shop_if_safe()
        assert worn not in game.player.inventory and any(entry.item is worn for entry in shop.stock)
        assert not bot.shop_if_safe()

    def test_refuses_unaffordable_gear_and_slots_blocked_by_curses(self) -> None:
        from classes.item import Equipment
        from classes.shop import StockEntry

        game = self._shop_game('armorer')
        better = Equipment('New Mail', 'armor', 'body', 4, gold_value=30)
        game.shops[(2, 1)].stock = [StockEntry(better)]
        game.player.money = 0
        bot = Borg(game)
        assert not bot.shop_if_safe()
        game.player.money = 100
        stuck = Equipment('Old Mail', 'armor', 'body', 2, gold_value=10)
        stuck.cursed = True
        game.player.equip_item(stuck)
        assert not bot.shop_if_safe()

    def test_buys_the_best_affordable_gear_upgrade_at_the_counter(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game('armorer')
        player = game.player
        player.money = 500
        worn = Equipment('Old mail', 'armor', 'body', 2, ac=3)
        cheap = Equipment('Better material', 'armor', 'body', 4, ac=3, gold_value=10)
        composite = Equipment('Modified mail', 'armor', 'body', 2, ac=4, gold_value=20)
        composite.enchantment = 1
        assert composite.add_affix(AFFIXES['riveted'])
        assert composite.add_affix(AFFIXES['warding'])
        player.equip_item(worn)
        game.shops[(2, 1)].stock = [StockEntry(cheap), StockEntry(composite)]

        assert Borg(game).shop_if_safe()
        assert player.get_equipped_items()['f'] is composite
        assert game.shops[(2, 1)].stock[0].item is cheap

    def test_temple_heals_only_when_needed(self) -> None:
        game = self._shop_game('temple', in_town=True)
        bot = Borg(game)
        assert not bot.shop_if_safe()
        game.player.health = 1
        assert bot.shop_if_safe()
        assert game.player.health == game.player.max_health and game.player.money < 100
        assert not bot.shop_if_safe()

    def test_dungeon_shop_requires_discovery_and_a_safe_route(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game(x=4)
        food = Item('Food Ration', None, effect_type='satiate', material_type='food', gold_value=10)
        game.shops[(4, 1)].stock = [StockEntry(food)]
        bot = Borg(game)
        game.explored[1][4] = False
        assert not bot.shop_if_safe()
        game.explored[1][4] = True
        game.map[1][2] = '#'
        assert not bot.shop_if_safe()
        game.map[1][2] = '.'
        game.traps = [Trap(2, 1, 'dart', hidden=False)]
        assert not bot.shop_if_safe()
        game.map[2][2] = '.'
        assert bot.shop_if_safe() and (game.player.x, game.player.y) == (2, 2)

    def test_shopping_waits_until_no_longer_under_fire(self) -> None:
        from classes.shop import StockEntry

        game = self._shop_game()
        game.shops[(2, 1)].stock = [StockEntry(Item('Ration', None, effect_type='satiate', gold_value=10))]
        bot = Borg(game)
        game.messages.append('The Goblin fires an arrow!')
        bot.note_fire()
        assert not bot.shop_if_safe()
        game.turn_count += UNDER_FIRE_TURNS
        assert bot.shop_if_safe()


class TestTraps:
    def _corridor(self, game: Game) -> None:
        """A 1-wide corridor from (1, 1) east to (10, 1), the rest unexplored behind (6, 1)."""
        game.map = [['#'] * game.width for _ in range(game.height)]
        for x in range(1, 11):
            game.map[1][x] = '.'
        game.explored = [[False] * game.width for _ in range(game.height)]
        for x in range(0, 7):
            for y in range(0, 3):
                game.explored[y][x] = True
        game.player.x, game.player.y = 1, 1
        game.enemies = []
        game.items = []
        game.locked_doors = set()
        game.traps = [Trap(6, 1, 'dart', hidden=False)]
        game.invalidate_flow_field()

    def test_found_trap_stops_exploring_unless_crossing(self) -> None:
        game = _game()
        game.enter_dungeon()
        self._corridor(game)
        assert game.find_nearest_unexplored() is None
        assert game.find_nearest_unexplored(cross_traps=True) == (6, 1)

    def test_borg_walks_up_to_the_trap_and_disarms_it(self) -> None:
        game = _game()
        game.enter_dungeon()
        self._corridor(game)
        borg = Borg(game)
        assert borg.clear_trap_in_way()
        assert chebyshev(game.player.x, game.player.y, 6, 1) == 1
        run_rng.seed(1)
        for _ in range(5):
            if not any(not t.hidden for t in game.traps) or game.player.x >= 6:
                break
            borg.clear_trap_in_way()
        assert game.player.x >= 6 or not game.traps

    def test_found_trap_before_the_stair_is_cleared_not_looped_on(self) -> None:
        """walk_to refuses a path over a found trap without taking a turn; the borg used to call
        it again forever (seed 110 starved on depth 1). Now it walks up to the trap and clears it."""
        game = _game()
        game.enter_dungeon()
        self._corridor(game)
        for x in range(7, 11):
            game.explored[1][x] = True
        game.stairs_x, game.stairs_y = 10, 1
        borg = Borg(game)
        assert borg.descend()
        assert chebyshev(game.player.x, game.player.y, 6, 1) == 1
        run_rng.seed(1)
        depth = game.dungeon_level
        for _ in range(20):
            if game.dungeon_level != depth:
                break
            turn = game.turn_count
            assert borg.descend()
            assert game.turn_count > turn or game.dungeon_level != depth
        assert game.dungeon_level == depth + 1


class TestPursuit(TestCase):
    def test_shopkeeper_can_be_a_destination_but_blocks_through_traffic(self) -> None:
        game = Game.create_minimal(24, 80, None)
        game.map = [
            list('######'),
            list(f'#..{SHOPKEEPER_TILE}.#'),
            list('######'),
        ]
        game.height, game.width = 3, 6
        self.assertIsNone(game.find_path((1, 1), (4, 1)))
        self.assertEqual(game.find_path((1, 1), (3, 1)), [(1, 1), (2, 1), (3, 1)])

    def test_follows_last_seen_position_when_pursuit_leaves_view(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.map = [['#'] * game.width for _ in range(game.height)]
        for x in range(1, 9):
            game.map[4][x] = '.'
        game.player.x, game.player.y = 2, 4
        game.items = []
        game.traps = []
        game.locked_doors = set()
        game.invalidate_flow_field()
        foe = game._make_enemy_from_template(game.get_monster_template(), 7, 4)  # pyright: ignore[reportPrivateUsage]
        game.enemies = [foe]
        game.visible = [[False] * game.width for _ in range(game.height)]
        game.visible[4][7] = True
        bot = Borg(game)

        with patch.object(game, 'process_turn'), patch.object(game, 'find_nearest_unexplored', return_value=(2, 4)):
            bot.play_turn()
            self.assertEqual((game.player.x, game.player.y), (3, 4))
            game.visible[4][7] = False
            foe.x = 8
            bot.play_turn()
            self.assertEqual((game.player.x, game.player.y), (7, 4))


class TestFighting:
    def _adjacent_foe(self, game: Game) -> Entity:
        game.enter_dungeon()
        p = game.player
        game.enemies = []
        foe = Entity(p.x, p.y, 'o', 'Test foe', 10_000, 0, 0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            if game.map[p.y + dy][p.x + dx] == '.':
                foe.x, foe.y = p.x + dx, p.y + dy
                break
        game.enemies = [foe]
        return foe

    def test_caster_casts_a_bolt_at_an_adjacent_foe(self) -> None:
        """Chunk 21 part 3: a Mage with mana fights with Magic Missile, not its dagger."""
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.known_spells = ['magic_missile']
        borg = Borg(game, knows_all=True)
        mana = game.player.mana
        # Preserve the success path independently of loot generation's RNG draws.
        with patch('classes.rng.random', return_value=0.99):
            borg.fight([foe])
        assert borg.result.casts == 1
        assert game.player.mana < mana
        assert foe.health < 10_000

    def test_without_mana_it_melees(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.mana = 0
        borg = Borg(game, knows_all=True)
        borg.fight([foe])
        assert borg.result.casts == 0

    def test_no_cast_when_the_bolt_cannot_reach(self, monkeypatch: Any) -> None:
        """A seen foe behind a corner the bolt's line hits: no mana wasted on the wall."""
        from classes import borg as borg_module
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        def no_hits(*_args: object) -> tuple[list[tuple[int, int]], list[Any]]:
            return [], []
        monkeypatch.setattr(borg_module, 'bolt_hits', no_hits)
        game.player.known_spells = ['magic_missile']
        borg = Borg(game, knows_all=True)
        mana = game.player.mana
        borg.fight([foe])
        assert borg.result.casts == 0
        assert game.player.mana >= mana

    def test_dry_caster_drinks_a_mana_potion(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.mana = 0
        borg = Borg(game, knows_all=True)
        borg.step()
        assert borg.result.mana_potions == 1
        assert game.player.mana > 0
        assert foe.health == 10_000

    def test_caster_with_mana_does_not_drink(self) -> None:
        game = _game('Mage')
        self._adjacent_foe(game)
        assert not Borg(game, knows_all=True).restore_mana_if_dry()

    def test_fighter_never_drinks_mana(self) -> None:
        game = _game('Warrior')
        self._adjacent_foe(game)
        game.player.add_item(next(c for c in all_consumables if c.name == 'Minor Mana Potion'))
        assert not Borg(game, knows_all=True).restore_mana_if_dry()

    def test_low_caster_without_healing_blinks_away(self) -> None:
        game = _game('Mage')
        self._adjacent_foe(game)
        p = game.player
        for item, count in list(p.get_inventory_items()):
            for _ in range(count if item.effect_type == 'heal' else 0):
                p.remove_item(item)
        p.health = p.max_health * 0.2
        start = (p.x, p.y)
        borg = Borg(game, knows_all=True)
        borg.step()
        assert borg.result.blinks == 1
        assert chebyshev(p.x, p.y, *start) >= 2

    def test_no_blink_when_healthy_or_nothing_adjacent(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        p = game.player
        borg = Borg(game, knows_all=True)
        assert not borg.blink_away([foe], 0.35)
        p.health = p.max_health * 0.2
        foe.x, foe.y = p.x + 5, p.y
        assert not borg.blink_away([foe], 0.35)

    def test_caster_wards_up_when_a_foe_is_close(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        borg = Borg(game, knows_all=True)
        borg.fight([foe])
        assert borg.result.wards == 1 and game.player.ward_defense > 0
        borg.fight([foe])
        assert borg.result.wards == 1  # already up: it attacks

    def test_no_ward_when_it_would_leave_no_mana_to_attack(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.mana = 4
        assert not Borg(game, knows_all=True).ward_up([foe])

    def test_a_fighter_without_spells_melees(self) -> None:
        game = _game('Warrior')
        foe = self._adjacent_foe(game)
        borg = Borg(game, knows_all=True)
        borg.fight([foe])
        assert borg.result.casts == 0


class TestUnderFire:
    """Chunk 21: an archer in the dark shot the resting bot to death (18 of 26 Mage depth-1 deaths)."""

    def _hurt_alone(self) -> tuple[Game, Borg]:
        game = _game('Mage')
        game.enter_dungeon()
        game.enemies = []
        game.items = []
        p = game.player
        p.health = p.max_health * 0.5
        game.rest_until_healed = MagicMock()
        return game, Borg(game)

    def test_shot_from_the_dark_keeps_moving_instead_of_resting(self) -> None:
        game, bot = self._hurt_alone()
        p = game.player
        game.messages.append("The Kobold fires a sling stone.")
        before = (p.x, p.y, game.turn_count)
        assert bot.step() is None
        game.rest_until_healed.assert_not_called()  # type: ignore[attr-defined]
        assert (p.x, p.y, game.turn_count) != before
        assert bot.under_fire() and bot.result.under_fire_steps == 1

    def test_a_spell_from_the_dark_counts_too(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("The Kobold Shaman casts Magic Missile.")
        bot.step()
        game.rest_until_healed.assert_not_called()  # type: ignore[attr-defined]

    def test_rests_when_nothing_shoots(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("You hear a door open.")
        bot.step()
        game.rest_until_healed.assert_called_once()  # type: ignore[attr-defined]
        assert not bot.under_fire()

    def test_rests_again_once_the_shooting_stops(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("The Kobold fires a sling stone.")
        bot.note_fire()
        assert bot.under_fire()
        game.turn_count += UNDER_FIRE_TURNS
        assert not bot.under_fire()
        bot.step()
        game.rest_until_healed.assert_called_once()  # type: ignore[attr-defined]

    def test_a_collapsed_repeat_is_a_new_shot(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("The Kobold fires a sling stone.")
        bot.note_fire()
        game.turn_count += UNDER_FIRE_TURNS
        game.messages.append("The Kobold fires a sling stone.")  # collapsed into "(x2)"
        assert len(game.messages) and game.messages[-1].endswith("(x2)")
        bot.note_fire()
        assert bot.under_fire()

    def test_a_shot_seen_in_a_fight_counts_once_the_shooter_is_out_of_view(self) -> None:
        """The state arms on any shot, seen or not: an archer that steps out of view keeps
        shooting, so the bot does not lie down to rest right after the fight."""
        game, bot = self._hurt_alone()
        archer = game._make_enemy_from_template(game.get_monster_template(), game.player.x, game.player.y)  # pyright: ignore[reportPrivateUsage]
        game.enemies = [archer]
        bot.seen_enemies = MagicMock(return_value=[archer])  # type: ignore[method-assign]
        bot.fight = MagicMock()  # type: ignore[method-assign]
        game.messages.append(f"The {archer.name} fires an arrow.")
        bot.step()
        assert bot.under_fire()
        bot.seen_enemies = MagicMock(return_value=[])  # type: ignore[method-assign]
        bot.step()
        game.rest_until_healed.assert_not_called()  # type: ignore[attr-defined]

    def test_old_messages_do_not_count(self) -> None:
        game = _game('Mage')
        game.enter_dungeon()
        game.messages.append("The Kobold fires a sling stone.")
        bot = Borg(game)
        bot.note_fire()
        assert not bot.under_fire()


class TestRecords:
    def test_save_round_trip(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        minimal_game.borg_used = True
        SaveManager(save_dir=str(tmp_path)).save_game(minimal_game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.borg_used
        assert loaded.borg is None

    def test_older_saves_were_never_borg_played(self) -> None:
        data: dict[str, Any] = {'version': '2.9'}
        migrate_borg(data)
        assert data['borg_used'] is False
        current: dict[str, Any] = {'version': BORG_SAVE_VERSION, 'borg_used': True}
        migrate_borg(current)
        assert current['borg_used'] is True

    def test_morgue_and_score_row_mark_the_borg(self, tmp_path: Path) -> None:
        record = morgue.RunRecord(
            name="A", race="Elf", character_level=1, depth=1, turns=1, gold=0, xp=0,
            victory=False, killed_by="a rat", score=10, timestamp="t", borg_used=True)
        assert "the borg played this character" in morgue.format_morgue(record)
        rows = morgue.record_score(record, tmp_path / 'scores.json')
        assert rows[0]['borg'] is True


class TestRememberedObjects:
    def test_skipped_item_is_kept_alive(self) -> None:
        """An item the bot gives up on stays referenced, so its id can't be reused by a new item
        (which made bot runs depend on memory layout)."""
        game = _game()
        bot = Borg(game)
        p = game.player
        item = Item('Rock', None, value=0)
        item.x, item.y = p.x, p.y
        game.items = [item]
        game.pickup_item = MagicMock()  # nothing is taken, so the bot gives up on it
        assert bot.pick_up_here() is False
        key = id(item)
        del item
        game.items = []
        assert bot._skipped_items[key].name == 'Rock'  # type: ignore[attr-defined]


class TestManaRest:
    """Resting for mana starts at a small reserve, stops short of full and never happens in town."""

    def _mage_alone(self, in_town: bool = False) -> tuple[Game, Borg]:
        game = _game('Mage')
        if not in_town:
            game.enter_dungeon()
            game.enemies = []
            game.items = []
        game.rest_until_healed = MagicMock()
        return game, Borg(game, knows_all=True)

    def test_reserve_covers_a_few_cheap_casts(self) -> None:
        game, bot = self._mage_alone()
        p = game.player
        assert bot.mana_reserve() >= MANA_RESERVE_CASTS * 2  # Magic Missile costs 2
        assert bot.mana_reserve() <= p.max_mana * REST_MANA_TARGET
        p.mana = p.max_mana * 0.45
        assert not bot.needs_rest()  # half mana no longer sends it to bed
        p.mana = 1
        assert bot.needs_rest()

    def test_no_fighting_spell_means_no_mana_rest(self) -> None:
        game = _game('Warrior')
        p = game.player
        p.known_spells = ['blink']
        p.max_mana, p.mana = 20, 0
        assert Borg(game).mana_reserve() == 0
        assert not Borg(game).needs_rest()

    def test_rests_to_the_mana_target(self) -> None:
        game, bot = self._mage_alone()
        game.player.mana = 0
        bot.step()
        game.rest_until_healed.assert_called_once_with(mana_fraction=REST_MANA_TARGET)  # type: ignore[attr-defined]

    def test_town_rest_is_for_health_only(self) -> None:
        for hurt, rests in ((False, 0), (True, 1)):
            game, bot = self._mage_alone(in_town=True)
            assert game.in_town
            p = game.player
            bot.shop_if_safe = MagicMock(return_value=False)  # type: ignore[method-assign]
            p.mana = 0
            if hurt:
                p.health = p.max_health * 0.5
            bot.step()
            assert game.rest_until_healed.call_count == rests  # type: ignore[attr-defined]

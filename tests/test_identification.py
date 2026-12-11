"""Tests for item identification: appearances, enchantment, curses, identify and remove curse."""
from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from classes.entity import Entity
from classes.game import Game
from classes.identification import (
    APPEARANCES,
    CURSE_CHANCE,
    ENCHANT_REVEAL_TURNS,
    Identification,
    identifiable_kinds,
    kind_of,
    roll_enchantment,
    true_name,
)
from classes.item import Equipment, Item
from classes.item_loader import all_consumables, all_equipment, all_materials, forge_equipment
from classes.save_manager import SAVE_VERSION, SaveManager, migrate_identification


def consumable(name: str) -> Item:
    template = next(i for i in all_consumables if i.name == name)
    return Item(
        template.name, template.effect, template.duration, template.value,
        template.weight, template.effect_type, template.gold_value, template.material_type,
    )


def template(slot: str) -> Equipment:
    return next(e for e in all_equipment if e.slot == slot)


def forged(slot: str, enchantment: int = 0, cursed: bool = False, material_index: int = 5) -> Equipment:
    item = forge_equipment(template(slot), all_materials[material_index], enchant=False)
    item.enchantment = enchantment
    item.cursed = cursed
    item.enchant_known = False
    item.curse_known = False
    return item


def make_game() -> Game:
    stdscr = MagicMock()
    stdscr.getmaxyx.return_value = (24, 80)
    game = Game.create_minimal(24, 80, stdscr)
    game.stdscr = None
    return game


class TestAppearanceTable(unittest.TestCase):
    def test_same_seed_same_table(self) -> None:
        self.assertEqual(Identification.generate(42).appearances, Identification.generate(42).appearances)

    def test_different_seeds_differ(self) -> None:
        tables = {tuple(sorted(Identification.generate(seed).appearances.items())) for seed in range(5)}
        self.assertGreater(len(tables), 1)

    def test_every_kind_gets_a_unique_appearance(self) -> None:
        kinds = identifiable_kinds()
        ident = Identification.generate(1)
        for category, keys in kinds.items():
            descs = [ident.appearances[k] for k in keys]
            self.assertEqual(len(descs), len(set(descs)), category)
            for d in descs:
                self.assertIn(d, APPEARANCES[category].descriptions)

    def test_all_four_categories_have_kinds(self) -> None:
        kinds = identifiable_kinds()
        for category in ('potion', 'scroll', 'ring', 'amulet'):
            self.assertTrue(kinds[category], category)
        self.assertIn('Remove Curse', kinds['scroll'])
        self.assertIn('Identify', kinds['scroll'])

    def test_too_few_appearances_raises(self) -> None:
        with self.assertRaises(ValueError):
            Identification.generate(1, kinds={'potion': [f"p{i}" for i in range(500)]})

    def test_random_seed_is_kept(self) -> None:
        ident = Identification.generate()
        self.assertIsNotNone(ident.seed)
        self.assertEqual(Identification.generate(ident.seed).appearances, ident.appearances)


class TestKindsAndNames(unittest.TestCase):
    def setUp(self) -> None:
        self.ident = Identification.generate(3)

    def test_kinds(self) -> None:
        self.assertEqual(kind_of(consumable('Health Potion')), ('potion', 'Health Potion'))
        self.assertEqual(kind_of(consumable('Identify')), ('scroll', 'Identify'))
        self.assertIsNone(kind_of(consumable('Food Ration')))
        ring = forged('ring')
        self.assertEqual(kind_of(ring), ('ring', f"ring:{ring.material_type}"))
        self.assertIsNone(kind_of(forged('weapon')))

    def test_unknown_potion_shows_appearance(self) -> None:
        potion = consumable('Health Potion')
        desc = self.ident.appearances['Health Potion']
        self.assertEqual(self.ident.display_name(potion), f"{desc} potion")
        self.ident.identify(potion)
        self.assertEqual(self.ident.display_name(potion), 'Health Potion')

    def test_unknown_scroll_shows_label(self) -> None:
        scroll = consumable('Identify')
        self.assertEqual(self.ident.display_name(scroll), f"scroll labelled {self.ident.appearances['Identify']}")

    def test_unknown_ring_hides_material(self) -> None:
        ring = forged('ring')
        ring.enchant_known = True
        name = self.ident.display_name(ring)
        assert ring.material_type is not None
        self.assertNotIn(ring.material_type, name)
        self.assertTrue(name.startswith('+0 '))
        self.assertIn(self.ident.appearances[f"ring:{ring.material_type}"], name)

    def test_enchantment_and_curse_shown_only_when_known(self) -> None:
        sword = forged('weapon', enchantment=-2, cursed=True)
        self.assertEqual(self.ident.display_name(sword), sword.name)
        sword.curse_known = True
        self.assertEqual(self.ident.display_name(sword), f"cursed {sword.name}")
        sword.enchant_known = True
        self.assertEqual(self.ident.display_name(sword), f"cursed -2 {sword.name}")
        self.assertEqual(true_name(sword), f"-2 {sword.name} (cursed)")

    def test_food_and_plain_items_always_known(self) -> None:
        food = consumable('Food Ration')
        self.assertTrue(self.ident.is_fully_known(food))
        self.assertEqual(self.ident.display_name(food), 'Food Ration')

    def test_monster_entity_sees_real_names(self) -> None:
        monster = Entity(0, 0, 'o', 'Orc', 10, 1, 1)
        self.assertEqual(monster.item_name(consumable('Health Potion')), 'Health Potion')


class TestEnchantmentGeneration(unittest.TestCase):
    def test_forge_is_deterministic_per_rng(self) -> None:
        rng_a, rng_b = random.Random(9), random.Random(9)
        a = [forge_equipment(template('weapon'), rng=rng_a) for _ in range(20)]
        b = [forge_equipment(template('weapon'), rng=rng_b) for _ in range(20)]
        self.assertEqual([(x.name, x.enchantment, x.cursed) for x in a], [(x.name, x.enchantment, x.cursed) for x in b])

    def test_cursed_items_have_negative_enchantment(self) -> None:
        rng = random.Random(5)
        rolls = [roll_enchantment(rng) for _ in range(3000)]
        cursed = [e for e, c in rolls if c]
        self.assertTrue(all(e < 0 for e in cursed))
        self.assertTrue(all(e >= 0 for e, c in rolls if not c))
        rate = len(cursed) / len(rolls)
        self.assertAlmostEqual(rate, CURSE_CHANCE, delta=0.03)

    def test_generated_equipment_is_unidentified(self) -> None:
        item = forge_equipment(template('armor'), rng=random.Random(1))
        self.assertFalse(item.enchant_known)
        self.assertFalse(item.curse_known)

    def test_enchantment_adds_to_bonus(self) -> None:
        sword = forged('weapon', enchantment=2)
        self.assertEqual(sword.damage_bonus, sword.stat_boost + 2)
        armor = forged('armor', enchantment=-1)
        armor.enchantment = 0
        plain = armor.defense_bonus
        armor.enchantment = -1
        self.assertEqual(armor.defense_bonus, round(plain - 1, 1))
        self.assertEqual(armor.damage_bonus, 0)

    def test_equipment_pieces_do_not_stack(self) -> None:
        player = Entity(0, 0, '@', 'P', 10, 1, 1)
        a, b = forged('weapon'), forged('weapon')
        self.assertEqual(a.name, b.name)
        player.add_item(a)
        player.add_item(b)
        self.assertEqual(len(player.inventory), 2)
        self.assertTrue(player.remove_item(b))
        self.assertIn(a, player.inventory)
        self.assertNotIn(b, player.inventory)

    def test_equipment_dict_round_trip(self) -> None:
        sword = forged('weapon', enchantment=-3, cursed=True)
        sword.worn_turns = 7
        restored = Equipment.from_dict(sword.to_dict())
        self.assertEqual(
            (restored.enchantment, restored.cursed, restored.enchant_known, restored.curse_known, restored.worn_turns),
            (-3, True, False, False, 7),
        )

    def test_old_equipment_dict_loads_known(self) -> None:
        data = forged('weapon').to_dict()
        for key in ('enchantment', 'cursed', 'enchant_known', 'curse_known', 'worn_turns'):
            del data[key]
        restored = Equipment.from_dict(data)
        self.assertTrue(restored.enchant_known and restored.curse_known)
        self.assertEqual(restored.enchantment, 0)


class TestUsingIdentifies(unittest.TestCase):
    def test_quaffing_identifies_the_kind(self) -> None:
        game = make_game()
        potion = consumable('Mana Potion')
        game.player.add_item(potion)
        unknown = game.item_name(potion)
        self.assertNotEqual(unknown, 'Mana Potion')
        game.use_item(potion)
        self.assertEqual(game.item_name(consumable('Mana Potion')), 'Mana Potion')
        self.assertTrue(any(unknown in m and 'Mana Potion' in m for m in game.messages))

    def test_entity_use_item_identifies(self) -> None:
        player = Entity(0, 0, '@', 'P', 10, 1, 1)
        player.identification = Identification.generate(2)
        potion = consumable('Antidote')
        player.add_item(potion)
        player.use_item(potion)
        self.assertEqual(player.item_name(potion), 'Antidote')

    def test_wearing_a_ring_identifies_its_kind(self) -> None:
        game = make_game()
        ring = forged('ring')
        game.player.add_item(ring)
        self.assertFalse(game.identification.is_kind_known(ring))
        game.equip_item(ring)
        self.assertTrue(game.identification.is_kind_known(ring))
        self.assertIn(ring.name, game.item_name(ring))

    def test_starting_kit_is_known(self) -> None:
        game = make_game()
        for item in game.player.inventory:
            self.assertTrue(game.identification.is_fully_known(item), item.name)
        dagger = game.player.equipment['a']['item']
        assert dagger is not None
        self.assertEqual(game.item_name(dagger), f"+0 {dagger.name}")


class TestWornReveal(unittest.TestCase):
    def test_enchantment_known_after_n_turns(self) -> None:
        player = Entity(0, 0, '@', 'P', 10, 1, 1)
        player.identification = Identification.generate(4)
        helm = forged('helmet', enchantment=2)
        player.add_item(helm)
        player.equip_item(helm)
        for _ in range(ENCHANT_REVEAL_TURNS - 1):
            self.assertEqual(player.tick_worn_equipment(), [])
        self.assertFalse(helm.enchant_known)
        messages = player.tick_worn_equipment()
        self.assertTrue(helm.enchant_known)
        self.assertEqual(len(messages), 1)
        self.assertIn('+2', messages[0])

    def test_game_turns_tick_worn_equipment(self) -> None:
        game = make_game()
        h, w = 10, 20
        game.map = [['.'] * w for _ in range(h)]
        game.visible = [[True] * w for _ in range(h)]
        game.explored = [[True] * w for _ in range(h)]
        game.height, game.width = h, w
        game.player.x, game.player.y = 5, 5
        game.allow_enemy_spawning = False
        boots = forged('boots', enchantment=1)
        game.player.add_item(boots)
        game.equip_item(boots)
        for _ in range(ENCHANT_REVEAL_TURNS):
            game.process_turn()
        self.assertTrue(boots.enchant_known)


class TestIdentifyScroll(unittest.TestCase):
    def test_identify_scroll_identifies_chosen_item(self) -> None:
        game = make_game()
        scroll = consumable('Identify')
        sword = forged('weapon', enchantment=3)
        potion = consumable('Speed Potion')
        game.player.add_item(scroll)
        game.player.add_item(sword)
        game.player.add_item(potion)
        game.inventory_mode = True
        game.use_item(scroll)
        self.assertTrue(game.identify_mode)
        self.assertFalse(game.inventory_mode)
        self.assertTrue(game.identification.is_kind_known(scroll))
        candidates = [item for item, _ in game.identify_candidates()]
        self.assertEqual(candidates, [sword, potion])
        game.handle_input(ord('a'))
        self.assertFalse(game.identify_mode)
        self.assertTrue(sword.enchant_known and sword.curse_known)
        self.assertEqual(game.item_name(sword), f"+3 {sword.name}")
        self.assertFalse(game.identification.is_kind_known(potion))

    def test_identify_reveals_a_kind(self) -> None:
        game = make_game()
        game.player.add_item(consumable('Identify'))
        potion = consumable('Speed Potion')
        game.player.add_item(potion)
        game.use_item(consumable('Identify'))
        game.handle_input(ord('a'))
        self.assertEqual(game.item_name(potion), 'Speed Potion')

    def test_escape_wastes_the_scroll(self) -> None:
        game = make_game()
        game.player.add_item(consumable('Identify'))
        game.player.add_item(consumable('Speed Potion'))
        game.use_item(consumable('Identify'))
        game.handle_input(27)
        self.assertFalse(game.identify_mode)
        self.assertNotIn(consumable('Identify'), game.player.inventory)
        self.assertFalse(game.identification.is_kind_known(consumable('Speed Potion')))

    def test_nothing_to_identify(self) -> None:
        game = make_game()
        game.player.add_item(consumable('Identify'))
        game.use_item(consumable('Identify'))
        self.assertFalse(game.identify_mode)
        self.assertIn('nothing left to identify', game.messages[-1])


class TestCurses(unittest.TestCase):
    def setUp(self) -> None:
        self.game = make_game()
        self.player = self.game.player

    def test_cursed_weapon_sticks(self) -> None:
        cursed = forged('weapon', enchantment=-1, cursed=True)
        self.player.add_item(cursed)
        self.game.equip_item(cursed)
        self.assertIs(self.player.equipment['a']['item'], cursed)
        self.assertTrue(cursed.curse_known)
        self.assertIn('cursed', self.game.messages[-1])
        other = forged('weapon')
        self.player.add_item(other)
        self.game.equip_item(other)
        self.assertIs(self.player.equipment['a']['item'], cursed)
        self.assertIn(other, self.player.inventory)
        self.assertIn("can't remove", self.game.messages[-1])
        self.game.unequip_item('a')
        self.assertIs(self.player.equipment['a']['item'], cursed)
        self.assertIn("can't remove", self.player.equip(other, 'a'))
        self.assertIs(self.player.equipment['a']['item'], cursed)

    def test_cursed_ring_leaves_other_hand_free(self) -> None:
        cursed = forged('ring', cursed=True, enchantment=-1)
        self.player.add_item(cursed)
        self.player.equip_item(cursed)
        first = forged('ring', material_index=1)
        second = forged('ring', material_index=2)
        self.player.add_item(first)
        self.player.equip_item(first)
        self.player.add_item(second)
        self.player.equip_item(second)
        worn = {self.player.equipment['k']['item'], self.player.equipment['l']['item']}
        self.assertEqual(worn, {cursed, second})

    def test_remove_curse_scroll_frees_the_item(self) -> None:
        cursed = forged('armor', enchantment=-2, cursed=True)
        self.player.add_item(cursed)
        self.game.equip_item(cursed)
        scroll = consumable('Remove Curse')
        self.player.add_item(scroll)
        self.game.use_item(scroll)
        self.assertFalse(cursed.cursed)
        self.assertTrue(self.game.identification.is_kind_known(scroll))
        self.assertIn('helping you', ''.join(self.game.messages))
        self.game.unequip_item('f')
        self.assertIsNone(self.player.equipment['f']['item'])
        self.assertIn(cursed, self.player.inventory)
        self.assertEqual(cursed.enchantment, -2)

    def test_remove_curse_with_nothing_cursed(self) -> None:
        self.assertIn('need some help', self.player.remove_curse())


class TestMorgue(unittest.TestCase):
    def test_morgue_lists_real_names(self) -> None:
        game = make_game()
        sword = forged('weapon', enchantment=-2, cursed=True)
        game.player.add_item(sword)
        game.player.add_item(consumable('Speed Potion'))
        game.end_run(victory=False)
        text = Path(game.morgue_path).read_text()
        self.assertIn(f"-2 {sword.name} (cursed)", text)
        self.assertIn('Speed Potion', text)


class TestSaveLoad(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.sm = SaveManager(save_dir=self._tmp.name)

    def _prepare(self, game: Game) -> None:
        h, w = 10, 20
        game.map = [['#'] * w for _ in range(h)]
        game.visible = [[False] * w for _ in range(h)]
        game.explored = [[False] * w for _ in range(h)]
        game.height, game.width = h, w
        game.stairs_up_x, game.stairs_up_y = 3, 3
        game.stairs_x, game.stairs_y = 10, 4

    def test_mapping_and_knowledge_survive(self) -> None:
        game = make_game()
        self._prepare(game)
        potion = consumable('Greater Mana Potion')
        game.identification.identify(potion)
        sword = forged('weapon', enchantment=-2, cursed=True)
        sword.curse_known = True
        sword.worn_turns = 12
        game.player.add_item(sword)
        floor_scroll = consumable('Light')
        floor_scroll.x, floor_scroll.y = 4, 4
        game.items.append(floor_scroll)
        names_before = game.item_name(floor_scroll), game.item_name(sword)
        self.sm.save_game(game, slot=1)

        loaded = make_game()
        self.sm.load_game(loaded, slot=1)
        self.assertEqual(loaded.identification.appearances, game.identification.appearances)
        self.assertEqual(loaded.identification.known, game.identification.known)
        self.assertEqual(loaded.identification.seed, game.identification.seed)
        loaded_sword = next(i for i in loaded.player.inventory if isinstance(i, Equipment) and i.name == sword.name)
        self.assertEqual((loaded.item_name(loaded.items[0]), loaded.item_name(loaded_sword)), names_before)
        self.assertEqual(loaded_sword.worn_turns, 12)
        self.assertTrue(loaded_sword.cursed)

    def test_save_version(self) -> None:
        game = make_game()
        self._prepare(game)
        self.sm.save_game(game, slot=2)
        data = json.loads((Path(self._tmp.name) / 'save_2.json').read_text())
        self.assertEqual(data['version'], SAVE_VERSION)
        self.assertIn('identification', data)

    def test_old_save_is_migrated(self) -> None:
        game = make_game()
        self._prepare(game)
        potion = consumable('Strength Elixir')
        game.player.add_item(potion)
        floor_potion = consumable('Dexterity Elixir')
        floor_potion.x, floor_potion.y = 4, 4
        game.items.append(floor_potion)
        self.sm.save_game(game, slot=3)
        path = Path(self._tmp.name) / 'save_3.json'
        data = json.loads(path.read_text())
        data['version'] = '2.0'
        del data['identification']
        for entry in data['player']['inventory']:
            for key in ('enchantment', 'cursed', 'enchant_known', 'curse_known', 'worn_turns'):
                entry.pop(key, None)
        path.write_text(json.dumps(data))

        loaded = make_game()
        self.sm.load_game(loaded, slot=3)
        self.assertEqual(loaded.item_name(consumable('Strength Elixir')), 'Strength Elixir')
        self.assertNotEqual(loaded.item_name(loaded.items[0]), 'Dexterity Elixir')
        for item in loaded.player.inventory:
            self.assertTrue(loaded.identification.is_fully_known(item), item.name)

    def test_migrate_identification_knows_worn_items(self) -> None:
        player = Entity(0, 0, '@', 'P', 10, 1, 1)
        ring = forged('ring')
        player.equipment['k']['item'] = ring
        ident = migrate_identification(player)
        self.assertTrue(ident.is_fully_known(ring))


if __name__ == '__main__':
    unittest.main()

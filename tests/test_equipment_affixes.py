from __future__ import annotations

from curses import KEY_NPAGE
from unittest import TestCase
from unittest.mock import MagicMock, patch

from classes import rng
from classes.ecs import ACTION_COST
from classes.entity import Entity
from classes.equipment_affixes import AFFIXES, apply_weapon_affixes, regenerate_from_gear
from classes.game import Game
from classes.identification import Identification, true_name
from classes.item import Equipment, Item
from classes.item_info import describe_item
from classes.item_loader import all_artifacts, all_equipment, all_materials, artifact_caches, forge_equipment
from classes.item_loader import create_artifact, materials_for
from classes.map_generator import RoomType
from classes.save_manager import migrate_gear
from classes.shop import item_value
from tests.test_save_manager import make_save_game


def gear(base: str, *affixes: str, material: str = 'Copper') -> Equipment:
    template = next(item for item in all_equipment if item.name == base)
    mat = next(mat for mat in all_materials if mat.name == material)
    piece = forge_equipment(template, mat, enchant=False)
    for name in affixes:
        assert piece.add_affix(AFFIXES[name])
    return piece


class TestCompositeGear(TestCase):
    def test_depth_curve_and_material_groups(self) -> None:
        dagger = next(t for t in all_equipment if t.name == 'Dagger')
        bow = next(t for t in all_equipment if t.name == 'Horsebow')
        source = rng.Random(1714)
        shallow = [forge_equipment(dagger, depth=1, rng=source) for _ in range(1000)]
        deep = [forge_equipment(dagger, depth=18, rng=source) for _ in range(1000)]
        self.assertTrue(any(i.name == 'Copper Dagger' and not i.affixes and not i.cursed for i in shallow))
        self.assertFalse(any(i.stat_boost >= 13 or i.enchantment > 0 for i in shallow))
        self.assertFalse(any(a.kind == 'enchantment' for i in shallow for a in i.affixes))
        self.assertTrue(any(i.material_type == 'Adamantine' for i in deep))
        magical = sum(i.enchantment > 0 or any(a.kind == 'enchantment' for a in i.affixes) for i in deep)
        self.assertTrue(40 <= magical <= 120, magical)
        self.assertTrue(any(len(i.affixes) > 1 for i in deep))
        valid = {mat.name for mat in materials_for(bow)}
        self.assertNotIn('Copper', valid)
        self.assertTrue(all(forge_equipment(bow, depth=10, rng=source).material_type in valid for _ in range(40)))

    def test_known_mod_and_hidden_magic_have_separate_names_stats_and_value(self) -> None:
        dagger = gear('Dagger', 'honed', 'embers')
        self.assertEqual((dagger.base_item, dagger.material_type, dagger.damage_bonus), ('Dagger', 'Copper', 5))
        self.assertFalse(dagger.add_affix(AFFIXES['razor_edge']))
        self.assertFalse(dagger.add_affix(AFFIXES['mending']))
        player = Entity(0, 0, '@', 'Player', 100, 0, 0)
        player.identification = Identification.generate(seed=23)
        dagger.enchant_known = False
        self.assertEqual(player.item_name(dagger), 'Honed Copper Dagger')
        self.assertFalse(any('Embers' in line for line in describe_item(player, dagger)))
        unknown_value = item_value(dagger)
        player.identification.identify_fully(dagger)
        self.assertIn('Honed Copper Dagger of Embers', true_name(dagger))
        self.assertTrue(any('3 turns' in line for line in describe_item(player, dagger)))
        self.assertEqual(item_value(dagger) - unknown_value, AFFIXES['embers'].value)

    def test_artifact_specs_resolve_and_every_affix_has_a_base(self) -> None:
        self.assertEqual(len(all_artifacts), len({a.name for a in all_artifacts}))
        for affix in AFFIXES.values():
            with self.subTest(affix=affix.id):
                self.assertTrue(any(affix.fits(piece) for piece in all_equipment))
                self.assertTrue(affix.text())
        for entry in artifact_caches:
            with self.subTest(artifact=entry.name):
                item = create_artifact(entry.name)
                assert isinstance(item, Equipment)
                self.assertTrue(item.affixes)
                self.assertTrue(all(a.min_depth <= entry.min_depth for a in item.affixes))
                self.assertIsNot(item, create_artifact(entry.name))


class TestGearInGame(TestCase):
    def setUp(self) -> None:
        screen = MagicMock()
        screen.getmaxyx.return_value = (10, 40)
        self.game = make_save_game(screen)
        self.game.allow_enemy_spawning = False
        self.player = self.game.player

    def test_worn_recovery_stacks_and_caps(self) -> None:
        self.player.health = self.player.mana = 1
        robe = gear('Robe', 'renewal', 'clarity', material='Linen')
        amulet = gear('Torc', 'mending', 'well', material='Amber')
        self.player.add_item(robe)
        self.player.add_item(amulet)
        regenerate_from_gear(self.player)
        self.assertEqual((self.player.health, self.player.mana), (1, 1))
        self.game.use_item(robe)
        self.game.use_item(amulet)
        regenerate_from_gear(self.player)
        self.assertAlmostEqual(self.player.health, 1.45)
        self.assertAlmostEqual(self.player.mana, 1.32)
        self.player.health = self.player.max_health - 0.05
        self.player.mana = self.player.max_mana - 0.05
        self.game.process_turn()
        self.assertEqual(self.player.health, self.player.max_health)
        self.assertEqual(self.player.mana, self.player.max_mana)

    def test_all_affixes_and_artifacts_work_when_used(self) -> None:
        sources: list[tuple[Equipment, int]] = []
        for affix in AFFIXES.values():
            base = next(item for item in all_equipment if affix.fits(item) and not item.affixes)
            sources.append((gear(base.name, affix.id, material=materials_for(base)[0].name), affix.min_depth))
        cache_depths = {entry.name: entry.min_depth for entry in artifact_caches}
        for artifact in all_artifacts:
            item = create_artifact(artifact.name)
            assert item is not None
            if isinstance(item, Equipment):
                sources.append((item, cache_depths.get(item.name, 1)))
            else:
                self.player.add_item(item)
                self.game.use_item(item)
                self.assertIn('must be returned to Millhaven', self.game.messages[-1])
                self.assertIn(item, self.player.inventory)

        for item, depth in sources:
            with self.subTest(item=item.name, affixes=[a.id for a in item.affixes]):
                self.game.dungeon_level = depth
                self.player.health = self.player.mana = 1
                restored = Equipment.from_dict(item.to_dict())
                self.assertEqual(restored.affixes, item.affixes)
                self.player.add_item(restored)
                self.game.use_item(restored)
                slot = next(key for key, slot in self.player.equipment.items() if slot['item'] is restored)
                self.assertTrue(all(affix.text() in '\n'.join(describe_item(self.player, restored))
                                    for affix in restored.affixes))

                target = Entity(8, 4, 'o', 'Target', 500, 0, 0)
                target.abilities.resistances['physical'] = 1.0
                self.game.enemies = [target]
                with patch('classes.rng.random', return_value=0.0), patch.object(self.game, 'process_turn'):
                    if restored.slot == 'weapon':
                        self.game.combat(self.player, target)
                    elif restored.slot == 'missile weapon':
                        ammo = self.game.create_ammo_for(restored)
                        assert ammo is not None
                        self.player.add_item(ammo)
                        self.game._fire_at(target.x, target.y)  # pyright: ignore[reportPrivateUsage]

                for affix in restored.affixes:
                    if affix.effect == 'poison':
                        self.assertEqual(target.status_comp.magnitude('poison'), affix.power)
                        self.assertEqual(target.status_comp.turns('poison'), affix.turns)
                    elif affix.effect == 'burn':
                        self.assertEqual(target.status_comp.magnitude('burn'), affix.power)
                        self.assertEqual(target.status_comp.turns('burn'), affix.turns)
                    elif affix.effect == 'freeze':
                        self.assertEqual(target.status_comp.turns('chill'), affix.turns)
                        self.assertEqual(target.health, target.max_health - affix.power)
                    elif affix.effect == 'arcane':
                        self.assertEqual(target.health, target.max_health - affix.power)
                    elif affix.effect == 'accuracy':
                        self.assertEqual(restored.attack_accuracy, restored.accuracy_bonus + affix.power)
                    elif affix.effect == 'damage':
                        self.assertEqual(restored.damage_bonus, restored.stat_boost + restored.enchantment + affix.power)
                    elif affix.effect == 'defense':
                        self.assertGreaterEqual(restored.defense_bonus, affix.power)

                self.game.enemies = []
                from classes.spell_system import mana_regen_per_turn
                self.game.process_turn()
                self.assertAlmostEqual(self.player.health, 1 + restored.affix_power('health_regen')
                                       + int(self.game.turn_count % 10 == 0))
                self.assertAlmostEqual(self.player.mana, 1 + restored.affix_power('mana_regen')
                                       + mana_regen_per_turn(self.player.willpower), places=4)
                self.game.unequip_item(slot)

    def test_named_gear_keeps_its_magic_when_found_or_loaded(self) -> None:
        for template in (item for item in all_equipment if item.affixes):
            with self.subTest(item=template.name):
                forged = forge_equipment(template, depth=1, enchant=False)
                self.assertEqual(forged.affixes, template.affixes)
                old = forged.to_dict()
                old.pop('affixes')
                self.assertEqual(Equipment.from_dict(old).affixes, template.affixes)

    def test_offhand_coating_and_fire_immunity(self) -> None:
        target = Entity(6, 4, 'o', 'Target', 200, 0, 0)
        target.abilities.resistances = {'fire': 1.0}
        dagger = gear('Dagger', 'venom_coat', 'embers')
        self.player.skills.values['Dual Wielding'] = 100
        self.player.equipment['e']['item'] = dagger
        with patch('classes.rng.random', return_value=0.0):
            self.game.combat_system.combat(self.player, target, self.game.messages, offhand=True)
        self.assertEqual(target.status_comp.turns('poison'), 3)
        self.assertEqual(target.status_comp.turns('burn'), 0)

    def test_rime_launcher_and_thrown_ember_weapon(self) -> None:
        target = Entity(8, 4, 'o', 'Target', 200, 0, 0)
        self.game.enemies = [target]
        bow = gear('Horsebow', 'rime', material='Ashwood')
        self.player.equipment['b']['item'] = bow
        arrows = self.game.create_ammo_for(bow)
        assert arrows is not None
        self.player.add_item(arrows, 2)
        self.player.add_item(dagger := gear('Dagger', 'embers'))
        with patch('classes.rng.random', return_value=0.0):
            self.game._fire_at(8, 4)  # pyright: ignore[reportPrivateUsage]
            self.assertEqual(target.energy_comp.energy, ACTION_COST // 2)
            self.assertEqual(target.status_comp.turns('chill'), 1)
            self.game._throw_at(dagger, target.x, target.y)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(target.status_comp.turns('burn'), 2)
        self.assertEqual(target.status_comp.turns('chill'), 0)

    def test_burning_target_dies_through_turn_system(self) -> None:
        target = Entity(8, 4, 'o', 'Target', 2, 0, 0)
        target.gold_reward = 17
        self.game.enemies = [target]
        apply_weapon_affixes(gear('Dagger', 'embers'), target, self.game.messages)
        prior_gold = self.player.money
        self.game.process_turn()
        self.assertNotIn(target, self.game.enemies)
        self.assertEqual(self.player.money - prior_gold, 17)

    def test_each_side_dungeon_places_its_artifact_at_the_end_once(self) -> None:
        game = self.game
        game.map_generator.room_types = {0: RoomType.BOSS_ARENA}
        for entry in artifact_caches:
            if entry.dungeon is None:
                continue
            with self.subTest(dungeon=entry.dungeon):
                game.dungeon_id = entry.dungeon
                game.dungeon_level = entry.min_depth
                for _ in range(2):
                    game._spawn_by_content_types()  # pyright: ignore[reportPrivateUsage]
                self.assertEqual(sum(i.name == entry.name for i in game.items), 1)

    def test_save_preserves_affixes_status_loot_and_artifact_placement(self) -> None:
        game = self.game
        game.dungeon_level = 12
        with patch('classes.rng.random', return_value=0.0):
            self.assertTrue(game._place_artifact_cache([(7, 4)]))  # pyright: ignore[reportPrivateUsage]
        target = Entity(8, 4, 'o', 'Target', 200, 0, 0)
        game.enemies = [target]
        dagger = gear('Dagger', 'venom_coat', 'embers')
        target.loot = [dagger]
        apply_weapon_affixes(dagger, target, game.messages)
        self.assertFalse(game.items[0].seen)
        game.update_fov()
        game.save_manager.save_game(game, 1)
        loaded = Game.create_minimal(24, 80, None)
        game.save_manager.load_game(loaded, 1)
        self.assertEqual(loaded.placed_artifacts, game.placed_artifacts)
        saved_target = loaded.enemies[0]
        self.assertEqual(saved_target.loot[0].to_dict(), dagger.to_dict())
        self.assertEqual(saved_target.status_comp.turns('burn'), 3)
        self.assertEqual(saved_target.status_comp.turns('poison'), 3)
        self.assertEqual(loaded.items[0].to_dict(), game.items[0].to_dict())

    def test_old_equipment_and_artifact_migrate(self) -> None:
        old = {'name': 'Copper Dagger', 'slot': 'weapon', 'body_part': 'hands', 'stat_boost': 4,
               'material_type': 'Copper', 'enchantment': 2}
        restored = Equipment.from_dict(old)
        self.assertEqual((restored.base_item, restored.damage_bonus, restored.affixes), ('Dagger', 6, ()))
        migrated = Item.from_dict({'name': 'Silkweave Shroud', 'x': 3, 'y': 4})
        assert isinstance(migrated, Equipment)
        self.assertEqual((migrated.slot, migrated.x, migrated.y), ('cloak', 3, 4))
        save = {'version': '2.18'}
        migrate_gear(save)
        self.assertEqual(save['placed_artifacts'], [])

    def test_examine_scroll_exposes_long_affix_descriptions(self) -> None:
        self.game.examined_item = gear('Dagger', 'venom_coat', 'balanced', 'embers')
        lines = self.game.renderer.examine_display_lines(40)
        self.assertTrue(all(len(line) < 40 for line in lines))
        self.assertGreater(len(lines), 9)
        self.game.handle_input(KEY_NPAGE)
        self.assertGreater(self.game.examine_offset, 0)


class TestRegenDrops(TestCase):
    def test_health_and_mana_regen_both_roll_on_found_gear(self) -> None:
        """Both recovery enchantments are in the random drop pool, on armour and jewelry."""
        for effect in ('health_regen', 'mana_regen'):
            droppable = [a for a in AFFIXES.values() if a.effect == effect and a.kind == 'enchantment'
                         and a.weight > 0]
            self.assertTrue(droppable, effect)
            slots = {slot for a in droppable for slot in a.slots}
            self.assertTrue({'armor', 'ring', 'amulet'} <= slots, effect)
            self.assertLessEqual(min(a.min_depth for a in droppable), 3)
        ring = next(t for t in all_equipment if t.slot == 'ring')
        source = rng.Random(77)
        found = {a.effect for _ in range(6000)
                 for a in forge_equipment(ring, depth=12, rng=source).affixes}
        self.assertTrue({'health_regen', 'mana_regen'} <= found, found)

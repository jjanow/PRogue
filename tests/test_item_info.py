"""Item descriptions for the examine command (classes/item_info.py) and item glyphs."""
from __future__ import annotations

from unittest import TestCase
from unittest.mock import MagicMock, call, patch

from classes.entity import Entity
from classes.game import Game
from classes.identification import Identification
from classes.item import Equipment, Item
from classes.item_info import EFFECT_TEXT, describe_item, effect_text
from classes.item_loader import (
    all_ammo, all_consumables, consumable_min_depths, consumables_for_depth, create_ammo,
    create_effect, spellbook_spells,
)
from classes.renderer import AMMO_ICON, BOOK_ICON, CONSUMABLE_ICONS
from classes.targeting import describe_tile
from tests.test_save_manager import make_save_game


def _consumable(material: str, effect: str | None = None) -> Item:
    return next(c for c in all_consumables
                if c.material_type == material and (effect is None or c.effect_type == effect))


def _player(known: bool) -> Entity:
    player = Entity(5, 5, '@', 'Tester', 100, 0, 0)
    player.identification = Identification.generate(7)
    if known:
        for item in all_consumables:
            player.identification.identify(item)
    return player


def _sword() -> Equipment:
    sword = Equipment("Iron Longsword", 'weapon', 'hand', 3, damage={'min': 2, 'max': 8}, weight=8,
                      material_type='Iron', gold_value=40)
    sword.skill = 'Swords'
    return sword


def test_unknown_potion_hides_its_effect() -> None:
    potion = _consumable('potion', 'heal')
    lines = describe_item(_player(known=False), potion)
    text = " ".join(lines)
    assert lines[0] != potion.name  # the appearance, not the true name
    assert "don't know what it does" in text
    assert "health" not in text


def test_known_potion_says_what_it_does() -> None:
    potion = _consumable('potion', 'heal')
    lines = describe_item(_player(known=True), potion, count=3)
    assert lines[0] == f"{potion.name} (x3)"
    assert f"Restores {int(potion.value or 0)} health." in lines
    assert lines[-1].startswith(f"Weight {potion.weight}")


def test_food_is_described_as_food() -> None:
    food = _consumable('food')
    lines = describe_item(_player(known=True), food)
    assert any(line.startswith("Food:") for line in lines)
    assert any("hunger" in line for line in lines)


def test_spellbook_names_its_spell() -> None:
    book = _consumable('book')
    lines = describe_item(_player(known=True), book)
    assert any(line.startswith("Teaches ") for line in lines)
    assert spellbook_spells[book.name]


def test_weapon_shows_damage_and_skill() -> None:
    lines = describe_item(_player(known=True), _sword())
    assert "Damage 2-8, Swords skill." in lines
    assert "Damage bonus +3." in lines


def test_unknown_enchantment_and_curse_stay_unknown() -> None:
    sword = _sword()
    sword.enchantment, sword.cursed = 2, True
    sword.enchant_known = sword.curse_known = False
    text = " ".join(describe_item(_player(known=True), sword))
    assert "enchantment is unknown" in text
    assert "whether it is cursed" in text
    assert "+5" not in text and "is cursed:" not in text


def test_known_curse_is_shown() -> None:
    sword = _sword()
    sword.cursed = True
    assert any("cursed" in line for line in describe_item(_player(known=True), sword))


def test_ammo_description() -> None:
    arrows = create_ammo(next(a for a in all_ammo if a.ammo_type == 'arrow'), 12)
    lines = describe_item(_player(known=True), arrows, 12)
    assert any(line.startswith("Ammunition for arrow launchers") for line in lines)


def test_effect_text_fills_value_and_duration() -> None:
    item = Item("Test", create_effect('boost_strength', 2, 50), duration=50, value=2,
                effect_type='boost_strength')
    assert effect_text(item) == "Raises Strength by 2 for 50 turns."
    assert effect_text(Item("Rock", None)) is None


def test_every_consumable_effect_has_text() -> None:
    effects = {c.effect_type for c in all_consumables if c.effect_type and c.effect_type != 'learn_spell'}
    assert effects <= set(EFFECT_TEXT)


# --- glyphs -----------------------------------------------------------------

def test_consumable_glyphs(minimal_game: Game) -> None:
    icon = minimal_game.renderer._icon_for  # pyright: ignore[reportPrivateUsage]
    assert icon(_consumable('potion')) == '!'
    assert icon(_consumable('food')) == ','
    assert icon(_consumable('herb')) == ';'
    assert icon(_consumable('scroll')) == '?'
    assert icon(_consumable('book')) == BOOK_ICON


def test_food_and_herbs_do_not_look_like_potions_or_other_things() -> None:
    from classes.renderer import ARTIFACT_ICON, ITEM_ICONS
    from classes.targeting import _TILE_NAMES  # pyright: ignore[reportPrivateUsage]
    # Item glyphs, map tiles and features (the fountain '~' is named elsewhere).
    others = set(ITEM_ICONS.values()) | {ARTIFACT_ICON, AMMO_ICON, '~'} | set(_TILE_NAMES)
    for material in ('food', 'herb'):
        glyph = CONSUMABLE_ICONS[material]
        assert glyph != '!' and glyph not in others
    assert CONSUMABLE_ICONS['scroll'] not in others
    # Deliberate exemption (Angband style): scrolls and spellbooks share '?', books drawn cyan.
    assert CONSUMABLE_ICONS['scroll'] == BOOK_ICON


def test_unknown_kind_hides_its_value() -> None:
    potion = _consumable('potion', 'heal')
    lines = describe_item(_player(known=False), potion)
    assert lines[-1] == f"Weight {potion.weight}."
    assert not any("gold" in line for line in lines)


def test_unknown_ring_hides_its_power() -> None:
    ring = Equipment("Silver Ring", 'ring', 'finger', 4, weight=1, material_type='Silver', gold_value=200)
    player = _player(known=False)
    assert player.identification is not None and not player.identification.is_kind_known(ring)
    text = " ".join(describe_item(player, ring))
    assert "don't know what it does" in text
    assert "Defense" not in text and "+4" not in text and "200" not in text
    player.identification.identify(ring)
    text = " ".join(describe_item(player, ring))
    assert "Defense +0.4." in text


class TestMagicConsumables(TestCase):
    def setUp(self) -> None:
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 80)
        self.game = make_save_game(screen)
        self.game.allow_enemy_spawning = False
        self.game.player.inventory.clear()

    def use_inventory(self, item: Item) -> None:
        game = self.game
        game.player.add_item(item)
        game.open_inventory()
        items = game.player.get_inventory_items()
        index = next(i for i, (entry, _) in enumerate(items) if entry == item)
        game.handle_input(ord('a') + index)
        self.assertNotIn(item, game.player.inventory)

    def test_each_restorative_and_elixir_from_the_inventory(self) -> None:
        player = self.game.player
        for item in all_consumables:
            effect = item.effect_type or ''
            if effect not in ('heal', 'restore_mana', 'cure_poison', 'satiate') and not effect.startswith('boost_'):
                continue
            with self.subTest(item=item.name):
                depth = consumable_min_depths.get(item.name, 1)
                self.game.dungeon_level = depth
                self.assertIn(item, consumables_for_depth(depth))
                if depth > 1:
                    self.assertNotIn(item, consumables_for_depth(depth - 1))
                player.max_health = player.max_mana = 250
                player.health = player.mana = 1
                player.hunger = 500
                player.apply_poison(2, 5)
                value = item.value or 0
                if effect == 'cure_poison':
                    self.use_inventory(item)
                    self.assertFalse(player.poisoned)
                elif effect == 'heal':
                    self.use_inventory(item)
                    self.assertEqual(player.health, 1 + value)
                elif effect == 'restore_mana':
                    self.use_inventory(item)
                    self.assertEqual(player.mana, 1 + value)
                elif effect == 'satiate':
                    self.use_inventory(item)
                    self.assertEqual(player.hunger, 500 - value)
                else:
                    stat = effect.removeprefix('boost_')
                    before = player.get_stat(stat)
                    self.use_inventory(item)
                    self.assertEqual(player.get_stat(stat), before + value)
                    self.assertEqual(player.status_comp.boosts[stat]['duration'], item.duration)
                    player.update_temporary_boosts(item.duration or 0)
                    self.assertEqual(player.get_stat(stat), before)
                self.assertTrue(self.game.identification.is_kind_known(item))
                self.assertIn(effect_text(item), describe_item(player, item))

    def test_detect_magic_reveals_floor_items_without_identifying_them(self) -> None:
        game = self.game
        potion = Item.from_dict(_consumable('potion', 'restore_mana').to_dict())
        far_potion = Item.from_dict(potion.to_dict())
        scrap = Item('Scrap Metal', None)
        for item, x in ((potion, 9), (scrap, 10), (far_potion, 15)):
            game.place_on_floor(item, x, 4)
            item.seen = False
        game.map[4][7] = '#'
        game.update_fov()
        self.assertFalse(game.visible[4][9])
        self.use_inventory(_consumable('scroll', 'detect_magic'))
        self.assertTrue(potion.seen and game.explored[4][9])
        self.assertFalse(scrap.seen or far_potion.seen or game.explored[4][10] or game.explored[4][15])
        self.assertFalse(game.identification.is_kind_known(potion))
        self.assertFalse(game.visible[4][9])
        self.assertIn(game.item_name(potion), ' '.join(describe_tile(game, 9, 4)))

    def test_light_expands_sight_until_it_wears_off(self) -> None:
        game = self.game
        game.rooms = []
        game.update_fov()
        self.assertFalse(game.visible[4][10])
        light = _consumable('scroll', 'light')
        self.use_inventory(light)
        self.assertTrue(game.visible[4][10])
        self.assertIn('Lit', game.renderer.status_labels())
        for _ in range(light.duration or 0):
            game.process_turn()
        self.assertFalse(game.visible[4][10])
        self.assertTrue(game.explored[4][10])

    def test_speed_potions_reduce_enemy_actions_until_expiration(self) -> None:
        game = self.game
        fast = Entity(8, 4, 'g', 'Pursuer', 100, 0, 0)
        slow = Entity(8, 5, 'o', 'Crawler', 100, 0, 0)
        slow.speed = 50
        game.enemies = [fast, slow]
        for name, actions_over_six_turns in (('Speed Potion', 4), ('Greater Speed Potion', 3)):
            with self.subTest(name=name), patch.object(game.ai_system, 'run_action') as act:
                potion = next(item for item in all_consumables if item.name == name)
                fast.energy_comp.energy = slow.energy_comp.energy = 0
                self.use_inventory(potion)
                self.assertIn('Hasted', game.renderer.status_labels())
                game.process_turn()
                act.assert_not_called()
                for _ in range(5):
                    game.process_turn()
                self.assertEqual(act.call_args_list.count(call(fast, game)), actions_over_six_turns)
                self.assertEqual(act.call_args_list.count(call(slow, game)), actions_over_six_turns // 2)
                game.player.update_temporary_boosts(potion.duration or 0)
                game.process_turn()
                self.assertEqual(act.call_args_list.count(call(fast, game)), actions_over_six_turns + 1)

    def test_old_trophies_load_with_usable_magic(self) -> None:
        game = self.game
        lens = Item.from_dict({'name': 'Enchanted Lens', 'material_type': 'crystal'})
        crystal = Item.from_dict({'name': 'Power Crystal', 'material_type': 'crystal'})
        game.player.max_mana = 100
        game.player.mana = 2
        self.use_inventory(crystal)
        self.assertEqual(game.player.mana, 14)
        game.place_on_floor(crystal, 8, 4)
        crystal.seen = False
        self.use_inventory(lens)
        self.assertTrue(game.items[0].seen)

    def test_toxic_blood_can_be_thrown_and_resisted(self) -> None:
        game = self.game
        for resist, damage in ((0.5, 1), (1.0, 0)):
            with self.subTest(resist=resist), patch.object(game.ai_system, 'run_action'):
                vial = Item.from_dict({'name': 'Toxic Blood', 'material_type': 'organic'})
                self.assertIn('shatters on impact', '\n'.join(describe_item(game.player, vial)))
                target = Entity(8, 4, 'g', 'Target', 100, 0, 0)
                target.abilities.resistances['poison'] = resist
                game.enemies = [target]
                game.update_fov()
                game.player.add_item(vial)
                game.start_throw()
                game.handle_input(ord('a'))
                game.handle_input(9)
                game.handle_input(10)
                self.assertNotIn(vial, game.player.inventory)
                self.assertEqual(target.health, target.max_health - damage)
                self.assertEqual(target.status_comp.poison_turns, 3 if damage else 0)

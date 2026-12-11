"""Item descriptions for the examine command (classes/item_info.py) and item glyphs."""
from __future__ import annotations

from classes.entity import Entity
from classes.game import Game
from classes.identification import Identification
from classes.item import Equipment, Item
from classes.item_info import EFFECT_TEXT, describe_item, effect_text
from classes.item_loader import all_ammo, all_consumables, create_ammo, create_effect, spellbook_spells
from classes.renderer import AMMO_ICON, BOOK_ICON, CONSUMABLE_ICONS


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
    assert "Grants +4" in text and "Defense" in text

"""The character sheet shows the numbers the game uses: each is checked against what combat, movement
and the rest do with it, over varied characters."""
from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from typing import Any, cast
from unittest.mock import patch

import curses
import pytest

from classes import backgrounds, bonuses, character_sheet, effects, rng, skill_system
from classes.bonuses import total
from classes.character_sheet import COMBAT_PAGE, Entry, attribute_entries, combat_entries, other_entries, sheet_pages
from classes.class_loader import all_classes, apply_class
from classes.combat_system import CombatSystem
from classes.entity import Entity
from classes.equipment_affixes import gear_recovery
from classes.game import Game
from classes.item_loader import all_equipment, all_materials, forge_equipment
from classes.traps import _trap_sense  # pyright: ignore[reportPrivateUsage]

CHARACTERS = range(24)


def approx(expected: object, **margin: float) -> Any:
    """``pytest.approx`` with a known type (pyright strict)."""
    return cast(Any, pytest).approx(expected, **margin)


def _varied(game: Game, number: int) -> Entity:
    """A character of any class, background, traits, skills, gear, effects and hunger."""
    rng.seed(number)
    p = game.player
    p.skills.learns = True
    for stat in ('strength', 'dexterity', 'constitution', 'intelligence', 'willpower', 'perception', 'appearance'):
        setattr(p, stat, rng.randint(3, 22))
    p.level = rng.randint(1, 12)
    apply_class(p, all_classes[number % len(all_classes)])
    backgrounds.apply_background(p, rng.choice(sorted(backgrounds.BACKGROUNDS)))
    backgrounds.apply_traits(p, rng.sample(sorted(backgrounds.TRAITS), number % 3))
    for skill in skill_system.skill_names():
        if rng.random() < 0.5:
            p.skills.values[skill] = rng.randint(1, 1000)
    for slot in p.equipment.values():
        pieces = [e for e in all_equipment if e.slot == slot['name']]
        if pieces and rng.random() < 0.6:
            slot['item'] = forge_equipment(rng.choice(pieces), rng.choice(all_materials))
    if number % 4 == 1:
        p.equipment['e']['item'] = forge_equipment(next(e for e in all_equipment if e.name == 'Dagger'), all_materials[1])
    for effect, turns, amount in (('boost_strength', 9, 4), ('chill', 5, 1), ('shielded', 7, 3), ('haste', 6, 25),
                                  ('light', 6, 2)):
        if rng.random() < 0.4:
            effects.apply(p, effect, turns, amount)
    p.hunger = rng.choice([0, 100, 320])
    p.skills.learns = False  # practice would move the numbers between two blows
    return p


@pytest.fixture(params=CHARACTERS)
def varied_game(request: pytest.FixtureRequest, minimal_game: Game) -> Iterator[Game]:
    _varied(minimal_game, request.param)
    yield minimal_game


def _by_label(entries: list[Entry]) -> dict[str, Entry]:
    return {entry.label: entry for entry in entries}


def _dummy() -> Entity:
    target = Entity(6, 5, 'd', 'dummy', 10000, 0, 0)
    target.dexterity = target.constitution = target.level = 0
    target.ai_state.state = 'alerted'
    return target


def test_every_total_is_the_sum_of_its_sources(varied_game: Game) -> None:
    p = varied_game.player
    groups = dict(combat_entries(varied_game))
    entries = attribute_entries(p) + other_entries(varied_game) + [e for group in groups.values() for e in group]
    for entry in entries:
        if entry.sources:
            assert entry.value == approx(total(entry.sources), abs=0.051 if entry.label == 'Defense' else 1e-9), entry.label
    assert groups['Defending'][0].value == round(total(groups['Defending'][0].sources), 1)


def test_attributes_and_pace(varied_game: Game) -> None:
    p = varied_game.player
    shown = _by_label(attribute_entries(p))
    for label, entry in shown.items():
        assert entry.value == p.get_stat(label.lower())
    assert effects.monster_time_scale(p) == approx(p.speed / shown['Speed'].value / effects.speed_factor(p))


def test_melee_numbers_are_the_ones_a_blow_uses(varied_game: Game) -> None:
    p = varied_game.player
    groups = [(heading, _by_label(entries)) for heading, entries in combat_entries(varied_game)]
    for heading, entries in groups:
        if not heading.startswith(('Melee', 'Off hand')):
            continue
        offhand = heading.startswith('Off hand')
        chance = 1 / (1 + math.exp(-entries['To hit'].value / 5))
        for roll, lands in ((chance - 1e-6, True), (chance + 1e-6, False)):
            target = _dummy()
            with patch('classes.combat_system.random.random', return_value=roll):
                CombatSystem.combat(p, target, [], offhand)
            assert (target.health < 10000) is lands
        dealt: list[int] = []
        for pick in (min, max):
            target, messages = _dummy(), list[str]()
            with patch('classes.combat_system.random.random', return_value=0.0), \
                 patch('classes.combat_system.random.randint', side_effect=pick), \
                 patch('classes.combat_system.apply_weapon_affixes'):
                CombatSystem.combat(p, target, messages, offhand)
            dealt.append(int(10000 - target.health))
        assert entries['Damage'].text == f"{dealt[0]}-{dealt[1]}"


def test_missile_numbers_are_the_ones_a_shot_uses(varied_game: Game) -> None:
    p = varied_game.player
    for heading, listed in combat_entries(varied_game):
        if not heading.startswith(('Shooting', 'Throwing')):
            continue
        entries = _by_label(listed)
        fired = heading.startswith('Shooting')
        weapon = varied_game.missile_weapon() if fired else None
        chance = 1 / (1 + math.exp(-entries['To hit, near'].value / 5))
        for roll, lands in ((chance - 1e-6, True), (chance + 1e-6, False)):
            with patch('classes.combat_system.random.random', return_value=roll):
                hit, _ = CombatSystem.ranged_attack(p, _dummy(), {'min': 1, 'max': 1}, 1, [], 'arrow', weapon, fired)
            assert hit is lands
        target = _dummy()
        with patch('classes.combat_system.random.random', return_value=0.0), \
             patch('classes.combat_system.apply_weapon_affixes'):
            CombatSystem.ranged_attack(p, target, {'min': 5, 'max': 5}, 1, [], 'arrow', weapon, fired)
        bonus = entries['Damage' if fired else 'Damage bonus'].value
        assert 10000 - target.health == max(1, int(5 + bonus))


def test_shot_range_counts_the_quiver_and_launcher(minimal_game: Game) -> None:
    from classes.item_loader import all_ammo, create_ammo
    p = minimal_game.player
    bow = forge_equipment(next(e for e in all_equipment if e.launches == 'arrow'), all_materials[0], enchant=False)
    p.equipment['b']['item'] = bow
    p.add_item(create_ammo(next(a for a in all_ammo if a.ammo_type == 'arrow')), 5)
    minimal_game.enemies = [_dummy()]
    minimal_game.enemies[0].y = p.y
    shown = _by_label(next(entries for heading, entries in combat_entries(minimal_game) if heading.startswith('Shoot')))
    p.x = 4
    dealt: list[str] = []
    for pick in (min, max):
        target = minimal_game.enemies[0]
        before = target.health
        with patch('classes.combat_system.random.random', return_value=0.0), \
             patch('classes.combat_system.random.randint', side_effect=pick):
            minimal_game._fire_at(target.x, target.y)  # pyright: ignore[reportPrivateUsage]
        dealt.append(str(int(before - target.health)))
    assert shown['Damage'].text == '-'.join(dealt)


def test_defending_numbers_are_the_ones_an_attack_meets(varied_game: Game) -> None:
    p = varied_game.player
    p.max_health = p.health = 10000
    shown = _by_label(dict(combat_entries(varied_game))['Defending'])
    ogre = Entity(6, 5, 'O', 'ogre', 100, 100, 0)
    attack = ogre.damage
    chance = 1 / (1 + math.exp(-(attack - shown['Defense'].value) / 5))
    for roll, lands in ((chance - 1e-6, True), (chance + 1e-6, False)):
        p.health = 10000
        with patch('classes.combat_system.random.random', return_value=roll), \
             patch('classes.combat_system.random.randint', return_value=0):
            CombatSystem.combat(ogre, p, [])
        assert (p.health < 10000) is lands
        if lands:
            raw = int(ogre.base_attack)
            resist = shown['Physical resist'].value if 'Physical resist' in shown else 0
            assert 10000 - p.health == round((raw - shown['Damage absorbed'].value) * (1 - resist))


def test_resistances_are_the_ones_damage_meets(varied_game: Game) -> None:
    p = varied_game.player
    p.abilities.resistances = {'cold': 0.5}
    shown = {label: entry.value for label, entry in _by_label(dict(combat_entries(varied_game))['Defending']).items()}
    for kind in ('physical', 'fire', 'poison', 'cold', 'magic'):
        assert p.resisted(kind, 100) == round(100 * (1 - shown.get(f'{kind.capitalize()} resist', 0)))
    assert 'Cold resist' in shown


def test_other_numbers_are_the_ones_the_game_uses(varied_game: Game) -> None:
    p = varied_game.player
    shown = {label: entry.value for label, entry in _by_label(other_entries(varied_game)).items()}
    assert shown['Turns per HP healed'] == skill_system.regen_interval(p)
    assert shown['Footstep noise'] == approx(skill_system.footstep_noise(p, 1))
    assert shown['Finds traps'] == _trap_sense(p)
    p.skills.learns = True
    p.mana, p.max_mana = 0, 1000
    varied_game.enemies = []
    varied_game.process_turn()
    assert shown['Mana a turn'] + gear_recovery(p)[1] == approx(p.mana, abs=1e-3)
    points = p.skills.points
    skill_system.grant_level_points(p)
    assert p.skills.points - points == shown['Skill points a level']
    p.hunger = 300
    p.satiate(100)
    assert 300 - p.hunger == int(100 * shown["Food's worth"])
    p.xp, p.stats.xp_remainder = 0, p.stats.xp_remainder * 0
    p.xp_to_next_level = 10 ** 9
    assert p.gain_xp(1000, source_level=p.level) == int(1000 * round(shown['XP from kills'], 6))
    p.skills.values['Swords'], p.skills.progress['Swords'] = 0, 0.0
    with patch.object(skill_system, 'progress_needed', return_value=10 ** 9):
        skill_system.practice(p, 'Swords', 'weapon_hit')
    assert p.skills.progress['Swords'] == approx(skill_system.SETTINGS.gains['weapon_hit'] * shown['Skill practice'])


def test_dark_sight_and_sensing_reach_as_far_as_shown(varied_game: Game) -> None:
    game, p = varied_game, varied_game.player
    game.map = [['#'] * 40 for _ in range(10)]
    for x in range(1, 39):
        game.map[4][x] = '.'
    game.width, game.rooms = 40, []
    game.visible = [[False] * 40 for _ in range(10)]
    game.explored = [[False] * 40 for _ in range(10)]
    p.x, p.y = 1, 4
    for theme, blind in (('halls', False), ('caves', False), ('caves', True)):
        game.level_theme = theme
        if blind:
            effects.apply(p, 'blind', 5)
        shown = _by_label(other_entries(game))
        game.update_fov()
        assert max(x for x in range(40) if game.visible[4][x]) == 1 + shown['Sight in the dark'].value
    reach = int(shown['Senses creatures'].value)
    game.visible = [[False] * 40 for _ in range(10)]
    game.enemies = [Entity(x, 4, 'r', 'rat', 5, 0, 0) for x in range(1, 40)]
    assert max((e.x - 1 for e in game.tracked_enemies()), default=0) == reach


def test_pages_fit_and_hold_every_number(varied_game: Game) -> None:
    p = varied_game.player
    pages = sheet_pages(varied_game, 24, 80)
    assert list(dict.fromkeys(page.title for page in pages)) == [title for title, _ in character_sheet.PAGES]
    assert all(len(page.lines) <= 22 and all(len(line) < 80 for line in page.lines) for page in pages)
    text = '\n'.join(line for page in pages for line in page.lines)
    for entry in attribute_entries(p) + other_entries(varied_game) + [e for _, g in combat_entries(varied_game) for e in g]:
        assert any(line.startswith(f"  {entry.label} ") and f" {entry.text}" in line for line in text.split('\n')), entry
    for trait in backgrounds.traits_of(p):
        assert trait.name in text


def test_a_new_provider_reaches_the_game_and_the_sheet(minimal_game: Game) -> None:
    def stance(entity: Entity, key: str) -> Iterable[bonuses.Source]:
        return [('Oak Stance', {'defense': 3, 'resist_magic': 0.25}[key])] if key in ('defense', 'resist_magic') else ()

    p = minimal_game.player
    before = p.defense
    with patch.object(bonuses, 'PROVIDERS', [*bonuses.PROVIDERS, stance]):
        assert p.defense == approx(before + 3)
        assert p.resisted('magic', 100) == 75
        text = '\n'.join(line for page in sheet_pages(minimal_game, 24, 80) for line in page.lines)
        assert 'Oak Stance +3' in text and 'Oak Stance +25%' in text


def test_keys_turn_pages_and_close(minimal_game: Game) -> None:
    game = minimal_game
    game.handle_input(ord('@'))
    last = len(sheet_pages(game)) - 1
    for key, page in ((ord('+'), 1), (curses.KEY_NPAGE, 2), (ord('-'), 1), (curses.KEY_LEFT, 0), (curses.KEY_PPAGE, last),
                      (9, 0)):
        game.handle_input(key)
        assert game.sheet_page == page
    game.handle_input(27)
    assert not game.character_stats_mode
    game.handle_input(23)  # Ctrl+W
    assert game.character_stats_mode and sheet_pages(game)[game.sheet_page].title == COMBAT_PAGE


def test_deeds_show_what_is_recorded(minimal_game: Game) -> None:
    minimal_game.max_depth, minimal_game.turn_count = 7, 1234
    minimal_game.slain_uniques.add('Old Mother Silkweave')
    minimal_game.town.quests.completed = 2
    text = '\n'.join(next(page.lines for page in sheet_pages(minimal_game, 24, 80) if page.title == 'Deeds'))
    for part in ('Turns played: 1234', 'level reached: 7', 'slain: Old Mother Silkweave', 'Quests completed: 2'):
        assert part in text

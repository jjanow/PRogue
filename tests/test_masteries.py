"""Masteries (``classes/masteries.py``): the choice, what each ability does in the real game, the
screens, saves, data packs and the borg."""
from __future__ import annotations

import json
import re
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

import pytest

from classes import data_packs, effects, masteries, perk_menu, perks, rng
from classes.bonuses import total
from classes.borg import Borg
from classes.character_sheet import sheet_pages
from classes.character_values import attack_sources, defense_sources
from classes.class_loader import CharacterClass, all_classes, apply_class
from classes.combat_system import CombatSystem
from classes.entity import Entity
from classes.game import Game
from classes.item_loader import all_equipment, forge_equipment
from classes.masteries import MASTERIES
from classes.perks import MASTERED, PERKS, Moment
from classes.save_manager import SaveManager
from classes.spell_system import SPELLS
from tests.test_perks import NEVER, SURE, add_monster, game, hit_from, texts  # noqa: F401  # pyright: ignore[reportUnusedImport]


def master(g: Game, mastery_id: str, reached: int = 500) -> None:
    """The player at level 10 with ``mastery_id`` and both its skills at ``reached``."""
    p = g.player
    p.level = 10
    for side in MASTERIES[mastery_id].skills:
        p.skills.values[side[0]] = reached
    assert masteries.choose(p, mastery_id)


def wear(g: Game, name: str) -> None:
    piece = forge_equipment(next(t for t in all_equipment if t.name == name), depth=1, enchant=False)
    g.player.add_item(piece)
    g.player.equip_item(piece)


def _highest(low: int, high: int) -> int:
    return high


def strike(g: Game, foe: Entity, roll: float = SURE) -> float:
    """One melee attack of the player's and what follows from it; returns the damage done."""
    before = foe.health
    with patch('classes.rng.random', return_value=roll), patch('classes.rng.randint', side_effect=_highest):
        CombatSystem.combat(g.player, foe, g.messages)
        perks.settle(g)
    return before - foe.health


def use(g: Game, ability: str, aim: tuple[int, int] | None = None, roll: float = SURE) -> None:
    with patch('classes.rng.random', return_value=roll), patch('classes.rng.randint', side_effect=_highest):
        with patch.object(Game, 'process_turn'):  # only what the ability itself does
            assert perks.use(g, MASTERED[ability], aim), texts(g)


# ----------------------------------------------------------------------
# The data
# ----------------------------------------------------------------------

def _numbers(record: Any) -> list[str]:
    """How a description says each number of an ability's record."""
    words = {0.5: 'half', 0.2: 'a fifth'}
    said: list[str] = []

    def walk(node: Any, key: str = '') -> None:
        if isinstance(node, dict):
            for name, part in cast('dict[str, Any]', node).items():
                walk(part, name)
        elif isinstance(node, list):
            for part in cast('list[Any]', node):
                walk(part, key)
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            if key in ('factor', 'damage') and isinstance(node, float) and node != 0.5:
                said.append(f"{abs(round(100 * node) - 100)}%")
            elif key in ('chance', 'share'):
                said.append(f"{round(100 * node)}%")
            elif node in words or key == 'pierce':
                said.append(words.get(node, 'all'))
            elif key not in ('at', 'cooldown', 'mana', 'range', 'foes_at_least', 'foes_at_most'):  # the menu shows those
                said.append(f"{node:g}")
    walk(record)
    return said


def test_each_mastery_has_three_abilities_whose_descriptions_state_their_numbers() -> None:
    records = json.loads(masteries.MASTERIES_PATH.read_text(encoding='utf-8'))
    assert [r['id'] for r in records] == ['spellblade', 'warden', 'shadow_archer', 'battle_priest', 'duelist']
    for record in records:
        assert [a['at'] for a in record['abilities']] == [150, 300, 500]
        for ability in record['abilities']:
            text = ability['description']
            assert len(textwrap.wrap(text, 72)) <= 2, ability['id']  # two rows at 80 columns
            missing = [n for n in _numbers({k: v for k, v in ability.items() if k != 'description'})
                       if not re.search(rf"(?<![\d.]){re.escape(n)}(?!\d)", text)]
            assert not missing, (ability['id'], missing)
            assert 'active' not in ability or ability['active']['borg']
    assert not set(MASTERED) & set(PERKS)


@pytest.mark.parametrize('extra, wrong', [
    ({'colour': 1}, 'unknown keys'),
    ({'skills': ['Swords']}, 'two sides'),
    ({'skills': ['Swords', 'Animal Taming']}, 'unknown skill'),
    ({'abilities': []}, 'at least one ability'),
    ({'abilities': [{'id': 'y', 'name': 'Y', 'at': 150, 'description': 'd', 'skill': 'Swords'}]}, 'unknown keys'),
    ({'abilities': [{'id': 'y', 'name': 'Y', 'at': 150, 'description': 'd'}]}, 'needs bonuses'),
])
def test_loader_names_what_is_wrong(extra: dict[str, Any], wrong: str) -> None:
    good = json.loads(masteries.MASTERIES_PATH.read_text(encoding='utf-8'))[0]
    with pytest.raises(ValueError, match=wrong):
        masteries.masteries_from_records([{**good, **extra}])
    with pytest.raises(ValueError, match='used twice'):
        masteries.masteries_from_records([good, {**good, 'id': 'other'}])


# ----------------------------------------------------------------------
# Choosing
# ----------------------------------------------------------------------

def test_the_choice_opens_at_level_ten_with_both_skills_and_is_permanent(game: Game) -> None:  # noqa: F811
    p = game.player
    p.skills.values.update({'Axes': 149, 'Swords': 150, 'Dodging': 150, 'Archery': 400, 'Stealth': 149})
    p.level = 9
    game.process_turn()
    assert masteries.options(p) == [] and 'mastery' not in texts(game)
    p.level = 10
    for _ in range(3):
        game.process_turn()
    assert [m.id for m in masteries.options(p)] == ['duelist'] and texts(game).count('choose a mastery') == 1
    assert game.on_map_screen() and game.confirm_prompt is None
    assert not masteries.choose(p, 'shadow_archer') and masteries.choose(p, 'duelist')
    p.skills.values['Stealth'] = 1000
    assert masteries.options(p) == [] and not masteries.choose(p, 'shadow_archer')


def test_without_a_mastery_in_reach_it_says_so_once_and_again_when_one_is(game: Game) -> None:  # noqa: F811
    p = game.player
    p.level = 10
    for _ in range(3):
        game.process_turn()
    assert texts(game).count('its two skills must be better') == 1
    p.skills.values.update({'Shields': 200, 'Heavy Armour': 200})
    game.process_turn()
    assert texts(game).count('You can choose a mastery') == 1


def test_abilities_open_as_the_lesser_skill_rises(game: Game) -> None:  # noqa: F811
    p = game.player
    master(game, 'duelist', 299)
    assert p.perks.chosen == ['en_garde']
    p.skills.values['Swords'] = 1000
    game.process_turn()
    assert p.perks.chosen == ['en_garde']
    p.skills.values['Dodging'] = 500
    game.process_turn()
    assert p.perks.chosen == ['en_garde', 'opening', 'decisive_thrust']
    assert texts(game).count('Your mastery grows') == 2


def test_choosing_on_the_skill_screen(game: Game) -> None:  # noqa: F811
    p = game.player
    p.level = 9
    p.skills.values.update({'Swords': 260, 'Shields': 200, 'Heavy Armour': 160, 'Dodging': 40})
    game.handle_input(ord('S'))
    game.handle_input(ord('*'))
    assert 'Perk for Swords 250' in perk_menu.choice_lines(game, 80)[0]  # the mastery can only be read about yet
    game.handle_input(27)
    p.level = 10
    game.handle_input(ord('*'))
    _, lines = perk_menu.choice_lines(game, 80)
    assert lines[0] == 'a) Warden (Shields 200, Heavy Armour 160)'
    assert any(line.startswith('c) Shadow Archer: needs Archery 150 (yours: 0), Stealth 150') for line in lines)
    game.handle_input(ord('c'))
    title, lines = perk_menu.choice_lines(game, 80)
    assert 'Shadow Archer: not yet' in title and len(lines) <= 22 and max(map(len, [title, *lines])) < 80
    game.handle_input(10)
    game.handle_input(27)
    assert p.perks.mastery == '' and game.perk_choice is not None  # back to the list
    game.handle_input(ord('a'))
    assert 'Hold the Line: at 500 in both skills' in perk_menu.choice_lines(game, 80)[1]
    game.handle_input(10)
    assert (p.perks.mastery, p.perks.chosen) == ('warden', ['rebuke'])
    assert game.perk_choice is not None  # on to the perk


def test_the_sheet_names_the_mastery_and_counts_its_bonuses(game: Game) -> None:  # noqa: F811
    p = game.player
    master(game, 'duelist', 150)
    before = total(attack_sources(p, p.melee_weapon)), p.defense
    foe = add_monster(game, 6, 5)
    assert ('En Garde', 2) in attack_sources(p, p.melee_weapon) and ('En Garde', 2) in defense_sources(p)
    assert (total(attack_sources(p, p.melee_weapon)), p.defense) == (before[0] + 2, before[1] + 2)
    add_monster(game, 4, 5)
    assert p.defense == before[1]
    effects.apply(foe, 'charm')  # it fights for you now
    assert p.defense == before[1] + 2
    pages = {page.title: '\n'.join(page.lines) for page in sheet_pages(game, 200, 80)}
    assert '(Duelist)' in pages['Character'] and max(map(len, pages['Perks'].split('\n'))) < 80
    assert 'En Garde: from the start' in pages['Perks'] and 'Opening: at 300 in both skills' in pages['Perks']


# ----------------------------------------------------------------------
# What each ability does
# ----------------------------------------------------------------------

def spellstrike(g: Game) -> None:
    foe = add_monster(g, 6, 5)
    plain = strike(g, foe)
    use(g, 'spellstrike', (6, 5), NEVER)  # a miss keeps the charge
    assert g.player.has_effect('spellcharged') and g.player.mana == 47
    assert strike(g, foe) == plain + 4 + 5 and not g.player.has_effect('spellcharged')
    assert strike(g, foe) == plain
    effects.apply(g.player, 'spellcharged')
    with patch('classes.rng.random', return_value=SURE):  # two blows at once: one charge
        CombatSystem.combat(g.player, foe, g.messages)
        CombatSystem.combat(g.player, foe, g.messages)
        assert len(g.player.perks.queue) >= 2
        before = foe.health
        perks.settle(g)
    assert before - foe.health == 9


def flowing_steel(g: Game) -> None:
    p = g.player
    foe = add_monster(g, 6, 5)
    cost = SPELLS['fire_bolt'].mana_cost
    strike(g, foe)
    tuned = perks.tuned_spell(p, SPELLS['fire_bolt'])
    assert tuned.mana_cost == round(cost / 2)
    assert perks.modify(p, 'spell_power', 10, Moment('spell', 'Evocation', spell=tuned)) == 13
    with patch('classes.rng.random', return_value=SURE):
        g.cast_spell(SPELLS['fire_bolt'], (6, 5))
    assert perks.tuned_spell(p, SPELLS['fire_bolt']).mana_cost == cost


def drink_magic(g: Game) -> None:
    p = g.player
    p.mana = 10
    assert perks.damage_taken(p, 100, Moment('spell')) == 88 and perks.damage_taken(p, 100, Moment('melee')) == 100
    with patch('classes.rng.random', return_value=SURE):
        hit_from(g, 'spell')
        perks.settle(g)
    assert p.mana == 12 and p.has_effect('spellcharged')


def rebuke(g: Game) -> None:
    for roll in (SURE, NEVER):
        g.enemies = []
        with patch('classes.rng.random', return_value=roll):
            foe = hit_from(g, 'melee')
            perks.settle(g)
        assert foe.health == 200 - 1 - 2, roll


def juggernaut(g: Game) -> None:
    foe, beside, far = add_monster(g, 9, 5), add_monster(g, 10, 6), add_monster(g, 5, 9)
    assert 'heavy body armour' in perks.refusal(g, MASTERED['juggernaut'])
    wear(g, 'Chain Mail')
    use(g, 'juggernaut', (9, 5))
    assert (g.player.x, g.player.y) == (8, 5) and foe.health == 200 - 5 - 5
    assert [e.has_effect('slow') for e in (foe, beside, far)] == [False, True, False]


def hold_the_line(g: Game) -> None:
    wear(g, 'Chain Mail')
    taken: list[int] = []
    for x in (6, 4):
        add_monster(g, x, 5)
        taken.append(perks.damage_taken(g.player, 100, Moment('spell')))
    assert taken == [100, 80]


def from_hiding(g: Game) -> None:
    p = g.player
    unaware = Moment('ranged', 'Archery', unaware=True)
    assert perks.modify(p, 'accuracy', 10, unaware) == 14 and perks.modify(p, 'pierce', 0, unaware) == 0.5
    foes = [add_monster(g, 9, 5), add_monster(g, 5, 9)]
    foes[0].ai_state.state = 'idle'
    with patch('classes.rng.random', return_value=SURE), patch.object(Game, 'process_turn'):
        for foe in foes:
            assert g.shoot(foe.x, foe.y)
            perks.settle(g)
    assert [foe.health < 200 for foe in foes] == [True, True] and [f.has_effect('slow') for f in foes] == [True, False]


def fading_shot(g: Game) -> None:
    foe = add_monster(g, 9, 5)
    shot = Moment('ranged', 'Archery', foe)
    assert perks.modify(g.player, 'damage', 100, shot) == 100
    use(g, 'fading_shot', (9, 5))
    assert foe.health < 200 and g.player.status_comp.turns('invisible') == 4
    assert perks.modify(g.player, 'damage', 100, shot) == 125


def silencing_arrow(g: Game) -> None:
    foe = add_monster(g, 9, 5)
    use(g, 'silencing_arrow', (9, 5), NEVER)
    assert not foe.has_effect('silence')
    g.player.perks.cooldowns.clear()
    use(g, 'silencing_arrow', (9, 5))
    assert foe.status_comp.turns('silence') == 4


def healing_blows(g: Game) -> None:
    p = g.player
    foe = add_monster(g, 6, 5)
    p.health = 100
    strike(g, foe)
    assert p.health == 100  # a sword
    wear(g, 'War Mace')
    p.health = 100
    strike(g, foe)
    assert p.health == 120


def fervour(g: Game) -> None:
    p = g.player
    p.health = 100
    p.known_spells = ['minor_healing']
    blow = Moment('melee', 'Blunt Weapons')
    with patch.object(Game, 'process_turn'):
        g.cast_spell(SPELLS['minor_healing'], (p.x, p.y))
    perks.settle(g)
    assert p.status_comp.turns('fervour') == 6
    assert round(perks.modify(p, 'damage', 100, blow)) == 130 and perks.damage_taken(p, 100, blow) == 90


def consecrate(g: Game) -> None:
    g.player.health = 100
    foes = [add_monster(g, 6, 5), add_monster(g, 4, 4), add_monster(g, 7, 5)]
    use(g, 'consecrate')
    assert [foe.health for foe in foes] == [191, 191, 200]
    assert (g.player.health, g.player.mana) == (130, 45)


def en_garde(g: Game) -> None:
    one = add_monster(g, 6, 5)
    assert perks.damage_taken(g.player, 100, Moment('spell')) == 92
    wear(g, 'Chain Mail')
    assert perks.damage_taken(g.player, 100, Moment('spell')) == 100
    g.enemies.remove(one)


def opening(g: Game) -> None:
    foe = add_monster(g, 6, 5)
    with patch('classes.rng.random', return_value=NEVER):
        CombatSystem.combat(foe, g.player, g.messages)
        perks.settle(g)
    assert perks.modify(g.player, 'damage', 100, Moment('melee')) == 130
    strike(g, foe, NEVER)
    assert g.player.status_comp.turns('opening') == 3  # waits for a hit
    strike(g, foe)
    assert perks.modify(g.player, 'damage', 100, Moment('melee')) == 100


def decisive_thrust(g: Game) -> None:
    foe = add_monster(g, 6, 5)
    plate = forge_equipment(next(t for t in all_equipment if t.slot == 'armor'), depth=1, enchant=False)
    plate.ac = 4
    next(s for s in foe.equipment.values() if s['name'] == 'armor')['item'] = plate
    plain = strike(g, foe) + 4
    before = foe.health
    use(g, 'decisive_thrust', (6, 5))
    assert before - foe.health == int(plain * 1.6)
    g.player.perks.cooldowns.clear()
    add_monster(g, 4, 5)
    assert 'at most 1 foe next to you' in perks.refusal(g, MASTERED['decisive_thrust'])


ABILITIES: list[Callable[[Game], None]] = [
    spellstrike, flowing_steel, drink_magic, rebuke, juggernaut, hold_the_line, from_hiding, fading_shot,
    silencing_arrow, healing_blows, fervour, consecrate, en_garde, opening, decisive_thrust]


@pytest.mark.parametrize('scene', ABILITIES, ids=lambda scene: scene.__name__)
def test_every_ability_does_what_it_says(game: Game, scene: Callable[[Game], None]) -> None:  # noqa: F811
    master(game, MASTERED[scene.__name__].mastery)
    scene(game)


def test_no_ability_is_untested() -> None:
    assert {scene.__name__ for scene in ABILITIES} == set(MASTERED)


# ----------------------------------------------------------------------
# Saves, packs, the borg
# ----------------------------------------------------------------------

def test_a_mastery_survives_a_save_and_its_conditions_still_see_the_monsters(game: Game, tmp_path: Path) -> None:  # noqa: F811
    p = game.player
    master(game, 'duelist')
    add_monster(game, 6, 5)
    p.perks.cooldowns['decisive_thrust'] = 5
    before = perks.perks_to_dict(p), p.defense
    manager = SaveManager(str(tmp_path))
    manager.save_game(game, 1)
    other = Game.create_minimal(24, 80, None)
    manager.load_game(other, 1)
    assert (perks.perks_to_dict(other.player), other.player.defense) == before
    assert other.player.perks.foes_near() == 1 and before[0]['mastery'] == 'duelist'


def test_an_older_save_can_choose_at_once(game: Game, tmp_path: Path) -> None:  # noqa: F811
    game.player.level = 14
    game.player.skills.values.update({'Swords': 700, 'Dodging': 320})
    manager = SaveManager(str(tmp_path))
    manager.save_game(game, 1)
    path = Path(manager.slot_path(1))
    data = json.loads(path.read_text())
    data['version'] = '2.31'
    del data['player']['perks']['mastery']
    path.write_text(json.dumps(data))
    manager.load_game(game, 1)
    game.process_turn()
    assert 'You can choose a mastery' in texts(game)
    assert masteries.choose(game.player, 'duelist') and game.player.perks.chosen == ['en_garde', 'opening']


def test_a_mastery_gone_from_the_data_opens_the_choice_again(game: Game) -> None:  # noqa: F811
    p = game.player
    master(game, 'duelist')
    perks.perks_from_dict(p, {'mastery': 'gone', 'chosen': ['en_garde', 'lunge'], 'cooldowns': {}})
    assert (p.perks.mastery, p.perks.chosen) == ('', ['lunge'])
    assert [m.id for m in masteries.options(p)] == ['duelist']


def test_a_pack_adds_a_mastery_and_an_id_clash_is_reported(tmp_path: Path) -> None:
    def pack(name: str, ability: str) -> data_packs.PackManifest:
        root = tmp_path / name
        root.mkdir()
        (root / 'pack.json').write_text(json.dumps({'format': 1, 'id': name, 'version': '1.0.0', 'name': name}))
        (root / 'masteries.json').write_text(json.dumps([{
            'id': name, 'name': name, 'skills': ['Lockpicking', 'Stealth'], 'description': 'd',
            'abilities': [{'id': ability, 'name': 'A', 'at': 200, 'description': 'd',
                           'bonuses': [{'add': {'noise': -0.5}}]}]}]))
        return data_packs.read_manifest(root)
    before = list(MASTERIES), list(MASTERED)
    previous = data_packs.active_content()
    content = data_packs.activate([pack('burglar', 'hush'), pack('clash', 'riposte')])
    try:
        assert [p.id for p in content.packs] == ['burglar']
        assert (list(MASTERIES), list(MASTERED)) == ([*before[0], 'burglar'], [*before[1], 'hush'])
        assert any("'riposte' belongs to a perk" in str(d) for d in content.diagnostics)
    finally:
        data_packs.restore(previous)
    assert (list(MASTERIES), list(MASTERED)) == before


def test_the_borg_takes_the_mastery_its_skills_fit_best_without_a_random_number(game: Game) -> None:  # noqa: F811
    p = game.player
    p.level = 10
    p.skills.values.update({'Swords': 240, 'Dodging': 160, 'Shields': 200, 'Heavy Armour': 210})
    state = rng.state_to_json()
    Borg(game).choose_perks()
    assert p.perks.mastery == 'warden' and rng.state_to_json() == state


@pytest.mark.parametrize('cls', all_classes, ids=lambda cls: cls.name)
def test_level_ten_points_buy_every_class_a_mastery(game: Game, cls: CharacterClass) -> None:  # noqa: F811
    """Even one that practised nothing gets there with the 180 points of nine levels, as the borg does."""
    p = game.player
    apply_class(p, cls)
    p.level, p.skills.points = 10, 180
    assert not masteries.options(p)
    Borg(game, takes_perks=False).spend_skill_points()
    assert not masteries.options(p)  # only a borg that takes perks buys for a mastery
    p.skills.points = 180
    Borg(game).spend_skill_points()
    assert masteries.options(p)


def test_the_borg_heals_early_for_fervour(game: Game) -> None:  # noqa: F811
    p = game.player
    p.known_spells = ['minor_healing']
    p.health = 400
    p.perks.chosen = []
    add_monster(game, 6, 5)
    Borg(game, takes_perks=False).play_turn()
    assert p.mana == 50
    master(game, 'battle_priest', 300)
    p.health = 400
    Borg(game, takes_perks=False).play_turn()
    assert p.has_effect('fervour') and p.mana == 50 - SPELLS['minor_healing'].mana_cost


@pytest.mark.parametrize('ability, mastery, foes', [
    ('spellstrike', 'spellblade', [(6, 5)]), ('juggernaut', 'warden', [(9, 5)]),
    ('fading_shot', 'shadow_archer', [(12, 5)]), ('silencing_arrow', 'shadow_archer', [(12, 5)]),
    ('consecrate', 'battle_priest', [(6, 5), (4, 5)]), ('decisive_thrust', 'duelist', [(6, 5)]),
])
def test_the_borg_uses_the_abilities(game: Game, ability: str, mastery: str, foes: list[tuple[int, int]]) -> None:  # noqa: F811
    master(game, mastery)
    if ability == 'juggernaut':
        wear(game, 'Chain Mail')
    if ability == 'silencing_arrow':
        game.player.perks.cooldowns['fading_shot'] = 20
    for x, y in foes:
        add_monster(game, x, y)
    Borg(game, takes_perks=False).play_turn()
    assert ability in game.player.perks.cooldowns

"""Perks (``classes/perks.py``): choosing them, their parts through the real game, the abilities menu,
saves and data packs, and one check that every perk in the data does something."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from classes import data_packs, effects, perk_menu, perks, rng, skill_system, spell_system
from classes.bonuses import total
from classes.borg import Borg
from classes.character_sheet import sheet_pages
from classes.character_values import damage_sources, defense_sources
from classes.combat_system import CombatSystem
from classes.ecs import RangedAttack
from classes.entity import Entity
from classes.game import Game
from classes.item import Equipment
from classes.item_loader import all_ammo, all_equipment, create_ammo, forge_equipment
from classes.perks import ACTIONS, CONDITIONS, EVENTS, MODIFIERS, PERKS, Perk
from classes.save_manager import PERKS_SAVE_VERSION, SaveManager
from classes.spell_system import SPELLS
from classes.systems.ai_system import AISystem
from classes.traps import Trap
from tests.perk_field import creature, field_scene, supply

SURE = 0.0  # a roll of 0 makes every chance and every attack succeed
NEVER = 0.999


@pytest.fixture
def game(minimal_game: Game) -> Game:
    """A lit room with the player at (5, 5): sword, shield, bow and arrows, spells and no monsters."""
    g = minimal_game
    rng.seed(5)
    g.allow_enemy_spawning = False
    p = g.player
    p.skills.learns = True
    p.max_health = p.health = 500
    p.mana = p.max_mana = 50
    p.x, p.y = 5, 5
    p.known_spells = ['fire_bolt']
    for name in ('Arming Sword', 'Buckler', 'Hunting Bow'):
        wield(g, name)
    p.add_item(create_ammo(next(a for a in all_ammo if a.name == 'Arrow')), 90)
    g.map = [['#' if x in (0, 39) or y in (0, 19) else '.' for x in range(80)] for y in range(24)]
    g.height, g.width = 24, 80
    g.visible = [[False] * 80 for _ in range(24)]
    g.explored = [[False] * 80 for _ in range(24)]
    g.rooms = [(1, 1, 38, 18)]
    g.enemies = []
    g.invalidate_flow_field()
    g.update_fov()
    return g


def pack(g: Game, name: str) -> Equipment:
    piece = forge_equipment(next(t for t in all_equipment if t.name == name), depth=1, enchant=False)
    g.player.add_item(piece)
    return piece


def wield(g: Game, name: str) -> None:
    g.player.equip_item(pack(g, name))


def wield_both(g: Game) -> None:
    """A dagger in each hand."""
    g.player.skills.values['Dual Wielding'] = max(100, g.player.skills.values.get('Dual Wielding', 0))
    wield(g, 'Dagger')
    next(s for s in g.player.equipment.values() if s['name'] == 'shield')['item'] = pack(g, 'Dagger')


def add_monster(g: Game, x: int, y: int, health: float = 200) -> Entity:
    m = Entity(x, y, 'g', 'goblin', health, 1, 0)
    m.speed, m.perception = 100, 20
    m.ai_state.state = 'alert'
    m.base_defense = 3
    g.enemies.append(m)
    return m


def give(g: Game, *perk_ids: str) -> None:
    for perk_id in perk_ids:
        g.player.skills.values[PERKS[perk_id].skill] = 1000
        assert perks.choose(g.player, perk_id), perk_id


def texts(g: Game) -> str:
    return ' | '.join(str(m) for m in g.messages)


# ----------------------------------------------------------------------
# The data
# ----------------------------------------------------------------------

def test_every_slot_offers_two_perks_and_every_engine_part_is_used() -> None:
    slots: dict[str, int] = {}
    for perk in PERKS.values():
        slots[perk.slot] = slots.get(perk.slot, 0) + 1
        assert len(perk.description) <= 140, perk.id  # two rows at 80 columns
        assert perk.active is None or perk.active.borg, perk.id
    skills = {perk.skill for perk in PERKS.values()}
    assert slots == {f"{skill}:{m}": 2 for skill in skills for m in perks.MILESTONES}
    used = [*PERKS.values(), *perks.MASTERED.values()]
    whens = [m.when for p in used for m in p.modifiers] + [t.when for p in used for t in p.triggers]
    whens += [b.when for p in used for b in p.bonuses]
    whens += [p.active.when for p in used if p.active is not None]
    assert {m.name for p in used for m in p.modifiers} == set(MODIFIERS)
    assert {t.on for p in used for t in p.triggers} == set(EVENTS)
    assert {key for when in whens for key in when} == set(CONDITIONS)
    assert {a['do'] for p in used for a in p.actions()} == set(ACTIONS)


BASE: dict[str, Any] = {'id': 'x', 'name': 'X', 'skill': 'Swords', 'milestone': 250, 'description': 'd'}


MISTAKES: list[tuple[dict[str, Any], str]] = [
    ({}, 'needs bonuses'),
    ({'milestone': 300}, 'milestone'),
    ({'skill': 'Juggling'}, 'unknown skill'),
    ({'colour': 1}, 'unknown keys'),
    ({'bonuses': [{'add': {'luck': 1}}]}, 'unknown modifier'),
    ({'bonuses': [{'add': {'armor': 1.5}}]}, 'whole number'),
    ({'bonuses': [{'add': {'armor': 1}, 'when': {'killed': True}}]}, 'only depend on'),
    ({'modifiers': [{'modify': 'luck'}]}, 'unknown modifier'),
    ({'modifiers': [{'modify': 'notice', 'add': 'x'}]}, 'numbers'),
    ({'modifiers': [{'modify': 'notice', 'when': {'moon': True}}]}, 'unknown keys'),
    ({'modifiers': [{'modify': 'notice', 'when': {'shield': 1}}]}, 'needs a bool'),
    ({'triggers': [{'on': 'sneeze', 'do': [{'do': 'forget'}]}]}, 'unknown event'),
    ({'triggers': [{'on': 'hit', 'do': []}]}, 'at least one action'),
    ({'triggers': [{'on': 'hurt', 'do': [{'do': 'attack'}]}]}, 'nothing is aimed at'),
    ({'triggers': [{'on': 'hit', 'do': [{'do': 'dance'}]}]}, 'unknown action'),
    ({'triggers': [{'on': 'hit', 'do': [{'do': 'status'}]}]}, "needs \\['status'\\]"),
    ({'triggers': [{'on': 'hit', 'do': [{'do': 'status', 'status': 'itch'}]}]}, 'unknown status effects'),
    ({'active': {'do': [{'do': 'forget'}]}}, 'needs a cooldown'),
    ({'cooldown': 5, 'active': {'energy': 50, 'do': [{'do': 'forget'}]}}, 'multiple of 100'),
    ({'cooldown': 5, 'active': {'target': 'foe', 'do': [{'do': 'attack'}]}}, 'range'),
    ({'cooldown': 5, 'active': {'do': [{'do': 'blink'}]}}, 'go together'),
    ({'cooldown': 5, 'active': {'do': [{'do': 'forget'}], 'borg': 'dance'}}, 'borg must be'),
]


@pytest.mark.parametrize('extra, wrong', MISTAKES)
def test_loader_names_what_is_wrong(extra: dict[str, Any], wrong: str) -> None:
    with pytest.raises(ValueError, match=wrong):
        perks.perks_from_records([{**BASE, **extra}])


def test_an_id_twice_is_an_error() -> None:
    record = {**BASE, 'modifiers': [{'modify': 'notice'}]}
    with pytest.raises(ValueError, match='twice'):
        perks.perks_from_records([record, record])


# ----------------------------------------------------------------------
# Choosing
# ----------------------------------------------------------------------

def test_a_choice_opens_at_the_milestone_once_and_is_permanent(game: Game) -> None:
    p = game.player
    p.skills.values['Swords'] = 249
    game.process_turn()
    assert perks.pending(p) == [] and 'choose a perk' not in texts(game)
    p.skills.values['Swords'] = 500
    for _ in range(3):
        game.process_turn()
    assert perks.pending(p) == [('Swords', 250), ('Swords', 500)]
    assert [texts(game).count(f'skill has reached {m}: choose a perk') for m in (250, 500)] == [1, 1]
    assert not perks.choose(p, 'flurry')  # 700
    assert perks.choose(p, 'riposte')
    assert not perks.choose(p, 'lunge') and not perks.choose(p, 'riposte')
    assert p.perks.chosen == ['riposte'] and perks.pending(p) == [('Swords', 500)]


def test_choosing_on_the_skill_screen(game: Game) -> None:
    p = game.player
    p.skills.values.update({'Swords': 250, 'Shields': 250})
    p.skills.points = 0
    game.handle_input(ord('S'))
    header, lines = game.renderer.skill_screen_lines()
    assert '* pick' in header and len(header) < 80 and sum(line[1] == '*' for line in lines) == 2
    order = perks.pending(p)
    game.handle_input(ord('*'))
    title, shown = perk_menu.choice_lines(game, 80)
    assert f"{order[0][0]} 250" in title and max(map(len, [title, *shown])) < 80
    game.handle_input(10)  # nothing marked yet: Enter does nothing
    assert p.perks.chosen == []
    game.handle_input(ord('b'))
    game.handle_input(ord('a'))
    assert p.perks.chosen == []
    game.handle_input(10)
    assert p.perks.chosen == [perks.options(*order[0])[0].id]
    assert game.perk_choice is not None  # on to the next one
    game.handle_input(27)
    assert game.perk_choice is None and game.skills_mode
    assert perks.pending(p) == [order[1]]


def test_pending_choices_wait_without_a_screen_or_prompt(game: Game) -> None:
    game.player.skills.values['Swords'] = 1000
    game.handle_input(ord('l'))
    assert game.on_map_screen() and game.confirm_prompt is None and game.player.x == 6


def test_the_sheet_counts_and_lists_perks(game: Game) -> None:
    p = game.player
    p.skills.values.update({'Swords': 1000, 'Shields': 1000})
    before = total(damage_sources(p, p.melee_weapon)), p.defense
    assert perks.choose(p, 'perfect_edge') and perks.choose(p, 'steady_guard') and perks.choose(p, 'shield_bash')
    assert ('Perfect Edge', 3) in damage_sources(p, p.melee_weapon) and ('Steady Guard', 1.5) in defense_sources(p)
    assert (total(damage_sources(p, p.melee_weapon)), p.defense) == (before[0] + 3, before[1] + 1.5)
    page = '\n'.join(line for page in sheet_pages(game, 200, 80) if page.title == 'Perks' for line in page.lines)
    assert 'Shield Bash (Shields 500) (1 turn, range 1, every 15 turns)' in page
    assert 'Swords 250: Riposte or Lunge' in page and max(map(len, page.split('\n'))) < 80
    next(s for s in p.equipment.values() if s['name'] == 'shield')['item'] = None
    assert ('Steady Guard', 1.5) not in defense_sources(p)


def test_a_lesson_past_a_milestone_opens_the_choice(game: Game) -> None:
    game.player.skills.values['Swords'] = 240
    game.process_turn()
    skill_system.raise_value(game.player, 'Swords', 20)
    game.process_turn()
    assert perks.pending(game.player) == [('Swords', 250)] and 'has reached 250' in texts(game)


# ----------------------------------------------------------------------
# Events
# ----------------------------------------------------------------------

def test_a_trigger_waits_for_the_attack_to_end_and_credits_one_kill(game: Game) -> None:
    give(game, 'riposte')
    foe = add_monster(game, 6, 5, health=1)
    foe.xp_reward = 7
    with patch('classes.rng.random', return_value=NEVER):
        CombatSystem.combat(foe, game.player, game.messages)
    assert foe.health == 1  # only queued
    with patch('classes.rng.random', return_value=SURE):
        perks.settle(game)
    assert foe not in game.enemies and texts(game).count('You defeated goblin') == 1


def test_what_a_trigger_does_sets_off_no_other_perk(game: Game) -> None:
    give(game, 'riposte', 'deep_cut', 'phantom')
    foe = add_monster(game, 6, 5)
    with patch('classes.rng.random', return_value=NEVER):
        CombatSystem.combat(foe, game.player, game.messages)
    with patch('classes.rng.random', return_value=SURE):
        perks.settle(game)
        assert foe.health < 200 and not foe.has_effect('bleed')
        foe.health = 1
        game.combat(game.player, foe)  # an attack of the player's own does
    assert game.player.has_effect('invisible')


def test_a_dead_player_does_nothing_more(game: Game) -> None:
    give(game, 'second_wind')
    foe = add_monster(game, 6, 5)
    foe.base_damage, game.player.health = 5000, 10
    with patch('classes.rng.random', return_value=SURE):
        game.process_turn()
    assert game.game_over and game.player.health <= 0 and game.player.perks.queue == []


def test_a_trigger_with_a_cooldown_stays_quiet_until_it_is_over(game: Game) -> None:
    give(game, 'second_wind')
    p = game.player
    p.health = 100
    game.process_turn()
    assert p.health == 200 and p.perks.cooldowns == {'second_wind': 199}
    p.health = 100
    game.process_turn()
    assert p.health <= 101


def test_struck_answers_whoever_reached_you(game: Game) -> None:
    thorns = perks.perks_from_records([{**BASE, 'triggers': [
        {'on': 'struck', 'do': [{'do': 'damage', 'amount': 5}]}]}])
    with patch.dict(PERKS, thorns):
        game.player.perks.chosen = ['x']
        for attack in ('melee', 'ranged', 'spell'):
            with patch('classes.rng.random', return_value=SURE):
                foe = hit_from(game, attack)
                perks.settle(game)
            assert foe.health == 195, attack
            game.enemies = []


# ----------------------------------------------------------------------
# Active perks
# ----------------------------------------------------------------------

def test_ability_menu_uses_aims_and_cools_down(game: Game) -> None:
    give(game, 'lunge', 'parry')
    foe = add_monster(game, 8, 5)
    game.handle_input(ord('a'))
    _, lines = perk_menu.ability_lines(game, 80)
    assert game.ability_mode and lines[0].startswith('a) Lunge (1 turn, range 3, every 8 turns)')
    assert max(map(len, lines)) < 80
    game.handle_input(ord('a'))
    assert not game.ability_mode and game.targeting_mode
    turn = game.turn_count
    with patch('classes.rng.random', return_value=SURE):
        game.handle_input(10)
    assert (game.player.x, foe.health < 200, game.turn_count) == (7, True, turn + 1)
    assert game.player.perks.cooldowns['lunge'] == 7
    game.handle_input(ord('a'))
    assert '[ready in 7]' in perk_menu.ability_lines(game, 80)[1][0]
    game.handle_input(ord('a'))
    assert not game.targeting_mode and 'ready again in 7 turns' in texts(game)
    for _ in range(7):
        game.process_turn()
    assert 'lunge' not in game.player.perks.cooldowns


def test_a_free_ability_takes_no_turn(game: Game) -> None:
    give(game, 'parry')
    turn, defense = game.turn_count, game.player.defense
    assert perks.use(game, PERKS['parry'])
    assert game.turn_count == turn and game.player.defense == defense + 5


@pytest.mark.parametrize('perk, setup, said', [
    ('shield_bash', 'no shield', 'needs a shield'),
    ('lunge', 'afraid', 'too afraid'),
    ('shadowstep', 'rooted', "can't move"),
    ('overload', 'no mana', 'need 3 mana'),
    ('field_surgery', 'foe', 'enemies nearby'),
    ('double_nock', 'no arrows', 'missile weapon and ammunition'),
    ('whirling_blade', 'foe', 'No enemy is in reach'),
    ('hip_throw', 'foe', 'needs your main hand free'),
    ('dig_in', 'foe', 'needs heavy body armour'),
])
def test_refusals_cost_nothing(game: Game, perk: str, setup: str, said: str) -> None:
    give(game, perk)
    p = game.player
    add_monster(game, 12, 5)
    if setup == 'no shield':
        slot = next(s for s in p.equipment.values() if s['name'] == 'shield')
        slot['item'] = None
    elif setup in ('afraid', 'rooted'):
        effects.apply(p, 'fear' if setup == 'afraid' else 'root')
    elif setup == 'no mana':
        p.mana = 0
    elif setup == 'no arrows':
        p.inventory.clear()
    turn, mana = game.turn_count, p.mana
    assert not perks.use(game, PERKS[perk], (12, 5))
    assert said in texts(game) and p.perks.cooldowns == {} and (game.turn_count, p.mana) == (turn, mana)


def test_aimed_perks_need_reach_and_a_clear_line(game: Game) -> None:
    give(game, 'lunge', 'shadowstep')
    foe = add_monster(game, 8, 5)
    add_monster(game, 7, 5)
    assert perks.aim_refusal(game, PERKS['lunge'], 8, 5) == 'Something is in the way.'
    assert perks.aim_refusal(game, PERKS['lunge'], 5, 7) == 'There is no enemy there.'
    foe.x = 10
    assert 'too far' in perks.aim_refusal(game, PERKS['lunge'], 10, 5)
    for spot in ((7, 5), (5, 5), (0, 5)):  # taken, where you stand, a wall
        assert perks.aim_refusal(game, PERKS['shadowstep'], *spot)
    assert perks.aim_refusal(game, PERKS['shadowstep'], 5, 9) == ''


def test_an_arrow_storm_takes_the_nearest_it_can_hit(game: Game) -> None:
    give(game, 'arrow_storm')
    foes = [add_monster(game, x, y) for x, y in ((11, 5), (5, 11), (9, 9), (9, 5), (5, 8), (8, 8), (5, 2))]
    with patch('classes.rng.random', return_value=SURE):
        assert perks.use(game, PERKS['arrow_storm'])
    # (11, 5), (5, 11) and (9, 9) are screened by nearer foes; the rest are hit once each.
    assert [f.health < 200 for f in foes] == [False, False, False, True, True, True, True]


def test_a_blink_lands_on_a_hidden_trap(game: Game) -> None:
    give(game, 'shadowstep')
    game.traps = [Trap(5, 9, 'dart', hidden=True)]
    health = game.player.health
    with patch('classes.rng.random', return_value=SURE):
        perks.use(game, PERKS['shadowstep'], (5, 9))
    assert game.player.health < health and not game.traps[0].hidden


def test_a_push_stops_at_a_wall_and_a_drag_next_to_you(game: Game) -> None:
    for start, tiles, held, end in [((6, 5), 3, False, (9, 5)), ((37, 5), 3, False, (38, 5)), ((6, 6), 1, False, (7, 7)),
                                    ((9, 7), -9, False, (6, 6)), ((6, 5), -1, False, (6, 5)), ((6, 5), 2, True, (6, 5))]:
        game.enemies = []
        foe = add_monster(game, *start)
        if held:
            effects.apply(foe, 'root')
        ACTIONS['push'].run(game, {'do': 'push', 'tiles': tiles}, perks.Moment(target=foe))
        assert (foe.x, foe.y) == end, (start, tiles)
    effects.remove(foe, 'root')
    add_monster(game, 7, 5)
    ACTIONS['push'].run(game, {'do': 'push', 'tiles': 2}, perks.Moment(target=foe))
    assert (foe.x, foe.y) == (6, 5)  # another monster is in the way


def test_only_a_step_from_farther_off_closes_in(game: Game) -> None:
    wield(game, 'Halberd')
    give(game, 'brace')
    foe = add_monster(game, 7, 5)
    with patch('classes.rng.random', return_value=SURE):
        game.turn_system.process(game)  # type: ignore[arg-type]
        assert (foe.x, foe.health < 200) == (6, True)
        health = foe.health
        game.turn_system.process(game)  # type: ignore[arg-type]
    assert foe.health == health  # it was next to you already


def test_a_stunned_player_does_not_strike_back(game: Game) -> None:
    wield(game, 'Halberd')
    give(game, 'brace')
    effects.apply(game.player, 'stun')
    foe = add_monster(game, 7, 5)
    with patch('classes.rng.random', return_value=SURE):
        game.turn_system.process(game)  # type: ignore[arg-type]
    assert (foe.x, foe.health) == (6, 200)


def test_a_hook_drags_along_the_aimed_line_and_not_a_held_foe(game: Game) -> None:
    wield(game, 'Halberd')
    give(game, 'hook')
    foe = add_monster(game, 9, 7)
    game.map[5][7] = '#'  # beside the line, on the way that goes diagonally first
    effects.apply(foe, 'root')
    assert 'held fast' in perks.aim_refusal(game, PERKS['hook'], 9, 7)
    effects.remove(foe, 'root')
    with patch('classes.rng.random', return_value=SURE):
        assert perks.use(game, PERKS['hook'], (9, 7))
    assert foe.health < 200


def test_broken_bones_weaken_spells_too(game: Game) -> None:
    wield(game, 'War Mace')
    give(game, 'broken_bones')
    lost: list[float] = []
    for broken in (False, True):
        game.enemies, game.player.health = [], 500
        foe = add_monster(game, 6, 5)
        if broken:
            effects.apply(foe, 'broken_bones')
        rng.seed(3)
        spell_system.apply_spell(SPELLS['fire_bolt'], foe, game.player, 40, game.messages, game.player, game)
        lost.append(500 - game.player.health)
    assert lost[1] == round(lost[0] * 0.85)


def test_a_volley_throws_what_the_pack_holds(game: Game) -> None:
    give(game, 'volley')
    foe = add_monster(game, 9, 5)
    volley = PERKS['volley']
    assert not perks.use(game, volley, (9, 5)) and 'throwing weapon in your pack' in texts(game)
    assert not Borg(game)._is_thrower()  # pyright: ignore[reportPrivateUsage]
    for _ in range(2):
        pack(game, 'Javelin')
    reach = game.throw_reach(pack(game, 'Javelin'))
    assert 'too far' in perks.aim_refusal(game, volley, 5 + reach + 1, 5)
    with patch('classes.rng.random', return_value=SURE):
        assert perks.use(game, volley, (9, 5))
    assert texts(game).count('You throw the') == 3 and foe.health < 200
    assert game.throwing_weapon() is None and len(game.items) == 3


def test_confusion_spoils_a_lunge(game: Game) -> None:
    give(game, 'lunge')
    foe = add_monster(game, 8, 5)
    effects.apply(game.player, 'confuse')
    with patch('classes.effects.random.random', return_value=SURE):
        assert perks.use(game, PERKS['lunge'], (8, 5))
    assert foe.health == 200 and 'You stumble' in texts(game)


def test_both_hands_need_two_weapons_and_a_feint_opens_one_blow(game: Game) -> None:
    give(game, 'cross_cut', 'feint')
    game.player.skills.values['Backstab'] = 100
    foe = add_monster(game, 6, 5)
    assert not perks.use(game, PERKS['cross_cut'], (6, 5)) and 'a melee weapon in each hand' in texts(game)
    wield_both(game)
    turn = game.turn_count
    with patch('classes.rng.random', return_value=SURE), \
            patch.object(skill_system, 'practice', return_value=[]) as practice:
        assert perks.use(game, PERKS['feint'], (6, 5)) and game.turn_count == turn
        assert skill_system.is_unaware(foe) and foe.ai_state.state == 'alert'
        assert perks.use(game, PERKS['cross_cut'], (6, 5))
    assert texts(game).count('(sneak attack)') == 1 and 'with the off hand' in texts(game)
    assert not skill_system.is_unaware(foe)
    learned = [call.args[1] for call in practice.call_args_list]
    assert 'Daggers' in learned and 'Backstab' not in learned


def free_hands(g: Game) -> None:
    next(s for s in g.player.equipment.values() if s['name'] == 'weapon')['item'] = None


def test_throwing_leaping_and_trading_places(game: Game) -> None:
    g, p = game, game.player
    free_hands(g)
    wield(g, 'Padded Armor')
    give(g, 'hip_throw', 'spring_back', 'vault', 'turnabout')
    foe = add_monster(g, 6, 5)

    def do(perk: str) -> tuple[tuple[int, int], tuple[int, int]]:
        before = g.turn_count
        with patch.object(g, 'process_turn'):
            assert perks.use(g, PERKS[perk], (foe.x, foe.y)), texts(g)
        assert g.turn_count == before
        p.perks.cooldowns.clear()
        return (p.x, p.y), (foe.x, foe.y)
    g.map[5][2] = '#'
    assert do('spring_back') == ((3, 5), (6, 5))  # the wall cuts it short
    p.x = 5
    assert do('vault') == ((8, 5), (6, 5))
    p.x = 5
    assert do('turnabout') == ((6, 5), (5, 5))
    assert do('hip_throw') == ((6, 5), (8, 5))
    p.x = 7
    foe.status_comp.effects.clear()
    effects.apply(foe, 'root')
    for perk in ('turnabout', 'hip_throw'):
        assert perks.aim_refusal(g, PERKS[perk], 8, 5) == 'goblin is held fast.'
    effects.remove(foe, 'root')
    add_monster(g, 6, 5)
    for perk in ('spring_back', 'hip_throw'):  # someone stands behind you
        assert perks.aim_refusal(g, PERKS[perk], 8, 5) == 'There is no room for it.'


def test_moving_and_standing_still(game: Game) -> None:
    p = game.player

    def now() -> tuple[bool, list[int]]:
        test = perks.CONDITIONS
        return (test['moved'].test(p, perks.Moment(), True),
                [n for n in (1, 2, 3) if test['still'].test(p, perks.Moment(), n)])
    game.process_turn()
    game.process_turn()
    assert now() == (False, [1, 2, 3])
    p.x += 1  # a step: monsters act now
    assert now() == (True, [])
    game.process_turn()
    assert now() == (False, [1])  # the next turn, before anything is done
    game.process_turn()
    assert now() == (False, [1, 2])


def test_banish_sends_a_foe_far_off_but_not_a_boss(game: Game) -> None:
    give(game, 'banish')
    foe, boss = add_monster(game, 8, 5), add_monster(game, 5, 8)
    boss.abilities.flags = {'boss'}
    assert not perks.use(game, PERKS['banish'], (5, 8)) and "can't be sent away" in texts(game)
    assert not perks.use(game, PERKS['banish'], (8, 5)) and 'nowhere to send' in texts(game)  # one open room
    wall_across(game)
    with patch.object(game, 'process_turn'):
        assert perks.use(game, PERKS['banish'], (8, 5))
    assert foe.x > 20 and foe.ai_state.state == 'idle' and game.player.mana == 44


def test_a_trap_that_does_not_go_off_is_found(game: Game) -> None:
    give(game, 'soft_step')
    game.traps = [Trap(6, 5, 'alarm')]
    with patch('classes.rng.random', return_value=0.5):
        game.player_move_or_attack(1, 0)
    assert not game.traps[0].hidden and 'before it can go off' in texts(game) and 'shrill' not in texts(game)


# ----------------------------------------------------------------------
# Every perk does something
# ----------------------------------------------------------------------

def hit_from(g: Game, attack: str) -> Entity:
    """A monster next to the player (or 5 tiles off) that attacks it once."""
    foe = add_monster(g, g.player.x + (1 if attack == 'melee' else 5), g.player.y)
    foe.base_damage = 30
    ai = AISystem()
    if attack == 'ranged':
        foe.abilities.ranged = RangedAttack(30, 40, 8)
    if attack == 'spell':
        foe.abilities.spells, foe.mana = ['fire_bolt'], 50
        foe.stats.intelligence = 60
    ai.run_action(foe, g)  # type: ignore[arg-type]
    return foe


# A melee weapon for every weapon skill whose perks need one (the fixture has a sword in hand).
ARMS = {'Backstab': 'Dagger', 'Dual Wielding': 'Dagger', 'Daggers': 'Dagger', 'Axes': 'Battle Axe', 'Blunt Weapons': 'War Mace', 'Polearms': 'Halberd'}
# Body armour for the skills that need some.
SUITS = {'Light Armour': 'Padded Armor', 'Heavy Armour': 'Chain Mail'}
BY_HAND = ('Swords', 'Stealth', 'First Aid', 'Lockpicking', 'Unarmed', 'Light Armour', 'Heavy Armour', 'Dodging', *ARMS)


def player_attacks(g: Game, skill: str, state: dict[str, Any]) -> Entity:
    """One attack of the kind ``skill`` makes on a monster in the state the perk asks for."""
    near = skill in BY_HAND or 'within' in state
    foe = add_monster(g, 6 if near else 11, 5, health=1 if state.get('killed') or state.get('kill') else 200)
    foe.max_health = 200
    plate = forge_equipment(next(t for t in all_equipment if t.slot == 'armor'), depth=1, enchant=False)
    plate.ac = 8
    next(s for s in foe.equipment.values() if s['name'] == 'armor')['item'] = plate
    if 'target_below' in state:
        foe.health = 60
    if state.get('unaware'):
        foe.ai_state.state = 'idle'
    if state.get('around'):
        add_monster(g, foe.x, foe.y + 1)
    if state.get('crowd'):
        add_monster(g, 4, 5)
    if skill == 'Archery':
        g.shoot(foe.x, foe.y)
    elif skill == 'Thrown Weapons':
        g.throw_weapon(foe.x, foe.y)
    elif skill in ('Evocation', 'Meditation'):
        g.cast_spell(perks.tuned_spell(g.player, SPELLS['fire_bolt']), (foe.x, foe.y))
    elif skill == 'Conjuration':
        g.cast_spell(perks.tuned_spell(g.player, SPELLS['poison_cloud']), (foe.x, foe.y))
    else:
        for offhand in (False, True) if skill == 'Dual Wielding' else (False,):
            if foe in g.enemies and g.combat_system.combat(g.player, foe, g.messages, offhand):
                g.credit_kill(foe)
    return foe


def wall_across(g: Game) -> None:
    """A wall across the room at x = 20 with a gap at the bottom."""
    for y in range(1, 18):
        g.map[y][20] = '#'
    g.invalidate_flow_field()
    g.update_fov()


def work_at_trap(g: Game, roll: float) -> dict[str, Any]:
    """Disarm a dart trap next to the player with every roll at ``roll``."""
    g.traps = [Trap(5, 4, 'dart', hidden=False)]
    with patch('classes.rng.random', return_value=roll):
        g.disarm_trap(g.traps[0])
    return {'traps': len(g.traps), 'turn': g.turn_count, 'gold': g.player.money,
            'spare': g.player.status_comp.turns('spare_trap')}


def pick_lock(g: Game) -> None:
    g.map[5][6] = '+'
    g.locked_doors = {(6, 5)}
    with patch('classes.rng.random', return_value=SURE):
        g.try_locked_door(6, 5)


def hits_in_fifty(g: Game, skill: str, foe: Entity) -> int:
    """Attacks that hit a well-guarded foe when the hit roll takes every value from 0 to 0.98."""
    foe.max_health = foe.health = 10_000
    foe.base_defense = 10 if skill in ('Dual Wielding', 'Backstab', 'Perception') else 25
    hits = 0
    for roll in range(50):
        before = foe.health
        with patch('classes.rng.random', return_value=roll / 50):
            if skill == 'Archery':
                g.shoot(foe.x, foe.y)
            else:
                g.combat_system.combat(g.player, foe, g.messages, offhand=skill == 'Dual Wielding')
        hits += foe.health < before
    return hits


def hits_on_me(g: Game) -> int:
    """Shots that hit the player when the hit roll takes every value from 0 to 0.98."""
    foe = add_monster(g, 9, 9)
    foe.base_damage = 10
    hits, health = 0, g.player.health
    for roll in range(50):
        with patch('classes.rng.random', return_value=roll / 50):
            hits += g.combat_system.ranged_attack(foe, g.player, {'min': 1, 'max': 1}, 2, g.messages, 'arrow')[0]
    g.player.health = health
    return hits


def step_up(g: Game) -> Entity:
    """A monster two tiles off that takes one step towards the player."""
    foe = add_monster(g, 7, 5)
    g.turn_system.process(g)  # type: ignore[arg-type]
    return foe


def scene(g: Game, perk: Perk) -> dict[str, Any]:
    """Play the situation the perk is for; returns everything it could have changed."""
    p = g.player
    afield = field_scene(g, perk)
    if afield is not None:
        return afield
    state = {k: v for part in (*perk.bonuses, *perk.modifiers, *perk.triggers) for k, v in part.when.items()}
    names = {m.name for m in perk.modifiers} | {key for b in perk.bonuses for key in b.add}
    events = {t.on for t in perk.triggers}
    state['kill'] = 'kill' in events
    if state.get('moved'):
        p.perks.spot = (4, 5)
    if 'still' in state:
        p.perks.spot, p.perks.stood = (5, 5), 1
    state['around'] = any(a.get('to') == 'around' for a in perk.actions())
    state['crowd'] = perk.active is None and any(a.get('to') in ('adjacent', 'sight') for a in perk.actions())
    trap: dict[str, Any] = {}
    if 'self_below' in state:
        p.health = 100
    if state.get('self_has') == 'shielded':
        effects.apply(p, 'shielded', 40, 3)
    foes: list[Entity] = []
    hits = 0
    roll = SURE
    if perk.active is not None:
        kinds = {a['do'] for a in perk.active.do}
        throws = any(a.get('over') for a in perk.active.do)
        front = (8, 5) if kinds & {'dash', 'push'} and not throws else (6, 5)
        foes = [creature(g, 'goblin', *front) if 'pierce' in names else add_monster(g, *front),
                add_monster(g, *((5, 4) if kinds & {'push', 'leap'} else (4, 5))), add_monster(g, 5, 9)]
        p.add_item(supply('Health Potion'))
        p.money = 1000
        if state['around']:
            foes.append(add_monster(g, front[0], front[1] + 1))
        if 'banish' in kinds:
            wall_across(g)
        if 'disarm' in events:
            trap = work_at_trap(g, SURE)
        if 'self_has' in perk.active.when:
            effects.apply(p, perk.active.when['self_has'])
        p.health = 250
        if 'cure' in kinds and perk.active.borg != 'cast':
            for effect_id in ('root', 'poison', 'bleed'):
                effects.apply(p, effect_id)
        p.perks.uses.clear()
        if 'mana' in kinds:
            p.mana = 10
        if perk.active.peaceful:
            g.enemies = foes = []
        if perk.id in p.perks.chosen:
            far = 5 + min(4, perk.active.range)
            aim = (far, far) if perk.active.target == 'tile' else front
            with patch('classes.rng.random', return_value=SURE):
                assert perks.use(g, PERKS[perk.id], aim), texts(g)
                if {'target_above', 'target_below'} <= set(state):  # what it does to a weak one
                    foes[1].health = 0.3 * foes[1].max_health
                    p.perks.cooldowns.clear()
                    assert perks.use(g, PERKS[perk.id], (foes[1].x, foes[1].y)), texts(g)
        if perk.modifiers and not perk.triggers and perk.active.borg != 'cast':  # what it changes afterwards
            with patch('classes.rng.random', return_value=SURE):
                g.combat_system.combat(p, foes[0], g.messages)
                foes[0].base_damage = 30
                AISystem().run_action(foes[0], g)  # type: ignore[arg-type]
            if 'accuracy' in names:
                hits = hits_in_fifty(g, perk.skill, foes[0])
            if 'notice' in names:
                foes.append(add_monster(g, 16, 5))
                foes[-1].ai_state.state = 'idle'
                AISystem().run_action(foes[-1], g)  # type: ignore[arg-type]
        if perk.active.borg == 'cast':
            foes.append(player_attacks(g, perk.skill, {}))
        if perk.triggers and perk.active.borg == 'guard':  # what the stance does later
            g.enemies = []
            with patch('classes.rng.random', return_value=SURE):
                if 'closes' in events:
                    foes.append(step_up(g))
                    foes[-1].base_damage = 30
                    AISystem().run_action(foes[-1], g)  # type: ignore[arg-type]
                elif 'evaded' in events:
                    with patch('classes.rng.random', return_value=NEVER):
                        foes.append(hit_from(g, 'melee'))
                    perks.settle(g)
                else:
                    player_attacks(g, perk.skill, state)
                    perks.settle(g)
                    foes = list(g.enemies)
                    if 'taken' in names:
                        hit_from(g, 'melee')
        elif 'taken' in names:
            with patch('classes.rng.random', return_value=SURE):
                foes.append(hit_from(g, 'melee'))
    elif 'tinkering' in names or 'disarm' in events:
        trap = work_at_trap(g, 0.97 if 'tinkering' in names else SURE)
    elif 'sprung' in names:
        g.traps = [Trap(6, 5, 'dart')]
        with patch('classes.rng.random', return_value=0.5):
            g.player_move_or_attack(1, 0)
    elif 'unlock' in events:
        pick_lock(g)
        return {'items': len(g.items)}
    elif 'strike_noise' in names:
        add_monster(g, 6, 5).ai_state.state = 'idle'
        g.player_move_or_attack(1, 0)
    elif 'mana' in names and perk.skill == 'Meditation':
        for _ in range(3):
            g.process_turn()
        foes = [player_attacks(g, perk.skill, {})]
    elif 'cast' in events and perk.skill != 'Evocation' or 'spell_power' in names and perk.skill == 'Restoration':  # a spell on yourself
        p.health = min(p.health, 150)
        for effect_id in ('root', 'poison', 'bleed'):
            effects.apply(p, effect_id)
        foes = [add_monster(g, 4, 5)]
        spell = {'Restoration': 'healing', 'Conjuration': 'mage_armour'}.get(perk.skill, 'minor_healing')
        g.cast_spell(SPELLS['blink' if state.get('spell') == 'teleport' else spell], (p.x, p.y))
        if 'taken' in names:
            with patch('classes.rng.random', return_value=SURE):
                foes.append(hit_from(g, 'melee'))
    elif 'closes' in events:
        with patch('classes.rng.random', return_value=SURE):
            foes = [step_up(g)]
            if names:  # what the step brought on
                foes[0].base_damage = 30
                g.combat_system.combat(p, foes[0], g.messages)
                AISystem().run_action(foes[0], g)  # type: ignore[arg-type]
    elif 'catch' in names:
        with patch('classes.rng.random', return_value=SURE):
            g.throw_weapon(9, 5)
        return {'pack': sorted((i.name, n) for i, n in p.get_inventory_items())}
    elif names & {'defense', 'taken'} or events & {'evaded', 'struck', 'hurt'}:
        roll = NEVER if 'evaded' in events else SURE
        with patch('classes.rng.random', return_value=roll):
            kinds = {str(part.when['attack']) for part in (*perk.modifiers, *perk.triggers) if 'attack' in part.when} or {'melee'}
            if any(a['do'] == 'mana' for a in perk.actions()):
                p.mana = 10
            for kind in sorted(kinds):
                g.enemies = []
                if state['around']:
                    add_monster(g, 7, 5)
                foes.append(hit_from(g, kind))
                foes += g.enemies[:-1]
                if 'hit' in events:  # what the player's hit does to the monster's next attack
                    g.combat_system.combat(p, foes[-1], g.messages, offhand=perk.skill == 'Dual Wielding')
                    perks.settle(g)
                    AISystem().run_action(foes[-1], g)  # type: ignore[arg-type]
        with patch('classes.rng.random', return_value=SURE):
            perks.settle(g)
            if events & {'hurt', 'struck'} and 'taken' in names:  # what the first wound brought on
                for kind in sorted(kinds):
                    g.enemies = []
                    foes.append(hit_from(g, kind))
            if 'damage' in names:
                g.combat_system.combat(p, foes[0], g.messages)
                perks.settle(g)
    elif 'noise' in names:
        g.player_move_or_attack(1, 0)
        foes = []
    elif 'notice' in names:
        foe = add_monster(g, 20, 5)
        foe.ai_state.state = 'idle'
        AISystem().run_action(foe, g)  # type: ignore[arg-type]
        return {'state': foe.ai_state.state}
    elif 'natural_healing' in names:
        p.health, p.mana = 100, 10
        for _ in range(20):
            g.process_turn()
    elif 'healing' in names:
        p.health = 100
        p.heal(20)
    elif 'affliction' in names:
        p.apply_poison(1, 10)
        return {'turns': p.status_comp.turns('poison')}
    elif 'falloff' in names:
        foe = add_monster(g, 11, 5)
        p.base_damage = 60  # only the distance can make it miss
        with patch('classes.rng.random', return_value=0.75):  # hits only without the full falloff
            for _ in range(3):
                g.shoot(11, 5)
        return {'health': foe.health}
    else:
        with patch('classes.rng.random', return_value=SURE):
            if any(a['do'] == 'cure' for a in perk.actions()):
                effects.apply(p, 'root')
            p.health = min(p.health, 400)
            if {t.when.get('unaware') for t in perk.triggers} == {True, False}:
                foes.append(player_attacks(g, perk.skill, {**state, 'unaware': False}))
                perks.settle(g)
                foes += g.enemies
                g.enemies = []
            foe = player_attacks(g, perk.skill, state)
            perks.settle(g)
            if {'target_has', 'target_hindered', 'self_has'} & set(state) and foe in g.enemies:  # what the first hit did
                g.combat_system.combat(p, foe, g.messages)
            foes += g.enemies
            if state.get('killed') and 'damage' in names:  # what the kill leaves behind
                foes.append(player_attacks(g, perk.skill, {}))
        if 'accuracy' in names:
            hits = hits_in_fifty(g, perk.skill, foes[0])
    if 'defense' in names:
        hits = hits_on_me(g)
    return {
        'hits': hits,
        'me': (p.health, p.mana, p.x, p.y, p.defense, p.get_stat('speed'), {e.id: e.turns for e in p.status_comp.effects.values()}),
        'foes': [(f.health, f.ai_state.state, f.x, f.y, sorted(f.status_comp.effects)) for f in foes],
        'spells': [perks.tuned_spell(p, SPELLS[spell]) for spell in ('fire_bolt', 'poison_cloud')],
        'trap': trap,
        'pack': (sum(p.inventory.values()), p.money),
    }


def _quiet_noise(self: Game, x: int, y: int, level: float) -> None:
    self.heard = getattr(self, 'heard', 0) + level  # type: ignore[attr-defined]


def play_scene(game: Game, perk_id: str, tmp_path: Path, perk: Perk | None) -> dict[str, Any]:
    """The scene of ``perk_id`` for a player with ``perk`` in its place, or with none."""
    shape = PERKS[perk_id]
    manager = SaveManager(str(tmp_path))
    if not Path(manager.slot_path(1)).exists():
        game.player.skills.values[PERKS[perk_id].skill] = 1000
        if shape.skill in ARMS:
            wield(game, ARMS[shape.skill])
        if shape.skill == 'Dual Wielding':
            wield_both(game)
        if shape.skill == 'Unarmed':
            next(s for s in game.player.equipment.values() if s['name'] == 'weapon')['item'] = None
        if shape.skill in SUITS:
            wield(game, SUITS[shape.skill])
        for _ in range(6 if shape.skill == 'Thrown Weapons' else 0):
            pack(game, 'Javelin')
        manager.save_game(game, 1)
    manager.load_game(game, 1)
    game.update_fov()
    rng.seed(11)
    with patch.object(Game, 'emit_noise', _quiet_noise), patch.dict(PERKS, {perk_id: perk} if perk else {}):
        if perk is not None:
            assert perks.choose(game.player, perk_id)
        game.heard = 0  # type: ignore[attr-defined]
        return {**scene(game, shape), 'noise': game.heard}  # type: ignore[attr-defined]


@pytest.mark.parametrize('perk_id', list(PERKS))
def test_every_perk_changes_what_happens(game: Game, perk_id: str, tmp_path: Path) -> None:
    """The same scene from the same seed with and without the perk must differ."""
    without = play_scene(game, perk_id, tmp_path, None)
    assert play_scene(game, perk_id, tmp_path, PERKS[perk_id]) != without


def _parts(perk: Perk) -> list[Perk]:
    """The perk without one of its modifiers or actions, for each of them."""
    lesser = [replace(perk, bonuses=tuple(b for b in perk.bonuses if b is not gone)) for gone in perk.bonuses]
    lesser += [replace(perk, modifiers=tuple(m for m in perk.modifiers if m is not gone)) for gone in perk.modifiers]
    for trigger in perk.triggers:
        lesser += [replace(perk, triggers=tuple(
            replace(t, do=tuple(a for a in t.do if a is not gone)) for t in perk.triggers)) for gone in trigger.do]
    if perk.active is not None and len(perk.active.do) > 1:
        lesser += [replace(perk, active=replace(perk.active, do=tuple(a for a in perk.active.do if a is not gone)))
                   for gone in perk.active.do]
    return lesser


MANY_PARTS = [perk_id for perk_id, perk in PERKS.items() if len(_parts(perk)) > 1]


@pytest.mark.parametrize('perk_id', MANY_PARTS)
def test_every_part_of_a_perk_counts(game: Game, perk_id: str, tmp_path: Path) -> None:
    whole = play_scene(game, perk_id, tmp_path, PERKS[perk_id])
    for lesser in _parts(PERKS[perk_id]):
        assert play_scene(game, perk_id, tmp_path, lesser) != whole, lesser


# ----------------------------------------------------------------------
# Saves, packs, the borg
# ----------------------------------------------------------------------

def test_perks_and_cooldowns_survive_a_save(game: Game, tmp_path: Path) -> None:
    give(game, 'parry', 'riposte')
    perks.use(game, PERKS['parry'])
    game.process_turn()
    before = perks.perks_to_dict(game.player)
    manager = SaveManager(str(tmp_path))
    manager.save_game(game, 1)
    game.player.perks.chosen.clear()
    game.player.perks.cooldowns.clear()
    manager.load_game(game, 1)
    assert perks.perks_to_dict(game.player) == before and before['cooldowns'] == {'parry': 24}
    game.process_turn()
    assert game.player.perks.cooldowns == {'parry': 23}


def test_an_older_save_has_its_choices_pending(game: Game, tmp_path: Path) -> None:
    game.player.skills.values.update({'Swords': 720, 'Shields': 100})
    manager = SaveManager(str(tmp_path))
    manager.save_game(game, 1)
    path = Path(manager.slot_path(1))
    data = json.loads(path.read_text())
    assert data['version'] >= PERKS_SAVE_VERSION
    data['version'] = '2.27'
    del data['player']['perks']
    path.write_text(json.dumps(data))
    manager.load_game(game, 1)
    assert perks.pending(game.player) == [('Swords', 250), ('Swords', 500), ('Swords', 700)]


def test_a_perk_gone_from_the_data_opens_its_choice_again(game: Game) -> None:
    p = game.player
    p.skills.values['Swords'] = 250
    perks.perks_from_dict(p, {'chosen': ['gone', 'lunge', 'riposte'], 'cooldowns': {'gone': 3, 'lunge': 2}})
    assert (p.perks.chosen, p.perks.cooldowns) == (['lunge'], {'lunge': 2})
    perks.perks_from_dict(p, {'chosen': ['gone']})
    assert perks.pending(p) == [('Swords', 250)]


def test_a_pack_adds_perks_and_its_mistakes_are_reported(tmp_path: Path) -> None:
    def pack(name: str, record: dict[str, Any]) -> data_packs.PackManifest:
        root = tmp_path / name
        root.mkdir()
        manifest = {'format': 1, 'id': name, 'version': '1.0.0', 'name': name}
        (root / 'pack.json').write_text(json.dumps(manifest))
        (root / 'perks.json').write_text(json.dumps([record]))
        return data_packs.read_manifest(root)
    good = {**BASE, 'id': 'chop', 'skill': 'Axes', 'modifiers': [{'modify': 'damage', 'factor': 1.1}]}
    bad = {**BASE, 'id': 'itch', 'triggers': [{'on': 'hit', 'do': [{'do': 'status', 'status': 'itch'}]}]}
    before = list(PERKS)
    previous = data_packs.active_content()
    content = data_packs.activate([pack('good', good), pack('bad', bad)])
    try:
        assert [p.id for p in content.packs] == ['good'] and list(PERKS) == [*before, 'chop']
        assert any('itch' in str(d) and d.pack == 'bad' for d in content.diagnostics)
    finally:
        data_packs.restore(previous)
    assert list(PERKS) == before


def test_the_borg_takes_the_first_perk_without_a_random_number(game: Game) -> None:
    game.player.skills.values.update({'Swords': 500, 'Stealth': 250})
    state = rng.state_to_json()
    Borg(game).choose_perks()
    assert set(game.player.perks.chosen) == {'riposte', 'deep_cut', 'feather_step'}
    assert rng.state_to_json() == state


@pytest.mark.parametrize('perk_id, foes, health', [
    ('lunge', [(8, 5)], 500), ('parry', [(6, 5)], 500), ('whirling_blade', [(6, 5), (4, 5)], 500),
    ('arrow_storm', [(12, 5), (12, 8)], 500), ('unbroken', [(6, 5)], 200), ('vanish', [(6, 5)], 100),
    ('shadowstep', [(6, 5)], 100), ('field_surgery', [], 200), ('overload', [(12, 5)], 500),
    ('size_up', [(8, 5)], 500), ('quarry', [(8, 5)], 500), ('awaken_arms', [(6, 5)], 500),
    ('cover_your_tracks', [(6, 5)], 100),
    ('hook', [(8, 5)], 500), ('wide_sweep', [(7, 5), (4, 5)], 500), ('steel_rain', [(8, 5), (8, 7)], 500),
])
def test_the_borg_uses_its_active_perks(game: Game, perk_id: str, foes: list[tuple[int, int]], health: int) -> None:
    give(game, perk_id)
    game.player.health = health
    game.player.inventory = Counter({i: n for i, n in game.player.inventory.items() if i.is_ammo})  # no potion
    if PERKS[perk_id].skill == 'Polearms':
        wield(game, 'Halberd')
    if PERKS[perk_id].skill == 'Thrown Weapons':
        pack(game, 'Javelin')
    for x, y in foes:
        add_monster(game, x, y)
    Borg(game, takes_perks=False).play_turn()
    assert perk_id in game.player.perks.cooldowns


def test_perks_never_cut_damage_below_the_floor() -> None:
    hero = Entity(0, 0, '@', 'Hero', 10, 0, 0)
    hero.perks.chosen = [p.id for p in PERKS.values() if any(m.name == 'taken' for m in p.modifiers)]
    with patch.object(perks, 'modify', return_value=1.0):
        assert perks.damage_taken(hero, 200, perks.Moment('spell')) == round(200 * perks.LEAST_TAKEN)
        assert perks.damage_taken(hero, 2, perks.Moment('spell')) == 1

"""Status effects (``classes/effects.py``): each effect on the player and on monsters through the real
turn loop, the rules of loss of control, off-level time, the save migration and the content hooks."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes import effects, rng, scripting
from classes.borg import Borg
from classes.ecs import OnHitEffect, abilities_from_dict, abilities_to_dict
from classes.effects import EFFECTS, STEADFAST
from classes.entity import Entity
from classes.game import Game
from classes.level_state import settle_enemies
from classes.monster_loader import all_monsters
from classes.save_manager import EFFECTS_SAVE_VERSION, SaveManager, migrate_effects
from classes.skill_system import is_unaware
from classes.spell_system import SPELLS, Spell, cast
from classes.systems.ai_system import AISystem
from classes.targeting import describe_tile, enemy_seen

CONTROL = ('stun', 'sleep', 'fear', 'charm', 'confuse', 'root', 'blind')
ZAP = Spell('zap', 'Zap', 'evocation', 1, 0, 8, 'bolt', 'status', 0, 0, 0, duration=3, status='stun')


@pytest.fixture
def game(minimal_game: Game) -> Game:
    g = minimal_game
    rng.seed(5)
    g.allow_enemy_spawning = False
    g.player.skills.learns = True
    g.player.max_health = g.player.health = 500
    g.player.x, g.player.y = 5, 5
    g.map = [['#' if x in (0, 39) or y in (0, 19) else '.' for x in range(80)] for y in range(24)]
    g.height, g.width = 24, 80
    g.visible = [[False] * 80 for _ in range(24)]
    g.explored = [[False] * 80 for _ in range(24)]
    g.rooms = [(1, 1, 38, 18)]
    g.enemies = []
    g.invalidate_flow_field()
    g.update_fov()
    return g


def add_monster(g: Game, x: int, y: int, name: str = 'goblin', health: float = 200) -> Entity:
    m = Entity(x, y, 'g', name, health, 1, 0)
    m.speed, m.perception = 100, 20
    m.ai_state.state = 'alert'
    g.enemies.append(m)
    return m


def attacks_on_player(g: Game) -> int:
    return sum(str(m).startswith((f'goblin hits {g.player.name}', f'goblin misses {g.player.name}'))
               for m in g.messages)


# --- each effect on a monster --------------------------------------------------

@pytest.mark.parametrize('effect_id', ['stun', 'sleep', 'fear', 'charm'])
def test_a_held_monster_loses_exactly_its_turns(game: Game, effect_id: str) -> None:
    monster = add_monster(game, 6, 5)
    monster.abilities.flags = set()
    # Nowhere to run, so a frightened one could only fight.
    for x, y in ((7, 4), (7, 5), (7, 6), (6, 4), (6, 6)):
        game.map[y][x] = '#'
    assert effects.apply(monster, effect_id, 3)
    for turn in range(3):
        assert monster.has_effect(effect_id), turn
        game.process_turn()
    assert attacks_on_player(game) == 0 and not monster.has_effect(effect_id)
    assert EFFECTS[effect_id].text['end_other'].format(name='goblin') in game.messages
    game.process_turn()
    assert attacks_on_player(game) == 1


def test_a_frightened_monster_runs_and_a_rooted_one_stays_but_fights(game: Game) -> None:
    runner, rooted = add_monster(game, 7, 5), add_monster(game, 5, 8)
    effects.apply(runner, 'fear', 4)
    effects.apply(rooted, 'root', 4)
    for _ in range(3):
        game.process_turn()
    assert runner.x >= 9 and (rooted.x, rooted.y) == (5, 8)
    rooted.x, rooted.y = 5, 6
    game.process_turn()
    assert attacks_on_player(game) == 1


def test_a_charmed_monster_fights_the_others_for_the_player(game: Game) -> None:
    friend, foe = add_monster(game, 8, 5), add_monster(game, 11, 5, 'orc', health=1)
    foe.xp_reward, friend.strength, friend.level = 10, 40, 30
    effects.apply(friend, 'charm', 20)
    before = game.player.xp
    for _ in range(12):
        game.process_turn()
    assert foe not in game.enemies and game.player.xp > before
    assert attacks_on_player(game) == 0
    friend.health -= 1  # hurting it breaks the charm
    assert not friend.has_effect('charm')


def test_a_confused_monster_stumbles(game: Game) -> None:
    monster = add_monster(game, 20, 5)
    effects.apply(monster, 'confuse', 40)
    away = 0
    for _ in range(30):
        before = monster.x
        game.process_turn()
        away += monster.x > before
    assert away


def test_blindness_and_an_invisible_player_hide_the_player_from_afar_only(game: Game) -> None:
    ai = AISystem()
    monster = add_monster(game, 12, 5)
    for target, effect_id in ((monster, 'blind'), (game.player, 'invisible')):
        assert ai._can_see_player(monster, game)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
        effects.apply(target, effect_id, 5)
        assert not ai._can_see_player(monster, game)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
        monster.x = 6
        assert ai._can_see_player(monster, game)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
        monster.x = 12
        effects.remove(target, effect_id)


def test_silence_stops_a_monster_casting(game: Game) -> None:
    caster = add_monster(game, 12, 5)
    caster.abilities.spells = ['magic_missile']
    caster.max_mana = caster.mana = 1000
    effects.apply(caster, 'root', 60)
    effects.apply(caster, 'silence', 30)
    for _ in range(30):
        game.process_turn()
    assert not any('casts' in str(m) for m in game.messages)
    for _ in range(25):
        game.process_turn()
    assert any('casts' in str(m) for m in game.messages)


def test_an_invisible_monster_shows_only_side_by_side(game: Game) -> None:
    monster = add_monster(game, 9, 5)
    effects.apply(monster, 'invisible', 5)
    assert not enemy_seen(monster, game.visible, (5, 5))
    assert enemy_seen(monster, game.visible, (8, 5))


@pytest.mark.parametrize('effect_id, speed, energy', [
    ('slow', 100, 50), ('slow', 5, 3), ('chill', 5, 3), ('chill', 100, 50), ('haste', 100, 130),
])
def test_speed_effects_on_a_monster(effect_id: str, speed: int, energy: int) -> None:
    monster = Entity(0, 0, 'g', 'goblin', 10, 1, 0)
    monster.speed = speed
    effects.apply(monster, effect_id, 5, 30)
    assert effects.monster_energy(monster) == energy


# --- each effect on the player ---------------------------------------------------

@pytest.mark.parametrize('effect_id', ['stun', 'sleep'])
@pytest.mark.parametrize('own_action', [True, False])
def test_the_player_loses_exactly_the_turns_of_a_stun(game: Game, effect_id: str, own_action: bool) -> None:
    """The same count whether it struck in the player's own action or in the monsters' phase."""
    start = game.turn_count
    if own_action:
        effects.apply(game.player, effect_id, 3)
    else:
        game.turn_system.ai_system.run_action = (  # type: ignore[method-assign]
            lambda enemy, g: effects.apply(game.player, effect_id, 3) and None)
        add_monster(game, 20, 10)
    game.process_turn()
    assert game.turn_count - start == 1 + 3
    assert not game.player.has_effect(effect_id) and game.player.has_effect(STEADFAST)
    assert EFFECTS[effect_id].text['end'] in game.messages


def test_damage_wakes_the_player_at_once(game: Game) -> None:
    game.player.apply_poison(1, 20)
    effects.apply(game.player, 'sleep', 10)
    start = game.turn_count
    game.process_turn()
    assert game.turn_count - start == 1 and game.player.has_effect(STEADFAST)
    game.process_turn()
    assert game.messages.count('You wake up.') == 1


def test_what_the_player_cannot_do(game: Game) -> None:
    monster = add_monster(game, 6, 5)
    effects.apply(monster, 'stun', 500)
    p = game.player
    p.known_spells, p.max_mana, p.mana = ['magic_missile'], 50, 50
    refusals: dict[str, tuple[Callable[[], Any], ...]] = {
        'fear': (lambda: game.player_move_or_attack(1, 0),),
        'charm': (lambda: game.player_move_or_attack(1, 0), game.start_fire, game.start_throw,
                  lambda: game.cast_spell(SPELLS['magic_missile'], (6, 5))),
        'silence': (game.start_cast, lambda: game.cast_spell(SPELLS['magic_missile'], (6, 5))),
    }
    for effect_id, actions in refusals.items():
        effects.apply(p, effect_id, 5)
        for act in actions:
            turn = game.turn_count
            act()
            assert str(game.messages[-1]).startswith(EFFECTS[effect_id].text['refuse']) and game.turn_count == turn
        p.status_comp.effects.clear()
    assert monster.health == 200 and p.mana == 50 and not game.spell_mode


def test_a_charmed_player_may_still_cast_on_themself(game: Game) -> None:
    game.player.mana = 50
    effects.apply(game.player, 'charm', 5)
    game.cast_spell(SPELLS['mage_armour'], (5, 5))
    assert game.player.has_effect('shielded')


def test_a_stun_from_outside_a_turn_leaves_no_free_action(game: Game) -> None:
    monster = add_monster(game, 6, 5)
    effects.apply(monster, 'stun', 50)
    effects.apply(game.player, 'stun', 3)
    game.handle_input(next(k for k, step in game.input_handler.direction_keys().items() if step == (1, 0)))
    assert monster.health == 200 and not game.player.has_effect('stun')


@pytest.mark.parametrize('effect_id', [*CONTROL, 'slow', 'silence'])
def test_walking_exploring_and_resting_end_under_every_effect(game: Game, effect_id: str) -> None:
    game.stdscr = None
    for command in (lambda: game.walk_to(20, 10), game.auto_explore, game.rest_until_healed):
        game.player.status_comp.effects.clear()
        game.player.x, game.player.y, game.player.health = 5, 5, 499
        effects.apply(game.player, effect_id, 6)
        command()
    assert not game.game_over


def test_a_change_of_place_frees_a_rooted_player(game: Game) -> None:
    effects.apply(game.player, 'root', 50)
    game._load_overworld()  # pyright: ignore[reportPrivateUsage]
    assert not game.player.has_effect('root')


def test_a_rooted_player_strains_in_place_and_teleporting_frees_it(game: Game) -> None:
    effects.apply(game.player, 'root', 5)
    turn = game.turn_count
    game.player_move_or_attack(1, 0)
    assert (game.player.x, game.player.y) == (5, 5) and game.turn_count == turn + 1
    game.player.mana = 50
    cast(game.player, SPELLS['blink'], (5, 5), game.map, [game.player], [], player=game.player)
    assert not game.player.has_effect('root')


def test_a_confused_player_staggers_and_misaims(game: Game) -> None:
    effects.apply(game.player, 'confuse', 60)
    seen: set[tuple[int, int]] = set()
    for _ in range(40):
        game.player.x, game.player.y = 5, 5
        turn = game.turn_count
        game.player_move_or_attack(1, 0)
        assert game.turn_count == turn + 1
        seen.add((game.player.x, game.player.y))
    assert (6, 5) in seen and len(seen) > 3
    aims = {game._confused_aim(9, 5) for _ in range(40)}  # pyright: ignore[reportPrivateUsage]
    assert (9, 5) in aims and len(aims) > 3 and all(0 <= x < game.width and 0 <= y < game.height for x, y in aims)


def test_a_blind_player_sees_one_step(game: Game) -> None:
    effects.apply(game.player, 'blind', 3)
    game.update_fov()
    assert {(x, y) for y, row in enumerate(game.visible) for x, on in enumerate(row) if on} == {
        (x, y) for x in (4, 5, 6) for y in (4, 5, 6)}
    for _ in range(4):
        game.process_turn()
    assert game.visible[10][20]


@pytest.mark.parametrize('effect_id, scale', [('slow', 2.0), ('chill', 2.0), ('haste', 100 / 130)])
def test_speed_effects_on_the_player(game: Game, effect_id: str, scale: float) -> None:
    game.player.speed = 100
    effects.apply(game.player, effect_id, 5, 30)
    assert effects.monster_time_scale(game.player) == scale


# --- the same on both ------------------------------------------------------------

@pytest.mark.parametrize('on_player', [True, False])
def test_periodic_and_stat_effects_work_on_both(game: Game, on_player: bool) -> None:
    other = add_monster(game, 20, 10)
    target = game.player if on_player else other
    target.max_health, target.health = 200, 100
    defense, dexterity = target.defense, target.get_stat('dexterity')
    for effect_id, turns, magnitude in (('bleed', 2, 3), ('bleed', 4, 2), ('regenerate', 3, 4), ('burn', 2, 6),
                                        ('shielded', 9, 5), ('chill', 9, None)):
        assert effects.apply(target, effect_id, turns, magnitude)
    assert target.get_stat('dexterity') == dexterity - 4
    assert abs(target.defense - (defense + 5 - 4 * 0.3)) < 0.06
    changes: list[float] = []
    for _ in range(5):
        before = target.health
        game.process_turn()
        changes.append(target.health - before)
    # Bleeding adds up (3 + 2) and keeps the longer 4 turns.
    assert changes == [-6 - 5 + 4, -6 - 5 + 4, -5 + 4, -5, 0]


def test_a_monster_that_bleeds_to_death_is_the_players_kill(game: Game) -> None:
    monster = add_monster(game, 20, 10, health=2)
    monster.xp_reward = 10
    effects.apply(monster, 'bleed', 3, 5)
    before = game.player.xp
    game.process_turn()
    assert monster not in game.enemies and game.player.xp > before


def test_the_player_can_bleed_to_death(game: Game) -> None:
    game.player.health = 2
    effects.apply(game.player, 'bleed', 3, 5)
    game.process_turn()
    assert game.game_over and game.killed_by == 'bleeding'


def test_immunity_and_partial_resistance(game: Game) -> None:
    for target in (game.player, add_monster(game, 9, 9)):
        target.abilities.resistances = {'mind': 1.0, 'bleeding': 1.0, 'stun': 0.5}
        assert not any(effects.apply(target, e) for e in ('sleep', 'fear', 'charm', 'confuse', 'bleed'))
        assert effects.apply(target, 'stun', 6) and target.status_comp.turns('stun') == 3
        messages: list[str] = []
        assert not effects.inflict(target, 'sleep', messages) and 'unaffected' in messages[0]


# --- bosses ------------------------------------------------------------------------

def test_no_chain_of_control_holds_a_boss(game: Game) -> None:
    boss = add_monster(game, 20, 10, name=next(m.name for m in all_monsters if m.unique))
    plain, flagged = add_monster(game, 25, 10), add_monster(game, 30, 10)
    flagged.abilities.flags = {'boss'}
    free = {id(m): 0 for m in game.enemies}
    for _ in range(60):
        for m in game.enemies:
            for effect_id in CONTROL:
                effects.apply(m, effect_id, 4)
            free[id(m)] += effects.blocker(m, 'act') is None
        game.process_turn()
    assert free[id(plain)] == 0
    assert free[id(boss)] == free[id(flagged)] >= 40


def test_a_boss_still_suffers_other_effects_while_steadfast(game: Game) -> None:
    boss = add_monster(game, 20, 10)
    boss.abilities.flags = {'boss'}
    effects.apply(boss, STEADFAST)
    assert not effects.apply(boss, 'stun') and effects.apply(boss, 'slow') and effects.apply(boss, 'bleed')


# --- away from the level ------------------------------------------------------------

def test_time_away_matches_the_rules() -> None:
    m = Entity(0, 0, 'g', 'goblin', 100, 1, 0)
    m.abilities.flags = {'boss'}
    m.apply_poison(2, 50)
    effects.apply(m, 'burn', 12, 3)
    effects.apply(m, 'stun', 6)
    effects.apply(m, 'slow', 40)
    settle_enemies([m], 5)
    # Poison is over however long it had left; the stun (3 turns on a boss) left 5 - 2 of steadfast.
    assert m.health == 100 - 5 * 2 - 5 * 3 and not m.poisoned
    assert {e: a.turns for e, a in m.status_comp.effects.items()} == {'burn': 7, 'slow': 35, STEADFAST: 3}
    settle_enemies([m], 500)
    assert m.health >= 1 and not m.status_comp.effects


# --- content hooks ------------------------------------------------------------------

def test_a_monsters_hit_and_a_spell_apply_effects(game: Game) -> None:
    monster = add_monster(game, 6, 5)
    monster.abilities.on_hit = [OnHitEffect('status', amount=2, duration=4, status='bleed')]
    AISystem()._apply_on_hit(monster, game)  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    bleed = game.player.status_comp.effects['bleed']
    assert (bleed.turns, bleed.magnitude, bleed.source) == (4, 2, 'goblin')
    assert abilities_from_dict(abilities_to_dict(monster.abilities)) == monster.abilities
    everyone = [game.player, monster]
    cast(monster, ZAP, (5, 5), game.map, everyone, game.messages, player=game.player)
    cast(game.player, ZAP, (6, 5), game.map, everyone, game.messages, player=game.player)
    assert game.player.status_comp.turns('stun') == monster.status_comp.turns('stun') == 3
    assert 'You are stunned!' in game.messages and 'goblin is stunned!' in game.messages


def test_scripts_apply_query_and_remove_effects(game: Game) -> None:
    ctx = scripting.ScriptContext(game, 'pack', 'item_used', user=game.player)
    you = ctx.player
    assert you is not None
    assert ctx.apply_effect(you, 'slow', 3) and ctx.has_effect(you, 'slow')
    assert ctx.remove_effect(you, 'slow') and not ctx.has_effect(you, 'slow')
    with pytest.raises(ValueError, match='unknown status effect'):
        ctx.apply_effect(you, 'nope')


def test_bad_records_are_named() -> None:
    for bad, message in (({'stacking': 'pile'}, 'stacking'), ({'prevents': ['breathe']}, 'prevents'),
                         ({'behavior': 'dance'}, 'behavior'), ({'turns': 0}, 'turns'), ({'colour': 1}, 'unknown keys'),
                         ({'text': {'begin': ''}}, 'text')):
        with pytest.raises(ValueError, match=message):
            effects.parse_effect({'id': 'x', **bad})


# --- what is shown -------------------------------------------------------------------

def test_every_active_effect_is_on_the_status_bar_even_on_a_narrow_terminal(game: Game) -> None:
    screen = MagicMock()
    screen.getmaxyx.return_value = (24, 80)
    for effect_id in ('poison', 'stun', 'slow', 'shielded', 'invisible'):
        effects.apply(game.player, effect_id)
    game.player.apply_temporary_boost('strength', 3, 9)
    with patch('classes.renderer.as_display'), patch('classes.renderer.screen_colour', return_value=0):
        game.renderer._draw_map_screen(screen)  # pyright: ignore[reportPrivateUsage]
    drawn = [c.args for c in screen.addstr.call_args_list]
    assert all(x + len(text) < 80 for _, x, text, *_ in drawn)
    shown = ' '.join(text for y, _, text, *_ in drawn if y in (18, 20))
    for label in ('Poisoned', 'Stunned', 'Slowed', 'Shielded', 'Invisible', 'Str +3'):
        assert label in shown


def test_look_names_a_monsters_effects(game: Game) -> None:
    monster = add_monster(game, 6, 5)
    effects.apply(monster, 'sleep')
    assert 'asleep' in describe_tile(game, 6, 5)[0] and is_unaware(monster)


# --- saves -----------------------------------------------------------------------------

def test_effects_round_trip(game: Game) -> None:
    monster = add_monster(game, 9, 9)
    for target in (game.player, monster):
        for i, effect_id in enumerate(('poison', 'haste', 'stun', 'chill')):
            effects.apply(target, effect_id, 5 + i, 1.5, source='test')
    manager = SaveManager()
    manager.save_game(game, 1)
    loaded = Game.create_minimal(24, 80, None)
    manager.load_game(loaded, 1)
    assert loaded.player.status_comp == game.player.status_comp
    assert loaded.enemies[0].status_comp == monster.status_comp


def test_older_saves_turn_their_fields_into_effects() -> None:
    def old() -> dict[str, Any]:
        return {'status': {'boosts': {'speed': {'value': 4, 'duration': 9}, 'defense': {'value': 2, 'duration': 3}},
                           'poisoned': True, 'poison_turns': 6, 'poison_damage': 1.5, 'burn_turns': 4,
                           'burn_damage': 2.0, 'freeze_turns': 3, 'hunger': 7, 'hunger_ticks': 1}}
    clean: dict[str, Any] = {'status': {'boosts': {}, 'poisoned': False, 'poison_turns': 0, 'burn_turns': 0, 'freeze_turns': 0}}
    want = [('haste', 9, 4), ('shielded', 3, 2), ('poison', 6, 1.5), ('burn', 4, 2.0), ('chill', 3, 1.0)]
    for version in ('2.25', '2.26'):
        data: dict[str, Any] = {
            'version': version, 'player': old(), 'level_cache': [{'enemies': [old()]}],
            'game_state': {'enemies': [old(), clean, {}], 'overworld_enemies': [old()]}}
        migrate_effects(data)
        state = data['game_state']
        for creature in (data['player'], state['enemies'][0], state['overworld_enemies'][0],
                         data['level_cache'][0]['enemies'][0]):
            assert [(e['id'], e['turns'], e['magnitude']) for e in creature['status']['effects']] == want
        assert state['enemies'][1]['status']['effects'] == []
    now: dict[str, Any] = {'version': EFFECTS_SAVE_VERSION, 'player': {'status': {'effects': ['kept']}}}
    migrate_effects(now)
    assert now['player']['status']['effects'] == ['kept']


# --- the borg ---------------------------------------------------------------------------

@pytest.mark.parametrize('effect_id', [*CONTROL, 'silence', 'slow'])
def test_the_borg_wins_through_every_effect(game: Game, effect_id: str) -> None:
    game.player.strength = 60
    monster = add_monster(game, 9, 5, health=60)
    monster.abilities.on_hit = [OnHitEffect('status', amount=1, duration=4, status=effect_id)]
    bot = Borg(game, knows_all=True)
    for _ in range(150):
        if not game.enemies:
            break
        assert bot.play_turn() != 'stuck'
    assert not game.enemies

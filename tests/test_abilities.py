"""Tests for the monster ability schema (chunk 8): loader, saves, AI and status use."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from classes.ecs import (
    AbilitiesComponent,
    OnHitEffect,
    RangedAttack,
    abilities_from_dict,
    abilities_to_dict,
)
from classes.entity import Entity
from classes.game import Game
from classes.monster_loader import MonsterTemplate, load_monsters
from classes.save_manager import SaveManager
from classes.systems.ai_system import THIEF_FLEE_TURNS, AISystem
from classes.targeting import enemy_seen, visible_targets


def _monster(x: int, y: int, name: str = "goblin", health: float = 20) -> Entity:
    enemy = Entity(x, y, 'g', name, health, 0, 0)
    enemy.ai_state.state = "alert"
    return enemy


def _all_visible(game: Game) -> None:
    game.visible = [[True] * game.width for _ in range(game.height)]


# --- loader -------------------------------------------------------------

def _write_monsters(tmp_path: Path, monsters: list[dict[str, object]]) -> str:
    (tmp_path / "m.json").write_text(json.dumps(monsters))
    return str(tmp_path)


def test_loader_defaults_when_fields_missing(tmp_path: Path) -> None:
    [rat] = load_monsters(_write_monsters(tmp_path, [{"name": "Rat", "challenge_rating": 0.1}]))
    assert rat.speed == 100
    assert rat.abilities == AbilitiesComponent()


def test_loader_reads_every_ability_field(tmp_path: Path) -> None:
    [archer] = load_monsters(_write_monsters(tmp_path, [{
        "name": "Archer",
        "speed": 120,
        "ranged": {"damage": {"min": 2, "max": 5}, "range": 7, "ammo_name": "arrow"},
        "spells": ["magic_missile"],
        "on_hit": [{"effect": "poison", "amount": 2, "duration": 4, "chance": 0.5}],
        "flee_below_hp": 0.25,
        "resistances": {"poison": 1.0},
        "flags": ["pack", "never_sleeps"],
    }]))
    a = archer.abilities
    assert archer.speed == 120
    assert a.ranged == RangedAttack(2, 5, 7, "arrow")
    assert a.spells == ["magic_missile"]
    assert a.on_hit == [OnHitEffect("poison", 2.0, 4, "", 0.5)]
    assert a.flee_below_hp == 0.25
    assert a.resistances == {"poison": 1.0}
    assert a.flags == {"pack", "never_sleeps"}


@pytest.mark.parametrize("bad", [
    {"flags": ["flying"]},
    {"on_hit": [{"effect": "petrify"}]},
    {"on_hit": [{"effect": "drain"}]},
    {"on_hit": [{"effect": "drain", "stat": "luck"}]},
    {"flee_below_hp": 1.5},
    {"ranged": {"damage": {"min": 3, "max": 1}, "range": 5}},
    {"ranged": {"damage": {"min": 1, "max": 2}, "range": 1}},
])
def test_loader_rejects_bad_ability_data(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="Bad"):
        abilities_from_dict(bad, owner="Bad")


def test_abilities_round_trip_through_dict() -> None:
    a = abilities_from_dict({
        "ranged": {"damage": {"min": 1, "max": 3}, "range": 5, "ammo_name": "dart"},
        "on_hit": [{"effect": "drain", "stat": "strength"}],
        "flags": ["invisible"],
        "resistances": {"physical": 0.5},
        "flee_below_hp": 0.3,
        "spells": ["blink"],
    })
    assert abilities_from_dict(abilities_to_dict(a)) == a
    assert abilities_to_dict(AbilitiesComponent()) == {}


def test_enemy_from_template_gets_its_own_copy_of_abilities(minimal_game: Game) -> None:
    template = MonsterTemplate("Wolf", 10, 1, [], 0.25, "animal", speed=150,
                               abilities=abilities_from_dict({"flags": ["pack"]}))
    a = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    b = minimal_game._make_enemy_from_template(template, 4, 3)  # pyright: ignore[reportPrivateUsage]
    assert a.speed == 150 and a.has_flag('pack')
    a.abilities.flags.add('invisible')
    assert not b.has_flag('invisible') and not template.abilities.flags & {'invisible'}


def test_never_sleeps_monsters_spawn_awake(minimal_game: Game) -> None:
    template = MonsterTemplate("Sentinel", 10, 1, [], 0.5, "construct",
                               abilities=abilities_from_dict({"flags": ["never_sleeps"]}))
    with patch('classes.rng.random', return_value=0.0):
        enemy = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    assert enemy.ai_state.state != "asleep"


def test_pack_monster_spawns_with_mates(minimal_game: Game) -> None:
    minimal_game.player.x, minimal_game.player.y = 19, 9  # keep the arrival zone out of the room
    template = MonsterTemplate("Wolf", 10, 1, [], 0.25, "animal",
                               abilities=abilities_from_dict({"flags": ["pack"]}))
    leader = minimal_game._make_enemy_from_template(template, 9, 4)  # pyright: ignore[reportPrivateUsage]
    minimal_game.enemies = [leader]
    minimal_game._spawn_pack_mates(leader, template)  # pyright: ignore[reportPrivateUsage]
    assert 2 <= len(minimal_game.enemies) <= 4
    assert all(e.name == "Wolf" and max(abs(e.x - 9), abs(e.y - 4)) <= 1 for e in minimal_game.enemies)


def test_enemy_abilities_survive_save_and_load() -> None:
    enemy = _monster(3, 3)
    enemy.abilities = abilities_from_dict({"flags": ["regenerates"], "flee_below_hp": 0.4})
    enemy.ai_state.state, enemy.ai_state.flee_turns = "fleeing", 7
    manager = SaveManager()
    [loaded] = manager._deserialize_enemies(manager._serialize_enemies([enemy]))  # pyright: ignore[reportPrivateUsage]
    assert loaded.abilities == enemy.abilities
    assert (loaded.ai_state.state, loaded.ai_state.flee_turns) == ("fleeing", 7)


def test_old_saves_without_abilities_load_with_defaults() -> None:
    manager = SaveManager()
    data = manager._serialize_enemies([_monster(3, 3)])  # pyright: ignore[reportPrivateUsage]
    del data[0]['abilities']
    [loaded] = manager._deserialize_enemies(data)  # pyright: ignore[reportPrivateUsage]
    assert loaded.abilities == AbilitiesComponent()


# --- fleeing ------------------------------------------------------------

def test_hurt_coward_flees_away_from_player(minimal_game: Game) -> None:
    game = minimal_game  # player at (5, 4)
    coward = _monster(6, 4, health=20)
    coward.abilities.flee_below_hp = 0.5
    coward.health = 5
    game.enemies = [coward]
    AISystem().run_action(coward, game)  # type: ignore[arg-type]
    assert coward.ai_state.state == "fleeing"
    assert max(abs(coward.x - 5), abs(coward.y - 4)) == 2
    AISystem().run_action(coward, game)  # type: ignore[arg-type]
    assert max(abs(coward.x - 5), abs(coward.y - 4)) == 3


def test_healthy_coward_still_fights(minimal_game: Game) -> None:
    coward = _monster(6, 4)
    coward.abilities.flee_below_hp = 0.5
    minimal_game.enemies = [coward]
    with patch.object(minimal_game.combat_system, 'combat', return_value=False) as combat:
        AISystem().run_action(coward, minimal_game)  # type: ignore[arg-type]
    assert combat.called and coward.ai_state.state == "alert"


def test_cornered_fleeing_monster_fights(minimal_game: Game) -> None:
    game = minimal_game
    game.player.x, game.player.y = 3, 3
    cornered = _monster(2, 2, health=20)  # room corner
    cornered.ai_state.state = "fleeing"
    cornered.abilities.flee_below_hp = 0.5
    cornered.health = 2
    game.enemies = [cornered]
    with patch.object(game.combat_system, 'combat', return_value=False) as combat:
        AISystem().run_action(cornered, game)  # type: ignore[arg-type]
    assert combat.called and (cornered.x, cornered.y) == (2, 2)


def test_fleeing_monster_turns_back_once_healed(minimal_game: Game) -> None:
    coward = _monster(9, 4, health=20)
    coward.ai_state.state = "fleeing"
    coward.abilities.flee_below_hp = 0.3
    coward.health = 19
    minimal_game.enemies = [coward]
    AISystem().run_action(coward, minimal_game)  # type: ignore[arg-type]
    assert coward.ai_state.state == "alert"


# --- ranged ---------------------------------------------------------------

def test_ranged_monster_shoots_instead_of_closing_in(minimal_game: Game) -> None:
    archer = _monster(9, 4)
    archer.abilities.ranged = RangedAttack(1, 4, 6, "arrow")
    minimal_game.enemies = [archer]
    with patch.object(minimal_game.combat_system, 'ranged_attack', return_value=(True, False)) as shot:
        AISystem().run_action(archer, minimal_game)  # type: ignore[arg-type]
    assert shot.called
    assert (archer.x, archer.y) == (9, 4)
    assert "The goblin fires an arrow." in minimal_game.messages


def test_ranged_monster_out_of_range_moves_in(minimal_game: Game) -> None:
    archer = _monster(11, 4)
    archer.abilities.ranged = RangedAttack(1, 4, 3, "arrow")
    minimal_game.enemies = [archer]
    with patch.object(minimal_game.combat_system, 'ranged_attack') as shot:
        AISystem().run_action(archer, minimal_game)  # type: ignore[arg-type]
    assert not shot.called and archer.x == 10


def test_ranged_monster_will_not_shoot_through_another_monster(minimal_game: Game) -> None:
    archer, blocker = _monster(9, 4), _monster(7, 4, name="orc")
    blocker.ai_state.state = "asleep"
    archer.abilities.ranged = RangedAttack(1, 4, 6, "arrow")
    minimal_game.enemies = [archer, blocker]
    with patch.object(minimal_game.combat_system, 'ranged_attack') as shot:
        AISystem().run_action(archer, minimal_game)  # type: ignore[arg-type]
    assert not shot.called


def test_ranged_monster_will_not_shoot_without_line_of_sight(minimal_game: Game) -> None:
    """A shot may slip between two diagonal wall corners, but sight does not: no line of sight,
    no shot (the monster closes in instead)."""
    archer = _monster(7, 6)
    archer.abilities.ranged = RangedAttack(1, 4, 6, "arrow")
    minimal_game.map[6][6] = '#'
    minimal_game.map[5][7] = '#'
    minimal_game.enemies = [archer]
    assert not minimal_game.has_line_of_sight(7, 6, 5, 4)
    with patch.object(minimal_game.combat_system, 'ranged_attack') as shot:
        AISystem().run_action(archer, minimal_game)  # type: ignore[arg-type]
    assert not shot.called


def test_ranged_monster_shoots_from_beyond_the_players_sight(minimal_game: Game) -> None:
    """The player's sight does not matter: an archer in the dark it can see the player from shoots."""
    archer = _monster(10, 4)
    archer.abilities.ranged = RangedAttack(1, 4, 6, "arrow")
    minimal_game.enemies = [archer]
    minimal_game.visible = [[False] * minimal_game.width for _ in range(minimal_game.height)]
    with patch.object(minimal_game.combat_system, 'ranged_attack', return_value=(True, False)) as shot:
        AISystem().run_action(archer, minimal_game)  # type: ignore[arg-type]
    assert shot.called


def test_ranged_shot_can_kill_the_player(minimal_game: Game) -> None:
    archer = _monster(9, 4)
    archer.abilities.ranged = RangedAttack(1, 4, 6, "arrow")
    minimal_game.enemies = [archer]
    with patch.object(minimal_game.combat_system, 'ranged_attack', return_value=(True, True)), \
         patch.object(minimal_game, 'handle_player_death') as death:
        AISystem().run_action(archer, minimal_game)  # type: ignore[arg-type]
    assert death.called and minimal_game.killed_by == "goblin"


# --- on-hit effects -----------------------------------------------------

def _hit_for(damage: float):  # type: ignore[no-untyped-def]
    def combat(attacker: Entity, defender: Entity, messages: list[str]) -> bool:
        defender.health -= damage
        return False
    return combat


def test_on_hit_poison_applies_when_the_hit_lands(minimal_game: Game) -> None:
    spider = _monster(6, 4, name="spider")
    spider.abilities.on_hit = [OnHitEffect("poison", amount=2, duration=5)]
    minimal_game.enemies = [spider]
    with patch.object(minimal_game.combat_system, 'combat', side_effect=_hit_for(3)):
        AISystem().run_action(spider, minimal_game)  # type: ignore[arg-type]
    status = minimal_game.player.status_comp
    assert status.poisoned and status.poison_damage == 2 and status.poison_turns == 5
    assert "The spider's attack poisons you!" in minimal_game.messages


def test_on_hit_does_nothing_on_a_miss(minimal_game: Game) -> None:
    spider = _monster(6, 4, name="spider")
    spider.abilities.on_hit = [OnHitEffect("poison", amount=2, duration=5)]
    minimal_game.enemies = [spider]
    with patch.object(minimal_game.combat_system, 'combat', return_value=False):
        AISystem().run_action(spider, minimal_game)  # type: ignore[arg-type]
    assert not minimal_game.player.status_comp.poisoned


def test_on_hit_chance_can_fail(minimal_game: Game) -> None:
    spider = _monster(6, 4, name="spider")
    spider.abilities.on_hit = [OnHitEffect("poison", amount=2, duration=5, chance=0.3)]
    minimal_game.enemies = [spider]
    with patch.object(minimal_game.combat_system, 'combat', side_effect=_hit_for(3)), \
         patch('classes.rng.random', return_value=0.5):
        AISystem().run_action(spider, minimal_game)  # type: ignore[arg-type]
    assert not minimal_game.player.status_comp.poisoned


def test_on_hit_drain_lowers_a_stat(minimal_game: Game) -> None:
    wight = _monster(6, 4, name="wight")
    wight.abilities.on_hit = [OnHitEffect("drain", amount=2, stat="strength")]
    minimal_game.enemies = [wight]
    minimal_game.player.strength = 10
    with patch.object(minimal_game.combat_system, 'combat', side_effect=_hit_for(1)):
        AISystem().run_action(wight, minimal_game)  # type: ignore[arg-type]
    assert minimal_game.player.strength == 8


def test_willpower_can_resist_drain(minimal_game: Game) -> None:
    wight = _monster(6, 4, name="wight")
    wight.abilities.on_hit = [OnHitEffect("drain", amount=2, stat="strength")]
    minimal_game.enemies = [wight]
    minimal_game.player.strength = 10
    minimal_game.player.willpower = 20  # 40 % to resist
    with patch.object(minimal_game.combat_system, 'combat', side_effect=_hit_for(1)), \
         patch('classes.rng.random', side_effect=[0.0, 0.39]):
        AISystem().run_action(wight, minimal_game)  # type: ignore[arg-type]
    assert minimal_game.player.strength == 10
    assert "You resist the wight's draining touch." in minimal_game.messages
    with patch.object(minimal_game.combat_system, 'combat', side_effect=_hit_for(1)), \
         patch('classes.rng.random', side_effect=[0.0, 0.41]):
        AISystem().run_action(wight, minimal_game)  # type: ignore[arg-type]
    assert minimal_game.player.strength == 8


def test_on_hit_steal_gold_then_flee(minimal_game: Game) -> None:
    thief = _monster(6, 4, name="cutpurse")
    thief.abilities.on_hit = [OnHitEffect("steal_gold", amount=50)]
    minimal_game.enemies = [thief]
    minimal_game.player.money = 30
    with patch.object(minimal_game.combat_system, 'combat', side_effect=_hit_for(1)), \
         patch('classes.rng.randint', return_value=50):
        AISystem().run_action(thief, minimal_game)  # type: ignore[arg-type]
    assert minimal_game.player.money == 0
    assert thief.gold_reward == 30
    assert thief.ai_state.state == "fleeing" and thief.ai_state.flee_turns == THIEF_FLEE_TURNS


# --- packs --------------------------------------------------------------

def test_alerting_one_pack_member_alerts_the_pack(minimal_game: Game) -> None:
    wolves = [_monster(x, 6, name="Wolf") for x in (8, 9, 10)]
    for w in wolves:
        w.abilities.flags = {'pack'}
        w.ai_state.state = "idle"
    loner = _monster(7, 6, name="Bear")
    loner.ai_state.state = "idle"
    minimal_game.enemies = [*wolves, loner]
    AISystem()._become_alert(wolves[0], minimal_game)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]
    assert all(w.ai_state.state == "alert" for w in wolves)
    assert loner.ai_state.state == "idle"


def test_idle_pack_member_walks_back_to_its_pack(minimal_game: Game) -> None:
    straggler, mate = _monster(3, 2, name="Wolf"), _monster(10, 2, name="Wolf")
    for w in (straggler, mate):
        w.abilities.flags = {'pack'}
        w.ai_state.state = "idle"
    minimal_game.player.x, minimal_game.player.y = 19, 9  # out of sight
    minimal_game.enemies = [straggler, mate]
    AISystem().run_action(straggler, minimal_game)  # type: ignore[arg-type]
    assert (straggler.x, straggler.y) == (4, 2)


# --- statuses, resistances and invisibility -----------------------------

def test_poisoned_monster_takes_damage_and_resistance_reduces_it(minimal_game: Game) -> None:
    weak, tough = _monster(8, 3), _monster(8, 5, name="orc")
    for m in (weak, tough):
        m.apply_poison(4, 3)
    tough.abilities.resistances = {'poison': 0.5}
    minimal_game.enemies = [weak, tough]
    minimal_game.turn_system._tick_monster_statuses(minimal_game)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]
    assert weak.health == 16 and tough.health == 18


def test_monster_killed_by_poison_credits_the_player(minimal_game: Game) -> None:
    victim = _monster(8, 3, health=2)
    victim.xp_reward = 15
    victim.apply_poison(5, 3)
    minimal_game.enemies = [victim]
    xp_before = minimal_game.player.xp
    minimal_game.turn_system._tick_monster_statuses(minimal_game)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]
    assert victim not in minimal_game.enemies
    assert minimal_game.player.xp > xp_before or minimal_game.player.level > 1
    assert "goblin dies." in minimal_game.messages


def test_regenerating_monster_heals(minimal_game: Game) -> None:
    troll = _monster(8, 3, health=100)
    troll.abilities.flags = {'regenerates'}
    troll.health = 50
    minimal_game.enemies = [troll]
    minimal_game.turn_system._tick_monster_statuses(minimal_game)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]
    assert 50 < troll.health < 100


def test_resistance_scales_damage() -> None:
    golem = _monster(0, 0)
    golem.abilities.resistances = {'physical': 0.5, 'poison': 1.0, 'fire': -0.5}
    assert golem.resisted('physical', 10) == 5
    assert golem.resisted('poison', 10) == 0
    assert golem.resisted('fire', 10) == 15
    assert golem.resisted('cold', 10) == 10
    assert golem.resisted('physical', 1) == 1


def test_physical_resistance_applies_to_melee(minimal_game: Game) -> None:
    golem = _monster(6, 4, health=100)
    golem.abilities.resistances = {'physical': 1.0}
    with patch('classes.rng.random', return_value=0.0):
        minimal_game.combat_system.combat(minimal_game.player, golem, minimal_game.messages)
    assert golem.health == 100


def test_invisible_monster_is_only_seen_when_adjacent(minimal_game: Game) -> None:
    _all_visible(minimal_game)
    ghost_far, ghost_near = _monster(9, 4), _monster(6, 4)
    for g in (ghost_far, ghost_near):
        g.abilities.flags = {'invisible'}
    origin = (minimal_game.player.x, minimal_game.player.y)
    assert not enemy_seen(ghost_far, minimal_game.visible, origin)
    assert enemy_seen(ghost_near, minimal_game.visible, origin)
    assert visible_targets([ghost_far, ghost_near], minimal_game.visible, origin) == [ghost_near]
    minimal_game.enemies = [ghost_far]
    assert not minimal_game.any_enemy_seen()

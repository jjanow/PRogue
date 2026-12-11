"""Validation of the monster roster in data/monsters/ (chunk 9)."""
from __future__ import annotations

from classes import rng as run_rng
from unittest.mock import patch

import pytest

from classes.ecs import AbilitiesComponent
from classes.game import UNIQUE_MAX_OUT_OF_DEPTH, Game
from classes.game_config import GameConfig, load_game_config
from classes.item_loader import all_artifacts, all_items
from classes.monster_loader import MonsterTemplate, find_final_boss, load_monsters, spawnable_monsters

MONSTERS = load_monsters()
SPAWNABLE = spawnable_monsters(MONSTERS)
UNIQUES = [m for m in MONSTERS if m.unique and not m.final_boss]
FINAL_DEPTH = load_game_config().final_depth
ITEM_NAMES = {i.name for i in all_items}
ARTIFACT_NAMES = {a.name for a in all_artifacts}


def _level_window(level: int) -> tuple[float, float]:
    """The CR range Game.get_monster_template draws from on ``level``."""
    return max(0.1, (level - 1) * 0.5), level * 0.5 + 0.5


def test_every_monster_loads_with_a_unique_name() -> None:
    names = [m.name for m in MONSTERS]
    assert len(names) == len(set(names))
    assert len(SPAWNABLE) >= 70


def test_challenge_ratings_are_in_range() -> None:
    boss = find_final_boss(MONSTERS)
    assert boss is not None
    deepest = _level_window(FINAL_DEPTH)[1]
    for m in MONSTERS:
        assert 0 < m.challenge_rating <= boss.challenge_rating, m.name
        if not m.unique:
            assert m.challenge_rating <= deepest, m.name


def test_loot_item_names_resolve() -> None:
    for m in MONSTERS:
        for name in m.item_names:
            assert name in ITEM_NAMES, f"{m.name}: unknown loot item {name!r}"
        for name in m.guaranteed_loot:
            assert name in ARTIFACT_NAMES, f"{m.name}: unknown guaranteed artifact {name!r}"


@pytest.mark.parametrize("level", range(1, FINAL_DEPTH + 1))
def test_every_depth_has_at_least_four_monsters(level: int) -> None:
    lo, hi = _level_window(level)
    pool = [m.name for m in SPAWNABLE if lo <= m.challenge_rating <= hi]
    assert len(pool) >= 4, f"level {level} (CR {lo}-{hi}): {pool}"


def test_every_regular_monster_has_a_distinguishing_trait() -> None:
    for m in SPAWNABLE:
        assert m.speed != 100 or m.abilities != AbilitiesComponent(), m.name
        assert m.char != 'E', f"{m.name} has no map letter of its own"


def test_out_of_depth_uniques() -> None:
    assert 3 <= len(UNIQUES) <= 5
    for u in UNIQUES:
        assert u.guaranteed_loot, u.name
        assert u.char != 'E', u.name
        # Some level shows each one as out of depth (above its normal pool, within reach).
        assert any(
            _level_window(level)[1] < u.challenge_rating <= _level_window(level)[1] + UNIQUE_MAX_OUT_OF_DEPTH
            for level in range(1, FINAL_DEPTH)
        ), u.name


def test_unique_spawns_once_and_never_after_it_dies(minimal_game: Game) -> None:
    game = minimal_game
    game.dungeon_level = 1
    game.enemies = []
    game.player.x, game.player.y = 19, 9  # keep the arrival zone out of the room
    grishnak = next(u for u in UNIQUES if u.name.startswith("Grishnak"))
    with patch('classes.game.UNIQUE_SPAWN_CHANCE', 1.0), patch('classes.rng.choice', side_effect=lambda seq: seq[0]):  # pyright: ignore[reportUnknownLambdaType]
        game._maybe_spawn_unique()  # pyright: ignore[reportPrivateUsage]
    [placed] = game.enemies
    assert placed.name == grishnak.name and placed.char == grishnak.char
    assert placed.guaranteed_loot == grishnak.guaranteed_loot
    game._enemy_defeated(game.player, placed)  # pyright: ignore[reportPrivateUsage]
    assert grishnak.name in game.slain_uniques
    assert any(i.name == "Grishnak's Gilded Purse" for i in game.items)
    with patch('classes.game.UNIQUE_SPAWN_CHANCE', 1.0):
        game._maybe_spawn_unique()  # pyright: ignore[reportPrivateUsage]
    assert all(e.name != grishnak.name for e in game.enemies)


def test_regular_monsters_use_their_own_letter(minimal_game: Game) -> None:
    template = MonsterTemplate("Wolf", 20, 5, [], 0.25, "animal", char='w')
    enemy = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    assert enemy.char == 'w'


def test_generated_levels_spawn_from_the_roster() -> None:
    run_rng.seed(7)
    game = Game(30, 100, None)
    game.enter_dungeon()
    names = {m.name for m in MONSTERS}
    assert game.enemies and all(e.name in names for e in game.enemies)


def test_monster_stats_scale_with_challenge_rating_not_depth(minimal_game: Game) -> None:
    """Chunk 21: health 25-45 per CR + 5, strength 2 x (3-6 + 4 x CR), defence stats from 0-3 + 2.5 x CR."""
    minimal_game.game_config = GameConfig()  # no deep scaling
    template = MonsterTemplate("Ogre", 100, 5, [], 4.0, "humanoid")
    first: tuple[float, int, int] | None = None
    for depth in (1, 20):
        minimal_game.dungeon_level = depth
        run_rng.seed(3)
        enemy = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
        assert 25 * 4 + 5 <= enemy.max_health <= 45 * 4 + 5
        assert 2 * (3 + 16) <= enemy.strength <= 2 * (6 + 16)
        assert 3 * 10 <= enemy.dexterity <= 3 * (3 + 10)
        stats = (enemy.max_health, enemy.strength, enemy.dexterity)
        assert first is None or stats == first
        first = stats


def test_deep_monsters_get_more_health_and_damage(minimal_game: Game) -> None:
    """Chunk 21 part 3: past ``deep_scaling.from_cr`` health and damage scale by the power factor."""
    template = MonsterTemplate("Ogre", 100, 5, [], 8.0, "humanoid")
    minimal_game.game_config = GameConfig()
    run_rng.seed(5)
    plain = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    minimal_game.game_config = GameConfig(deep_scaling_from_cr=4.0, deep_scaling_per_cr=0.25)
    run_rng.seed(5)
    deep = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    assert deep.max_health >= int(plain.max_health * 2) - 1
    assert deep.strength >= plain.strength * 2 - 2
    assert deep.dexterity == plain.dexterity


def test_monster_fighting_skill_grows_with_challenge_rating(minimal_game: Game) -> None:
    """Chunk 21 part 3: ``monster_skill_per_cr`` × CR goes to ``base_damage`` (attack score and damage)."""
    minimal_game.game_config = GameConfig(monster_skill_per_cr=3.0)
    weak = minimal_game._make_enemy_from_template(MonsterTemplate("Rat", 5, 1, [], 0.5, "animal"), 3, 3)  # pyright: ignore[reportPrivateUsage]
    strong = minimal_game._make_enemy_from_template(MonsterTemplate("Ogre", 100, 5, [], 4.0, "humanoid"), 3, 3)  # pyright: ignore[reportPrivateUsage]
    assert weak.base_damage == 1.5
    assert strong.base_damage == 12.0
    minimal_game.game_config = GameConfig()
    assert minimal_game._make_enemy_from_template(MonsterTemplate("Ogre", 100, 5, [], 4.0, "humanoid"), 3, 3).base_damage == 0  # pyright: ignore[reportPrivateUsage]


def test_monster_combat_growth_does_not_change_reward_level(minimal_game: Game) -> None:
    template = MonsterTemplate("Ogre", 100, 5, [], 4.0, "humanoid")
    minimal_game.game_config = GameConfig()
    run_rng.seed(7)
    plain = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    minimal_game.game_config = GameConfig(monster_cr_growth=0.55)
    run_rng.seed(7)
    slower = minimal_game._make_enemy_from_template(template, 3, 3)  # pyright: ignore[reportPrivateUsage]
    assert slower.max_health < plain.max_health
    assert slower.strength < plain.strength
    assert slower.dexterity < plain.dexterity
    assert (slower.level, slower.xp_reward) == (plain.level, plain.xp_reward)

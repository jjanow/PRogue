"""Side dungeons' depth ranges, their seal shards, the seal on the main dungeon and the borg's tour."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory

from classes import rng
from classes.borg import Borg
from classes.game import Game
from classes.game_config import OverworldConfig
from classes.item import SEAL_SHARD_MATERIAL, Item
from classes.item_loader import all_consumables
from classes.map_view import ARTIFACT_ICON, item_appearance
from classes.overworld import generate_overworld, load_overworld, side_depth_ranges
from classes.save_manager import SaveManager
from classes.shop import clone_item


def _shards(game: Game) -> list[Item]:
    return [item for item in game.items if item.material_type == SEAL_SHARD_MATERIAL]


class TestDepthRanges(unittest.TestCase):
    def test_ranges_spread_from_the_top_to_above_the_last_level(self) -> None:
        config = OverworldConfig()
        for seed in range(40):
            with self.subTest(seed=seed):
                ranges = side_depth_ranges(seed, 4, config, 20)
                self.assertEqual(ranges, side_depth_ranges(seed, 4, config, 20))
                starts = sorted(first for first, _ in ranges)
                self.assertLessEqual(starts[0], 4)
                self.assertGreaterEqual(starts[-1], 13)
                self.assertEqual(len(set(starts)), 4)
                for first, last in ranges:
                    self.assertTrue(1 <= first <= last <= 19)
                    self.assertLessEqual(last - first + 1, config.side_levels_max)

    def test_tiny_main_dungeon_still_gives_valid_ranges(self) -> None:
        for final in (1, 2, 3):
            for first, last in side_depth_ranges(5, 4, OverworldConfig(), final):
                self.assertTrue(1 <= first <= last <= max(1, final - 1))

    def test_generated_world_assigns_ranges_without_changing_terrain(self) -> None:
        config, template = OverworldConfig(), load_overworld()
        state = rng.getstate()
        plain = generate_overworld(54, config, template)
        ranged = generate_overworld(54, config, template, 20)
        self.assertEqual(rng.getstate(), state)
        self.assertEqual(plain.tiles, ranged.tiles)
        primary = ranged.locations[ranged.primary_dungeon]
        self.assertEqual((primary.first_depth, primary.final_depth), (1, None))
        sides = [site for site in ranged.locations.values()
                 if site.kind == 'dungeon' and site.id != ranged.primary_dungeon]
        self.assertEqual(sorted((s.first_depth, s.final_depth or 0) for s in sides),
                         sorted(side_depth_ranges(54, len(sides), config, 20)))

    def test_new_games_get_ranges_and_world_round_trips(self) -> None:
        game = Game(24, 80, None, seed=91)
        firsts = [site.first_depth for site in game.side_dungeons()]
        self.assertEqual(firsts, sorted(firsts))
        self.assertGreater(firsts[-1], 1)
        self.assertEqual(type(game.world).from_dict(game.world.to_dict()), game.world)


class TestSideDungeons(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(24, 80, None, seed=91)
        self.game.world = replace(self.game.world, encounter_chances={})
        self.site = self.game.side_dungeons()[-1]  # the deepest

    def test_entering_starts_at_the_first_depth_and_its_up_stair_leads_out(self) -> None:
        game, site = self.game, self.site
        game.enter_dungeon(site.id)
        self.assertEqual((game.dungeon_level, game.first_depth), (site.first_depth, site.first_depth))
        self.assertIn(f'You enter {site.name} ({game.site_depths(site)}).', list(game.messages))
        self.assertEqual(game.max_depth, site.first_depth)
        assert game.stairs_up_x is not None and game.stairs_up_y is not None
        game.player.x, game.player.y = game.stairs_up_x, game.stairs_up_y
        game.use_stairs('up')
        self.assertTrue(game.in_overworld)
        self.assertEqual((game.player.x, game.player.y), site.position)

    def test_last_level_holds_a_shard_that_conquers_the_dungeon(self) -> None:
        game, site = self.game, self.site
        assert site.final_depth is not None
        game.enter_dungeon(site.id, depth=site.final_depth)
        [shard] = _shards(game)
        self.assertEqual(item_appearance(shard).glyph, ARTIFACT_ICON)
        self.assertEqual(len(game.seals_left()), len(game.side_dungeons()))
        assert shard.x is not None and shard.y is not None
        game.player.x, game.player.y = shard.x, shard.y
        game.pickup_item()
        self.assertIn(site.id, game.cleared_dungeons)
        self.assertNotIn(shard, game.player.inventory)
        self.assertNotIn(shard, game.items)
        self.assertIn('weakens', game.messages[-1])
        self.assertNotIn(site, game.seals_left())
        self.assertIn('conquered', game.site_label(site))
        # A conquered dungeon's last level has no new shard.
        game.options.regenerate_levels = True
        game.leave_location()
        game.enter_dungeon(site.id, depth=site.final_depth)
        self.assertEqual(_shards(game), [])

    def test_seal_bars_the_main_dungeons_last_stair_until_every_shard_is_claimed(self) -> None:
        game = self.game
        final = game.game_config.final_depth
        game.enter_dungeon(depth=final - 1)
        self.assertTrue(game.descent_sealed())
        game.next_level()
        self.assertEqual(game.dungeon_level, final - 1)
        self.assertIn('seal bars the stair', game.messages[-1])
        self.assertEqual(game.main_quest_lines()[1], f'  Seal shards: 0 of {len(game.side_dungeons())}')
        game.cleared_dungeons = {site.id for site in game.side_dungeons()}
        self.assertFalse(game.descent_sealed())
        game.next_level()
        self.assertEqual(game.dungeon_level, final)

    def test_opening_message_states_the_goal(self) -> None:
        text = self.game.messages[-1]
        self.assertIn('Malgareth the Hollow King', text)
        self.assertIn('Crown of Millhaven', text)
        self.assertIn('seal shard', text)

    def test_conquests_are_saved_and_older_saves_count_every_side_dungeon_conquered(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        saves = SaveManager(folder.name)
        self.game.cleared_dungeons = {self.site.id}
        saves.save_game(self.game, 1)
        loaded = Game.create_minimal(24, 80, None)
        self.assertTrue(saves.load_game(loaded, 1))
        self.assertEqual(loaded.cleared_dungeons, {self.site.id})
        path = saves.slot_path(1)
        data = json.loads(path.read_text())
        data['version'] = '2.23'
        del data['cleared_dungeons']
        path.write_text(json.dumps(data))
        old = Game.create_minimal(24, 80, None)
        self.assertTrue(saves.load_game(old, 1))
        self.assertEqual(old.seals_left(), [])


class TestArrival(unittest.TestCase):
    def test_returning_to_a_level_moves_a_monster_off_the_arrival_stair(self) -> None:
        game = Game(24, 80, None, seed=91)
        game.enter_dungeon()
        game.next_level()
        assert game.stairs_up_x is not None and game.stairs_up_y is not None
        stair = (game.stairs_up_x, game.stairs_up_y)
        game.previous_level()
        game.next_level()  # back on the cached level's up stair
        self.assertEqual((game.player.x, game.player.y), stair)
        game.previous_level()
        cached = game.level_cache[(game.dungeon_id, 2)]
        squatter = cached.enemies[0]
        squatter.x, squatter.y = stair
        game.next_level()
        self.assertIn(squatter, game.enemies)
        self.assertNotEqual((squatter.x, squatter.y), stair)
        self.assertTrue(game.is_valid_move(squatter.x, squatter.y))
        self.assertLessEqual(max(abs(squatter.x - stair[0]), abs(squatter.y - stair[1])), 2)
        others = [(e.x, e.y) for e in game.enemies if e is not squatter]
        self.assertNotIn((squatter.x, squatter.y), others)


class TestBorgTour(unittest.TestCase):
    def setUp(self) -> None:
        self.game = Game(24, 80, None, seed=91)
        self.game.world = replace(self.game.world, encounter_chances={})
        self.borg = Borg(self.game)

    def test_next_dungeon_follows_depth_reached_and_the_seal(self) -> None:
        game, borg = self.game, self.borg
        sides = game.side_dungeons()
        primary = game.world.primary_dungeon
        game.max_depth = 0
        expected = sides[0].id if sides[0].first_depth == 1 else primary
        self.assertEqual(borg.next_dungeon(), expected)
        game.cleared_dungeons = {sides[0].id}
        self.assertEqual(borg.next_dungeon(), primary)
        game.max_depth = sides[1].first_depth - 1
        self.assertEqual(borg.next_dungeon(), sides[1].id)
        self.assertTrue(borg.dungeon_finished(sides[0].id))
        self.assertFalse(borg.dungeon_finished(primary))
        # As deep as the seal allows: the main dungeon is done until the shards are in.
        game.max_depth = game.game_config.final_depth - 1
        self.assertTrue(borg.dungeon_finished(primary))
        self.assertEqual(borg.next_dungeon(), sides[1].id)
        game.cleared_dungeons = {site.id for site in sides}
        self.assertFalse(borg.dungeon_finished(primary))
        self.assertEqual(borg.next_dungeon(), primary)

    def test_two_retreats_keep_the_borg_away_until_it_grows(self) -> None:
        game, borg = self.game, self.borg
        sides = game.side_dungeons()
        game.max_depth = sides[1].first_depth
        target = borg.next_dungeon()
        self.assertNotEqual(target, game.world.primary_dungeon)
        level = game.player.level
        borg._retreats[target] = [level]  # pyright: ignore[reportPrivateUsage]
        self.assertFalse(borg.avoiding(target))
        borg._retreats[target].append(level)  # pyright: ignore[reportPrivateUsage]
        self.assertTrue(borg.avoiding(target))
        self.assertNotEqual(borg.next_dungeon(), target)
        game.player.level = level + 2
        self.assertFalse(borg.avoiding(target))

    def test_borg_trains_in_the_main_dungeon_when_it_avoids_every_other(self) -> None:
        game, borg = self.game, self.borg
        primary = game.world.primary_dungeon
        game.max_depth = game.game_config.final_depth - 1
        level = game.player.level
        for site in game.side_dungeons():
            borg._retreats[site.id] = [level, level]  # pyright: ignore[reportPrivateUsage]
        self.assertTrue(borg.dungeon_finished(primary))
        self.assertEqual(borg.next_dungeon(), primary)
        self.assertFalse(borg.dungeon_finished(primary))

    def test_out_of_food_recalls_to_town_and_detours_to_millhaven(self) -> None:
        game, borg = self.game, self.borg
        game.enter_dungeon()
        game.enemies = []
        game.player.inventory.clear()
        recall = clone_item(next(item for item in all_consumables if item.effect_type == 'recall'))
        game.player.add_item(recall)
        game.identification.identify(recall)
        self.assertFalse(borg.out_of_food())
        self.assertFalse(borg.recall_if_useful())
        game.player.status_comp.hunger = 250  # Hungry
        self.assertTrue(borg.out_of_food())
        self.assertTrue(borg.recall_if_useful())
        self.assertTrue(game.in_town)
        # On the overworld with no food: one trip to Millhaven, kept until the town is reached.
        game.leave_location()
        self.assertTrue(borg._should_visit_millhaven())  # pyright: ignore[reportPrivateUsage]
        self.assertTrue(borg._should_visit_millhaven())  # pyright: ignore[reportPrivateUsage]
        game.return_to_town()
        self.assertIsNone(borg.step())
        game.leave_location()
        game.last_dungeon_visit = (game.world.primary_dungeon, 3)
        self.assertFalse(borg._should_visit_millhaven())  # pyright: ignore[reportPrivateUsage]

    def test_borg_leaves_a_conquered_dungeon_for_the_next(self) -> None:
        game, borg = self.game, self.borg
        site = game.side_dungeons()[0]
        game.enter_dungeon(site.id)
        game.cleared_dungeons = {site.id}
        game.enemies = []
        game.items = []
        game.explored = [[True] * game.width for _ in range(game.height)]
        for _ in range(300):
            if game.in_overworld:
                break
            self.assertIsNone(borg.play_turn())
        self.assertTrue(game.in_overworld)
        self.assertNotEqual(borg.next_dungeon(), site.id)


if __name__ == '__main__':
    unittest.main()


def test_borg_opens_a_locked_door_between_it_and_the_up_stair(minimal_game: Game) -> None:
    game = minimal_game
    for y in range(2, 7):
        game.map[y][7] = '#'
    game.map[4][7] = '+'
    game.locked_doors = {(7, 4)}
    game.map[3][3] = '<'
    game.player.x, game.player.y = 10, 4
    game.enemies = []
    game.items = []
    game.explored = [[True] * game.width for _ in range(game.height)]
    game.invalidate_flow_field()
    borg = Borg(game)
    for _ in range(200):
        if (game.player.x, game.player.y) == (3, 3) or game.in_overworld:
            break
        assert borg.climb_out() is None
    assert (7, 4) not in game.locked_doors
    assert (game.player.x, game.player.y) == (3, 3) or game.in_overworld

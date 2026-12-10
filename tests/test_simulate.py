"""The simulation harness (tools/simulate.py): it runs short seeded games and every probe without errors."""
from __future__ import annotations

import unittest

from classes import morgue
from tools import simulate


class TestSetup(unittest.TestCase):
    def test_make_stats_spends_point_buy_and_class_bonuses(self) -> None:
        stats = simulate.make_stats('Warrior')
        # 10 base + 8 point buy + 1 Warrior bonus.
        self.assertEqual(stats['strength'], 19)
        self.assertEqual(stats['charisma'], 10)

    def test_make_game_builds_the_class(self) -> None:
        game = simulate.make_game('Mage', seed=3)
        self.assertEqual(game.player.player_class, 'Mage')
        self.assertIn('magic_missile', game.player.known_spells)
        self.assertEqual(game.player.health, game.player.max_health)

    def test_unknown_class_raises(self) -> None:
        with self.assertRaises(ValueError):
            simulate.make_stats('Bard')


class TestBot(unittest.TestCase):
    def test_short_seeded_run_finishes(self) -> None:
        result = simulate.play_run('Warrior', seed=5, max_turns=400)
        self.assertIn(result.end, {'died', 'turn cap', 'stuck', 'final level explored', 'boss slain'})
        self.assertGreaterEqual(result.depth, 1)
        self.assertGreater(result.turns, 0)

    def test_same_seed_same_run(self) -> None:
        a = simulate.play_run('Rogue', seed=9, max_turns=300)
        b = simulate.play_run('Rogue', seed=9, max_turns=300)
        self.assertEqual((a.depth, a.turns, a.kills, a.end), (b.depth, b.turns, b.kills, b.end))

    def test_run_records_go_to_a_temporary_folder(self) -> None:
        before = (morgue.MORGUE_DIR, morgue.SCORES_PATH)
        simulate.play_run('Cleric', seed=2, max_turns=100)
        self.assertEqual((morgue.MORGUE_DIR, morgue.SCORES_PATH), before)


class TestProbes(unittest.TestCase):
    def test_static_probes_report(self) -> None:
        self.assertIn('Altar', simulate.probe_altar(20, 1))
        self.assertIn('rank', simulate.probe_skills())
        self.assertIn('General Store', simulate.probe_shops(['Warrior'], 1, 2, 1))

    def test_level_and_spell_probes_report(self) -> None:
        self.assertIn('depth', simulate.probe_levels([1, 10], 1, 1))
        report = simulate.probe_spells([1], 2, 1)
        self.assertIn('Fireball', report)

    def test_duel(self) -> None:
        report = simulate.probe_duel(['Warrior'], [1], 2, 1, simulate.default_level_for_depth)
        self.assertIn('Warrior', report)

    def test_cli_runs_a_probe(self) -> None:
        self.assertEqual(simulate.main(['skills']), 0)


if __name__ == '__main__':
    unittest.main()

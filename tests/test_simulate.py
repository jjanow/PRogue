"""The simulation harness (tools/simulate.py): it runs short seeded games and every probe without errors."""
from __future__ import annotations

import unittest

from classes import morgue
from tools import simulate


class TestSetup(unittest.TestCase):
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
        self.assertIn('1000', simulate.probe_skills())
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


class TestSlices(unittest.TestCase):
    def test_slice_character_matches_its_depth(self) -> None:
        game = simulate.make_game('Warrior', 7)
        simulate._slice_gear(game, 7)  # pyright: ignore[reportPrivateUsage]
        worn = [s['item'] for s in game.player.equipment.values() if s['item'] is not None]
        self.assertGreaterEqual(len(worn), 12)
        self.assertTrue(all(w.enchantment == simulate.slice_enchantment(7) and not w.cursed for w in worn))
        self.assertEqual(game.player.skills.values['Swords'], simulate.slice_skill_value(200, 7))
        self.assertEqual(simulate.slice_level_for_depth(1), 1)
        self.assertEqual(simulate.slice_level_for_depth(9), 9)

    def test_pace_plays_recorded_floors_back(self) -> None:
        log = simulate.record_practice('Warrior', 1, 3, max_turns=400)
        self.assertTrue(any(isinstance(arg, simulate.Creature) for call in log.calls for arg in call))
        blows = tuple(('Swords', 'weapon_hit', 200.0, simulate.Creature(0, True), True) for _ in range(40))
        floors = [simulate.PracticeLog('Warrior', depth, False, blows) for depth in (1, 2, 5, 10, 15)]
        values = simulate.replay_run('Warrior', floors, spend=False)
        self.assertGreater(values[1]['Swords'], 200)
        self.assertGreater(values[2]['Swords'], values[1]['Swords'])  # each floor has its own creatures
        self.assertGreater(simulate.replay_run('Warrior', floors)[2]['Swords'], values[2]['Swords'])
        self.assertIn('Swords', simulate.pace_report(['Warrior'], floors))

    def test_slice_is_reproducible(self) -> None:
        a = simulate.play_slice('Rogue', 3, 2, max_turns=600)
        b = simulate.play_slice('Rogue', 3, 2, max_turns=600)
        self.assertEqual(a, b)
        self.assertEqual(a.depth, 3)

    def test_compare_counts_flips_by_seed(self) -> None:
        def res(seed: int, died: bool) -> simulate.SliceResult:
            return simulate.SliceResult('Mage', 5, seed, died, 'Lich' if died else '', 5 if died else 0, 10, '')
        baseline = {f"Mage:5:{s}": {'died': False} for s in range(4)}
        results = [res(0, True), res(1, True), res(2, True), res(3, False)]
        report, flagged = simulate.compare_to_baseline(results, baseline, ['Mage'], [5], total_z=1.5)  # type: ignore[arg-type]
        self.assertTrue(flagged)
        self.assertIn('+3/-0', report)
        self.assertIn('z +1.7 !', report)
        _, flagged = simulate.compare_to_baseline(results[3:], baseline, ['Mage'], [5])  # type: ignore[arg-type]
        self.assertFalse(flagged)

    def test_sign_z(self) -> None:
        self.assertEqual(simulate._sign_z(0, 0), 0.0)  # pyright: ignore[reportPrivateUsage]
        self.assertAlmostEqual(simulate._sign_z(9, 0), 3.0)  # pyright: ignore[reportPrivateUsage]
        self.assertAlmostEqual(simulate._sign_z(5, 5), 0.0)  # pyright: ignore[reportPrivateUsage]

    def test_baseline_round_trip(self) -> None:
        import json
        import tempfile
        r = simulate.SliceResult('Cleric', 1, 4, False, '', 0, 12, 'reached')
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/b.json"
            simulate.save_baseline([r], path)
            with open(path, encoding='utf-8') as f:
                self.assertEqual(json.load(f), {'Cleric:1:4': {'died': False, 'killed_by': '', 'turns': 12}})

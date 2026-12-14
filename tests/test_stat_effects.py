"""Tests for classes/stat_effects.py: Perception, Intelligence and Willpower rules."""
from __future__ import annotations

import random
import unittest

from classes.item_loader import all_consumables
from classes.stat_effects import (
    constitution_regen_cut,
    corridor_sight_radius,
    doorway_sight,
    drain_resist_chance,
    effect_hint,
    hint_chance,
    notices_sleep,
    resists_drain,
    senses_kind,
    sleep_notice_range,
)


class FailingRandom(random.Random):
    """A Random whose ``random()`` must not be called."""
    def random(self) -> float:
        raise AssertionError("no roll expected")


class TestPerception(unittest.TestCase):
    def test_corridor_sight_is_3_at_10_and_scales_gently(self) -> None:
        self.assertEqual(corridor_sight_radius(10), 3)
        self.assertEqual(corridor_sight_radius(13), 3)
        self.assertEqual(corridor_sight_radius(14), 4)
        self.assertEqual(corridor_sight_radius(18), 5)
        self.assertEqual(corridor_sight_radius(40), 5)
        self.assertEqual(corridor_sight_radius(6), 2)
        self.assertEqual(corridor_sight_radius(-10), 2)

    def test_doorway_sight_is_one_less(self) -> None:
        self.assertEqual(doorway_sight(10), 2)
        self.assertEqual(doorway_sight(18), 4)

    def test_sleep_notice_range(self) -> None:
        self.assertEqual(sleep_notice_range(10), 6)
        self.assertEqual(sleep_notice_range(14), 8)
        self.assertEqual(sleep_notice_range(7), 4)
        self.assertEqual(sleep_notice_range(-20), 2)
        self.assertTrue(notices_sleep(10, 6))
        self.assertFalse(notices_sleep(10, 7))
        self.assertTrue(notices_sleep(12, 7))


class TestWillpower(unittest.TestCase):
    def test_drain_resist_chance(self) -> None:
        self.assertEqual(drain_resist_chance(10), 0.0)
        self.assertEqual(drain_resist_chance(5), 0.0)
        self.assertAlmostEqual(drain_resist_chance(15), 0.2)
        self.assertEqual(drain_resist_chance(40), 0.6)

    def test_no_roll_at_willpower_10(self) -> None:
        self.assertFalse(resists_drain(10, FailingRandom()))

    def test_roll_against_the_chance(self) -> None:
        class Fixed(random.Random):
            def __init__(self, value: float) -> None:
                super().__init__()
                self.value = value

            def random(self) -> float:
                return self.value
        self.assertTrue(resists_drain(15, Fixed(0.19)))
        self.assertFalse(resists_drain(15, Fixed(0.21)))


class TestIntelligence(unittest.TestCase):
    def test_hint_chance(self) -> None:
        self.assertEqual(hint_chance(10), 0.0)
        self.assertAlmostEqual(hint_chance(15), 0.4)
        self.assertEqual(hint_chance(30), 0.9)

    def test_no_hint_at_int_10(self) -> None:
        self.assertFalse(any(senses_kind(10, seed, 'Potion of Healing') for seed in range(200)))

    def test_hint_roll_is_fixed_per_seed_and_kind(self) -> None:
        results = [senses_kind(16, seed, 'Potion of Healing') for seed in range(400)]
        self.assertEqual(results, [senses_kind(16, seed, 'Potion of Healing') for seed in range(400)])
        rate = sum(results) / len(results)
        self.assertAlmostEqual(rate, hint_chance(16), delta=0.08)
        # A sensed kind stays sensed at a higher Intelligence.
        for seed, sensed in enumerate(results):
            if sensed:
                self.assertTrue(senses_kind(20, seed, 'Potion of Healing'))

    def test_every_unidentified_potion_and_scroll_effect_has_a_hint(self) -> None:
        from classes.identification import kind_of

        for item in all_consumables:
            if item.material_type in ('potion', 'scroll') and kind_of(item) is not None:
                self.assertIsNotNone(effect_hint(item.effect_type), item.name)
        self.assertIsNone(effect_hint(None))
        self.assertIsNone(effect_hint('learn_spell'))


class TestConstitutionRegen(unittest.TestCase):
    def test_cut_per_four_points_capped(self) -> None:
        for con, cut in ((3, 0), (10, 0), (13, 0), (14, 1), (18, 2), (22, 3), (40, 3)):
            self.assertEqual(constitution_regen_cut(con), cut, con)

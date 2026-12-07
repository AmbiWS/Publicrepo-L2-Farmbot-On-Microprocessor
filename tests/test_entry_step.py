"""One bounded optional entry step; confirmed selection is required."""
import random
import unittest
from routine.entry_step import EntryStep


class EntryStepTests(unittest.TestCase):
    def test_one_decision_per_selection_and_disabled_means_no_step(self):
        step = EntryStep(random.Random(7))
        self.assertIsNone(step.plan())
        step.arm()
        self.assertIsNone(step.plan(enabled=False))
        self.assertIsNone(step.plan())
        step.arm()
        step.plan()
        self.assertIsNone(step.plan())
        step.arm()
        step.reset()
        self.assertIsNone(step.plan())

    def test_seeded_distribution_directions_and_duration(self):
        step = EntryStep(random.Random(13))
        plans = []
        for _ in range(10000):
            step.arm()
            plan = step.plan()
            if plan is not None:
                key, duration, probability = plan
                self.assertIn(key, ("A", "D"))
                self.assertTrue(.2 <= duration <= .3)
                self.assertTrue(.25 <= probability <= .33)
                plans.append(plan)
        self.assertTrue(.25 <= len(plans)/10000 <= .33)
        self.assertEqual({plan[0] for plan in plans}, {"A", "D"})

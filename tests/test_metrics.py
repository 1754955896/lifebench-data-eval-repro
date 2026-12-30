"""Tests for the edge cases that affect the paper results."""
import unittest
from collections import Counter

import numpy as np

from evaluation.ablation import consistency, template_rate
from evaluation.geolocation import features, jsd
from evaluation.interest import VARIANTS, drift, run as interest_results
from evaluation.longitudinal import activity_stats, judge_scores
from evaluation.statistics import general


class MetricTests(unittest.TestCase):
    def test_daily_averages_use_simulated_person_days(self):
        stats = general()
        self.assertEqual(stats["days"], 10 * 365)
        self.assertAlmostEqual(stats["events_per_day"], 57486 / 3650)
        self.assertAlmostEqual(stats["phone_per_day"], 47409 / 3650)

    def test_consistency_weights_rates_equally_and_excludes_suspected(self):
        counts = dict(event_correct=1, event_wrong=1, event_suspected=18,
                      person_correct=9, person_wrong=1)
        result = consistency(counts)
        self.assertEqual(result["event_consistency_rate"], .5)
        self.assertEqual(result["person_consistency_rate"], .9)
        self.assertAlmostEqual(result["consistency_percent"], 70)

    def test_consistency_requires_definitive_judgments(self):
        with self.assertRaises(ValueError):
            consistency(dict(event_correct=0, event_wrong=0, event_suspected=5,
                             person_correct=1, person_wrong=1))

    def test_empty_interest_days_and_gaps(self):
        days = {1: Counter("A"), 2: Counter(), 3: Counter(), 5: Counter("A"), 6: Counter("AB")}
        self.assertEqual(drift(days), [1, .5])
        self.assertEqual(drift(days, nonempty=True), [.5])

    def test_top5_breaks_ties_by_name(self):
        self.assertEqual(drift({1: Counter("FEDCBA"), 2: Counter("ABCDE")}), [0])

    def test_paper_interest_drift(self):
        data = interest_results()
        for name, expected in {
            "LifeBench": (.587, .034, .587, .034),
            "Mem-PAL": (.777, .030, .731, .029),
            "DynamicMem": (.585, .098, .582, .091),
            "RHELM": (.553, .048, .553, .048),
            "OmniBehavior": (.622, .046, .622, .046),
        }.items():
            stats = data[name]["summary"]
            actual = tuple(round(stats[k][v], 3) for k in ("top5", "top5_nonempty")
                           for v in ("mean", "sd"))
            self.assertEqual(actual, expected, name)
        for name, expected in zip(VARIANTS, (.602, .578, .535, .484)):
            stats = data[name]["summary"]
            self.assertEqual(round(stats["top5"]["mean"], 3), expected, name)
            self.assertEqual(stats["pairs"]["mean"], 89)

    def test_preceding_calendar_days(self):
        # Repeating a same-day action earns novelty, as does the first repeat after a 31-day gap.
        acts = [(d, "work", "meeting", 0) for d in (1, 1, 31, 62)]
        counts = [int(d in (1, 31, 62)) for d in range(1, 63)]
        stats = activity_stats(acts, counts, np.array([[1., 0.]]), None)
        self.assertEqual(stats["novelty"], 1)
        self.assertEqual(stats["effective_types"], 1)

    def test_templates_include_same_day(self):
        events = [{"day": day, "text": "a b c"} for day in (1, 1, 31, 62)]
        self.assertEqual(template_rate(events), 100)

    def test_pair_agreement_and_ties(self):
        direct = {p: [True, 9, 8, 7] for p in range(5)}
        pairs = [{"sources": ["A", "B"], "winners": [["A", "B"], ["A", "A"], ["tie", "tie"]]}]
        result = judge_scores({"direct": {"A": direct, "B": direct}, "pairwise": pairs})
        self.assertEqual(result["A"]["overall"], 8)
        self.assertNotIn("realism", result["A"]["pairwise"])
        self.assertEqual(result["A"]["pair_mean"], 7.75)
        self.assertEqual(result["B"]["pair_mean"], 3.25)

    def test_mobility_gaps_and_midnight(self):
        grid = np.full((3, 48), -1)
        grid[0, -3:] = [0, -1, 1]
        grid[1, :3] = [1, 1, 0]
        result = features(grid, np.array([[116., 40.], [116.1, 40.]]))
        self.assertEqual(len(result["jump_km"]), 1)
        self.assertEqual(result["daily_km"][0], 0)
        self.assertEqual(result["dwell_minutes"].tolist(), [30, 30, 60, 30])
        self.assertEqual(result["daily_places"].tolist(), [2, 2])
        self.assertEqual(jsd(grid, grid, [-1, 0, 1]), 0)


if __name__ == "__main__":
    unittest.main()

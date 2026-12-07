"""Pure Python tests for the scale-based index introduced in stage 8."""
import unittest

from assessment.competency_index import competency_indices
from assessment.decision_methods import DecisionError, vikor


class CompetencyIndexTests(unittest.TestCase):
    def test_reference_values_and_cost_direction(self):
        values = competency_indices(
            [[82, 75, 30], [74, 90, 35], [88, 70, 28]],
            [0.5, 0.3, 0.2], ["benefit", "benefit", "cost"],
            [(0, 100), (0, 100), (0, 60)],
        )
        for actual, expected in zip(values, [73.5, 72.33333333333333, 75.66666666666667]):
            self.assertAlmostEqual(actual, expected, places=8)

    def test_scale_anchoring_ignores_other_students_scores(self):
        fixed = [82, 75]
        args = ([0.75, 0.25], ["benefit", "cost"], [(0, 100), (0, 100)])
        first = competency_indices([fixed, [5, 99]], *args)[0]
        second = competency_indices([fixed, [95, 1]], *args)[0]
        self.assertEqual(first, second)

    def test_benefit_cost_and_extremes(self):
        indices = competency_indices([[10, 20], [20, 10]], [1, 1],
                                     ["benefit", "cost"], [(10, 20), (10, 20)])
        self.assertEqual(indices, [0.0, 100.0])

    def test_weights_are_normalized(self):
        scores = [[50, 50], [75, 25]]
        self.assertEqual(competency_indices(scores, [1, 3], ["benefit", "benefit"], [(0, 100)] * 2),
                         competency_indices(scores, [0.25, 0.75], ["benefit", "benefit"], [(0, 100)] * 2))

    def test_vikor_excludes_boundary_from_compromise_set(self):
        # Four alternatives: DQ=1/3, and the third alternative sits at Q=1/3.
        # It must not enter the compromise set when advantage fails for A2.
        rows = [[1, 1], [5 / 6, 5 / 6], [2 / 3, 2 / 3], [0, 0]]
        result = vikor(rows, [0.5, 0.5], ["benefit", "benefit"])
        self.assertFalse(result.acceptable_advantage)
        self.assertEqual(result.compromise_indices, [0, 1])

    def test_invalid_scales_or_values_fail_loudly(self):
        cases = [
            ([[20, 30], [40, 50]], [(0, 0), (0, 100)]),
            ([[20, 30], [40, 50]], [(0, 100)]),
            ([[120, 30], [40, 50]], [(0, 100), (0, 100)]),
            ([[20, 30], [40, 50]], [(float('nan'), 100), (0, 100)]),
        ]
        for values, scales in cases:
            with self.subTest(values=values, scales=scales):
                with self.assertRaises(DecisionError):
                    competency_indices(values, [0.5, 0.5], ["benefit", "benefit"], scales)


if __name__ == '__main__':
    unittest.main()

"""Pure-Python checks that can run without Django installed.

Run: python -m unittest -v stage3_logic_tests
"""
import unittest
from dataclasses import dataclass
from assessment.recommendations import make_recommendations


@dataclass
class Criterion:
    name: str
    unit: str = "бали"
    minimum: float = 0
    maximum: float = 100
    target: float | None = None
    direction: str = "benefit"


class RecommendationTests(unittest.TestCase):
    def test_benefit_gap(self):
        result = make_recommendations([Criterion(name="Теоретичні знання", target=80)], [74], [.5])
        self.assertEqual(result["summary"]["status"], "needs_improvement")
        self.assertEqual(result["items"][0]["gap"], 6)
        self.assertIn("Повторити теми", result["items"][0]["description"])

    def test_cost_gap(self):
        criterion = Criterion(name="Час виконання", unit="хв", maximum=60, target=30, direction="cost")
        result = make_recommendations([criterion], [35], [.2])
        self.assertEqual(result["items"][0]["gap"], 5)
        self.assertIn("зменшити", result["items"][0]["description"])

    def test_target_not_configured(self):
        result = make_recommendations([Criterion(name="Теоретичні знання")], [100], [1])
        self.assertEqual(result["summary"]["status"], "no_targets")
        self.assertEqual(result["items"], [])

    def test_incomplete_targets(self):
        criteria = [Criterion(name="Теорія", target=80), Criterion(name="Практика")]
        result = make_recommendations(criteria, [90, 0], [.6, .4])
        self.assertEqual(result["summary"]["status"], "partial_targets")

    def test_priorities_are_sorted(self):
        criteria = [Criterion(name="Теорія", target=80), Criterion(name="Практика", target=80)]
        result = make_recommendations(criteria, [75, 20], [.7, .3])
        self.assertEqual(result["items"][0]["criterion"], "Практика")

    def test_cost_on_target(self):
        result = make_recommendations(
            [Criterion(name="Час", unit="хв", target=30, maximum=60, direction="cost")],
            [30], [.2],
        )
        self.assertEqual(result["summary"]["status"], "achieved")

    def test_bad_lengths(self):
        with self.assertRaises(ValueError):
            make_recommendations([Criterion(name="Теорія", target=80)], [70, 80], [1])


if __name__ == "__main__":
    unittest.main()

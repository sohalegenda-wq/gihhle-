import unittest

from batch_test import run_batch
from simulator import Team


def make_team(name):
    positions = ["GK", "LB", "CB", "CB", "RB", "CDM", "CM", "CAM", "LW", "ST", "RW"]
    players = [{"name": f"{name} {i}", "position": pos} for i, pos in enumerate(positions)]
    return Team(name=name, formation="4-3-3", players=players)


class BatchTests(unittest.TestCase):
    def test_batch_counts_all_matches(self):
        report = run_batch(make_team("Home"), make_team("Away"), matches=12, seed=50)
        self.assertEqual(report["matches"], 12)
        self.assertEqual(
            sum(report["results"].get(key, 0) for key in ("wins", "draws", "losses")),
            12,
        )
        self.assertEqual(report["validation"], "passed")

    def test_batch_is_repeatable(self):
        first = run_batch(make_team("Home"), make_team("Away"), matches=8, seed=91)
        second = run_batch(make_team("Home"), make_team("Away"), matches=8, seed=91)
        self.assertEqual(first, second)

    def test_zero_matches_is_rejected(self):
        with self.assertRaises(ValueError):
            run_batch(make_team("Home"), make_team("Away"), matches=0)


if __name__ == "__main__":
    unittest.main()

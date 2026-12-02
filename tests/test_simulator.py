import unittest

from simulator import Team, simulate


def make_team(name: str, tactic: str = "") -> Team:
    positions = ["GK", "LB", "CB", "CB", "RB", "CDM", "CM", "CAM", "LW", "ST", "RW"]
    players = [{"name": f"{name} {i}", "position": pos} for i, pos in enumerate(positions)]
    return Team(name=name, formation="4-3-3", players=players, tactic=tactic)


class MatchEngineTests(unittest.TestCase):
    def test_seed_makes_match_repeatable(self):
        home = make_team("Home", "владение, короткий розыгрыш, прессинг")
        away = make_team("Away", "низкий блок, контратаки")
        self.assertEqual(simulate(home, away, seed=42), simulate(home, away, seed=42))

    def test_possession_adds_up_to_100(self):
        result = simulate(make_team("Home"), make_team("Away"), seed=7)
        total = sum(item["possession"] for item in result["stats"].values())
        self.assertEqual(total, 100)

    def test_goal_count_matches_goal_events(self):
        result = simulate(make_team("Home"), make_team("Away"), seed=19)
        for club, count in result["score"].items():
            event_count = sum(
                event["type"] == "ГОЛ" and event["team"] == club
                for event in result["events"]
            )
            self.assertEqual(count, event_count)

    def test_substitution_is_recorded(self):
        home = make_team("Home")
        home.substitutes = [{"name": "Home sub", "position": "CM"}]
        home.planned_substitutions = [{
            "minute": 60, "player_out": "Home 6", "player_in": "Home sub"
        }]
        result = simulate(home, make_team("Away"), seed=2)
        changes = [event for event in result["events"] if event["type"] == "Замена"]
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["player_in"], "Home sub")

    def test_invalid_substitution_does_not_crash_match(self):
        home = make_team("Home")
        home.planned_substitutions = [{
            "minute": 60, "player_out": "Nobody", "player_in": "No sub"
        }]
        result = simulate(home, make_team("Away"), seed=3)
        self.assertIn("score", result)


if __name__ == "__main__":
    unittest.main()

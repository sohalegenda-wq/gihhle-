import json
import tempfile
import unittest
from pathlib import Path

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

    def test_player_statistics_track_goals_assists_tackles_and_saves(self):
        result = simulate(make_team("Home"), make_team("Away"), seed=19)
        for club, players in result["player_stats"].items():
            self.assertEqual(len(players), 11)
            for values in players.values():
                self.assertTrue(all(values[key] >= 0 for key in ("goals", "assists", "tackles", "saves")))
            self.assertEqual(
                sum(values["goals"] for values in players.values()),
                result["score"][club],
            )
        self.assertEqual(
            sum(values["saves"] for values in result["player_stats"]["Away"].values()),
            sum(event["type"] == "Сэйв" and event["team"] == "Away" for event in result["events"]),
        )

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

    def test_same_team_name_is_rejected(self):
        home = make_team("Same")
        away = make_team("Same")
        with self.assertRaises(ValueError):
            simulate(home, away, seed=1)

    def test_team_file_requires_exactly_eleven_players(self):
        positions = ["GK", "LB", "CB", "CB", "RB", "CDM", "CM", "CAM", "LW", "ST", "RW", "CF"]
        players = [{"name": f"Player {i}", "position": pos} for i, pos in enumerate(positions)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "team.json"
            path.write_text(json.dumps({"name": "Test", "players": players}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ровно 11"):
                Team.load(path)

    def test_team_file_rejects_unknown_substitution_player(self):
        positions = ["GK", "LB", "CB", "CB", "RB", "CDM", "CM", "CAM", "LW", "ST", "RW"]
        players = [{"name": f"Player {i}", "position": pos} for i, pos in enumerate(positions)]
        data = {
            "name": "Test",
            "players": players,
            "substitutes": [{"name": "Bench", "position": "CM"}],
            "substitutions": [
                {"minute": 60, "player_out": "Missing", "player_in": "Bench"}
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "team.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "основном составе"):
                Team.load(path)


if __name__ == "__main__":
    unittest.main()

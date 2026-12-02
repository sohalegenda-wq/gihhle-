#!/usr/bin/env python3
"""VFL prototype match simulator. No player ratings or external dependencies."""
from __future__ import annotations

import argparse
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ATTACK_WORDS = {
    "pressing": ("прессинг", "контрпресс", "давлен", "press"),
    "possession": ("владен", "коротк", "розыгрыш", "контроль", "possession"),
    "direct": ("вертикал", "длинн", "диагонал", "контратак", "direct"),
    "width": ("фланг", "ширин", "крайн", "перекры"),
    "high_line": ("высокая линия", "офсайд", "высокий блок"),
    "low_block": ("низкий блок", "глубокая оборона", "компактн"),
    "counterpress": ("контрпресс", "пять секунд", "5 секунд", "counterpress"),
    "adapt": ("адаптир", "подстраив", "слабый фланг", "анализ соперника"),
}

@dataclass
class Team:
    name: str
    formation: str
    players: list[dict[str, str]]
    tactic: str

    @classmethod
    def load(cls, path: str) -> "Team":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        players = raw.get("players", [])
        if len(players) < 11:
            raise ValueError(f"{raw.get('name', 'Команда')}: нужно минимум 11 игроков, сейчас {len(players)}")
        return cls(raw["name"], raw.get("formation", "4-4-2"), players, raw.get("tactic", ""))

    def find_players(self, positions: tuple[str, ...]) -> list[dict[str, str]]:
        return [p for p in self.players if p.get("position", "").upper() in positions]

    def tactical_profile(self) -> dict[str, int]:
        text = self.tactic.lower()
        return {key: sum(1 for phrase in phrases if phrase in text)
                for key, phrases in ATTACK_WORDS.items()}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def team_strength(team: Team) -> dict[str, float]:
    profile = team.tactical_profile()
    players = team.players
    defenders = sum(p.get("position", "").upper() in {"GK", "CB", "LB", "RB", "LWB", "RWB"} for p in players)
    midfielders = sum(p.get("position", "").upper() in {"CM", "CDM", "CAM", "LM", "RM", "LW", "RW"} for p in players)
    forwards = sum(p.get("position", "").upper() in {"ST", "CF", "LW", "RW"} for p in players)
    attack = 1.0 + min(profile["direct"], 3) * .035 + min(profile["width"], 3) * .025
    control = 1.0 + min(profile["possession"], 4) * .035 + min(midfielders, 5) * .012
    press = 1.0 + min(profile["pressing"] + profile["counterpress"], 4) * .025
    defense = 1.0 + min(profile["low_block"], 3) * .035 + min(defenders, 5) * .012
    if profile["high_line"]:
        defense += .025
        attack += .015
    return {
        "attack": clamp(attack + min(forwards, 5) * .012, .85, 1.35),
        "control": clamp(control, .85, 1.3),
        "press": clamp(press, .85, 1.25),
        "defense": clamp(defense, .85, 1.3),
    }


def choose_player(team: Team, positions: tuple[str, ...], fallback: tuple[str, ...] = ()) -> str:
    pool = team.find_players(positions) or team.find_players(fallback) or team.players
    return random.choice(pool)["name"]


def simulate(home: Team, away: Team, seed: int | None = None) -> dict[str, Any]:
    if seed is not None:
        random.seed(seed)
    hs, aws = team_strength(home), team_strength(away)
    goals = {home.name: 0, away.name: 0}
    stats = {home.name: {"shots": 0, "on_target": 0, "corners": 0, "possession": 0},
             away.name: {"shots": 0, "on_target": 0, "corners": 0, "possession": 0}}
    events: list[dict[str, Any]] = []
    home_control = hs["control"] * hs["press"] / max(.1, aws["control"] * aws["press"])
    home_share = clamp(.5 + (home_control - 1) * .16, .35, .65)

    for minute in range(3, 91, 3):
        attacking = home if random.random() < home_share else away
        defending = away if attacking is home else home
        atk = hs if attacking is home else aws
        dfn = aws if defending is away else hs
        stats[attacking.name]["possession"] += 3
        if random.random() > clamp(.105 * atk["attack"] * atk["control"] / dfn["defense"], .045, .19):
            continue
        stats[attacking.name]["shots"] += 1
        shooter = choose_player(attacking, ("ST", "CF", "LW", "RW", "CAM"), ("CM", "LM", "RM"))
        on_target = random.random() < clamp(.34 * atk["attack"] / dfn["defense"], .20, .58)
        if not on_target:
            events.append({"minute": minute, "type": "Удар мимо", "team": attacking.name, "player": shooter})
            continue
        stats[attacking.name]["on_target"] += 1
        keeper = choose_player(defending, ("GK",))
        goal_chance = clamp(.25 * atk["attack"] / dfn["defense"], .08, .42)
        if random.random() < goal_chance:
            goals[attacking.name] += 1
            assist_pool = [p for p in attacking.players if p["name"] != shooter]
            assister = random.choice(assist_pool)["name"] if assist_pool and random.random() < .72 else None
            event = {"minute": minute, "type": "ГОЛ", "team": attacking.name, "player": shooter}
            if assister:
                event["assist"] = assister
            events.append(event)
        else:
            events.append({"minute": minute, "type": "Сэйв", "team": defending.name, "player": keeper, "shot_by": shooter})
        if random.random() < .18:
            stats[attacking.name]["corners"] += 1

    events.sort(key=lambda x: x["minute"])
    return {"home": home.name, "away": away.name, "score": goals, "stats": stats, "events": events}


def main() -> None:
    parser = argparse.ArgumentParser(description="VFL match simulator prototype")
    parser.add_argument("home", help="JSON file for home team")
    parser.add_argument("away", help="JSON file for away team")
    parser.add_argument("--seed", type=int, help="fixed seed for repeatable test")
    args = parser.parse_args()
    result = simulate(Team.load(args.home), Team.load(args.away), args.seed)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

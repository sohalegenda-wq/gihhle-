#!/usr/bin/env python3
"""VFL match engine prototype. Pure Python, no player ratings or third-party packages."""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

POSITIONS = {
    "GK", "CB", "LB", "RB", "LWB", "RWB", "CDM", "CM", "CAM",
    "LM", "RM", "LW", "RW", "ST", "CF",
}
DEFENDERS = {"CB", "LB", "RB", "LWB", "RWB"}
MIDFIELDERS = {"CDM", "CM", "CAM", "LM", "RM"}
ATTACKERS = {"LW", "RW", "ST", "CF", "CAM"}

# Phrase counts are capped so repeating a keyword 40 times does not create
# a super-team. The engine reads tactical intent, not magic bonuses.
TACTIC_TERMS = {
    "pressing": ("прессинг", "давлен", "высокий отбор", "press"),
    "counterpress": ("контрпресс", "контр-пресс", "пять секунд", "5 секунд", "counterpress"),
    "possession": ("владен", "коротк", "розыгрыш", "контроль мяча", "possession"),
    "direct": ("вертикал", "длинн", "диагонал", "контратак", "direct"),
    "width": ("фланг", "ширин", "крайн", "перекрытие фланга", "width"),
    "high_line": ("высокая линия", "линия обороны высоко", "офсайдная ловушка", "high line"),
    "low_block": ("низкий блок", "глубокая оборона", "низкая оборона", "low block"),
    "adapt": ("адаптир", "подстраив", "слабый фланг", "анализ соперника"),
    "transition": ("переход", "быстрый выход", "вертикальный транзит", "transition"),
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class Team:
    name: str
    formation: str
    players: list[dict[str, str]]
    tactic: str = ""
    substitutes: list[dict[str, str]] = field(default_factory=list)
    planned_substitutions: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Team":
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Не удалось прочитать файл команды {path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: корневой JSON должен быть объектом")

        name = str(raw.get("name", "")).strip()
        if not name:
            raise ValueError(f"{path}: у команды нет name")

        players = cls._clean_players(raw.get("players", []), f"{name}: основной состав")
        bench = cls._clean_players(raw.get("substitutes", []), f"{name}: запасные", allow_empty=True)
        if len(players) != 11:
            raise ValueError(f"{name}: в основном составе должно быть ровно 11 игроков, сейчас {len(players)}")
        if not any(p["position"] == "GK" for p in players):
            raise ValueError(f"{name}: в основном составе должен быть хотя бы один GK")

        names = [p["name"].casefold() for p in players + bench]
        if len(names) != len(set(names)):
            raise ValueError(f"{name}: имена игроков должны быть уникальными")

        planned = raw.get("substitutions", [])
        if not isinstance(planned, list):
            raise ValueError(f"{name}: substitutions должен быть списком")
        starting_names = {p["name"] for p in players}
        bench_names = {p["name"] for p in bench}
        used_out: set[str] = set()
        used_in: set[str] = set()
        for item in planned:
            if not isinstance(item, dict):
                raise ValueError(f"{name}: каждая замена должна быть объектом")
            try:
                minute = int(item["minute"])
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"{name}: у замены должно быть числовое поле minute")
            if not 1 <= minute <= 90:
                raise ValueError(f"{name}: минута замены должна быть от 1 до 90")
            player_out = item.get("player_out")
            player_in = item.get("player_in")
            if not player_out or not player_in:
                raise ValueError(f"{name}: у замены нужны player_out и player_in")
            if player_out not in starting_names:
                raise ValueError(f"{name}: уходящий игрок не найден в основном составе: {player_out}")
            if player_in not in bench_names:
                raise ValueError(f"{name}: входящий игрок не найден среди запасных: {player_in}")
            if player_out in used_out or player_in in used_in:
                raise ValueError(f"{name}: один игрок не может повторяться в запланированных заменах")
            used_out.add(player_out)
            used_in.add(player_in)

        return cls(
            name=name,
            formation=str(raw.get("formation", "4-4-2")),
            players=players,
            tactic=str(raw.get("tactic", "")),
            substitutes=bench,
            planned_substitutions=sorted(planned, key=lambda x: int(x["minute"])),
        )

    @staticmethod
    def _clean_players(raw: Any, label: str, allow_empty: bool = False) -> list[dict[str, str]]:
        if not isinstance(raw, list):
            raise ValueError(f"{label}: ожидается список")
        result = []
        for index, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                raise ValueError(f"{label}, игрок {index}: ожидается объект")
            name = str(item.get("name", "")).strip()
            position = str(item.get("position", "")).upper().strip()
            if not name:
                raise ValueError(f"{label}, игрок {index}: отсутствует name")
            if position not in POSITIONS:
                raise ValueError(f"{label}, {name}: неизвестная позиция {position!r}")
            result.append({"name": name, "position": position})
        if not result and not allow_empty:
            raise ValueError(f"{label}: список игроков пуст")
        return result

    def tactical_profile(self) -> dict[str, int]:
        text = self.tactic.lower()
        profile = {}
        for key, phrases in TACTIC_TERMS.items():
            hits = sum(1 for phrase in phrases if phrase in text)
            profile[key] = min(hits, 3)
        return profile


def team_strength(team: Team) -> dict[str, float]:
    """Build balanced team tendencies from positions and tactical instructions."""
    p = team.tactical_profile()
    defenders = sum(x["position"] in DEFENDERS for x in team.players[:11])
    midfielders = sum(x["position"] in MIDFIELDERS for x in team.players[:11])
    attackers = sum(x["position"] in ATTACKERS for x in team.players[:11])

    attack = 1.0 + min(p["direct"], 3) * .025 + min(p["width"], 3) * .018
    control = 1.0 + min(p["possession"], 3) * .03 + min(midfielders, 5) * .012
    press = 1.0 + min(p["pressing"] + p["counterpress"], 4) * .018
    defense = 1.0 + min(p["low_block"], 3) * .025 + min(defenders, 5) * .012

    if p["high_line"]:
        press += .015
        defense -= .012  # a high line creates space behind it
    if p["adapt"]:
        control += .012
    if p["transition"]:
        attack += .018

    return {
        "attack": clamp(attack + min(attackers, 5) * .01, .88, 1.28),
        "control": clamp(control, .88, 1.25),
        "press": clamp(press, .88, 1.22),
        "defense": clamp(defense, .86, 1.24),
    }


def choose_player(
    rng: random.Random,
    active: list[dict[str, str]],
    preferred: set[str],
    fallback: set[str] | None = None,
) -> str:
    pool = [p for p in active if p["position"] in preferred]
    if not pool and fallback:
        pool = [p for p in active if p["position"] in fallback]
    if not pool:
        pool = active
    return rng.choice(pool)["name"]


def _substitute(
    team: Team,
    active: list[dict[str, str]],
    bench: list[dict[str, str]],
    change: dict[str, Any],
    minute: int,
) -> dict[str, Any] | None:
    outgoing = next((p for p in active if p["name"] == change["player_out"]), None)
    incoming = next((p for p in bench if p["name"] == change["player_in"]), None)
    if outgoing is None or incoming is None:
        return None
    active.remove(outgoing)
    bench.remove(incoming)
    active.append(incoming)
    bench.append(outgoing)
    return {
        "minute": minute,
        "type": "Замена",
        "team": team.name,
        "player_out": outgoing["name"],
        "player_in": incoming["name"],
    }


def _matchup_share(home_strength: dict[str, float], away_strength: dict[str, float]) -> float:
    home_control = home_strength["control"] * home_strength["press"]
    away_control = away_strength["control"] * away_strength["press"]
    return clamp(.5 + (home_control / max(.1, away_control) - 1) * .15, .36, .64)


def simulate(home: Team, away: Team, seed: int | None = None) -> dict[str, Any]:
    if home.name == away.name:
        raise ValueError("Названия домашней и гостевой команд должны различаться")
    rng = random.Random(seed)

    # Each match owns its RNG, so seeded simulations are repeatable and isolated.
    return _simulate_with_random(home, away, rng)


def _simulate_with_random(home: Team, away: Team, rng: random.Random) -> dict[str, Any]:
    strengths = {home.name: team_strength(home), away.name: team_strength(away)}
    teams = (home, away)
    goals = {home.name: 0, away.name: 0}
    stats = {
        t.name: {
            "shots": 0, "on_target": 0, "corners": 0, "possession": 0,
            "fouls": 0, "offsides": 0,
        } for t in teams
    }
    events: list[dict[str, Any]] = []
    active = {t.name: list(t.players[:11]) for t in teams}
    benches = {t.name: list(t.substitutes) for t in teams}
    player_stats = {
        t.name: {
            p["name"]: {"goals": 0, "assists": 0, "tackles": 0, "saves": 0}
            for p in t.players + t.substitutes
        } for t in teams
    }
    changes_done = {t.name: set() for t in teams}
    home_share = _matchup_share(strengths[home.name], strengths[away.name])

    for minute in range(3, 91, 3):
        # Apply only explicitly scheduled substitutions. Invalid changes are skipped safely.
        for team in teams:
            for index, change in enumerate(team.planned_substitutions):
                if index in changes_done[team.name] or int(change["minute"]) > minute:
                    continue
                event = _substitute(team, active[team.name], benches[team.name], change, int(change["minute"]))
                changes_done[team.name].add(index)
                if event:
                    events.append(event)

        attacking = home if rng.random() < home_share else away
        defending = away if attacking is home else home
        atk = strengths[attacking.name]
        dfn = strengths[defending.name]
        stats[attacking.name]["possession"] += 3

        # Record an individual defensive action during the phase.
        if rng.random() < .42:
            tackler = choose_player(
                rng, active[defending.name],
                DEFENDERS | {"CDM", "CM", "LM", "RM"},
            )
            player_stats[defending.name][tackler]["tackles"] += 1
            if rng.random() < .18:
                events.append({
                    "minute": minute, "type": "Отбор",
                    "team": defending.name, "player": tackler,
                })

        # Teams chasing the match take more risks late on.
        score_diff = goals[attacking.name] - goals[defending.name]
        chase_boost = .08 if minute >= 60 and score_diff < 0 else 0
        protect_penalty = -.045 if minute >= 70 and score_diff > 0 else 0
        shot_probability = clamp(.48 * atk["attack"] * atk["control"] / dfn["defense"]
                                 + chase_boost + protect_penalty, .25, .68)
        if rng.random() > shot_probability:
            if rng.random() < .045:
                stats[attacking.name]["fouls"] += 1
            continue

        stats[attacking.name]["shots"] += 1
        shooter = choose_player(
            rng, active[attacking.name], ATTACKERS, MIDFIELDERS
        )
        on_target_probability = clamp(.37 * atk["attack"] / dfn["defense"], .22, .57)
        if rng.random() >= on_target_probability:
            events.append({
                "minute": minute, "type": "Удар мимо",
                "team": attacking.name, "player": shooter,
            })
            if rng.random() < .13:
                stats[attacking.name]["corners"] += 1
            continue

        stats[attacking.name]["on_target"] += 1
        keeper = choose_player(rng, active[defending.name], {"GK"})
        goal_probability = clamp(.27 * atk["attack"] / dfn["defense"], .09, .40)
        if rng.random() < goal_probability:
            goals[attacking.name] += 1
            player_stats[attacking.name][shooter]["goals"] += 1
            assist_pool = [p for p in active[attacking.name] if p["name"] != shooter]
            event = {
                "minute": minute, "type": "ГОЛ",
                "team": attacking.name, "player": shooter,
            }
            if assist_pool and rng.random() < .72:
                assist = rng.choice(assist_pool)["name"]
                event["assist"] = assist
                player_stats[attacking.name][assist]["assists"] += 1
            events.append(event)
        else:
            player_stats[defending.name][keeper]["saves"] += 1
            events.append({
                "minute": minute, "type": "Сэйв",
                "team": defending.name, "player": keeper, "shot_by": shooter,
            })
            if rng.random() < .16:
                stats[attacking.name]["corners"] += 1

    # Convert 30 three-minute phases into percentages that add up to exactly 100.
    raw_home = stats[home.name]["possession"]
    home_pct = round(raw_home / 90 * 100)
    stats[home.name]["possession"] = home_pct
    stats[away.name]["possession"] = 100 - home_pct
    events.sort(key=lambda e: (e["minute"], 0 if e["type"] == "Замена" else 1))

    return {
        "competition": "VFL",
        "duration": 90,
        "home": home.name,
        "away": away.name,
        "formations": {home.name: home.formation, away.name: away.formation},
        "score": goals,
        "stats": stats,
        "player_stats": player_stats,
        "events": events,
        "tactical_profiles": strengths,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="VFL match engine")
    parser.add_argument("home", help="JSON file for the home team")
    parser.add_argument("away", help="JSON file for the away team")
    parser.add_argument("--seed", type=int, help="repeatable match seed")
    parser.add_argument("--output", help="save match report to a JSON file")
    args = parser.parse_args()

    try:
        result = simulate(Team.load(args.home), Team.load(args.away), args.seed)
    except ValueError as exc:
        parser.error(str(exc))
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()

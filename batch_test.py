#!/usr/bin/env python3
"""Run repeatable VFL batch simulations and produce a compact audit report."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from simulator import Team, simulate


def validate_match(result: dict[str, Any]) -> None:
    home, away = result["home"], result["away"]
    score = result["score"]
    stats = result["stats"]
    if set(score) != {home, away} or set(stats) != {home, away}:
        raise AssertionError("Команды в отчёте матча не совпадают")
    if sum(stats[t]["possession"] for t in (home, away)) != 100:
        raise AssertionError("Владение двух команд должно составлять 100%")
    for club in (home, away):
        row = stats[club]
        if not (row["shots"] >= row["on_target"] >= score[club] >= 0):
            raise AssertionError(f"Невозможная статистика ударов/голов: {club}")
        if not 0 <= row["possession"] <= 100:
            raise AssertionError(f"Некорректное владение: {club}")
        goal_events = sum(
            event.get("type") == "ГОЛ" and event.get("team") == club
            for event in result["events"]
        )
        if goal_events != score[club]:
            raise AssertionError(f"Счёт не совпадает с событиями голов: {club}")
    for event in result["events"]:
        if not 1 <= int(event["minute"]) <= 90:
            raise AssertionError("Событие находится за пределами матча")


def run_batch(home: Team, away: Team, matches: int = 1000, seed: int = 20261203) -> dict[str, Any]:
    if matches < 1:
        raise ValueError("Количество матчей должно быть не меньше 1")

    home_name, away_name = home.name, away.name
    outcomes = Counter()
    scorelines = Counter()
    totals = Counter()
    clean_sheets = Counter()
    for index in range(matches):
        # Alternate venue so the sample is not biased toward one home side.
        first, second = (home, away) if index % 2 == 0 else (away, home)
        result = simulate(first, second, seed=seed + index)
        validate_match(result)
        goals_for = result["score"][home_name]
        goals_against = result["score"][away_name]
        if goals_for > goals_against:
            outcomes["wins"] += 1
        elif goals_for == goals_against:
            outcomes["draws"] += 1
        else:
            outcomes["losses"] += 1
        scorelines[f"{goals_for}:{goals_against}"] += 1
        totals["goals_for"] += goals_for
        totals["goals_against"] += goals_against
        totals["total_shots_for"] += result["stats"][home_name]["shots"]
        totals["total_shots_against"] += result["stats"][away_name]["shots"]
        totals["shots_on_target_for"] += result["stats"][home_name]["on_target"]
        totals["shots_on_target_against"] += result["stats"][away_name]["on_target"]
        totals["possession_for"] += result["stats"][home_name]["possession"]
        if goals_against == 0:
            clean_sheets["home_team_clean_sheets"] += 1
        if goals_for == 0:
            clean_sheets["opponent_clean_sheets"] += 1

    averages = {
        "goals_for": round(totals["goals_for"] / matches, 3),
        "goals_against": round(totals["goals_against"] / matches, 3),
        "total_shots_for": round(totals["total_shots_for"] / matches, 3),
        "total_shots_against": round(totals["total_shots_against"] / matches, 3),
        "shots_on_target_for": round(totals["shots_on_target_for"] / matches, 3),
        "shots_on_target_against": round(totals["shots_on_target_against"] / matches, 3),
        "possession_for": round(totals["possession_for"] / matches, 2),
    }
    return {
        "competition": "VFL batch test",
        "seed": seed,
        "matches": matches,
        "team": home_name,
        "opponent": away_name,
        "results": dict(outcomes),
        "averages": averages,
        "clean_sheets": dict(clean_sheets),
        "most_common_scorelines": [
            {"score": score, "matches": count}
            for score, count in scorelines.most_common(10)
        ],
        "validation": "passed",
    }


def render_markdown(report: dict[str, Any]) -> str:
    r = report["results"]
    a = report["averages"]
    lines = [
        "# VFL: отчёт массового тестирования",
        "",
        f"- Матчей: {report['matches']}",
        f"- Команды: {report['team']} — {report['opponent']}",
        f"- Seed: {report['seed']}",
        f"- Проверка целостности: {report['validation']}",
        "",
        "## Результаты",
        f"- Победы: {r.get('wins', 0)}",
        f"- Ничьи: {r.get('draws', 0)}",
        f"- Поражения: {r.get('losses', 0)}",
        "",
        "## Средние показатели",
        f"- Голы команды: {a['goals_for']}",
        f"- Голы соперника: {a['goals_against']}",
        f"- Удары команды: {a['total_shots_for']}",
        f"- Удары соперника: {a['total_shots_against']}",
        f"- Удары в створ команды: {a['shots_on_target_for']}",
        f"- Удары в створ соперника: {a['shots_on_target_against']}",
        f"- Владение команды: {a['possession_for']}%",
        "",
        "## Частые счета",
    ]
    lines.extend(
        f"- {item['score']}: {item['matches']} раз"
        for item in report["most_common_scorelines"]
    )
    lines.append("")
    lines.append("Это статистический прогон модели, а не доказательство реалистичности футбольного баланса.")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="VFL batch match tester")
    parser.add_argument("--home", default="examples/arsenal.json")
    parser.add_argument("--away", default="examples/dedushki.json")
    parser.add_argument("--matches", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--output", default="batch_report.json")
    parser.add_argument("--markdown", default="batch_report.md")
    args = parser.parse_args()

    report = run_batch(Team.load(args.home), Team.load(args.away), args.matches, args.seed)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(args.markdown).write_text(render_markdown(report), encoding="utf-8")
    print(render_markdown(report))


if __name__ == "__main__":
    main()

# VFL Match Engine (prototype)

A first runnable Python prototype for VFL. It accepts two club JSON files, reads their formations, squads and long free-form tactical descriptions, then simulates a 90-minute match and prints a JSON report.

## Run

Python 3.10+ is recommended. No third-party packages are required.

```bash
python simulator.py examples/arsenal.json examples/dedushki.json
```

Repeatable test:

```bash
python simulator.py examples/arsenal.json examples/dedushki.json --seed 42
```

## Club JSON format

```json
{
  "name": "Club name",
  "formation": "4-3-3",
  "players": [
    {"name": "Player", "position": "GK"}
  ],
  "tactic": "Paste the complete tactical text here"
}
```

Use positions such as GK, CB, LB, RB, CDM, CM, CAM, LM, RM, LW, RW, ST, CF. At least 11 players are required.

## Current limitations

- This is an initial engine prototype, not an AI coach and not a finished league website.
- It does not use player ratings. At this stage, squad positions and tactical keywords influence team-level tendencies.
- It produces a basic score, shots, shots on target, corners, goals, assists and saves.
- It does not yet implement substitutions, cards, injuries, season tables, persistence, or detailed tactical phase transitions.
- Tactical wording is currently interpreted with a small keyword dictionary. The next development step is to improve the tactical parser and add match-state logic.

The goal is to validate the simulation core before adding a web interface or database.

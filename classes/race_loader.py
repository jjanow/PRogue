from __future__ import annotations

import json
import os

class Race:
    def __init__(self, name: str, bonuses: dict[str, int], spells: list[str] | None = None) -> None:
        self.name = name
        self.bonuses = bonuses
        # Spell ids a character of this race knows from the start.
        self.spells: list[str] = list(spells or [])


def load_races() -> list[Race]:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    races_path = os.path.join(script_dir, '..', 'data', 'races.json')
    with open(races_path, 'r') as file:
        race_data = json.load(file)

    races = [Race(r['name'], r.get('bonuses', {}), r.get('spells', [])) for r in race_data]
    return races


all_races = load_races()

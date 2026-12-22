"""End-of-run records: score calculation, morgue files and the high-score table."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from classes import paths
from classes.atomic_io import write_json_atomic, write_text_atomic

MORGUE_DIR: str = paths.MORGUE_DIR
SCORES_PATH: str = paths.SCORES_PATH
MAX_SCORES: int = 20
VICTORY_BONUS: int = 5000


@dataclass
class RunRecord:
    """Summary of a finished run, used for the end screen, morgue file and score table."""
    name: str
    race: str
    character_level: int
    depth: int
    turns: int
    gold: int
    xp: int
    victory: bool
    killed_by: str
    score: int
    timestamp: str
    player_class: str = ""
    borg_used: bool = False  # the borg (Ctrl+B) played the character at some point
    background: str = ''
    traits: list[str] = field(default_factory=lambda: [])
    seed: int | None = None  # the run seed (None: unknown, a save from before seeds)
    equipment: list[str] = field(default_factory=lambda: [])
    inventory: list[str] = field(default_factory=lambda: [])
    messages: list[str] = field(default_factory=lambda: [])

    @property
    def outcome(self) -> str:
        return "won" if self.victory else "died"


def compute_score(
    depth: int,
    character_level: int,
    gold: int,
    xp: int,
    victory: bool = False,
) -> int:
    """Return the run score; deeper, richer and victorious runs score higher."""
    score = max(0, depth) * 100 + max(0, character_level) * 50 + max(0, gold) + max(0, xp)
    if victory:
        score += VICTORY_BONUS
    return score


def describe_fate(record: RunRecord) -> str:
    """Return a one-line description of how the run ended."""
    if record.victory:
        return "Escaped the dungeon victorious"
    cause = record.killed_by or "something unknown"
    return f"Killed by {cause} on dungeon level {record.depth}"


def seed_text(seed: int | None) -> str:
    """A run seed as shown to the player (``None`` is a game saved before seeds were kept)."""
    return "unknown" if seed is None else str(seed)


def format_morgue(record: RunRecord) -> str:
    """Render a run record as plain morgue-file text."""
    lines: list[str] = [
        "PRogue morgue file",
        "=" * 40,
        f"Name:      {record.name}",
        f"Race:      {record.race}",
        f"Class:     {record.player_class or 'None'}",
        *([f"Background: {record.background}"] if record.background else []),
        *([f"Traits:    {', '.join(record.traits)}"] if record.traits else []),
        f"Outcome:   {record.outcome}",
        f"Fate:      {describe_fate(record)}",
        f"Depth:     {record.depth}",
        f"Level:     {record.character_level}",
        f"XP:        {record.xp}",
        f"Turns:     {record.turns}",
        f"Seed:      {seed_text(record.seed)}",
        f"Gold:      {record.gold}",
        f"Score:     {record.score}" + (" (the borg played this character)" if record.borg_used else ""),
        f"Date:      {record.timestamp}",
        "",
        "Equipment:",
    ]
    lines.extend(f"  {entry}" for entry in record.equipment or ["(none)"])
    lines.append("")
    lines.append("Inventory:")
    lines.extend(f"  {entry}" for entry in record.inventory or ["(none)"])
    lines.append("")
    lines.append("Last messages:")
    lines.extend(f"  {msg}" for msg in record.messages or ["(none)"])
    lines.append("")
    return "\n".join(lines)


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")
    return cleaned or "unnamed"


def write_morgue(record: RunRecord, directory: str | Path = MORGUE_DIR) -> Path:
    """Write the morgue file for ``record`` into ``directory`` and return its path."""
    out_dir = Path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _safe_filename(record.timestamp)
    base = f"{_safe_filename(record.name)}-{stamp}"
    path = out_dir / f"{base}.txt"
    counter = 1
    while path.exists():
        path = out_dir / f"{base}-{counter}.txt"
        counter += 1
    write_text_atomic(path, format_morgue(record))
    return path


def load_scores(path: str | Path = SCORES_PATH) -> list[dict[str, Any]]:
    """Return the high-score table, or an empty list if it is missing or unreadable."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data: Any = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    rows: list[dict[str, Any]] = [
        row for row in data if isinstance(row, dict)  # pyright: ignore[reportUnknownVariableType]
    ]
    return rows


def _score_of(row: dict[str, Any]) -> int:
    try:
        return int(row.get("score", 0))
    except (TypeError, ValueError):
        return 0


def record_score(
    record: RunRecord,
    path: str | Path = SCORES_PATH,
    max_entries: int = MAX_SCORES,
) -> list[dict[str, Any]]:
    """Add ``record`` to the score table at ``path``, keep the top ``max_entries`` and return it."""
    scores = load_scores(path)
    scores.append({
        "name": record.name,
        "race": record.race,
        "class": record.player_class,
        "score": record.score,
        "outcome": record.outcome,
        "killed_by": "" if record.victory else record.killed_by,
        "depth": record.depth,
        "character_level": record.character_level,
        "turns": record.turns,
        "gold": record.gold,
        "timestamp": record.timestamp,
        "borg": record.borg_used,
        "seed": record.seed,
    })
    scores.sort(key=_score_of, reverse=True)
    scores = scores[:max_entries]
    out = Path(path)
    if out.parent != Path(""):
        out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out, scores)
    return scores


def merge_scores(rows: list[Any], path: str | Path = SCORES_PATH,
                 max_entries: int = MAX_SCORES) -> list[dict[str, Any]]:
    """Add ``rows`` (another score table, e.g. one an older version left in the working
    directory) to the table at ``path``, skipping rows it already has; keep the top
    ``max_entries`` and return it."""
    scores = load_scores(path)
    scores += [r for r in rows if isinstance(r, dict) and r not in scores]  # pyright: ignore[reportUnknownVariableType]
    scores.sort(key=_score_of, reverse=True)
    scores = scores[:max_entries]
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out, scores)
    return scores

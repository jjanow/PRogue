"""Tests for classes/morgue.py — score calculation, morgue formatting and the score table."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from classes import morgue
from classes.morgue import RunRecord


def make_record(**overrides: Any) -> RunRecord:
    values: dict[str, Any] = {
        "name": "Aric",
        "race": "Human",
        "character_level": 3,
        "depth": 4,
        "turns": 1234,
        "gold": 56,
        "xp": 78,
        "victory": False,
        "killed_by": "Goblin",
        "score": 100,
        "timestamp": "2026-10-30T12:34:56.000001",
    }
    values.update(overrides)
    return RunRecord(**values)


class TestComputeScore:
    def test_formula(self) -> None:
        assert morgue.compute_score(depth=4, character_level=3, gold=56, xp=78) == 400 + 150 + 56 + 78

    def test_victory_adds_bonus(self) -> None:
        base = morgue.compute_score(depth=2, character_level=2, gold=10, xp=5)
        won = morgue.compute_score(depth=2, character_level=2, gold=10, xp=5, victory=True)
        assert won == base + morgue.VICTORY_BONUS

    def test_deeper_scores_higher(self) -> None:
        assert (morgue.compute_score(depth=5, character_level=1, gold=0, xp=0)
                > morgue.compute_score(depth=1, character_level=1, gold=0, xp=0))

    def test_never_negative(self) -> None:
        assert morgue.compute_score(depth=-1, character_level=0, gold=-50, xp=-3) == 0


class TestRunRecord:
    def test_outcome_died(self) -> None:
        assert make_record().outcome == "died"

    def test_outcome_won(self) -> None:
        assert make_record(victory=True).outcome == "won"


class TestFormatMorgue:
    def test_death_contents(self) -> None:
        text = morgue.format_morgue(make_record(
            equipment=["weapon: Steel Longsword"],
            inventory=["Healing Potion x2"],
            messages=["Goblin hits Aric for 5 damage."],
        ))
        assert "Name:      Aric" in text
        assert "Outcome:   died" in text
        assert "Killed by Goblin on dungeon level 4" in text
        assert "Depth:     4" in text
        assert "Level:     3" in text
        assert "Turns:     1234" in text
        assert "Gold:      56" in text
        assert "Score:     100" in text
        assert "weapon: Steel Longsword" in text
        assert "Healing Potion x2" in text
        assert "Goblin hits Aric for 5 damage." in text

    def test_victory_contents(self) -> None:
        text = morgue.format_morgue(make_record(victory=True, killed_by=""))
        assert "Outcome:   won" in text
        assert "victorious" in text
        assert "Killed by" not in text

    def test_empty_lists_show_none(self) -> None:
        text = morgue.format_morgue(make_record())
        assert text.count("(none)") == 3

    def test_unknown_killer(self) -> None:
        text = morgue.format_morgue(make_record(killed_by=""))
        assert "Killed by something unknown" in text


class TestWriteMorgue:
    def test_writes_file_in_directory(self, tmp_path: Path) -> None:
        record = make_record()
        path = morgue.write_morgue(record, directory=tmp_path / "morgues")
        assert path.parent == tmp_path / "morgues"
        assert path.name.startswith("Aric-")
        assert path.suffix == ".txt"
        assert path.read_text(encoding="utf-8") == morgue.format_morgue(record)

    def test_sanitizes_name(self, tmp_path: Path) -> None:
        path = morgue.write_morgue(make_record(name="../evil/name"), directory=tmp_path)
        assert path.parent == tmp_path
        assert "/" not in path.name and ".." not in path.name

    def test_does_not_overwrite_existing(self, tmp_path: Path) -> None:
        first = morgue.write_morgue(make_record(), directory=tmp_path)
        second = morgue.write_morgue(make_record(), directory=tmp_path)
        assert first != second
        assert first.exists() and second.exists()


class TestScoreTable:
    def test_load_missing_returns_empty(self, tmp_path: Path) -> None:
        assert morgue.load_scores(path=tmp_path / "nope.json") == []

    def test_load_corrupt_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        path.write_text("{not json", encoding="utf-8")
        assert morgue.load_scores(path=path) == []

    def test_load_non_list_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        path.write_text('{"a": 1}', encoding="utf-8")
        assert morgue.load_scores(path=path) == []

    def test_record_writes_row(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        morgue.record_score(make_record(score=321), path=path)
        rows = json.loads(path.read_text(encoding="utf-8"))
        assert len(rows) == 1
        assert rows[0]["score"] == 321
        assert rows[0]["outcome"] == "died"
        assert rows[0]["killed_by"] == "Goblin"
        assert rows[0]["depth"] == 4

    def test_victory_row_has_no_killer(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        rows = morgue.record_score(make_record(victory=True), path=path)
        assert rows[0]["outcome"] == "won"
        assert rows[0]["killed_by"] == ""

    def test_sorted_descending(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        for score in (50, 300, 10, 200):
            morgue.record_score(make_record(score=score), path=path)
        scores = [row["score"] for row in morgue.load_scores(path=path)]
        assert scores == [300, 200, 50, 10]

    def test_truncates_to_max_entries(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        for score in range(10):
            morgue.record_score(make_record(score=score), path=path, max_entries=3)
        scores = [row["score"] for row in morgue.load_scores(path=path)]
        assert scores == [9, 8, 7]

    def test_bad_existing_score_value_sorts_last(self, tmp_path: Path) -> None:
        path = tmp_path / "scores.json"
        path.write_text('[{"name": "x", "score": "bogus"}]', encoding="utf-8")
        rows = morgue.record_score(make_record(score=5), path=path)
        assert rows[0]["score"] == 5

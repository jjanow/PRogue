"""Tests for keybindings_loader.py — loading, parsing, and overrides."""
from __future__ import annotations

import curses
import json
from pathlib import Path
from typing import Any

import pytest

from classes.keybindings_loader import load_keybindings
from classes.keybindings_loader import _DEFAULTS  # type: ignore[reportPrivateUsage]
from classes.keybindings_loader import _parse_key  # type: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------
# _parse_key
# ---------------------------------------------------------------------------

class TestParseKey:
    @pytest.mark.parametrize("name, code", [
        ("k", ord("k")), ("Q", ord("Q")), (",", ord(",")), ("KEY_UP", curses.KEY_UP), ("CTRL_W", 23),
    ])
    def test_characters_and_named_keys(self, name: str, code: int) -> None:
        assert _parse_key(name) == code


# ---------------------------------------------------------------------------
# load_keybindings — real data file
# ---------------------------------------------------------------------------

class TestLoadKeybindingsFromFile:
    def test_all_actions_populated(self) -> None:
        kb = load_keybindings()
        for action in _DEFAULTS:  # type: ignore[reportUnknownVariableType]
            keys: frozenset[int] = getattr(kb, action)
            assert isinstance(keys, frozenset), f"{action} is not a frozenset"
            assert len(keys) > 0, f"{action} has no keys bound"


# ---------------------------------------------------------------------------
# load_keybindings — missing file falls back to defaults
# ---------------------------------------------------------------------------

class TestLoadKeybindingsMissingFile:
    def test_missing_file_uses_the_defaults(self, tmp_path: Path) -> None:
        kb = load_keybindings(path=str(tmp_path / "nonexistent.json"))
        assert ord("k") in kb.move_n
        assert ord("i") in kb.inventory
        for action in _DEFAULTS:
            assert len(getattr(kb, action)) > 0, action


# ---------------------------------------------------------------------------
# load_keybindings — custom file overrides
# ---------------------------------------------------------------------------

class TestLoadKeybindingsCustomFile:
    def _write(self, tmp_path: Path, data: dict[str, Any]) -> str:
        p = tmp_path / "keybindings.json"
        p.write_text(json.dumps(data))
        return str(p)

    def test_override_single_action(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"inventory": ["v"]})
        kb = load_keybindings(path)
        assert ord("v") in kb.inventory
        assert ord("i") not in kb.inventory  # overridden, not merged

    def test_unmentioned_actions_keep_defaults(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"quit": ["X"]})
        kb = load_keybindings(path)
        assert ord("X") in kb.quit
        assert ord("k") in kb.move_n   # untouched

    @pytest.mark.parametrize("data, problem", [
        ({"inventory": ["INVALID"]}, "Unknown key name"),
        ({"inventory": ["kk"]}, "Unknown key name"),
        ({"inventory": [65]}, "must be a string"),
        ({"inventory": "i"}, "must be a list"),
        ({"quit": ["Q"], "debug": ["Q"]}, r"(?s)Duplicate key bindings.*'Q'"),
        ({"move_n": ["KEY_UP"], "move_s": ["KEY_UP"]}, r"(?s)Duplicate key bindings.*code"),
    ])
    def test_bad_files_raise(self, tmp_path: Path, data: dict[str, Any], problem: str) -> None:
        with pytest.raises(ValueError, match=problem):
            load_keybindings(self._write(tmp_path, data))

    def test_duplicate_message_names_both_actions(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"quit": ["Q"], "debug": ["Q"]})
        with pytest.raises(ValueError, match="'quit'") as exc_info:
            load_keybindings(path)
        assert "debug" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Help text generated from the bindings
# ---------------------------------------------------------------------------

from classes.keybindings_loader import (  # noqa: E402
    ACTION_LABELS,
    first_key,
    help_lines,
    key_label,
    keys_text,
)


class TestHelpText:
    def test_every_action_has_a_help_label(self) -> None:
        assert set(ACTION_LABELS) == set(_DEFAULTS)

    def test_key_labels(self) -> None:
        assert key_label(ord("k")) == "k"
        assert key_label(23) == "Ctrl+W"
        assert key_label(curses.KEY_UP) == "Up"
        assert key_label(27) == "Esc"

    def test_keys_text_lists_letters_then_digits_then_named_keys(self) -> None:
        assert keys_text(frozenset({curses.KEY_UP, ord("8"), ord("k")})) == "k, 8, Up"
        assert keys_text(frozenset()) == "(unbound)"

    def test_first_key_prefers_a_printable_key(self) -> None:
        assert first_key(frozenset({16, ord("M")})) == "M"

    def test_help_comes_from_the_shipped_bindings(self) -> None:
        lines = help_lines(load_keybindings())
        assert lines[0] == "Move: k j h l y u b n"
        assert "Auto-explore: z" in lines
        assert "Message log: M, Ctrl+P" in lines
        assert "Examine an item in the pack: I" in lines
        # One line for movement, one per other action, and the Esc menu.
        assert len(lines) == 1 + len(ACTION_LABELS) - 8 + 1

    def test_help_follows_a_rebinding(self, tmp_path: Path) -> None:
        p = tmp_path / "keybindings.json"
        p.write_text(json.dumps({"rest": ["R"], "move_n": ["v"], "inventory": ["g", "e"]}))
        lines = help_lines(load_keybindings(path=str(p)))
        assert "Rest until healed: R" in lines
        assert "Inventory: e, g" in lines
        assert lines[0].startswith("Move: v ")
        assert "Rest until healed: r" not in lines

    def test_help_lines_fit_half_an_80_column_screen(self) -> None:
        assert all(len(line) < 40 for line in help_lines(load_keybindings()))

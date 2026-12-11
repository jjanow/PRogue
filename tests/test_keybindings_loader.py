"""Tests for keybindings_loader.py — loading, parsing, and overrides."""
from __future__ import annotations

import curses
import json
from pathlib import Path
from typing import Any

import pytest

from classes.keybindings_loader import Keybindings, load_keybindings
from classes.keybindings_loader import _DEFAULTS  # type: ignore[reportPrivateUsage]
from classes.keybindings_loader import _NAMED_KEYS  # type: ignore[reportPrivateUsage]
from classes.keybindings_loader import _parse_key  # type: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------
# _parse_key
# ---------------------------------------------------------------------------

class TestParseKey:
    def test_single_char_returns_ordinal(self) -> None:
        assert _parse_key("k") == ord("k")

    def test_comma(self) -> None:
        assert _parse_key(",") == ord(",")

    def test_uppercase(self) -> None:
        assert _parse_key("Q") == ord("Q")

    def test_named_key_up(self) -> None:
        assert _parse_key("KEY_UP") == curses.KEY_UP

    def test_named_ctrl_w(self) -> None:
        assert _parse_key("CTRL_W") == 23

    def test_all_named_keys_resolve(self) -> None:
        for name, code in _NAMED_KEYS.items():
            assert _parse_key(name) == code

    def test_unknown_name_raises(self) -> None:
        with pytest.raises(ValueError, match="Unknown key name"):
            _parse_key("NOT_A_KEY")

    def test_non_string_raises(self) -> None:
        with pytest.raises(ValueError, match="must be a string"):
            _parse_key(65)  # type: ignore[arg-type]

    def test_multi_char_non_named_raises(self) -> None:
        with pytest.raises(ValueError, match="Unknown key name"):
            _parse_key("kk")


# ---------------------------------------------------------------------------
# load_keybindings — real data file
# ---------------------------------------------------------------------------

class TestLoadKeybindingsFromFile:
    def test_returns_keybindings_instance(self) -> None:
        kb = load_keybindings()
        assert isinstance(kb, Keybindings)

    def test_all_actions_populated(self) -> None:
        kb = load_keybindings()
        for action in _DEFAULTS:  # type: ignore[reportUnknownVariableType]
            keys: frozenset[int] = getattr(kb, action)
            assert isinstance(keys, frozenset), f"{action} is not a frozenset"
            assert len(keys) > 0, f"{action} has no keys bound"

    def test_default_movement_contains_expected_keys(self) -> None:
        kb = load_keybindings()
        assert ord("k") in kb.move_n
        assert curses.KEY_UP in kb.move_n
        assert ord("j") in kb.move_s
        assert curses.KEY_DOWN in kb.move_s
        assert ord("h") in kb.move_w
        assert ord("l") in kb.move_e

    def test_default_diagonal_keys(self) -> None:
        kb = load_keybindings()
        assert ord("y") in kb.move_nw
        assert curses.KEY_HOME in kb.move_nw
        assert ord("u") in kb.move_ne
        assert ord("b") in kb.move_sw
        assert ord("n") in kb.move_se

    def test_default_action_keys(self) -> None:
        kb = load_keybindings()
        assert ord("i") in kb.inventory
        assert ord(",") in kb.pickup
        assert ord(">") in kb.stairs_down
        assert ord("<") in kb.stairs_up
        assert ord("w") in kb.walk_mode
        assert ord("z") in kb.auto_explore
        assert ord("=") in kb.options
        assert ord("?") in kb.help
        assert ord("@") in kb.character_stats
        assert 23 in kb.combat_stats       # CTRL_W
        assert ord("Q") in kb.quit
        assert ord("!") in kb.debug
        assert ord("o") in kb.open_door
        assert ord("c") in kb.close_door
        assert ord("r") in kb.rest

    def test_wait_contains_numpad_5_and_b2(self) -> None:
        kb = load_keybindings()
        assert ord("5") in kb.wait
        assert curses.KEY_B2 in kb.wait


# ---------------------------------------------------------------------------
# load_keybindings — missing file falls back to defaults
# ---------------------------------------------------------------------------

class TestLoadKeybindingsMissingFile:
    def test_missing_file_returns_defaults(self, tmp_path: Path) -> None:
        kb = load_keybindings(path=str(tmp_path / "nonexistent.json"))
        assert ord("k") in kb.move_n
        assert ord("i") in kb.inventory

    def test_missing_file_all_actions_populated(self, tmp_path: Path) -> None:
        kb = load_keybindings(path=str(tmp_path / "nonexistent.json"))
        for action in _DEFAULTS:
            assert len(getattr(kb, action)) > 0


# ---------------------------------------------------------------------------
# load_keybindings — custom file overrides
# ---------------------------------------------------------------------------

class TestLoadKeybindingsCustomFile:
    def _write(self, tmp_path: Path, data: dict[str, Any]) -> str:
        p = tmp_path / "keybindings.json"
        p.write_text(json.dumps(data))
        return str(p)

    def test_override_single_action(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"inventory": ["z"]})
        kb = load_keybindings(path)
        assert ord("z") in kb.inventory
        assert ord("i") not in kb.inventory  # overridden, not merged

    def test_unmentioned_actions_keep_defaults(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"quit": ["X"]})
        kb = load_keybindings(path)
        assert ord("X") in kb.quit
        assert ord("k") in kb.move_n   # untouched

    def test_override_movement_keys(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"move_n": ["v"], "move_s": ["g"]})
        kb = load_keybindings(path)
        assert ord("v") in kb.move_n
        assert ord("k") not in kb.move_n
        assert ord("g") in kb.move_s

    def test_named_key_in_override(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"wait": ["KEY_B2"]})
        kb = load_keybindings(path)
        assert curses.KEY_B2 in kb.wait

    def test_multiple_keys_per_action(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"pickup": ["g", "p"]})
        kb = load_keybindings(path)
        assert ord("g") in kb.pickup
        assert ord("p") in kb.pickup

    def test_invalid_key_name_raises(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"inventory": ["INVALID"]})
        with pytest.raises(ValueError, match="Unknown key name"):
            load_keybindings(path)

    def test_non_list_binding_raises(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"inventory": "i"})
        with pytest.raises(ValueError, match="must be a list"):
            load_keybindings(path)

    def test_empty_file_object_uses_all_defaults(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {})
        kb = load_keybindings(path)
        assert ord("k") in kb.move_n
        assert ord("i") in kb.inventory


# ---------------------------------------------------------------------------
# Duplicate key detection
# ---------------------------------------------------------------------------

class TestDuplicateDetection:
    def _write(self, tmp_path: Path, data: dict[str, Any]) -> str:
        p = tmp_path / "keybindings.json"
        p.write_text(json.dumps(data))
        return str(p)

    def test_duplicate_across_actions_raises(self, tmp_path: Path) -> None:
        # Bind "i" to both inventory and pickup — should fail
        path = self._write(tmp_path, {"inventory": ["i"], "pickup": ["i"]})
        with pytest.raises(ValueError, match="Duplicate key bindings"):
            load_keybindings(path)

    def test_duplicate_message_names_both_actions(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"quit": ["Q"], "debug": ["Q"]})
        with pytest.raises(ValueError, match="'quit'") as exc_info:
            load_keybindings(path)
        assert "debug" in str(exc_info.value)

    def test_duplicate_named_key_raises(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"move_n": ["KEY_UP"], "move_s": ["KEY_UP"]})
        with pytest.raises(ValueError, match="Duplicate key bindings"):
            load_keybindings(path)

    def test_no_duplicate_in_defaults(self) -> None:
        # The built-in defaults must themselves be conflict-free
        kb = load_keybindings()
        assert isinstance(kb, Keybindings)  # would have raised if there were duplicates

    def test_non_printable_code_shown_as_code_number(self, tmp_path: Path) -> None:
        # KEY_UP is non-printable; error message should say "code <n>"
        path = self._write(tmp_path, {"move_n": ["KEY_UP"], "move_s": ["KEY_UP"]})
        with pytest.raises(ValueError) as exc_info:
            load_keybindings(path)
        assert "code" in str(exc_info.value)

    def test_printable_char_shown_as_repr(self, tmp_path: Path) -> None:
        path = self._write(tmp_path, {"inventory": ["z"], "pickup": ["z"]})
        with pytest.raises(ValueError) as exc_info:
            load_keybindings(path)
        assert "'z'" in str(exc_info.value)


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

    def test_examine_and_drop_are_bound(self) -> None:
        kb = load_keybindings()
        assert ord("I") in kb.examine
        assert ord("d") in kb.drop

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

from __future__ import annotations

import curses
import json
import os
from dataclasses import dataclass, field

# Named special keys that can be referenced in keybindings.json
_NAMED_KEYS: dict[str, int] = {
    "KEY_UP":    curses.KEY_UP,
    "KEY_DOWN":  curses.KEY_DOWN,
    "KEY_LEFT":  curses.KEY_LEFT,
    "KEY_RIGHT": curses.KEY_RIGHT,
    "KEY_HOME":  curses.KEY_HOME,
    "KEY_END":   curses.KEY_END,
    "KEY_NPAGE": curses.KEY_NPAGE,
    "KEY_PPAGE": curses.KEY_PPAGE,
    "KEY_A1":    curses.KEY_A1,
    "KEY_A3":    curses.KEY_A3,
    "KEY_C1":    curses.KEY_C1,
    "KEY_C3":    curses.KEY_C3,
    "KEY_B2":    curses.KEY_B2,
    "CTRL_W":    23,
    "CTRL_P":    16,
    "CTRL_B":    2,
    "ENTER":     10,
    "BACKSPACE": 8,
    "DEL":       127,
}

_DEFAULTS: dict[str, list[str]] = {
    "move_n":        ["k", "8", "KEY_UP"],
    "move_s":        ["j", "2", "KEY_DOWN"],
    "move_w":        ["h", "4", "KEY_LEFT"],
    "move_e":        ["l", "6", "KEY_RIGHT"],
    "move_nw":       ["y", "7", "KEY_HOME", "KEY_A1"],
    "move_ne":       ["u", "9", "KEY_PPAGE", "KEY_A3"],
    "move_sw":       ["b", "1", "KEY_END", "KEY_C1"],
    "move_se":       ["n", "3", "KEY_NPAGE", "KEY_C3"],
    "wait":          ["5", "KEY_B2"],
    "inventory":     ["i"],
    "pickup":        [","],
    "stairs_down":   [">"],
    "stairs_up":     ["<"],
    "walk_mode":     ["w"],
    "auto_explore":  ["z"],
    "fast_travel":   ["J"],
    "options":       ["="],
    "help":          ["?"],
    "character_stats": ["@"],
    "combat_stats":  ["CTRL_W"],
    "quit":          ["Q"],
    "debug":         ["!"],
    "open_door":     ["o"],
    "close_door":    ["c"],
    "rest":          ["r"],
    "look":          ["x"],
    "message_log":   ["CTRL_P", "M"],
    "fire":          ["f"],
    "throw":         ["t"],
    "cast":          ["Z"],
    "search":        ["s"],
    "disarm":        ["D"],
    "skills":        ["S"],
    "abilities":     ["a"],
    "borg":          ["CTRL_B"],
    "examine":       ["I"],
    "drop":          ["d"],
}


def _empty_frozenset() -> frozenset[int]:
    return frozenset()


@dataclass
class Keybindings:
    move_n: frozenset[int] = field(default_factory=_empty_frozenset)
    move_s: frozenset[int] = field(default_factory=_empty_frozenset)
    move_w: frozenset[int] = field(default_factory=_empty_frozenset)
    move_e: frozenset[int] = field(default_factory=_empty_frozenset)
    move_nw: frozenset[int] = field(default_factory=_empty_frozenset)
    move_ne: frozenset[int] = field(default_factory=_empty_frozenset)
    move_sw: frozenset[int] = field(default_factory=_empty_frozenset)
    move_se: frozenset[int] = field(default_factory=_empty_frozenset)
    wait: frozenset[int] = field(default_factory=_empty_frozenset)
    inventory: frozenset[int] = field(default_factory=_empty_frozenset)
    pickup: frozenset[int] = field(default_factory=_empty_frozenset)
    stairs_down: frozenset[int] = field(default_factory=_empty_frozenset)
    stairs_up: frozenset[int] = field(default_factory=_empty_frozenset)
    walk_mode: frozenset[int] = field(default_factory=_empty_frozenset)
    auto_explore: frozenset[int] = field(default_factory=_empty_frozenset)
    fast_travel: frozenset[int] = field(default_factory=_empty_frozenset)
    options: frozenset[int] = field(default_factory=_empty_frozenset)
    help: frozenset[int] = field(default_factory=_empty_frozenset)
    character_stats: frozenset[int] = field(default_factory=_empty_frozenset)
    combat_stats: frozenset[int] = field(default_factory=_empty_frozenset)
    quit: frozenset[int] = field(default_factory=_empty_frozenset)
    debug: frozenset[int] = field(default_factory=_empty_frozenset)
    open_door: frozenset[int] = field(default_factory=_empty_frozenset)
    close_door: frozenset[int] = field(default_factory=_empty_frozenset)
    rest: frozenset[int] = field(default_factory=_empty_frozenset)
    look: frozenset[int] = field(default_factory=_empty_frozenset)
    message_log: frozenset[int] = field(default_factory=_empty_frozenset)
    fire: frozenset[int] = field(default_factory=_empty_frozenset)
    throw: frozenset[int] = field(default_factory=_empty_frozenset)
    cast: frozenset[int] = field(default_factory=_empty_frozenset)
    search: frozenset[int] = field(default_factory=_empty_frozenset)
    disarm: frozenset[int] = field(default_factory=_empty_frozenset)
    skills: frozenset[int] = field(default_factory=_empty_frozenset)
    abilities: frozenset[int] = field(default_factory=_empty_frozenset)
    borg: frozenset[int] = field(default_factory=_empty_frozenset)
    examine: frozenset[int] = field(default_factory=_empty_frozenset)
    drop: frozenset[int] = field(default_factory=_empty_frozenset)


def _parse_key(s: str) -> int:
    """Convert a key string from JSON to an integer key code."""
    if not isinstance(s, str):  # type: ignore[unnecessary-isinstance]
        raise ValueError(f"Key entry must be a string, got {type(s).__name__!r}: {s!r}")
    if s in _NAMED_KEYS:
        return _NAMED_KEYS[s]
    if len(s) == 1:
        return ord(s)
    raise ValueError(
        f"Unknown key name {s!r}. Use a single character or one of: "
        + ", ".join(sorted(_NAMED_KEYS))
    )


def _build_keybindings(raw: dict[str, list[str]]) -> Keybindings:
    """Build a Keybindings instance from a dict of action -> list[str]."""
    merged: dict[str, list[str]] = dict(_DEFAULTS)
    merged.update(raw)
    kwargs: dict[str, frozenset[int]] = {}
    for action in _DEFAULTS:
        key_strings = merged.get(action, _DEFAULTS[action])
        if not isinstance(key_strings, list):  # type: ignore[unnecessary-isinstance]
            raise ValueError(f"Binding for {action!r} must be a list, got {type(key_strings).__name__!r}")
        codes: frozenset[int] = frozenset(_parse_key(s) for s in key_strings)
        kwargs[action] = codes

    # Detect keys assigned to more than one action
    seen: dict[int, str] = {}  # key_code -> first action name
    conflicts: list[str] = []
    for action, codes in kwargs.items():
        for code in codes:
            if code in seen:
                label = repr(chr(code)) if 32 <= code < 127 else f"code {code}"
                conflicts.append(f"{label} is bound to both {seen[code]!r} and {action!r}")
            else:
                seen[code] = action
    if conflicts:
        raise ValueError("Duplicate key bindings detected:\n" + "\n".join(f"  {c}" for c in conflicts))

    return Keybindings(**kwargs)


def load_keybindings(path: str | None = None) -> Keybindings:
    """Load keybindings from a JSON file, falling back to built-in defaults."""
    if path is None:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(script_dir, '..', 'data', 'keybindings.json')

    if not os.path.exists(path):
        return _build_keybindings({})

    with open(path, 'r') as f:
        raw: object = json.load(f)

    if not isinstance(raw, dict):
        raise ValueError("keybindings.json must contain a JSON object")

    # raw is dict[str, list[str]] after validation
    return _build_keybindings(raw)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Help screen text, generated from the loaded bindings
# ---------------------------------------------------------------------------

# What each action does, in help-screen order. Every action in ``_DEFAULTS`` needs a label
# (tests check it); the movement actions are folded into one "Move" line.
ACTION_LABELS: dict[str, str] = {
    "move_n": "Move north",
    "move_s": "Move south",
    "move_w": "Move west",
    "move_e": "Move east",
    "move_nw": "Move north-west",
    "move_ne": "Move north-east",
    "move_sw": "Move south-west",
    "move_se": "Move south-east",
    "wait": "Wait a turn",
    "pickup": "Pick up / use a feature",
    "inventory": "Inventory",
    "examine": "Examine an item in the pack",
    "drop": "Drop an item",
    "throw": "Throw an item",
    "fire": "Fire a missile weapon",
    "cast": "Cast a spell",
    "look": "Look (Tab cycles monsters)",
    "open_door": "Open a door (or walk into it)",
    "close_door": "Close a door",
    "search": "Search for hidden traps",
    "disarm": "Disarm a found trap",
    "stairs_down": "Go down stairs",
    "stairs_up": "Go up stairs",
    "walk_mode": "Walk to stairs (then < or >)",
    "auto_explore": "Auto-explore",
    "fast_travel": "Fast travel (town and overworld)",
    "rest": "Rest until healed",
    "character_stats": "Character info",
    "combat_stats": "Combat numbers",
    "skills": "Skills (spend points, choose perks and a mastery)",
    "abilities": "Abilities (use perks and mastery)",
    "message_log": "Message log",
    "options": "Options (pickup, hints, speed)",
    "help": "Show this help",
    "borg": "Borg plays (marks the run)",
    "quit": "Quit game",
    "debug": "Debug menu",
}

MOVE_ACTIONS = ("move_n", "move_s", "move_w", "move_e", "move_nw", "move_ne", "move_sw", "move_se")

# Named keys as the help screen shows them.
_KEY_LABELS: dict[int, str] = {
    curses.KEY_UP: "Up", curses.KEY_DOWN: "Down", curses.KEY_LEFT: "Left", curses.KEY_RIGHT: "Right",
    curses.KEY_HOME: "Home", curses.KEY_END: "End", curses.KEY_NPAGE: "PgDn", curses.KEY_PPAGE: "PgUp",
    curses.KEY_A1: "KP7", curses.KEY_A3: "KP9", curses.KEY_C1: "KP1", curses.KEY_C3: "KP3",
    curses.KEY_B2: "KP5", 10: "Enter", 8: "Backspace", 127: "Del", 9: "Tab", 27: "Esc", 32: "Space",
}


def key_label(code: int) -> str:
    """A key code as the player reads it: ``k``, ``Ctrl+W``, ``Up``."""
    if code in _KEY_LABELS:
        return _KEY_LABELS[code]
    if 1 <= code <= 26:
        return f"Ctrl+{chr(code + 64)}"
    if 32 < code < 127:
        return chr(code)
    return f"key {code}"


def _key_sort(code: int) -> tuple[int, int]:
    # Printable characters first (letters before digits), then control keys, then named keys.
    if 32 < code < 127:
        return (1 if chr(code).isdigit() else 0, code)
    if 1 <= code <= 26:
        return (2, code)
    return (3, code)


def keys_text(codes: frozenset[int]) -> str:
    """Every key of one action, joined: ``k, 8, Up``."""
    return ", ".join(key_label(c) for c in sorted(codes, key=_key_sort)) or "(unbound)"


def first_key(codes: frozenset[int]) -> str:
    """The key the help and hints name for an action (letters first)."""
    return key_label(min(codes, key=_key_sort)) if codes else "(unbound)"


def help_lines(kb: Keybindings) -> list[str]:
    """The help screen's command list, built from ``kb`` (so a rebinding shows up): one
    line for movement, then one per action in ``ACTION_LABELS`` order."""
    letters = " ".join(first_key(getattr(kb, a)) for a in MOVE_ACTIONS)
    lines = [f"Move: {letters}"]
    for action, label in ACTION_LABELS.items():
        if action in MOVE_ACTIONS:
            continue
        lines.append(f"{label}: {keys_text(getattr(kb, action))}")
    lines.append("Save/Load menu: Esc")
    return lines


# Full-width notes under the command list.
HELP_NOTES: tuple[str, ...] = (
    "The Move keys go n s w e nw ne sw se. Walk into a monster to attack.",
    "Trade: walk into a shopkeeper ($); Tab switches buy/sell.",
    "Town: walk into folk to talk, the board (%) for quests, the bank (_).",
    "If your background left you a contact in town (see @), talk to them.",
    "Trainers in towns (fast travel lists them) teach skills for gold.",
)

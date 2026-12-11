"""Player options (``options.json`` in the per-user config folder, ``user_config_dir``).

Options belong to the player, not to a run: they are not part of a save file. The file
is written only when the player changes an option or a tutorial hint is shown for the
first time; a missing or unreadable file means the defaults. An ``options.json`` left in
the working directory by an older version is read when the per-user file doesn't exist
yet; the next write goes to the per-user folder.
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from classes.atomic_io import write_json_atomic
from classes.item import Item

APP_NAME = 'PRogue'


def user_config_dir(platform: str | None = None, environ: Mapping[str, str] | None = None,
                    home: str | None = None) -> str:
    """The per-user folder for PRogue's settings: ``%APPDATA%\\PRogue`` on Windows,
    ``~/Library/Application Support/PRogue`` on macOS, ``$XDG_CONFIG_HOME/progue`` (default
    ``~/.config/progue``) elsewhere."""
    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    home = os.path.expanduser('~') if home is None else home
    if platform == 'win32':
        base = environ.get('APPDATA') or os.path.join(home, 'AppData', 'Roaming')
        return os.path.join(base, APP_NAME)
    if platform == 'darwin':
        return os.path.join(home, 'Library', 'Application Support', APP_NAME)
    base = environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config')
    return os.path.join(base, APP_NAME.lower())


OPTIONS_PATH = os.path.join(user_config_dir(), 'options.json')
# Where versions before the per-user folder kept the file (the working directory).
LEGACY_OPTIONS_PATH = 'options.json'

# Toggles on the options screen: (letter, attribute, label), in screen order.
TOGGLES: tuple[tuple[str, str, str], ...] = (
    ('a', 'auto_pickup_gold', 'Auto-pickup gold'),
    ('b', 'auto_pickup_ammo', 'Auto-pickup ammo'),
    ('c', 'tutorial_hints', 'Tutorial hints'),
    ('d', 'more_prompt', '"More" prompt when messages overflow'),
)


def _empty_seen() -> set[str]:
    return set()


@dataclass
class Options:
    auto_pickup_gold: bool = True
    auto_pickup_ammo: bool = True
    tutorial_hints: bool = True
    more_prompt: bool = True
    # Tutorial hints already shown (each is shown once, across runs).
    seen_hints: set[str] = field(default_factory=_empty_seen)

    def to_dict(self) -> dict[str, Any]:
        return {
            'auto_pickup_gold': self.auto_pickup_gold,
            'auto_pickup_ammo': self.auto_pickup_ammo,
            'tutorial_hints': self.tutorial_hints,
            'more_prompt': self.more_prompt,
            'seen_hints': sorted(self.seen_hints),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Options:
        defaults = cls()
        seen: object = data.get('seen_hints', [])
        return cls(
            auto_pickup_gold=bool(data.get('auto_pickup_gold', defaults.auto_pickup_gold)),
            auto_pickup_ammo=bool(data.get('auto_pickup_ammo', defaults.auto_pickup_ammo)),
            tutorial_hints=bool(data.get('tutorial_hints', defaults.tutorial_hints)),
            more_prompt=bool(data.get('more_prompt', defaults.more_prompt)),
            seen_hints={str(s) for s in seen} if isinstance(seen, list) else set(),  # type: ignore[misc]
        )

    def toggle(self, letter: str) -> str | None:
        """Flip the option on ``letter``; returns its new state as a message, None if no such option."""
        for key, attr, label in TOGGLES:
            if key == letter:
                value = not getattr(self, attr)
                setattr(self, attr, value)
                if attr == 'tutorial_hints' and value:
                    self.seen_hints.clear()  # turning hints back on shows them again
                return f"{label}: {'on' if value else 'off'}."
        return None


def load_options(path: str | None = None) -> Options:
    """The saved options, or the defaults when the file is missing or unreadable. With no
    ``path``, an old ``options.json`` in the working directory stands in for a missing
    per-user file."""
    if path is None:
        path = OPTIONS_PATH
        if not os.path.exists(path) and os.path.exists(LEGACY_OPTIONS_PATH):
            path = LEGACY_OPTIONS_PATH
    try:
        with open(path, 'r') as f:
            data: object = json.load(f)
    except (OSError, ValueError):
        return Options()
    if not isinstance(data, dict):
        return Options()
    return Options.from_dict(data)  # type: ignore[arg-type]


def save_options(options: Options, path: str | None = None) -> bool:
    """Write the options; False (and nothing raised) when the file can't be written."""
    path = OPTIONS_PATH if path is None else path
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        write_json_atomic(path, options.to_dict())
    except OSError:
        return False
    return True


def is_gold(item: Item) -> bool:
    """A pile of coins on the floor (``material_type`` ``gold``). No such item spawns yet:
    kills and quests pay straight into the purse."""
    return item.material_type == 'gold'


def auto_pickup_wanted(item: Item, options: Options) -> bool:
    """Whether stepping onto ``item`` picks it up by itself."""
    if item.is_ammo:
        return options.auto_pickup_ammo
    if is_gold(item):
        return options.auto_pickup_gold
    return False

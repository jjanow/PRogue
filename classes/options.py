"""Player options (``options.json`` in the per-user folder, ``paths.user_data_dir``).

Options belong to the player, not to a run: they are not part of a save file. The file
is written only when the player changes an option or a tutorial hint is shown for the
first time; a missing or unreadable file means the defaults. An ``options.json`` an older
version left in the working directory is moved in by ``paths.import_legacy_files``.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from classes.atomic_io import write_json_atomic
from classes.item import Item
from classes.paths import user_data_dir

OPTIONS_PATH = os.path.join(user_data_dir(), 'options.json')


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
    """The saved options, or the defaults when the file is missing or unreadable."""
    path = OPTIONS_PATH if path is None else path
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
    """A pile of coins on the floor (``material_type`` ``gold``, ``make_gold_pile``); new dungeon
    levels get a few (``floor_gold`` in ``data/game.json``). Kills and quests pay straight
    into the purse."""
    return item.material_type == 'gold'


def auto_pickup_wanted(item: Item, options: Options) -> bool:
    """Whether stepping onto ``item`` picks it up by itself."""
    if item.is_ammo:
        return options.auto_pickup_ammo
    if is_gold(item):
        return options.auto_pickup_gold
    return False

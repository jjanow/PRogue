"""The run's random number generator.

One ``random.Random`` instance (``RNG``) drives every random choice the game makes, so a run
seed reproduces a run. Game code imports this module in place of the standard ``random``::

    from classes import rng as random

and keeps calling ``random.randint(...)``, ``random.choice(...)`` and so on: the module-level
names below are the bound methods of ``RNG``. ``Random`` is the standard class, for annotations
and for private generators seeded from a value (identification's appearance table).

``RNG`` is reseeded in place (``seed``/``setstate``), never replaced, so the aliases stay
bound to it. ``seed(n)`` gives the same stream the standard ``random.seed(n)`` gives. Tests
patch ``classes.rng.<name>`` (or ``<module>.random.<name>``), not ``random.<name>``.
"""

from __future__ import annotations

import random as _random
import zlib
from typing import Any, Optional

Random = _random.Random

RNG: _random.Random = _random.Random()

random = RNG.random
randint = RNG.randint
randrange = RNG.randrange
choice = RNG.choice
choices = RNG.choices
shuffle = RNG.shuffle
sample = RNG.sample
uniform = RNG.uniform
gauss = RNG.gauss
seed = RNG.seed
getstate = RNG.getstate
setstate = RNG.setstate

SEED_LIMIT = 10 ** 9  # new run seeds are below this: at most nine digits to share


def new_seed() -> int:
    """A fresh run seed from the system's entropy; draws nothing from ``RNG``."""
    return _random.SystemRandom().randrange(SEED_LIMIT)


def parse_seed(text: str) -> Optional[int]:
    """The seed the player typed: ``None`` when blank, a number as itself, other text hashed."""
    text = text.strip()
    if not text:
        return None
    if text.isdecimal():
        return int(text)
    return zlib.crc32(text.encode('utf-8'))


def state_to_json(state: Optional[tuple[Any, ...]] = None) -> list[Any]:
    """``RNG``'s state (or ``state``) as JSON-friendly lists."""
    version, internal, gauss_next = state if state is not None else RNG.getstate()
    return [version, list(internal), gauss_next]


def state_from_json(data: list[Any]) -> tuple[Any, ...]:
    """The tuple ``setstate`` takes, from ``state_to_json``'s lists."""
    version, internal, gauss_next = data
    return (version, tuple(internal), gauss_next)

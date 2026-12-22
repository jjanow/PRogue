"""Gameplay scripting for data packs (gameplay API version 1).

A pack lists Python scripts in its manifest (``"scripts": ["scripts/main.py"]``, ``"api": 1``).
Each script defines ``register(api)``, which receives a ``ModAPI`` and registers:

- ``api.item_effect(name, fn, description='')``: a consumable effect. A consumable record whose
  ``effect`` is ``name`` calls ``fn(ctx)`` when the player uses it.
- ``api.spell_effect(name, fn, description='')``: a spell effect. A spell whose ``effect`` is
  ``name`` calls ``fn(ctx)`` once for each creature it reaches (``ctx.target``).
- ``api.on(hook, fn)``: an observer called after every ``item_used`` or ``spell_cast``.

Callbacks get a ``ScriptContext``: the creatures involved as ``Creature`` views, the run's depth
and turn, actions that go through the game's own rules (``damage`` applies resistances, kills are
credited by the game), the run RNG (``randint``, ``random``, ``choice``) and ``state``, a JSON
object scoped to the pack and kept in the save. Hooks run in pack load order, then in
registration order. A callback that raises is reported in the message log with its pack and
hook; its state changes are rolled back and the game goes on.

Scripts run as ordinary Python with the player's permissions: there is no sandbox.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from classes import effects
from classes import rng as random

if TYPE_CHECKING:
    from classes.entity import Entity

API_VERSION = 1
HOOKS = ('item_used', 'spell_cast')
BOOST_STATS = ('strength', 'dexterity', 'constitution', 'intelligence', 'speed', 'charisma', 'defense', 'light')

def chebyshev(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


_NAME_PATTERN = re.compile(r'^[a-z][a-z0-9_]{0,63}$')

Callback = Callable[['ScriptContext'], Any]


class ScriptLoadError(ValueError):
    """A script could not be read, compiled or registered."""


@dataclass(frozen=True)
class Handler:
    pack: str
    name: str
    fn: Callback
    description: str = ''


@dataclass(frozen=True)
class ScriptProblem:
    """A load-time problem or a callback error, attributed to its pack (and hook)."""
    level: str  # 'error' or 'conflict'
    pack: str
    message: str


def _empty_hooks() -> dict[str, list[Handler]]:
    return {hook: [] for hook in HOOKS}


@dataclass
class Registry:
    """Everything the enabled packs' scripts registered, in load order."""
    item_effects: dict[str, Handler] = field(default_factory=lambda: {})
    spell_effects: dict[str, Handler] = field(default_factory=lambda: {})
    hooks: dict[str, list[Handler]] = field(default_factory=_empty_hooks)
    errors: list[str] = field(default_factory=lambda: [])

    def describe(self, effect: str) -> Optional[str]:
        handler = self.item_effects.get(effect) or self.spell_effects.get(effect)
        return handler.description or None if handler is not None else None


class ModAPI:
    """What ``register(api)`` receives: registration for one pack."""

    version = API_VERSION
    hooks = HOOKS

    def __init__(self, pack: str, registry: Registry, builtin_item: Sequence[str],
                 builtin_spell: Sequence[str], problems: list[ScriptProblem]) -> None:
        self.pack = pack
        self._registry = registry
        self._builtin_item = frozenset(builtin_item)
        self._builtin_spell = frozenset(builtin_spell)
        self._problems = problems

    def _effect(self, table: dict[str, Handler], kind: str, builtin: frozenset[str],
                name: str, fn: Callback, description: str) -> None:
        if not isinstance(name, str) or not _NAME_PATTERN.match(name):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise ScriptLoadError(f"{kind} name {name!r} must be lower-case letters, digits and '_'")
        if name in builtin:
            raise ScriptLoadError(f"{kind} {name!r} is a built-in effect")
        if not callable(fn):
            raise ScriptLoadError(f"{kind} {name!r} needs a function")
        old = table.get(name)
        if old is not None and old.pack == self.pack:
            raise ScriptLoadError(f"{kind} {name!r} is registered twice")
        if old is not None:
            self._problems.append(ScriptProblem(
                'conflict', self.pack, f"{kind} {name!r} is registered by {old.pack} and {self.pack}; "
                                       f"{self.pack} wins (later in load order)"))
        table[name] = Handler(self.pack, name, fn, str(description))

    def item_effect(self, name: str, fn: Callback, description: str = '') -> None:
        """A consumable effect called when the player uses an item whose ``effect`` is ``name``."""
        self._effect(self._registry.item_effects, 'item effect', self._builtin_item, name, fn, description)

    def spell_effect(self, name: str, fn: Callback, description: str = '') -> None:
        """A spell effect called for each creature a spell whose ``effect`` is ``name`` reaches."""
        self._effect(self._registry.spell_effects, 'spell effect', self._builtin_spell, name, fn, description)

    def on(self, hook: str, fn: Callback) -> None:
        """Call ``fn(ctx)`` after every ``hook`` (one of ``HOOKS``)."""
        if hook not in HOOKS:
            raise ScriptLoadError(f"unknown hook {hook!r} (known: {', '.join(HOOKS)})")
        if not callable(fn):
            raise ScriptLoadError(f"hook {hook!r} needs a function")
        self._registry.hooks[hook].append(Handler(self.pack, hook, fn))


def run_script(path: Path, api: ModAPI) -> None:
    """Execute one script file in a fresh namespace and call its ``register(api)``."""
    try:
        source = path.read_text(encoding='utf-8')
        code = compile(source, str(path), 'exec')
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as error:
        raise ScriptLoadError(f"{path.name}: {type(error).__name__}: {error}") from error
    namespace: dict[str, Any] = {'__name__': f"progue_mod_{api.pack}", '__file__': str(path)}
    try:
        exec(code, namespace)  # noqa: S102 - pack scripts are trusted like any installed program
    except Exception as error:
        raise ScriptLoadError(f"{path.name}: {type(error).__name__}: {error}") from error
    register = namespace.get('register')
    if not callable(register):
        raise ScriptLoadError(f"{path.name}: defines no register(api) function")
    try:
        register(api)
    except ScriptLoadError as error:
        raise ScriptLoadError(f"{path.name}: {error}") from error
    except Exception as error:
        raise ScriptLoadError(f"{path.name}: register failed: {type(error).__name__}: {error}") from error


def load_scripts(packs: Sequence[tuple[str, Path, Sequence[str]]], builtin_item: Sequence[str],
                 builtin_spell: Sequence[str]) -> tuple[Registry, list[ScriptProblem]]:
    """Run each pack's scripts in load order. ``packs`` holds ``(pack id, root, script paths)``.
    A pack whose script fails has an ``error`` problem, and none of its registrations are kept."""
    registry = Registry()
    problems: list[ScriptProblem] = []
    for pack, root, scripts in packs:
        if not scripts:
            continue
        trial = Registry(dict(registry.item_effects), dict(registry.spell_effects),
                         {hook: list(handlers) for hook, handlers in registry.hooks.items()})
        notes: list[ScriptProblem] = []
        api = ModAPI(pack, trial, builtin_item, builtin_spell, notes)
        try:
            for rel in scripts:
                run_script(root / rel, api)
        except ScriptLoadError as error:
            problems.append(ScriptProblem('error', pack, f"{pack}: script {error}"))
            continue
        problems.extend(notes)
        registry = trial
    return registry, problems


# ----------------------------------------------------------------------
# The registry in use
# ----------------------------------------------------------------------

_active = Registry()


def active() -> Registry:
    return _active


def install(registry: Registry) -> None:
    global _active
    _active = registry


# ----------------------------------------------------------------------
# Callbacks
# ----------------------------------------------------------------------

class Creature:
    """A read-only view of a creature for scripts; change it through ``ScriptContext`` actions."""

    def __init__(self, entity: Entity, player: Optional[Entity]) -> None:
        self._entity = entity
        self._player = player

    @property
    def name(self) -> str:
        return 'you' if self.is_player else self._entity.name

    @property
    def is_player(self) -> bool:
        return self._entity is self._player

    @property
    def x(self) -> int:
        return self._entity.x

    @property
    def y(self) -> int:
        return self._entity.y

    @property
    def health(self) -> int:
        return int(self._entity.health)

    @property
    def max_health(self) -> int:
        return int(self._entity.max_health)

    @property
    def mana(self) -> int:
        return int(self._entity.mana)

    @property
    def alive(self) -> bool:
        return self._entity.health > 0

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Creature) and other._entity is self._entity

    def __hash__(self) -> int:
        return hash(id(self._entity))

    def __repr__(self) -> str:
        return f"Creature({self.name!r}, {self.health}/{self.max_health})"


class ScriptContext:
    """What a callback receives. Only the attributes and methods documented in
    ``docs/modding.md`` are part of API version 1."""

    api_version = API_VERSION

    def __init__(self, game: Any, pack: str, hook: str, *, user: Optional[Entity] = None,
                 target: Optional[Entity] = None, item_name: str = '', effect: str = '',
                 spell_id: str = '', power: int = 0, value: Any = None, duration: Any = None,
                 messages: Optional[list[str]] = None) -> None:
        self._game = game
        self._messages: list[str] = messages if messages is not None else (
            game.messages if game is not None else [])
        self._player: Optional[Entity] = game.player if game is not None else None
        self.pack = pack
        self.hook = hook
        self.item_name = item_name
        self.effect = effect
        self.spell_id = spell_id
        self.power = power
        self.value = value
        self.duration = duration
        self._user = user
        self._target = target
        self.killed: list[Entity] = []
        self._state: dict[str, Any] = _pack_state(game, pack)

    # -- who and where --
    def _view(self, entity: Optional[Entity]) -> Optional[Creature]:
        return Creature(entity, self._player) if entity is not None else None

    @property
    def player(self) -> Optional[Creature]:
        return self._view(self._player)

    @property
    def user(self) -> Optional[Creature]:
        """Whoever used the item or cast the spell."""
        return self._view(self._user)

    @property
    def target(self) -> Optional[Creature]:
        """The creature a spell effect is applied to (``None`` for items)."""
        return self._view(self._target)

    @property
    def depth(self) -> int:
        return int(getattr(self._game, 'dungeon_level', 0) or 0)

    @property
    def turn(self) -> int:
        return int(getattr(self._game, 'turn_count', 0) or 0)

    @property
    def in_town(self) -> bool:
        return bool(getattr(self._game, 'in_town', False))

    @property
    def state(self) -> dict[str, Any]:
        """This pack's saved state: a JSON object (text keys; numbers, text, lists, objects)."""
        return self._state

    def creatures_near(self, x: int, y: int, radius: int, include_player: bool = False) -> list[Creature]:
        """Living creatures within ``radius`` steps of (x, y), nearest first, in a stable order."""
        if self._game is None:
            return []
        found = [e for e in self._game.enemies if e.health > 0 and chebyshev((e.x, e.y), (x, y)) <= radius]
        if include_player and self._player is not None and chebyshev((self._player.x, self._player.y), (x, y)) <= radius:
            found.append(self._player)
        found.sort(key=lambda e: (chebyshev((e.x, e.y), (x, y)), e.y, e.x))
        return [Creature(e, self._player) for e in found]

    # -- randomness (the run RNG, so seeded runs repeat) --
    def random(self) -> float:
        return random.random()

    def randint(self, low: int, high: int) -> int:
        return random.randint(low, high)

    def choice(self, options: Sequence[Any]) -> Any:
        return random.choice(options)

    # -- actions --
    def message(self, text: str) -> None:
        self._messages.append(str(text))

    def _entity(self, creature: Creature) -> Entity:
        if not isinstance(creature, Creature):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError("expected a Creature from this context")
        return creature._entity  # pyright: ignore[reportPrivateUsage]

    def damage(self, creature: Creature, amount: int, damage_type: str = 'magic') -> int:
        """Hurt ``creature`` after its resistances; returns the damage dealt. A kill is credited
        to the player by the game."""
        entity = self._entity(creature)
        if entity.health <= 0:
            return 0
        dealt = entity.resisted(str(damage_type), int(amount)) if amount > 0 else 0
        entity.health -= dealt
        if entity.health <= 0 and entity not in self.killed:
            self.killed.append(entity)
        return int(dealt)

    def heal(self, creature: Creature, amount: int) -> int:
        entity = self._entity(creature)
        before = entity.health
        entity.health = min(entity.max_health, entity.health + max(0, int(amount)))
        return int(entity.health - before)

    def restore_mana(self, creature: Creature, amount: int) -> None:
        self._entity(creature).restore_mana(max(0, int(amount)))

    def poison(self, creature: Creature, damage: int, turns: int) -> bool:
        """Poison ``creature`` (its poison resistance may refuse it); returns whether it took."""
        entity = self._entity(creature)
        if damage <= 0 or not entity.resisted('poison', int(damage)):
            return False
        entity.apply_poison(int(damage), max(1, int(turns)))
        return True

    def cure_poison(self, creature: Creature) -> None:
        self._entity(creature).cure_poison()

    def apply_effect(self, creature: Creature, effect_id: str, turns: Optional[int] = None,
                     magnitude: Optional[float] = None) -> bool:
        """Put a status effect (``effects.json`` ID) on ``creature`` and log it; returns whether it
        took. Omitted values come from the effect's record."""
        self._known_effect(effect_id)
        return effects.inflict(self._entity(creature), effect_id, self._messages,
                               None if turns is None else max(1, int(turns)), magnitude, source=self.pack)

    def has_effect(self, creature: Creature, effect_id: str) -> bool:
        self._known_effect(effect_id)
        return self._entity(creature).has_effect(effect_id)

    def remove_effect(self, creature: Creature, effect_id: str) -> bool:
        """End a status effect now, without a message; returns whether it was active."""
        self._known_effect(effect_id)
        return effects.remove(self._entity(creature), effect_id)

    @staticmethod
    def _known_effect(effect_id: str) -> None:
        if effect_id not in effects.EFFECTS:
            raise ValueError(f"unknown status effect {effect_id!r}")

    def boost(self, creature: Creature, stat: str, amount: int, turns: int) -> None:
        if stat not in BOOST_STATS:
            raise ValueError(f"unknown stat {stat!r} (known: {', '.join(BOOST_STATS)})")
        self._entity(creature).apply_temporary_boost(stat, int(amount), max(1, int(turns)))

    def satiate(self, amount: int) -> None:
        if self._player is not None:
            self._player.satiate(int(amount))


def _pack_state(game: Any, pack: str) -> dict[str, Any]:
    if game is None:
        return {}
    states: dict[str, dict[str, Any]] = game.mod_state
    return states.setdefault(pack, {})


def call(handler: Handler, ctx: ScriptContext) -> bool:
    """Run one callback. On an error the pack's state is put back, the error is reported in the
    message log (naming the pack and hook) and recorded, and ``False`` is returned."""
    label = f"{ctx.hook}:{handler.name}" if handler.name != ctx.hook else ctx.hook
    snapshot = json.dumps(ctx.state)
    try:
        handler.fn(ctx)
    except Exception as error:  # a broken script must never end the run
        return _failed(handler, ctx, label, snapshot, f"{type(error).__name__}: {error}")
    try:
        json.dumps(ctx.state, allow_nan=False)
    except (TypeError, ValueError) as error:
        return _failed(handler, ctx, label, snapshot, f"its state must hold only JSON values ({error})")
    return True


def _failed(handler: Handler, ctx: ScriptContext, label: str, snapshot: str, reason: str) -> bool:
    restored = json.loads(snapshot)
    ctx.state.clear()
    ctx.state.update(restored)
    text = f"[Mod {handler.pack}] {label} failed: {reason}"
    ctx.message(text)
    _active.errors.append(text)
    return False


def run_item_effect(game: Any, effect: str, user: Entity, item_name: str, value: Any,
                    duration: Any) -> ScriptContext:
    handler = _active.item_effects[effect]
    ctx = ScriptContext(game, handler.pack, 'item_effect', user=user, item_name=item_name,
                        effect=effect, value=value, duration=duration)
    call(handler, ctx)
    return ctx


def run_spell_effect(game: Any, effect: str, spell_id: str, caster: Entity, target: Entity,
                     power: int, messages: list[str]) -> ScriptContext:
    handler = _active.spell_effects[effect]
    ctx = ScriptContext(game, handler.pack, 'spell_effect', user=caster, target=target,
                        spell_id=spell_id, effect=effect, power=power, messages=messages)
    call(handler, ctx)
    return ctx


def notify(game: Any, hook: str, *, user: Optional[Entity] = None, item_name: str = '',
           effect: str = '', spell_id: str = '', messages: Optional[list[str]] = None) -> list[Entity]:
    """Call every ``hook`` observer in pack order; returns the creatures they killed."""
    killed: list[Entity] = []
    for handler in list(_active.hooks.get(hook, [])):
        ctx = ScriptContext(game, handler.pack, hook, user=user, item_name=item_name,
                            effect=effect, spell_id=spell_id, messages=messages)
        call(handler, ctx)
        killed.extend(e for e in ctx.killed if e not in killed)
    return killed

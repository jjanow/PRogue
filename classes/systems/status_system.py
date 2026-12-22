from __future__ import annotations

import json
from classes import effects
from classes import rng as random
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from classes.ecs import ActiveEffect
    from classes.entity import Entity

_STATUS_PATH = Path(__file__).parent.parent.parent / "data" / "status.json"


@dataclass(frozen=True)
class HungerState:
    name: str
    min: int
    stat_penalty: int = 0
    faint_chance: float = 0.0
    damage: float = 0.0
    message: str = ""

    @property
    def has_penalty(self) -> bool:
        return self.stat_penalty > 0 or self.faint_chance > 0 or self.damage > 0


def _default_states() -> list[HungerState]:
    return [HungerState("Normal", 0)]


def _default_penalized_stats() -> list[str]:
    return ["strength", "dexterity"]


def _default_starting_food() -> dict[str, int]:
    return {}


@dataclass
class StatusConfig:
    turns_per_point: int = 10
    penalized_stats: list[str] = field(default_factory=_default_penalized_stats)
    food_spawn_chance: float = 0.0
    starting_food: dict[str, int] = field(default_factory=_default_starting_food)
    states: list[HungerState] = field(default_factory=_default_states)
    poison_default_damage: float = 1.0
    poison_default_duration: int = 10


def load_status_config(path: Path = _STATUS_PATH) -> StatusConfig:
    """Load hunger and poison tuning from ``data/status.json``; missing keys use defaults."""
    config = StatusConfig()
    try:
        with open(path, 'r') as f:
            data: dict[str, Any] = json.load(f)
    except (OSError, json.JSONDecodeError):
        return config

    hunger: dict[str, Any] = data.get('hunger', {})
    config.turns_per_point = max(1, int(hunger.get('turns_per_point', config.turns_per_point)))
    config.penalized_stats = list(hunger.get('penalized_stats', config.penalized_stats))
    config.food_spawn_chance = float(hunger.get('food_spawn_chance', config.food_spawn_chance))
    config.starting_food = {str(k): int(v) for k, v in hunger.get('starting_food', {}).items()}
    raw_states: list[dict[str, Any]] = hunger.get('states', [])
    if raw_states:
        config.states = sorted(
            (
                HungerState(
                    name=str(s['name']),
                    min=int(s['min']),
                    stat_penalty=int(s.get('stat_penalty', 0)),
                    faint_chance=float(s.get('faint_chance', 0.0)),
                    damage=float(s.get('damage', 0.0)),
                    message=str(s.get('message', '')),
                )
                for s in raw_states
            ),
            key=lambda s: s.min,
        )

    poison: dict[str, Any] = data.get('poison', {})
    config.poison_default_damage = float(poison.get('default_damage', config.poison_default_damage))
    config.poison_default_duration = int(poison.get('default_duration', config.poison_default_duration))
    return config


STATUS_CONFIG = load_status_config()


def hunger_state(hunger: int, config: StatusConfig = STATUS_CONFIG) -> HungerState:
    """Return the highest hunger state whose ``min`` threshold ``hunger`` has reached."""
    current = config.states[0]
    for state in config.states:
        if hunger >= state.min:
            current = state
    return current


def hunger_stat_penalty(hunger: int, stat: str, config: StatusConfig = STATUS_CONFIG) -> int:
    """Amount subtracted from ``stat`` for the current hunger state."""
    if stat not in config.penalized_stats:
        return 0
    return hunger_state(hunger, config).stat_penalty


@dataclass
class StatusTickResult:
    damage: float = 0.0
    cause: str = ""  # "" | "starvation" | an effect's damage type (the last source to deal damage)
    old_state: str = ""
    new_state: str = ""
    hunger_worsened: bool = False
    new_state_penalized: bool = False
    fainted: bool = False

    def add(self, later: StatusTickResult) -> None:
        """Fold in the result of a later turn that passed in the same action."""
        self.damage += later.damage
        self.cause = later.cause or self.cause
        self.new_state = later.new_state or self.new_state
        self.hunger_worsened = self.hunger_worsened or later.hunger_worsened
        self.new_state_penalized = later.new_state_penalized
        self.fainted = self.fainted or later.fainted

    @property
    def interrupts_rest(self) -> bool:
        """True when status damage was taken, the player fainted, or hunger worsened into a penalised state."""
        if self.damage > 0 or self.fainted:
            return True
        return self.hunger_worsened and self.new_state_penalized


# Share of max health a monster with the ``regenerates`` flag heals each turn (plus 1 HP).
REGEN_PER_TURN = 0.03


class StatusSystem:
    def __init__(self, config: StatusConfig | None = None) -> None:
        self.config = config if config is not None else STATUS_CONFIG

    def update(self, entity: Entity, messages: list[str]) -> StatusTickResult:
        result = StatusTickResult()
        effects.tick_timed(entity, messages, True)
        self._tick_hunger(entity, messages, result)
        damage, cause = effects.tick_periodic(entity, messages, True, self._player_amount)
        if damage:
            result.damage += damage
            result.cause = cause
        return result

    def _magnitude(self, active: ActiveEffect) -> float:
        if active.magnitude > 0:
            return active.magnitude
        return self.config.poison_default_damage if active.id == effects.POISON else 1.0

    def _player_amount(self, entity: Entity, active: ActiveEffect) -> float:
        """Poison without resistance hurts the player by its exact, unrounded strength."""
        if active.id == effects.POISON and not entity.abilities.resistances.get('poison'):
            return self._magnitude(active)
        return self._amount(entity, active)

    def _amount(self, entity: Entity, active: ActiveEffect) -> float:
        damage_type = effects.EFFECTS[active.id].damage
        raw = self._magnitude(active)
        return entity.resisted(damage_type, raw) if damage_type else raw

    def _tick_hunger(self, entity: Entity, messages: list[str], result: StatusTickResult) -> None:
        status = entity.status_comp
        old = hunger_state(status.hunger, self.config)

        status.hunger_ticks += 1
        if status.hunger_ticks >= self.config.turns_per_point:
            status.hunger_ticks = 0
            status.hunger += 1

        new = hunger_state(status.hunger, self.config)
        result.old_state = old.name
        result.new_state = new.name
        result.new_state_penalized = new.has_penalty
        if new.min > old.min:
            result.hunger_worsened = True
            if new.message:
                messages.append(new.message)

        if new.damage > 0:
            entity.health = max(0.0, entity.health - new.damage)
            result.damage += new.damage
            result.cause = "starvation"
            messages.append(f"You are starving! (-{new.damage:g} HP)")

        if new.faint_chance > 0 and random.random() < new.faint_chance:
            result.fainted = True
            messages.append("You faint from hunger!")

    def update_monster(self, monster: Entity, messages: list[str], seen: bool) -> None:
        """A monster's periodic effects (after resistance) and the ``regenerates`` flag, before it acts.

        Messages are only logged when the player can see the monster (``seen``).
        """
        effects.tick_periodic(monster, messages if seen else [], False, self._amount)
        if monster.has_flag('regenerates') and 0 < monster.health < monster.max_health:
            monster.health = min(monster.max_health, monster.health + REGEN_PER_TURN * monster.max_health + 1)

    def end_monster_turn(self, monster: Entity, messages: list[str], seen: bool) -> None:
        """A monster's other effects lose a turn, after everyone has acted."""
        if monster.status_comp.effects or monster.status_comp.broken:
            effects.tick_timed(monster, messages if seen else [], False)

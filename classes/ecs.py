from __future__ import annotations
from collections.abc import Callable
from dataclasses import dataclass, field
from collections import Counter
from fractions import Fraction
from typing import Any, Optional, TypedDict, TYPE_CHECKING

from classes.game_config import GAME_CONFIG

if TYPE_CHECKING:
    from classes.item import Item, Equipment

# Energy required for any entity to take one action.
ACTION_COST = 100


class EquipmentSlot(TypedDict):
    name: str
    item: Optional[Equipment]


class BoostEffect(TypedDict):
    value: float
    duration: int


def _empty_counter() -> Counter[Item]:
    return Counter()


def _empty_equipment_slots() -> dict[str, EquipmentSlot]:
    return {}


def _empty_loot() -> list[Item]:
    return []


def _empty_names() -> list[str]:
    return []


def _no_effects() -> dict[str, ActiveEffect]:
    return {}


@dataclass
class PositionComponent:
    x: int
    y: int


@dataclass
class RenderableComponent:
    char: str


@dataclass
class HealthComponent:
    health: float
    max_health: float


@dataclass
class EnergyComponent:
    energy: float = 0.0
    speed: int = 100


STAT_NAMES = (
    'strength', 'dexterity', 'constitution', 'intelligence',
    'willpower', 'charisma', 'appearance', 'perception',
)


@dataclass
class StatsComponent:
    strength: int = 10
    dexterity: int = 10
    constitution: int = 10
    intelligence: int = 10
    willpower: int = 10
    charisma: int = 10
    appearance: int = 10
    perception: int = 10
    level: int = 1
    xp: int = 0
    xp_to_next_level: int = GAME_CONFIG.xp.first_level
    xp_remainder: Fraction = Fraction(0)
    pending_stat_levels: int = 0
    first_stat_pick: str | None = None


@dataclass
class CombatStatsComponent:
    base_damage: float = 0.0
    base_defense: float = 0.0


@dataclass
class InventoryComponent:
    items: Counter[Item] = field(default_factory=_empty_counter)


@dataclass
class EquipmentComponent:
    slots: dict[str, EquipmentSlot] = field(default_factory=_empty_equipment_slots)


@dataclass
class ManaComponent:
    mana: float = 10.0
    max_mana: float = 10.0
    psi: float = 10.0
    max_psi: float = 10.0
    # Spell ids the player has learned (monsters cast ``AbilitiesComponent.spells``).
    known_spells: list[str] = field(default_factory=_empty_names)


def _no_traits() -> list[str]:
    return []


@dataclass
class CharacterInfoComponent:
    name: str = ""
    race: str = ""
    # The player's character class (data/classes.json); empty for monsters.
    player_class: str = ""
    # IDs in data/backgrounds.json and data/traits.json; empty for monsters and older characters.
    background: str = ""
    traits: list[str] = field(default_factory=_no_traits)
    # The background's contact in town has handed over their gift.
    contact_met: bool = False
    gender: str = ""
    sex: str = ""
    deity: str = "None"
    birth: str = "Unknown"
    month: str = "Unknown"
    day: str = "Unknown"
    age: int = 0


@dataclass
class MoneyComponent:
    money: int = 0


@dataclass
class PlayerTagComponent:
    pass


@dataclass
class AITagComponent:
    behavior: str = "basic"


@dataclass
class LootComponent:
    xp_reward: int = 0
    gold_reward: int = 0
    loot: list[Item] = field(default_factory=_empty_loot)
    # Names of items always dropped on death (e.g. a unique's quest artifact)
    guaranteed_loot: list[str] = field(default_factory=_empty_names)


@dataclass
class ActiveEffect:
    """A status effect on an entity (rules in ``classes/effects.py``). ``fresh``: it began this
    turn and does not lose a turn yet."""
    id: str
    turns: int
    magnitude: float = 0
    source: str = ''
    fresh: bool = False


@dataclass
class StatusEffectsComponent:
    """Active effects by effect ID, in the order they began, and hunger."""
    effects: dict[str, ActiveEffect] = field(default_factory=_no_effects)
    hunger: int = 0
    hunger_ticks: int = 0
    # Effects that damage ended, until the next tick logs it. Not saved.
    broken: list[str] = field(default_factory=_empty_names, compare=False, repr=False)

    def turns(self, effect_id: str) -> int:
        """Turns left of an effect, 0 without it."""
        active = self.effects.get(effect_id)
        return active.turns if active is not None else 0

    def magnitude(self, effect_id: str) -> float:
        active = self.effects.get(effect_id)
        return active.magnitude if active is not None else 0


def _empty_values() -> dict[str, int]:
    return {}


def _empty_progress() -> dict[str, float]:
    return {}


@dataclass
class SkillsComponent:
    """Skill values, 0 to 1000 (``data/skills.json``; rules in ``classes/skill_system.py``).

    ``progress`` is practice toward each skill's next point, ``points`` unspent skill points,
    ``aptitudes`` per-entity ``cost_multiplier`` overrides. Only an entity with ``learns``
    (the player) gains practice and points; monsters keep empty skills. ``lessons`` counts what
    has been learned from this creature, by skill (on the player also from places, by
    ``skill_system.place``); a creature that does not ``teaches`` (summoned) teaches nothing.
    ``books_read`` names the skill books learned from.
    """
    values: dict[str, int] = field(default_factory=_empty_values)
    progress: dict[str, float] = field(default_factory=_empty_progress)
    points: int = 0
    aptitudes: dict[str, float] = field(default_factory=_empty_progress)
    learns: bool = False
    lessons: dict[str, int] = field(default_factory=_empty_values)
    teaches: bool = True
    books_read: set[str] = field(default_factory=lambda: set[str]())


def _empty_events() -> list[Any]:
    return []


def _no_tuning() -> dict[str, tuple[float, float]]:
    return {}


def _empty_counts() -> Counter[str]:
    return Counter()


def _nobody_near() -> int:
    return 0


@dataclass
class PerksComponent:
    """Perks an entity chose at skill milestones (``data/perks.json``; rules in ``classes/perks.py``) and
    its ``mastery`` (``classes/masteries.py``), whose open abilities are in ``chosen`` too.

    ``cooldowns`` are turns left by perk ID, ``announced`` the slots (``"skill:milestone"``) whose
    choice was reported. The rest is not saved: triggers waiting to run, whether they are running,
    the modifiers of the perk attack under way, how often each perk did something, and the sum of
    the skill values when open choices were last looked for, where the last turn ended and how many
    turns in a row ended there, and how to count the monsters next to it (``Game`` sets it for the player).
    """
    chosen: list[str] = field(default_factory=_empty_names)
    cooldowns: dict[str, int] = field(default_factory=_empty_values)
    announced: list[str] = field(default_factory=_empty_names)
    queue: list[Any] = field(default_factory=_empty_events, compare=False, repr=False)
    settling: bool = field(default=False, compare=False, repr=False)
    tuning: dict[str, tuple[float, float]] = field(default_factory=_no_tuning, compare=False, repr=False)
    uses: Counter[str] = field(default_factory=_empty_counts, compare=False, repr=False)
    checked: int = field(default=-1, compare=False, repr=False)
    spot: Optional[tuple[int, int]] = field(default=None, compare=False, repr=False)
    stood: int = field(default=0, compare=False, repr=False)
    mastery: str = ''
    foes_near: Callable[[], int] = field(default=_nobody_near, compare=False, repr=False)


@dataclass
class AIStateComponent:
    state: str = "idle"  # "asleep" | "idle" | "alert" | "fleeing"
    wander_dx: int = 0
    wander_dy: int = 0
    wander_turns_left: int = 0
    # Actions left to flee after a theft; 0 means "flee until healthy" while fleeing.
    flee_turns: int = 0


# Monster ability flags understood by the systems (see AbilitiesComponent.flags).
# ``opens_doors``: opens closed doors (others treat them as walls); ``uses_items``: picks up
# healing potions and armour, drinks and wears them; ``boss``: resists loss of control as uniques do. ``ARCHETYPE_FLAGS`` gives the defaults.
MONSTER_FLAGS = frozenset({'regenerates', 'pack', 'invisible', 'never_sleeps', 'opens_doors', 'uses_items', 'boss'})
# Flags every monster of an archetype gets on top of its own (monster_loader adds them).
ARCHETYPE_FLAGS: dict[str, frozenset[str]] = {
    'humanoid': frozenset({'opens_doors', 'uses_items'}),
    'undead': frozenset({'opens_doors'}),
}
# On-hit effect kinds understood by AISystem (see OnHitEffect.kind).
ON_HIT_KINDS = frozenset({'poison', 'drain', 'steal_gold', 'status'})
# Stats a 'drain' on-hit effect may lower.
DRAINABLE_STATS = frozenset(STAT_NAMES)


def _empty_on_hit() -> list[OnHitEffect]:
    return []


def _empty_resistances() -> dict[str, float]:
    return {}


def _empty_flags() -> set[str]:
    return set()


@dataclass
class RangedAttack:
    """A monster's missile attack: damage roll, reach in tiles and what it shoots."""
    damage_min: int = 1
    damage_max: int = 4
    range: int = 6
    ammo_name: str = "arrow"


@dataclass
class OnHitEffect:
    """Something extra that happens when a monster's melee attack lands.

    ``poison``: ``amount`` damage per turn for ``duration`` turns.
    ``drain``: lowers ``stat`` permanently by ``amount`` (never below 1).
    ``steal_gold``: takes up to ``amount`` gold, then the thief flees.
    ``status``: the effect ``status`` (``data/effects.json``) of magnitude ``amount`` for ``duration`` turns.
    """
    kind: str
    amount: float = 1.0
    duration: int = 0
    stat: str = ""
    chance: float = 1.0
    status: str = ""


@dataclass
class AbilitiesComponent:
    """What a monster can do beyond walking up and hitting (all optional).

    ``flee_below_hp`` is a fraction of max health (0 = never flees).
    ``resistances`` maps a damage type ("physical", "poison", ...) to the fraction
    of that damage ignored: 1.0 is immunity, a negative value a weakness.
    ``spells`` holds spell ids for the magic system.
    """
    ranged: Optional[RangedAttack] = None
    spells: list[str] = field(default_factory=_empty_names)
    on_hit: list[OnHitEffect] = field(default_factory=_empty_on_hit)
    flee_below_hp: float = 0.0
    resistances: dict[str, float] = field(default_factory=_empty_resistances)
    flags: set[str] = field(default_factory=_empty_flags)


def abilities_from_dict(data: dict[str, Any], owner: str = "monster") -> AbilitiesComponent:
    """Build abilities from the monster JSON fields (also the save format); missing keys keep defaults.

    Raises ``ValueError`` naming ``owner`` for an unknown flag or on-hit effect, or a malformed field.
    """
    abilities = AbilitiesComponent()
    ranged = data.get('ranged')
    if ranged is not None:
        damage = ranged.get('damage', {})
        abilities.ranged = RangedAttack(
            damage_min=int(damage.get('min', 1)),
            damage_max=int(damage.get('max', damage.get('min', 4))),
            range=int(ranged.get('range', 6)),
            ammo_name=str(ranged.get('ammo_name', 'arrow')),
        )
        if abilities.ranged.range < 2 or abilities.ranged.damage_max < abilities.ranged.damage_min:
            raise ValueError(f"{owner}: 'ranged' needs range >= 2 and damage max >= min")
    abilities.spells = [str(s) for s in data.get('spells', [])]
    for raw in data.get('on_hit', []):
        kind = raw.get('effect')
        if kind not in ON_HIT_KINDS:
            raise ValueError(f"{owner}: unknown on_hit effect {kind!r}")
        effect = OnHitEffect(
            kind=kind,
            amount=float(raw.get('amount', 1)),
            duration=int(raw.get('duration', 0)),
            stat=str(raw.get('stat', '')),
            chance=float(raw.get('chance', 1.0)),
            status=str(raw.get('status', '')),
        )
        if (kind == 'status') != bool(effect.status):
            raise ValueError(f"{owner}: a 'status' on_hit effect, and only that, needs a 'status' effect ID")
        if kind == 'drain' and effect.stat not in DRAINABLE_STATS:
            raise ValueError(f"{owner}: a 'drain' on_hit effect needs a 'stat' from {sorted(DRAINABLE_STATS)}")
        abilities.on_hit.append(effect)
    abilities.flee_below_hp = float(data.get('flee_below_hp', 0.0))
    if not 0.0 <= abilities.flee_below_hp < 1.0:
        raise ValueError(f"{owner}: 'flee_below_hp' must be a fraction below 1")
    abilities.resistances = {str(k): float(v) for k, v in data.get('resistances', {}).items()}
    flags = {str(f) for f in data.get('flags', [])}
    unknown = flags - MONSTER_FLAGS
    if unknown:
        raise ValueError(f"{owner}: unknown flags {sorted(unknown)}")
    abilities.flags = flags
    return abilities


def abilities_to_dict(abilities: AbilitiesComponent) -> dict[str, Any]:
    """The inverse of ``abilities_from_dict`` (only non-default fields)."""
    data: dict[str, Any] = {}
    if abilities.ranged is not None:
        r = abilities.ranged
        data['ranged'] = {
            'damage': {'min': r.damage_min, 'max': r.damage_max},
            'range': r.range,
            'ammo_name': r.ammo_name,
        }
    if abilities.spells:
        data['spells'] = list(abilities.spells)
    if abilities.on_hit:
        data['on_hit'] = [
            {'effect': e.kind, 'amount': e.amount, 'duration': e.duration, 'stat': e.stat, 'chance': e.chance,
             **({'status': e.status} if e.status else {})}
            for e in abilities.on_hit
        ]
    if abilities.flee_below_hp:
        data['flee_below_hp'] = abilities.flee_below_hp
    if abilities.resistances:
        data['resistances'] = dict(abilities.resistances)
    if abilities.flags:
        data['flags'] = sorted(abilities.flags)
    return data

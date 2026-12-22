"""Perks: a choice between two at 250, 500, 700 and 1000 in a skill, permanent once made.

``data/perks.json`` holds the perks (packs add or replace them in their own ``perks.json``). A slot
(a skill and a milestone) with no perk in the data offers nothing. A choice is pending while the
value is at the milestone and no perk of that slot is chosen; that is worked out from the values,
so nothing about it is saved. A perk is any mix of four parts, all data:

- ``bonuses`` add to the character's own numbers (the keys of ``bonuses.MODIFIERS``, as traits do), so
  combat and the character sheet both count them: ``perk_sources``, one of ``bonuses.PROVIDERS``.
- ``modifiers`` change a number (``MODIFIERS``) where a situation or a target decides: ``modify``.
- ``triggers`` do something (``ACTIONS``) when a named event happens (``EVENTS``).
- ``active`` is used from the abilities menu: a cost, a target, and what it does.

``when`` limits any part to the ``CONDITIONS`` it lists; all must hold. ``cooldown`` is how long an
active perk needs before it can be used again, and in a perk without an active part how long its
triggers stay quiet after one of them ran.

**Events.** Combat and spells call ``emit``, which only checks the conditions and queues the
trigger; ``settle`` runs the queue before monsters act, after each monster's action and at the end
of the turn. So a trigger never runs in the middle of an attack, and it can't undo damage: to
prevent damage use a modifier. While the queue runs nothing new is queued: what a perk does by
trigger never sets off another perk. An active perk's attacks do set off triggers. A dead player's
triggers are dropped.

A mastery's abilities (``classes/masteries.py``) are perks too, kept in ``MASTERED``: from the moment
one opens it is in ``chosen`` with the rest.

Without chosen perks every function here returns at once and draws no random number.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Collection, Generator, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from classes import effects
from classes import rng as random
from classes.bonuses import PROVIDERS, Source, modifier as bonus_kind
from classes.dungeon_themes import ARCHETYPES
from classes.ecs import ACTION_COST
from classes.skill_system import (
    HEAVY_ARMOUR, LIGHT_ARMOUR, SKILL_CONFIG, UNARMED, armour_skill, bargain_factor, is_unaware, skill_names, value,
)
from classes.targeting import chebyshev, enemy_seen

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game
    from classes.item import Item
    from classes.spell_system import Spell

PERKS_PATH = Path(__file__).parent.parent / 'data' / 'perks.json'
# The shop kinds a ``trade`` action may bring (``classes/shop.py`` loads after this module).
SHOP_KINDS = frozenset(str(shop['id']) for shop in json.loads(
    (PERKS_PATH.parent / 'shops.json').read_text(encoding='utf-8'))['shops'])
MILESTONES = (250, 500, 700, 1000)

EVENTS: dict[str, str] = {
    'hit': 'your attack, shot or aimed spell reached a creature (once for each)',
    'evaded': "a creature's melee attack or missile missed you",
    'struck': "a creature's melee attack, missile or spell reached you",
    'cast': 'you finished casting a spell',
    'hurt': 'you lost health to anything',
    'kill': 'a creature died and you got the credit',
    'closes': 'a creature stepped next to you',
    'disarm': 'you disarmed a trap',
    'unlock': 'you picked a lock',
    'arrive': 'you came to a dungeon level',
    'heard': 'you heard a creature arrive out of sight',
    'rested': 'you rested 20 turns or more, until you were fully rested',
    'ate': 'you ate something',
}

MODIFIERS: dict[str, str] = {
    'accuracy': 'attack score of your melee attacks, shots and throws',
    'damage': 'damage of your melee attacks, shots and throws, before armour',
    'pierce': 'share of the armour your attacks ignore (0 to 1)',
    'falloff': 'hit chance a missile loses for each tile of distance',
    'defense': 'your defense against a melee attack or missile',
    'taken': 'damage you take from a hit or a spell, after armour and resistance',
    'spell_power': 'power of your spells',
    'spell_cost': 'mana your spells cost (never below 1)',
    'spell_range': 'range of your aimed spells',
    'notice': 'how many tiles away an idle monster can notice you',
    'natural_healing': 'health each natural healing gives',
    'healing': 'health any potion, spell or perk gives you',
    'affliction': 'turns that poison, burning and bleeding last on you',
    'catch': 'chance that a weapon you throw comes back to your pack (0 to 1)',
    'spell_turns': 'turns your spells last',
    'strike_noise': 'how far the noise of your melee attacks carries',
    'tinkering': 'chance to pick a lock or disarm a trap (0 to 1)',
    'tinkering_time': 'turns it takes to pick a lock or disarm a trap (1, or 0 for none)',
    'sprung': 'chance that a trap goes off when you step on it or fumble it (0 to 1)',
    'trap_range': 'how many tiles away you can notice a hidden trap',
    'hearing': 'chance to hear a creature that arrives out of sight (0 to 1)',
    'control': 'turns that a loss of control (stun, fear, roots, ...) lasts on you',
    'buying': 'what you pay for goods, services and lessons',
    'selling': 'what shops pay you (never more than they could ask for the same goods)',
    'unknown_sale': 'share of its price that shops pay for an unidentified item (0 to 1)',
    'credit': 'gold you may owe to shops and trainers',
    'stock': 'how many more goods a shop has when it is stocked',
    'stock_worth': 'the most a piece of random stock may be worth',
    'dungeon_shop': 'chance that a shop room in a dungeon has a keeper (0 to 1)',
    'dungeon_markup': 'price of goods in a dungeon, as a multiple of the town price',
    'gold_found': 'gold you pick up or take from the dead',
    'loot': 'chance that a creature you kill drops something it carries (0 to 1)',
    'appraise': 'how many tiles away you know an item your Item Lore could tell by touch',
    'curse_hold': 'whether a cursed item stays on you and hides its curse (1, or 0 for no)',
    'spare_item': 'chance that a potion or scroll you use is not used up (0 to 1)',
    'forage': 'chance to find food on a travel step (0 to 1)',
    'camp': 'chance that a wandering monster comes while you rest (0 to 1)',
}

# The least share of a hit or spell that all of a character's perks together leave (none could end near 0).
LEAST_TAKEN = 0.25

TARGETS = ('self', 'foe', 'tile')
HANDS = {'main': (False,), 'off': (True,), 'both': (False, True)}  # is it the off hand's blow?
# Whom an action reaches: the event's or active's creature, you, monsters next to you, those next
# to the target, or those in sight.
RECIPIENTS = frozenset({'target', 'self', 'adjacent', 'around', 'sight'})
# When the borg uses an active perk (``Borg.use_perks``).
BORG_USES = frozenset({'strike', 'crowd', 'guard', 'escape', 'heal', 'recover', 'cast'})


def _no_entities() -> list[Entity]:
    return []


@dataclass
class Moment:
    """What is happening while a modifier or trigger is looked up. ``attack`` is ``melee``,
    ``ranged`` or ``spell``; ``skill`` the skill the attack or spell trains."""
    attack: str = ''
    skill: str = ''
    target: Optional[Entity] = None
    distance: int = 1
    unaware: bool = False
    offhand: bool = False
    killed: bool = False
    spell: Optional[Spell] = None
    power: int = 0
    targets: list[Entity] = field(default_factory=_no_entities)


# ----------------------------------------------------------------------
# Conditions
# ----------------------------------------------------------------------

def _share(entity: Optional[Entity]) -> float:
    return entity.health / entity.max_health if entity is not None and entity.max_health > 0 else 1.0


def apart(one: Entity, other: Entity) -> int:
    return chebyshev((one.x, one.y), (other.x, other.y))


def _wields(owner: Entity, skill: str) -> bool:
    if skill == UNARMED:
        return owner.melee_weapon is None
    return any(slot['name'] in ('weapon', 'missile weapon') and slot['item'] is not None
               and slot['item'].skill == skill for slot in owner.equipment.values())


def _moved(owner: Entity) -> bool:
    """True if the owner is not where its last turn ended."""
    return owner.perks.spot not in (None, (owner.x, owner.y))


def _stood(owner: Entity) -> int:
    """Turns in a row on this tile, the one under way included; 0 in a turn the owner moved."""
    return 0 if _moved(owner) else owner.perks.stood + 1


def _hindered(entity: Optional[Entity]) -> bool:
    return entity is not None and (entity.ai_state.state == 'asleep' or any(
        effects.EFFECTS[e].control or effects.EFFECTS[e].speed_factor < 1 for e in entity.status_comp.effects))


def _kind(creature: Entity) -> str:
    """The archetype of a creature, '' for one the data doesn't know."""
    from classes.monster_loader import find_template
    template = find_template(creature.name)
    return template.archetype if template is not None else ''


@dataclass(frozen=True)
class Condition:
    kind: type  # of the value in the data: str, bool or float
    test: Callable[[Entity, Moment, Any], bool]
    text: str


CONDITIONS: dict[str, Condition] = {
    'attack': Condition(str, lambda o, m, v: m.attack == v, '`melee`, `ranged` or `spell`'),
    'skill': Condition(str, lambda o, m, v: m.skill == v, 'the attack or spell uses this skill'),
    'wields': Condition(str, lambda o, m, v: _wields(o, v), 'you wield a weapon of this skill (`Unarmed`: no melee weapon)'),
    'shield': Condition(bool, lambda o, m, v: (o.worn_shield is not None) == v, 'you wear a shield'),
    'light_armour': Condition(bool, lambda o, m, v: (armour_skill(o) == LIGHT_ARMOUR) == v, 'you wear light body armour'),
    'heavy_armour': Condition(bool, lambda o, m, v: (armour_skill(o) == HEAVY_ARMOUR) == v, 'you wear heavy body armour'),
    'moved': Condition(bool, lambda o, m, v: _moved(o) == v,
                       'you moved this turn (for what monsters do; on your own next turn it is over)'),
    'still': Condition(float, lambda o, m, v: _stood(o) >= v,
                       'you have been on this tile for at least this many turns, the one under way included'),
    'two_weapons': Condition(bool, lambda o, m, v: (o.melee_weapon is not None and o.offhand_weapon is not None) == v,
                             'you wield a melee weapon in each hand'),
    'offhand': Condition(bool, lambda o, m, v: m.offhand == v, 'the blow came from your off hand'),
    'spell': Condition(str, lambda o, m, v: m.spell is not None and m.spell.effect == v,
                       "the spell has this `effect` (`heal`, `ward`, `teleport`, ...)"),
    'unaware': Condition(bool, lambda o, m, v: m.unaware == v, 'the target was asleep or unaware'),
    'killed': Condition(bool, lambda o, m, v: m.killed == v, 'the hit killed the target'),
    'target_above': Condition(float, lambda o, m, v: m.target is not None and _share(m.target) >= v,
                              "the target has at least this share of its health"),
    'target_below': Condition(float, lambda o, m, v: m.target is not None and _share(m.target) < v,
                              "the target has less than this share of its health"),
    'self_below': Condition(float, lambda o, m, v: _share(o) < v, 'you have less than this share of your health'),
    'mana_above': Condition(float, lambda o, m, v: o.mana >= v * o.max_mana, 'you have at least this share of your mana'),
    'within': Condition(float, lambda o, m, v: m.distance <= v, 'the target is at most this many tiles away'),
    'target_has': Condition(str, lambda o, m, v: m.target is not None and m.target.has_effect(v),
                            'this status effect is on the target (or on the creature that attacks you)'),
    'target_hindered': Condition(bool, lambda o, m, v: _hindered(m.target) == v,
                                 'the target is asleep, slowed or under a loss of control (stunned, afraid, held, ...)'),
    'target_kind': Condition(str, lambda o, m, v: m.target is not None and _kind(m.target) == v,
                             'the creature is of this kind (`animal`, `undead`, ...: `archetype` in `data/monsters/`)'),
    'target_size': Condition(float, lambda o, m, v: m.target is not None and m.target.max_health >= v * o.max_health,
                             'the full health of the creature is at least this share of yours'),
    'self_has': Condition(str, lambda o, m, v: o.has_effect(v), 'this status effect is on you'),
    'self_lacks': Condition(str, lambda o, m, v: not o.has_effect(v), 'this status effect is not on you'),
    'foes_at_least': Condition(float, lambda o, m, v: o.perks.foes_near() >= v,
                               'at least this many monsters are next to you'),
    'foes_at_most': Condition(float, lambda o, m, v: o.perks.foes_near() <= v,
                              'at most this many monsters are next to you'),
}


# Conditions a bonus may have: they look at the character alone, at any time.
LASTING = frozenset({'wields', 'shield', 'light_armour', 'heavy_armour', 'two_weapons', 'moved', 'still', 'self_below',
                     'mana_above', 'self_has', 'self_lacks', 'foes_at_least', 'foes_at_most'})


def matches(when: dict[str, Any], owner: Entity, moment: Moment) -> bool:
    return all(CONDITIONS[key].test(owner, moment, wanted) for key, wanted in when.items())


# ----------------------------------------------------------------------
# Records
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class Modifier:
    name: str
    add: float
    factor: float
    when: dict[str, Any]


@dataclass(frozen=True)
class Bonus:
    add: dict[str, float]
    when: dict[str, Any]


@dataclass(frozen=True)
class Trigger:
    on: str
    chance: float
    when: dict[str, Any]
    do: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class Active:
    energy: int
    mana: int
    target: str
    range: int
    peaceful: bool
    when: dict[str, Any]
    do: tuple[dict[str, Any], ...]
    borg: str


@dataclass(frozen=True)
class Perk:
    id: str
    name: str
    skill: str
    milestone: int
    description: str
    text: str
    cooldown: int
    bonuses: tuple[Bonus, ...]
    modifiers: tuple[Modifier, ...]
    triggers: tuple[Trigger, ...]
    active: Optional[Active]
    # The mastery it belongs to. Then ``skill`` is empty and ``milestone`` what both its skills need.
    mastery: str = ''

    @property
    def slot(self) -> str:
        return slot_key(self.skill, self.milestone) if not self.mastery else f"{self.mastery}/{self.id}"

    def actions(self) -> Iterator[dict[str, Any]]:
        for trigger in self.triggers:
            yield from trigger.do
        if self.active is not None:
            yield from self.active.do


def slot_key(skill: str, milestone: int) -> str:
    return f"{skill}:{milestone}"


def _check_keys(where: str, data: dict[str, Any], allowed: Collection[str]) -> None:
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ValueError(f"{where}: unknown keys {unknown}")


def _is_number(raw: Any) -> bool:
    return isinstance(raw, (int, float)) and not isinstance(raw, bool)


def _parse_when(where: str, raw: dict[str, Any]) -> dict[str, Any]:
    _check_keys(f"{where} when", raw, frozenset(CONDITIONS))
    for key, wanted in raw.items():
        kind = CONDITIONS[key].kind
        if not (_is_number(wanted) if kind is float else isinstance(wanted, kind)):
            raise ValueError(f"{where}: condition {key!r} needs a {'number' if kind is float else kind.__name__}")
        if key in ('skill', 'wields') and wanted not in SKILL_CONFIG.skills:
            raise ValueError(f"{where}: unknown skill {wanted!r}")
        if key == 'target_kind' and wanted not in ARCHETYPES:
            raise ValueError(f"{where}: target_kind must be one of {sorted(ARCHETYPES)}")
    return dict(raw)


def _parse_actions(where: str, raw: Sequence[dict[str, Any]], aimed: bool) -> tuple[dict[str, Any], ...]:
    if not raw:
        raise ValueError(f"{where}: 'do' must list at least one action")
    for action in raw:
        kind = str(action.get('do'))
        if kind not in ACTIONS:
            raise ValueError(f"{where}: unknown action {kind!r} (known: {sorted(ACTIONS)})")
        spec = ACTIONS[kind]
        _check_keys(f"{where} {kind}", action, {'do', *spec.params})
        missing = sorted(spec.required - set(action))
        if missing:
            raise ValueError(f"{where} {kind}: needs {missing}")
        to = action.get('to', spec.to)
        if to and to not in RECIPIENTS:
            raise ValueError(f"{where} {kind}: 'to' must be one of {sorted(RECIPIENTS)}")
        if to in ('target', 'around') and not aimed:
            raise ValueError(f"{where} {kind}: nothing is aimed at, so 'to' can't be {to!r}")
        if action.get('hand', 'main') not in HANDS:
            raise ValueError(f"{where} {kind}: hand must be one of {sorted(HANDS)}")
        if 'shop' in action and action['shop'] not in SHOP_KINDS:
            raise ValueError(f"{where} {kind}: shop must be one of {sorted(SHOP_KINDS)}")
        for key in ('count', 'accuracy', 'damage', 'pierce', 'amount', 'share', 'turns', 'magnitude', 'per_level',
                    'power', 'range', 'max', 'tiles'):
            if key in action and not _is_number(action[key]):
                raise ValueError(f"{where} {kind}: {key} must be a number")
    return tuple(dict(action) for action in raw)


def parse_perk(data: dict[str, Any], mastery: str = '') -> Perk:
    """One perk from its JSON record; ``ValueError`` for anything unknown or missing. An ability of
    a ``mastery`` has ``at`` instead of ``skill`` and ``milestone``."""
    perk_id = str(data['id'])
    where = f"Perk {perk_id!r}"
    place = ('at',) if mastery else ('skill', 'milestone')
    _check_keys(where, data, ('id', 'name', *place, 'description', 'text', 'cooldown', 'bonuses',
                              'modifiers', 'triggers', 'active'))
    skill, milestone = ('', int(data['at'])) if mastery else (str(data['skill']), int(data['milestone']))
    if not mastery and skill not in SKILL_CONFIG.skills:
        raise ValueError(f"{where}: unknown skill {skill!r}")
    if not mastery and milestone not in MILESTONES:
        raise ValueError(f"{where}: milestone must be one of {list(MILESTONES)}")
    bonuses: list[Bonus] = []
    for raw in data.get('bonuses', []):
        _check_keys(where, raw, ('add', 'when'))
        when = _parse_when(where, raw.get('when', {}))
        if set(when) - LASTING:
            raise ValueError(f"{where}: a bonus may only depend on {sorted(LASTING)}")
        for key, amount in raw['add'].items():
            if not _is_number(amount) or bonus_kind(key).whole and not bonus_kind(key).share and amount != int(amount):
                raise ValueError(f"{where}: {key} needs a {'whole ' if bonus_kind(key).whole else ''}number")
        bonuses.append(Bonus(dict(raw['add']), when))
    modifiers: list[Modifier] = []
    for raw in data.get('modifiers', []):
        _check_keys(where, raw, ('modify', 'add', 'factor', 'when'))
        if raw.get('modify') not in MODIFIERS:
            raise ValueError(f"{where}: unknown modifier {raw.get('modify')!r} (known: {sorted(MODIFIERS)})")
        if not all(_is_number(raw.get(key, 0)) for key in ('add', 'factor')):
            raise ValueError(f"{where}: add and factor must be numbers")
        modifiers.append(Modifier(str(raw['modify']), float(raw.get('add', 0)), float(raw.get('factor', 1)),
                                  _parse_when(where, raw.get('when', {}))))
    triggers: list[Trigger] = []
    for raw in data.get('triggers', []):
        _check_keys(where, raw, ('on', 'chance', 'when', 'do'))
        if raw.get('on') not in EVENTS:
            raise ValueError(f"{where}: unknown event {raw.get('on')!r} (known: {sorted(EVENTS)})")
        aimed = raw['on'] in ('hit', 'evaded', 'struck', 'kill', 'closes')
        triggers.append(Trigger(str(raw['on']), float(raw.get('chance', 1)), _parse_when(where, raw.get('when', {})),
                                _parse_actions(where, raw.get('do', []), aimed)))
    cooldown = int(data.get('cooldown', 0))
    active: Optional[Active] = None
    if data.get('active') is not None:
        raw = data['active']
        _check_keys(where, raw, ('energy', 'mana', 'target', 'range', 'peaceful', 'when', 'do', 'borg'))
        target = str(raw.get('target', 'self'))
        active = Active(int(raw.get('energy', ACTION_COST)), int(raw.get('mana', 0)), target, int(raw.get('range', 0)),
                        bool(raw.get('peaceful', False)), _parse_when(where, raw.get('when', {})),
                        _parse_actions(where, raw.get('do', []), target == 'foe'), str(raw.get('borg', '')))
        if target not in TARGETS:
            raise ValueError(f"{where}: target must be one of {list(TARGETS)}")
        if target != 'self' and active.range < 1:
            raise ValueError(f"{where}: an aimed perk needs a range of at least 1")
        if active.energy < 0 or active.energy % ACTION_COST or active.mana < 0:
            raise ValueError(f"{where}: energy is a multiple of {ACTION_COST} (one turn), mana at least 0")
        if cooldown < 1:
            raise ValueError(f"{where}: an active perk needs a cooldown")
        if active.borg and active.borg not in BORG_USES:
            raise ValueError(f"{where}: borg must be one of {sorted(BORG_USES)}")
        moves_to_tile = any(action['do'] == 'blink' for action in active.do)
        if moves_to_tile != (target == 'tile'):
            raise ValueError(f"{where}: a 'tile' target and the 'blink' action go together")
    if not (bonuses or modifiers or triggers or active):
        raise ValueError(f"{where}: needs bonuses, modifiers, triggers or active")
    return Perk(perk_id, str(data['name']), skill, milestone, str(data['description']), str(data.get('text', '')),
                cooldown, tuple(bonuses), tuple(modifiers), tuple(triggers), active, mastery)


def status_ids(perk: Perk) -> set[str]:
    """The status effects a perk names (they must exist)."""
    found: set[str] = set()
    for action in perk.actions():
        if 'status' in action:
            found.add(str(action['status']))
        found.update(str(e) for e in action.get('effects', []))
    whens = [b.when for b in perk.bonuses] + [m.when for m in perk.modifiers] + [t.when for t in perk.triggers]
    if perk.active is not None:
        whens.append(perk.active.when)
    found.update(str(when[key]) for when in whens for key in ('self_has', 'self_lacks', 'target_has') if key in when)
    return found


def perks_from_records(raw: Sequence[dict[str, Any]], statuses: Optional[set[str]] = None,
                       mastery: str = '') -> dict[str, Perk]:
    """Perks (or the abilities of a ``mastery``) by ID in data order. ``statuses`` are the known
    effect IDs (default: those loaded)."""
    known = set(effects.EFFECTS) if statuses is None else statuses
    perks: dict[str, Perk] = {}
    for entry in raw:
        perk = parse_perk(entry, mastery)
        if perk.id in perks:
            raise ValueError(f"perk ID {perk.id!r} is used twice")
        missing = sorted(status_ids(perk) - known)
        if missing:
            raise ValueError(f"Perk {perk.id!r}: unknown status effects {missing}")
        perks[perk.id] = perk
    return perks


def load_perks(path: Path = PERKS_PATH) -> dict[str, Perk]:
    with open(path, 'r', encoding='utf-8') as f:
        return perks_from_records(json.load(f))


# ----------------------------------------------------------------------
# Choosing
# ----------------------------------------------------------------------

def options(skill: str, milestone: int) -> list[Perk]:
    return [p for p in PERKS.values() if p.skill == skill and p.milestone == milestone]


def find(perk_id: str) -> Optional[Perk]:
    return PERKS.get(perk_id) or MASTERED.get(perk_id)


def owned(entity: Entity) -> list[Perk]:
    """The entity's perks and its mastery's abilities, in the order it got them."""
    return [perk for perk_id in entity.perks.chosen if (perk := find(perk_id)) is not None]


def pending(entity: Entity) -> list[tuple[str, int]]:
    """The slots waiting for a choice: skills in screen order, lower milestones first."""
    if not entity.skills.learns:
        return []
    taken = {perk.slot for perk in owned(entity)}
    offered = {perk.slot for perk in PERKS.values()} - taken
    return [(skill, milestone) for skill in skill_names() for milestone in MILESTONES
            if value(entity, skill) >= milestone and slot_key(skill, milestone) in offered]


def choose(entity: Entity, perk_id: str) -> bool:
    """Take a perk for good; False unless its slot is pending."""
    perk = PERKS.get(perk_id)
    if perk is None or (perk.skill, perk.milestone) not in pending(entity):
        return False
    entity.perks.chosen.append(perk_id)
    return True


def announce(entity: Entity, messages: list[str], key: str) -> None:
    """One line for each choice that opened since the last call (``key`` opens the skill screen).
    Called every turn, so it looks again only after a value changed."""
    total = sum(entity.skills.values.values())
    if total == entity.perks.checked:
        return
    entity.perks.checked = total
    for skill, milestone in pending(entity):
        slot = slot_key(skill, milestone)
        if slot not in entity.perks.announced:
            entity.perks.announced.append(slot)
            messages.append(f"Your {skill} skill has reached {milestone}: choose a perk on the skill screen ({key}).")


def perks_to_dict(entity: Entity) -> dict[str, Any]:
    p = entity.perks
    return {'chosen': list(p.chosen), 'cooldowns': dict(p.cooldowns), 'announced': list(p.announced),
            'mastery': p.mastery}


def perks_from_dict(entity: Entity, data: dict[str, Any]) -> None:
    """Restore ``perks_to_dict`` output. A perk no longer in the data is dropped and its choice
    opens again; so is a second perk of one slot. The same goes for a mastery and its abilities."""
    p = entity.perks
    mastery = str(data.get('mastery', ''))
    p.mastery = mastery if any(ability.mastery == mastery for ability in MASTERED.values()) else ''
    p.chosen, p.cooldowns, p.announced = [], {}, [str(s) for s in data.get('announced', [])]
    p.queue, p.settling, p.tuning, p.checked = [], False, {}, -1
    p.spot, p.stood = None, 0
    slots: set[str] = set()
    for perk_id in data.get('chosen', []):
        perk = find(str(perk_id))
        if perk is not None and perk.slot not in slots and perk.mastery in ('', p.mastery):
            slots.add(perk.slot)
            p.chosen.append(perk.id)
    p.cooldowns = {str(k): int(v) for k, v in dict(data.get('cooldowns', {})).items() if k in p.chosen}


# ----------------------------------------------------------------------
# Modifiers
# ----------------------------------------------------------------------

def perk_sources(entity: Entity, key: str) -> list[Source]:
    """What the entity's perks add to one of its numbers (a ``bonuses.PROVIDERS`` function)."""
    if not entity.perks.chosen:
        return []
    return [(perk.name, bonus.add[key]) for perk in owned(entity) for bonus in perk.bonuses
            if key in bonus.add and matches(bonus.when, entity, Moment())]


PROVIDERS.append(perk_sources)


def contributions(entity: Entity, name: str, moment: Moment) -> list[tuple[Perk, Modifier]]:
    """The perks that change ``name`` now, and how."""
    return [(perk, m) for perk in owned(entity) for m in perk.modifiers
            if m.name == name and matches(m.when, entity, moment)]


def modify(entity: Entity, name: str, base: float, moment: Optional[Moment] = None) -> float:
    """``base`` after the entity's perks: every ``add`` first, then every ``factor``."""
    component = entity.perks
    if not component.chosen and not component.tuning:
        return base
    add, factor = component.tuning.get(name, (0.0, 1.0))
    for perk, m in contributions(entity, name, moment or Moment()):
        add += m.add
        factor *= m.factor
        component.uses[perk.id] += 1
    return (base + add) * factor


def bargain(entity: Entity) -> float:
    """Multiplier on what the entity pays, from its Bartering and its perks."""
    return modify(entity, 'buying', bargain_factor(entity))


def dungeon_markup(entity: Entity, markup: float) -> float:
    """What traders in a dungeon ask of the entity, as a multiple of the town price: never less than that."""
    return max(1.0, modify(entity, 'dungeon_markup', markup))


def tinkering(entity: Entity, chance: float) -> float:
    """The chance to pick a lock or disarm a trap, after the entity's perks."""
    return min(1.0, modify(entity, 'tinkering', chance))


def tinkered(game: Game) -> None:
    """The player worked at a lock or a trap: a turn passes, unless a perk spares it."""
    if modify(game.player, 'tinkering_time', 1) > 0:
        game.process_turn()
    else:
        settle(game)


def armor_against(attacker: Entity, defender: Entity, attack: Moment) -> int:
    """The defender's armour that counts against an attack (less what it pierces)."""
    armor = defender.armor
    pierced = modify(attacker, 'pierce', 0, attack)
    return armor if not pierced else round(armor * (1 - min(1.0, pierced)))


def damage_taken(defender: Entity, dealt: int, against: Moment) -> int:
    """``dealt`` damage after the defender's perks: at least 1 if any was dealt, and never under
    ``LEAST_TAKEN`` of it, however many perks add up."""
    if dealt <= 0 or not defender.perks.chosen:
        return dealt
    return max(1, round(max(LEAST_TAKEN * dealt, modify(defender, 'taken', dealt, against))))


def healed(entity: Entity, amount: float) -> float:
    """What a potion, spell or perk that restores ``amount`` health gives ``entity``."""
    return round(modify(entity, 'healing', amount)) if entity.perks.chosen else amount


@contextmanager
def _tuned(entity: Entity, action: dict[str, Any]) -> Generator[None]:
    """The modifiers of one perk attack, for as long as it lasts."""
    entity.perks.tuning = {
        'accuracy': (float(action.get('accuracy', 0)), 1.0),
        'damage': (0.0, float(action.get('damage', 1))),
        'pierce': (float(action.get('pierce', 0)), 1.0),
    }
    try:
        yield
    finally:
        entity.perks.tuning = {}


# ----------------------------------------------------------------------
# Events
# ----------------------------------------------------------------------

def emit(entity: Entity, event: str, moment: Optional[Moment] = None) -> None:
    """Queue the entity's triggers for ``event`` whose conditions hold now."""
    component = entity.perks
    if not component.chosen or component.settling:
        return
    now = moment or Moment()
    for perk in owned(entity):
        for trigger in perk.triggers:
            if trigger.on == event and matches(trigger.when, entity, now):
                component.queue.append((perk, trigger, now))


def settle(game: Game) -> None:
    """Run the queued triggers of the player."""
    player = game.player
    component = player.perks
    if not component.queue:
        return
    component.settling = True
    try:
        while component.queue and player.health > 0 and not game.game_over:
            perk, trigger, moment = component.queue.pop(0)
            if perk.active is None and component.cooldowns.get(perk.id):
                continue
            if 'self_has' in trigger.when and not player.has_effect(trigger.when['self_has']):
                continue  # an earlier trigger used it up: a charge goes into one blow, not two
            if trigger.chance < 1 and random.random() >= trigger.chance:
                continue
            if _run(game, perk, trigger.do, moment):
                component.uses[perk.id] += 1
                if perk.active is None:
                    _start_cooldown(player, perk)
    finally:
        component.queue.clear()
        component.settling = False


def tick(game: Game) -> None:
    """One turn passed: cooldowns count down, and where it ended is noted."""
    player = game.player
    player.perks.spot, player.perks.stood = (player.x, player.y), _stood(player)
    cooldowns = player.perks.cooldowns
    for perk_id in list(cooldowns):
        cooldowns[perk_id] -= 1
        if cooldowns[perk_id] <= 0:
            del cooldowns[perk_id]


def _start_cooldown(player: Entity, perk: Perk) -> None:
    if perk.cooldown:
        player.perks.cooldowns[perk.id] = perk.cooldown


def _held_back(player: Entity, action: dict[str, Any]) -> bool:
    """True if an effect (stunned, afraid) keeps the player from an attack, on the monsters' turn too."""
    return action['do'] in ('attack', 'shoot', 'throw') and any(
        effects.blocker(player, kind) is not None for kind in ('act', ACTIONS[action['do']].needs))


def _run(game: Game, perk: Perk, actions: Sequence[dict[str, Any]], moment: Moment) -> bool:
    """Do the actions in order; True if any did something. The perk's text comes first."""
    ready = [a for a in actions if ACTIONS[a['do']].possible(game, a, moment) and not _held_back(game.player, a)]
    if not ready:
        return False
    if perk.text:
        name = moment.target.name if moment.target is not None else 'nobody'
        game.messages.append(perk.text.format(name=name))
    for action in ready:
        if game.player.health <= 0 or game.game_over:
            break
        ACTIONS[action['do']].run(game, action, moment)
    return True


# ----------------------------------------------------------------------
# Actions
# ----------------------------------------------------------------------

def _alive(game: Game, entity: Optional[Entity]) -> bool:
    return entity is not None and entity.health > 0 and entity in game.enemies


def _near(game: Game, x: int, y: int) -> list[Entity]:
    return [e for e in game.enemies if e.health > 0 and chebyshev((x, y), (e.x, e.y)) <= 1]


def recipients(game: Game, action: dict[str, Any], moment: Moment) -> list[Entity]:
    """The living creatures an action reaches (``to``)."""
    player = game.player
    to = action.get('to', ACTIONS[action['do']].to)
    if to == 'self':
        return [player]
    if to == 'adjacent':
        return _near(game, player.x, player.y)
    if to == 'sight':
        reach = action.get('range', 99)
        here = (player.x, player.y)
        found = [e for e in game.seen_enemies() if e.health > 0 and chebyshev(here, (e.x, e.y)) <= reach]
        return sorted(found, key=lambda e: chebyshev(here, (e.x, e.y)))
    target = moment.target
    if target is None:
        return []
    if to == 'around':
        return [e for e in _near(game, target.x, target.y) if e is not target]
    return [target] if _alive(game, target) else []


def _attack(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Melee attacks with the main weapon, the off-hand one or both (``hand``) on creatures next to
    you, or up to ``range`` tiles away; with ``max`` on that many of them at most."""
    player = game.player
    reach = int(action.get('range', 1))
    targets = [e for e in recipients(game, action, moment) if apart(player, e) <= reach][:int(action.get('max', 99))]
    game.emit_noise(player.x, player.y, max((strike_noise(player, e) for e in targets), default=0))
    hands = [offhand for offhand in HANDS[action.get('hand', 'main')] if not offhand or player.offhand_weapon is not None]
    for target in targets:
        for offhand in hands * int(action.get('count', 1)):
            if not _alive(game, target):
                break
            before = target.health
            with _tuned(player, action):
                defeated = game.combat_system.combat(player, target, game.messages, offhand)
            if defeated:
                game.credit_kill(target)
            elif target.health < before:
                _on_hit(game, action, target)


def strike_noise(attacker: Entity, target: Entity) -> float:
    """The noise of a melee attack of the player's on ``target``."""
    from classes.systems.ai_system import COMBAT_NOISE
    return modify(attacker, 'strike_noise', COMBAT_NOISE, Moment('melee', target=target, unaware=is_unaware(target)))


def _on_hit(game: Game, action: dict[str, Any], target: Entity) -> None:
    """The status effect a perk attack carries (``status``, ``turns``, ``magnitude``), once it hit."""
    if 'status' in action:
        effects.inflict(target, str(action['status']), game.messages, action.get('turns'), action.get('magnitude'),
                        source=game.player.name)


def _shoot(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Shots with the missile weapon or throws from the pack, for as long as there is something to send."""
    send = game.throw_weapon if action['do'] == 'throw' else game.shoot
    for target in _shootable(game, action, moment)[:int(action.get('max', 99))]:
        for _ in range(int(action.get('count', 1))):
            if not _alive(game, target):
                break
            before = target.health
            with _tuned(game.player, action):
                if not send(target.x, target.y):
                    return
            if target.health < before and _alive(game, target):
                _on_hit(game, action, target)


def _shootable(game: Game, action: dict[str, Any], moment: Moment) -> list[Entity]:
    """The creatures an action reaches that a missile would: in range, with nothing in front."""
    reach = missile_reach(game, action)
    return [e for e in recipients(game, action, moment) if clear_line(game, e, reach)] if reach else []


def missile_reach(game: Game, action: dict[str, Any]) -> int:
    """How far a ``shoot`` or ``throw`` action goes now; 0 with nothing to send."""
    if action['do'] == 'throw':
        weapon = game.throwing_weapon()
        return game.throw_reach(weapon) if weapon is not None else 0
    launcher = game.missile_weapon()
    return max(1, launcher.range) if launcher is not None and game.quiver() is not None else 0


def clear_line(game: Game, foe: Entity, reach: int) -> bool:
    """True if a missile flying up to ``reach`` tiles would meet ``foe`` first."""
    from classes.ranged import trace_flight
    from classes.targeting import blocking_tiles
    here = (game.player.x, game.player.y)
    return trace_flight(game.map, here, (foe.x, foe.y), game.enemies, reach,
                        blocking_tiles(game.in_overworld)).target is foe


def _can_shoot(game: Game, action: dict[str, Any], moment: Moment) -> bool:
    return bool(_shootable(game, action, moment))


def _damage(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Direct damage: ``amount`` plus ``per_level`` for each character level, less resistance."""
    player = game.player
    amount = float(action.get('amount', 0)) + float(action.get('per_level', 0)) * player.level
    for target in recipients(game, action, moment)[:int(action.get('max', 99))]:
        dealt = target.resisted(str(action.get('type', 'physical')), amount)
        if dealt <= 0:
            game.messages.append(f"{target.name} is unharmed.")
            continue
        target.health -= dealt
        game.messages.append(f"{target.name} takes {dealt} damage.")
        if target.health <= 0:
            game.messages.append(f"{target.name} is defeated!")
            game.credit_kill(target)


def _status(game: Game, action: dict[str, Any], moment: Moment) -> None:
    effect = effects.EFFECTS[str(action['status'])]
    for target in recipients(game, action, moment):
        if effect.stacking == 'replace' and target.status_comp.magnitude(effect.id) > action.get('magnitude', 0):
            continue  # a stronger one is at work already
        effects.inflict(target, effect.id, game.messages, action.get('turns'), action.get('magnitude'),
                        source=game.player.name)


def _cure(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """End ``effects`` on you, and with ``control`` every loss of control. A cured loss of control
    leaves you steadfast, as always."""
    player = game.player
    for effect_id in list(player.status_comp.effects):
        if effect_id in action.get('effects', []) or action.get('control') and effects.EFFECTS[effect_id].control:
            effects.remove(player, effect_id)


def _heal(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Restore ``amount`` health plus ``share`` of the maximum."""
    player = game.player
    before = player.health
    amount = float(action.get('amount', 0)) + float(action.get('share', 0)) * player.max_health
    player.heal(round(amount))
    if player.health > before:
        game.messages.append(f"You recover {player.health - before:g} HP.")


def _mana(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Restore ``amount`` mana plus ``share`` of the maximum."""
    player = game.player
    player.mana = min(player.max_mana, player.mana + float(action.get('amount', 0)) + float(action.get('share', 0)) * player.max_mana)


def _landing(game: Game, moment: Moment) -> Optional[tuple[int, int]]:
    """Where a dash ends: the last tile before the target on a clear line; ``None`` if it can't."""
    from classes.targeting import blocking_tiles, project_path
    player, target = game.player, moment.target
    if target is None:
        return None
    here = (player.x, player.y)
    path = [here, *project_path(game.map, here, (target.x, target.y), blocking_tiles(game.in_overworld))]
    if path[-1] != (target.x, target.y) or any(not free_tile(game, *spot) for spot in path[1:-1]):
        return None
    return path[-2]


def free_tile(game: Game, x: int, y: int) -> bool:
    """Open ground nobody stands on, and no way into or out of a place."""
    from classes import town as town_life
    if (x, y) == game.town_gate and game.in_town or game.in_overworld and game.world.at((x, y)) is not None:
        return False
    return (game.is_valid_move(x, y) and (x, y) not in game.shops and town_life.npc_at(game, x, y) is None
            and not any((e.x, e.y) == (x, y) for e in game.enemies))


def _dash(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Move next to the target in a straight line, over any trap on the way."""
    spot = _landing(game, moment)
    if spot is not None:
        _move_to(game, spot)


def _move_to(game: Game, spot: tuple[int, int]) -> None:
    """Land on ``spot`` and set off a trap there."""
    from classes import traps
    if spot == (game.player.x, game.player.y):
        return
    game.player.x, game.player.y = spot
    game.invalidate_flow_field()
    game.update_fov()
    trap = traps.trap_at(game.traps, *spot)
    if trap is not None:
        traps.trigger_trap(game, trap)


def _beyond(game: Game, one: Entity, other: Entity, tiles: int) -> Optional[tuple[int, int]]:
    """The last free tile of up to ``tiles`` behind ``other``, in line from ``one`` next to it."""
    if apart(one, other) != 1:
        return None
    dx, dy = other.x - one.x, other.y - one.y
    spot = None
    for n in range(1, tiles + 1):
        ahead = (other.x + dx * n, other.y + dy * n)
        if not free_tile(game, *ahead):
            break
        spot = ahead
    return spot


def _vault(game: Game, action: dict[str, Any], moment: Moment) -> Optional[tuple[int, int]]:
    """Where a leap ends: up to ``tiles`` straight away from the target, or with ``over`` beyond it."""
    player, target = game.player, moment.target
    if target is None:
        return None
    pair = (player, target) if action.get('over') else (target, player)
    return _beyond(game, *pair, int(action['tiles']))


def _leap(game: Game, action: dict[str, Any], moment: Moment) -> None:
    spot = _vault(game, action, moment)
    if spot is not None:
        _move_to(game, spot)


def _swappable(game: Game, action: dict[str, Any], moment: Moment) -> bool:
    target = moment.target
    return (target is not None and _alive(game, target) and apart(game.player, target) == 1
            and effects.blocker(target, 'move') is None and free_tile(game, game.player.x, game.player.y))


def _swap(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Trade places with a creature next to you."""
    player, target = game.player, moment.target
    if target is not None:
        spot = (target.x, target.y)
        target.x, target.y = player.x, player.y
        _move_to(game, spot)


def _pushes(game: Game, action: dict[str, Any], moment: Moment) -> bool:
    """Someone to push; to throw ``over`` you, someone free to move and room behind you."""
    return any(not action.get('over') or effects.blocker(e, 'move') is None
               and _beyond(game, e, game.player, int(action['tiles'])) is not None
               for e in recipients(game, action, moment))


def _push(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Drive a creature up to ``tiles`` straight away from you, or with a number below 0 drag it
    along the line to you, until something is in the way or it is next to you. With ``over`` it is
    thrown over you, to land up to ``tiles`` behind you. One held fast stays."""
    from classes.targeting import blocking_tiles, project_path
    here, tiles = (game.player.x, game.player.y), int(action['tiles'])
    for target in recipients(game, action, moment):
        if effects.blocker(target, 'move') is not None:
            continue
        start = (target.x, target.y)
        if action.get('over'):
            landing = _beyond(game, target, game.player, tiles)
            if landing is not None:
                target.x, target.y = landing
                game.messages.append(f"{target.name} is thrown over your shoulder.")
            continue
        if tiles > 0:
            dx, dy = ((d > 0) - (d < 0) for d in (start[0] - here[0], start[1] - here[1]))
            path = [(start[0] + dx * n, start[1] + dy * n) for n in range(1, tiles + 1)]
        else:
            path = project_path(game.map, here, start, blocking_tiles(game.in_overworld))[-2::-1][:-tiles]
        for spot in path:
            if not free_tile(game, *spot):
                break
            target.x, target.y = spot
        if (target.x, target.y) != start:
            game.messages.append(f"{target.name} is {'driven back' if tiles > 0 else 'dragged towards you'}.")


def _blink(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Move to the aimed tile (``use_at`` checked it and set it)."""
    if game.perk_aim is not None:
        _move_to(game, game.perk_aim)


def _forget(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Monsters hunting you that are not next to you lose track of you."""
    player = game.player
    for enemy in game.enemies:
        if enemy.ai_state.state == 'alert' and chebyshev((player.x, player.y), (enemy.x, enemy.y)) > 1:
            enemy.ai_state.state = 'idle'


def _exiles(game: Game) -> list[tuple[int, int]]:
    """Where a creature can be sent: free ground out of sight that has a way back to the player."""
    distance, _ = game.get_flow_field()
    return game.monster_spawn_tiles(spot for spot in distance if game.is_valid_move(*spot))


def _banish(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Send creatures far off on the level, where they no longer know where you are. Bosses resist."""
    distance, _ = game.get_flow_field()
    for target in recipients(game, action, moment):
        spots = _exiles(game)
        if effects.is_boss(target) or not spots:
            game.messages.append(f"{target.name} is unaffected.")
            continue
        target.x, target.y = max((random.choice(spots) for _ in range(5)), key=lambda spot: distance[spot])
        target.ai_state.state = 'idle'
        effects.remove(target, effects.ROOT)
        game.messages.append(f"{target.name} is gone.")


def _gold(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """``amount`` gold plus ``per_level`` for each character level."""
    gold = int(action['amount'] + action.get('per_level', 0) * game.player.level)
    game.player.money += gold
    game.messages.append(f"You gain {gold} gold.")


def _find(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """A random item for the depth turns up at your feet."""
    item = game.create_random_item()
    game.place_on_floor(item, game.player.x, game.player.y)
    game.messages.append(f"You find something hidden: {game.item_name(item)}.")


def _bribe_price(game: Game, action: dict[str, Any]) -> int:
    return int(action['amount'] + action.get('per_level', 0) * game.player.level)


def _bribe(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """Pay a creature to fight for you for ``turns`` (the status ``charm``); if it won't, you keep the gold."""
    price = _bribe_price(game, action)
    for target in recipients(game, action, moment):
        if effects.inflict(target, 'charm', game.messages, int(action['turns']), source=game.player.name):
            game.player.money -= price
            game.messages.append(f"It costs you {price} gold.")


def _detect(game: Game, action: dict[str, Any], moment: Moment) -> None:
    game.messages.append(game.detect_magic(int(action['range'])))


def _draught(game: Game) -> Optional[Item]:
    """The strongest healing potion in the pack that the player knows for one."""
    known = [i for i in game.player.inventory if i.material_type == 'potion' and i.effect_type == 'heal'
             and game.identification.is_kind_known(i)]
    return max(known, key=lambda i: float(i.value or 0), default=None)


def _quaff(game: Game, action: dict[str, Any], moment: Moment) -> None:
    potion = _draught(game)
    if potion is not None:
        game.use_item(potion)


def _spare_potion(game: Game) -> Optional[Item]:
    """The cheapest potion in the pack."""
    return min((i for i in game.player.inventory if i.material_type == 'potion'),
               key=lambda i: i.gold_value, default=None)


def _smash(game: Game, action: dict[str, Any], moment: Moment) -> None:
    potion = _spare_potion(game)
    if potion is not None:
        game.messages.append(f"The {game.item_name(potion)} is gone.")
        game.player.remove_item(potion)


def _trade(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """A trader with goods for the depth comes to you, wherever you are."""
    from classes.shop import SHOP_CONFIG, make_shop
    player = game.player
    markup = dungeon_markup(player, SHOP_CONFIG.dungeon_markup)
    game.open_shop(make_shop(str(action['shop']), player.x, player.y, max(1, game.max_depth), markup, customer=player))


def _recast(game: Game, action: dict[str, Any], moment: Moment) -> None:
    """The spell just cast strikes the same creatures again at ``power`` times its power."""
    from classes.spell_system import apply_spell
    if moment.spell is None:
        return
    for target in moment.targets:
        if _alive(game, target):
            power = modify(game.player, 'spell_power', moment.power * float(action.get('power', 1)),
                           replace(moment, target=target))
            others = apply_spell(moment.spell, game.player, target, round(power), game.messages, game.player, game)
            for victim in [e for e in (target, *others) if e.health <= 0 and e in game.enemies]:
                game.messages.append(f"{victim.name} is defeated!")
                game.credit_kill(victim)


def _always(game: Game, action: dict[str, Any], moment: Moment) -> bool:
    return True


def _reaches(game: Game, action: dict[str, Any], moment: Moment) -> bool:
    return bool(recipients(game, action, moment))


@dataclass(frozen=True)
class Action:
    run: Callable[[Game, dict[str, Any], Moment], None]
    params: frozenset[str]
    to: str = ''  # who it reaches when the data doesn't say; empty: ``to`` has no meaning
    required: frozenset[str] = frozenset()
    possible: Callable[[Game, dict[str, Any], Moment], bool] = _always
    # What a status effect must not prevent (``effects.ACTIONS``) for an active perk to do this.
    needs: str = ''


# ``throw`` is ``shoot`` with the throwing weapons in the pack.
_STRIKE = frozenset({'to', 'count', 'accuracy', 'damage', 'pierce', 'status', 'turns', 'magnitude'})
ACTIONS: dict[str, Action] = {
    'attack': Action(_attack, _STRIKE | {'range', 'max', 'hand'}, 'target',
                     possible=_reaches, needs='melee'),
    'shoot': Action(_shoot, _STRIKE | {'max'}, 'target',
                    possible=_can_shoot, needs='shoot'),
    'throw': Action(_shoot, _STRIKE | {'max'}, 'target',
                    possible=_can_shoot, needs='shoot'),
    'push': Action(_push, frozenset({'to', 'tiles', 'over'}), 'target', frozenset({'tiles'}),
                   possible=_pushes),
    'damage': Action(_damage, frozenset({'to', 'amount', 'per_level', 'type', 'max'}), 'target', frozenset({'amount'}),
                     possible=_reaches, needs='melee'),
    'status': Action(_status, frozenset({'to', 'status', 'turns', 'magnitude', 'range'}), 'target',
                     frozenset({'status'}), possible=_reaches),
    'cure': Action(_cure, frozenset({'effects', 'control'})),
    'heal': Action(_heal, frozenset({'amount', 'share'})),
    'mana': Action(_mana, frozenset({'amount', 'share'})),
    'dash': Action(_dash, frozenset(), needs='move', possible=lambda g, a, m: _landing(g, m) is not None),
    'leap': Action(_leap, frozenset({'tiles', 'over'}), required=frozenset({'tiles'}), needs='move',
                   possible=lambda g, a, m: _vault(g, a, m) is not None),
    'swap': Action(_swap, frozenset(), needs='move', possible=_swappable),
    'blink': Action(_blink, frozenset(), needs='move'),
    'forget': Action(_forget, frozenset()),
    'banish': Action(_banish, frozenset({'to'}), 'target', possible=_reaches),
    'gold': Action(_gold, frozenset({'amount', 'per_level'}), required=frozenset({'amount'})),
    'find': Action(_find, frozenset()),
    'bribe': Action(_bribe, frozenset({'to', 'amount', 'per_level', 'turns'}), 'target', frozenset({'amount', 'turns'}),
                    possible=_reaches),
    'detect': Action(_detect, frozenset({'range'}), required=frozenset({'range'})),
    'quaff': Action(_quaff, frozenset(), possible=lambda g, a, m: _draught(g) is not None),
    'smash': Action(_smash, frozenset(), possible=lambda g, a, m: _spare_potion(g) is not None),
    'trade': Action(_trade, frozenset({'shop'}), required=frozenset({'shop'})),
    'recast': Action(_recast, frozenset({'power'}),
                     possible=lambda g, a, m: any(_alive(g, t) for t in m.targets)),
}


# ----------------------------------------------------------------------
# Active perks
# ----------------------------------------------------------------------

def abilities(entity: Entity) -> list[Perk]:
    return [perk for perk in owned(entity) if perk.active is not None]


def refusal(game: Game, perk: Perk) -> str:
    """Why the player can't use an active perk now, or ''."""
    player, active = game.player, perk.active
    if active is None:
        return f"{perk.name} is always at work."
    turns = player.perks.cooldowns.get(perk.id, 0)
    if turns:
        return f"{perk.name} is ready again in {turns} turn{'s' if turns != 1 else ''}."
    if player.mana < active.mana:
        return f"You need {active.mana} mana for {perk.name}; you have {int(player.mana)}."
    for key, wanted in active.when.items():
        if not CONDITIONS[key].test(player, Moment(), wanted):
            return f"You can't use {perk.name} now: it needs {_requirement(key, wanted)}."
    if active.peaceful and game.any_enemy_seen():
        return f"You can't use {perk.name} with enemies nearby."
    for action in active.do:
        needs = ACTIONS[action['do']].needs
        blocker = effects.blocker(player, needs) if needs else None
        if blocker is not None:
            return blocker.text.get('refuse', f"You can't: you are {blocker.label.lower()}.")
        if action['do'] == 'shoot' and game.quiver() is None:
            return "You need a missile weapon and ammunition for it."
        if action['do'] == 'throw' and game.throwing_weapon() is None:
            return "You need a throwing weapon in your pack for it."
        if action['do'] == 'smash' and _spare_potion(game) is None:
            return "You need a potion in your pack for it."
        if action['do'] == 'bribe' and player.money < _bribe_price(game, action):
            return f"You need {_bribe_price(game, action)} gold for {perk.name}; you have {player.money}."
    if active.target == 'self' and not any(
            ACTIONS[a['do']].possible(game, a, Moment(target=None)) for a in active.do):
        return "No enemy is in reach."
    return ''


def _requirement(key: str, wanted: Any) -> str:
    if key == 'shield':
        return 'a shield' if wanted else 'a free shield arm'
    if key in ('light_armour', 'heavy_armour'):
        return f"{'' if wanted else 'anything but '}{key.split('_')[0]} body armour"
    if key == 'wields':
        if wanted == UNARMED:
            return 'your main hand free of any melee weapon'
        return f"a weapon of the {wanted} skill"
    if key == 'foes_at_most':
        return f"at most {wanted:g} foe{'s' if wanted != 1 else ''} next to you"
    if key == 'two_weapons':
        return 'a melee weapon in each hand' if wanted else 'a free off hand'
    if key == 'self_has':
        return f"the effect {effects.effect_name(effects.EFFECTS[wanted])}"
    return CONDITIONS[key].text


def aim_refusal(game: Game, perk: Perk, x: int, y: int) -> str:
    """Why an aimed perk can't be used on (x, y), or ''."""
    active, player = perk.active, game.player
    assert active is not None
    here = (player.x, player.y)
    reach = active.range
    for action in active.do:
        if action['do'] in ('shoot', 'throw'):
            reach = min(reach, missile_reach(game, action))
    if chebyshev(here, (x, y)) > reach:
        return "That is too far away."
    if active.target == 'tile':
        seen = 0 <= y < len(game.visible) and 0 <= x < len(game.visible[y]) and game.visible[y][x]
        return '' if seen and (x, y) != here and free_tile(game, x, y) else "You can't go there."
    foe = foe_at(game, x, y)
    if foe is None:
        return "There is no enemy there."
    if not clear_line(game, foe, reach):
        return "Something is in the way."
    moment = Moment(target=foe)
    if any(a['do'] == 'dash' and not ACTIONS['dash'].possible(game, a, moment) for a in active.do):
        return "There is no clear way there."
    if any(a['do'] == 'swap' or a['do'] == 'push' and (a['tiles'] < 0 or a.get('over')) for a in active.do) \
            and effects.blocker(foe, 'move') is not None:
        return f"{foe.name} is held fast."
    if any((a['do'] in ('leap', 'swap') or a.get('over')) and not ACTIONS[a['do']].possible(game, a, moment)
           for a in active.do):
        return "There is no room for it."
    if any(a['do'] == 'banish' for a in active.do) and effects.is_boss(foe):
        return f"{foe.name} can't be sent away."
    if any(a['do'] == 'bribe' for a in active.do) and (effects.is_boss(foe) or foe.resistance('mind') >= 1):
        return f"{foe.name} can't be bought."
    if any(a['do'] == 'banish' for a in active.do) and not _exiles(game):
        return "There is nowhere to send it."
    return ''


def foe_at(game: Game, x: int, y: int) -> Optional[Entity]:
    here = (game.player.x, game.player.y)
    return next((e for e in game.enemies if (e.x, e.y) == (x, y) and e.health > 0
                 and enemy_seen(e, game.visible, here)), None)


def use(game: Game, perk: Perk, aim: Optional[tuple[int, int]] = None) -> bool:
    """Use an active perk (on ``aim``); False, with the reason logged, if it can't be. Pays the
    mana, starts the cooldown, then lets its turns pass."""
    active, player = perk.active, game.player
    reason = refusal(game, perk)
    if not reason and active is not None and active.target != 'self':
        reason = aim_refusal(game, perk, *aim) if aim is not None else "It needs a target."
    if reason or active is None:
        game.messages.append(reason)
        return False
    target = foe_at(game, *aim) if aim is not None and active.target == 'foe' else None
    distance = chebyshev((player.x, player.y), aim) if aim is not None else 1
    player.mana -= active.mana
    player.perks.uses[perk.id] += 1
    _start_cooldown(player, perk)
    stumble = effects.stumble(player) if any(ACTIONS[a['do']].needs in ('melee', 'move') for a in active.do) else None
    if stumble is not None:
        game.stumble(*stumble)  # confused: the move goes wrong, as a step or a blow would
        return True
    if not perk.text:
        game.messages.append(f"You use {perk.name}.")
    game.perk_aim = aim
    _run(game, perk, active.do, Moment(target=target, distance=distance))
    game.perk_aim = None
    settle(game)
    for _ in range(active.energy // ACTION_COST):
        if player.health > 0 and not game.game_over:
            game.process_turn()
    return True


def tuned_spell(caster: Entity, spell: Spell) -> Spell:
    """``spell`` with the mana cost, range and duration it has for ``caster``."""
    if not caster.perks.chosen:
        return spell
    from classes.skill_system import school_skill
    moment = Moment('spell', school_skill(spell.school) or '', spell=spell)
    cost = max(1, round(modify(caster, 'spell_cost', spell.mana_cost, moment))) if spell.mana_cost else 0
    reach = round(modify(caster, 'spell_range', spell.range, moment)) if spell.targeting != 'self' else spell.range
    return replace(spell, mana_cost=cost, range=reach, duration=round(modify(caster, 'spell_turns', spell.duration, moment)))


PERKS: dict[str, Perk] = load_perks()
MASTERED: dict[str, Perk] = {}  # the abilities of every mastery (``classes/masteries.py`` fills it)


def install_perks(perks: dict[str, Perk]) -> None:
    """Replace the perks in use, in place (data packs)."""
    if perks is not PERKS:
        PERKS.clear()
        PERKS.update(perks)

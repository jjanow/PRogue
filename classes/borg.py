"""The borg: a bot that plays the character (``Ctrl+B`` in the game, ``tools/simulate.py`` for runs).

Like Angband's Borg it plays by the game's own commands: fights what it sees, heals, eats,
cures poison, picks up and equips better gear, spends skill points, deals with found traps in
its way, shops, prays, identifies items, explores and takes the stairs down.

In the game (``knows_all=False``) it only uses item kinds the player has identified and tries an
unknown potion or scroll when safe; the simulation harness lets it read true names
(``knows_all=True``), limits exploration time per floor, and can drop to the next level when no
stair is found (``forced_descent``).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from math import exp
from typing import TYPE_CHECKING, Callable, Optional, Sequence

from classes import features, masteries, perks, skill_system, training
from classes.effects import behaves, blocker
from classes.game_config import GAME_CONFIG
from classes.item import Equipment, Item
from classes.item_loader import DETECT_MAGIC_RADIUS, all_consumables, is_artifact, skill_books, spellbook_spells
from classes.monster_loader import all_monsters
from classes.ranged import range_factor, trace_flight
from classes.shop import Shop, buy, buy_price, buy_service, item_value, sell, sell_offer
from classes.spell_system import SPELLS, Spell, ball_hits, beam_hits, bolt_hits, learn_fail_chance
from classes.targeting import blocking_tiles, enemy_seen
from classes.traps import known_trap_at, safe_path

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.game import Game

HUNGRY_STATES = frozenset({'Hungry', 'Weak', 'Fainting', 'Starving'})
FAMISHED_STATES = frozenset({'Weak', 'Fainting', 'Starving'})  # eat even with monsters in view
# After a monster shoots or casts (seen or not), the bot does not rest or try unknown items for
# this many turns while no monster is in view: the shooter may be in the dark beyond its sight.
UNDER_FIRE_TURNS = 15
# Fleeing a dungeon by Recall twice within this many character levels keeps the borg out of it
# until it has grown that much past the first of them.
RETREAT_LEVELS = 2
# A Thrown Weapons value from which the borg throws at foes next to it too.
THROWER_SKILL = 500
# Skills the borg leaves to practice: it makes no plans around what they show or save.
TRAVEL_SKILLS = frozenset({
    skill_system.PERCEPTION, skill_system.BARTERING, skill_system.ITEM_LORE, skill_system.TRACKING,
    skill_system.SURVIVAL,
})
# Turns between detours to Millhaven for food when the pack holds none.
FOOD_STOP_TURNS = 1000
# Mana rests: start below 3 casts of the cheapest fighting spell or 30% of the pool, stop at 80%.
MANA_RESERVE_CASTS = 3
MANA_RESERVE_SHARE = 0.3
REST_MANA_TARGET = 0.8
LEVEL_STAT_PRIORITIES = {
    'Mage': ('intelligence', 'constitution'),
    'Ranger': ('dexterity', 'strength'),
}


def chebyshev(ax: int, ay: int, bx: int, by: int) -> int:
    return max(abs(ax - bx), abs(ay - by))



@dataclass
class BorgStats:
    """What the borg did: the harness reports it per run."""
    class_name: str
    seed: int
    depth: int = 0
    level: int = 1
    turns: int = 0
    killed_by: str = ''
    end: str = ''  # died, turn cap, stuck, boss slain
    turns_per_depth: dict[int, int] = field(default_factory=lambda: {})
    level_at_depth: dict[int, int] = field(default_factory=lambda: {})
    kills: int = 0
    potions: int = 0
    casts: int = 0
    blinks: int = 0
    wards: int = 0
    mana_potions: int = 0
    shots: int = 0
    under_fire_steps: int = 0
    meals: int = 0
    forced_descents: int = 0
    food_left: int = 0
    skill_values: dict[str, int] = field(default_factory=lambda: {})


def _average_damage(damage: dict[str, int] | int | None) -> float:
    if isinstance(damage, dict):
        return (damage.get('min', 0) + damage.get('max', 0)) / 2
    return float(damage or 0)


def _hit_chance(advantage: float) -> float:
    # Match the combat curve against a reference foe whose defense is near unmodified attack.
    return 1 / (1 + exp(-max(-100, min(100, advantage)) / 5))


def _weapon_value(
    item: Equipment | None, player: Entity, power: float, accuracy: float, magic_known: bool,
    *, offhand: bool, ammo: Item | None,
) -> float:
    """Estimate damage per action, including useful turns of each on-hit effect."""
    share = 1.0
    if item is not None and item.slot == 'missile weapon':
        skill_accuracy, skill_damage = skill_system.ranged_bonuses(player, fired=True)
        # Use the same projectile and launcher dice as firing. An unloaded launcher is a fallback.
        dice = _average_damage(item.damage) if isinstance(item.damage, dict) else 0
        dice += _average_damage(ammo.ammo_damage if ammo and ammo.ammo_damage else {'min': 1, 'max': 2})
        base = player.get_stat('dexterity') * 0.5
        # Distant shots are rarer and less accurate. The borg shoots from at least two tiles away.
        reach = sum(range_factor(distance) / (distance - 1) ** 2 for distance in range(2, max(1, item.range) + 1))
    else:
        skill_accuracy, skill_damage = skill_system.weapon_bonuses(player, item)
        if offhand:
            penalty, share = skill_system.offhand_modifiers(player)
            skill_accuracy += penalty
        dice = _average_damage(item.damage) if item is not None and item.damage is not None else 2
        base = player.base_attack
        reach = 1.0
    chance = _hit_chance(power + accuracy + skill_accuracy - 0.5 * player.level)
    damage = max(1, (base + dice + power + skill_damage) * share)
    if item is not None:
        for affix in item.affixes:
            if affix.kind != 'mod' and not magic_known:
                continue
            # Delayed damage can be cut short by a kill. Repeated hits refresh the status.
            if affix.effect in ('poison', 'burn'):
                damage += affix.power * sum(((1 - chance) * 0.6) ** turn for turn in range(affix.turns))
            elif affix.effect == 'freeze':
                damage += affix.power + 0.25 * base * sum(
                    ((1 - chance) * 0.6) ** turn for turn in range(affix.turns)
                )
            elif affix.effect == 'arcane':
                damage += affix.power
        if item.slot == 'missile weapon' and ammo is None:
            reach *= 0.01
    return chance * damage * reach


class Borg:
    """A plain, cautious player: fights what it sees, heals when low, explores, then descends.

    It equips a found piece when it scores higher than what is worn. ``step`` plays one
    decision; ``run`` plays a whole run (the harness).
    """

    def __init__(self, game: Game, knows_all: bool = False, forced_descent: bool = False,
                 max_turns: int = 20000, turns_per_level: int = 2500, takes_perks: bool = True) -> None:
        self.game = game
        self.takes_perks = takes_perks
        self.knows_all = knows_all
        self.forced_descent = forced_descent
        self.max_turns = max_turns
        self.turns_per_level = turns_per_level
        self.result = BorgStats(game.player.player_class, 0)
        # Remembered by id(); each dict holds the object itself so its id can't be reused by a
        # new object while remembered (that made runs depend on memory layout).
        self._tried_unknown: dict[int, object] = {}
        self._depth: Optional[int] = None
        self._site = ''
        # Character levels at each retreat by Recall from a dungeon (by ID): after a second one
        # within RETREAT_LEVELS levels the borg stays away until it has grown. ``_training``: the
        # main dungeon is played for experience while every unconquered dungeon is avoided.
        self._retreats: dict[str, list[int]] = {}
        self._training = False
        self._food_stop = -FOOD_STOP_TURNS
        self._food_trip = False  # walking to Millhaven for food
        self._idle = 0
        self._last: tuple[int, int, int, int, int] = (-1, -1, -1, -1, -1)
        self._level_start = 0
        self._skipped_items: dict[int, object] = {}
        self._disarm_tries: dict[int, tuple[object, int]] = {}
        self._log_version = game.messages.version
        self._under_fire_until = -1
        self._last_seen_target: tuple[int, int] | None = None
        self._searched_magic: list[tuple[int, int]] = []

    # -- helpers -----------------------------------------------------------
    @property
    def player(self) -> Entity:
        return self.game.player

    def seen_enemies(self) -> list[Entity]:
        g, p = self.game, self.game.player
        return [e for e in g.enemies if enemy_seen(e, g.visible, (p.x, p.y))]

    def _known(self, item: Item) -> bool:
        return self.knows_all or self.game.identification.is_kind_known(item)

    def _find(self, pred: Callable[[Item], bool]) -> Optional[Item]:
        for item, _ in self.player.get_inventory_items():
            if not isinstance(item, Equipment) and self._known(item) and pred(item):
                return item
        return None

    def _use(self, item: Item) -> None:
        g = self.game
        g.use_item(item)
        if not g.game_over:
            g.process_turn()
        if g.identify_mode:
            candidates = g.identify_candidates()
            if g.game_over or not candidates:
                g.handle_identify_input(27)
                return
            # One scroll can reveal an entire stack. On ties, favor potions and then gear.
            index, (target, _) = max(enumerate(candidates), key=lambda entry: (
                entry[1][1], entry[1][0].material_type == 'potion', isinstance(entry[1][0], Equipment),
            ))
            g.backpack_page, letter = divmod(index, g.pack_page_size)
            g.handle_identify_input(ord('a') + letter)
            if isinstance(target, Equipment):
                self.equip_from_pack()

    def identify_if_useful(self) -> bool:
        """Read a known Identify scroll when it can reveal something in the pack."""
        if self.knows_all:
            return False
        scroll = self._find(lambda item: item.effect_type == 'identify')
        if scroll is None or not any(item is not scroll for item, _ in self.game.identify_candidates()):
            return False
        self._use(scroll)
        return True

    def try_unknown(self) -> bool:
        """With no monster in view and health near full, use one unknown potion or scroll to
        learn what it is (as a player identifies by use)."""
        p = self.player
        if self.knows_all or p.health < p.max_health * 0.9:
            return False
        for item, _ in p.get_inventory_items():
            if (not isinstance(item, Equipment) and item.material_type in ('potion', 'scroll')
                    and id(item) not in self._tried_unknown and not self._known(item)):
                self._tried_unknown[id(item)] = item
                self._use(item)
                return True
        return False

    def _spell(self, spell_id: str) -> Optional[Spell]:
        """A spell with the cost and range it has for this character."""
        spell = SPELLS.get(spell_id)
        return perks.tuned_spell(self.player, spell) if spell is not None else None

    def _spells(self, effects: Sequence[str]) -> list[Spell]:
        p = self.player
        if blocker(p, 'cast') is not None:
            return []
        return [s for sid in p.known_spells if (s := self._spell(sid)) is not None
                and s.effect in effects and s.mana_cost <= p.mana
                and (s.targeting == 'self' or blocker(p, 'harm') is None)]

    def _restorative(self, effect: str, missing: float) -> Item | None:
        """Use the smallest dose that fills the deficit, or the strongest available."""
        return max(
            (item for item in self.player.inventory if item.effect_type == effect and self._known(item)),
            key=lambda item: (min(missing, item.value or 0), -(item.value or 0)),
            default=None,
        )

    def _spell_power(self, spell: Spell) -> float:
        return ((spell.power_min + spell.power_max) / 2
                + int(self.player.get_stat('intelligence') * spell.power_scaling)
                + skill_system.spell_power_bonus(self.player, spell.school))

    def _fired_on(self) -> bool:
        """True when a monster shot or cast a spell since the last check (read from the message
        log, as a player reads it: the lines appended since, a collapsed repeat included)."""
        log = self.game.messages
        new = log.version - self._log_version
        self._log_version = log.version
        if new <= 0:
            return False  # nothing new, or a new log (a loaded game)
        lines = list(log)[-min(new, len(log)):] if len(log) else []
        return any(line.startswith('The ') and (' fires ' in line or ' casts ' in line) for line in lines)

    def note_fire(self) -> None:
        """Start (or extend) the under-fire spell when a monster shot or cast since the last step."""
        if self._fired_on():
            self._under_fire_until = self.game.turn_count + UNDER_FIRE_TURNS

    def under_fire(self) -> bool:
        """A monster shot or cast within ``UNDER_FIRE_TURNS`` turns. With no monster in view,
        resting would only let an unseen archer keep shooting (one in the dark, or one that
        stepped out of view), so the bot keeps moving instead."""
        return self.game.turn_count < self._under_fire_until

    # -- decisions ---------------------------------------------------------
    def heal_if_low(self, threshold: float) -> bool:
        p = self.player
        if p.health >= p.max_health * threshold:
            return False
        missing = p.max_health - p.health
        potion = self._restorative('heal', missing)
        heal = max(
            (s for s in self._spells(('heal',)) if s.targeting == 'self'),
            key=lambda s: (min(missing, self._spell_power(s)), -s.mana_cost), default=None,
        )
        if heal is not None and (potion is None or
                                 min(missing, self._spell_power(heal)) > (potion.value or 0)):
            self.result.casts += 1
            self.game.cast_spell(heal, (p.x, p.y))
            return True
        if potion is not None:
            self.result.potions += 1
            self._use(potion)
            return True
        return False

    def restore_mana_if_dry(self) -> bool:
        """A caster that can't pay for any attack spell it knows drinks a mana potion."""
        p = self.player
        attack = [s for sid in p.known_spells if (s := self._spell(sid)) is not None
                  and s.effect in ('damage', 'poison')]
        if not attack or p.mana >= min(s.mana_cost for s in attack):
            return False
        potion = self._restorative('restore_mana', p.max_mana - p.mana)
        if potion is None:
            return False
        self.result.mana_potions += 1
        self._use(potion)
        return True

    def blink_away(self, enemies: list[Entity], threshold: float) -> bool:
        """Below ``threshold`` of its health with a foe next to it and nothing to heal with, cast
        a known self teleport (Blink) to break away."""
        p = self.player
        if p.health >= p.max_health * threshold:
            return False
        if not any(chebyshev(p.x, p.y, e.x, e.y) <= 1 for e in enemies):
            return False
        escapes = [s for s in self._spells(('teleport',)) if s.targeting == 'self']
        if not escapes:
            return False
        self.result.casts += 1
        self.result.blinks += 1
        self.game.cast_spell(escapes[0], (p.x, p.y))
        return True

    def ward_up(self, enemies: list[Entity]) -> bool:
        """Cast a known ward (Mage Armour) when a foe that is not fleeing is within two steps
        and no ward is up, if the mana left still pays for an attack spell."""
        p = self.player
        if p.ward_defense:
            return False
        if not any(chebyshev(p.x, p.y, e.x, e.y) <= 2 and e.ai_state.state != 'fleeing' for e in enemies):
            return False
        wards = [s for s in self._spells(('ward',)) if s.targeting == 'self']
        attack = [s.mana_cost for sid in p.known_spells if (s := self._spell(sid)) is not None
                  and s.effect in ('damage', 'poison')]
        if not wards or p.mana < wards[0].mana_cost + min(attack, default=0):
            return False
        self.result.casts += 1
        self.result.wards += 1
        self.game.cast_spell(wards[0], (p.x, p.y))
        return True

    def heal_for_effect(self, enemies: list[Entity]) -> bool:
        """With a foe within two steps and some health missing, cast a healing spell for the effect a
        perk or mastery puts on whoever casts one (Fervour), if the mana pays for a second."""
        p = self.player
        if p.health >= p.max_health * 0.85 or not any(
                chebyshev(p.x, p.y, e.x, e.y) <= 2 and e.ai_state.state != 'fleeing' for e in enemies):
            return False
        for trigger in (t for perk in perks.owned(p) for t in perk.triggers if t.on == 'cast'):
            gains = [str(a['status']) for a in trigger.do if a['do'] == 'status' and a.get('to') == 'self']
            if not gains or 'self_has' in trigger.when or all(p.has_effect(status) for status in gains):
                continue
            spell = next((s for s in self._spells(('heal',)) if s.targeting == 'self' and 2 * s.mana_cost <= p.mana
                          and skill_system.school_skill(s.school) == trigger.when.get('skill')), None)
            if spell is not None:
                self.result.casts += 1
                self.game.cast_spell(spell, (p.x, p.y))
                return True
        return False

    def eat_if_hungry(self, states: frozenset[str] = HUNGRY_STATES) -> bool:
        if self.player.hunger_state_name not in states:
            return False
        food = self._restorative('satiate', self.player.hunger)
        if food is None:
            return False
        self.result.meals += 1
        self._use(food)
        return True

    def cure_if_poisoned(self) -> bool:
        if not self.player.poisoned:
            return False
        cure = self._find(lambda i: i.effect_type == 'cure_poison')
        if cure is None:
            return False
        self._use(cure)
        return True

    def recall_if_useful(self, threatened: bool = False) -> bool:
        """Escape a lethal fight, deliver the artifact, or resume a deeper expedition."""
        g, p = self.game, self.player
        scroll = self._find(lambda item: item.effect_type == 'recall')
        if scroll is None:
            return False
        if g.in_town or g.in_overworld:
            visit = g.last_dungeon_visit
            if (visit is None or visit[1] <= g.world.locations[visit[0]].first_depth
                    or self.dungeon_finished(visit[0]) or self.avoiding(visit[0]) or threatened or g.player_has_quest_artifact() or p.poisoned
                    or p.hunger_state_name in FAMISHED_STATES or p.health < p.max_health * 0.7):
                return False
        elif threatened and p.health < p.max_health * 0.25 and not g.player_has_quest_artifact():
            self._retreats.setdefault(g.dungeon_id, []).append(p.level)
        elif not (g.player_has_quest_artifact() or (self.out_of_food() and not threatened)
                  or (self.dungeon_finished(g.dungeon_id) and not threatened
                      and g.find_nearest_unexplored() is None)):
            return False
        self._use(scroll)
        # A shot on the previous map does not make the town unsafe.
        self._under_fire_until = -1
        self._last_seen_target = None
        return True

    def _study_chance(self, item: Item) -> float | None:
        spell = SPELLS.get(spellbook_spells.get(item.name, ''))
        p = self.player
        if spell is None or spell.id in p.known_spells or spell.mana_cost > p.max_mana:
            return None
        reduction = skill_system.learn_fail_reduction(p, spell.school)
        return 1 - learn_fail_chance(p.get_stat('intelligence'), spell.level, reduction)

    def study_if_useful(self) -> bool:
        """Study a usable unknown spell when the odds favor learning it, or a skill book it can learn from."""
        book = self._find(lambda item: item.name in skill_books and training.book_refusal(self.player, item) is None
                          or item.effect_type == 'learn_spell' and (self._study_chance(item) or 0) >= 0.5)
        if book is None:
            return False
        self._use(book)
        return True

    def use_utility(self) -> bool:
        """Use curse removal or exploration magic when it has a purpose."""
        g, p = self.game, self.player
        if any(item.cursed and item.curse_known for item in p.get_equipped_items().values()):
            scroll = self._find(lambda item: item.effect_type == 'remove_curse')
            if scroll is not None:
                self._use(scroll)
                return True
        if g.in_town or g.in_overworld:
            return False
        room = g.get_room(p.x, p.y)
        if 'light' not in p.temporary_boosts and (room is None or room in g.dark_rooms):
            light = self._find(lambda item: item.effect_type == 'light')
            if light is not None and g.find_nearest_unexplored() is not None:
                self._use(light)
                return True
        detect = self._find(lambda item: item.effect_type == 'detect_magic')
        if detect is None:
            return False
        radius = int(detect.value or DETECT_MAGIC_RADIUS)
        if any(chebyshev(p.x, p.y, x, y) <= radius // 2 for x, y in self._searched_magic):
            return False
        if not any(
            not g.explored[y][x]
            for y in range(max(0, p.y - radius), min(g.height, p.y + radius + 1))
            for x in range(max(0, p.x - radius), min(g.width, p.x + radius + 1))
        ):
            return False
        self._searched_magic.append((p.x, p.y))
        self._use(detect)
        return True

    # -- perks (``classes/perks.py``) ----------------------------------------
    def choose_perks(self) -> None:
        """Take the first perk in data order of every pending choice, and the mastery whose
        lesser skill is best: no thought, no random number."""
        mastery = masteries.borg_choice(self.player)
        if mastery is not None:
            masteries.choose(self.player, mastery.id)
        for skill, milestone in perks.pending(self.player):
            perks.choose(self.player, perks.options(skill, milestone)[0].id)

    def use_perk(self, kind: str, enemies: list[Entity]) -> bool:
        """Use the first ready active perk meant for ``kind`` (the record's ``borg``); False if none is."""
        g, p = self.game, self.player
        for perk in perks.abilities(p):
            active = perk.active
            if active is None or active.borg != kind or perks.refusal(g, perk):
                continue
            aim: tuple[int, int] | None = None
            if active.target == 'foe':
                foes = sorted(enemies, key=lambda e: chebyshev(p.x, p.y, e.x, e.y))
                aim = next(((e.x, e.y) for e in foes if not perks.aim_refusal(g, perk, e.x, e.y)), None)
            elif active.target == 'tile':
                aim = self._refuge(perk, active.range, enemies)
            if active.target != 'self' and aim is None:
                continue
            if perks.use(g, perk, aim):
                self._trade_on_the_spot()
                return True
        return False

    def _trade_on_the_spot(self) -> None:
        """Buy what is useful from a trader a perk called, and send them off."""
        shop = self.game.active_shop
        for _ in range(sum(entry.count for entry in shop.stock) if shop is not None else 0):
            purchase = self._shop_purchase(shop) if shop is not None else None
            if shop is None or purchase is None:
                break
            self.game.messages.append(buy(shop, purchase[2], self.player))
        self.game.close_shop()

    def _refuge(self, perk: perks.Perk, reach: int, enemies: list[Entity]) -> tuple[int, int] | None:
        """The tile an aimed perk can reach that is farthest from the nearest foe."""
        g, p = self.game, self.player
        spots = [(x, y) for y in range(p.y - reach, p.y + reach + 1) for x in range(p.x - reach, p.x + reach + 1)
                 if known_trap_at(g.traps, x, y) is None and not perks.aim_refusal(g, perk, x, y)]
        return max(spots, default=None,
                   key=lambda s: min((chebyshev(*s, e.x, e.y) for e in enemies), default=0))

    def fight_with_perks(self, enemies: list[Entity]) -> bool:
        """A guard against a foe that matters or casts, a sweep at a crowd, else a strike."""
        p = self.player
        near = [e for e in enemies if e.ai_state.state != 'fleeing' and chebyshev(p.x, p.y, e.x, e.y) <= 2]
        if ((self.under_fire() or len(near) > 1 or near and near[0].health > p.max_health * 0.3)
                and self.use_perk('guard', enemies)):
            return True
        if len(enemies) > 1 and (len(near) > 1 or self.game.quiver() is not None) and self.use_perk('crowd', enemies):
            return True
        return self.use_perk('strike', enemies)

    def boost_for_fight(self, enemies: list[Entity]) -> bool:
        """Use one combat boost before a dangerous fight when there is time to drink it."""
        p = self.player
        active = [enemy for enemy in enemies if enemy.ai_state.state != 'fleeing']
        if not active or any(chebyshev(p.x, p.y, enemy.x, enemy.y) <= 1 for enemy in active):
            return False
        if len(active) < 2 and active[0].health < p.max_health * 0.6:
            return False
        attack_stat = 'intelligence' if self._spells(('damage', 'poison')) else (
            'dexterity' if self.game.quiver() is not None else 'strength'
        )
        stats = ('speed', attack_stat, 'dexterity', 'constitution')
        if any(stat in p.temporary_boosts for stat in ('speed', 'strength', 'dexterity', 'constitution', 'intelligence')):
            return False
        for stat in stats:
            item = self._find(lambda item: item.effect_type == f'boost_{stat}')
            if item is not None:
                self._use(item)
                return True
        return False

    def fight(self, enemies: list[Entity]) -> None:
        g, p = self.game, self.player
        target = min(enemies, key=lambda e: chebyshev(p.x, p.y, e.x, e.y))
        dist = chebyshev(p.x, p.y, target.x, target.y)
        before = len(g.enemies)
        if self.ward_up(enemies) or self.heal_for_effect(enemies):
            return
        if self.fight_with_perks(enemies):
            self.result.kills += max(0, before - len(g.enemies))
            return
        if self._try_spell(enemies):
            self.result.kills += max(0, before - len(g.enemies))
            return
        if dist == 1 and not (self._is_thrower() and self._try_ranged(target, dist)):
            if blocker(p, 'melee') is not None:
                self._back_off(enemies)
            else:
                g.player_move_or_attack(target.x - p.x, target.y - p.y)
        elif dist == 1 or self._try_ranged(target, dist):  # at 1 it has thrown already
            pass
        else:
            path = g.find_path(p, target)
            if path and len(path) >= 2:
                nx, ny = path[1]
                aim = (target.x, target.y)
                g.player_move_or_attack(nx - p.x, ny - p.y)
                if (p.x, p.y) == (nx, ny):
                    self._last_seen_target = aim
            else:
                g.process_turn()
        self.result.kills += max(0, before - len(g.enemies))

    def _back_off(self, enemies: list[Entity]) -> None:
        """Unable to strike (afraid, charmed): step where the nearest foe is farthest, or wait."""
        g, p = self.game, self.player
        taken = {(e.x, e.y) for e in g.enemies}
        spots = [(p.x + dx, p.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        spots = [s for s in spots if s == (p.x, p.y) or (
            0 <= s[0] < g.width and 0 <= s[1] < g.height and g.map[s[1]][s[0]] == '.' and s not in taken
            and known_trap_at(g.traps, *s) is None)]
        x, y = max(spots, key=lambda s: (min(chebyshev(*s, e.x, e.y) for e in enemies), s == (p.x, p.y)))
        if (x, y) == (p.x, p.y):
            g.process_turn()
        else:
            g.player_move_or_attack(x - p.x, y - p.y)

    def _try_spell(self, enemies: list[Entity]) -> bool:
        """Choose a safe shot by expected damage, finishing blows, and mana cost."""
        best: tuple[float, Spell, tuple[int, int]] | None = None
        for spell in self._spells(('damage', 'poison')):
            if spell.targeting == 'self':
                continue
            power = self._spell_power(spell)
            for target in enemies:
                if chebyshev(self.player.x, self.player.y, target.x, target.y) > spell.range:
                    continue
                hits = self._spell_targets(spell, target)
                score = sum(self._spell_value(spell, power, hit) for hit in hits if hit in enemies)
                score /= 2 + spell.mana_cost ** 0.5
                if score > 0 and (best is None or score > best[0]):
                    best = score, spell, (target.x, target.y)
        if best is None:
            return False
        if self.use_perk('cast', enemies) and (self.game.game_over or self.player.mana < best[1].mana_cost):
            return True
        self.result.casts += 1
        self.game.cast_spell(best[1], best[2])
        return True

    def _spell_targets(self, spell: Spell, target: Entity) -> list[Entity]:
        """Trace the real projectile and exclude any burst that would hit the caster."""
        g, p = self.game, self.player
        origin, aim = (p.x, p.y), (target.x, target.y)
        blocking = blocking_tiles(g.in_overworld)
        if spell.targeting == 'beam':
            return beam_hits(g.map, origin, aim, g.enemies, spell.range, blocking)[1]
        if spell.targeting == 'ball':
            hits = ball_hits(g.map, origin, aim, [p, *g.enemies], spell.range, spell.radius, blocking)[1]
            return [] if p in hits else hits
        return bolt_hits(g.map, origin, aim, g.enemies, spell.range, blocking)[1]

    def _spell_value(self, spell: Spell, power: float, enemy: Entity) -> float:
        """Discount delayed damage and count only the extra poison a cast would apply."""
        if spell.effect == 'poison':
            turns = enemy.status_comp.turns('poison')
            damage = enemy.resisted('poison', power) if power > 0 else 0
            current = enemy.resisted('poison', enemy.status_comp.magnitude('poison')) if enemy.poisoned else 0
            if current and turns >= spell.duration / 2 and damage <= current + 1:
                return 0
            # Keep the full projected poison separate so already doomed foes have no priority.
            remaining = enemy.health - current * turns
            overlap = min(spell.duration, turns)
            extra = max(0, damage - current) * overlap + damage * (spell.duration - overlap)
            return max(0, min(remaining, extra)) * 0.7
        damage = enemy.resisted(spell.damage_type, power) if power > 0 else 0
        return min(enemy.health, damage) + (enemy.health * 0.5 if damage >= enemy.health else 0)

    def _is_thrower(self) -> bool:
        """True if throwing beats shooting for this character, at any distance."""
        thrown = skill_system.value(self.player, skill_system.THROWN)
        return (thrown >= THROWER_SKILL and thrown >= skill_system.value(self.player, skill_system.ARCHERY)
                and self.game.throwing_weapon() is not None)

    def _try_ranged(self, target: Entity, dist: int) -> bool:
        g, p = self.game, self.player
        if blocker(p, 'shoot') is not None:
            return False
        origin, aim = (p.x, p.y), (target.x, target.y)
        blocking = blocking_tiles(g.in_overworld)
        launcher = g.missile_weapon()
        if launcher is not None and g.quiver() is not None and not self._is_thrower() and dist <= max(1, launcher.range):
            if trace_flight(g.map, origin, aim, g.enemies, max(1, launcher.range), blocking).target is target:
                self.result.shots += 1
                g._fire_at(*aim)  # pyright: ignore[reportPrivateUsage]
                return True
        if trace_flight(g.map, origin, aim, g.enemies, dist, blocking).target is not target:
            return False
        toxin = self._find(lambda item: item.material_type == 'toxin' and item.effect_type == 'inflict_poison'
                           and dist <= g.throw_reach(item))
        if (toxin is not None and not target.poisoned and target.resisted('poison', toxin.value or 0)
                and target.health > (toxin.value or 0)):
            g._throw_at(toxin, *aim)  # pyright: ignore[reportPrivateUsage]
            return True
        # Throw a spare purpose-built weapon when there will be time to close on the landing tile.
        if dist >= 3 or self._is_thrower():
            thrown = next((item for item in p.inventory if isinstance(item, Equipment)
                           and item.slot == 'weapon' and item.skill == skill_system.THROWN
                           and dist <= g.throw_reach(item)), None)
            if thrown is not None:
                g._throw_at(thrown, *aim)  # pyright: ignore[reportPrivateUsage]
                return True
        return False

    def pick_up_here(self) -> bool:
        g, p = self.game, self.player
        here = [i for i in g.items if (i.x, i.y) == (p.x, p.y)]
        if not here:
            return False
        item = here[0]
        g.pickup_item()
        if item in g.items:  # could not take it
            self._skipped_items[id(item)] = item
            return False
        if isinstance(item, Equipment) or item.is_ammo:
            self.equip_from_pack()
        return True

    def _equipment_slots(self, item: Equipment) -> list[str]:
        """Slots available through the explicit equip command, including either ring slot."""
        offhand = skill_system.can_dual_wield(self.player) and skill_system.is_one_handed(item)
        return [
            key for key, slot in self.player.equipment_comp.slots.items()
            if slot['name'] == item.slot
            or (item.slot == 'ring' and slot['name'].startswith('ring'))
            or (offhand and slot['name'] == 'shield')
        ]

    def _equipment_score(self, item: Equipment | None, slot: str) -> float:
        p = self.player
        if item is None:
            return _weapon_value(None, p, 0, 0, False, offhand=False, ammo=None) if slot == 'weapon' else 0

        kind_known = self._known(item)
        magic_known = self.knows_all or item.enchant_known
        material = item.stat_boost if kind_known else 0
        enchantment = item.enchantment if magic_known else 0
        powers: dict[str, float] = {}
        for affix in item.affixes:
            if affix.kind == 'mod' or magic_known:
                powers[affix.effect] = powers.get(affix.effect, 0) + affix.power
        if item.is_weapon:
            ammo = next((i for i, count in p.inventory.items()
                         if count > 0 and i.is_ammo and i.ammo_type == item.launches), None)
            score = _weapon_value(item, p, material + enchantment + powers.get('damage', 0),
                                  item.accuracy_bonus + powers.get('accuracy', 0), magic_known,
                                  offhand=slot == 'shield', ammo=ammo)
            return score + item.ac * 0.5

        defense = round(material * GAME_CONFIG.armour_weight(item.slot) + enchantment + powers.get('defense', 0), 1)
        if slot == 'shield':
            defense += skill_system.SETTINGS.shield_defense_per_rank * skill_system.rank(p, skill_system.SHIELDS)
        # AC absorbs damage on a hit. Defense avoids a fraction of incoming attacks.
        avoided_damage = max(6, p.base_attack) * (_hit_chance(defense) - 0.5)
        recovery = 10 * powers.get('health_regen', 0)
        if p.known_spells and p.max_mana > 0:
            recovery += 6 * powers.get('mana_regen', 0)
        return item.ac * 0.5 + avoided_damage + recovery

    def _equipment_upgrade(self, item: Equipment, *, buying: bool = False,
                           skip_hands: bool = False) -> tuple[float, str] | None:
        """Find the slot where the piece gives the largest improvement."""
        p = self.player
        if item.cursed and (self.knows_all or item.curse_known):
            return None
        upgrades: list[tuple[float, str]] = []
        for key in self._equipment_slots(item):
            slot = p.equipment_comp.slots[key]
            name = slot['name']
            if skip_hands and name in ('weapon', 'shield'):
                continue
            worn = slot['item']
            if worn is item or (worn is not None and (worn.cursed or (
                buying and not self.knows_all and not self.game.identification.is_fully_known(worn)
            ))):
                continue
            score = self._equipment_score(item, name)
            baseline = self._equipment_score(worn, name)
            if buying:
                for spare, count in p.inventory.items():
                    if (count > 0 and isinstance(spare, Equipment) and key in self._equipment_slots(spare)
                            and not (spare.cursed and (self.knows_all or spare.curse_known))):
                        baseline = max(baseline, self._equipment_score(spare, name))
            gain = score - baseline
            if not buying and worn is None and not item.is_weapon and gain == 0:
                # An empty slot lets the borg try jewellery whose material has yet to be identified.
                gain = 1e-8
            if gain > 1e-9:
                upgrades.append((gain, key))
        return max(upgrades, key=lambda candidate: candidate[0], default=None)

    def _hand_upgrade(self, pack: list[Equipment]) -> tuple[float, dict[str, Equipment | None]]:
        """Find the best compatible pair, letting a worn weapon move to the other hand."""
        slots = [(key, slot) for key, slot in self.player.equipment_comp.slots.items()
                 if slot['name'] in ('weapon', 'shield')]
        if len(slots) != 2:
            return 0, {}
        movable = [slot['item'] for _, slot in slots if slot['item'] is not None and not slot['item'].cursed]
        candidates = [item for item in pack if not (item.cursed and (self.knows_all or item.curse_known))]
        scores: list[list[tuple[float, Equipment | None]]] = []
        baseline = 0.0
        for key, slot in slots:
            worn, name = slot['item'], slot['name']
            current = self._equipment_score(worn, name)
            baseline += current
            ranked = [(current, worn)]
            if worn is None or not worn.cursed:
                ranked.extend((self._equipment_score(item, name), item)
                              for item in [*movable, *candidates]
                              if item is not worn and key in self._equipment_slots(item))
            # Only the top two in each hand can win, because one item may occupy only one hand.
            scores.append(sorted(ranked, key=lambda choice: choice[0], reverse=True)[:2])
        choices = ((first_value + second_value, first, second)
                   for first_value, first in scores[0] for second_value, second in scores[1]
                   if first is None or first is not second)
        best = max(choices, key=lambda choice: choice[0], default=None)
        if best is None or best[0] <= baseline + 1e-9:
            return 0, {}
        value, first, second = best
        changes = {key: item for (key, slot), item in zip(slots, (first, second)) if slot['item'] is not item}
        return value - baseline, changes

    def equip_from_pack(self) -> bool:
        """Revisit equipment after learning about gear, acquiring ammo or lifting a curse."""
        p = self.player
        pack = [item for item, count in p.inventory.items() if count > 0 and isinstance(item, Equipment)]
        dual_wield = skill_system.can_dual_wield(p)
        best: tuple[float, str, Equipment] | None = None
        for item in pack:
            if (upgrade := self._equipment_upgrade(item, skip_hands=dual_wield)) is not None:
                if best is None or upgrade[0] > best[0]:
                    best = *upgrade, item
        if dual_wield:
            gain, changes = self._hand_upgrade(pack)
            if changes and (best is None or gain > best[0]):
                for key in changes:
                    if p.equipment_comp.slots[key]['item'] is not None:
                        self.game.messages.append(p.unequip_item(key))
                for key, item in changes.items():
                    if item is not None:
                        self.game.messages.append(p.equip(item, key))
                return True
        if best is None:
            return False
        _, key, item = best
        self.game.messages.append(self.player.equip(item, key))
        return True

    def nearby_item(self) -> Optional[tuple[Item, int, int]]:
        """The closest discovered item within 12 tiles that the bot has not given up on."""
        g, p = self.game, self.player
        spots = [(i, i.x, i.y) for i in g.items
                 if i.x is not None and i.y is not None and id(i) not in self._skipped_items]
        near = [(i, x, y) for i, x, y in spots
                if (g.visible[y][x] or (i.seen and g.explored[y][x])) and chebyshev(p.x, p.y, x, y) <= 12]
        return min(near, key=lambda t: chebyshev(p.x, p.y, t[1], t[2])) if near else None

    def _superseded_equipment(self, item: Equipment) -> bool:
        """True when known, better equipment already fills every slot the piece could use."""
        ident = self.game.identification
        if not ident.is_fully_known(item) or is_artifact(item):
            return False
        slots = self._equipment_slots(item)
        for key in slots:
            slot = self.player.equipment_comp.slots[key]
            worn = slot['item']
            if (worn is None or not ident.is_fully_known(worn) or worn.cursed
                    or worn.slot != item.slot or worn.skill != item.skill or worn.launches != item.launches
                    or worn.range < item.range or worn.attack_accuracy < item.attack_accuracy
                    or worn.damage_bonus < item.damage_bonus
                    or _average_damage(worn.damage) < _average_damage(item.damage)
                    or (skill_system.is_one_handed(item) and not skill_system.is_one_handed(worn))
                    or worn.ac < item.ac or worn.defense_bonus < item.defense_bonus
                    or any(not any(b.effect == a.effect and b.power >= a.power and b.turns >= a.turns
                                   for b in worn.affixes) for a in item.affixes
                           if a.effect in ('burn', 'poison', 'freeze', 'arcane', 'health_regen', 'mana_regen'))
                    or self._equipment_score(worn, slot['name']) <= self._equipment_score(item, slot['name'])):
                return False
        return bool(slots)

    def _prayer_offering(self, minimum_chance: float) -> Equipment | None:
        """Choose expendable gear when the available offerings can make a prayer worthwhile."""
        g = self.game
        altar = features.FEATURES.altar
        offerings: list[tuple[Equipment, int, int]] = []
        for item, count in self.player.get_inventory_items():
            if isinstance(item, Equipment) and self._superseded_equipment(item):
                gain = features.sacrifice_piety(item, altar)
                if gain > 0:
                    offerings.append((item, count, gain))
        if not offerings:
            return None
        potential = min(altar.max_piety, g.piety + sum(count * gain for _, count, gain in offerings))
        if features.blessing_chance(potential, altar) < minimum_chance:
            return None
        item, _, _ = min(offerings, key=lambda offer: (-offer[2], offer[0].gold_value))
        return item

    def _path_to_altar(self) -> list[tuple[int, int]] | None:
        """Shortest safe route to an explored altar that can still answer a prayer."""
        g = self.game
        paths: list[list[tuple[int, int]]] = []
        for y, row in enumerate(g.map):
            for x, tile in enumerate(row):
                if (not g.explored[y][x] or features.feature_kind(tile, g.in_town) != 'altar'
                        or known_trap_at(g.traps, x, y) is not None):
                    continue
                state = g.features.get((x, y))
                uses = state.uses_left if state is not None else features.FEATURES.altar.prayers
                if uses > 0 and (path := safe_path(g, (x, y))) is not None:
                    paths.append(path)
        return min(paths, key=len, default=None)

    def pray_if_safe(self) -> bool:
        """On a safe dungeon turn, approach an altar, make an offering or pray with good odds."""
        g, p = self.game, self.player
        if g.in_town or g.in_overworld:
            return False
        minimum_chance = 0.8
        altar = features.FEATURES.altar
        offering = None
        if features.blessing_chance(g.piety, altar) < minimum_chance:
            offering = self._prayer_offering(minimum_chance)
            if offering is None:
                return False
        path = self._path_to_altar()
        if path is None:
            return False
        if len(path) > 1:
            x, y = path[1]
            before = (p.x, p.y, g.turn_count)
            g.player_move_or_attack(x - p.x, y - p.y)
            return (p.x, p.y, g.turn_count) != before
        if offering is not None:
            features.sacrifice(g, offering)
        else:
            features.pray(g, p.x, p.y)
        return True

    def mana_reserve(self) -> float:
        """The mana below which the bot rests: enough for ``MANA_RESERVE_CASTS`` of its cheapest
        attack or healing spell, or ``MANA_RESERVE_SHARE`` of its maximum, whichever is more.
        Zero when it knows no spell it casts in a fight (a racial spell it never uses)."""
        p = self.player
        costs = [s.mana_cost for sid in p.known_spells if (s := self._spell(sid)) is not None
                 and s.effect in ('damage', 'poison', 'heal')]
        if not costs or p.max_mana <= 0:
            return 0.0
        return min(p.max_mana * REST_MANA_TARGET,
                   max(MANA_RESERVE_CASTS * min(costs), p.max_mana * MANA_RESERVE_SHARE))

    def low_mana(self) -> bool:
        return self.player.mana < self.mana_reserve()

    def needs_rest(self, mana: bool = True) -> bool:
        """Rest below 70% health or below the mana reserve (``mana=False``: health only); when
        hungry with no food, only below 40% health (resting burns food the bot does not have,
        so it goes looking instead)."""
        p = self.player
        if p.hunger_state_name in HUNGRY_STATES:
            return p.health < p.max_health * 0.4
        return p.health < p.max_health * 0.7 or (mana and self.low_mana())

    def rest(self) -> bool:
        """Rest to full health and ``REST_MANA_TARGET`` of mana (full mana is rarely worth the
        wait). Returns whether any turns passed."""
        g = self.game
        before = g.turn_count
        g.rest_until_healed(mana_fraction=REST_MANA_TARGET)
        return g.turn_count > before

    def _shop_equipment_gain(self, item: Equipment) -> float:
        """Buy only a known upgrade that can be equipped and used."""
        ident = self.game.identification
        if not (self.knows_all or ident.is_fully_known(item)) or item.cursed:
            return 0.0
        if item.launches is not None and not any(
            i.ammo_type == item.launches and count > 0 for i, count in self.player.get_inventory_items()
        ):
            return 0.0
        upgrade = self._equipment_upgrade(item, buying=True)
        return upgrade[0] if upgrade is not None else 0.0

    def _shop_purchase(self, shop: Shop) -> tuple[int, int, int] | None:
        """Return the priority, price and index of an affordable purchase the borg can use."""
        p = self.player
        charisma, appearance = p.get_stat('charisma'), p.get_stat('appearance')
        bargain = perks.bargain(p)
        if shop.kind.is_temple:
            needs = {
                'cure_poison': p.poisoned,
                'heal': p.health < p.max_health * 0.5,
                'remove_curse': any(i.curse_known and i.cursed for i in p.get_equipped_items().values()),
            }
            for index, service in enumerate(shop.kind.services):
                price = shop.service_price(service, charisma, appearance, bargain)
                if needs.get(service.effect) and price <= p.money:
                    return 0, price, index
            return None

        supplies = {'satiate': 2, 'heal': 2, 'cure_poison': 1}
        supplies.update({'light': 1, 'detect_magic': 1, 'remove_curse': 1})
        if self.game.in_town:
            supplies['recall'] = 2
        if not self.knows_all:
            supplies['identify'] = 1
        if p.known_spells:
            supplies['restore_mana'] = 2
        carried = dict.fromkeys(supplies, 0)
        launcher = self.game.missile_weapon()
        ammo_type = launcher.launches if launcher is not None else None
        ammo_count = 0
        for item, count in p.get_inventory_items():
            effect = item.effect_type
            if effect is not None and effect in carried and self._known(item):
                carried[effect] += count
            if ammo_type is not None and item.ammo_type == ammo_type:
                ammo_count += count

        choices: list[tuple[int, int, int]] = []
        gear: list[tuple[float, int, int]] = []
        for index, entry in enumerate(shop.stock):
            price = shop.price_of(entry, charisma, appearance, bargain)
            if entry.count <= 0 or price > p.money or not self._known(entry.item):
                continue
            item = entry.item
            effect = item.effect_type
            if effect is not None and effect in supplies and carried[effect] < supplies[effect]:
                if effect in ('satiate', 'heal') and carried[effect] == 0:
                    priority = 1
                else:
                    priority = 2 if effect == 'recall' else 3
            elif (effect == 'learn_spell' and (self._study_chance(item) or 0) >= 0.65
                  and all(i.name != item.name for i in p.inventory)):
                priority = 3
            elif item.is_ammo and item.ammo_type == ammo_type and ammo_count < 10:
                priority = 2
            elif isinstance(item, Equipment) and (gain := self._shop_equipment_gain(item)) > 0:
                gear.append((-gain, price, index))
                continue
            else:
                continue
            choices.append((priority, price, index))
        if gear:
            _, price, index = min(gear)
            choices.append((2, price, index))
        return min(choices, default=None)

    def _path_to_shop(self, shop: Shop) -> list[tuple[int, int]] | None:
        """Find a route to the counter that never deliberately steps on a found trap."""
        g, p = self.game, self.player
        target = (shop.x, shop.y)
        path = g.find_path((p.x, p.y), target)
        if path is None or not any(known_trap_at(g.traps, x, y) for x, y in path[1:]):
            return path
        # The trap-safe walker can't enter a shopkeeper's tile. Find a safe route to a
        # neighboring tile, from which the ordinary bump opens the counter.
        approaches = [
            route for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))
            if 0 <= (x := shop.x + dx) < g.width and 0 <= (y := shop.y + dy) < g.height
            and (g.is_valid_move(x, y) or (g.map[y][x] == '+' and (x, y) not in g.locked_doors))
            and known_trap_at(g.traps, x, y) is None
            and (route := safe_path(g, (x, y))) is not None
        ]
        return min(approaches, key=len) + [target] if approaches else None

    def shop_if_safe(self) -> bool:
        """Take a step toward a useful shop or make one transaction at its counter."""
        g, p = self.game, self.player
        if not g.shops or g.in_overworld or self.under_fire() or self.seen_enemies():
            return False
        choices: list[tuple[int, int, Shop, int | Equipment, list[tuple[int, int]]]] = []
        for shop in g.shops.values():
            if not (g.in_town or g.explored[shop.y][shop.x]):
                continue
            purchase = self._shop_purchase(shop)
            if purchase is None and (shop.kind.is_temple or (
                not g.in_town and chebyshev(p.x, p.y, shop.x, shop.y) > 1
            )):
                continue
            if purchase is None:
                surplus = max(
                    (i for i in p.inventory if isinstance(i, Equipment) and self._superseded_equipment(i)),
                    key=lambda i: sell_offer(i, 1, p), default=None,
                )
                if surplus is None or sell_offer(surplus, 1, p) <= 0:
                    continue
                priority, price, trade = 4, 0, surplus
            else:
                priority, price, trade = purchase
            path = self._path_to_shop(shop)
            if path is not None and len(path) >= 2:
                choices.append((priority, price, shop, trade, path))
        if not choices:
            return False

        _, _, shop, trade, path = min(choices, key=lambda choice: (choice[0], choice[1], len(choice[4])))
        x, y = path[1]
        if (x, y) == (shop.x, shop.y) and 'charisma' not in p.temporary_boosts:
            drink = self._find(lambda item: item.effect_type == 'boost_charisma')
            if drink is not None:
                charisma, appearance = p.get_stat('charisma'), p.get_stat('appearance')
                bargain = perks.bargain(p)
                boosted = charisma + (drink.value or 0)
                if isinstance(trade, Equipment):
                    worthwhile = sell_offer(trade, 1, p, boosted) > sell_offer(trade, 1, p)
                elif shop.kind.is_temple:
                    service = shop.kind.services[trade]
                    worthwhile = (shop.service_price(service, boosted, appearance, bargain)
                                  < shop.service_price(service, charisma, appearance, bargain))
                else:
                    entry = shop.stock[trade]
                    value = item_value(entry.item, shop.unit_count(entry))
                    worthwhile = (buy_price(value, boosted, shop.markup, appearance=appearance,
                                            bargain=bargain)
                                  < shop.price_of(entry, charisma, appearance, bargain))
                if worthwhile:
                    self._use(drink)
                    return True
        before = (p.x, p.y, g.turn_count, g.town.talked)
        g.player_move_or_attack(x - p.x, y - p.y)
        if (x, y) != (shop.x, shop.y) or g.active_shop is not shop:
            # A conversation costs no turn, but the next bump can swap places with the NPC.
            return before != (p.x, p.y, g.turn_count, g.town.talked)
        try:
            if isinstance(trade, Equipment):
                g.messages.append(sell(shop, trade, p))
            elif shop.kind.is_temple:
                g.messages.append(buy_service(shop, trade, p))
            else:
                item = shop.stock[trade].item
                g.messages.append(buy(shop, trade, p))
                if isinstance(item, Equipment) or item.is_ammo:
                    self.equip_from_pack()
        finally:
            g.close_shop()
        return True

    def train_if_useful(self) -> bool:
        """Take a step toward a trainer of a skill the borg already has (the best first) or buy one
        lesson, while a lesson costs at most half its purse."""
        g, p = self.game, self.player
        if self.under_fire() or self.seen_enemies():
            return False
        lessons = [(-skill_system.value(p, skill), skill, npc)
                   for npc in g.town.npcs if npc.trainer in training.TRAINERS
                   for skill in training.TRAINERS[npc.trainer].skills
                   if skill_system.value(p, skill) >= skill_system.RANK_POINTS and skill not in TRAVEL_SKILLS
                   and training.lesson_points(p, skill) and training.lesson_price(p, skill) * 2 <= p.money]
        for _, skill, npc in sorted(lessons, key=lambda lesson: lesson[:2]):
            path = g.find_path((p.x, p.y), (npc.x, npc.y))
            if path is None or len(path) < 2:
                continue
            x, y = path[1]
            if (x, y) == (npc.x, npc.y):
                g.messages.append(training.train(p, skill))
                return True
            before = (p.x, p.y, g.turn_count, g.town.talked)
            g.player_move_or_attack(x - p.x, y - p.y)
            return before != (p.x, p.y, g.turn_count, g.town.talked)
        return False

    def dungeon_finished(self, site_id: str) -> bool:
        """Nothing left to do in dungeon ``site_id``: its seal shard is claimed, or it is the main
        dungeon and the borg has been as deep as its seal lets anyone go."""
        g = self.game
        if site_id != g.world.primary_dungeon:
            return site_id in g.cleared_dungeons
        site = g.world.locations[site_id]
        final = site.final_depth or g.game_config.final_depth
        return not self._training and bool(g.seals_left()) and g.max_depth >= final - 1

    def avoiding(self, site_id: str) -> bool:
        """The borg fled dungeon ``site_id`` by Recall twice within the last RETREAT_LEVELS
        character levels."""
        recent = [lvl for lvl in self._retreats.get(site_id, ()) if lvl > self.player.level - RETREAT_LEVELS]
        return len(recent) >= 2

    def next_dungeon(self) -> str:
        """Where to go from the overworld: the shallowest unconquered side dungeon the borg has
        been deep enough for (its first level at most one past the deepest reached) and has not
        fled lately, else the main dungeon, else the shallowest such side dungeon. When every
        unconquered dungeon is one it fled, it trains in the main dungeon."""
        g = self.game
        primary = g.world.primary_dungeon
        left = [site for site in g.seals_left() if not self.avoiding(site.id)]
        reachable = [site for site in left if site.first_depth <= g.max_depth + 1]
        if reachable:
            return reachable[0].id
        if not self.dungeon_finished(primary) and not self.avoiding(primary):
            return primary
        if left:
            return left[0].id
        self._training = bool(g.seals_left())
        return primary

    def climb_out(self) -> Optional[str]:
        """Walk to the known up stair and take it (out of the dungeon from its first level)."""
        g, p = self.game, self.player
        x, y = g.stairs_up_x, g.stairs_up_y
        if x is None or y is None or not g.explored[y][x]:
            return 'no way up found'
        if (p.x, p.y) == (x, y):
            g.use_stairs('up')
            return None
        before = (p.x, p.y, g.turn_count)
        g.walk_to(x, y)
        if ((p.x, p.y, g.turn_count) != before or self.clear_trap_in_way((x, y))
                or self.open_locked_door_in_way((x, y))):
            return None
        return 'no route to the up stair'

    def descend(self) -> bool:
        """Walk to the known down stair and take it; False when there is none to take."""
        g, p = self.game, self.player
        if g.is_final_depth() or g.descent_sealed() or g.stairs_x is None or g.stairs_y is None:
            return False
        if not g.explored[g.stairs_y][g.stairs_x]:
            return False
        if (p.x, p.y) != (g.stairs_x, g.stairs_y):
            before = (p.x, p.y, g.turn_count)
            g.walk_to(g.stairs_x, g.stairs_y)
            if (p.x, p.y, g.turn_count) == before:
                # Opening a door takes a turn. A found trap can block walking without one.
                return self.clear_trap_in_way((g.stairs_x, g.stairs_y))
        if (p.x, p.y) == (g.stairs_x, g.stairs_y):
            g.next_level()
        return True

    def _path_through_traps(self, target: tuple[int, int],
                            locked: bool = False) -> Optional[list[tuple[int, int]]]:
        """Shortest walk to ``target`` that may cross found traps, and with ``locked`` locked
        doors (BFS, the player's tile first)."""
        g, p = self.game, self.player
        start = (p.x, p.y)
        prev: dict[tuple[int, int], Optional[tuple[int, int]]] = {start: None}
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            if cur == target:
                path: list[tuple[int, int]] = []
                node: Optional[tuple[int, int]] = cur
                while node is not None:
                    path.append(node)
                    node = prev[node]
                return path[::-1]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nxt = (cur[0] + dx, cur[1] + dy)
                    if nxt in prev:
                        continue
                    nx, ny = nxt
                    if g.is_valid_move(nx, ny) or (
                            0 <= nx < g.width and 0 <= ny < g.height
                            and g.map[ny][nx] == '+' and (locked or nxt not in g.locked_doors)):
                        prev[nxt] = cur
                        queue.append(nxt)
        return None

    def open_locked_door_in_way(self, target: tuple[int, int]) -> bool:
        """The way to ``target`` is shut by a locked door: walk up to it and pick or bash it.
        False when no locked door is in the way."""
        g, p = self.game, self.player
        path = self._path_through_traps(target, locked=True)
        if path is None:
            return False
        door = next((i for i, tile in enumerate(path) if tile in g.locked_doors), None)
        if door is None:
            return False
        before = path[door - 1]
        if before != (p.x, p.y):
            start = (p.x, p.y, g.turn_count)
            g.walk_to(*before)
            return (p.x, p.y, g.turn_count) != start or self.clear_trap_in_way(before)
        g.try_locked_door(*path[door])
        return True

    def clear_trap_in_way(self, target: Optional[tuple[int, int]] = None) -> bool:
        """Exploring (or the way to ``target``) is blocked only by found traps: walk up to the
        first one on the way, try to disarm it (three tries), then step over it. False when no
        trap is in the way."""
        g = self.game
        if target is None:
            target = g.find_nearest_unexplored(cross_traps=True)
        if target is None:
            return False
        path = self._path_through_traps(target)
        if path is None:
            return False
        for i, (x, y) in enumerate(path[1:], start=1):
            trap = known_trap_at(g.traps, x, y)
            if trap is None:
                continue
            before = path[i - 1]
            if before != (self.player.x, self.player.y):
                g.walk_to(*before)
                return True
            tries = self._disarm_tries.get(id(trap), (trap, 0))[1]
            if tries < 3:
                self._disarm_tries[id(trap)] = (trap, tries + 1)
                g.disarm_trap(trap)
            else:  # the second move steps onto it
                dx, dy = x - before[0], y - before[1]
                g.player_move_or_attack(dx, dy)
                if not g.game_over and (self.player.x, self.player.y) == before:
                    g.player_move_or_attack(dx, dy)
            return True
        return False

    def force_descend(self) -> None:
        """No stair found (or out of time on the level): go down from where the bot stands."""
        self.result.forced_descents += 1
        self.game.next_level()

    def spend_skill_points(self) -> None:
        """Put level-up points into the best fighting skill the character already has (its class's); from
        level 10 first into what the nearest mastery still needs."""
        while self.takes_perks and self.player.skills.points and (skill := masteries.skill_to_raise(self.player)):
            if not skill_system.spend_points(self.player, skill)[0]:
                return  # save up for it
        self.spend_skill_points_of(self.player)

    @staticmethod
    def spend_skill_points_of(p: Entity) -> None:
        """``spend_skill_points`` for any character (the pace probe has no game)."""
        while p.skills.points > 0:
            owned = sorted((v // skill_system.RANK_POINTS, n) for n, v in p.skills.values.items()
                           if v >= skill_system.RANK_POINTS and n not in TRAVEL_SKILLS)
            for _, name in reversed(owned):
                ok, _msg = skill_system.spend_points(p, name)
                if ok:
                    break
            else:
                return

    @staticmethod
    def spend_stat_picks(player: Entity) -> None:
        """Finish any pending stat choices, favoring the class's attack and staying power."""
        priorities = LEVEL_STAT_PRIORITIES.get(player.player_class, ('strength', 'constitution'))
        while player.stats.pending_stat_levels:
            for stat in priorities:
                if player.choose_level_stat(stat):
                    break

    # -- the loop ----------------------------------------------------------
    def step(self) -> Optional[str]:
        """Play one decision. Returns why the borg stops (it has nothing left to do), else None."""
        g = self.game
        self.note_fire()
        enemies = self.seen_enemies()
        last_seen = self._last_seen_target
        self._last_seen_target = None
        if enemies:
            hurt = self.player.health / self.player.max_health
            held = (blocker(self.player, 'melee') is not None or blocker(self.player, 'move') is not None
                    or behaves(self.player, 'stumble'))
            if ((hurt < 0.5 or held) and self.use_perk('heal', enemies) or self.heal_if_low(0.35)
                    or hurt < 0.35 and self.use_perk('escape', enemies) or self.recall_if_useful(threatened=True)
                    or self.blink_away(enemies, 0.35) or self.cure_if_poisoned()
                    or self.eat_if_hungry(FAMISHED_STATES) or self.restore_mana_if_dry()
                    or self.boost_for_fight(enemies)):
                return
            self.fight(enemies)
            return None
        if self.eat_if_hungry() or self.cure_if_poisoned() or self.heal_if_low(0.3):
            return None
        if blocker(self.player, 'move') is not None or behaves(self.player, 'stumble'):
            g.process_turn()  # rooted or confused with nobody about: let it pass before walking on
            return None
        if g.in_town:
            self._food_trip = False
            if g.player_has_quest_artifact():
                return self.leave_town()
            if not self.under_fire() and (self.use_utility() or self.equip_from_pack()
                                          or self.identify_if_useful() or self.study_if_useful()
                                          or self.shop_if_safe() or self.train_if_useful()):
                return None
            # Town rests are for health only: the walk out and the dungeon's rests refill mana.
            if self.needs_rest(mana=False) and not self.under_fire() and self.rest():
                return None
            if self.recall_if_useful(threatened=self.under_fire()):
                return None
            return self.leave_town()
        if g.in_overworld:
            if self.recall_if_useful(threatened=self.under_fire()):
                return None
            destination = self.next_dungeon()
            if g.player_has_quest_artifact() or self._should_visit_millhaven():
                destination = g.world.town_id
            site = g.world.locations[destination]
            before = (self.player.x, self.player.y)
            if before == site.position:
                g.use_stairs('down')
            else:
                g.walk_to(*site.position)
            if not g.in_overworld or (self.player.x, self.player.y) != before or g.enemies:
                return None
            return f'no route to {site.name}'
        if self.recall_if_useful(threatened=self.under_fire()):
            return None
        if g.player_has_quest_artifact() and not self.under_fire():
            x, y = g.stairs_up_x, g.stairs_up_y
            if x is not None and y is not None and g.explored[y][x]:
                if (self.player.x, self.player.y) == (x, y):
                    g.use_stairs('up')
                    return None
                before = (self.player.x, self.player.y, g.turn_count)
                g.walk_to(x, y)
                if (self.player.x, self.player.y, g.turn_count) != before or self.clear_trap_in_way((x, y)):
                    return None
        if last_seen is not None:
            # Finish the pursuit to the last visible tile so a corner can't send us
            # straight back to exploring the way we came.
            before = (self.player.x, self.player.y)
            if before != last_seen:
                g.walk_to(*last_seen)
                if (self.player.x, self.player.y) != before or self.seen_enemies():
                    return None
        if self.pick_up_here():
            return None
        under_fire = self.under_fire()
        if under_fire:
            self.result.under_fire_steps += 1
        elif self.pray_if_safe():
            return None
        if (not under_fire and self.player.health < self.player.max_health * 0.6
                and self.use_perk('recover', enemies)):
            return None
        if self.needs_rest() and not under_fire and self.rest():
            return None
        if not under_fire and (self.use_utility() or self.equip_from_pack() or self.identify_if_useful()
                               or self.study_if_useful() or self.shop_if_safe() or self.try_unknown()):
            return None
        spot = self.nearby_item()
        if spot is not None:
            item, ix, iy = spot
            before = (self.player.x, self.player.y, g.turn_count)
            g.walk_to(ix, iy)
            if (self.player.x, self.player.y, g.turn_count) == before:
                self._skipped_items[id(item)] = item
            return None
        over_time = self.forced_descent and g.turn_count - self._level_start > self.turns_per_level
        target = None if over_time else g.find_nearest_unexplored()
        if target is not None:
            before = (self.player.x, self.player.y)
            g.walk_to(*target)
            if (self.player.x, self.player.y) == before:
                g.explored[target[1]][target[0]] = True  # unreachable: stop aiming at it
            return None
        if not over_time and self.clear_trap_in_way():
            return None
        if self._training and g.descent_sealed():
            self._training = False  # as deep as training goes: try the dungeons again
        if not self.forced_descent and self.dungeon_finished(g.dungeon_id):
            return self.climb_out()  # on to the next dungeon
        if g.is_final_depth():
            return 'final level explored'
        if self.descend():
            return None
        if not self.forced_descent:
            return 'no way down found'
        self.force_descend()
        return None

    def out_of_food(self) -> bool:
        """Hungry with nothing known to eat."""
        return (self.player.hunger_state_name in HUNGRY_STATES
                and self._find(lambda item: item.effect_type == 'satiate') is None)

    def _should_visit_millhaven(self) -> bool:
        """Stop in Millhaven for food the borg lacks (at most once per FOOD_STOP_TURNS), or on the
        way to a first dungeon for an affordable escape scroll."""
        g, p = self.game, self.player
        if self._food_trip:
            return True
        if (self._find(lambda item: item.effect_type == 'satiate') is None
                and g.turn_count - self._food_stop >= FOOD_STOP_TURNS):
            self._food_stop, self._food_trip = g.turn_count, True
            return True
        if (g.last_dungeon_visit is not None or g.world.town_id in g.town_cache
                or self._find(lambda item: item.effect_type == 'recall') is not None):
            return False
        scroll = next((item for item in all_consumables if item.effect_type == 'recall'), None)
        return scroll is not None and p.money >= buy_price(
            item_value(scroll), p.get_stat('charisma'), appearance=p.get_stat('appearance'),
            bargain=perks.bargain(p),
        )

    def leave_town(self) -> Optional[str]:
        """Walk to the town gate and leave."""
        g, p = self.game, self.player
        if g.town_gate is None:
            return 'no town gate found'
        if (p.x, p.y) == g.town_gate:
            g.use_stairs('up')
        else:
            before = (p.x, p.y, g.turn_count, g.town.talked)
            g.walk_to(*g.town_gate)
            # Talking to someone in the way takes no turn; the next try trades places with them.
            if g.in_town and (p.x, p.y, g.turn_count, g.town.talked) == before:
                return 'no route to the town gate'
        return None

    def play_turn(self) -> Optional[str]:
        """One decision plus the bookkeeping around it: skill points, a new level, the boss, a
        borg that makes no progress. Returns why the borg stops, else None."""
        g = self.game
        if self._depth is None:
            self._depth, self._level_start = g.dungeon_level, g.turn_count
            self._site = g.dungeon_id
        self.spend_stat_picks(self.player)
        if self.takes_perks:
            self.choose_perks()
        stop = self.step()
        self.spend_stat_picks(self.player)
        self.spend_skill_points()
        if self.takes_perks:
            self.choose_perks()
        if stop is not None:
            return stop
        if (g.dungeon_level, g.dungeon_id) != (self._depth, self._site):  # stairs, a forced descent, a pit
            if self._depth > 0:
                self.result.turns_per_depth[self._depth] = g.turn_count - self._level_start
                self.result.level_at_depth[self._depth] = self.player.level
            self._level_start = g.turn_count
            self._skipped_items.clear()
            self._searched_magic.clear()
            self._last_seen_target = None
            self._depth = g.dungeon_level
            self._site = g.dungeon_id
        if self.forced_descent and g.is_final_depth() and any(
            m.final_boss and m.name in g.slain_uniques for m in all_monsters
        ):
            return 'boss slain'
        now = (g.turn_count, g.dungeon_level, self.player.x, self.player.y, len(g.enemies))
        self._idle = self._idle + 1 if now == self._last else 0
        self._last = now
        if self._idle >= 50:
            g.process_turn()  # nothing the borg tries changes anything: let time pass
        if self._idle >= 200:
            return 'stuck'
        return None

    def run(self) -> BorgStats:
        """Play from the dungeon entrance until death, the turn cap or nothing left to do."""
        g = self.game
        g.enter_dungeon()
        while not g.game_over and not g.quit and g.turn_count < self.max_turns:
            stop = self.play_turn()
            if stop is not None:
                self.result.end = stop
                break
        r = self.result
        r.depth = max(g.dungeon_level, g.max_depth)
        r.level = self.player.level
        r.turns = g.turn_count
        if g.game_over and not g.victory:
            r.end = 'died'
            r.killed_by = g.killed_by or 'something'
        elif not r.end:
            r.end = 'turn cap'
        r.food_left = sum(c for i, c in self.player.get_inventory_items() if i.effect_type == 'satiate')
        r.skill_values = {k: v for k, v in self.player.skills.values.items() if v > 0}
        return r

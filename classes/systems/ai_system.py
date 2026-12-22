from __future__ import annotations

from classes import effects, perks
from classes import rng as random
from collections import deque
from typing import TYPE_CHECKING, Protocol

from classes.message_log import with_article
from classes.overworld import DUNGEON_TILE, TOWN_TILE, WORLD_WALKABLE
from classes.stat_effects import resists_drain

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.combat_system import CombatSystem
    from classes.spell_system import Spell
    from classes.item import Item

# Noise levels emitted by various actions
FOOTSTEP_NOISE: float = 2.0
DOOR_NOISE: float = 5.0
COMBAT_NOISE: float = 10.0
_SHOUT_NOISE: float = 8.0
_ALERT_NOISE_THRESHOLD: float = 8.0

SLEEP_SPAWN_CHANCE: float = 0.40

# Pack members within this many tiles of an alerted member join the hunt.
PACK_ALERT_RADIUS: int = 8
# An idle pack member farther than this from its nearest mate walks back towards it.
PACK_COHESION: int = 2
# Actions a thief flees for after stealing gold.
THIEF_FLEE_TURNS: int = 20
# Chance per action that an alert caster with a usable spell casts it.
MONSTER_CAST_CHANCE: float = 0.35
# A caster below this share of its health casts a healing spell when it knows one.
MONSTER_HEAL_BELOW: float = 0.5
# Tiles monsters can step on (open doors included).
_WALKABLE = ('.', '/')
_STAIRS = ('<', '>')
# On the overworld they step on any open country, but not onto a town or dungeon.
_OPEN_COUNTRY = WORLD_WALKABLE - {TOWN_TILE, DUNGEON_TILE}

# Monster ecology (``uses_items`` flag): a monster below this share of its health drinks a
# healing potion it carries, with this chance per action.
MONSTER_QUAFF_BELOW: float = 0.4
MONSTER_QUAFF_CHANCE: float = 0.5
# An idle item user picks up a wanted item on its tile with this chance per action, and walks
# to one it sees within ITEM_SEEK_RADIUS tiles.
MONSTER_PICKUP_CHANCE: float = 0.5
ITEM_SEEK_RADIUS: int = 5
# A fleeing monster heads for a stair within this many steps and leaves the level from it.
STAIR_FLEE_RADIUS: int = 8


class _GameLike(Protocol):
    player: Entity
    @property
    def messages(self) -> list[str]: ...
    map: list[list[str]]
    combat_system: CombatSystem
    enemies: list[Entity]
    noise_events: list[tuple[int, int, float]]
    killed_by: str
    in_overworld: bool
    width: int
    height: int
    visible: list[list[bool]]
    in_overworld: bool

    def distance(self, entity1: Entity, entity2: Entity) -> float: ...
    def has_line_of_sight(self, x1: int, y1: int, x2: int, y2: int) -> bool: ...
    def get_flow_next_step(self, enemy: Entity) -> tuple[int, int] | None: ...
    items: list[Item]

    def handle_player_death(self) -> None: ...
    def invalidate_flow_field(self) -> None: ...
    def emit_noise(self, x: int, y: int, level: float) -> None: ...
    def item_name(self, item: Item) -> str: ...
    def drop_carried(self, enemy: Entity) -> None: ...
    def enemy_died(self, enemy: Entity) -> None: ...


class AISystem:
    def run_action(self, enemy: Entity, game: _GameLike) -> None:
        state = enemy.ai_state.state

        if state == "asleep":
            self._check_wake(enemy, game)
            return

        if enemy.status_comp.effects and self._controlled(enemy, game):
            return

        if self._try_quaff(enemy, game):
            return

        if state == "idle":
            self._check_wake(enemy, game)
            if enemy.ai_state.state == "idle":
                if self._can_see_player(enemy, game):
                    self._become_alert(enemy, game, reason="spots")
                else:
                    if not self._try_pick_up(enemy, game):
                        self._wander(enemy, game)
                    return
            state = enemy.ai_state.state

        if state == "fleeing":
            self._flee_or_recover(enemy, game)
            return

        if state == "alert":
            if not self._can_perceive_player(enemy, game):
                self._wander(enemy, game)
                return
            if enemy.has_flag('pack') and self._can_see_player(enemy, game):
                self._alert_pack(enemy, game)  # the pack shares what one of them sees
            if self._should_flee(enemy):
                self._start_fleeing(enemy, game)
                self._flee_or_recover(enemy, game)
                return
            adjacent = (game.distance(enemy, game.player) <= 1 and
                        game.has_line_of_sight(enemy.x, enemy.y, game.player.x, game.player.y))
            if self._try_cast(enemy, game):
                return
            if adjacent:
                self._melee(enemy, game)
            elif not self._try_shoot(enemy, game):
                next_pos = game.get_flow_next_step(enemy)
                if next_pos:
                    if game.map[next_pos[1]][next_pos[0]] == '+':
                        game.map[next_pos[1]][next_pos[0]] = '/'
                        game.invalidate_flow_field()
                    else:
                        self._move(enemy, next_pos)

    # ------------------------------------------------------------------
    # Status effects (``classes/effects.py``)
    # ------------------------------------------------------------------

    def _controlled(self, enemy: Entity, game: _GameLike) -> bool:
        """True if an effect decided this action: stunned or asleep it is lost, a confused monster
        may stumble, a charmed one serves the player, a frightened one runs and never fights."""
        if effects.blocker(enemy, 'act') is not None:
            return True
        stumble = effects.stumble(enemy)
        if stumble is not None:
            self._step_if_free(enemy, game, enemy.x + stumble[0], enemy.y + stumble[1])
            return True
        if effects.behaves(enemy, 'serve'):
            self._serve(enemy, game)
            return True
        if effects.behaves(enemy, 'flee'):
            step = self._flee_step(enemy, game)
            if step is not None:
                self._move(enemy, step)
            return True
        return False

    def _serve(self, enemy: Entity, game: _GameLike) -> None:
        """A charmed monster attacks the nearest other monster it sees, else keeps to the player.
        The player gets the credit for what it kills."""
        foes = [
            e for e in game.enemies
            if e is not enemy and e.health > 0 and not effects.behaves(e, 'serve')
            and game.distance(enemy, e) <= enemy.perception and game.has_line_of_sight(enemy.x, enemy.y, e.x, e.y)
        ]
        foe = min(foes, key=lambda e: game.distance(enemy, e), default=None)
        if foe is None:
            if game.distance(enemy, game.player) > 2:
                self._step_towards(enemy, game, game.player.x, game.player.y)
        elif game.distance(enemy, foe) > 1:
            self._step_towards(enemy, game, foe.x, foe.y)
        else:
            defeated = game.combat_system.combat(enemy, foe, game.messages)
            game.emit_noise(enemy.x, enemy.y, COMBAT_NOISE)
            if defeated:
                game.enemy_died(foe)

    @staticmethod
    def _move(enemy: Entity, spot: tuple[int, int]) -> None:
        """Every step a monster takes goes through here: a rooted one stays where it is."""
        if effects.blocker(enemy, 'move') is None:
            enemy.x, enemy.y = spot

    def _step_if_free(self, enemy: Entity, game: _GameLike, x: int, y: int) -> None:
        occupied = {(e.x, e.y) for e in game.enemies if e is not enemy}
        if self._free(x, y, game, occupied):
            self._move(enemy, (x, y))

    @staticmethod
    def _can_perceive_player(enemy: Entity, game: _GameLike) -> bool:
        """False when the monster is blind or the player invisible, unless they are side by side."""
        if effects.blocker(enemy, 'see') is None and not effects.is_invisible(game.player):
            return True
        return game.distance(enemy, game.player) <= 1

    # ------------------------------------------------------------------
    # Attacks
    # ------------------------------------------------------------------

    def _melee(self, enemy: Entity, game: _GameLike) -> None:
        player = game.player
        health_before = player.health
        defeated = game.combat_system.combat(enemy, player, game.messages)
        game.emit_noise(enemy.x, enemy.y, COMBAT_NOISE)
        if defeated:
            game.killed_by = enemy.name
            game.handle_player_death()
        elif player.health < health_before:
            self._apply_on_hit(enemy, game)

    def _apply_on_hit(self, enemy: Entity, game: _GameLike) -> None:
        """Extra effects of a melee hit that landed (poison, stat drain, gold theft)."""
        player = game.player
        for effect in enemy.abilities.on_hit:
            if random.random() >= effect.chance:
                continue
            if effect.kind == 'poison':
                player.apply_poison(effect.amount, max(1, effect.duration))
                game.messages.append(f"The {enemy.name}'s attack poisons you!")
            elif effect.kind == 'drain':
                if resists_drain(player.get_stat('willpower')):
                    game.messages.append(f"You resist the {enemy.name}'s draining touch.")
                    continue
                current = getattr(player.stats, effect.stat)
                lowered = max(1, current - max(1, int(effect.amount)))
                if lowered < current:
                    setattr(player.stats, effect.stat, lowered)
                    game.messages.append(f"You feel your {effect.stat} drain away!")
            elif effect.kind == 'status':
                effects.inflict(player, effect.status, game.messages, effect.duration or None, effect.amount or None,
                                source=enemy.name)
            elif effect.kind == 'steal_gold':
                stolen = min(player.money, random.randint(1, max(1, int(effect.amount))))
                if stolen > 0:
                    player.money -= stolen
                    enemy.gold_reward += stolen
                    enemy.money += stolen  # of the reward, what is the player's own
                    game.messages.append(f"The {enemy.name} steals {stolen} gold and runs!")
                    enemy.ai_state.state = "fleeing"
                    enemy.ai_state.flee_turns = THIEF_FLEE_TURNS
                    return

    def _try_shoot(self, enemy: Entity, game: _GameLike) -> bool:
        """Shoot at the player if this monster has a ranged attack, sees the player and has a clear
        line; True if it did."""
        from classes.ranged import trace_flight
        from classes.targeting import blocking_tiles
        ranged = enemy.abilities.ranged
        if ranged is None:
            return False
        player = game.player
        dist = max(abs(enemy.x - player.x), abs(enemy.y - player.y))
        if not 2 <= dist <= ranged.range:
            return False
        if not game.has_line_of_sight(enemy.x, enemy.y, player.x, player.y):
            return False  # it may shoot from the player's dark, never from beyond its own sight
        others = [e for e in game.enemies if e is not enemy]
        flight = trace_flight(game.map, (enemy.x, enemy.y), (player.x, player.y), [player, *others], ranged.range,
                              blocking_tiles(game.in_overworld))
        if flight.target is not player:
            return False  # a wall, a door or another monster is in the way
        game.messages.append(f"The {enemy.name} fires {with_article(ranged.ammo_name)}.")
        game.emit_noise(enemy.x, enemy.y, COMBAT_NOISE * 0.6)
        _, defeated = game.combat_system.ranged_attack(
            enemy, player, {'min': ranged.damage_min, 'max': ranged.damage_max},
            dist, game.messages, ranged.ammo_name,
        )
        if defeated:
            game.killed_by = enemy.name
            game.handle_player_death()
        return True

    def usable_spells(self, enemy: Entity, game: _GameLike) -> list[Spell]:
        """Spells ``enemy`` could cast at the player right now (mana, range, a clear line)."""
        from classes.spell_system import beam_hits, get_spell
        from classes.ranged import trace_flight
        from classes.targeting import blocking_tiles
        player = game.player
        origin = (enemy.x, enemy.y)
        dist = max(abs(enemy.x - player.x), abs(enemy.y - player.y))
        others = [e for e in game.enemies if e is not enemy]
        blocking = blocking_tiles(game.in_overworld)
        usable: list[Spell] = []
        for spell_id in enemy.abilities.spells:
            spell = get_spell(spell_id)
            if spell is None or spell.mana_cost > enemy.mana:
                continue
            if spell.targeting == 'self':
                if (spell.effect == 'heal' and self._health_fraction(enemy) < MONSTER_HEAL_BELOW
                        or spell.effect == 'status' and not enemy.has_effect(spell.status)):
                    usable.append(spell)
                continue
            if dist > spell.range or not game.has_line_of_sight(enemy.x, enemy.y, player.x, player.y):
                continue
            if spell.targeting == 'ball' and dist <= spell.radius:
                continue  # it would catch the caster in the burst
            if spell.targeting == 'beam':
                _, hits = beam_hits(game.map, origin, (player.x, player.y), [player, *others], spell.range, blocking)
                if player not in hits:
                    continue
            else:
                flight = trace_flight(game.map, origin, (player.x, player.y), [player, *others], spell.range, blocking)
                if flight.target is not player:
                    continue
            usable.append(spell)
        return usable

    def _try_cast(self, enemy: Entity, game: _GameLike) -> bool:
        """Cast one of the monster's spells (same rules as the player's); True if it did."""
        from classes.spell_system import cast
        if not enemy.abilities.spells or effects.blocker(enemy, 'cast') is not None:
            return False
        usable = self.usable_spells(enemy, game)
        if not usable or random.random() >= MONSTER_CAST_CHANCE:
            return False
        spell = random.choice(usable)
        player = game.player
        aim = (enemy.x, enemy.y) if spell.targeting == 'self' else (player.x, player.y)
        result = cast(enemy, spell, aim, game.map, [player, *game.enemies], game.messages, player=player,
                      game=game)
        if result is None:
            return False
        game.emit_noise(enemy.x, enemy.y, COMBAT_NOISE * 0.6)
        for victim in result.killed:
            if victim is not player and victim in game.enemies:
                game.enemies.remove(victim)  # friendly fire: no loot or credit for anyone
                game.drop_carried(victim)  # but what it picked up falls
        if player in result.killed:
            game.killed_by = enemy.name
            game.handle_player_death()
        return True

    # ------------------------------------------------------------------
    # Items (``uses_items``)
    # ------------------------------------------------------------------

    def _try_quaff(self, enemy: Entity, game: _GameLike) -> bool:
        """A badly hurt item user drinks a healing potion it carries; True if it did."""
        if not enemy.has_flag('uses_items') or self._health_fraction(enemy) >= MONSTER_QUAFF_BELOW:
            return False
        potion = enemy.healing_potion()
        if potion is None or random.random() >= MONSTER_QUAFF_CHANCE:
            return False
        enemy.remove_item(potion)
        assert potion.effect is not None
        potion.effect(enemy)  # the effect's own text is worded for the player
        if self._seen(enemy, game):
            game.messages.append(
                f"The {enemy.name} drinks {with_article(game.item_name(potion))}. It looks healthier."
            )
        return True

    def _try_pick_up(self, enemy: Entity, game: _GameLike) -> bool:
        """An idle item user picks up a wanted item underfoot, or walks to one it can see;
        True if that took its action."""
        if not enemy.has_flag('uses_items'):
            return False
        wanted = [
            (item, item.x, item.y) for item in game.items
            if item.x is not None and item.y is not None
            and max(abs(item.x - enemy.x), abs(item.y - enemy.y)) <= ITEM_SEEK_RADIUS
            and enemy.monster_wants(item)
        ]
        if not wanted:
            return False
        here = next((item for item, x, y in wanted if (x, y) == (enemy.x, enemy.y)), None)
        if here is not None:
            if random.random() >= MONSTER_PICKUP_CHANCE:
                return False
            game.items.remove(here)
            enemy.monster_take(here)
            if self._seen(enemy, game):
                verb = "picks up" if here in enemy.inventory else "puts on"
                game.messages.append(f"The {enemy.name} {verb} {with_article(game.item_name(here))}.")
            return True
        seen = [
            (x, y) for _, x, y in wanted
            if game.has_line_of_sight(enemy.x, enemy.y, x, y)
        ]
        if not seen:
            return False
        tx, ty = min(seen, key=lambda p: max(abs(p[0] - enemy.x), abs(p[1] - enemy.y)))
        return self._step_towards(enemy, game, tx, ty)

    def _step_towards(self, enemy: Entity, game: _GameLike, tx: int, ty: int) -> bool:
        dx = (tx > enemy.x) - (tx < enemy.x)
        dy = (ty > enemy.y) - (ty < enemy.y)
        occupied = {(e.x, e.y) for e in game.enemies if e is not enemy}
        for sx, sy in ((dx, dy), (dx, 0), (0, dy)):
            if (sx, sy) != (0, 0) and self._free(enemy.x + sx, enemy.y + sy, game, occupied):
                self._move(enemy, (enemy.x + sx, enemy.y + sy))
                return True
        return False

    # ------------------------------------------------------------------
    # Fleeing
    # ------------------------------------------------------------------

    def _try_escape(self, enemy: Entity, game: _GameLike) -> bool:
        """A fleeing monster on a stair leaves the level for good; one with a stair nearby
        (nearer to it than to the player) heads there. True if that took its action. A monster
        with a guaranteed drop (a quest artifact) never leaves."""
        if enemy.guaranteed_loot or effects.blocker(enemy, 'move') is not None:
            return False
        tile = game.map[enemy.y][enemy.x]
        if tile in _STAIRS:
            if self._seen(enemy, game):
                way = "up" if tile == '<' else "down"
                game.messages.append(f"The {enemy.name} escapes {way} the stairs!")
            game.enemies.remove(enemy)
            return True
        step = self._stair_step(enemy, game)
        if step is None:
            return False
        self._move(enemy, step)
        return True

    def _stair_step(self, enemy: Entity, game: _GameLike) -> tuple[int, int] | None:
        """The first step towards the nearest stair within ``STAIR_FLEE_RADIUS`` steps, when that
        stair is fewer steps from this monster than the player is from it; else ``None``."""
        px, py = game.player.x, game.player.y
        occupied = {(e.x, e.y) for e in game.enemies if e is not enemy}
        occupied.add((px, py))
        start = (enemy.x, enemy.y)
        steps: dict[tuple[int, int], int] = {start: 0}
        first: dict[tuple[int, int], tuple[int, int]] = {}
        queue: deque[tuple[int, int]] = deque([start])
        while queue:
            x, y = queue.popleft()
            if steps[(x, y)] >= STAIR_FLEE_RADIUS:
                continue
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if (nx, ny) in steps or not (0 <= nx < game.width and 0 <= ny < game.height):
                        continue
                    tile = game.map[ny][nx]
                    if (tile not in _WALKABLE and tile not in _STAIRS) or (nx, ny) in occupied:
                        continue
                    steps[(nx, ny)] = steps[(x, y)] + 1
                    first[(nx, ny)] = first.get((x, y), (nx, ny))
                    if tile in _STAIRS:
                        if steps[(nx, ny)] < max(abs(nx - px), abs(ny - py)):
                            return first[(nx, ny)]
                        continue
                    queue.append((nx, ny))
        return None

    @staticmethod
    def _health_fraction(enemy: Entity) -> float:
        return enemy.health / enemy.max_health if enemy.max_health > 0 else 1.0

    def _should_flee(self, enemy: Entity) -> bool:
        threshold = enemy.abilities.flee_below_hp
        return threshold > 0 and self._health_fraction(enemy) < threshold

    def _start_fleeing(self, enemy: Entity, game: _GameLike) -> None:
        enemy.ai_state.state = "fleeing"
        enemy.ai_state.flee_turns = 0
        if self._seen(enemy, game):
            game.messages.append(f"The {enemy.name} turns to flee!")

    def _flee_or_recover(self, enemy: Entity, game: _GameLike) -> None:
        """Turn back once safe or healed; else make for the stairs (``_try_escape``) or step away
        from the player; fight when cornered."""
        ai = enemy.ai_state
        if ai.flee_turns > 0:
            ai.flee_turns -= 1
            if ai.flee_turns == 0:
                ai.state = "alert"
                return
        elif self._health_fraction(enemy) >= min(1.0, enemy.abilities.flee_below_hp * 2):
            ai.state = "alert"
            if self._seen(enemy, game):
                game.messages.append(f"The {enemy.name} regains its courage.")
            return
        if self._try_escape(enemy, game):
            return
        step = self._flee_step(enemy, game)
        if step is not None:
            self._move(enemy, step)
        elif game.distance(enemy, game.player) <= 1:
            self._melee(enemy, game)  # cornered

    def _flee_step(self, enemy: Entity, game: _GameLike) -> tuple[int, int] | None:
        """The free neighbouring tile that gets farthest from the player, if any gets farther."""
        px, py = game.player.x, game.player.y
        best: tuple[int, int] | None = None
        best_dist = max(abs(enemy.x - px), abs(enemy.y - py))
        best_manhattan = abs(enemy.x - px) + abs(enemy.y - py)
        occupied = {(e.x, e.y) for e in game.enemies if e is not enemy}
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nx, ny = enemy.x + dx, enemy.y + dy
                if (dx, dy) == (0, 0) or not self._free(nx, ny, game, occupied):
                    continue
                dist = max(abs(nx - px), abs(ny - py))
                manhattan = abs(nx - px) + abs(ny - py)
                if (dist, manhattan) > (best_dist, best_manhattan):
                    best, best_dist, best_manhattan = (nx, ny), dist, manhattan
        return best

    @staticmethod
    def _free(x: int, y: int, game: _GameLike, occupied: set[tuple[int, int]]) -> bool:
        return (0 <= x < game.width and 0 <= y < game.height
                and game.map[y][x] in (_OPEN_COUNTRY if game.in_overworld else _WALKABLE)
                and (x, y) not in occupied
                and (x, y) != (game.player.x, game.player.y))

    @staticmethod
    def _seen(enemy: Entity, game: _GameLike) -> bool:
        visible = game.visible
        return (0 <= enemy.y < len(visible) and 0 <= enemy.x < len(visible[enemy.y])
                and visible[enemy.y][enemy.x])

    # ------------------------------------------------------------------
    # Packs
    # ------------------------------------------------------------------

    @staticmethod
    def _pack_mates(enemy: Entity, game: _GameLike, radius: int) -> list[Entity]:
        return [
            e for e in game.enemies
            if e is not enemy and e.health > 0 and e.name == enemy.name and e.has_flag('pack')
            and max(abs(e.x - enemy.x), abs(e.y - enemy.y)) <= radius
        ]

    def _alert_pack(self, enemy: Entity, game: _GameLike) -> None:
        """The rest of the pack joins the hunt (no message each: one shout covers it). The
        alarm passes from mate to mate, each reaching those within ``PACK_ALERT_RADIUS``."""
        if not enemy.has_flag('pack'):
            return
        frontier = [enemy]
        while frontier:
            caller = frontier.pop()
            for mate in self._pack_mates(caller, game, PACK_ALERT_RADIUS):
                if mate.ai_state.state in ("asleep", "idle"):
                    mate.ai_state.state = "alert"
                    frontier.append(mate)

    def _follow_pack(self, enemy: Entity, game: _GameLike) -> bool:
        """Step towards the nearest pack mate when it is too far away; True if this monster moved."""
        if not enemy.has_flag('pack'):
            return False
        mates = self._pack_mates(enemy, game, game.width + game.height)
        if not mates:
            return False
        nearest = min(mates, key=lambda m: max(abs(m.x - enemy.x), abs(m.y - enemy.y)))
        if max(abs(nearest.x - enemy.x), abs(nearest.y - enemy.y)) <= PACK_COHESION:
            return False
        dx = (nearest.x > enemy.x) - (nearest.x < enemy.x)
        dy = (nearest.y > enemy.y) - (nearest.y < enemy.y)
        occupied = {(e.x, e.y) for e in game.enemies if e is not enemy}
        for sx, sy in ((dx, dy), (dx, 0), (0, dy)):
            if (sx, sy) != (0, 0) and self._free(enemy.x + sx, enemy.y + sy, game, occupied):
                self._move(enemy, (enemy.x + sx, enemy.y + sy))
                return True
        return False

    def _can_see_player(self, enemy: Entity, game: _GameLike) -> bool:
        if not self._can_perceive_player(enemy, game):
            return False
        dist = game.distance(enemy, game.player)
        reach = enemy.perception
        if enemy.ai_state.state == 'idle':
            reach = perks.modify(game.player, 'notice', reach)
        return (dist <= reach and
                game.has_line_of_sight(enemy.x, enemy.y, game.player.x, game.player.y))

    def _become_alert(self, enemy: Entity, game: _GameLike, reason: str = "spots") -> None:
        if enemy.ai_state.state == "alert":
            return
        enemy.ai_state.state = "alert"
        self._alert_pack(enemy, game)
        game.emit_noise(enemy.x, enemy.y, _SHOUT_NOISE)
        if reason == "spots":
            game.messages.append(f"The {enemy.name} spots you!")
        elif reason == "wakes":
            game.messages.append(f"The {enemy.name} wakes with a start!")
        else:
            game.messages.append(f"The {enemy.name} is alerted!")

    def _check_wake(self, enemy: Entity, game: _GameLike) -> None:
        is_asleep = enemy.ai_state.state == "asleep"
        perception_mult = 0.5 if is_asleep else 1.0
        for nx, ny, level in game.noise_events:
            dist = max(abs(enemy.x - nx), abs(enemy.y - ny))
            hearing_range = level * (enemy.perception / 10.0) * perception_mult
            if dist <= hearing_range:
                if is_asleep:
                    if level >= _ALERT_NOISE_THRESHOLD:
                        self._become_alert(enemy, game, reason="wakes")
                    else:
                        enemy.ai_state.state = "idle"
                    return
                elif level >= _ALERT_NOISE_THRESHOLD:
                    self._become_alert(enemy, game, reason="hears")
                    return

    def _wander(self, enemy: Entity, game: _GameLike) -> None:
        if self._follow_pack(enemy, game):
            return
        dirs = [
            (0, 1), (0, -1), (1, 0), (-1, 0),
            (1, 1), (1, -1), (-1, 1), (-1, -1),
            (0, 0),
        ]
        if enemy.ai_state.wander_turns_left > 0:
            dx, dy = enemy.ai_state.wander_dx, enemy.ai_state.wander_dy
            enemy.ai_state.wander_turns_left -= 1
        else:
            dx, dy = random.choice(dirs)
            enemy.ai_state.wander_dx = dx
            enemy.ai_state.wander_dy = dy
            enemy.ai_state.wander_turns_left = random.randint(3, 6)

        if dx == 0 and dy == 0:
            return

        nx, ny = enemy.x + dx, enemy.y + dy
        occupied = {(e.x, e.y) for e in game.enemies if e is not enemy}
        if self._free(nx, ny, game, occupied):
            self._move(enemy, (nx, ny))
        else:
            enemy.ai_state.wander_turns_left = 0

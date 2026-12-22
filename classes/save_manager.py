from __future__ import annotations
import json
import base64
import time
import zlib
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any, TYPE_CHECKING

from classes.atomic_io import write_json_atomic
from classes.ecs import ActiveEffect, StatusEffectsComponent, abilities_from_dict, abilities_to_dict
from classes.features import feature_states_from_list, feature_states_to_list
from classes.game_config import GAME_CONFIG
from classes.identification import Identification
from classes.item import Item, Equipment
from classes.level_state import LevelState
from classes.map_generator import MapGenerator
from classes.overworld import WORLD_WALKABLE, Overworld, load_overworld
from classes.shop import Shop
from classes.traps import TRAP_CONFIG, Trap, lift_trap_tiles
from classes.perks import perks_from_dict, perks_to_dict
from classes.skill_system import skills_from_dict, skills_to_dict
from classes.quests import refresh_offers
from classes import backgrounds, data_packs, effects, paths, rng
from classes.data_packs import PackRef
from classes.town import TownState, TownVisit, add_town_life, place_trainers

if TYPE_CHECKING:
    from classes.entity import Entity
    from classes.ecs import EquipmentSlot

SAVE_VERSION = '2.32'
# The first version that stores the identification table (chunk 10).
IDENTIFICATION_SAVE_VERSION = '2.2'
# The first version that stores the level cache (chunk 6).
LEVEL_CACHE_SAVE_VERSION = '2.3'
# The first version that stores known spells (chunk 11).
SPELLS_SAVE_VERSION = '2.4'
# The first version that stores shops (chunk 12).
SHOPS_SAVE_VERSION = '2.5'
# The first version that stores room feature state and piety (chunk 13).
FEATURES_SAVE_VERSION = '2.6'
# The first version that stores traps as an overlay instead of '^' map tiles (chunk 14).
TRAPS_SAVE_VERSION = '2.7'
# The first version with skills and locked doors (chunk 16).
SKILLS_SAVE_VERSION = '2.8'
# The first version that stores the player's class (chunk 17).
CLASS_SAVE_VERSION = '2.9'
# The first version that records whether the borg played the character.
BORG_SAVE_VERSION = '2.10'
# The first version that stores each level's dungeon theme (chunk 18).
THEMES_SAVE_VERSION = '2.11'
# The first version whose monsters carry the door and item flags (chunk 19, monster ecology).
ECOLOGY_SAVE_VERSION = '2.12'
# The flags migrate_ecology fills in from the monster templates.
ECOLOGY_FLAGS = frozenset({'opens_doors', 'uses_items'})
# The crash handler's emergency save: slot -1, a file of its own so it never overwrites a
# player's slot. The main menu's load screen offers it; the in-game save menu does not.
EMERGENCY_SLOT = -1
EMERGENCY_SAVE_NAME = 'crash_save.json'
# The first version with town life: NPCs, the bank and the quest log (chunk 20).
TOWN_SAVE_VERSION = '2.13'
# The first version that stores the run seed and the run RNG's state (chunk 22).
SEED_SAVE_VERSION = '2.14'
# The first version with relative XP and pending level-up stat choices (chunks 25–26).
XP_SAVE_VERSION = '2.15'
# The first version that stores dark room rectangles (chunk 27).
DARK_ROOMS_SAVE_VERSION = '2.16'
# The first version with world locations and dungeon IDs (chunk 29).
OVERWORLD_SAVE_VERSION = '2.17'
VALLEY_SAVE_VERSION = '2.18'
GEAR_SAVE_VERSION = '2.19'
WORLD_SNAPSHOT_SAVE_VERSION = '2.20'
RECALL_SAVE_VERSION = '2.21'
# Saves record the data packs of the run, in load order.
PACKS_SAVE_VERSION = '2.22'
# Saves keep pack scripts' state (``Game.mod_state``).
MOD_STATE_SAVE_VERSION = '2.23'
# Saves record conquered dungeons (``Game.cleared_dungeons``); dungeons keep their first depth.
CONQUEST_SAVE_VERSION = '2.24'
# The world snapshot may hold the terrain of generated geography (rivers, deep water, peaks and
# the climate biomes). An older snapshot has only the valley's glyphs, which kept their meaning,
# so it loads as it is.
GEOGRAPHY_SAVE_VERSION = '2.25'
# Skills are values from 0 to 1000 instead of ranks from 0 to 10.
SKILL_VALUES_SAVE_VERSION = '2.26'
# The first version that stores status effects as one list (chunk 62).
EFFECTS_SAVE_VERSION = '2.27'
# What each creature, lock and trap has already taught, and whether a creature teaches (2.27 is chunk 62's).
LESSONS_SAVE_VERSION = '2.28'
# Trainers in towns, and the skill books learned from.
TRAINING_SAVE_VERSION = '2.29'
# Background, traits and whether the contact was met.
BACKGROUND_SAVE_VERSION = '2.30'
# The first version that stores perks (chunk 59). An older character has none, so its skills past a
# milestone have their choices pending.
PERKS_SAVE_VERSION = '2.31'


def _version_tuple(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in version.split('.'))
    except ValueError:
        return (0,)


def migrate_identification(player: Entity) -> Identification:
    """Identification for a save from before ``IDENTIFICATION_SAVE_VERSION``.

    Such a save has no appearance table, so a fresh one is generated. Everything
    the player carries or wears is treated as identified: the player has already
    seen those items under their real names, and hiding them now would be odd.
    Their equipment loads with ``enchant_known``/``curse_known`` true, which is
    accurate (older games generated only plain +0, uncursed equipment). Items
    still lying on the floor are not identified and show their appearances.
    """
    ident = Identification.generate()
    for item in player.inventory:
        ident.identify_fully(item)
    for slot in player.equipment.values():
        if slot['item'] is not None:
            ident.identify_fully(slot['item'])
    return ident

SaveInfo = dict[str, str | int | bool | float]


def migrate_level_cache(save_data: dict[str, Any]) -> None:
    """A save from before ``LEVEL_CACHE_SAVE_VERSION`` has no level cache: it loads with
    every level other than the current one unvisited (they regenerate when entered)."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    if version < _version_tuple(LEVEL_CACHE_SAVE_VERSION) or 'level_cache' not in save_data:
        save_data['level_cache'] = []


def migrate_spells(save_data: dict[str, Any]) -> None:
    """A save from before ``SPELLS_SAVE_VERSION`` knows no spells, and its fixed 10 max
    mana is raised to what Int and level give now (current mana rises by the same amount)."""
    from classes.spell_system import max_mana_for
    version = _version_tuple(str(save_data.get('version', '1.0')))
    player: dict[str, Any] = save_data['player']
    if version >= _version_tuple(SPELLS_SAVE_VERSION) and 'known_spells' in player:
        return
    player['known_spells'] = []
    new_max = max(float(player['max_mana']), max_mana_for(int(player['intelligence']), int(player['level'])))
    player['mana'] = float(player['mana']) + new_max - float(player['max_mana'])
    player['max_mana'] = new_max


def migrate_shops(save_data: dict[str, Any]) -> None:
    """A save from before ``SHOPS_SAVE_VERSION`` has no shops: ``shops`` becomes ``None``, and
    ``load_game`` stamps freshly stocked shopkeepers into a town map saved without them.
    Cached dungeon levels load with no shop (their entries have no ``shops``)."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    if version < _version_tuple(SHOPS_SAVE_VERSION) or 'shops' not in save_data:
        save_data['shops'] = None


def migrate_features(save_data: dict[str, Any]) -> None:
    """A save from before ``FEATURES_SAVE_VERSION`` has no feature state and no piety:
    every altar, fountain, forge and herb bush loads unused, and piety starts at 0."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    if version >= _version_tuple(FEATURES_SAVE_VERSION) and 'features' in save_data:
        return
    save_data['features'] = []
    save_data['piety'] = 0
    for entry in save_data.get('level_cache', []):
        entry['features'] = []


def _legacy_traps(raw_map: Any) -> tuple[Any, list[dict[str, Any]]]:
    """Lift the ``^`` tiles out of a saved map (the compact string, or a list of rows
    in saves before 2.0) and return the cleaned map plus a found trap for each."""
    if isinstance(raw_map, str):
        rows = [list(row) for row in raw_map.split('\n')] if raw_map else []
        spots = lift_trap_tiles(rows)
        cleaned: Any = '\n'.join(''.join(row) for row in rows)
    else:
        rows_any: list[list[str]] = [list(row) for row in raw_map]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
        spots = lift_trap_tiles(rows_any)
        cleaned = rows_any
    traps = [Trap(x, y, TRAP_CONFIG.default_type, hidden=False).to_dict() for x, y in spots]
    return cleaned, traps


def migrate_traps(save_data: dict[str, Any]) -> None:
    """A save from before ``TRAPS_SAVE_VERSION`` kept traps as ``^`` map tiles, visible to the
    player. Each one, on the current level and on every cached level, becomes a found trap of
    the default type on a floor tile. Runs after ``migrate_level_cache``."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    game_state: dict[str, Any] = save_data['game_state']
    if version >= _version_tuple(TRAPS_SAVE_VERSION) and 'traps' in game_state:
        return
    game_state['map'], game_state['traps'] = _legacy_traps(game_state['map'])
    for entry in save_data.get('level_cache', []):
        entry['map'], entry['traps'] = _legacy_traps(entry['map'])


def migrate_skills(save_data: dict[str, Any]) -> None:
    """A save from before ``SKILLS_SAVE_VERSION`` has no skills and no locked doors: the
    player loads with no ranks, learning from now on, and the skill points of the levels
    already gained (2 each, on the scale of ranks: ``migrate_skill_values`` converts them); no
    door on the current or any cached level is locked."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    player: dict[str, Any] = save_data['player']
    if version >= _version_tuple(SKILLS_SAVE_VERSION) and 'skills' in player:
        return
    player['skills'] = {
        'ranks': {},
        'progress': {},
        'points': max(0, int(player.get('level', 1)) - 1) * 2,
        'aptitudes': {},
        'learns': True,
    }
    save_data['game_state']['locked_doors'] = []
    for entry in save_data.get('level_cache', []):
        entry['locked_doors'] = []


# What a rank cost before ``SKILL_VALUES_SAVE_VERSION``: practice per rank, and the skills whose
# cost multiplier was not 1. Fixed here, so later changes to the data can't change old saves.
_RANK_PRACTICE = 35.0
_RANK_COST_MULTIPLIERS = {
    'Daggers': 0.8, 'First Aid': 0.8, 'Dual Wielding': 1.2, 'Conjuration': 1.2, 'Evocation': 1.2, 'Restoration': 1.2,
}


def migrate_skill_values(save_data: dict[str, Any]) -> None:
    """A save from before ``SKILL_VALUES_SAVE_VERSION`` has skill ranks from 0 to 10: a rank
    becomes 100 points plus the share of the next rank already practised (what is left over
    stays as practice toward the next point), and unspent skill points are worth 10 each."""
    if _version_tuple(str(save_data.get('version', '1.0'))) >= _version_tuple(SKILL_VALUES_SAVE_VERSION):
        return
    skills: dict[str, Any] = save_data['player']['skills']
    ranks = {str(k): int(v) for k, v in dict(skills.pop('ranks', {})).items()}
    practised = {str(k): float(v) for k, v in dict(skills.get('progress', {})).items()}
    aptitudes: dict[str, Any] = dict(skills.get('aptitudes', {}))
    values: dict[str, int] = {}
    progress: dict[str, float] = {}
    for name in [*ranks, *(n for n in practised if n not in ranks)]:
        rank = min(10, ranks.get(name, 0))
        if rank == 10:
            values[name], progress[name] = 1000, 0.0
            continue
        multiplier = float(aptitudes.get(name, _RANK_COST_MULTIPLIERS.get(name, 1.0)))
        per_point = _RANK_PRACTICE * (rank + 1) * multiplier / 100
        done = practised.get(name, 0.0)
        points = min(99, int(done / per_point + 1e-9))
        values[name] = 100 * rank + points
        progress[name] = max(0.0, done - points * per_point)
    skills['values'], skills['progress'] = values, progress
    skills['points'] = 10 * int(skills.get('points', 0))


def migrate_lessons(save_data: dict[str, Any]) -> None:
    """A save from before ``LESSONS_SAVE_VERSION`` counted no lessons: every creature, lock and
    trap is new to the player, and every creature teaches (``_deserialize_enemies`` fills that in)."""
    if _version_tuple(str(save_data.get('version', '1.0'))) >= _version_tuple(LESSONS_SAVE_VERSION):
        return
    save_data['player']['skills'].setdefault('lessons', {})


def _restore_background(player: Entity, data: dict[str, Any]) -> None:
    """Background and traits; a save from before ``BACKGROUND_SAVE_VERSION`` has none. Unknown IDs are dropped."""
    info = player.char_info
    background = str(data.get('background', ''))
    info.background = background if background in backgrounds.BACKGROUNDS else ''
    info.traits = [str(t) for t in data.get('traits', []) if t in backgrounds.TRAITS]
    info.contact_met = bool(data.get('contact_met', False))


def migrate_class(save_data: dict[str, Any]) -> None:
    """A save from before ``CLASS_SAVE_VERSION`` has no character class: the player loads
    with an empty class name and keeps the skills it had."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    player: dict[str, Any] = save_data['player']
    if version >= _version_tuple(CLASS_SAVE_VERSION) and 'player_class' in player:
        return
    player['player_class'] = str(player.get('player_class', ''))


def migrate_borg(save_data: dict[str, Any]) -> None:
    """A save from before ``BORG_SAVE_VERSION`` predates the borg: it never played."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    if version >= _version_tuple(BORG_SAVE_VERSION) and 'borg_used' in save_data:
        return
    save_data['borg_used'] = False


def migrate_themes(save_data: dict[str, Any]) -> None:
    """A save from before ``THEMES_SAVE_VERSION`` has no level themes: the current and cached
    levels get '' (the default theme, which is how they were generated). Runs after
    ``migrate_level_cache``."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    game_state: dict[str, Any] = save_data['game_state']
    if version >= _version_tuple(THEMES_SAVE_VERSION) and 'theme' in game_state:
        return
    game_state['theme'] = str(game_state.get('theme', ''))
    for entry in save_data.get('level_cache', []):
        entry['theme'] = str(entry.get('theme', ''))


def migrate_ecology(save_data: dict[str, Any]) -> None:
    """A save from before ``ECOLOGY_SAVE_VERSION`` has monsters without the archetype flags
    (``opens_doors``, ``uses_items``): each saved monster, on the current level and the cached
    ones, gets the flags its template has now. Monsters with no template keep theirs."""
    from classes.monster_loader import find_template
    version = _version_tuple(str(save_data.get('version', '1.0')))
    if version >= _version_tuple(ECOLOGY_SAVE_VERSION):
        return
    groups: list[list[dict[str, Any]]] = [save_data.get('game_state', {}).get('enemies', [])]
    cache: list[dict[str, Any]] = save_data.get('level_cache') or []
    groups += [entry.get('enemies', []) for entry in cache]
    for enemies in groups:
        for enemy in enemies:
            template = find_template(str(enemy.get('name', '')))
            if template is None:
                continue
            abilities: dict[str, Any] = enemy.setdefault('abilities', {})
            flags = set(abilities.get('flags', [])) | (template.abilities.flags & ECOLOGY_FLAGS)
            if flags:
                abilities['flags'] = sorted(flags)
def migrate_town(save_data: dict[str, Any]) -> None:
    """A save from before ``TOWN_SAVE_VERSION`` has no town state: ``town`` becomes ``None``
    and the load starts an empty bank and quest log (and stamps the board, bank and NPCs into
    a town map)."""
    version = _version_tuple(save_data.get('version', '1.0'))
    if version >= _version_tuple(TOWN_SAVE_VERSION) and 'town' in save_data:
        return
    save_data['town'] = None


def migrate_seed(save_data: dict[str, Any]) -> None:
    """A save from before ``SEED_SAVE_VERSION`` was not played from a recorded seed: ``seed``
    becomes ``None`` (shown as unknown) and ``rng_state`` ``None`` (the RNG carries on as it is)."""
    version = _version_tuple(save_data.get('version', '1.0'))
    if version >= _version_tuple(SEED_SAVE_VERSION) and 'seed' in save_data and 'rng_state' in save_data:
        return
    save_data['seed'] = None
    save_data['rng_state'] = None


def migrate_xp(save_data: dict[str, Any]) -> None:
    """Carry old characters' progress toward their next level onto the new curve."""
    version = _version_tuple(str(save_data.get('version', '1.0')))
    player: dict[str, Any] = save_data['player']
    if version >= _version_tuple(XP_SAVE_VERSION) and 'xp_remainder' in player:
        return
    needed = GAME_CONFIG.xp.needed(int(player['level']))
    total = Fraction(int(player['xp']) * needed, max(1, int(player['xp_to_next_level'])))
    xp = int(total)
    remainder = total - xp
    player['xp'] = xp
    player['xp_remainder'] = [remainder.numerator, remainder.denominator]
    player['xp_to_next_level'] = needed


def migrate_dark_rooms(save_data: dict[str, Any]) -> None:
    """Levels generated before dark rooms were introduced remain fully lit."""
    version = _version_tuple(save_data.get('version', '1.0'))
    if version < _version_tuple(DARK_ROOMS_SAVE_VERSION):
        save_data['game_state']['dark_rooms'] = []
        for entry in save_data.get('level_cache', []):
            entry['dark_rooms'] = []


def migrate_overworld(save_data: dict[str, Any], primary_dungeon: str) -> bool:
    """Set the location of older saves. Return whether the saved town map needs rebuilding."""
    version = _version_tuple(save_data.get('version', '1.0'))
    if version >= _version_tuple(OVERWORLD_SAVE_VERSION):
        return False
    save_data['dungeon_id'] = primary_dungeon
    save_data['in_overworld'] = False
    save_data['game_state']['town_explored'] = None
    for entry in save_data['level_cache']:
        entry['dungeon_id'] = primary_dungeon
    return bool(save_data.get('in_town', False))


def migrate_valley(save_data: dict[str, Any], world: Overworld) -> None:
    """Assign the original town's exploration and items to Millhaven."""
    if _version_tuple(save_data.get('version', '1.0')) >= _version_tuple(VALLEY_SAVE_VERSION):
        return
    save_data['town_id'] = world.town_id
    state = save_data['game_state']
    explored = state.pop('town_explored', None)
    items = state.pop('town_items', [])
    cache = state.setdefault('town_cache', {})
    if explored or items:
        cache[world.town_id] = {'explored': explored or '', 'items': items}


def migrate_gear(save_data: dict[str, Any]) -> None:
    """Older runs have no vault or dungeon-end artifact placements."""
    if _version_tuple(save_data.get('version', '1.0')) < _version_tuple(GEAR_SAVE_VERSION):
        save_data.setdefault('placed_artifacts', [])


def migrate_recall(save_data: dict[str, Any]) -> None:
    """Recover a recall destination from a legacy save's location and level cache."""
    if _version_tuple(save_data.get('version', '1.0')) >= _version_tuple(RECALL_SAVE_VERSION):
        return
    depth = int(save_data['dungeon_level'])
    dungeon_id = save_data['dungeon_id']
    if not (save_data.get('in_town') or save_data.get('in_overworld')):
        save_data['last_dungeon_visit'] = [dungeon_id, max(1, depth)]
        return
    levels = (entry for entry in save_data['level_cache'] if entry['dungeon_id'] == dungeon_id)
    recent = max(levels, key=lambda entry: (entry['left_turn'], -entry['depth']), default=None)
    if recent is not None:
        save_data['last_dungeon_visit'] = [dungeon_id, recent['depth']]
    elif save_data.get('max_depth', 0) > 0:
        save_data['last_dungeon_visit'] = [dungeon_id, 1]
    else:
        save_data['last_dungeon_visit'] = None


def migrate_packs(save_data: dict[str, Any]) -> None:
    """A save from before ``PACKS_SAVE_VERSION`` is a base-game run: no packs."""
    if _version_tuple(save_data.get('version', '1.0')) < _version_tuple(PACKS_SAVE_VERSION) or 'packs' not in save_data:
        save_data['packs'] = []


def migrate_mod_state(save_data: dict[str, Any]) -> None:
    """A save from before ``MOD_STATE_SAVE_VERSION`` has no pack script state."""
    if (_version_tuple(save_data.get('version', '1.0')) < _version_tuple(MOD_STATE_SAVE_VERSION)
            or not isinstance(save_data.get('mod_state'), dict)):
        save_data['mod_state'] = {}


def migrate_conquest(save_data: dict[str, Any], world: Overworld) -> None:
    """A save from before ``CONQUEST_SAVE_VERSION`` began without the seal on the main dungeon:
    every side dungeon counts as conquered, so its last level stays open."""
    if (_version_tuple(save_data.get('version', '1.0')) < _version_tuple(CONQUEST_SAVE_VERSION)
            or not isinstance(save_data.get('cleared_dungeons'), list)):
        save_data['cleared_dungeons'] = sorted(
            site.id for site in world.locations.values()
            if site.kind == 'dungeon' and site.id != world.primary_dungeon)


def _effects_from_fields(status: dict[str, Any]) -> list[dict[str, Any]]:
    """The effect list of a status record from before ``EFFECTS_SAVE_VERSION``."""
    found: list[dict[str, Any]] = [
        {'id': effects.boost_id(stat), 'turns': boost['duration'], 'magnitude': boost['value']}
        for stat, boost in status.get('boosts', {}).items()
    ]
    if status.get('poisoned'):
        found.append({'id': effects.POISON, 'turns': status.get('poison_turns', 0),
                      'magnitude': float(status.get('poison_damage', 0.0))})
    if status.get('burn_turns', 0) > 0:
        found.append({'id': effects.BURN, 'turns': status['burn_turns'],
                      'magnitude': float(status.get('burn_damage', 0.0))})
    if status.get('freeze_turns', 0) > 0:
        found.append({'id': effects.CHILL, 'turns': status['freeze_turns'], 'magnitude': 1.0})
    return found


def migrate_effects(save_data: dict[str, Any]) -> None:
    """A save from before ``EFFECTS_SAVE_VERSION`` keeps boosts, poison, burn and freeze in fields
    of their own: the player's, and those of the monsters on the current level, on the levels
    kept while the player is away and on the overworld, become effects."""
    if _version_tuple(str(save_data.get('version', '1.0'))) >= _version_tuple(EFFECTS_SAVE_VERSION):
        return
    state: dict[str, Any] = save_data.get('game_state', {})
    creatures: list[dict[str, Any]] = [save_data.get('player', {}), *state.get('enemies', []),
                                       *(state.get('overworld_enemies') or [])]
    levels: list[dict[str, Any]] = save_data.get('level_cache') or []
    for level in levels:
        creatures += level.get('enemies', [])
    for creature in creatures:
        if creature.get('status'):
            creature['status']['effects'] = _effects_from_fields(creature['status'])


def migrate_perks(save_data: dict[str, Any]) -> None:
    """A save from before ``PERKS_SAVE_VERSION`` has no perks."""
    if _version_tuple(str(save_data.get('version', '1.0'))) < _version_tuple(PERKS_SAVE_VERSION):
        save_data['player']['perks'] = {}


def save_packs(save_data: dict[str, Any]) -> list[PackRef]:
    """The packs a save was made with, in load order (none for older saves)."""
    migrate_packs(save_data)
    return [PackRef.from_dict(entry) for entry in save_data['packs']]


def _status_to_dict(status: StatusEffectsComponent) -> dict[str, Any]:
    return {
        'effects': [asdict(active) for active in status.effects.values()],
        'hunger': status.hunger, 'hunger_ticks': status.hunger_ticks,
    }


def _restore_status(status: StatusEffectsComponent, data: dict[str, Any]) -> None:
    # An effect a pack no longer has is dropped.
    status.effects = {
        str(raw['id']): ActiveEffect(str(raw['id']), int(raw['turns']), raw.get('magnitude', 0),
                                     str(raw.get('source', '')), bool(raw.get('fresh', False)))
        for raw in data.get('effects', []) if raw['id'] in effects.EFFECTS
    }
    status.hunger = int(data.get('hunger', 0))
    status.hunger_ticks = int(data.get('hunger_ticks', 0))


class SaveManager:
    def __init__(self, save_dir: str | None = None) -> None:
        """Saves go in ``save_dir``, by default ``saves/`` in the per-user folder; the folder is
        made by the first save."""
        self.save_dir = Path(paths.SAVES_DIR if save_dir is None else save_dir)
        self.max_slots = 10

    def slot_path(self, slot: int) -> Path:
        """The file for ``slot``: ``save_<slot>.json`` for 1..max_slots, the crash save for
        ``EMERGENCY_SLOT``; any other slot raises ``ValueError``."""
        if slot == EMERGENCY_SLOT:
            return self.save_dir / EMERGENCY_SAVE_NAME
        if slot < 1 or slot > self.max_slots:
            raise ValueError(f"Invalid save slot: {slot}. Must be between 1 and {self.max_slots}")
        return self.save_dir / f"save_{slot}.json"

    def get_save_info(self, slot: int) -> SaveInfo:
        save_file = self.slot_path(slot)
        if save_file.exists():
            try:
                with open(save_file, 'r') as f:
                    data: dict[str, Any] = json.load(f)
                depth = data.get('dungeon_level', 1)
                location = data.get('location') or ('Millhaven' if data.get('in_town') else f'Dungeon Level {depth}')
                return {
                    'slot': slot,
                    'exists': True,
                    'character_name': data.get('character_name', 'Unknown'),
                    'level': depth,
                    'location': location,
                    'player_level': data.get('player_level', 1),
                    'timestamp': data.get('timestamp', 'Unknown'),
                    'playtime': data.get('playtime', 0),
                    'mods': data_packs.describe_refs(save_packs(data)),
                }
            except Exception:
                return {'slot': slot, 'exists': False}
        return {'slot': slot, 'exists': False}

    def get_all_save_info(self) -> list[SaveInfo]:
        saves: list[SaveInfo] = []
        for slot in range(1, self.max_slots + 1):
            saves.append(self.get_save_info(slot))
        return saves

    def _compress_data(self, data: object) -> str:
        json_str = json.dumps(data, separators=(',', ':'))
        compressed = zlib.compress(json_str.encode('utf-8'))
        return base64.b64encode(compressed).decode('ascii')

    def _decompress_data(self, compressed_data: str) -> Any:
        compressed = base64.b64decode(compressed_data.encode('ascii'))
        json_str = zlib.decompress(compressed).decode('utf-8')
        return json.loads(json_str)

    def _serialize_map(self, map_data: list[list[str]]) -> str:
        if not map_data:
            return ""
        return '\n'.join(''.join(row) for row in map_data)

    def _deserialize_map(self, map_str: str) -> list[list[str]]:
        if not map_str:
            return []
        rows = map_str.split('\n')
        return [list(row) for row in rows]

    def _serialize_2d_array(self, array_2d: list[list[bool]]) -> str:
        if not array_2d:
            return ""
        result: list[str] = []
        for row in array_2d:
            result.append(''.join('1' if cell else '0' for cell in row))
        return '\n'.join(result)

    def _deserialize_2d_array(self, array_str: str, width: int, height: int) -> list[list[bool]]:
        if not array_str:
            return [[False for _ in range(width)] for _ in range(height)]
        rows = array_str.split('\n')
        result: list[list[bool]] = []
        for row in rows:
            if len(row) != width:
                row = row[:width] + '0' * (width - len(row))
            result.append([cell == '1' for cell in row])
        while len(result) < height:
            result.append([False] * width)
        return result[:height]

    def save_game(self, game: Any, slot: int) -> bool:
        save_file = self.slot_path(slot)
        xp_remainder: Fraction = game.player.stats.xp_remainder

        save_data: dict[str, Any] = {
            'version': SAVE_VERSION,
            'character_name': game.player.name,
            'player_level': game.player.level,
            'dungeon_level': game.dungeon_level,
            'max_depth': game.max_depth,
            'slain_uniques': sorted(game.slain_uniques),
            'placed_artifacts': sorted(game.placed_artifacts),
            'in_town': game.in_town,
            'in_overworld': game.in_overworld,
            'town_id': game.town_id,
            'dungeon_id': game.dungeon_id,
            'last_dungeon_visit': game.last_dungeon_visit,
            'world': game.world.to_dict(),
            'location': game.location_name,
            'allow_enemy_spawning': game.allow_enemy_spawning,
            'identification': self._serialize_identification(game.player),
            'timestamp': datetime.now().isoformat(),
            'playtime': time.time() - getattr(game, 'start_time', time.time()),
            'map_dimensions': {
                'width': game.width,
                'height': game.height,
            },
            'player': {
                'x': game.player.x,
                'y': game.player.y,
                'char': game.player.char,
                'name': game.player.name,
                'max_health': game.player.max_health,
                'health': game.player.health,
                'base_damage': game.player.base_damage,
                'base_defense': game.player.base_defense,
                'level': game.player.level,
                'xp': game.player.xp,
                'xp_to_next_level': game.player.xp_to_next_level,
                'xp_remainder': [xp_remainder.numerator, xp_remainder.denominator],
                'pending_stat_levels': game.player.stats.pending_stat_levels,
                'first_stat_pick': game.player.stats.first_stat_pick,
                'strength': game.player.strength,
                'dexterity': game.player.dexterity,
                'constitution': game.player.constitution,
                'intelligence': game.player.intelligence,
                'willpower': game.player.willpower,
                'charisma': game.player.charisma,
                'appearance': game.player.appearance,
                'perception': game.player.perception,
                'speed': game.player.speed,
                'max_mana': game.player.max_mana,
                'mana': game.player.mana,
                'max_psi': game.player.max_psi,
                'psi': game.player.psi,
                'known_spells': list(game.player.known_spells),
                'skills': skills_to_dict(game.player),
                'perks': perks_to_dict(game.player),
                'money': game.player.money,
                'deity': game.player.deity,
                'birth': game.player.birth,
                'month': game.player.month,
                'day': game.player.day,
                'age': game.player.age,
                'gender': game.player.gender,
                'sex': game.player.sex,
                'race': game.player.race,
                'player_class': game.player.player_class,
                'background': game.player.char_info.background,
                'traits': list(game.player.char_info.traits),
                'contact_met': game.player.char_info.contact_met,
                'inventory': self._serialize_inventory(game.player.inventory),
                'equipment': self._serialize_equipment(game.player.equipment),
                'status': _status_to_dict(game.player.status_comp),
            },
            'game_state': {
                'map': self._serialize_map(game.map),
                'rooms': game._serialize_rooms(game.rooms),
                'items': self._serialize_items(game.items),
                'enemies': self._serialize_enemies(game.enemies),
                'traps': [trap.to_dict() for trap in game.traps],
                'locked_doors': sorted([x, y] for x, y in game.locked_doors),
                'theme': game.level_theme,
                'dark_rooms': sorted(game.dark_rooms),
                'visible': self._serialize_2d_array(game.visible),
                'explored': self._serialize_2d_array(game.explored),
                'town_cache': {
                    town_id: {'explored': self._serialize_2d_array(visit.explored),
                              'items': self._serialize_items(visit.items)}
                    for town_id, visit in sorted(game.town_cache.items())
                },
                'town_gate': game.town_gate,
                'overworld_explored': self._serialize_2d_array(game._overworld_explored or []),
                'overworld_items': self._serialize_items(game._overworld_items),
                'overworld_enemies': self._serialize_enemies(game._overworld_enemies),
                'stairs_x': game.stairs_x,
                'stairs_y': game.stairs_y,
                'stairs_up_x': game.stairs_up_x,
                'stairs_up_y': game.stairs_up_y,
                'turn_count': game.turn_count,
                'last_spawn_turn': game.last_spawn_turn,
                'messages': list(game.messages),
                'time': getattr(game, 'time', 0),
            },
            'level_cache': self._serialize_level_cache(game.level_cache),
            'shops': [shop.to_dict() for shop in game.shops.values()],
            'features': feature_states_to_list(game.features),
            'piety': game.piety,
            'borg_used': game.borg_used,
            'packs': [ref.to_dict() for ref in game.packs],
            'mod_state': game.mod_state,
            'cleared_dungeons': sorted(game.cleared_dungeons),
            'town': game.town.to_dict(),
            'seed': game.seed,
            'rng_state': rng.state_to_json(),
        }

        save_file.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(save_file, save_data)
        return True

    def load_game(self, game: Any, slot: int) -> bool:
        save_file = self.slot_path(slot)
        if not save_file.exists():
            raise FileNotFoundError(f"Save slot {slot} does not exist")

        with open(save_file, 'r') as f:
            save_data: dict[str, Any] = json.load(f)

        version: str = save_data.get('version', '1.0')
        # The run's data packs first: a missing pack raises MissingPacksError and leaves the
        # save untouched; otherwise their content is installed before anything is rebuilt.
        packs = save_packs(save_data)
        previous = data_packs.active_content()
        data_packs.activate_for_save(packs)
        try:
            self._restore_game(game, save_data, version)
        except BaseException:
            data_packs.restore(previous)
            raise
        game.packs = data_packs.active_refs()
        return True

    def _restore_game(self, game: Any, save_data: dict[str, Any], version: str) -> None:
        """Fill ``game`` from loaded save data, migrating older formats first."""
        # Migrations, oldest first: identification (< 2.2, in _deserialize_identification),
        # then the level cache (< 2.3), then spells (< 2.4), then shops (< 2.5), then room
        # features and piety (< 2.6), then traps (< 2.7), then skills and locked doors (< 2.8),
        # then the class (< 2.9), then the borg flag (< 2.10), then level themes (< 2.11),
        # then monster ecology flags (< 2.12), town life (< 2.13), seed (< 2.14), relative XP
        # and stat picks (< 2.15), dark rooms (< 2.16), world locations (< 2.17), valley layouts
        # (< 2.18), composite gear (< 2.19, with item defaults in Equipment.from_dict),
        # Recall (< 2.21), data packs (< 2.22, in save_packs above), pack script state (< 2.23)
        # conquered dungeons (< 2.24), skill values (< 2.26), status effects (< 2.27), trainers
        # (< 2.29, placed below in a save made in town; elsewhere on the next visit) and perks (< 2.31). The
        # terrain added in 2.25 needs no migration, nor does a missing background (< 2.30) or mastery (< 2.32).
        migrate_level_cache(save_data)
        migrate_spells(save_data)
        migrate_shops(save_data)
        migrate_features(save_data)
        migrate_traps(save_data)
        migrate_skills(save_data)
        migrate_class(save_data)
        migrate_borg(save_data)
        migrate_themes(save_data)
        migrate_ecology(save_data)
        migrate_town(save_data)
        migrate_seed(save_data)
        migrate_xp(save_data)
        migrate_dark_rooms(save_data)
        migrate_effects(save_data)
        # Older saves belong to the authored valley, even when loaded from a generated run.
        game.world = (load_overworld() if _version_tuple(version) < _version_tuple(WORLD_SNAPSHOT_SAVE_VERSION)
                      else Overworld.from_dict(save_data['world']))
        rebuild_town = migrate_overworld(save_data, game.world.primary_dungeon)
        migrate_valley(save_data, game.world)
        migrate_gear(save_data)
        migrate_recall(save_data)
        migrate_mod_state(save_data)
        migrate_conquest(save_data, game.world)
        migrate_skill_values(save_data)
        migrate_lessons(save_data)
        migrate_perks(save_data)

        player_data: dict[str, Any] = save_data['player']
        game.player.x = player_data['x']
        game.player.y = player_data['y']
        game.player.char = player_data['char']
        game.player.name = player_data['name']
        game.player.max_health = player_data['max_health']
        game.player.health = player_data['health']
        game.player.base_damage = player_data['base_damage']
        game.player.base_defense = player_data['base_defense']
        game.player.level = player_data['level']
        game.player.xp = player_data['xp']
        game.player.xp_to_next_level = player_data['xp_to_next_level']
        game.player.stats.xp_remainder = Fraction(*player_data['xp_remainder'])
        game.player.stats.pending_stat_levels = player_data.get('pending_stat_levels', 0)
        game.player.stats.first_stat_pick = player_data.get('first_stat_pick')
        game.player.strength = player_data['strength']
        game.player.dexterity = player_data['dexterity']
        game.player.constitution = player_data['constitution']
        game.player.intelligence = player_data['intelligence']
        game.player.willpower = player_data['willpower']
        game.player.charisma = player_data['charisma']
        game.player.appearance = player_data['appearance']
        game.player.perception = player_data['perception']
        game.player.speed = player_data['speed']
        game.player.max_mana = player_data['max_mana']
        game.player.mana = player_data['mana']
        game.player.max_psi = player_data['max_psi']
        game.player.psi = player_data['psi']
        game.player.known_spells = [str(s) for s in player_data['known_spells']]
        skills_from_dict(game.player, player_data['skills'])
        perks_from_dict(game.player, player_data['perks'])
        game.player.money = player_data['money']
        game.player.deity = player_data['deity']
        game.player.birth = player_data['birth']
        game.player.month = player_data['month']
        game.player.day = player_data['day']
        game.player.age = player_data['age']
        game.player.gender = player_data['gender']
        game.player.sex = player_data['sex']
        game.player.race = player_data['race']
        game.player.player_class = str(player_data['player_class'])
        _restore_background(game.player, player_data)

        game.player.inventory = self._deserialize_inventory(player_data['inventory'])
        game.player.equipment = self._deserialize_equipment(player_data['equipment'])
        game.player.identification = self._deserialize_identification(save_data, game.player)

        _restore_status(game.player.status_comp, player_data.get('status', {}))

        game_state: dict[str, Any] = save_data['game_state']

        if _version_tuple(version) >= (2, 0):
            game.map = self._deserialize_map(game_state['map'])
            game.rooms = game._deserialize_rooms(game_state['rooms'])
            game.items = self._deserialize_items(game_state['items'])
            game.enemies = self._deserialize_enemies(game_state['enemies'])

            dimensions: dict[str, Any] = save_data.get('map_dimensions', {})
            width: int = dimensions.get('width', len(game.map[0]) if game.map else 0)
            height: int = dimensions.get('height', len(game.map) if game.map else 0)

            game.visible = self._deserialize_2d_array(game_state['visible'], width, height)
            game.explored = self._deserialize_2d_array(game_state['explored'], width, height)
        else:
            game.map = game_state['map']
            game.rooms = game._deserialize_rooms(game_state['rooms'])
            game.items = self._deserialize_items(game_state['items'])
            game.enemies = self._deserialize_enemies(game_state['enemies'])
            game.visible = game_state['visible']
            game.explored = game_state['explored']

        game.traps = [Trap.from_dict(t) for t in game_state.get('traps', [])]
        game.locked_doors = {(int(p[0]), int(p[1])) for p in game_state.get('locked_doors', [])}
        game.level_theme = str(game_state['theme'])
        game.dark_rooms = set(game._deserialize_rooms(game_state.get('dark_rooms', [])))
        game.trap_step_confirm = None
        game.disarm_mode = False
        game.stairs_x = game_state['stairs_x']
        game.stairs_y = game_state['stairs_y']
        game.stairs_up_x = game_state['stairs_up_x']
        game.stairs_up_y = game_state['stairs_up_y']
        game.turn_count = game_state['turn_count']
        game.last_spawn_turn = game_state['last_spawn_turn']
        game.messages = game_state['messages']
        game.dungeon_level = save_data['dungeon_level']
        game.max_depth = save_data.get('max_depth', game.dungeon_level)
        game.slain_uniques = set(save_data.get('slain_uniques', []))
        game.placed_artifacts = set(save_data.get('placed_artifacts', []))
        game.in_town = save_data.get('in_town', False)
        game.in_overworld = save_data['in_overworld']
        game.town_id = save_data['town_id']
        game.select_dungeon(save_data['dungeon_id'])
        last_visit: list[Any] | None = save_data['last_dungeon_visit']
        game.last_dungeon_visit = (str(last_visit[0]), int(last_visit[1])) if last_visit is not None else None
        game.allow_enemy_spawning = save_data.get('allow_enemy_spawning', True)
        game.time = game_state.get('time', 0)

        town_cache: dict[str, TownVisit] = {}
        for town_id, visit in game_state.get('town_cache', {}).items():
            rows = visit['explored'].splitlines()
            explored = self._deserialize_2d_array(visit['explored'], len(rows[0]), len(rows)) if rows else []
            town_cache[town_id] = TownVisit(explored, self._deserialize_items(visit['items']))
        game.town_cache = town_cache
        gate: list[int] | None = game_state.get('town_gate')
        game.town_gate = (gate[0], gate[1]) if gate is not None else None
        world_explored: str = game_state.get('overworld_explored', '')
        game._overworld_explored = (
            self._deserialize_2d_array(world_explored, len(game.world.tiles[0]), len(game.world.tiles))
            if world_explored else None
        )
        game._overworld_items = self._deserialize_items(game_state.get('overworld_items', []))
        game._overworld_enemies = self._deserialize_enemies(game_state.get('overworld_enemies', []))
        game.travel_mode = False
        game.travel_local = False
        game.travel_page = 0
        game.level_cache = self._deserialize_level_cache(save_data['level_cache'])
        game.shops = {}
        raw_shops: list[dict[str, Any]] | None = save_data['shops']
        if raw_shops is not None:
            game.shops = {(shop.x, shop.y): shop for shop in (Shop.from_dict(raw) for raw in raw_shops)}
        game.features = feature_states_from_list(save_data.get('features', []))
        game.piety = int(save_data.get('piety', 0))
        game.borg_used = bool(save_data['borg_used'])
        game.cleared_dungeons = {str(site) for site in save_data['cleared_dungeons']}
        pack_states: dict[str, Any] = save_data['mod_state']
        game.mod_state = {str(pack): state for pack, state in pack_states.items()
                          if isinstance(state, dict)}
        game.borg = None
        game.feature_menu = None
        game.town_menu = None
        raw_town: dict[str, Any] | None = save_data['town']
        game.town = TownState.from_dict(raw_town) if raw_town is not None else TownState()

        if _version_tuple(version) < _version_tuple(VALLEY_SAVE_VERSION):
            self._restore_valley_map(game)
        game.height = len(game.map)
        game.width = len(game.map[0]) if game.map else 0
        game.invalidate_flow_field()

        if not hasattr(game, 'map_generator') or game.map_generator is None:
            game.map_generator = MapGenerator(game.screen_height, game.screen_width)

        raw_seed: Any = save_data['seed']
        game.seed = int(raw_seed) if raw_seed is not None else None
        if rebuild_town:
            game.restore_legacy_town()
        elif save_data['shops'] is None and game.in_town:
            game.add_town_shops()
        if raw_town is None and not rebuild_town:
            if game.in_town:
                add_town_life(game)
            else:
                refresh_offers(game)
        if game.in_town and _version_tuple(version) < _version_tuple(TRAINING_SAVE_VERSION):
            place_trainers(game)
        if game.in_town and _version_tuple(version) < _version_tuple(RECALL_SAVE_VERSION):
            game.add_town_bookshop()
        game.update_fov()
        # Last, after everything above that may draw: a reloaded game continues the same stream.
        raw_state: list[Any] | None = save_data['rng_state']
        if raw_state is not None:
            rng.setstate(rng.state_from_json(raw_state))

    def _restore_valley_map(self, game: Any) -> None:
        """Carry forward exploration and move anything buried by a new mountain to nearby terrain."""
        world: Overworld = game.world
        valid = {(x, y) for y, row in enumerate(world.tiles) for x, tile in enumerate(row)
                 if tile in WORLD_WALKABLE}
        sites = {site.position for site in world.locations.values()}
        new_sites = sites - {world.town.position, world.locations[world.primary_dungeon].position}
        if game.in_overworld:
            game.map = [list(row) for row in world.tiles]
            game.rooms = list(world.rooms)
            explored, items, enemies = game.explored, game.items, game.enemies
            actors = [game.player, *enemies]
        else:
            explored = game._overworld_explored
            items = game._overworld_items
            actors = game._overworld_enemies
        for x, y in new_sites:
            if explored and y < len(explored) and x < len(explored[y]):
                explored[y][x] = False
        occupied = {(actor.x, actor.y) for actor in actors}
        for obj in [*actors, *items]:
            if (obj.x, obj.y) in valid:
                continue
            x, y = obj.x, obj.y
            if x is None or y is None:
                x, y = world.start
            obj.x, obj.y = min(valid - sites - occupied,
                               key=lambda p: (max(abs(p[0] - x), abs(p[1] - y)), p[1], p[0]))
            if obj in actors:
                occupied.add((obj.x, obj.y))

    def _serialize_level_cache(self, cache: dict[tuple[str, int], LevelState]) -> list[dict[str, Any]]:
        """The levels the player has left, maps and explored grids in the compact string format."""
        return [
            {
                'dungeon_id': dungeon_id,
                'depth': depth,
                'map': self._serialize_map(state.map),
                'rooms': [list(room) for room in state.rooms],
                'explored': self._serialize_2d_array(state.explored),
                'items': self._serialize_items(state.items),
                'enemies': self._serialize_enemies(state.enemies),
                'stairs_x': state.stairs_x,
                'stairs_y': state.stairs_y,
                'stairs_up_x': state.stairs_up_x,
                'stairs_up_y': state.stairs_up_y,
                'left_turn': state.left_turn,
                'shops': [shop.to_dict() for shop in state.shops],
                'features': feature_states_to_list(state.features),
                'traps': [trap.to_dict() for trap in state.traps],
                'locked_doors': sorted([x, y] for x, y in state.locked_doors),
                'theme': state.theme,
                'dark_rooms': sorted(state.dark_rooms),
            }
            for (dungeon_id, depth), state in sorted(cache.items())
        ]

    def _deserialize_level_cache(self, entries: list[dict[str, Any]]) -> dict[tuple[str, int], LevelState]:
        cache: dict[tuple[str, int], LevelState] = {}
        for entry in entries:
            level_map = self._deserialize_map(entry['map'])
            height = len(level_map)
            width = len(level_map[0]) if level_map else 0
            cache[(str(entry['dungeon_id']), int(entry['depth']))] = LevelState(
                map=level_map,
                rooms=[(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in entry['rooms']],
                explored=self._deserialize_2d_array(entry['explored'], width, height),
                items=self._deserialize_items(entry['items']),
                enemies=self._deserialize_enemies(entry['enemies']),
                stairs_x=entry['stairs_x'],
                stairs_y=entry['stairs_y'],
                stairs_up_x=entry['stairs_up_x'],
                stairs_up_y=entry['stairs_up_y'],
                left_turn=int(entry.get('left_turn', 0)),
                shops=[Shop.from_dict(raw) for raw in entry.get('shops', [])],
                features=feature_states_from_list(entry.get('features', [])),
                traps=[Trap.from_dict(t) for t in entry.get('traps', [])],
                locked_doors={(int(p[0]), int(p[1])) for p in entry.get('locked_doors', [])},
                theme=str(entry.get('theme', '')),
                dark_rooms={(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in entry.get('dark_rooms', [])},
            )
        return cache

    def delete_save(self, slot: int) -> bool:
        save_file = self.slot_path(slot)
        if save_file.exists():
            save_file.unlink()
            return True
        return False

    def _serialize_identification(self, player: Entity) -> dict[str, Any] | None:
        ident = player.identification
        return ident.to_dict() if ident is not None else None

    def _deserialize_identification(self, save_data: dict[str, Any], player: Entity) -> Identification:
        """The saved table, or for an older save (or one without a table) a migrated one."""
        raw: dict[str, Any] | None = save_data.get('identification')
        if raw is None:
            return migrate_identification(player)
        identification = Identification.from_dict(raw)
        # New materials (< 2.19) or kinds a newer version of a data pack adds get appearances.
        identification.extend_appearances()
        return identification

    def _serialize_inventory(self, inventory: Counter[Item]) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []
        for item, count in inventory.items():
            item_data = item.to_dict()
            item_data['count'] = count
            serialized.append(item_data)
        return serialized

    def _deserialize_inventory(self, serialized_inventory: list[dict[str, Any]]) -> Counter[Item]:
        inventory: Counter[Item] = Counter()
        for item_data in serialized_inventory:
            count: int = item_data.get('count', 1)
            if item_data.get('slot'):
                item: Item = Equipment.from_dict(item_data)
            else:
                item = Item.from_dict(item_data)
            inventory[item] = count
        return inventory

    def _serialize_equipment(self, equipment: dict[str, EquipmentSlot]) -> dict[str, dict[str, Any]]:
        serialized: dict[str, dict[str, Any]] = {}
        for slot_key, slot_data in equipment.items():
            serialized[slot_key] = {
                'name': slot_data['name'],
                'item': slot_data['item'].to_dict() if slot_data['item'] else None,
            }
        return serialized

    def _deserialize_equipment(self, serialized_equipment: dict[str, dict[str, Any]]) -> dict[str, EquipmentSlot]:
        from classes.ecs import EquipmentSlot as ES
        equipment: dict[str, EquipmentSlot] = {}
        for slot_key, slot_data in serialized_equipment.items():
            eq_item = Equipment.from_dict(slot_data['item']) if slot_data['item'] else None
            equipment[slot_key] = ES(name=slot_data['name'], item=eq_item)
        return equipment

    def _serialize_items(self, items: list[Item]) -> list[dict[str, Any]]:
        return [item.to_dict() for item in items]

    def _deserialize_items(self, serialized_items: list[dict[str, Any]]) -> list[Item]:
        items: list[Item] = []
        for item_data in serialized_items:
            if item_data.get('slot'):
                item: Item = Equipment.from_dict(item_data)
            else:
                item = Item.from_dict(item_data)
            item.x = item_data['x']
            item.y = item_data['y']
            items.append(item)
        return items

    def _serialize_enemies(self, enemies: list[Entity]) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []
        for enemy in enemies:
            enemy_data: dict[str, Any] = {
                'x': enemy.x,
                'y': enemy.y,
                'char': enemy.char,
                'name': enemy.name,
                'max_health': enemy.max_health,
                'health': enemy.health,
                'base_damage': enemy.base_damage,
                'base_defense': enemy.base_defense,
                'level': enemy.level,
                'xp': enemy.xp,
                'xp_to_next_level': enemy.xp_to_next_level,
                'strength': enemy.strength,
                'dexterity': enemy.dexterity,
                'constitution': enemy.constitution,
                'intelligence': enemy.intelligence,
                'willpower': enemy.willpower,
                'charisma': enemy.charisma,
                'appearance': enemy.appearance,
                'perception': enemy.perception,
                'speed': enemy.speed,
                'energy': enemy.energy_comp.energy,
                'max_mana': enemy.max_mana,
                'mana': enemy.mana,
                'max_psi': enemy.max_psi,
                'psi': enemy.psi,
                'money': enemy.money,
                'deity': enemy.deity,
                'birth': enemy.birth,
                'month': enemy.month,
                'day': enemy.day,
                'age': enemy.age,
                'gender': enemy.gender,
                'sex': enemy.sex,
                'race': enemy.race,
                'xp_reward': enemy.xp_reward,
                'gold_reward': enemy.gold_reward,
                'guaranteed_loot': list(enemy.guaranteed_loot),
                'loot': self._serialize_items(enemy.loot),
                'abilities': abilities_to_dict(enemy.abilities),
                'lessons': dict(enemy.skills.lessons),
                'teaches': enemy.skills.teaches,
                'inventory': self._serialize_inventory(enemy.inventory),
                'equipment': self._serialize_equipment(enemy.equipment),
                'status': _status_to_dict(enemy.status_comp),
                'ai_state': {
                    'state': enemy.ai_state.state,
                    'wander_dx': enemy.ai_state.wander_dx,
                    'wander_dy': enemy.ai_state.wander_dy,
                    'wander_turns_left': enemy.ai_state.wander_turns_left,
                    'flee_turns': enemy.ai_state.flee_turns,
                },
            }
            serialized.append(enemy_data)
        return serialized

    def _deserialize_enemies(self, serialized_enemies: list[dict[str, Any]]) -> list[Entity]:
        from classes.entity import Entity

        enemies: list[Entity] = []
        for enemy_data in serialized_enemies:
            enemy = Entity(
                enemy_data['x'],
                enemy_data['y'],
                enemy_data['char'],
                enemy_data['name'],
                enemy_data['max_health'],
                enemy_data['base_damage'],
                enemy_data['base_defense'],
            )
            skip = {'x', 'y', 'char', 'name', 'max_health', 'base_damage', 'base_defense', 'inventory',
                    'equipment', 'ai_state', 'abilities', 'loot', 'status', 'energy', 'lessons', 'teaches'}
            for key, value in enemy_data.items():
                if key not in skip:
                    setattr(enemy, key, value)
            enemy.inventory = self._deserialize_inventory(enemy_data['inventory'])
            enemy.equipment = self._deserialize_equipment(enemy_data['equipment'])
            enemy.abilities = abilities_from_dict(enemy_data.get('abilities', {}), owner=enemy.name)
            enemy.loot = self._deserialize_items(enemy_data.get('loot', []))
            enemy.energy_comp.energy = float(enemy_data.get('energy', 0))
            enemy.skills.lessons = {str(k): int(v) for k, v in dict(enemy_data.get('lessons', {})).items()}
            enemy.skills.teaches = bool(enemy_data.get('teaches', True))
            _restore_status(enemy.status_comp, enemy_data.get('status', {}))
            ai_raw = enemy_data.get('ai_state')
            if ai_raw:
                from classes.ecs import AIStateComponent
                enemy.ai_state = AIStateComponent(
                    state=ai_raw.get('state', 'alert'),
                    wander_dx=ai_raw.get('wander_dx', 0),
                    wander_dy=ai_raw.get('wander_dy', 0),
                    wander_turns_left=ai_raw.get('wander_turns_left', 0),
                    flee_turns=ai_raw.get('flee_turns', 0),
                )
            else:
                enemy.ai_state.state = 'alert'
            enemies.append(enemy)
        return enemies

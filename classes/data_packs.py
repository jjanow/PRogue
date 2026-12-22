"""Installable data packs: discovery, load order, merging over ``data/``, validation and activation.

A pack is a folder in ``<per-user folder>/mods/`` with a ``pack.json`` manifest (``format``, ``id``,
``version``, ``name``) and data files laid out like ``data/``: ``monsters/*.json``,
``items/*.json``, ``materials/materials.json``, ``spells.json``, ``effects.json``, ``perks.json``,
``masteries.json`` and ``dungeon_themes.json``.
``mods.json`` in the per-user folder lists the enabled pack IDs in load order.

Precedence: the base game loads first, then each enabled pack in load order. A record whose ID
(``name``; ``id`` for spells, effects, perks and masteries; the theme ID for dungeon themes) matches an earlier one replaces it
whole, keeping its place in the list; a new ID is added after the existing records. The last
pack in load order wins, and a record two packs both define is reported as a conflict.
References (monster loot and spells, spellbooks, artifact bases, theme bands) are checked
after every pack is merged. A pack with errors is left out of the run and the report names it.

A manifest may list Python ``scripts`` (with the gameplay ``api`` version); they run after the
records merge (``classes/scripting.py``), and the effects they register count as known effects
when records are validated. A script that fails to load leaves its pack out.

The content in use is replaced in place (``install_*`` in each loader), so a run uses one setup
and saves record it as ordered ``PackRef``s.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from classes import paths
from classes.scripting import API_VERSION, Registry, load_scripts
from classes.atomic_io import write_json_atomic

PACK_FORMAT = 1
MANIFEST_NAME = 'pack.json'
SETTINGS_NAME = 'mods.json'
MODS_FOLDER = 'mods'
BASE = 'base'
BASE_DATA_DIR = Path(__file__).parent.parent / 'data'

_ID_PATTERN = re.compile(r'^[a-z0-9][a-z0-9._-]{0,63}$')
_VERSION_PATTERN = re.compile(r'^(\d+)\.(\d+)\.(\d+)$')
_MANIFEST_KEYS = frozenset({'format', 'id', 'version', 'name', 'description', 'scripts', 'api'})
_THEME_FILE_KEYS = frozenset({'themes', 'bands', 'special_levels'})

# Record category -> the ID namespace it shares; items share one name space across files.
NAMESPACES = {
    'monster': 'monster', 'consumable': 'item', 'gear': 'item', 'artifact': 'item',
    'material': 'material', 'spell': 'spell', 'effect': 'effect', 'perk': 'perk', 'mastery': 'mastery', 'theme': 'theme',
    'special_level': 'special level', 'trainer': 'trainer', 'background': 'background', 'trait': 'trait',
}
CATEGORIES = ('monster', 'consumable', 'gear', 'artifact', 'material', 'spell', 'effect', 'perk', 'mastery', 'trainer',
              'background', 'trait')
_KEYED_BY_ID = frozenset({'spell', 'effect', 'perk', 'mastery', 'trainer', 'background', 'trait'})
_NOT_ITEMS = frozenset({'appearances.json', 'affixes.json'})


class PackError(ValueError):
    """A manifest or settings file that cannot be read."""


class MissingPacksError(RuntimeError):
    """A save needs packs that are not installed, or not in a compatible version."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(' '.join(problems))
        self.problems = problems


@dataclass(frozen=True)
class PackManifest:
    id: str
    version: str
    name: str
    root: Path
    description: str = ''
    scripts: tuple[str, ...] = ()
    api: int = 0

    @property
    def ref(self) -> PackRef:
        return PackRef(self.id, self.version)


@dataclass(frozen=True)
class PackRef:
    """A pack as a save records it."""
    id: str
    version: str

    def to_dict(self) -> dict[str, str]:
        return {'id': self.id, 'version': self.version}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PackRef:
        return cls(str(data['id']), str(data['version']))

    def __str__(self) -> str:
        return f"{self.id} {self.version}"


@dataclass(frozen=True)
class Source:
    """Where a record came from: the pack (``base`` for the game), its file and position."""
    pack: str
    file: str
    index: int

    def __str__(self) -> str:
        return f"{self.pack}: {self.file} record {self.index + 1}"


@dataclass(frozen=True)
class Diagnostic:
    """``level`` is ``error`` (the pack is left out), ``conflict``, ``override`` or ``warning``."""
    level: str
    message: str
    pack: str | None = None

    def __str__(self) -> str:
        return f"{self.level}: {self.message}"


@dataclass
class Record:
    category: str
    key: str
    data: dict[str, Any]
    source: Source
    replaced: list[Source] = field(default_factory=lambda: [])

    def describe(self) -> str:
        return f"{NAMESPACES[self.category]} {self.key!r} ({self.source})"


@dataclass
class Content:
    """Merged content of the base game and an ordered list of packs."""
    packs: list[PackManifest]
    records: dict[str, list[Record]]
    themes: dict[str, Any]
    theme_sources: dict[str, Source]
    diagnostics: list[Diagnostic]
    scripts: Registry = field(default_factory=Registry)

    def refs(self) -> list[PackRef]:
        return [p.ref for p in self.packs]

    def definition(self, category: str, key: str) -> Record | None:
        """The record a run uses for ``key`` (``None`` if no layer defines it)."""
        namespace = NAMESPACES[category]
        for cat, records in self.records.items():
            if NAMESPACES[cat] == namespace:
                for record in records:
                    if record.key == key:
                        return record
        return None

    def report(self) -> list[str]:
        """Load order, then every diagnostic, for the Mods screen and ``progue --mods``."""
        lines = ['Load order: base game' + ''.join(f', {p.name} ({p.ref})' for p in self.packs)]
        lines.extend(str(d) for d in self.diagnostics)
        return lines


# ----------------------------------------------------------------------
# Versions, manifests, discovery and settings
# ----------------------------------------------------------------------

def parse_version(text: str) -> tuple[int, int, int]:
    match = _VERSION_PATTERN.match(text)
    if match is None:
        raise PackError(f"version {text!r} is not MAJOR.MINOR.PATCH")
    return int(match[1]), int(match[2]), int(match[3])


def compatible(saved: str, installed: str) -> bool:
    """A save made with ``saved`` loads with ``installed``: the same major version, not older."""
    try:
        old, new = parse_version(saved), parse_version(installed)
    except PackError:
        return False
    return new[0] == old[0] and new >= old


def mods_dir() -> Path:
    return Path(paths.DATA_DIR) / MODS_FOLDER


def settings_path() -> Path:
    return Path(paths.DATA_DIR) / SETTINGS_NAME


def read_manifest(folder: Path) -> PackManifest:
    path = folder / MANIFEST_NAME
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as error:
        raise PackError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise PackError(f"{path}: the manifest must be a JSON object")
    manifest: dict[str, Any] = data  # type: ignore[assignment]
    unknown = sorted(set(manifest) - _MANIFEST_KEYS)
    if unknown:
        raise PackError(f"{path}: unknown keys {unknown}")
    if manifest.get('format') != PACK_FORMAT:
        raise PackError(f"{path}: format must be {PACK_FORMAT}")
    pack_id = manifest.get('id')
    if not isinstance(pack_id, str) or not _ID_PATTERN.match(pack_id) or pack_id == BASE:
        raise PackError(f"{path}: id must be lower-case letters, digits, '.', '_' or '-'")
    version = manifest.get('version')
    if not isinstance(version, str):
        raise PackError(f"{path}: version must be a string")
    parse_version(version)
    scripts = _manifest_scripts(path, folder, manifest)
    return PackManifest(pack_id, version, str(manifest.get('name', pack_id)), folder,
                        str(manifest.get('description', '')), scripts, int(manifest.get('api', 0)))


def _manifest_scripts(path: Path, folder: Path, manifest: dict[str, Any]) -> tuple[str, ...]:
    """The manifest's ``scripts`` (relative ``.py`` paths inside the pack, run in this order) after
    checking them and the gameplay ``api`` version they need."""
    listed: Any = manifest.get('scripts', [])
    if not isinstance(listed, list) or not all(isinstance(s, str) for s in listed):  # type: ignore[union-attr]
        raise PackError(f"{path}: scripts must be a list of paths")
    scripts: list[str] = listed  # type: ignore[assignment]
    api: Any = manifest.get('api')
    if scripts or api is not None:
        if not isinstance(api, int) or isinstance(api, bool) or not 1 <= api <= API_VERSION:
            raise PackError(f"{path}: api must be a gameplay API version from 1 to {API_VERSION}")
    root = folder.resolve()
    for rel in scripts:
        target = (folder / rel).resolve()
        if (rel.startswith(('/', '\\')) or '..' in Path(rel).parts or not rel.endswith('.py')
                or not target.is_relative_to(root)):
            raise PackError(f"{path}: script {rel!r} must be a .py file inside the pack")
        if not target.is_file():
            raise PackError(f"{path}: script {rel!r} does not exist")
    if len(set(scripts)) != len(scripts):
        raise PackError(f"{path}: a script is listed twice")
    return tuple(scripts)


def discover_packs(root: Path | None = None) -> tuple[dict[str, PackManifest], list[Diagnostic]]:
    """Installed packs by ID (folders in sorted order; a repeated ID keeps the first)."""
    root = mods_dir() if root is None else root
    found: dict[str, PackManifest] = {}
    notes: list[Diagnostic] = []
    if not root.is_dir():
        return found, notes
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        if not (folder / MANIFEST_NAME).exists():
            continue
        try:
            manifest = read_manifest(folder)
        except PackError as error:
            notes.append(Diagnostic('error', str(error), folder.name))
            continue
        if manifest.id in found:
            notes.append(Diagnostic('error', f"{folder}: id {manifest.id!r} is already used by "
                                             f"{found[manifest.id].root}", manifest.id))
            continue
        found[manifest.id] = manifest
    return found, notes


def _as_object(value: Any) -> dict[str, Any] | None:
    """A JSON object, or ``None`` for any other value."""
    return value if isinstance(value, dict) else None  # type: ignore[return-value]


def load_settings() -> list[str]:
    """The enabled pack IDs in load order (empty when ``mods.json`` is missing or unreadable)."""
    try:
        with open(settings_path(), 'r', encoding='utf-8') as f:
            data: Any = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    settings = _as_object(data)
    enabled: Any = settings.get('enabled', []) if settings is not None else []
    entries: list[Any] = enabled if isinstance(enabled, list) else []  # type: ignore[assignment]
    result: list[str] = []
    for pack_id in entries:
        if isinstance(pack_id, str) and pack_id not in result:
            result.append(pack_id)
    return result


def save_settings(enabled: Sequence[str]) -> None:
    write_json_atomic(settings_path(), {'version': 1, 'enabled': list(enabled)})


def configured_packs() -> tuple[list[PackManifest], list[Diagnostic]]:
    """The enabled, installed packs in load order, with notes for enabled packs that are missing."""
    installed, notes = discover_packs()
    packs: list[PackManifest] = []
    for pack_id in load_settings():
        if pack_id in installed:
            packs.append(installed[pack_id])
        else:
            notes.append(Diagnostic('warning', f"enabled pack {pack_id!r} is not installed in {mods_dir()}",
                                    pack_id))
    return packs, notes


# ----------------------------------------------------------------------
# Reading and merging layers
# ----------------------------------------------------------------------

def _category_of(rel: str) -> str | None:
    parts = rel.split('/')
    if len(parts) == 2 and parts[0] == 'monsters':
        return 'monster'
    if len(parts) == 2 and parts[0] == 'items':
        if parts[1] in _NOT_ITEMS:
            return None
        return {'consumables.json': 'consumable', 'artifacts.json': 'artifact'}.get(parts[1], 'gear')
    return {'materials/materials.json': 'material', 'spells.json': 'spell',
            'effects.json': 'effect', 'perks.json': 'perk', 'masteries.json': 'mastery',
            'trainers.json': 'trainer', 'backgrounds.json': 'background',
            'traits.json': 'trait'}.get(rel)


def _layer_files(root: Path, pack: str) -> tuple[list[tuple[str, str]], list[Diagnostic]]:
    """``(relative path, category)`` for a layer's record files in merge order."""
    files: list[tuple[str, str]] = []
    notes: list[Diagnostic] = []
    candidates = sorted(p.relative_to(root).as_posix() for p in root.rglob('*.json'))
    for rel in candidates:
        if rel == MANIFEST_NAME or rel == 'dungeon_themes.json':
            continue
        category = _category_of(rel)
        if category is None:
            if pack != BASE:
                notes.append(Diagnostic('warning', f"{pack}: {rel} is not a file packs can change; ignored", pack))
            continue
        files.append((rel, category))
    # Base order: consumables, gear, artifacts and materials before monsters only matters for
    # list order inside a category, which follows the sorted file order.
    return files, notes


def _read_json(path: Path, source: str, pack: str, notes: list[Diagnostic]) -> Any:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as error:
        notes.append(Diagnostic('error', f"{source}: {error}", pack))
        return None


class _Merger:
    def __init__(self) -> None:
        self.records: dict[str, list[Record]] = {c: [] for c in CATEGORIES}
        self.index: dict[tuple[str, str], Record] = {}
        self.notes: list[Diagnostic] = []
        self.themes: dict[str, Any] = {}
        self.theme_sources: dict[str, Source] = {}
        self.theme_packs: list[str] = []
        self.new_kinds: dict[str, list[str]] = {}
        self.scripts = Registry()

    def add(self, record: Record, seen: set[tuple[str, str]]) -> None:
        pack = record.source.pack
        slot = (NAMESPACES[record.category], record.key)
        if slot in seen:
            self.notes.append(Diagnostic('error', f"{record.describe()} repeats an ID the same pack "
                                                  f"already defines", pack))
            return
        seen.add(slot)
        old = self.index.get(slot)
        if old is None:
            self.records[record.category].append(record)
            self.index[slot] = record
            if pack != BASE and record.category == 'consumable':
                self.new_kinds.setdefault(str(record.data.get('material_type')), []).append(pack)
            return
        if old.category != record.category:
            self.notes.append(Diagnostic('error', f"{record.describe()} changes the kind of {old.describe()}", pack))
            return
        record.replaced = [*old.replaced, old.source]
        listed = self.records[record.category]
        # Replaced in place, so list order (and seeded draws) stays put.
        listed[:] = [record if r.key == record.key else r for r in listed]
        self.index[slot] = record
        self._note_override(record, old)

    def _note_override(self, record: Record, old: Record) -> None:
        pack = record.source.pack
        earlier_packs = [s.pack for s in record.replaced if s.pack not in (BASE, pack)]
        if earlier_packs:
            self.notes.append(Diagnostic(
                'conflict', f"{NAMESPACES[record.category]} {record.key!r} is defined by "
                            f"{', '.join(dict.fromkeys(earlier_packs))} and {pack}; {pack} wins "
                            f"(later in load order): {record.source}", pack))
        else:
            self.notes.append(Diagnostic('override', f"{record.describe()} replaces {old.source}", pack))

    def read_layer(self, root: Path, pack: str) -> None:
        files, notes = _layer_files(root, pack)
        self.notes.extend(notes)
        seen: set[tuple[str, str]] = set()
        for rel, category in files:
            data = _read_json(root / rel, f"{pack}: {rel}", pack, self.notes)
            if data is None:
                continue
            if not isinstance(data, list):
                self.notes.append(Diagnostic('error', f"{pack}: {rel} must hold a JSON list of records", pack))
                continue
            key_field = 'id' if category in _KEYED_BY_ID else 'name'
            entries: list[Any] = data  # type: ignore[assignment]
            for i, entry in enumerate(entries):
                source = Source(pack, rel, i)
                item = _as_object(entry)
                if item is None or not isinstance(item.get(key_field), str) or not item[key_field]:
                    self.notes.append(Diagnostic('error', f"{source}: needs a text {key_field!r}", pack))
                    continue
                self.add(Record(category, str(item[key_field]), item, source), seen)
        self._read_themes(root, pack)

    def _read_themes(self, root: Path, pack: str) -> None:
        path = root / 'dungeon_themes.json'
        if not path.exists():
            return
        data = _read_json(path, f"{pack}: dungeon_themes.json", pack, self.notes)
        if not isinstance(data, dict):
            if data is not None:
                self.notes.append(Diagnostic('error', f"{pack}: dungeon_themes.json must be an object", pack))
            return
        raw: dict[str, Any] = data  # type: ignore[assignment]
        if pack == BASE:
            self.themes = json.loads(json.dumps(raw))
            for theme_id in raw.get('themes', {}):
                self.theme_sources[theme_id] = Source(BASE, 'dungeon_themes.json', 0)
            return
        unknown = sorted(set(raw) - _THEME_FILE_KEYS)
        if unknown:
            self.notes.append(Diagnostic('error', f"{pack}: dungeon_themes.json: unknown keys {unknown} "
                                                  f"(packs may set themes, bands, special_levels)", pack))
            return
        self.theme_packs.append(pack)
        themes: Any = raw.get('themes', {})
        if not isinstance(themes, dict):
            self.notes.append(Diagnostic('error', f"{pack}: dungeon_themes.json: themes must be an object", pack))
            return
        theme_entries: dict[str, Any] = themes  # type: ignore[assignment]
        for i, (theme_id, theme) in enumerate(theme_entries.items()):
            source = Source(pack, 'dungeon_themes.json', i)
            old = self.theme_sources.get(str(theme_id))
            if old is not None:
                record = Record('theme', str(theme_id), {}, source, [old])
                self._note_override(record, Record('theme', str(theme_id), {}, old))
            self.themes.setdefault('themes', {})[theme_id] = theme
            self.theme_sources[str(theme_id)] = source
        if 'bands' in raw:
            previous = self.theme_sources.get('\0bands')
            if previous is not None:
                self.notes.append(Diagnostic('conflict', f"spawn bands are replaced by {previous.pack} and {pack}; "
                                                         f"{pack} wins (later in load order)", pack))
            else:
                self.notes.append(Diagnostic('override', f"{pack} replaces the spawn bands "
                                                         f"(dungeon_themes.json bands)", pack))
            self.themes['bands'] = raw['bands']
            self.theme_sources['\0bands'] = Source(pack, 'dungeon_themes.json', 0)
        specials = raw.get('special_levels', [])
        if not isinstance(specials, list):
            self.notes.append(Diagnostic('error', f"{pack}: special_levels must be a list", pack))
            return
        merged: list[Any] = list(self.themes.get('special_levels', []))
        for special in specials:  # type: ignore[misc]
            theme_id = special.get('theme') if isinstance(special, dict) else None  # type: ignore[union-attr]
            merged = [s for s in merged if s.get('theme') != theme_id]
            merged.append(special)
        self.themes['special_levels'] = merged


# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------

def _names(merger: _Merger, *categories: str) -> set[str]:
    return {r.key for c in categories for r in merger.records[c]}


_BUILD_ERRORS = (ValueError, TypeError, KeyError, AttributeError, StopIteration)

# Fields the loaders read as numbers (``int`` ones must be whole numbers).
_NUMBERS = {
    'monster': ('challenge_rating',),
    'consumable': ('weight', 'gold', 'duration'),
    'gear': ('weight', 'gold', 'accuracy', 'ac', 'range', 'power', 'duration', 'value'),
    'artifact': ('weight', 'gold'),
    'material': ('power',),
}
_INTEGERS = {
    'monster': ('xp', 'gold', 'speed', 'mana', 'health', 'strength', 'dexterity', 'constitution', 'level'),
    'consumable': ('min_depth',),
    'artifact': ('enchantment', 'min_depth'),
}


def _field_problems(record: Record) -> list[str]:
    data = record.data
    problems: list[str] = []
    if record.category in ('effect', 'perk', 'mastery', 'background', 'trait'):
        return problems  # these parsers check their own fields (an effect's ``damage`` is a type)
    if record.category == 'material' and 'power' not in data:
        problems.append("power must be a number")
    for name in _NUMBERS.get(record.category, ()):
        value = data.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            problems.append(f"{name} must be a number")
    for name in _INTEGERS.get(record.category, ()):
        value = data.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            problems.append(f"{name} must be a whole number")
    for name in ('damage', 'ammo_damage'):
        span = data.get(name)
        if span is not None and not (isinstance(span, dict) and all(
                isinstance(span.get(k), int) for k in ('min', 'max'))):  # type: ignore[union-attr]
            problems.append(f"{name} must be {{\"min\": whole number, \"max\": whole number}}")
    stack = data.get('stack')
    if stack is not None and not (isinstance(stack, list) and len(stack) == 2  # type: ignore[arg-type]
                                  and all(isinstance(n, int) for n in stack)):  # type: ignore[union-attr]
        problems.append("stack must be [low, high]")
    for name in ('items', 'guaranteed_loot', 'spells', 'affixes'):
        listed = data.get(name)
        if listed is not None and not (isinstance(listed, list) and all(
                isinstance(v, str) for v in listed)):  # type: ignore[union-attr]
            problems.append(f"{name} must be a list of names")
    return problems


def _unknown_affixes(data: dict[str, Any], known: Mapping[str, object]) -> list[str]:
    listed: Any = data.get('affixes', [])
    names: list[Any] = listed if isinstance(listed, list) else []  # type: ignore[assignment]
    return [str(a) for a in names if a not in known]


def _validate(merger: _Merger) -> list[Diagnostic]:
    """Check every merged record by building it with the game's own loaders, then check the
    references between records. Errors name the record's pack, file and position."""
    from classes.backgrounds import parse_background, parse_trait
    from classes.effects import parse_effect
    from classes.equipment_affixes import AFFIXES
    from classes.item import Equipment
    from classes.item_loader import (
        CONSUMABLE_EFFECTS, SKILL_BOOK_EFFECT, Material, artifacts_from_records, build_consumable, build_gear,
        build_skill_book, materials_from_records,
    )
    from classes.masteries import parse_mastery
    from classes.monster_loader import monster_from_record
    from classes.perks import perks_from_records
    from classes.skill_system import skill_names
    from classes.spell_system import parse_spell
    from classes.town import NPC_CONFIG
    from classes.training import parse_trainer

    errors: list[Diagnostic] = []
    items = _names(merger, 'consumable', 'gear', 'artifact')
    gear = _names(merger, 'gear')
    materials = _names(merger, 'material')
    spells = _names(merger, 'spell')
    skills = set(skill_names())
    statuses = _names(merger, 'effect')

    def fail(record: Record, message: str) -> None:
        errors.append(Diagnostic('error', f"{record.describe()}: {message}", record.source.pack))

    def build(record: Record, builder: Callable[[dict[str, Any]], Any]) -> Any:
        problems = _field_problems(record)
        for problem in problems:
            fail(record, problem)
        if problems:
            return None
        try:
            return builder(record.data)
        except _BUILD_ERRORS as error:
            fail(record, f"{type(error).__name__}: {error}")
            return None

    for record in merger.records['effect']:
        build(record, parse_effect)
    for record in merger.records['perk']:
        build(record, lambda d: perks_from_records([d], statuses))
    abilities = {perk_id: 'a perk' for perk_id in _names(merger, 'perk')}
    for record in merger.records['mastery']:
        mastery = build(record, lambda d: parse_mastery(d, statuses))
        if mastery is None:
            continue
        for ability in mastery.abilities:
            if ability.id in abilities:
                fail(record, f"the ID {ability.id!r} belongs to {abilities[ability.id]} already")
            abilities[ability.id] = f"the mastery {mastery.id!r}"
    for record in merger.records['trainer']:
        build(record, parse_trainer)
    for record in merger.records['trait']:
        build(record, parse_trait)
    townsfolk = {npc.name for npc in NPC_CONFIG.npcs}
    kit = _names(merger, 'consumable', 'gear')
    kit |= {f"{material} {name}" for material in materials for name in gear}
    for record in merger.records['background']:
        background = build(record, parse_background)
        if background is None:
            continue
        contact = background.contact
        if contact is not None and contact.npc not in townsfolk:
            fail(record, f"unknown townsperson {contact.npc!r}")
        for entry in (*background.items, *(contact.items if contact is not None else ())):
            if entry.name not in kit:
                fail(record, f"unknown item {entry.name!r}")
    for record in merger.records['monster']:
        data = record.data
        owner = str(record.source)
        build(record, lambda d: monster_from_record(d, owner))
        for on_hit in data.get('on_hit', []):
            hit = _as_object(on_hit)
            if hit is not None and hit.get('status') and hit['status'] not in statuses:
                fail(record, f"unknown status effect {hit['status']!r}")
        for name in [*data.get('items', []), *data.get('guaranteed_loot', [])]:
            if name not in items:
                fail(record, f"unknown item {name!r}")
        for spell_id in data.get('spells', []):
            if spell_id not in spells:
                fail(record, f"unknown spell {spell_id!r}")
    item_effects = {*CONSUMABLE_EFFECTS, *merger.scripts.item_effects}
    spell_effects = tuple(merger.scripts.spell_effects)
    for record in merger.records['consumable']:
        if 'effect' not in record.data or 'value' not in record.data:
            fail(record, "needs 'effect' and 'value'")
        elif record.data['effect'] not in item_effects:
            fail(record, f"unknown effect {record.data['effect']!r} (no built-in or script effect has that name)")
        else:
            build(record, build_consumable)
        if record.data.get('effect') == SKILL_BOOK_EFFECT:
            build(record, build_skill_book)
            if record.data.get('skill') not in skills:
                fail(record, f"teaches unknown skill {record.data.get('skill')!r}")
        spell_id = record.data.get('spell')
        if spell_id is not None and spell_id not in spells:
            fail(record, f"teaches unknown spell {spell_id!r}")
    built_gear: list[Equipment] = []
    for record in merger.records['gear']:
        unknown = _unknown_affixes(record.data, AFFIXES)
        for affix in unknown:
            fail(record, f"unknown affix {affix!r}")
        if not unknown:
            item = build(record, build_gear)
            if isinstance(item, Equipment):
                built_gear.append(item)
        skill = record.data.get('skill')
        if skill is not None and skill not in skills:
            fail(record, f"unknown skill {skill!r}")
    built_materials: list[Material] = []
    for record in merger.records['material']:
        made = build(record, lambda d: materials_from_records([d]))
        if made:
            built_materials.extend(made)
    for record in merger.records['artifact']:
        base = record.data.get('base_item')
        if base is not None:
            if base not in gear:
                fail(record, f"unknown base item {base!r}")
                continue
            if record.data.get('material_type') not in materials:
                fail(record, f"unknown material {record.data.get('material_type')!r}")
                continue
        unknown = _unknown_affixes(record.data, AFFIXES)
        for affix in unknown:
            fail(record, f"unknown affix {affix!r}")
        if not unknown:
            build(record, lambda d: artifacts_from_records([d], equipment=built_gear, materials=built_materials))
    for record in merger.records['spell']:
        build(record, lambda d: parse_spell(d, spell_effects))
        if record.data.get('status') and record.data['status'] not in statuses:
            fail(record, f"unknown status effect {record.data['status']!r}")
    errors.extend(_check_appearances(merger))
    errors.extend(_check_themes(merger))
    return errors


def _check_appearances(merger: _Merger) -> list[Diagnostic]:
    """Unidentified potions and scrolls each need their own appearance."""
    from classes.identification import APPEARANCES, CONSUMABLE_CATEGORIES
    errors: list[Diagnostic] = []
    for category in CONSUMABLE_CATEGORIES:
        kinds = [r for r in merger.records['consumable']
                 if r.data.get('material_type') == category and r.data.get('effect') != 'recall'
                 and not r.data.get('ammo_type')]
        room = len(APPEARANCES[category].descriptions)
        if len(kinds) > room:
            blamed = merger.new_kinds.get(category, [])
            pack = blamed[-1] if blamed else None
            errors.append(Diagnostic('error', f"{len(kinds)} kinds of {category} but only {room} "
                                              f"unidentified appearances (items/appearances.json)", pack))
    return errors


def _check_themes(merger: _Merger) -> list[Diagnostic]:
    from classes.dungeon_themes import parse_theme_config
    try:
        parse_theme_config(merger.themes)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        pack = merger.theme_packs[-1] if merger.theme_packs else None
        return [Diagnostic('error', f"dungeon_themes.json after {pack or 'the base game'}: {error}", pack)]
    return []


# ----------------------------------------------------------------------
# Building and activation
# ----------------------------------------------------------------------

def _assemble(packs: Sequence[PackManifest], base_dir: Path) -> tuple[_Merger, list[Diagnostic]]:
    from classes.item_loader import CONSUMABLE_EFFECTS
    from classes.spell_system import EFFECT_KINDS
    merger = _Merger()
    merger.read_layer(base_dir, BASE)
    if any(d.level == 'error' for d in merger.notes):
        raise ValueError('; '.join(str(d) for d in merger.notes))
    for pack in packs:
        merger.read_layer(pack.root, pack.id)
    merger.scripts, problems = load_scripts([(p.id, p.root, p.scripts) for p in packs],
                                            CONSUMABLE_EFFECTS, EFFECT_KINDS)
    merger.notes.extend(Diagnostic(p.level, p.message, p.pack) for p in problems)
    return merger, _validate(merger)


def build_content(packs: Sequence[PackManifest], base_dir: Path = BASE_DATA_DIR) -> Content:
    """Merge the base game and ``packs`` in order. A pack with errors is dropped (the report says
    which, and why) and the rest are merged again, so the result always validates."""
    active = list(packs)
    dropped: list[Diagnostic] = []
    while True:
        merger, errors = _assemble(active, base_dir)
        errors = [*(d for d in merger.notes if d.level == 'error'), *errors]
        bad = {d.pack for d in errors if d.pack is not None and d.pack != BASE}
        if errors and not bad:
            raise ValueError('; '.join(str(d) for d in errors))
        if not bad:
            notes = [*dropped, *merger.notes]
            return Content(active, merger.records, merger.themes, merger.theme_sources, notes, merger.scripts)
        dropped.extend(errors)
        for pack in active:
            if pack.id in bad:
                dropped.append(Diagnostic('error', f"pack {pack.id} is left out of this run because of "
                                                   f"the errors above", pack.id))
        active = [p for p in active if p.id not in bad]


def apply_content(content: Content) -> None:
    """Install ``content`` as the game's data, replacing the loaded lists in place. Everything is
    built before anything is replaced, so an error leaves the current content in use."""
    from classes import (
        backgrounds, dungeon_themes, effects, item_loader, masteries, monster_loader, perks, scripting, spell_system,
        training,
    )

    def data(category: str) -> list[dict[str, Any]]:
        return [r.data for r in content.records[category]]

    statuses = effects.effects_from_records(data('effect'))
    new_perks = perks.perks_from_records(data('perk'), set(statuses))
    new_masteries = masteries.masteries_from_records(data('mastery'), set(statuses))
    spells = spell_system.spells_from_records(data('spell'), tuple(content.scripts.spell_effects))
    trainers = training.trainers_from_records(data('trainer'))
    origins = backgrounds.backgrounds_from_records(data('background'))
    traits = backgrounds.traits_from_records(data('trait'))
    monsters = monster_loader.monsters_from_records([(str(r.source), r.data) for r in content.records['monster']])
    themes = dungeon_themes.parse_theme_config(content.themes)
    item_loader.install_items(data('consumable'), data('gear'), data('material'), data('artifact'))
    effects.install_effects(statuses)
    perks.install_perks(new_perks)
    masteries.install_masteries(new_masteries)
    training.install_trainers(trainers)
    backgrounds.install(origins, traits)
    spell_system.install_spells(spells)
    monster_loader.install_monsters(monsters)
    dungeon_themes.install_theme_config(themes)
    scripting.install(content.scripts)
    global _active
    _active = content


_active: Content | None = None


def active_content() -> Content | None:
    """The installed content, or ``None`` while the base data loaded at import is in use."""
    return _active


def active_refs() -> list[PackRef]:
    return _active.refs() if _active is not None else []


def activate(packs: Sequence[PackManifest]) -> Content:
    content = build_content(packs)
    apply_content(content)
    return content


def restore(content: Content | None) -> None:
    """Put back content saved from ``active_content()`` (``None`` is the base game)."""
    if content is not _active:
        apply_content(content if content is not None else build_content([]))


def activate_base() -> None:
    """Back to the base game (a no-op when it is already in use)."""
    if _active is not None and _active.packs:
        activate([])


def activate_configured() -> Content:
    """Install the packs ``mods.json`` enables, in its order, for a new run."""
    packs, notes = configured_packs()
    content = activate(packs)
    content.diagnostics[:0] = notes
    return content


def resolve_required(refs: Sequence[PackRef]) -> list[PackManifest]:
    """The installed packs a save needs, in its order; ``MissingPacksError`` names each one that
    is missing or not compatible."""
    installed, _ = discover_packs()
    problems: list[str] = []
    packs: list[PackManifest] = []
    for ref in refs:
        pack = installed.get(ref.id)
        if pack is None:
            problems.append(f"This save needs mod pack {ref.id} {ref.version}, which is not installed in {mods_dir()}.")
        elif not compatible(ref.version, pack.version):
            problems.append(f"This save needs mod pack {ref.id} {ref.version}; version {pack.version} "
                            f"is installed and is not compatible.")
        else:
            packs.append(pack)
    if problems:
        raise MissingPacksError(problems)
    return packs


def activate_for_save(refs: Sequence[PackRef]) -> None:
    """Install the pack setup a save was made with before it loads. Raises ``MissingPacksError``
    (and changes nothing) when a pack is missing, incompatible or fails to load."""
    if [r.id for r in refs] == [r.id for r in active_refs()] and all(
            compatible(saved.version, now.version) for saved, now in zip(refs, active_refs())):
        return
    packs = resolve_required(refs)
    content = build_content(packs)
    if [p.id for p in content.packs] != [r.id for r in refs]:
        failed = [r.id for r in refs if r.id not in {p.id for p in content.packs}]
        raise MissingPacksError([f"Mod pack {pack_id} has errors and cannot load (see the Mods screen)."
                                 for pack_id in failed])
    apply_content(content)


def describe_refs(refs: Sequence[PackRef]) -> str:
    return ', '.join(str(r) for r in refs) if refs else 'base game'

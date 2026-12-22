"""Data packs: manifests, load order, merging, diagnostics, activation and save compatibility."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import pRoguelike
from classes import data_packs, effects, dungeon_themes, item_loader, monster_loader, spell_system
from classes.data_packs import Diagnostic, MissingPacksError, PackError, PackRef
from classes.game import Game
from classes.mods_menu import handle_mods_key, listed_ids, mods_lines
from classes.save_manager import SAVE_VERSION, SaveManager, migrate_packs

EXAMPLE = Path(__file__).parent.parent / 'examples' / 'packs' / 'ashen-wilds'
EXAMPLE_ID = 'example.ashen-wilds'


def _mods(tmp_path: Path) -> Path:
    return tmp_path / 'mods'


def install_example(tmp_path: Path) -> Path:
    """Copy the example pack into the per-user mods folder (the test's temp dir, outside the checkout)."""
    target = _mods(tmp_path) / 'ashen-wilds'
    shutil.copytree(EXAMPLE, target)
    return target


def make_pack(tmp_path: Path, folder: str, pack_id: str, files: dict[str, Any], version: str = '1.0.0') -> Path:
    root = _mods(tmp_path) / folder
    root.mkdir(parents=True)
    (root / 'pack.json').write_text(json.dumps({'format': 1, 'id': pack_id, 'version': version, 'name': folder}))
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
    return root


def goblin(xp: int) -> dict[str, Any]:
    return {'name': 'Goblin', 'xp': xp, 'gold': 1, 'items': [], 'challenge_rating': 0.5,
            'archetype': 'humanoid', 'char': 'o'}


def installed() -> dict[str, data_packs.PackManifest]:
    return data_packs.discover_packs()[0]


def snapshot() -> tuple[Any, ...]:
    return ([i.name for i in item_loader.all_items], [m.name for m in monster_loader.all_monsters],
            list(spell_system.SPELLS), [a.name for a in item_loader.all_artifacts],
            [m.name for m in item_loader.all_materials], list(item_loader.artifact_caches),
            dict(item_loader.spellbook_spells), dungeon_themes.THEME_CONFIG)


# ---------------------------------------------------------------------------
# Manifests, versions, discovery and settings
# ---------------------------------------------------------------------------

def test_base_content_through_the_pack_layer_matches_the_import_time_data() -> None:
    before = snapshot()
    content = data_packs.build_content([])
    assert content.diagnostics == []
    data_packs.apply_content(content)
    assert snapshot() == before


def test_a_pack_overrides_the_one_base_ring_record(tmp_path: Path) -> None:
    assert sum(1 for e in item_loader.all_equipment if e.name == 'Ring') == 1
    make_pack(tmp_path, 'rings', 'rings', {'items/rings.json': [
        {'name': 'Ring', 'type': 'ring', 'body_part': 'finger', 'ac': 1, 'weight': 1}]})
    data_packs.activate(list(installed().values()))
    rings = [e for e in item_loader.all_equipment if e.name == 'Ring']
    assert len(rings) == 1 and rings[0].ac == 1


def test_a_repeated_name_in_base_data_is_an_error(tmp_path: Path) -> None:
    base = tmp_path / 'data'
    shutil.copytree(data_packs.BASE_DATA_DIR, base)
    rings = json.loads((base / 'items' / 'rings.json').read_text())
    (base / 'items' / 'rings.json').write_text(json.dumps([*rings, rings[0]]))
    with pytest.raises(ValueError, match="'Ring'.*repeats an ID"):
        data_packs.build_content([], base_dir=base)


@pytest.mark.parametrize('manifest, problem', [
    ({'format': 2, 'id': 'a', 'version': '1.0.0'}, 'format'),
    ({'format': 1, 'id': 'Bad Id', 'version': '1.0.0'}, 'id must'),
    ({'format': 1, 'id': 'base', 'version': '1.0.0'}, 'id must'),
    ({'format': 1, 'id': 'a', 'version': '1.0'}, 'MAJOR.MINOR.PATCH'),
    ({'format': 1, 'id': 'a', 'version': '1.0.0', 'author': 'x'}, 'unknown keys'),
])
def test_read_manifest_rejects_bad_manifests(tmp_path: Path, manifest: dict[str, Any], problem: str) -> None:
    (tmp_path / 'pack.json').write_text(json.dumps(manifest))
    with pytest.raises(PackError, match=problem):
        data_packs.read_manifest(tmp_path)


def test_compatible_needs_the_same_major_version_and_no_older() -> None:
    assert data_packs.compatible('1.2.0', '1.2.0')
    assert data_packs.compatible('1.2.0', '1.3.1')
    assert not data_packs.compatible('1.2.0', '1.1.9')
    assert not data_packs.compatible('1.2.0', '2.0.0')
    assert not data_packs.compatible('junk', '1.0.0')


def test_discover_reports_repeated_ids_and_broken_manifests(tmp_path: Path) -> None:
    make_pack(tmp_path, 'a-first', 'same', {})
    make_pack(tmp_path, 'b-second', 'same', {})
    broken = _mods(tmp_path) / 'c-broken'
    broken.mkdir()
    (broken / 'pack.json').write_text('{')
    found, notes = data_packs.discover_packs()
    assert list(found) == ['same'] and found['same'].root.name == 'a-first'
    assert [n.level for n in notes] == ['error', 'error']
    assert 'b-second' in notes[0].message and 'c-broken' in notes[1].message


def test_settings_round_trip_and_missing_file(tmp_path: Path) -> None:
    assert data_packs.load_settings() == []
    data_packs.save_settings(['b', 'a'])
    assert data_packs.load_settings() == ['b', 'a']
    assert json.loads((tmp_path / 'mods.json').read_text())['enabled'] == ['b', 'a']


def test_configured_packs_follow_settings_order_and_note_missing_ones(tmp_path: Path) -> None:
    make_pack(tmp_path, 'one', 'one', {})
    make_pack(tmp_path, 'two', 'two', {})
    data_packs.save_settings(['two', 'gone', 'one'])
    packs, notes = data_packs.configured_packs()
    assert [p.id for p in packs] == ['two', 'one']
    assert notes == [Diagnostic('warning', f"enabled pack 'gone' is not installed in {_mods(tmp_path)}", 'gone')]


# ---------------------------------------------------------------------------
# Merging, precedence and diagnostics
# ---------------------------------------------------------------------------

def test_example_pack_adds_and_overrides_content_from_outside_the_checkout(tmp_path: Path) -> None:
    install_example(tmp_path)
    data_packs.save_settings([EXAMPLE_ID])
    content = data_packs.activate_configured()
    assert data_packs.active_refs() == [PackRef(EXAMPLE_ID, '1.0.0')]
    wraith = monster_loader.find_template('Ash Wraith')
    assert wraith is not None and wraith.abilities.spells == ['ember_lance']
    goblin_template = monster_loader.find_template('Goblin')
    assert goblin_template is not None and goblin_template.xp == 24
    assert [m.name for m in monster_loader.all_monsters].count('Goblin') == 1
    dagger = next(e for e in item_loader.all_equipment if e.name == 'Dagger')
    assert dagger.damage == {'min': 2, 'max': 5}
    assert 'ember_lance' in spell_system.SPELLS
    assert item_loader.spellbook_spells['Spellbook of Ember Lance'] == 'ember_lance'
    assert dungeon_themes.get_theme('ashlands').name == 'the ashlands'
    assert any(s.theme == 'ashlands' for s in dungeon_themes.THEME_CONFIG.specials)
    record = content.definition('monster', 'Goblin')
    assert record is not None and str(record.source) == f"{EXAMPLE_ID}: monsters/ashen.json record 2"
    assert [str(s) for s in record.replaced] == ['base: monsters/humanoids.json record 2']
    overrides = [d for d in content.diagnostics if d.level == 'override']
    assert len(overrides) == 2 and all(d.pack == EXAMPLE_ID for d in overrides)


def test_conflicting_packs_resolve_by_load_order_with_a_diagnostic(tmp_path: Path) -> None:
    make_pack(tmp_path, 'alpha', 'alpha', {'monsters/g.json': [goblin(100)]})
    make_pack(tmp_path, 'beta', 'beta', {'monsters/g.json': [goblin(200)]})
    packs = installed()
    for order, winner, xp in ((['alpha', 'beta'], 'beta', 200), (['beta', 'alpha'], 'alpha', 100)):
        content = data_packs.activate([packs[p] for p in order])
        template = monster_loader.find_template('Goblin')
        assert template is not None and template.xp == xp
        conflicts = [d for d in content.diagnostics if d.level == 'conflict']
        assert len(conflicts) == 1
        assert conflicts[0].pack == winner
        assert f"{winner} wins" in conflicts[0].message and 'monsters/g.json record 1' in conflicts[0].message


def test_a_pack_with_errors_is_left_out_and_named(tmp_path: Path) -> None:
    make_pack(tmp_path, 'good', 'good', {'monsters/g.json': [goblin(77)]})
    make_pack(tmp_path, 'bad', 'bad', {'monsters/m.json': [
        {'name': 'Hexer', 'challenge_rating': 1, 'archetype': 'humanoid', 'spells': ['no_such_spell'],
         'items': ['No Such Item']}]})
    packs = installed()
    content = data_packs.activate([packs['bad'], packs['good']])
    assert [p.id for p in content.packs] == ['good']
    errors = [d for d in content.diagnostics if d.level == 'error']
    assert any("bad: monsters/m.json record 1" in d.message and 'no_such_spell' in d.message for d in errors)
    assert any("'No Such Item'" in d.message for d in errors)
    assert any('pack bad is left out' in d.message for d in errors)
    assert monster_loader.find_template('Hexer') is None
    template = monster_loader.find_template('Goblin')
    assert template is not None and template.xp == 77


@pytest.mark.parametrize('files, message', [
    ({'monsters/a.json': [goblin(1)], 'monsters/b.json': [goblin(2)]}, 'repeats an ID'),
    ({'items/consumables.json': [{'name': 'Dagger', 'effect': 'heal', 'value': 1}]}, 'changes the kind'),
    ({'spells.json': [{'id': 'zap', 'name': 'Zap', 'mana_cost': 1, 'targeting': 'cone', 'effect': 'damage'}]},
     "unknown targeting"),
    ({'items/artifacts.json': [{'name': 'Odd Blade', 'base_item': 'Spork', 'material_type': 'Iron'}]},
     "unknown base item 'Spork'"),
    ({'items/consumables.json': [{'name': 'Book', 'effect': 'learn_spell', 'value': 0, 'spell': 'nope'}]},
     "unknown spell 'nope'"),
    ({'items/swords.json': [{'name': 'Odd Sword', 'type': 'weapon', 'skill': 'Juggling'}]}, "unknown skill"),
    ({'monsters/a.json': [{**goblin(1), 'speed': 'fast'}]}, 'speed must be a whole number'),
    ({'monsters/a.json': [{**goblin(1), 'flags': ['teleports']}]}, 'teleports'),
    ({'items/rings.json': [{'name': 'Odd Ring', 'type': 'ring', 'affixes': ['honed']}]}, "Invalid affix 'honed'"),
    ({'items/artifacts.json': [{'name': 'Odd Ring', 'base_item': 'Ring', 'material_type': 'Iron',
                                'affixes': ['honed']}]}, "Invalid affix 'honed'"),
    ({'items/ammo.json': [{'name': 'Odd Bolt', 'type': 'misc', 'ammo_type': 'bolt', 'stack': [3]}]},
     'stack must be [low, high]'),
    ({'items/swords.json': [{'name': 'Odd Sword', 'type': 'weapon', 'damage': 'big'}]}, 'damage must be'),
    ({'items/consumables.json': [{'name': 'Odd Tonic', 'effect': 'heal', 'value': 1, 'min_depth': 'deep'}]},
     'min_depth must be a whole number'),
    ({'materials/materials.json': [{'name': 'Odd Ore'}]}, 'power must be a number'),
    ({'monsters/a.json': {'name': 'x'}}, 'must hold a JSON list'),
    ({'monsters/a.json': [{'xp': 1}]}, "needs a text 'name'"),
    ({'traits.json': [{'id': 'odd', 'name': 'Odd', 'modifiers': {'luck': 1}}]}, "unknown modifier 'luck'"),
    ({'backgrounds.json': [{'id': 'odd', 'name': 'Odd', 'items': ['Spork']}]}, "unknown item 'Spork'"),
    ({'backgrounds.json': [{'id': 'odd', 'name': 'Odd', 'contact': {'npc': 'Nobody', 'greeting': 'Hi', 'gold': 1}}]},
     "unknown townsperson 'Nobody'"),
    ({'dungeon_themes.json': {'default': 'maze'}}, 'unknown keys'),
    ({'dungeon_themes.json': {'bands': [{'from': 1, 'to': 99, 'themes': {'nowhere': 1}}]}}, 'nowhere'),
])
def test_invalid_records_are_errors_attributed_to_the_pack(tmp_path: Path, files: dict[str, Any], message: str) -> None:
    make_pack(tmp_path, 'oops', 'oops', files)
    content = data_packs.build_content(list(installed().values()))
    assert content.packs == []
    errors = [d for d in content.diagnostics if d.level == 'error' and d.pack == 'oops']
    assert any(message in d.message for d in errors), content.report()


def test_too_many_unidentified_potions_is_an_error(tmp_path: Path) -> None:
    potions = [{'name': f'Odd Potion {i}', 'effect': 'heal', 'value': 1, 'material_type': 'potion'}
               for i in range(20)]
    make_pack(tmp_path, 'flood', 'flood', {'items/consumables.json': potions})
    content = data_packs.build_content(list(installed().values()))
    assert content.packs == []
    assert any('unidentified appearances' in d.message for d in content.diagnostics)


def test_spawn_tables_override_themes_and_bands(tmp_path: Path) -> None:
    bands = [{'from': 1, 'to': 20, 'themes': {'caves': 1}}]
    make_pack(tmp_path, 'deep', 'deep', {'dungeon_themes.json': {
        'themes': {'caves': {'name': 'the deep caves', 'layout': 'caves'}}, 'bands': bands}})
    content = data_packs.activate(list(installed().values()))
    assert dungeon_themes.get_theme('caves').name == 'the deep caves'
    band = dungeon_themes.THEME_CONFIG.band_for(1)
    assert band is not None and list(band.themes) == ['caves']
    assert sum(1 for d in content.diagnostics if d.level == 'override') == 2


def test_unsupported_pack_files_are_warned_about(tmp_path: Path) -> None:
    make_pack(tmp_path, 'odd', 'odd', {'classes.json': []})
    content = data_packs.build_content(list(installed().values()))
    assert [p.id for p in content.packs] == ['odd']
    assert any(d.level == 'warning' and 'classes.json' in d.message for d in content.diagnostics)


def test_a_failed_activation_leaves_the_content_in_use(tmp_path: Path) -> None:
    install_example(tmp_path)
    content = data_packs.build_content(list(installed().values()))
    before = snapshot()
    with patch.object(item_loader, 'build_item_set', side_effect=ValueError('boom')), \
            pytest.raises(ValueError, match='boom'):
        data_packs.apply_content(content)
    assert snapshot() == before
    assert data_packs.active_refs() == []


def test_activate_base_restores_the_base_game(tmp_path: Path) -> None:
    before = snapshot()
    install_example(tmp_path)
    data_packs.activate(list(installed().values()))
    assert snapshot() != before
    data_packs.activate_base()
    assert snapshot() == before
    assert data_packs.active_refs() == []


# ---------------------------------------------------------------------------
# Saves
# ---------------------------------------------------------------------------

def _modded_game(tmp_path: Path, mock_stdscr: MagicMock) -> Game:
    install_example(tmp_path)
    data_packs.save_settings([EXAMPLE_ID])
    data_packs.activate_configured()
    game = Game(24, 80, mock_stdscr, seed=4044)
    template = monster_loader.find_template('Ash Wraith')
    assert template is not None
    spot = next((x, y) for y, row in enumerate(game.map) for x, tile in enumerate(row)
                if tile == '.' and (x, y) != (game.player.x, game.player.y)
                and not any(e.x == x and e.y == y for e in game.enemies))
    game.enemies.append(game._make_enemy_from_template(template, *spot))  # pyright: ignore[reportPrivateUsage]
    return game


def _saved(manager: SaveManager, slot: int) -> dict[str, Any]:
    data = json.loads(manager.slot_path(slot).read_text())
    for volatile in ('timestamp', 'playtime'):
        data.pop(volatile, None)
    return data


def test_seeded_modded_run_survives_save_and_load(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = _modded_game(tmp_path, mock_stdscr)
    manager = SaveManager()
    manager.save_game(game, 1)
    first = _saved(manager, 1)
    assert first['version'] == SAVE_VERSION
    assert first['packs'] == [{'id': EXAMPLE_ID, 'version': '1.0.0'}]

    data_packs.activate_base()  # e.g. a base-game save was loaded in between
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    manager.load_game(loaded, 1)
    assert loaded.packs == [PackRef(EXAMPLE_ID, '1.0.0')]
    assert data_packs.active_refs() == loaded.packs
    wraith = next(e for e in loaded.enemies if e.name == 'Ash Wraith')
    assert wraith.abilities.spells == ['ember_lance']
    manager.save_game(loaded, 2)
    assert _saved(manager, 2) == first

    game.process_turn()
    loaded.process_turn()
    assert loaded.turn_count == game.turn_count
    assert (loaded.player.x, loaded.player.y, loaded.player.health) == (game.player.x, game.player.y, game.player.health)


def test_modded_run_round_trips_through_the_terminal_loop(tmp_path: Path) -> None:
    import curses
    from classes.display import TerminalDisplay
    from classes.options import Options
    window = MagicMock()
    window.getmaxyx.return_value = (29, 80)
    game = _modded_game(tmp_path, window)
    game.options = Options(tutorial_hints=False, more_prompt=False)
    manager = SaveManager()
    saves: list[dict[str, Any]] = []
    for slot in (1, 2):
        window.getch.side_effect = [curses.KEY_RIGHT, ord('5'), ord('Q'), ord('y')]
        with patch('curses.color_pair', return_value=0):
            pRoguelike._run_main_loop(TerminalDisplay(window), game)  # pyright: ignore[reportPrivateUsage]
        manager.save_game(game, slot)
        saves.append(_saved(manager, slot))
        data_packs.activate_base()
        game = Game.create_minimal(24, 80, TerminalDisplay(window))
        game.options = Options(tutorial_hints=False, more_prompt=False)
        manager.load_game(game, slot)
        assert game.packs == [PackRef(EXAMPLE_ID, '1.0.0')]
    assert saves[0]['packs'] == saves[1]['packs']
    assert saves[1]['game_state']['turn_count'] > saves[0]['game_state']['turn_count']


def test_older_saves_load_as_base_game_runs(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = Game(24, 80, mock_stdscr, seed=77)
    manager = SaveManager()
    manager.save_game(game, 1)
    path = manager.slot_path(1)
    data = json.loads(path.read_text())
    data['version'] = '2.21'
    del data['packs']
    path.write_text(json.dumps(data))
    install_example(tmp_path)
    data_packs.activate(list(installed().values()))
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    manager.load_game(loaded, 1)
    assert loaded.packs == [] and data_packs.active_refs() == []
    assert monster_loader.find_template('Ash Wraith') is None


def test_a_load_that_fails_after_switching_packs_restores_the_content(
        tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = _modded_game(tmp_path, mock_stdscr)
    manager = SaveManager()
    manager.save_game(game, 1)
    data_packs.activate_base()
    before = snapshot()
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    with patch.object(SaveManager, '_restore_game', side_effect=KeyError('player')), pytest.raises(KeyError):
        manager.load_game(loaded, 1)
    assert snapshot() == before
    assert data_packs.active_refs() == [] and loaded.packs == []


def test_mid_game_load_names_a_missing_pack(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = _modded_game(tmp_path, mock_stdscr)
    SaveManager().save_game(game, 1)
    shutil.rmtree(_mods(tmp_path))
    data_packs.activate_base()
    live = Game(24, 80, mock_stdscr, seed=3)
    turn = live.turn_count
    live.load_mode = True
    live.save_slot = 1
    live.input_handler.handle_load_input(ord('y'))
    assert EXAMPLE_ID in live.messages[-1] and 'Failed to load game' in live.messages[-1]
    assert live.turn_count == turn and live.packs == []


def test_a_newer_compatible_pack_keeps_new_potions_unidentified(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = _modded_game(tmp_path, mock_stdscr)
    manager = SaveManager()
    manager.save_game(game, 1)
    root = _mods(tmp_path) / 'ashen-wilds'
    manifest = json.loads((root / 'pack.json').read_text())
    manifest['version'] = '1.1.0'
    (root / 'pack.json').write_text(json.dumps(manifest))
    potions = json.loads((root / 'items' / 'consumables.json').read_text())
    potions.append({'name': 'Cinder Tonic', 'effect': 'heal', 'value': 5, 'material_type': 'potion'})
    (root / 'items' / 'consumables.json').write_text(json.dumps(potions))
    data_packs.activate_base()
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    manager.load_game(loaded, 1)
    assert loaded.packs == [PackRef(EXAMPLE_ID, '1.1.0')]
    tonic = next(c for c in item_loader.all_consumables if c.name == 'Cinder Tonic')
    assert loaded.item_name(tonic) != 'Cinder Tonic'
    ident = loaded.identification
    assert ident is not None
    old_table = json.loads(manager.slot_path(1).read_text())['identification']
    assert all(ident.appearances[k] == v for k, v in old_table['appearances'].items())
    assert len(set(ident.appearances[k] for k in ident.appearances if ':' not in k)) == \
        len([k for k in ident.appearances if ':' not in k])


def test_migrate_packs_marks_older_saves_as_base_game() -> None:
    data: dict[str, Any] = {'version': '2.21'}
    migrate_packs(data)
    assert data['packs'] == []


@pytest.mark.parametrize('change, problem', [
    ('remove', 'is not installed'),
    ('downgrade', 'is not compatible'),
])
def test_missing_or_incompatible_pack_is_named_and_the_save_kept(
        tmp_path: Path, mock_stdscr: MagicMock, change: str, problem: str) -> None:
    game = _modded_game(tmp_path, mock_stdscr)
    manager = SaveManager()
    manager.save_game(game, 1)
    before = manager.slot_path(1).read_bytes()
    pack_root = _mods(tmp_path) / 'ashen-wilds'
    manifest = json.loads((pack_root / 'pack.json').read_text())
    if change == 'remove':
        manifest['id'] = 'someone.else'
    else:
        manifest['version'] = '0.9.0'
    (pack_root / 'pack.json').write_text(json.dumps(manifest))
    data_packs.activate_base()
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    with pytest.raises(MissingPacksError) as raised:
        manager.load_game(loaded, 1)
    assert EXAMPLE_ID in raised.value.problems[0] and problem in raised.value.problems[0]
    assert manager.slot_path(1).read_bytes() == before
    assert data_packs.active_refs() == []
    assert manager.get_save_info(1)['mods'] == f'{EXAMPLE_ID} 1.0.0'


def test_load_menu_reports_the_missing_pack(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    game = _modded_game(tmp_path, mock_stdscr)
    SaveManager().save_game(game, 1)
    shutil.rmtree(_mods(tmp_path))
    data_packs.activate_base()
    with patch.object(pRoguelike, 'menu_key', return_value=27) as menu, \
            patch.object(pRoguelike, '_run_main_loop') as run:
        pRoguelike.load_existing_game(mock_stdscr, 1)
    run.assert_not_called()
    lines = menu.call_args[0][1]
    assert EXAMPLE_ID in lines[0] and any('The save was kept' in line for line in lines)
    assert SaveManager().slot_path(1).exists()


def test_new_runs_use_the_enabled_packs(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    install_example(tmp_path)
    data_packs.save_settings([EXAMPLE_ID])
    with patch.object(pRoguelike, '_run_main_loop', return_value=True) as run:
        pRoguelike.main(mock_stdscr, {'seed': 5})
    game = run.call_args[0][1]
    assert game.packs == [PackRef(EXAMPLE_ID, '1.0.0')]


# ---------------------------------------------------------------------------
# Mods screen and report
# ---------------------------------------------------------------------------

def test_mods_screen_keys_enable_disable_and_reorder(tmp_path: Path) -> None:
    for name in ('a', 'b', 'c'):
        make_pack(tmp_path, name, name, {})
    packs = installed()
    assert listed_ids(packs, ['c']) == ['c', 'a', 'b']
    assert handle_mods_key(ord('b'), packs, ['c']) == ['c', 'a']
    assert handle_mods_key(ord('a'), packs, ['c', 'a']) == ['a']
    assert handle_mods_key(ord('B'), packs, ['c', 'a']) == ['a', 'c']
    assert handle_mods_key(ord('A'), packs, ['c', 'a']) is None
    assert handle_mods_key(ord('z'), packs, []) is None
    assert handle_mods_key(ord('1'), packs, []) is None
    lines = mods_lines(packs, ['c'], ['report line'])
    assert '  a) [x] 1. c 1.0.0  (c)' in lines and '  b) [ ]    a 1.0.0  (a)' in lines
    assert lines[-1] == 'report line'


def test_mods_report_lists_packs_and_overrides(tmp_path: Path) -> None:
    install_example(tmp_path)
    data_packs.save_settings([EXAMPLE_ID])
    lines = pRoguelike.mods_report()
    assert f'  {EXAMPLE_ID} 1.0.0  Ashen Wilds  (enabled, #1)' in lines
    assert any(line.startswith("override: monster 'Goblin'") for line in lines)


def test_main_menu_notes_pack_problems(tmp_path: Path) -> None:
    data_packs.save_settings(['gone'])
    assert pRoguelike.pack_notes() == [
        f"Mods: warning: enabled pack 'gone' is not installed in {_mods(tmp_path)}"]


def test_a_pack_adds_effects_that_its_monsters_and_spells_use(tmp_path: Path) -> None:
    dread = {'id': 'dread', 'label': 'Dread', 'control': True, 'prevents': ['cast']}
    spell = {'id': 'hush', 'name': 'Hush', 'mana_cost': 1, 'range': 5, 'targeting': 'bolt', 'effect': 'status'}
    hit = {'effect': 'status', 'status': 'dread', 'duration': 3}
    make_pack(tmp_path, 'dread', 'dread', {
        'effects.json': [dread], 'spells.json': [{**spell, 'status': 'dread'}],
        'monsters/m.json': [{**goblin(1), 'on_hit': [hit]}]})
    make_pack(tmp_path, 'broken', 'broken', {
        'effects.json': [{'id': 'odd', 'prevents': ['breathe']}], 'spells.json': [{**spell, 'status': 'nope'}],
        'monsters/m.json': [{**goblin(1), 'on_hit': [{**hit, 'status': 'gone'}]}]})
    installed, _ = data_packs.discover_packs()
    content = data_packs.activate([installed['dread'], installed['broken']])
    assert [p.id for p in content.packs] == ['dread']
    report = '\n'.join(content.report())
    assert "'nope'" in report and "'gone'" in report and 'prevents' in report
    assert effects.EFFECTS['dread'].control and spell_system.SPELLS['hush'].status == 'dread'
    data_packs.activate_base()
    assert 'dread' not in effects.EFFECTS and 'poison' in effects.EFFECTS


def test_a_pack_adds_a_background_and_replaces_a_trait(tmp_path: Path) -> None:
    from classes import backgrounds, class_loader
    from classes.entity import Entity
    base_traits = dict(backgrounds.TRAITS)
    make_pack(tmp_path, 'origins', 'origins', {
        'items/swords.json': [{'name': 'Oar', 'type': 'weapon', 'damage': {'min': 1, 'max': 4}}],
        'backgrounds.json': [{'id': 'ferryman', 'name': 'Ferryman', 'items': ['Crude Oar', {'name': 'Wine', 'count': 2}],
                              'contact': {'npc': 'Little Wren', 'greeting': 'Ahoy.', 'gold': 5}}],
        'traits.json': [{'id': 'haunted', 'name': 'Haunted', 'modifiers': {'resist_cold': 0.5, 'speed': -5}}]})
    data_packs.activate(list(installed().values()))
    player = Entity(1, 1, '@', 'Hero', 50, 0, 0)
    class_loader.apply_class(player, class_loader.all_classes[0])
    backgrounds.apply_background(player, 'ferryman')
    backgrounds.apply_traits(player, ['haunted'])
    assert {'Crude Oar', 'Wine'} <= {item.name.removeprefix('+0 ') for item in player.inventory}
    assert player.resistance('cold') == 0.5 and player.get_stat('speed') == player.speed - 5
    data_packs.activate_base()
    assert backgrounds.TRAITS == base_traits and 'ferryman' not in backgrounds.BACKGROUNDS

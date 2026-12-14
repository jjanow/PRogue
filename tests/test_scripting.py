"""Pack scripts: loading, the gameplay API, hook order, seeded behaviour, errors and saved state."""
from __future__ import annotations

import copy
import json
import shutil
import textwrap
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from classes import data_packs, item_loader, monster_loader, rng, scripting
from classes.data_packs import PackError
from classes.entity import Entity
from classes.game import Game
from classes.item import Item
from classes.item_info import effect_text
from classes.save_manager import SAVE_VERSION, SaveManager, migrate_mod_state
from classes.spell_system import get_spell
from tests.conftest import _apply_minimal_map  # pyright: ignore[reportPrivateUsage]

EXAMPLE = Path(__file__).parent.parent / 'examples' / 'packs' / 'ember-rites'
EXAMPLE_ID = 'example.ember-rites'


def _mods(tmp_path: Path) -> Path:
    return tmp_path / 'mods'


def install_example(tmp_path: Path) -> None:
    shutil.copytree(EXAMPLE, _mods(tmp_path) / 'ember-rites')


def script_pack(tmp_path: Path, folder: str, pack_id: str, script: str,
                files: dict[str, Any] | None = None, manifest: dict[str, Any] | None = None) -> Path:
    """A pack with one script, ``scripts/main.py``, and optional data files."""
    root = _mods(tmp_path) / folder
    (root / 'scripts').mkdir(parents=True)
    (root / 'scripts' / 'main.py').write_text(textwrap.dedent(script))
    data = {'format': 1, 'id': pack_id, 'version': '1.0.0', 'name': folder, 'api': 1,
            'scripts': ['scripts/main.py'], **(manifest or {})}
    (root / 'pack.json').write_text(json.dumps(data))
    for rel, records in (files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(records))
    return root


def scroll(name: str, effect: str, value: int = 0) -> dict[str, Any]:
    return {'name': name, 'type': 'consumable', 'body_part': 'inventory', 'effect': effect, 'value': value,
            'material_type': 'scroll', 'weight': 1, 'gold': 10}


def activate(*pack_ids: str) -> data_packs.Content:
    data_packs.save_settings(list(pack_ids))
    return data_packs.activate_configured()


def consumable(name: str) -> Item:
    return copy.deepcopy(next(i for i in item_loader.all_consumables if i.name == name))


def scripted_game(mock_stdscr: MagicMock, seed: int = 11) -> Game:
    game = Game.create_minimal(24, 80, mock_stdscr)
    _apply_minimal_map(game)
    game.enemies = []
    rng.seed(seed)
    return game


def add_goblin(game: Game, x: int, y: int) -> Entity:
    template = monster_loader.find_template('Goblin')
    assert template is not None
    goblin = game._make_enemy_from_template(template, x, y)  # pyright: ignore[reportPrivateUsage]
    game.enemies.append(goblin)
    return goblin


# ---------------------------------------------------------------------------
# Manifests and loading
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('manifest, problem', [
    ({'api': None}, 'api must be'),
    ({'api': 2}, 'api must be'),
    ({'scripts': 'scripts/main.py'}, 'scripts must be a list'),
    ({'scripts': ['../main.py']}, 'inside the pack'),
    ({'scripts': ['scripts/main.txt']}, 'inside the pack'),
    ({'scripts': ['scripts/other.py']}, 'does not exist'),
    ({'scripts': ['scripts/main.py', 'scripts/main.py']}, 'listed twice'),
])
def test_manifest_scripts_are_checked(tmp_path: Path, manifest: dict[str, Any], problem: str) -> None:
    root = script_pack(tmp_path, 'bad', 'test.bad', 'def register(api): pass\n')
    data = json.loads((root / 'pack.json').read_text())
    data.update(manifest)
    if data.get('api') is None:
        del data['api']
    (root / 'pack.json').write_text(json.dumps(data))
    with pytest.raises(PackError, match=problem):
        data_packs.read_manifest(root)


def test_example_registers_its_effects_and_hook(tmp_path: Path) -> None:
    install_example(tmp_path)
    content = activate(EXAMPLE_ID)
    assert [p.id for p in content.packs] == [EXAMPLE_ID]
    assert not [d for d in content.diagnostics if d.level == 'error']
    registry = scripting.active()
    assert set(registry.item_effects) == {'cinder_burst'}
    assert set(registry.spell_effects) == {'ember_tithe'}
    assert [h.pack for h in registry.hooks['item_used']] == [EXAMPLE_ID]
    spell = get_spell('ember_tithe')
    assert spell is not None and spell.effect == 'ember_tithe'
    assert effect_text(consumable('Scroll of Cinders')) == "Burns every monster within 3 steps of the reader."

    data_packs.activate_base()
    assert not scripting.active().item_effects and get_spell('ember_tithe') is None


@pytest.mark.parametrize('script, message', [
    ('def register(api:\n', 'SyntaxError'),
    ('raise RuntimeError("at import")\n', 'RuntimeError: at import'),
    ('x = 1\n', 'defines no register'),
    ('def register(api):\n    api.on("turn_ended", print)\n', "unknown hook 'turn_ended'"),
    ('def register(api):\n    api.item_effect("heal", print)\n', "'heal' is a built-in effect"),
    ('def register(api):\n    api.item_effect("Bad Name", print)\n', 'must be lower-case'),
    ('def register(api):\n    raise KeyError("oops")\n', 'register failed: KeyError'),
])
def test_a_broken_script_leaves_its_pack_out(tmp_path: Path, script: str, message: str) -> None:
    script_pack(tmp_path, 'bad', 'test.bad', script)
    content = activate('test.bad')
    assert content.packs == []
    errors = [d for d in content.diagnostics if d.level == 'error' and d.pack == 'test.bad']
    assert any('main.py' in d.message and message in d.message for d in errors), errors


def test_an_effect_no_script_registers_is_an_error(tmp_path: Path) -> None:
    script_pack(tmp_path, 'odd', 'test.odd', 'def register(api): pass\n',
                {'items/consumables.json': [scroll('Scroll of Nothing Much', 'nothing_much')]})
    content = activate('test.odd')
    assert content.packs == []
    assert any("unknown effect 'nothing_much'" in d.message for d in content.diagnostics)


def test_two_packs_registering_one_effect_report_a_conflict(tmp_path: Path) -> None:
    for folder, pack_id in (('a', 'test.a'), ('b', 'test.b')):
        script_pack(tmp_path, folder, pack_id, f'''
            def register(api):
                api.item_effect("glow", lambda ctx: ctx.message("{pack_id} glows"))
        ''')
    content = activate('test.a', 'test.b')
    assert scripting.active().item_effects['glow'].pack == 'test.b'
    assert any(d.level == 'conflict' and 'glow' in d.message for d in content.diagnostics)


# ---------------------------------------------------------------------------
# Item and spell effects in play
# ---------------------------------------------------------------------------

def test_scripted_scroll_burns_nearby_monsters_and_credits_kills(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    install_example(tmp_path)
    activate(EXAMPLE_ID)
    game = scripted_game(mock_stdscr)
    near = add_goblin(game, 6, 4)
    far = add_goblin(game, 11, 6)
    near.health = 1
    item = consumable('Scroll of Cinders')
    game.player.add_item(item)
    xp_before = game.player.xp
    game.use_item(item)
    assert near not in game.enemies and far in game.enemies
    assert far.health == far.max_health
    assert game.player.xp > xp_before
    assert any('Cinders scorch the Goblin' in m for m in game.messages)
    assert game.mod_state[EXAMPLE_ID] == {'cinders_read': 1, 'items_used': 1}
    assert item not in game.player.inventory


def test_scripted_spell_hits_heals_and_keeps_a_tally(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    install_example(tmp_path)
    activate(EXAMPLE_ID)
    game = scripted_game(mock_stdscr)
    goblin = add_goblin(game, 8, 4)
    goblin.health = goblin.max_health = 500
    game.player.max_mana = game.player.mana = 50
    game.player.health = 1
    spell = get_spell('ember_tithe')
    assert spell is not None
    game.cast_spell(spell, (8, 4))
    dealt = 500 - int(goblin.health)
    assert dealt > 0
    assert game.player.health == min(game.player.max_health, 1 + dealt // 2)
    assert game.mod_state[EXAMPLE_ID]['tithe_total'] == dealt


def test_a_spell_cast_hook_kill_is_credited_even_after_a_teleport(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    script_pack(tmp_path, 'smite', 'test.smite', '''
        def smite(ctx):
            for creature in ctx.creatures_near(ctx.user.x, ctx.user.y, 20):
                ctx.damage(creature, 10000, "physical")

        def register(api):
            api.on("spell_cast", smite)
    ''')
    activate('test.smite')
    game = scripted_game(mock_stdscr)
    goblin = add_goblin(game, 10, 6)
    game.player.max_mana = game.player.mana = 50
    xp_before = game.player.xp
    spell = get_spell('blink')
    assert spell is not None and spell.effect == 'teleport'
    game.cast_spell(spell, (game.player.x, game.player.y))
    assert goblin not in game.enemies
    assert game.player.xp > xp_before


def test_callbacks_run_in_pack_order(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    for folder, pack_id in (('first', 'test.first'), ('second', 'test.second')):
        script_pack(tmp_path, folder, pack_id, f'''
            def register(api):
                api.on("item_used", lambda ctx: ctx.message("{pack_id} one"))
                api.on("item_used", lambda ctx: ctx.message("{pack_id} two"))
        ''')
    order = ['test.second', 'test.first']
    activate(*order)
    game = scripted_game(mock_stdscr)
    potion = consumable('Health Potion')
    game.player.add_item(potion)
    game.use_item(potion)
    said = [m for m in game.messages if m.startswith('test.')]
    assert said == ['test.second one', 'test.second two', 'test.first one', 'test.first two']


def test_scripted_effects_use_the_seeded_run_rng(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    install_example(tmp_path)
    activate(EXAMPLE_ID)

    def burn(seed: int) -> list[float]:
        game = scripted_game(mock_stdscr, seed)
        goblins = [add_goblin(game, x, 5) for x in (4, 5, 6, 7)]
        for goblin in goblins:
            goblin.health = goblin.max_health = 100
        item = consumable('Scroll of Cinders')
        game.player.add_item(item)
        game.use_item(item)
        return [g.health for g in goblins]

    assert burn(5) == burn(5)
    assert any(burn(5) != burn(seed) for seed in range(6, 12))


def test_a_script_error_is_reported_at_its_hook(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    script_pack(tmp_path, 'bad', 'test.bad', '''
        def boom(ctx):
            ctx.state["tries"] = ctx.state.get("tries", 0) + 1
            raise RuntimeError("kaboom")

        def keep_set(ctx):
            ctx.state["bad"] = {1, 2}

        def register(api):
            api.item_effect("boom", boom)
            api.on("item_used", keep_set)
    ''', {'items/consumables.json': [scroll('Scroll of Boom', 'boom')]})
    activate('test.bad')
    game = scripted_game(mock_stdscr)
    item = consumable('Scroll of Boom')
    game.player.add_item(item)
    game.use_item(item)
    errors = scripting.active().errors
    assert errors[0] == "[Mod test.bad] item_effect:boom failed: RuntimeError: kaboom"
    assert errors[1].startswith("[Mod test.bad] item_used failed: its state must hold only JSON values")
    assert errors[0] in game.messages and errors[1] in game.messages
    assert game.mod_state['test.bad'] == {}  # both callbacks' changes rolled back
    assert not game.game_over
    SaveManager().save_game(game, 1)  # the state still saves


def test_a_script_that_kills_the_player_ends_the_run(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    script_pack(tmp_path, 'doom', 'test.doom', '''
        def register(api):
            api.item_effect("doom", lambda ctx: ctx.damage(ctx.player, 10000, "physical"))
    ''', {'items/consumables.json': [scroll('Scroll of Doom', 'doom')]})
    activate('test.doom')
    game = scripted_game(mock_stdscr)
    item = consumable('Scroll of Doom')
    game.player.add_item(item)
    with patch.object(game, 'handle_player_death') as death:
        game.use_item(item)
    death.assert_called_once()
    assert game.killed_by == 'the Scroll of Doom'


# ---------------------------------------------------------------------------
# Saved state
# ---------------------------------------------------------------------------

def test_pack_state_round_trips_through_save_and_load(tmp_path: Path, mock_stdscr: MagicMock) -> None:
    install_example(tmp_path)
    activate(EXAMPLE_ID)
    game = scripted_game(mock_stdscr)
    for _ in range(2):
        item = consumable('Scroll of Cinders')
        game.player.add_item(item)
        game.use_item(item)
    manager = SaveManager()
    manager.save_game(game, 1)
    saved = json.loads(manager.slot_path(1).read_text())
    assert saved['version'] == SAVE_VERSION
    assert saved['mod_state'] == {EXAMPLE_ID: {'cinders_read': 2, 'items_used': 2}}

    data_packs.activate_base()
    loaded = Game.create_minimal(24, 80, mock_stdscr)
    manager.load_game(loaded, 1)
    assert loaded.mod_state == game.mod_state
    item = consumable('Scroll of Cinders')
    loaded.player.add_item(item)
    loaded.use_item(item)
    assert loaded.mod_state[EXAMPLE_ID]['cinders_read'] == 3


def test_older_saves_get_empty_pack_state() -> None:
    old: dict[str, Any] = {'version': '2.22', 'mod_state': {'x': {}}}
    migrate_mod_state(old)
    assert old['mod_state'] == {}
    new: dict[str, Any] = {'version': SAVE_VERSION, 'mod_state': {'x': {'n': 1}}}
    migrate_mod_state(new)
    assert new['mod_state'] == {'x': {'n': 1}}


# ---------------------------------------------------------------------------
# Both frontends
# ---------------------------------------------------------------------------

def _read_scroll_through(display: Any, game: Game) -> None:
    import pRoguelike
    pRoguelike._run_main_loop(display, game)  # pyright: ignore[reportPrivateUsage]


def _game_with_only_the_scroll(mock_stdscr: Any) -> Game:
    from classes.options import Options
    game = scripted_game(mock_stdscr)
    game.options = Options(tutorial_hints=False, more_prompt=False)
    game.player.inventory.clear()
    game.player.add_item(consumable('Scroll of Cinders'))
    add_goblin(game, 6, 4).health = 500
    return game


def test_scripted_scroll_works_in_the_terminal(tmp_path: Path) -> None:
    from classes.display import TerminalDisplay
    install_example(tmp_path)
    activate(EXAMPLE_ID)
    window = MagicMock()
    window.getmaxyx.return_value = (29, 80)
    game = _game_with_only_the_scroll(window)
    window.getch.side_effect = [ord('i'), ord('a'), 27, ord('Q'), ord('y')]
    with patch('curses.color_pair', return_value=0):
        _read_scroll_through(TerminalDisplay(window), game)
    assert game.mod_state[EXAMPLE_ID]['cinders_read'] == 1
    assert any('Cinders scorch the Goblin' in m for m in game.messages)


def test_scripted_scroll_works_in_the_window(tmp_path: Path) -> None:
    pygame = pytest.importorskip('pygame')
    import os
    from classes.graphics_display import GraphicalDisplay
    install_example(tmp_path)
    activate(EXAMPLE_ID)
    with patch.dict(os.environ, {'SDL_VIDEODRIVER': 'dummy'}):
        try:
            display = GraphicalDisplay(24, None)
            game = _game_with_only_the_scroll(display)
            pygame.event.clear()
            for key, text in ((ord('i'), 'i'), (ord('a'), 'a'), (pygame.K_ESCAPE, ''), (ord('q'), 'Q'),
                              (ord('y'), 'y')):
                mod = pygame.KMOD_SHIFT if text == 'Q' else 0
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=text, mod=mod))
                pygame.event.post(pygame.event.Event(pygame.KEYUP, key=key, mod=mod))
            _read_scroll_through(display, game)
        finally:
            pygame.quit()
    assert game.mod_state[EXAMPLE_ID]['cinders_read'] == 1
    assert any('Cinders scorch the Goblin' in m for m in game.messages)


def test_mods_screen_and_report_mark_packs_that_run_scripts(tmp_path: Path) -> None:
    import pRoguelike
    from classes.mods_menu import mods_lines
    install_example(tmp_path)
    data_packs.save_settings([EXAMPLE_ID])
    packs = data_packs.discover_packs()[0]
    lines = mods_lines(packs, [EXAMPLE_ID], [])
    assert f'  a) [x] 1. Ember Rites 1.0.0  ({EXAMPLE_ID})  runs scripts' in lines
    assert any('install only packs you trust' in line for line in lines)
    assert f'  {EXAMPLE_ID} 1.0.0  Ember Rites  (enabled, #1, runs scripts)' in pRoguelike.mods_report()

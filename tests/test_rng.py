"""The run RNG (classes/rng.py) and seeded, reproducible runs (chunk 22)."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import random as std_random
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from classes import morgue
from classes import rng
from classes.game import Game
from classes.save_manager import SAVE_VERSION, SEED_SAVE_VERSION, SaveManager, migrate_seed
from tools import simulate

ROOT = Path(__file__).resolve().parent.parent


def level_fingerprint(game: Game) -> str:
    """A hash of the current level: map, monsters, items and traps."""
    h = hashlib.sha256()
    h.update('\n'.join(''.join(row) for row in game.map).encode())
    for e in game.enemies:
        h.update(f"{e.name}@{e.x},{e.y}:{e.health}:{e.ai_state.state}".encode())
    for item in game.items:
        h.update(f"{item.name}@{item.x},{item.y}".encode())
    for trap in game.traps:
        h.update(f"{trap.kind}@{trap.x},{trap.y}:{trap.hidden}".encode())
    h.update(f"{game.level_theme}|{game.player.x},{game.player.y}".encode())
    return h.hexdigest()


def _seeded_game(seed: int) -> Game:
    return simulate.make_game('Warrior', seed)


# ----------------------------------------------------------------------
# The module
# ----------------------------------------------------------------------

class TestModule:
    def test_seed_gives_the_standard_stream(self) -> None:
        rng.seed(1234)
        ours = [rng.randint(1, 100) for _ in range(5)] + [rng.random()]
        std_random.seed(1234)
        theirs = [std_random.randint(1, 100) for _ in range(5)] + [std_random.random()]
        assert ours == theirs

    def test_aliases_follow_a_reseed(self) -> None:
        rng.seed(7)
        first = [rng.choice('abcdef') for _ in range(8)]
        rng.seed(7)
        assert [rng.choice('abcdef') for _ in range(8)] == first

    def test_new_seed_draws_nothing_from_the_run_rng(self) -> None:
        rng.seed(3)
        expected = std_random.Random(3).random()
        seed = rng.new_seed()
        assert 0 <= seed < rng.SEED_LIMIT
        assert rng.random() == expected

    def test_parse_seed(self) -> None:
        assert rng.parse_seed('') is None
        assert rng.parse_seed('   ') is None
        assert rng.parse_seed(' 42 ') == 42
        word = rng.parse_seed('dragon')
        assert isinstance(word, int) and word == rng.parse_seed('dragon')
        assert word != rng.parse_seed('Dragon')

    def test_state_round_trips_through_json(self) -> None:
        rng.seed(99)
        saved = json.loads(json.dumps(rng.state_to_json()))
        draws = [rng.random() for _ in range(5)]
        rng.setstate(rng.state_from_json(saved))
        assert [rng.random() for _ in range(5)] == draws


def stray_random(source: str) -> list[str]:
    """Game-code lines that bypass the run RNG: ``import random``, ``from random import ...``
    and unseeded ``Random()``/``SystemRandom()`` generators (line numbers and reasons)."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        line = getattr(node, 'lineno', 0)
        if isinstance(node, ast.Import) and any(a.name == 'random' for a in node.names):
            found.append(f"{line}: imports random (use `from classes import rng as random`)")
        elif isinstance(node, ast.ImportFrom) and node.module == 'random':
            found.append(f"{line}: imports from random")
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr in ('Random', 'SystemRandom') and not node.args and not node.keywords):
            found.append(f"{line}: makes an unseeded generator")
    return found


_PATCH_TARGET = re.compile(r'^random\.\w+$')


def stray_test_random(source: str) -> list[str]:
    """Test lines that seed or patch the standard ``random`` module, which no longer drives the
    game: ``random.seed(...)`` and other calls on it (``random.Random(n)`` is fine) and patch
    targets like ``'random.random'`` (use ``classes.rng.seed`` and ``'classes.rng.random'``)."""
    tree = ast.parse(source)
    imports_random = any(isinstance(n, ast.Import) and any(a.name == 'random' and a.asname is None for a in n.names)
                         for n in ast.walk(tree))
    found: list[str] = []
    for node in ast.walk(tree):
        line = getattr(node, 'lineno', 0)
        if (imports_random and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == 'random'
                and node.func.attr != 'Random'):
            found.append(f"{line}: calls random.{node.func.attr} (use classes.rng)")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and _PATCH_TARGET.match(node.value):
            found.append(f"{line}: patches {node.value!r} (use 'classes.rng.<name>')")
    return found


class TestNoStrayRandom:
    """Game code draws from the run RNG only, and tests seed and patch that RNG."""

    def test_the_checks_catch_offenders(self) -> None:
        assert stray_random("import random\n")
        assert stray_random("from random import choice\n")
        assert stray_random("from classes import rng as random\nr = random.Random()\n")
        assert not stray_random("from classes import rng as random\nrandom.randint(1, 2)\nrandom.Random(5)\n")
        assert stray_test_random("import random\nrandom.seed(3)\n")
        assert stray_test_random("patch('random.random', return_value=0.0)\n")
        assert not stray_test_random("import random\nr = random.Random(3)\n")
        assert not stray_test_random("from classes import rng as run_rng\nrun_rng.seed(3)\n")

    def test_game_code_uses_the_run_rng(self) -> None:
        files = [p for p in (ROOT / 'classes').rglob('*.py') if p.name != 'rng.py']
        files += [ROOT / 'pRoguelike.py', *sorted((ROOT / 'tools').glob('*.py'))]
        offenders = [f"{path.relative_to(ROOT)}:{hit}"
                     for path in files for hit in stray_random(path.read_text(encoding='utf-8'))]
        assert not offenders, '\n'.join(offenders)

    def test_tests_seed_and_patch_the_run_rng(self) -> None:
        offenders = [f"{path.relative_to(ROOT)}:{hit}"
                     for path in sorted((ROOT / 'tests').glob('*.py'))
                     for hit in stray_test_random(path.read_text(encoding='utf-8'))]
        assert not offenders, '\n'.join(offenders)


# ----------------------------------------------------------------------
# Seeded games
# ----------------------------------------------------------------------

class TestSeededGames:
    def test_game_keeps_its_seed(self) -> None:
        assert _seeded_game(5).seed == 5
        assert Game.create_minimal(24, 80, None).seed is None

    def test_identification_follows_the_seed(self) -> None:
        a, b, c = _seeded_game(11), _seeded_game(11), _seeded_game(12)
        assert a.identification.seed == b.identification.seed
        assert a.identification.to_dict() == b.identification.to_dict()
        assert a.identification.seed != c.identification.seed

    def test_same_seed_same_first_level(self) -> None:
        prints: list[str] = []
        for seed in (21, 21, 22):
            game = _seeded_game(seed)
            game.enter_dungeon()
            assert game.enemies or game.items
            prints.append(level_fingerprint(game))
        assert prints[0] == prints[1]
        assert prints[0] != prints[2]

    def test_levels_follow_seed_and_depth_not_what_came_before(self) -> None:
        prints: list[str] = []
        for town_turns in (0, 20):
            game = _seeded_game(23)
            for _ in range(town_turns):
                game.process_turn()
            game.enter_dungeon()
            prints.append(level_fingerprint(game))
        assert prints[0] == prints[1]

    def test_level_generation_leaves_the_run_stream_alone(self) -> None:
        game = _seeded_game(24)
        state = rng.getstate()
        game.enter_dungeon()
        assert rng.getstate() == state

    def test_end_run_records_the_seed(self, tmp_path: Path) -> None:
        game = _seeded_game(31)
        game.end_run(victory=False)
        assert game.morgue_path is not None
        assert "Seed:      31" in Path(game.morgue_path).read_text(encoding='utf-8')
        scores = morgue.load_scores(morgue.SCORES_PATH)
        assert scores[0]['seed'] == 31

    def test_unknown_seed_in_the_morgue(self) -> None:
        record = morgue.RunRecord(
            name='A', race='Human', character_level=1, depth=1, turns=1, gold=0, xp=0,
            victory=False, killed_by='a rat', score=1, timestamp='now')
        assert "Seed:      unknown" in morgue.format_morgue(record)


# ----------------------------------------------------------------------
# Saves
# ----------------------------------------------------------------------

class TestSeedSaves:
    def test_version(self) -> None:
        assert SEED_SAVE_VERSION == '2.14'
        assert tuple(map(int, SAVE_VERSION.split('.'))) >= (2, 14)

    def test_reload_continues_the_same_stream(self, tmp_path: Path) -> None:
        game = _seeded_game(41)
        game.enter_dungeon()
        manager = SaveManager(str(tmp_path))
        manager.save_game(game, 1)
        after_save = [rng.random() for _ in range(10)]
        rng.seed(0)  # anything drawn in between must not matter
        loaded = Game.create_minimal(24, 80, None)
        manager.load_game(loaded, 1)
        assert loaded.seed == 41
        assert [rng.random() for _ in range(10)] == after_save

    def test_migrate_seed(self) -> None:
        old: dict[str, Any] = {'version': '2.13'}
        migrate_seed(old)
        assert old['seed'] is None and old['rng_state'] is None
        current: dict[str, Any] = {'version': SEED_SAVE_VERSION, 'seed': 5, 'rng_state': [3, [1], None]}
        migrate_seed(current)
        assert current['seed'] == 5 and current['rng_state'] == [3, [1], None]

    def test_old_save_loads_with_an_unknown_seed(self, tmp_path: Path) -> None:
        game = _seeded_game(43)
        manager = SaveManager(str(tmp_path))
        manager.save_game(game, 2)
        path = tmp_path / 'save_2.json'
        data = json.loads(path.read_text())
        data['version'] = '2.13'
        del data['seed'], data['rng_state']
        path.write_text(json.dumps(data))
        loaded = Game.create_minimal(24, 80, None)
        manager.load_game(loaded, 2)
        assert loaded.seed is None


# ----------------------------------------------------------------------
# Across processes
# ----------------------------------------------------------------------

_RUN_SCRIPT = """
import hashlib, sys
from classes import morgue
morgue.MORGUE_DIR = sys.argv[1] + '/morgues'
morgue.SCORES_PATH = sys.argv[1] + '/scores.json'
from classes.borg import Borg
from tests.test_rng import level_fingerprint
from tools import simulate
game = simulate.make_game('Mage', 1234)
game.enter_dungeon()
out = [level_fingerprint(game)]
bot = Borg(game, knows_all=True, forced_descent=True)
for _ in range(300):
    if game.game_over or bot.play_turn() is not None:
        break
out.append(level_fingerprint(game))
out.append(hashlib.sha256('\\n'.join(game.messages).encode()).hexdigest())
out.append(f"{game.turn_count} {game.dungeon_level} {game.player.health} {game.player.xp}")
print('\\n'.join(out))
"""


def test_same_seed_same_run_in_separate_processes(tmp_path: Path) -> None:
    """Two interpreters with different hash seeds play the same seeded run identically."""
    outputs: list[str] = []
    for hash_seed in ('1', '2'):
        env = dict(os.environ, PYTHONHASHSEED=hash_seed)
        result = subprocess.run(
            [sys.executable, '-c', _RUN_SCRIPT, str(tmp_path)],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        assert result.returncode == 0, result.stderr
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]
    assert len(outputs[0].splitlines()) == 4

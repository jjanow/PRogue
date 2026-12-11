"""The borg (classes/borg.py): Ctrl+B in the game, the bot of tools/simulate.py."""
from __future__ import annotations

from classes import rng as run_rng
from pathlib import Path
from typing import Any
from unittest import TestCase
from unittest.mock import MagicMock, patch

from classes import morgue
from classes.borg import UNDER_FIRE_TURNS, Borg, chebyshev
from classes.game import Game
from classes.item import Item
from classes.item_loader import all_consumables
from classes.keybindings_loader import load_keybindings
from classes.save_manager import BORG_SAVE_VERSION, SaveManager, migrate_borg
from classes.shop import SHOPKEEPER_TILE
from classes.traps import Trap
from tools import simulate


def _game(class_name: str = 'Warrior', seed: int = 4) -> Game:
    return simulate.make_game(class_name, seed)


def _potion(name: str = 'Healing Potion') -> Item:
    return Item(name, None, value=20, effect_type='heal', material_type='potion')


class TestToggle:
    def test_first_press_warns_second_starts_third_stops(self) -> None:
        game = _game()
        game.toggle_borg()
        assert game.borg is None and game.borg_confirm and not game.borg_used
        assert "Ctrl+B again" in game.messages[-1]
        game.toggle_borg()
        assert isinstance(game.borg, Borg) and game.borg_used and not game.borg_confirm
        game.toggle_borg()
        assert game.borg is None
        assert game.messages[-1] == "You take back control."

    def test_no_warning_once_the_borg_has_played(self) -> None:
        game = _game()
        game.borg_used = True
        game.toggle_borg()
        assert game.borg is not None

    def test_ctrl_b_is_the_default_key(self) -> None:
        assert 2 in load_keybindings().borg


class TestPlay:
    def test_borg_reaches_dungeon_from_overworld_start(self) -> None:
        game = Game(24, 80, None, seed=6)
        assert game.in_overworld
        bot = Borg(game)
        for _ in range(50):
            assert bot.play_turn() is None
            if game.dungeon_level == 1:
                break
        assert game.dungeon_level == 1
        assert not game.in_overworld

    def test_borg_finishes_level_stat_choices(self) -> None:
        game = _game('Mage')
        player = game.player
        before = player.intelligence
        player.gain_xp(player.xp_to_next_level)
        assert player.choose_level_stat('constitution')
        Borg.spend_stat_picks(player)
        assert player.stats.pending_stat_levels == 0
        assert player.intelligence == before + 1

    def test_borg_leaves_town_and_plays_without_errors(self) -> None:
        game = _game('Mage', seed=6)
        assert game.in_town
        game.borg_used = True
        game.toggle_borg()
        for _ in range(400):
            if game.borg is None or game.game_over:
                break
            game.borg_turn()
        assert not game.in_town
        assert game.turn_count > 0

    def test_borg_turn_reports_why_it_stops(self) -> None:
        game = _game()
        game.borg_used = True
        game.toggle_borg()
        assert game.borg is not None
        game.borg.play_turn = lambda: 'no way down found'  # type: ignore[method-assign]
        game.borg_turn()
        assert game.borg is None
        assert game.messages[-1] == "The borg stops: no way down found."

    def test_play_turn_without_a_stair_stops_in_game_but_drops_in_the_harness(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.enemies = []
        game.stairs_x = game.stairs_y = None
        for y, row in enumerate(game.explored):
            for x in range(len(row)):
                game.explored[y][x] = True
        game.items = []
        assert Borg(game).step() == 'no way down found'
        depth = game.dungeon_level
        assert Borg(game, forced_descent=True).step() is None
        assert game.dungeon_level == depth + 1


class TestKnowledge:
    def _unknown_potion(self, game: Game) -> Item:
        """Empty the pack of potions and add one potion of a kind the player does not know."""
        for item in [i for i in game.player.inventory if i.material_type == 'potion']:
            del game.player.inventory[item]
        potions = {c.name for c in all_consumables if c.material_type == 'potion'}
        potion = _potion(next(k for k in game.identification.appearances if k in potions))
        game.identification.known.discard(potion.name)
        game.player.add_item(potion)
        return potion

    def test_in_game_borg_uses_only_known_kinds(self) -> None:
        game = _game()
        game.enter_dungeon()
        potion = self._unknown_potion(game)
        assert Borg(game)._find(lambda i: i.effect_type == 'heal') is None  # pyright: ignore[reportPrivateUsage]
        assert Borg(game, knows_all=True)._find(lambda i: i.effect_type == 'heal') is potion  # pyright: ignore[reportPrivateUsage]
        game.identification.known.add(potion.name)
        assert Borg(game)._find(lambda i: i.effect_type == 'heal') is potion  # pyright: ignore[reportPrivateUsage]

    def test_tries_an_unknown_potion_once_when_safe(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.enemies = []
        potion = self._unknown_potion(game)
        borg = Borg(game)
        assert not game.identification.is_kind_known(potion)
        assert borg.try_unknown()
        assert not borg.try_unknown()  # one try per item

    def test_never_tries_unknowns_when_it_knows_everything(self) -> None:
        game = _game()
        game.enter_dungeon()
        assert not Borg(game, knows_all=True).try_unknown()


class TestTraps:
    def _corridor(self, game: Game) -> None:
        """A 1-wide corridor from (1, 1) east to (10, 1), the rest unexplored behind (6, 1)."""
        game.map = [['#'] * game.width for _ in range(game.height)]
        for x in range(1, 11):
            game.map[1][x] = '.'
        game.explored = [[False] * game.width for _ in range(game.height)]
        for x in range(0, 7):
            for y in range(0, 3):
                game.explored[y][x] = True
        game.player.x, game.player.y = 1, 1
        game.enemies = []
        game.items = []
        game.locked_doors = set()
        game.traps = [Trap(6, 1, 'dart', hidden=False)]
        game.invalidate_flow_field()

    def test_found_trap_stops_exploring_unless_crossing(self) -> None:
        game = _game()
        game.enter_dungeon()
        self._corridor(game)
        assert game.find_nearest_unexplored() is None
        assert game.find_nearest_unexplored(cross_traps=True) == (6, 1)

    def test_borg_walks_up_to_the_trap_and_disarms_it(self) -> None:
        game = _game()
        game.enter_dungeon()
        self._corridor(game)
        borg = Borg(game)
        assert borg.clear_trap_in_way()
        assert chebyshev(game.player.x, game.player.y, 6, 1) == 1
        run_rng.seed(1)
        for _ in range(5):
            if not any(not t.hidden for t in game.traps) or game.player.x >= 6:
                break
            borg.clear_trap_in_way()
        assert game.player.x >= 6 or not game.traps

    def test_found_trap_before_the_stair_is_cleared_not_looped_on(self) -> None:
        """walk_to refuses a path over a found trap without taking a turn; the borg used to call
        it again forever (seed 110 starved on depth 1). Now it walks up to the trap and clears it."""
        game = _game()
        game.enter_dungeon()
        self._corridor(game)
        for x in range(7, 11):
            game.explored[1][x] = True
        game.stairs_x, game.stairs_y = 10, 1
        borg = Borg(game)
        assert borg.descend()
        assert chebyshev(game.player.x, game.player.y, 6, 1) == 1
        run_rng.seed(1)
        depth = game.dungeon_level
        for _ in range(20):
            if game.dungeon_level != depth:
                break
            turn = game.turn_count
            assert borg.descend()
            assert game.turn_count > turn or game.dungeon_level != depth
        assert game.dungeon_level == depth + 1


class TestPursuit(TestCase):
    def test_shopkeeper_can_be_a_destination_but_blocks_through_traffic(self) -> None:
        game = Game.create_minimal(24, 80, None)
        game.map = [
            list('######'),
            list(f'#..{SHOPKEEPER_TILE}.#'),
            list('######'),
        ]
        game.height, game.width = 3, 6
        self.assertIsNone(game.find_path((1, 1), (4, 1)))
        self.assertEqual(game.find_path((1, 1), (3, 1)), [(1, 1), (2, 1), (3, 1)])

    def test_follows_last_seen_position_when_pursuit_leaves_view(self) -> None:
        game = _game()
        game.enter_dungeon()
        game.map = [['#'] * game.width for _ in range(game.height)]
        for x in range(1, 9):
            game.map[4][x] = '.'
        game.player.x, game.player.y = 2, 4
        game.items = []
        game.traps = []
        game.locked_doors = set()
        game.invalidate_flow_field()
        foe = game._make_enemy_from_template(game.get_monster_template(), 7, 4)  # pyright: ignore[reportPrivateUsage]
        game.enemies = [foe]
        game.visible = [[False] * game.width for _ in range(game.height)]
        game.visible[4][7] = True
        bot = Borg(game)

        with patch.object(game, 'process_turn'), patch.object(game, 'find_nearest_unexplored', return_value=(2, 4)):
            bot.play_turn()
            self.assertEqual((game.player.x, game.player.y), (3, 4))
            game.visible[4][7] = False
            foe.x = 8
            bot.play_turn()
            self.assertEqual((game.player.x, game.player.y), (7, 4))


class TestFighting:
    def _adjacent_foe(self, game: Game) -> Any:
        game.enter_dungeon()
        p = game.player
        game.enemies = []
        foe = game._make_enemy_from_template(game.get_monster_template(), p.x, p.y)  # pyright: ignore[reportPrivateUsage]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            if game.map[p.y + dy][p.x + dx] == '.':
                foe.x, foe.y = p.x + dx, p.y + dy
                break
        foe.max_health = foe.health = 10_000
        game.enemies = [foe]
        return foe

    def test_caster_casts_a_bolt_at_an_adjacent_foe(self) -> None:
        """Chunk 21 part 3: a Mage with mana fights with Magic Missile, not its dagger."""
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.known_spells = ['magic_missile']
        borg = Borg(game, knows_all=True)
        mana = game.player.mana
        borg.fight([foe])
        assert borg.result.casts == 1
        assert game.player.mana < mana
        assert foe.health < 10_000

    def test_without_mana_it_melees(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.mana = 0
        borg = Borg(game, knows_all=True)
        borg.fight([foe])
        assert borg.result.casts == 0

    def test_no_cast_when_the_bolt_cannot_reach(self, monkeypatch: Any) -> None:
        """A seen foe behind a corner the bolt's line hits: no mana wasted on the wall."""
        from classes import borg as borg_module
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        def no_hits(*_args: object) -> tuple[list[tuple[int, int]], list[Any]]:
            return [], []
        monkeypatch.setattr(borg_module, 'bolt_hits', no_hits)
        game.player.known_spells = ['magic_missile']
        borg = Borg(game, knows_all=True)
        mana = game.player.mana
        borg.fight([foe])
        assert borg.result.casts == 0
        assert game.player.mana >= mana

    def test_dry_caster_drinks_a_mana_potion(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.mana = 0
        borg = Borg(game, knows_all=True)
        borg.step()
        assert borg.result.mana_potions == 1
        assert game.player.mana > 0
        assert foe.health == 10_000

    def test_caster_with_mana_does_not_drink(self) -> None:
        game = _game('Mage')
        self._adjacent_foe(game)
        assert not Borg(game, knows_all=True).restore_mana_if_dry()

    def test_fighter_never_drinks_mana(self) -> None:
        game = _game('Warrior')
        self._adjacent_foe(game)
        game.player.add_item(next(c for c in all_consumables if c.name == 'Minor Mana Potion'))
        assert not Borg(game, knows_all=True).restore_mana_if_dry()

    def test_low_caster_without_healing_blinks_away(self) -> None:
        game = _game('Mage')
        self._adjacent_foe(game)
        p = game.player
        for item, count in list(p.get_inventory_items()):
            for _ in range(count if item.effect_type == 'heal' else 0):
                p.remove_item(item)
        p.health = p.max_health * 0.2
        start = (p.x, p.y)
        borg = Borg(game, knows_all=True)
        borg.step()
        assert borg.result.blinks == 1
        assert chebyshev(p.x, p.y, *start) >= 2

    def test_no_blink_when_healthy_or_nothing_adjacent(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        p = game.player
        borg = Borg(game, knows_all=True)
        assert not borg.blink_away([foe], 0.35)
        p.health = p.max_health * 0.2
        foe.x, foe.y = p.x + 5, p.y
        assert not borg.blink_away([foe], 0.35)

    def test_caster_wards_up_when_a_foe_is_close(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        borg = Borg(game, knows_all=True)
        borg.fight([foe])
        assert borg.result.wards == 1 and game.player.ward_defense > 0
        borg.fight([foe])
        assert borg.result.wards == 1  # already up: it attacks

    def test_no_ward_when_it_would_leave_no_mana_to_attack(self) -> None:
        game = _game('Mage')
        foe = self._adjacent_foe(game)
        game.player.mana = 4
        assert not Borg(game, knows_all=True).ward_up([foe])

    def test_a_fighter_without_spells_melees(self) -> None:
        game = _game('Warrior')
        foe = self._adjacent_foe(game)
        borg = Borg(game, knows_all=True)
        borg.fight([foe])
        assert borg.result.casts == 0


class TestUnderFire:
    """Chunk 21: an archer in the dark shot the resting bot to death (18 of 26 Mage depth-1 deaths)."""

    def _hurt_alone(self) -> tuple[Game, Borg]:
        game = _game('Mage')
        game.enter_dungeon()
        game.enemies = []
        game.items = []
        p = game.player
        p.health = p.max_health * 0.5
        game.rest_until_healed = MagicMock()
        return game, Borg(game)

    def test_shot_from_the_dark_keeps_moving_instead_of_resting(self) -> None:
        game, bot = self._hurt_alone()
        p = game.player
        game.messages.append("The Kobold fires a sling stone.")
        before = (p.x, p.y, game.turn_count)
        assert bot.step() is None
        game.rest_until_healed.assert_not_called()  # type: ignore[attr-defined]
        assert (p.x, p.y, game.turn_count) != before
        assert bot.under_fire() and bot.result.under_fire_steps == 1

    def test_a_spell_from_the_dark_counts_too(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("The Kobold Shaman casts Magic Missile.")
        bot.step()
        game.rest_until_healed.assert_not_called()  # type: ignore[attr-defined]

    def test_rests_when_nothing_shoots(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("You hear a door open.")
        bot.step()
        game.rest_until_healed.assert_called_once()  # type: ignore[attr-defined]
        assert not bot.under_fire()

    def test_rests_again_once_the_shooting_stops(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("The Kobold fires a sling stone.")
        bot.note_fire()
        assert bot.under_fire()
        game.turn_count += UNDER_FIRE_TURNS
        assert not bot.under_fire()
        bot.step()
        game.rest_until_healed.assert_called_once()  # type: ignore[attr-defined]

    def test_a_collapsed_repeat_is_a_new_shot(self) -> None:
        game, bot = self._hurt_alone()
        game.messages.append("The Kobold fires a sling stone.")
        bot.note_fire()
        game.turn_count += UNDER_FIRE_TURNS
        game.messages.append("The Kobold fires a sling stone.")  # collapsed into "(x2)"
        assert len(game.messages) and game.messages[-1].endswith("(x2)")
        bot.note_fire()
        assert bot.under_fire()

    def test_a_shot_seen_in_a_fight_counts_once_the_shooter_is_out_of_view(self) -> None:
        """The state arms on any shot, seen or not: an archer that steps out of view keeps
        shooting, so the bot does not lie down to rest right after the fight."""
        game, bot = self._hurt_alone()
        archer = game._make_enemy_from_template(game.get_monster_template(), game.player.x, game.player.y)  # pyright: ignore[reportPrivateUsage]
        game.enemies = [archer]
        bot.seen_enemies = MagicMock(return_value=[archer])  # type: ignore[method-assign]
        bot.fight = MagicMock()  # type: ignore[method-assign]
        game.messages.append(f"The {archer.name} fires an arrow.")
        bot.step()
        assert bot.under_fire()
        bot.seen_enemies = MagicMock(return_value=[])  # type: ignore[method-assign]
        bot.step()
        game.rest_until_healed.assert_not_called()  # type: ignore[attr-defined]

    def test_old_messages_do_not_count(self) -> None:
        game = _game('Mage')
        game.enter_dungeon()
        game.messages.append("The Kobold fires a sling stone.")
        bot = Borg(game)
        bot.note_fire()
        assert not bot.under_fire()


class TestRecords:
    def test_save_round_trip(self, minimal_game: Game, mock_stdscr: MagicMock, tmp_path: Path) -> None:
        minimal_game.borg_used = True
        SaveManager(save_dir=str(tmp_path)).save_game(minimal_game, 1)
        loaded = Game.create_minimal(24, 80, mock_stdscr)
        SaveManager(save_dir=str(tmp_path)).load_game(loaded, 1)
        assert loaded.borg_used
        assert loaded.borg is None

    def test_older_saves_were_never_borg_played(self) -> None:
        data: dict[str, Any] = {'version': '2.9'}
        migrate_borg(data)
        assert data['borg_used'] is False
        current: dict[str, Any] = {'version': BORG_SAVE_VERSION, 'borg_used': True}
        migrate_borg(current)
        assert current['borg_used'] is True

    def test_morgue_and_score_row_mark_the_borg(self, tmp_path: Path) -> None:
        record = morgue.RunRecord(
            name="A", race="Elf", character_level=1, depth=1, turns=1, gold=0, xp=0,
            victory=False, killed_by="a rat", score=10, timestamp="t", borg_used=True)
        assert "the borg played this character" in morgue.format_morgue(record)
        rows = morgue.record_score(record, tmp_path / 'scores.json')
        assert rows[0]['borg'] is True


class TestRememberedObjects:
    def test_skipped_item_is_kept_alive(self) -> None:
        """An item the bot gives up on stays referenced, so its id can't be reused by a new item
        (which made bot runs depend on memory layout)."""
        game = _game()
        bot = Borg(game)
        p = game.player
        item = Item('Rock', None, value=0)
        item.x, item.y = p.x, p.y
        game.items = [item]
        game.pickup_item = MagicMock()  # nothing is taken, so the bot gives up on it
        assert bot.pick_up_here() is False
        key = id(item)
        del item
        game.items = []
        assert bot._skipped_items[key].name == 'Rock'  # type: ignore[attr-defined]

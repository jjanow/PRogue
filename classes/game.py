from __future__ import annotations
import copy
import heapq
from classes import rng as random
import sys
import time
from datetime import datetime
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from classes.display import Screen, as_display
from classes.ecs import STAT_NAMES
from classes.entity import Entity
from classes.identification import Identification, kind_of, true_name
from classes.inventory_view import InventoryRows, InventoryView
from classes.item import SEAL_SHARD_MATERIAL, Item, Equipment, make_gold_pile
from classes.map_generator import MapGenerator, RoomType
from classes import data_packs, effects, masteries, perks, scripting
from classes.data_packs import PackRef
from classes.dungeon_themes import choose_theme, get_theme
from classes.static_map_loader import StaticMapLoader
from classes.overworld import (
    MOUNTAIN_TILE,
    PEAK_TILE,
    TRAVEL_PAGE_SIZE,
    TREE_TILE,
    WORLD_BLOCKED,
    WORLD_WALKABLE,
    Location,
    Overworld,
    generate_overworld,
    load_overworld,
)
from classes.item_loader import (
    DETECT_MAGIC_RADIUS, consumables_for_depth,
    all_ammo,
    all_consumables,
    all_equipment,
    artifact_caches,
    create_ammo,
    create_artifact,
    forge_equipment,
    is_artifact,
    quest_artifact_names,
    SKILL_BOOK_EFFECT,
    spellbook_spells,
)
from classes.game_config import GameConfig, OverworldConfig, load_game_config
from classes.level_state import (
    LevelState,
    return_spawn_rolls,
    settle_enemies,
)
from curses import KEY_DOWN, KEY_NPAGE, KEY_PPAGE, KEY_UP
from classes.input_handler import InputHandler
from classes.message_log import MessageLog, more_pages, plural, unread_lines, with_article
from classes.options import Options, auto_pickup_wanted, is_gold, load_options
from classes.targeting import TargetingState, blocking_tiles, chebyshev, compass, describe_tile, enemy_seen, visible_targets
from classes.renderer import Renderer
from classes.combat_system import CombatSystem
from classes.borg import Borg
from classes import backgrounds, perk_menu
from classes.bonuses import total
from classes.character_sheet import COMBAT_PAGE, sheet_pages
from classes.character_values import dark_sight_sources, light_sources, shot_dice, sight_sources
from classes.keybindings_loader import first_key
from classes.perk_menu import PerkChoice
from classes.stat_effects import effect_hint, senses_kind
from classes import skill_system
from classes.locks import place_locks
from classes.spell_system import Spell, ball_hits, cast as resolve_cast, get_spell, learn_spell, max_mana_for
from classes.shop import (
    BOOKSHOP_ID,
    SHOP_CONFIG,
    SHOP_PAGE_SIZE,
    SHOPKEEPER_TILE,
    TOWN_SHOP_TAG_PREFIX,
    Shop,
    make_shop,
    shopkeeper_spot,
)
from classes import morgue
from classes import traps as trap_system
from classes.traps import Trap, known_trap_at, trap_at, trap_type
from classes.monster_loader import (
    MonsterTemplate,
    all_monsters,
    find_final_boss,
    find_template,
    spawnable_monsters,
)
from classes.save_manager import SaveManager, SaveInfo
from classes import features as room_features
from classes.features import FeatureMenu, FeatureState
from classes import quests
from classes import town as town_life
from classes import training
from classes.town import BANK_TILE, BOARD_TILE, TownMenu, TownState
from classes.systems.ai_system import AISystem
from classes.systems.status_system import STATUS_CONFIG, StatusSystem, StatusTickResult, hunger_state
from classes.systems.turn_system import TurnSystem

_TOWN_MAP_PATH = Path(__file__).parent.parent / "data" / "maps" / "town.json"
# Monsters never spawn this close (Chebyshev tiles) to where the player arrives on a level.
ARRIVAL_SAFE_RADIUS = 5
# Survival: what foraging finds, and the dungeon depth travel on the overworld is as hard as.
FORAGE_ITEM = 'Wild Berries'
TRAVEL_DEPTH = 5
# A shorter rest teaches nothing about camping.
CAMP_TURNS = 20
# Chance per new dungeon level that an out-of-depth unique is placed on it,
# and how far (in challenge rating) above the level's normal pool it may be.
UNIQUE_SPAWN_CHANCE = 0.15
UNIQUE_MAX_OUT_OF_DEPTH = 1.5
# A vault (dungeon_themes.json vault level): at most this many guards, and this many items.
VAULT_MAX_GUARDS = 5
VAULT_ITEMS = (5, 8)

# Hunger states in which going down the stairs asks first.
DANGEROUS_HUNGER = frozenset({'Weak', 'Fainting', 'Starving'})
DUNGEON_WALKABLE_TILES = frozenset({'.', '<', '>', '/', '^', 'A', '~', 'f', 'b'})
# Tiles that hide what lies behind them, and the ones whose touching corners do too.
SIGHT_BLOCKERS = frozenset({'#', '+', 'T'})
WALL_CORNERS = frozenset({'#'})
WORLD_SIGHT_BLOCKERS = frozenset({MOUNTAIN_TILE, PEAK_TILE, TREE_TILE})
WORLD_WALL_CORNERS = frozenset({MOUNTAIN_TILE, PEAK_TILE})
# Overworld monsters follow the player over at most this many steps and give up beyond it.
# It bounds the flow field, so an encounter costs the same on a world of any size.
OVERWORLD_PURSUIT_STEPS = 32


class ConfirmPrompt:
    """A yes/no question waiting for a key; ``on_yes`` runs on y."""

    def __init__(self, question: str, on_yes: Callable[[], None]) -> None:
        self.question = question
        self.on_yes = on_yes


# Type alias for the flow field: (distance_map, predecessor_map)
_FlowField = tuple[
    dict[tuple[int, int], int],
    dict[tuple[int, int], tuple[int, int] | None],
]


class Game:
    def __init__(self, height: int, width: int, stdscr: Screen | None, seed: int | None = None,
                 *, start_in_town: bool = False, world_config: OverworldConfig | None = None) -> None:
        """Start a run. ``world_config`` shapes its world (None: ``overworld`` in ``data/game.json``)."""
        # The run seed: given, the run RNG is seeded with it first, so everything below (the
        # identification table included) follows from it; None leaves the RNG as it is.
        if seed is not None:
            random.seed(seed)
        self.seed: int | None = seed
        self.height: int = height
        self.width: int = width
        self.stdscr: Screen | None = stdscr
        if stdscr is not None:
            self.screen_height: int
            self.screen_width: int
            self.screen_height, self.screen_width = stdscr.getmaxyx()
        else:
            self.screen_height = height
            self.screen_width = width
        self.map_generator = MapGenerator(self.screen_height, self.screen_width)
        self.map: list[list[str]] = []
        self._fov_cache: tuple[tuple[object, ...], tuple[tuple[int, int], ...]] | None = None
        self.rooms: list[tuple[int, int, int, int]] = []
        self.player = Entity(width // 2, height // 2, '@', "Player", 100, 0, 0)
        self.player.initialize_player()
        self.player.perks.foes_near = self.foes_near
        self.enemies: list[Entity] = []
        self.items_per_page: int = 26
        self.items: list[Item] = []
        self.messages = MessageLog()
        self.turn_count: int = 0
        self.last_spawn_turn: int = 0
        self.in_town: bool = start_in_town
        self.in_overworld: bool = not start_in_town
        self.dungeon_level: int = 0
        self.stairs_x: int | None = None
        self.stairs_y: int | None = None
        self.stairs_up_x: int | None = None
        self.stairs_up_y: int | None = None
        self.visible: list[list[bool]] = []
        self.explored: list[list[bool]] = []
        self.allow_enemy_spawning: bool = True
        self.game_config: GameConfig = load_game_config()
        world_seed = seed if seed is not None else random.new_seed()
        self._init_world_state(generate_overworld(world_seed, world_config or self.game_config.overworld,
                                                 load_overworld(), self.game_config.final_depth))
        self.max_depth: int = 0
        # Shopkeepers on the current map by position (town shops, or a dungeon shop).
        self.shops: dict[tuple[int, int], Shop] = {}
        # Traps on the current level (classes/traps.py); hidden ones are never shown.
        self.traps: list[Trap] = []
        # Locked doors on the current level: '+' tiles only (classes/locks.py; saved).
        self.locked_doors: set[tuple[int, int]] = set()
        # Theme id of the current dungeon level (classes/dungeon_themes.py; '' in town; saved).
        self.level_theme: str = ''
        self.dark_rooms: set[tuple[int, int, int, int]] = set()
        # Bumped whenever a trap is found, triggered or disarmed (auto-walk stops on it).
        self.trap_events: int = 0
        self.trap_step_confirm: tuple[int, int] | None = None
        self.disarm_mode: bool = False
        # Names of uniques the player has killed this run; they never appear again.
        self.slain_uniques: set[str] = set()
        self.placed_artifacts: set[str] = set()
        # Current townsfolk, shared bank and quests, and the open board or bank screen.
        self.town: TownState = TownState()
        self.town_menu: TownMenu | None = None
        self.inventory_view = InventoryView()
        self.inventory_mode: bool = False
        self.character_stats_mode: bool = False
        self.sheet_page: int = 0
        self.equipment_mode: bool = False
        self.equipment_slot: str | None = None
        self.backpack_mode: bool = False
        self.backpack_page: int = 0
        self.drop_mode: bool = False
        self.throw_mode: bool = False
        self.identify_mode: bool = False
        self.spell_mode: bool = False
        # The skill screen (S): values, titles, effects and spending skill points.
        self.skills_mode: bool = False
        self.skills_page: int = 0
        # The abilities menu (a) and the perk choice opened from the skill screen
        # (``classes/perk_menu.py``); ``perk_aim`` is the tile an active perk is used on.
        self.ability_mode: bool = False
        self.perk_choice: PerkChoice | None = None
        self.perk_aim: tuple[int, int] | None = None
        self.shop_mode: bool = False
        self.active_shop: Shop | None = None
        self.shop_selling: bool = False
        self.shop_page: int = 0
        self.input_handler = InputHandler(self)
        self.renderer = Renderer(self)
        self.combat_system = CombatSystem()
        self.ai_system = AISystem()
        self.status_system = StatusSystem()
        self.turn_system = TurnSystem(self.ai_system, self.status_system)
        self.time: int = 0
        self.selected_slot: int | None = None
        self.debug_mode: bool = False
        self.quit: bool = False
        self.game_over: bool = False
        self.killed_by: str = ""
        self.victory: bool = False
        self.level_cache: dict[tuple[str, int], LevelState] = {}
        # Room features used on the current level (position -> state; saved), the
        # player's piety (raised by altar sacrifices) and the open altar/forge menu.
        self.features: dict[tuple[int, int], FeatureState] = {}
        self.piety: int = 0
        self.feature_menu: FeatureMenu | None = None
        self.walk_mode: bool = False
        self.auto_explore_mode: bool = False
        # The borg (Ctrl+B) playing the character, whether it ever has (saved, shown in the
        # run record), and the first-use warning waiting for a second press.
        self.borg: Borg | None = None
        self.borg_used: bool = False
        # Pack scripts' saved state, by pack ID (``classes/scripting.py``; saved as ``mod_state``).
        self.mod_state: dict[str, dict[str, Any]] = {}
        # The data packs this run uses, in load order (saved; empty for the base game).
        self.packs: list[PackRef] = data_packs.active_refs()
        self.borg_confirm: bool = False
        self.options_mode: bool = False
        self.help_mode: bool = False
        self.help_offset: int = 0
        # Options screen number prompt: the delay being typed (an Options attribute, None when
        # no prompt is open), the digits so far, and the last change's message.
        self.speed_field: str | None = None
        self.speed_input: str = ""
        self.options_status: str = ""
        self.save_manager = SaveManager()
        self.save_mode: bool = False
        self.load_mode: bool = False
        self.delete_mode: bool = False
        self.save_load_menu_mode: bool = False
        self.save_slot: int | None = None
        self.active_save_slot: int | None = None
        self.final_score: int = 0
        self.morgue_path: str = ""
        self.save_info_cache: list[SaveInfo] | None = None
        self.open_mode: bool = False
        self.close_mode: bool = False
        self.rest_mode: bool = False
        self.start_time: float = time.time()
        self._flow_field: _FlowField | None = None
        # The same field with closed doors as walls, for monsters that cannot open doors.
        self._doorless_flow_field: _FlowField | None = None
        self.noise_events: list[tuple[int, int, float]] = []
        self.targeting_mode: bool = False
        self.targeting: TargetingState | None = None
        self.message_log_mode: bool = False
        self.message_log_offset: int = 0
        self._init_ux_state()
        self.generate_level()
        self.messages.append(self.main_quest_text())

    def _init_world_state(self, world: Overworld) -> None:
        self.world: Overworld = world
        # Dungeons whose seal shard the player has claimed (saved); the main dungeon's last
        # level opens once every side dungeon is in it.
        self.cleared_dungeons: set[str] = set()
        self._overworld_explored: list[list[bool]] | None = None
        self._overworld_items: list[Item] = []
        self._overworld_enemies: list[Entity] = []
        # The visible grid update_fov last drew on the overworld and the cells it lit there.
        self._world_sight: tuple[list[list[bool]], tuple[tuple[int, int], ...]] | None = None
        self.travel_mode: bool = False
        self.travel_local: bool = False
        self.travel_page: int = 0
        self.town_id: str = self.world.town_id
        self.town_cache: dict[str, town_life.TownVisit] = {}
        self.town_gate: tuple[int, int] | None = None
        self.last_dungeon_visit: tuple[str, int] | None = None
        self.select_dungeon(self.world.primary_dungeon)

    def select_dungeon(self, location_id: str) -> None:
        site = self.world.locations[location_id]
        if site.kind != 'dungeon':
            raise ValueError(f'{site.name} is not a dungeon')
        self.dungeon_id: str = site.id
        self.final_depth: int = site.final_depth or self.game_config.final_depth
        self.first_depth: int = min(site.first_depth, self.final_depth)

    # ------------------------------------------------------------------
    # The main quest and the seal on the main dungeon
    # ------------------------------------------------------------------
    def side_dungeons(self) -> list[Location]:
        """Every dungeon but the main one, shallowest first."""
        return sorted((site for site in self.world.locations.values()
                       if site.kind == 'dungeon' and site.id != self.world.primary_dungeon),
                      key=lambda site: (site.first_depth, site.final_depth or 0, site.id))

    def seals_left(self) -> list[Location]:
        """Side dungeons whose seal shard is still unclaimed."""
        return [site for site in self.side_dungeons() if site.id not in self.cleared_dungeons]

    def descent_sealed(self) -> bool:
        """True on the main dungeon's second-last level while a seal shard is unclaimed."""
        return (not (self.in_town or self.in_overworld) and self.dungeon_id == self.world.primary_dungeon
                and self.dungeon_level + 1 >= self.final_depth and bool(self.seals_left()))

    def site_depths(self, site: Location) -> str:
        """``site``'s depth range for menus (``''`` for a town)."""
        if site.kind != 'dungeon':
            return ''
        last = site.final_depth or self.game_config.final_depth
        first = min(site.first_depth, last)
        return f'depth {first}' if first == last else f'depths {first}-{last}'

    def site_label(self, site: Location) -> str:
        """``site``'s name with its depths and whether it is conquered (the travel menu)."""
        depths = self.site_depths(site)
        if not depths:
            return site.name
        note = ', conquered' if site.id in self.cleared_dungeons else ''
        return f'{site.name} ({depths}{note})'

    def main_quest_text(self) -> str:
        """The goal of the run, as told at the start."""
        boss = next((m.name for m in all_monsters if m.final_boss), 'its master')
        crown = min(quest_artifact_names) if quest_artifact_names else 'its treasure'
        crypt = self.world.locations[self.world.primary_dungeon]
        home = self.world.town.name
        depth = crypt.final_depth or self.game_config.final_depth
        text = (f"{boss} holds the {crown} on level {depth} of {crypt.name}. "
                f"Bring it back to {home} to win.")
        if self.side_dungeons():
            text += (f" A seal bars the last stair: claim the seal shard at the bottom of each of "
                     f"the valley's {len(self.side_dungeons())} other dungeons to break it.")
        return text

    def main_quest_lines(self) -> list[str]:
        """The main quest's progress for the character screen."""
        crypt = self.world.locations[self.world.primary_dungeon]
        if self.player_has_quest_artifact():
            return ['Main quest', f'  Carry the crown home to {self.world.town.name}']
        sides = self.side_dungeons()
        if sides and self.seals_left():
            done = len(sides) - len(self.seals_left())
            return ['Main quest', f'  Seal shards: {done} of {len(sides)}']
        return ['Main quest', f'  The way down {crypt.name} is open']

    def make_seal_shard(self, site: Location) -> Item:
        return Item(f'Seal Shard of {site.name}', None, weight=1, gold_value=0,
                    material_type=SEAL_SHARD_MATERIAL)

    def _claim_seal_shard(self, item: Item) -> bool:
        """Absorb a picked-up seal shard and conquer its dungeon; False for any other item."""
        if item.material_type != SEAL_SHARD_MATERIAL or isinstance(item, Equipment):
            return False
        site = next((s for s in self.side_dungeons() if self.make_seal_shard(s).name == item.name), None)
        if site is not None:
            self.cleared_dungeons.add(site.id)
        left = len(self.seals_left())
        self.messages.append(f"The {item.name} crumbles to light in your hand. You have conquered "
                             f"{site.name if site else 'this dungeon'}.")
        crypt = self.world.locations[self.world.primary_dungeon].name
        self.messages.append(f"The seal in {crypt} breaks!" if left == 0 else
                             f"The seal in {crypt} weakens ({left} shard{'s' if left != 1 else ''} left).")
        return True

    @property
    def location_name(self) -> str:
        if self.in_overworld:
            return self.world.name
        if self.in_town:
            return self.world.locations[self.town_id].name
        if self.dungeon_id == self.world.primary_dungeon:
            return f'Dungeon Level {self.dungeon_level}'
        return f'{self.world.locations[self.dungeon_id].name}, depth {self.dungeon_level}'

    def _init_ux_state(self) -> None:
        """Options, the yes/no prompt and the examine screen (shared by ``__init__`` and
        ``create_minimal``)."""
        # Player options (options.json in the per-user config folder, not part of a save).
        self.options: Options = load_options()
        # A yes/no question waiting for a key (dangerous actions); see ask_confirm.
        self.confirm_prompt: ConfirmPrompt | None = None
        # Examine (I): picking an item in the inventory, then the item shown.
        self.examine_mode: bool = False
        self.examined_item: Item | None = None
        self.examine_offset = 0

    @property
    def messages(self) -> MessageLog:
        """The message log; assigning any list of strings wraps it in a ``MessageLog``."""
        return self._messages

    @messages.setter
    def messages(self, value: Iterable[str]) -> None:
        self._messages = value if isinstance(value, MessageLog) else MessageLog(value)
        # A new log (a loaded game) counts as read.
        self.message_read_mark: int = self._messages.lines_added

    # ------------------------------------------------------------------
    # The "more" prompt
    # ------------------------------------------------------------------
    def take_more_pages(self) -> list[list[str]]:
        """The "more" pages for the messages logged since the player last read them (none
        when they fit under the HUD or the option is off); marks them all read."""
        lines = unread_lines(self.messages, self.message_read_mark)
        self.mark_messages_read()
        if not self.options.more_prompt or self.borg is not None:
            return []
        return more_pages(lines)

    def on_map_screen(self) -> bool:
        """True when the main loop draws the plain map (no menu, screen or targeting cursor)."""
        return not (
            self.player.stats.pending_stat_levels or self.message_log_mode
            or self.character_stats_mode
            or self.examined_item is not None or self.inventory_mode or self.backpack_mode
            or self.drop_mode or self.throw_mode or self.shop_mode or self.spell_mode
            or self.skills_mode or self.ability_mode or self.identify_mode or self.feature_menu is not None
            or self.town_menu is not None or self.travel_mode
            or self.options_mode or self.save_load_menu_mode
            or self.help_mode or self.debug_mode or self.save_mode or self.load_mode
            or self.delete_mode or self.targeting_mode
        )

    def mark_messages_read(self) -> None:
        self.message_read_mark = self.messages.lines_added

    # ------------------------------------------------------------------
    # Yes/no prompts for dangerous actions
    # ------------------------------------------------------------------
    def ask_confirm(self, question: str, on_yes: Callable[[], None]) -> None:
        """Ask ``question`` (y/n); ``on_yes`` runs if the player presses y. Any other key
        cancels. Only key handlers ask: the borg calls the game methods directly."""
        self.confirm_prompt = ConfirmPrompt(question, on_yes)
        self.messages.append(f"{question} (y/n)")

    def handle_confirm_key(self, key: int) -> None:
        prompt = self.confirm_prompt
        self.confirm_prompt = None
        if prompt is None:
            return
        if key in (ord('y'), ord('Y')):
            prompt.on_yes()
        else:
            self.messages.append("Never mind.")

    def descent_warning(self) -> str | None:
        """The question to ask before going down while Weak or worse with hunger, else None."""
        state = self.player.hunger_state_name
        if state in DANGEROUS_HUNGER:
            return f"You are {state.lower()} with hunger. Go down anyway?"
        return None

    def fountain_warning(self) -> str | None:
        """The question to ask before drinking from a fountain the player has not drunk from
        on this level (no state for it yet), else None."""
        here = room_features.feature_here(self)
        if here is None or here[2] != 'fountain' or (here[0], here[1]) in self.features:
            return None
        return "You don't know what this fountain holds. Drink from it?"

    def ball_blast_warning(self, spell: Spell, aim: tuple[int, int]) -> str | None:
        """The question to ask when a harmful ball spell aimed at ``aim`` would burst over
        the caster (the same burst ``cast`` resolves), else None."""
        if spell.targeting != 'ball' or spell.effect not in ('damage', 'poison', 'status'):
            return None
        _center, hits = ball_hits(self.map, (self.player.x, self.player.y), aim,
                                  [self.player, *self.enemies], spell.range, spell.radius,
                                  blocking_tiles(self.in_overworld))
        if self.player in hits:
            return f"You are inside the {spell.name}'s blast. Cast it anyway?"
        return None

    def descend_by_key(self) -> None:
        """The go-down key: asks first when starving, else takes the stairs and a turn."""
        def go() -> None:
            self.use_stairs('down')
            self.process_turn()
        on_stairs = (self.stairs_x, self.stairs_y) == (self.player.x, self.player.y)
        question = self.descent_warning() if on_stairs and not self.is_final_depth() else None
        if question is not None:
            self.ask_confirm(question, go)
        else:
            go()

    def pickup_by_key(self) -> None:
        """The pick-up key: asks before drinking from an unknown fountain, then a turn passes."""
        def go() -> None:
            self.pickup_item()
            self.process_turn()
        on_item = any((i.x, i.y) == (self.player.x, self.player.y) for i in self.items)
        question = None if on_item else self.fountain_warning()
        if question is not None:
            self.ask_confirm(question, go)
        else:
            go()

    # ------------------------------------------------------------------
    # Examine (I)
    # ------------------------------------------------------------------
    def start_examine(self) -> None:
        """The examine key: from the map it opens the inventory to pick an item; in the
        inventory it toggles picking."""
        if not self.player.inventory:
            self.messages.append("You are carrying nothing.")
            return
        if not self.inventory_mode:
            self.open_inventory()
            self.examine_mode = True
            return
        self.examine_mode = not self.examine_mode

    def menu_page_size(self, limit: int, reserved_rows: int) -> int:
        """Fit page rows to the current display and keep headless page limits."""
        if self.stdscr is None:
            return limit
        return max(1, min(limit, self.stdscr.getmaxyx()[0] - reserved_rows))

    @property
    def pack_page_size(self) -> int:
        return self.menu_page_size(self.items_per_page, 3)

    @property
    def shop_page_size(self) -> int:
        return self.menu_page_size(SHOP_PAGE_SIZE, 4)

    @property
    def travel_page_size(self) -> int:
        return self.menu_page_size(TRAVEL_PAGE_SIZE, 2)

    @property
    def skills_page_size(self) -> int:
        """Skills a page lists: the header, a blank row and the message at the bottom take four rows."""
        return self.menu_page_size(26, 4)

    def resize_menus(self) -> None:
        """Reflow the visible list and reset its letter assignments when row counts change."""
        if self.stdscr is None:
            return
        height, width = self.stdscr.getmaxyx()
        if height != self.screen_height:
            self.backpack_page = 0
            self.shop_page = 0
            self.travel_page = 0
            self.skills_page = 0
            if self.town_menu is not None:
                self.town_menu.page = 0
        self.screen_height, self.screen_width = height, width

    def inventory_pages(self, height: int | None = None) -> list[InventoryRows]:
        """Build the pack pages used for drawing and resolving item letters."""
        if height is None:
            height = self.stdscr.getmaxyx()[0] if self.stdscr is not None else self.screen_height
        return self.inventory_view.pages(self.player.get_inventory_items(), self.item_name, height, self.items_per_page)

    # ------------------------------------------------------------------
    # Auto-pickup
    # ------------------------------------------------------------------
    def auto_pickup(self) -> None:
        """Pick up what the options say to (ammo, gold) on the player's tile; no turn."""
        for item in [i for i in self.items if (i.x, i.y) == (self.player.x, self.player.y)]:
            if auto_pickup_wanted(item, self.options):
                self._take_from_floor(item)

    def _take_from_floor(self, item: Item) -> None:
        self.items.remove(item)
        if self._claim_seal_shard(item):
            return
        if is_gold(item):
            amount = int(item.value or item.gold_value or 0) * max(1, item.quantity)
            amount = round(perks.modify(self.player, 'gold_found', amount))
            self.player.money += amount
            self.messages.append(f"You pick up {amount} gold.")
            return
        count = item.quantity if item.is_ammo else 1
        self.player.add_item(item, count)
        if count > 1:
            self.messages.append(f"You picked up {count} {plural(self.item_name(item), count)}.")
        else:
            self.messages.append(f"You picked up {with_article(self.item_name(item))}.")
        self._handle_unknown(item)
        self._sense_item(item)

    def _handle_unknown(self, item: Item) -> None:
        """Item Lore: handling an unidentified item trains it, and identifies one within the player's skill."""
        if isinstance(item, Equipment) and perks.modify(self.player, 'curse_hold', 1) <= 0:
            item.curse_known = True
        if self.identification.is_fully_known(item):
            return
        known = skill_system.recognises(self.player, item)
        if known:
            self.identification.identify_fully(item)
            self.messages.append(f"You know your goods: this is {with_article(self.item_name(item))}.")
        self.messages.extend(skill_system.practice(
            self.player, skill_system.ITEM_LORE, 'item_handled', skill_system.worth_difficulty(skill_system.full_worth(item)),
            item.name, known))

    def _appraise(self) -> None:
        """A perk's ``appraise``: know the items in view that Item Lore could tell by touch."""
        reach = perks.modify(self.player, 'appraise', 0)
        if reach <= 0:
            return
        here = (self.player.x, self.player.y)
        for item in self.items:
            if (item.x is not None and item.y is not None and not is_gold(item) and self.visible[item.y][item.x]
                    and chebyshev(here, (item.x, item.y)) <= reach and skill_system.recognises(self.player, item)):
                self._handle_unknown(item)

    @property
    def identification(self) -> Identification:
        """The player's item knowledge and this game's appearance table."""
        if self.player.identification is None:
            self.player.identification = Identification.generate()
        return self.player.identification

    def item_name(self, item: Item) -> str:
        """``item``'s name as the player knows it ("murky potion" until identified)."""
        return self.player.item_name(item)

    @property
    def walk_speed(self) -> int:
        """Milliseconds between animated steps (the walking speed option)."""
        return self.options.walk_speed

    @classmethod
    def create_minimal(cls, height: int, width: int, stdscr: Screen | None) -> Game:
        """Create a minimal game instance for loading saves without generating content."""
        game = cls.__new__(cls)
        game._fov_cache = None
        game.height = height
        game.width = width
        game.stdscr = stdscr
        if stdscr is not None:
            game.screen_height, game.screen_width = stdscr.getmaxyx()
        else:
            game.screen_height = height
            game.screen_width = width

        game.player = Entity(width // 2, height // 2, '@', "Player", 100, 0, 0)
        game.player.initialize_player()
        game.player.perks.foes_near = game.foes_near

        game.enemies = []
        game.items = []
        game.messages = []
        game.rooms = []
        game.map = []
        game.visible = []
        game.explored = []

        game.turn_count = 0
        game.last_spawn_turn = 0
        game.in_town = False
        game.in_overworld = False
        game.dungeon_level = 1
        game.allow_enemy_spawning = True
        game.game_config = load_game_config()
        game._init_world_state(load_overworld())
        game.level_theme = ''
        game.dark_rooms = set()
        game.traps = []
        game.locked_doors = set()
        game.trap_events = 0
        game.trap_step_confirm = None
        game.disarm_mode = False
        game.stairs_x = None
        game.stairs_y = None
        game.stairs_up_x = None
        game.stairs_up_y = None
        game.inventory_view = InventoryView()
        game.items_per_page = 26
        game.inventory_mode = False
        game.character_stats_mode = False
        game.sheet_page = 0
        game.equipment_mode = False
        game.equipment_slot = None
        game.backpack_mode = False
        game.backpack_page = 0
        game.drop_mode = False
        game.throw_mode = False
        game.identify_mode = False
        game.spell_mode = False
        game.skills_mode = False
        game.skills_page = 0
        game.ability_mode = False
        game.perk_choice = None
        game.perk_aim = None
        game.shop_mode = False
        game.active_shop = None
        game.shop_selling = False
        game.shop_page = 0
        game.shops = {}
        game.time = 0
        game.selected_slot = None
        game.debug_mode = False
        game.quit = False
        game.game_over = False
        game.killed_by = ""
        game.victory = False
        game.max_depth = 0
        game.slain_uniques = set()
        game.placed_artifacts = set()
        game.town = TownState()
        game.town_menu = None
        game.level_cache = {}
        game.features = {}
        game.piety = 0
        game.feature_menu = None
        game.walk_mode = False
        game.auto_explore_mode = False
        game.borg = None
        game.borg_used = False
        game.packs = data_packs.active_refs()
        game.mod_state = {}
        game.borg_confirm = False
        game.seed = None
        game.options_mode = False
        game.options = load_options()
        game.help_mode = False
        game.help_offset = 0
        game.speed_field = None
        game.speed_input = ""
        game.options_status = ""
        game.save_manager = SaveManager()
        game.save_mode = False
        game.load_mode = False
        game.delete_mode = False
        game.save_load_menu_mode = False
        game.save_slot = None
        game.active_save_slot = None
        game.final_score = 0
        game.morgue_path = ""
        game.save_info_cache = None
        game.open_mode = False
        game.close_mode = False
        game.rest_mode = False
        game.start_time = time.time()
        game._flow_field = None
        game._doorless_flow_field = None
        game.noise_events = []
        game.targeting_mode = False
        game.targeting = None
        game.message_log_mode = False
        game.message_log_offset = 0
        game._init_ux_state()

        game.map_generator = MapGenerator(game.screen_height, game.screen_width)
        game.input_handler = InputHandler(game)
        game.renderer = Renderer(game)
        game.combat_system = CombatSystem()
        game.ai_system = AISystem()
        game.status_system = StatusSystem()
        game.turn_system = TurnSystem(game.ai_system, game.status_system)

        return game

    def _serialize_rooms(self, rooms: list[tuple[int, int, int, int]]) -> list[list[int]]:
        return [list(room) for room in rooms]

    def _deserialize_rooms(self, serialized_rooms: list[list[int]]) -> list[tuple[int, int, int, int]]:
        return [
            (int(r[0]), int(r[1]), int(r[2]), int(r[3]))
            for r in serialized_rooms
        ]

    def open_character_stats_screen(self) -> None:
        self.character_stats_mode = True
        self.sheet_page = 0

    def open_combat_stats_screen(self) -> None:
        """The character sheet, open at its combat page."""
        self.character_stats_mode = True
        self.sheet_page = next(i for i, page in enumerate(sheet_pages(self)) if page.title == COMBAT_PAGE)

    def spawn_item_in_inventory(self) -> None:
        item = self.create_random_item()
        self.player.add_item(item)
        self.messages.append(f"Spawned {true_name(item)} in your inventory.")

    def spawn_items(self, num_items: int | None = None) -> None:
        if num_items is None:
            num_items = max(1, (5 + self.dungeon_level) // 2)
        for _ in range(num_items):
            pos = self.get_random_floor()
            if not pos:
                break
            x, y = pos
            item = self.create_random_item()
            item.x, item.y = x, y
            self.items.append(item)

    def create_random_item(self) -> Item:
        ground_loot_pool: list[Item | Equipment] = (
            consumables_for_depth(self.dungeon_level) + list(all_equipment) + all_ammo * 3
        )
        item_template = random.choice(ground_loot_pool)
        if item_template.is_ammo:
            return create_ammo(item_template, random.randint(*item_template.stack_range))
        if isinstance(item_template, Equipment):
            return forge_equipment(item_template, depth=self.dungeon_level)
        else:
            return Item(
                item_template.name,
                item_template.effect,
                duration=getattr(item_template, "duration", None),
                value=getattr(item_template, "value", None),
                weight=item_template.weight,
                effect_type=getattr(item_template, "effect_type", None),
                gold_value=item_template.gold_value,
                material_type=item_template.material_type,
            )

    def create_ammo_for(self, launcher: Item) -> Item | None:
        """A full stack of the ammo ``launcher`` shoots, or None if it shoots nothing known."""
        launches = launcher.launches if isinstance(launcher, Equipment) else None
        template = next((a for a in all_ammo if a.ammo_type == launches), None)
        if template is None:
            return None
        return create_ammo(template, template.stack_range[1])

    def create_specific_item(self, category: str) -> Item | None:
        if category == 'potion':
            if not all_consumables:
                self.messages.append("Error: No consumables available.")
                return None
            template: Item | Equipment = random.choice(all_consumables)
        else:
            if category == 'ring':
                pool: list[Equipment] = [e for e in all_equipment if e.slot.startswith('ring')]
            else:
                pool = [e for e in all_equipment if e.slot == category]
            if not pool:
                if not all_equipment:
                    self.messages.append(f"Error: No equipment available for category '{category}' and no equipment loaded.")
                    return None
                pool = list(all_equipment)
                self.messages.append(f"Warning: No specific items found for '{category}', using random equipment.")
            template = random.choice(pool)

        if isinstance(template, Equipment):
            return forge_equipment(template, depth=self.dungeon_level)
        else:
            return Item(
                template.name,
                template.effect,
                duration=getattr(template, "duration", None),
                value=getattr(template, "value", None),
                weight=template.weight,
                effect_type=getattr(template, "effect_type", None),
                gold_value=template.gold_value,
                material_type=template.material_type,
            )

    def map_current_level(self) -> None:
        for y in range(self.height):
            for x in range(self.width):
                self.explored[y][x] = True
        self.messages.append("The layout of the area reveals itself.")

    def level_up_player(self) -> None:
        previous_level = self.player.level
        self.player.gain_xp(self.player.xp_to_next_level)
        if self.player.level > previous_level:
            self.messages.append(f"You reach level {self.player.level}!")

    def combat(self, attacker: Entity, defender: Entity) -> bool:
        defeated = self.combat_system.combat(attacker, defender, self.messages)
        if not defeated and attacker.offhand_weapon is not None and defender.health > 0:
            # Dual Wielding: the off-hand weapon swings in the same turn.
            defeated = self.combat_system.combat(attacker, defender, self.messages, offhand=True)

        if defeated:
            if defender in self.enemies:
                self._enemy_defeated(attacker, defender)
            elif defender == self.player:
                self.killed_by = attacker.name
                self.handle_player_death()

        if attacker == self.player:
            self.process_turn()

        return defeated

    def any_enemy_seen(self) -> bool:
        """True if the player can see at least one monster (invisible ones only when adjacent)."""
        origin = (self.player.x, self.player.y)
        return any(enemy_seen(e, self.visible, origin) for e in self.enemies)

    def seen_enemies(self) -> list[Entity]:
        """The monsters the player can see now."""
        origin = (self.player.x, self.player.y)
        return [e for e in self.enemies if enemy_seen(e, self.visible, origin)]

    def held_keys_allowed(self) -> bool:
        """A held movement key may repeat: plain map or targeting cursor, no prompt open, borg off."""
        return (self.confirm_prompt is None and self.borg is None and self.trap_step_confirm is None
                and (self.on_map_screen() or self.targeting_mode))

    def disturb(self) -> None:
        """Stop a held key from repeating (Angband's disturb): drop the keys queued ahead."""
        if self.stdscr is not None:
            as_display(self.stdscr).disturb()

    def step_by_key(self, dx: int, dy: int) -> None:
        """One step or attack from a movement key, disturbing a held key when something comes up."""
        seen = self.seen_enemies()
        health, level_map, trap_events = self.player.health, self.map, self.trap_events
        self.player_move_or_attack(dx, dy)
        if (any(e not in seen for e in self.seen_enemies()) or self.player.health < health
                or self.map is not level_map or self.trap_events != trap_events
                or not self.held_keys_allowed()):
            self.disturb()

    def enemy_died(self, enemy: Entity) -> None:
        """A monster died of something other than an attack (poison): the player gets the credit."""
        if enemy in self.enemies:
            self.messages.append(f"{enemy.name} dies.")
            self._enemy_defeated(self.player, enemy)

    def credit_kill(self, enemy: Entity) -> None:
        """A perk killed a monster: the player gets the credit, once."""
        if enemy in self.enemies:
            self._enemy_defeated(self.player, enemy)

    def _enemy_defeated(self, attacker: Entity, defender: Entity) -> None:
        self.enemies.remove(defender)
        if attacker is self.player:
            perks.emit(attacker, 'kill', perks.Moment(target=defender))
        if any(m.unique and m.name == defender.name for m in all_monsters):
            self.slain_uniques.add(defender.name)
        dropped_items: list[Item] = []
        if attacker == self.player:
            dropped_items = self.combat_system.player_attack_enemy(attacker, defender, self.messages, depth=self.dungeon_level)
        for item in dropped_items:
            self.items.append(item)
            self.messages.append(f"{defender.name} dropped {with_article(self.item_name(item))}!")
        self.drop_carried(defender)

    # ------------------------------------------------------------------
    # Ranged combat and throwing
    # ------------------------------------------------------------------
    def missile_weapon(self) -> Equipment | None:
        for slot in self.player.equipment.values():
            if slot['name'] == 'missile weapon' and slot['item'] is not None:
                return slot['item']
        return None

    def quiver(self) -> tuple[Item, int] | None:
        """The ammo stack in the pack that fits the equipped missile weapon."""
        launcher = self.missile_weapon()
        if launcher is None or launcher.launches is None:
            return None
        for item, count in self.player.get_inventory_items():
            if item.ammo_type == launcher.launches and count > 0:
                return item, count
        return None

    def start_fire(self) -> None:
        if self._refused('shoot'):
            return
        launcher = self.missile_weapon()
        if launcher is None or launcher.launches is None:
            self.messages.append("You have no missile weapon equipped.")
            return
        stack = self.quiver()
        if stack is None:
            self.messages.append(f"You have no {launcher.launches}s for your {self.item_name(launcher)}.")
            return
        ammo, count = stack
        if not visible_targets(self.enemies, self.visible, (self.player.x, self.player.y)):
            self.messages.append("No target in sight.")
            return
        self.start_targeting(
            f"Fire {self.item_name(ammo)} ({count} left): Tab for monsters, Enter to fire, Esc to cancel.",
            self._fire_at,
        )

    def _fire_at(self, x: int, y: int) -> None:
        if self._refused('shoot'):
            return
        launcher = self.missile_weapon()
        stack = self.quiver()
        if launcher is None or stack is None:
            return
        if (x, y) == (self.player.x, self.player.y):
            self.messages.append("You can't shoot yourself.")
            return
        self.shoot(x, y)
        self.process_turn()

    def shoot(self, x: int, y: int) -> bool:
        """One shot at (x, y) with the missile weapon, without a turn passing; False without ammunition."""
        launcher = self.missile_weapon()
        stack = self.quiver()
        if launcher is None or stack is None:
            return False
        x, y = self._confused_aim(x, y)
        ammo, _ = stack
        self.player.remove_item(ammo)
        self._launch(ammo, (x, y), max(1, launcher.range), shot_dice(ammo, launcher), fired=True, weapon=launcher)
        return True

    def start_throw(self) -> None:
        if self._refused('shoot'):
            return
        if not self.player.inventory:
            self.messages.append("You have nothing to throw.")
            return
        self.throw_mode = True
        self.backpack_page = 0

    def handle_throw_input(self, key: int) -> None:
        items = self.player.get_inventory_items()
        if key == 27:
            self.throw_mode = False
            return
        if key in (ord('+'), ord('='), KEY_NPAGE):
            self.backpack_page = min(self.backpack_page + 1, max(0, (len(items) - 1) // self.pack_page_size))
            return
        if key in (ord('-'), KEY_PPAGE):
            self.backpack_page = max(0, self.backpack_page - 1)
            return
        if not ord('a') <= key < ord('a') + self.pack_page_size:
            return
        index = key - 97 + self.backpack_page * self.pack_page_size
        self.throw_mode = False
        if not 0 <= index < len(items):
            self.messages.append("Invalid item.")
            return
        item, _ = items[index]
        if is_artifact(item):
            self.messages.append(f"You won't risk throwing the {self.item_name(item)}.")
            return
        self.start_targeting(
            f"Throw {self.item_name(item)}: Tab for monsters, Enter to throw, Esc to cancel.",
            lambda tx, ty: self._throw_at(item, tx, ty),
        )

    def _throw_at(self, item: Item, x: int, y: int) -> None:
        if (x, y) == (self.player.x, self.player.y):
            self.messages.append("You keep hold of it.")
            return
        if self._refused('shoot'):
            return
        if self._hurl(item, x, y):
            self.process_turn()

    def throwing_weapon(self) -> Equipment | None:
        """The first weapon made for throwing in the pack (no artifact), for perks that throw."""
        return next((item for item, _ in self.player.get_inventory_items()
                     if isinstance(item, Equipment) and item.slot == 'weapon'
                     and item.skill == skill_system.THROWN and not is_artifact(item)), None)

    def throw_weapon(self, x: int, y: int) -> bool:
        """Throw ``throwing_weapon`` at (x, y) without a turn passing; False without one."""
        weapon = self.throwing_weapon()
        return weapon is not None and self._hurl(weapon, x, y)

    @staticmethod
    def throw_reach(item: Item) -> int:
        """How many tiles ``item`` flies when thrown."""
        from classes.ranged import THROW_RANGE
        return max(2, THROW_RANGE - item.weight // 3)

    def _hurl(self, item: Item, x: int, y: int) -> bool:
        """One throw without a turn passing; False if ``item`` is not in the pack."""
        x, y = self._confused_aim(x, y)
        if not self.player.remove_item(item):
            return False
        if isinstance(item, Equipment) and isinstance(item.damage, dict) and item.slot == 'weapon':
            damage = dict(item.damage)
        elif item.ammo_damage is not None:
            damage = dict(item.ammo_damage)
        else:
            damage = {'min': 1, 'max': 2}
        weapon = item if isinstance(item, Equipment) and item.slot == 'weapon' else None
        self._launch(item, (x, y), self.throw_reach(item), damage, fired=False, weapon=weapon)
        return True

    def _launch(
        self,
        item: Item,
        aim: tuple[int, int],
        max_range: int,
        damage: dict[str, int],
        *,
        fired: bool,
        weapon: Equipment | None = None,
    ) -> None:
        """Send ``item`` (one piece, already taken from the pack) flying towards ``aim``.

        Archery (``fired``) or Thrown Weapons adds its accuracy to the hit and its damage to the roll.
        """
        from classes.ranged import BREAK_CHANCE_HIT, BREAK_CHANCE_MISS, trace_flight
        from classes.systems.ai_system import COMBAT_NOISE
        from classes.targeting import chebyshev
        origin = (self.player.x, self.player.y)
        flight = trace_flight(self.map, origin, aim, self.enemies, max_range, blocking_tiles(self.in_overworld))
        name = self.item_name(item)
        name = name if name != item.name else name.lower()
        verb = "fire" if fired else "throw"
        self.messages.append(f"You {verb} the {name}.")
        self.emit_noise(origin[0], origin[1], COMBAT_NOISE * (0.6 if fired else 0.4))
        shatters = item.material_type in ('potion', 'toxin')
        hit = False
        target = flight.target
        if target is not None:
            if shatters:
                hit = True
                self.messages.append(f"The {name} shatters on {target.name}!")
                if item.effect is not None:
                    # The effect's own message speaks to the player ("You feel..."), so
                    # describe what visibly happened to the monster instead.
                    health_before, poisoned_before = target.health, target.poisoned
                    item.effect(target)
                    if target.health > health_before:
                        self.messages.append(f"{target.name} looks healthier.")
                    elif target.health < health_before:
                        self.messages.append(f"{target.name} is hurt.")
                    if target.poisoned and not poisoned_before:
                        self.messages.append(f"{target.name} is poisoned!")
                defeated = target.health <= 0
                if defeated:
                    self.messages.append(f"{target.name} is defeated!")
            else:
                hit, defeated = self.combat_system.ranged_attack(
                    self.player, target, damage, chebyshev(origin, flight.landing),
                    self.messages, name, weapon, fired,
                )
                self.messages.extend(skill_system.practice(
                    self.player, skill_system.ARCHERY if fired else skill_system.THROWN,
                    'ranged_hit' if fired else 'thrown_hit', skill_system.creature_difficulty(target), target, hit))
            if defeated and target in self.enemies:
                self._enemy_defeated(self.player, target)
            elif target in self.enemies:
                self.emit_noise(target.x, target.y, COMBAT_NOISE)
        if shatters:
            if target is None:
                self.messages.append(f"The {name} shatters.")
        elif item.is_ammo and random.random() < (BREAK_CHANCE_HIT if hit else BREAK_CHANCE_MISS):
            self.messages.append(f"The {name} breaks.")
        elif not fired and weapon is not None and self._catches():
            self.player.add_item(item)
            self.messages.append(f"The {name} comes back to your hand.")
        else:
            landed = create_ammo(item) if item.is_ammo else copy.copy(item)
            landing = flight.landing
            if self.in_overworld:
                # Over deep water or a peak it comes down on the last ground the player can reach.
                landing = next(((x, y) for x, y in reversed(flight.path)
                                if self.map[y][x] not in WORLD_BLOCKED), origin)
            self.place_on_floor(landed, *landing)

    def _catches(self) -> bool:
        chance = perks.modify(self.player, 'catch', 0, perks.Moment('ranged', skill_system.THROWN))
        return chance > 0 and random.random() < chance

    # ------------------------------------------------------------------
    # Magic
    # ------------------------------------------------------------------
    def start_cast(self) -> None:
        """Open the spell menu (the cast command)."""
        if self._refused('cast'):
            return
        if not self.player.known_spells:
            self.messages.append("You don't know any spells. Read a spellbook to learn one.")
            return
        self.spell_mode = True

    def handle_spell_input(self, key: int) -> None:
        if key == 27:
            self.spell_mode = False
            return
        if not 97 <= key <= 122:
            return
        index = key - 97
        self.spell_mode = False
        spells = self.player.known_spells
        spell = get_spell(spells[index]) if 0 <= index < len(spells) else None
        if spell is None:
            self.messages.append("You don't know that spell.")
            return
        spell = perks.tuned_spell(self.player, spell)
        if self.player.mana < spell.mana_cost:
            self.messages.append(
                f"You need {spell.mana_cost} mana to cast {spell.name}; you have {int(self.player.mana)}."
            )
            return
        if spell.targeting == 'self':
            self.cast_spell(spell, (self.player.x, self.player.y))
            return
        self.start_targeting(
            f"Cast {spell.name} ({spell.mana_cost} mana): Tab for monsters, Enter to cast, Esc to cancel.",
            lambda x, y: self._cast_at(spell, x, y),
        )

    def open_skill_screen(self) -> None:
        self.skills_mode = True
        self.skills_page = 0

    def handle_skills_input(self, key: int) -> None:
        """Skill screen: a letter spends skill points on that skill, ``*`` chooses a perk or mastery, + and - turn
        the page, Esc closes."""
        if self.perk_choice is not None or key == perk_menu.CHOOSE_KEY:
            perk_menu.handle_choice_key(self, key)
            return
        if key == 27:
            self.skills_mode = False
            return
        names = skill_system.skill_names()
        size = self.skills_page_size
        if key in (ord('+'), ord('='), KEY_NPAGE):
            self.skills_page = min(self.skills_page + 1, (len(names) - 1) // size)
            return
        if key in (ord('-'), KEY_PPAGE):
            self.skills_page = max(0, self.skills_page - 1)
            return
        if not 97 <= key < 97 + size:
            return
        index = key - 97 + self.skills_page * size
        if index >= len(names):
            return
        _, message = skill_system.spend_points(self.player, names[index])
        self.messages.append(message)
        self._announce_choices()

    def _cast_at(self, spell: Spell, x: int, y: int) -> None:
        if (x, y) == (self.player.x, self.player.y):
            self.messages.append("You need to aim the spell away from yourself.")
            return
        question = self.ball_blast_warning(spell, (x, y))
        if question is not None:
            self.ask_confirm(question, lambda: self.cast_spell(spell, (x, y)))
            return
        self.cast_spell(spell, (x, y))

    def _cast_challenge(self, spell: Spell) -> tuple[float, Entity | None] | None:
        """What a spell on the player themselves is cast against: (difficulty, creature that teaches).

        Healing answers a wound, so it needs one and counts the depth. Any other spell (a ward,
        a blink) needs a foe in sight that has noticed the player. ``None``: nothing to learn.
        """
        if spell.targeting != 'self':
            return None
        if spell.effect == 'heal':
            hurt = self.player.health < self.player.max_health
            return (skill_system.depth_difficulty(self.dungeon_level), None) if hurt else None
        foes = [e for e in self.enemies
                if e.health > 0 and not skill_system.is_unaware(e) and self.visible[e.y][e.x]]
        if not foes:
            return None
        foe = skill_system.best_teacher(foes)
        return skill_system.creature_difficulty(foe), foe

    def cast_spell(self, spell: Spell, aim: tuple[int, int]) -> None:
        """The player casts ``spell`` at ``aim``; kills are credited, then a turn passes."""
        from classes.systems.ai_system import COMBAT_NOISE
        if self._refused('cast') or spell.targeting != 'self' and self._refused('harm'):
            return
        challenge = self._cast_challenge(spell)
        if spell.targeting != 'self' and self.player.mana >= spell.mana_cost:
            aim = self._confused_aim(*aim)
        result = resolve_cast(
            self.player, spell, aim, self.map, [self.player, *self.enemies], self.messages, player=self.player,
            game=self,
        )
        if result is None:
            return
        victims = [v for v in result.hits if v is not self.player]
        if victims:
            foe = skill_system.best_teacher(victims)
            challenge = (skill_system.creature_difficulty(foe), foe)
        if challenge is not None:
            against, source = challenge
            event = 'spell_cast' if victims else 'spell_heal' if spell.effect == 'heal' else 'spell_ward'
            self.messages.extend(skill_system.practice(
                self.player, skill_system.school_skill(spell.school), event,
                skill_system.spell_difficulty(spell.level, against), source))
        self.emit_noise(self.player.x, self.player.y, COMBAT_NOISE * 0.5)
        if spell.effect == 'teleport':
            self.invalidate_flow_field()
            self.update_fov()
        for victim in result.hits:
            if victim is self.player:
                continue
            if victim in result.killed and victim in self.enemies:
                self._enemy_defeated(self.player, victim)
            elif victim in self.enemies:
                self.emit_noise(victim.x, victim.y, COMBAT_NOISE)
        if self.player in result.killed:
            self.killed_by = f"their own {spell.name}"
            self.handle_player_death()
            return
        self.process_turn()

    def handle_input(self, key: int) -> bool:
        kb = self.input_handler.kb
        if self.player.stats.pending_stat_levels:
            index = key - ord('a')
            if 0 <= index < len(STAT_NAMES):
                stat = STAT_NAMES[index]
                if self.player.choose_level_stat(stat) and stat == 'perception':
                    self.update_fov()
            return False
        if self.confirm_prompt is not None:
            self.handle_confirm_key(key)
            return False
        if self.on_map_screen() and effects.blocker(self.player, 'act') is not None:
            self.process_turn()  # it struck outside a turn (an item's script): no free action
            return False
        if self.targeting_mode or self.message_log_mode or self.shop_mode:
            self.input_handler.handle_input(key)
            return False
        if self.examined_item is not None:
            if key in (KEY_UP, KEY_DOWN, KEY_PPAGE, KEY_NPAGE):
                height, width = self.stdscr.getmaxyx() if self.stdscr is not None else (
                    self.screen_height, self.screen_width)
                page = max(1, height - 1)
                limit = max(0, len(self.renderer.examine_display_lines(width)) - page)
                step = {KEY_UP: -1, KEY_DOWN: 1, KEY_PPAGE: -page, KEY_NPAGE: page}[key]
                self.examine_offset = max(0, min(limit, self.examine_offset + step))
            else:
                self.examined_item = None
        elif self.inventory_mode or self.drop_mode:
            self.input_handler.handle_inventory_input(key)
        elif self.backpack_mode:
            self.handle_backpack_input(key)
        elif self.throw_mode:
            self.handle_throw_input(key)
        elif self.identify_mode:
            self.handle_identify_input(key)
        elif self.spell_mode:
            self.handle_spell_input(key)
        elif self.skills_mode:
            self.handle_skills_input(key)
        elif self.ability_mode:
            perk_menu.handle_ability_key(self, key)
        elif self.feature_menu is not None:
            room_features.handle_feature_menu_key(self, key)
        elif self.town_menu is not None:
            town_life.handle_town_menu_key(self, key)
        elif self.travel_mode:
            self.handle_travel_key(key)
        elif self.character_stats_mode:
            self.input_handler.handle_character_stats_input(key)
        elif key in kb.inventory:
            self.open_inventory()
        elif key in kb.drop:
            self.drop_mode = True
            self.inventory_view.page = 0
        elif key in kb.character_stats:
            self.open_character_stats_screen()
        elif key in kb.quit:
            return self.input_handler.handle_quit()
        else:
            self.input_handler.handle_input(key)
        return False

    def start_targeting(
        self,
        prompt: str,
        on_confirm: Callable[[int, int], None],
        start_at_nearest: bool = True,
    ) -> None:
        """Open the targeting cursor; ``on_confirm(x, y)`` runs when the player presses Enter."""
        origin = (self.player.x, self.player.y)
        targets = visible_targets(self.enemies, self.visible, origin)
        self.targeting = TargetingState(origin[0], origin[1], prompt, on_confirm, targets)
        if start_at_nearest and targets:
            self.targeting.target_index = 0
            self.targeting.x, self.targeting.y = targets[0].x, targets[0].y
        self.targeting_mode = True

    def confirm_targeting(self) -> None:
        state = self.targeting
        self.cancel_targeting()
        if state is not None:
            state.on_confirm(state.x, state.y)

    def cancel_targeting(self) -> None:
        self.targeting_mode = False
        self.targeting = None

    def start_look(self) -> None:
        """The look command: describe whatever tile the player picks."""
        self.start_targeting("Look: move the cursor, Tab for monsters, Enter to describe, Esc to cancel.",
                             self._look_at, start_at_nearest=False)

    def _look_at(self, x: int, y: int) -> None:
        for line in describe_tile(self, x, y):
            self.messages.append(line)

    def open_message_log(self) -> None:
        self.message_log_mode = True
        self.message_log_offset = 0

    def handle_backpack_input(self, key: int) -> None:
        inventory_items = self.player.get_inventory_items()
        max_pages = (len(inventory_items) - 1) // self.pack_page_size

        if key == 27:
            self.backpack_mode = False
        elif key in [ord('+'), ord('='), KEY_NPAGE]:
            self.backpack_page = min(self.backpack_page + 1, max_pages)
        elif key in [ord('-'), KEY_PPAGE]:
            self.backpack_page = max(0, self.backpack_page - 1)
        elif ord('a') <= key < ord('a') + self.pack_page_size:
            self.use_backpack_item(chr(key))

    def draw(self, stdscr: Screen) -> None:
        self.renderer.draw(stdscr)

    def draw_inventory(self, stdscr: Screen) -> None:
        self.renderer.draw_inventory(stdscr)

    def draw_equipment_screen(self, stdscr: Screen) -> None:
        self.renderer.draw_equipment_screen(stdscr)

    def draw_drop_interface(self, stdscr: Screen) -> None:
        self.renderer.draw_inventory(stdscr)

    def generate_level(self) -> None:
        if self.in_town:
            self._load_town_map()
        elif self.in_overworld:
            self._load_overworld()
        else:
            self._generate_random_level()

    def _load_town_map(self) -> None:
        effects.remove(self.player, effects.ROOT)  # it held the player to a spot left behind
        loader = StaticMapLoader()
        self.map, self.rooms, spawns, meta = loader.load(
            self.world.locations[self.town_id].map_path or _TOWN_MAP_PATH)
        self.town_gate = spawns.get('town_gate')
        self.level_theme = ''
        self.dark_rooms = set()
        self.traps = []
        self.locked_doors = set()
        self.height = len(self.map)
        self.width = len(self.map[0]) if self.map else 0

        self.allow_enemy_spawning = bool(meta.get("enemy_spawning", True))

        if "player_start" in spawns:
            self.player.x, self.player.y = spawns["player_start"]

        if "dungeon_entrance" in spawns:
            self.stairs_x, self.stairs_y = spawns["dungeon_entrance"]
        else:
            self.stairs_x = self.stairs_y = None

        self.stairs_up_x = None
        self.stairs_up_y = None
        self._setup_town_shops(spawns)
        town_life.setup_town(self, spawns)

        self.visible = [[False for _ in range(self.width)] for _ in range(self.height)]
        self.explored = [[False for _ in range(self.width)] for _ in range(self.height)]
        self.invalidate_flow_field()
        self.update_fov()
        if self.allow_enemy_spawning:
            self.spawn_enemies(len(self.rooms))

    def is_final_depth(self) -> bool:
        return not (self.in_town or self.in_overworld) and self.dungeon_level >= self.final_depth

    def player_has_quest_artifact(self) -> bool:
        return any(item.name in quest_artifact_names for item in self.player.inventory)

    def _generate_random_level(self, arrive_on_down_stair: bool = False) -> None:
        """Generate a fresh dungeon level and its monsters and items.

        The player starts where the generator puts them (the ``<``), or on the ``>`` with
        ``arrive_on_down_stair``; spawns keep clear of that arrival point either way.
        """
        self.allow_enemy_spawning = True
        self.shops = {}
        final_level = self.is_final_depth()
        site_theme = self.world.locations[self.dungeon_id].theme
        theme = get_theme(site_theme) if site_theme else choose_theme(self.dungeon_level, final_level)
        self.map, self.rooms, self.stairs_up_x, self.stairs_up_y, self.stairs_x, self.stairs_y = \
            self.map_generator.generate_level(self.player, self.dungeon_level, final_level=final_level, theme=theme)
        self.level_theme = self.map_generator.theme.id
        if final_level:
            # No way further down: the down-stair room is the boss arena
            self.stairs_x = self.stairs_y = None
        if arrive_on_down_stair and self.stairs_x is not None and self.stairs_y is not None:
            self.player.x, self.player.y = self.stairs_x, self.stairs_y
        self.height = len(self.map)
        self.width = len(self.map[0]) if self.map else 0
        self.visible = [[False for _ in range(self.width)] for _ in range(self.height)]
        self.explored = [[False for _ in range(self.width)] for _ in range(self.height)]
        self.invalidate_flow_field()
        self._spawn_by_content_types()
        self._spawn_ambient()
        self._maybe_spawn_unique()
        quests.on_new_level(self)
        self.traps = []
        trap_system.scatter_traps(self, self.map_generator.trap_spots)
        self.locked_doors = place_locks(
            self.map, self.rooms, self.map_generator.room_types, self._lock_protected_points(),
            avoid=[(t.x, t.y) for t in self.traps],
        )
        if self.locked_doors:
            self.invalidate_flow_field()
        self._scatter_floor_gold()
        self._choose_dark_rooms()
        training.place_book(self)
        self.update_fov()

    def _choose_dark_rooms(self) -> None:
        """Roll for darkness after placing the level's monsters, items, and traps."""
        chance = self.game_config.dark_rooms.chance_at(self.dungeon_level)
        if not chance or get_theme(self.level_theme).sight_radius:
            self.dark_rooms = set()
        else:
            self.dark_rooms = {room for room in self.rooms if random.random() < chance}

    def _scatter_floor_gold(self) -> None:
        """Leave ``floor_gold`` piles on plain floor of a new level, away from the arrival point,
        the stairs, traps and other items."""
        cfg = self.game_config.floor_gold
        if cfg.piles_max <= 0 or cfg.per_depth_max <= 0:
            return
        taken = {(i.x, i.y) for i in self.items} | {(t.x, t.y) for t in self.traps}
        taken |= {(self.stairs_x, self.stairs_y), (self.stairs_up_x, self.stairs_up_y)}
        spots = [(x, y) for y, row in enumerate(self.map) for x, tile in enumerate(row)
                 if tile == '.' and (x, y) not in taken and not self._in_arrival_zone(x, y)]
        depth = max(1, self.dungeon_level)
        for _ in range(random.randint(cfg.piles_min, cfg.piles_max)):
            if not spots:
                return
            x, y = spots.pop(random.randrange(len(spots)))
            amount = random.randint(cfg.per_depth_min, cfg.per_depth_max) * depth
            self.place_on_floor(make_gold_pile(amount), x, y)
            self.items[-1].seen = False

    def _lock_protected_points(self) -> list[tuple[int, int]]:
        """Points a locked door must never cut off: the player (first), the stairs, the boss arena."""
        points = [(self.player.x, self.player.y)]
        for x, y in ((self.stairs_up_x, self.stairs_up_y), (self.stairs_x, self.stairs_y)):
            if x is not None and y is not None:
                points.append((x, y))
        for idx, rtype in self.map_generator.room_types.items():
            if rtype == RoomType.BOSS_ARENA and idx < len(self.rooms):
                rx, ry, rw, rh = self.rooms[idx]
                points.append((rx + rw // 2, ry + rh // 2))
        return points

    def _load_overworld(self, position: tuple[int, int] | None = None) -> None:
        self.in_town = False
        self.in_overworld = True
        effects.remove(self.player, effects.ROOT)  # it held the player to a spot left behind
        self.dungeon_level = 0
        self.map = [list(row) for row in self.world.tiles]
        self.rooms = list(self.world.rooms)
        self.height = len(self.map)
        self.width = len(self.map[0])
        self.player.x, self.player.y = position if position is not None else self.world.start
        self.enemies, self._overworld_enemies = self._overworld_enemies, []
        self.items, self._overworld_items = self._overworld_items, []
        self.shops = {}
        self.traps = []
        self.locked_doors = set()
        self.dark_rooms = set()
        self.level_theme = ''
        self.features = {}
        self.noise_events = []
        self.allow_enemy_spawning = False
        self.stairs_x = self.stairs_y = self.stairs_up_x = self.stairs_up_y = None
        self.explored = self._overworld_explored or [
            [False] * self.width for _ in range(self.height)
        ]
        self._overworld_explored = None
        self._world_sight = None
        self.invalidate_flow_field()
        self.update_fov()
        self._drop_lost_pursuers()

    def _remember_overworld(self) -> None:
        self._overworld_explored = self.explored
        self._overworld_items = self.items
        self._overworld_enemies = self.enemies

    def known_destinations(self) -> list[Location]:
        if self.in_overworld:
            explored = self.explored
        elif self.in_town and self._overworld_explored is not None:
            explored = self._overworld_explored
        else:
            return []
        return [site for site in self.world.locations.values()
                if explored[site.position[1]][site.position[0]]
                and not (self.in_town and site.id == self.town_id)]

    def town_travel_destinations(self) -> list[tuple[str, tuple[int, int]]]:
        destinations = [(shop.name, point) for point, shop in self.shops.items()]
        for y, row in enumerate(self.map):
            for x, tile in enumerate(row):
                if tile == BOARD_TILE:
                    destinations.append(('Quest board', (x, y)))
                elif tile == BANK_TILE:
                    destinations.append(('Valley Bank', (x, y)))
        destinations += [(npc.name, (npc.x, npc.y)) for npc in self.town.npcs if npc.trainer]
        if self.town_gate is not None:
            destinations.insert(0, ('Town gate', self.town_gate))
        return destinations

    def start_fast_travel(self) -> None:
        if not (self.in_overworld or self.in_town):
            self.messages.append('Fast travel is available in towns and on the overworld.')
        elif any(enemy.health > 0 for enemy in self.enemies):
            self.messages.append('Deal with the encounter before fast traveling.')
        elif not self.in_town and not self.known_destinations():
            self.messages.append('You have found no destinations yet.')
        else:
            self.travel_mode = True
            self.travel_local = self.in_town
            self.travel_page = 0

    def handle_travel_key(self, key: int) -> None:
        if key == 27:
            self.travel_mode = False
            return
        if key == 9 and self.in_town:
            self.travel_local = not self.travel_local
            self.travel_page = 0
            return
        local = self.town_travel_destinations() if self.travel_local else []
        sites = [] if self.travel_local else self.known_destinations()
        count = len(local) + len(sites)
        page_size = self.travel_page_size
        if key in (ord('+'), KEY_NPAGE):
            self.travel_page = min(self.travel_page + 1, max(0, (count - 1) // page_size))
        elif key in (ord('-'), KEY_PPAGE):
            self.travel_page = max(0, self.travel_page - 1)
        elif ord('a') <= key < ord('a') + page_size:
            index = self.travel_page * page_size + key - ord('a')
            if index >= count:
                return
            self.travel_mode = False
            if self.travel_local:
                point = local[index][1]
                if point == self.town_gate == (self.player.x, self.player.y):
                    self.leave_location()
                else:
                    self.walk_to(*point, animate=True, fast_travel=True)
            else:
                self.fast_travel(sites[index])

    def fast_travel(self, site: Location) -> None:
        if site not in self.known_destinations() or any(e.health > 0 for e in self.enemies):
            return
        if self.in_town:
            if self.town_gate is None:
                return
            before = hunger_state(self.player.status_comp.hunger)
            if self.town_gate == (self.player.x, self.player.y):
                self.leave_location()
            else:
                self.walk_to(*self.town_gate, animate=True, fast_travel=True)
            if not self.in_overworld or self.quit or self.player.stats.pending_stat_levels:
                return
            after = hunger_state(self.player.status_comp.hunger)
            if after != before and after.name in DANGEROUS_HUNGER:
                return
            if any(e.health > 0 for e in self.enemies):
                self.messages.append('Deal with the encounter before fast traveling.')
                return
        if (self.player.x, self.player.y) == site.position:
            self._enter_location(site)
        else:
            self.walk_to(*site.position, animate=True, fast_travel=True)

    def _enter_location(self, site: Location) -> None:
        if site.kind == 'town':
            self.return_to_town(site.id)
        else:
            self.enter_dungeon(site.id)

    def _roll_overworld_encounter(self) -> None:
        """Roll for one encounter on a travel step and place it behind nearby cover."""
        if self.enemies or not self.world.encounter_monsters:
            return
        px, py = self.player.x, self.player.y
        chance = self.world.encounter_chances.get(self.map[py][px], 0)
        if not chance or random.random() >= chance:
            return
        distance, _ = self.get_flow_field()
        radius = self.world.sight_radius
        sites = {site.position for site in self.world.locations.values()}
        spots = self.monster_spawn_tiles(
            point for point, steps in distance.items() if 3 <= steps <= radius and point not in sites
        )
        if not spots:
            return
        template = find_template(random.choice(self.world.encounter_monsters))
        if template is None:
            return
        enemy = self._make_enemy_from_template(template, *random.choice(spots))
        enemy.ai_state.state = 'alert'
        self.enemies.append(enemy)
        self.messages.append('You hear something following you.')
        self._hear_arrival(enemy)

    def _drop_lost_pursuers(self) -> list[Entity]:
        """Remove (and return) the overworld monsters out of sight with no path to the player
        within ``OVERWORLD_PURSUIT_STEPS``."""
        if not self.enemies:
            return []
        distance, _ = self.get_flow_field()
        lost = [e for e in self.enemies if e.health > 0 and (e.x, e.y) not in distance and not self.visible[e.y][e.x]]
        if lost:
            self.enemies = [e for e in self.enemies if e not in lost]
        return lost

    def overworld_ground(self) -> set[tuple[int, int]]:
        """Open cells a creature near the player can walk to on the overworld (no sites)."""
        distance, _ = self.get_flow_field()
        return set(distance) - {site.position for site in self.world.locations.values()}

    def _remember_town(self) -> None:
        self.town_cache[self.town_id] = town_life.TownVisit(self.explored, self.items)

    def leave_location(self) -> None:
        if self.in_overworld:
            return
        if self.in_town:
            self._remember_town()
            site = self.world.locations[self.town_id]
            self.messages.append(f"You leave {site.name} through the gate.")
        else:
            self._cache_current_level()
            site = self.world.locations[self.dungeon_id]
            self.messages.append(f"You climb out of {site.name}.")
        self._load_overworld(site.position)

    def enter_dungeon(self, location_id: str | None = None, *, depth: int | None = None) -> None:
        if self.in_town:
            self._remember_town()
        elif self.in_overworld:
            self._remember_overworld()
        else:
            self._cache_current_level()
        self.select_dungeon(location_id or self.world.primary_dungeon)
        self.in_town = False
        self.in_overworld = False
        self.dungeon_level = self.first_depth if depth is None else depth
        site = self.world.locations[self.dungeon_id]
        if depth is None and site.id != self.world.primary_dungeon:
            self.messages.append(f"You enter {site.name} ({self.site_depths(site)}).")
        else:
            self.messages.append("You descend into the depths of the dungeon...")
        self._enter_depth('down')

    def return_to_town(self, location_id: str | None = None) -> None:
        site = self.world.locations[location_id or self.world.town_id]
        if site.kind != 'town':
            raise ValueError(f'{site.name} is not a town')
        if self.in_overworld:
            self._remember_overworld()
        elif self.in_town:
            self._remember_town()
        else:
            self._cache_current_level()
        self.town_id = site.id
        self.messages.append(f"You enter {site.name}.")
        self.in_town = True
        self.in_overworld = False
        self.dungeon_level = 0
        self.enemies = []
        self.items = []
        self.features = {}
        self.noise_events = []
        self.generate_level()
        visit = self.town_cache.pop(self.town_id, None)
        if visit is not None:
            if visit.explored:
                self.explored = visit.explored
            self.items = visit.items
        self._place_town_items()
        self.update_fov()
        if self.town_id == self.world.town_id and self.player_has_quest_artifact():
            self.messages.append("You return the artifact to Millhaven. You are victorious!")
            self.end_run(victory=True)

    def _place_town_items(self) -> None:
        for item in self.items:
            if (item.x is None or item.y is None or not self.is_valid_move(item.x, item.y)
                    or (item.x, item.y) in town_life.trainer_spots(self)):
                item.x, item.y = self.player.x, self.player.y

    def restore_legacy_town(self) -> None:
        """Move a pre-overworld town save onto the redrawn map, keeping its town state."""
        old_shops = {shop.kind_id: shop for shop in self.shops.values()}
        old_offers = self.town.quests.offers
        old_items, self.items = self.items, []
        self._load_town_map()
        for position, shop in list(self.shops.items()):
            if shop.kind_id in old_shops:
                saved = old_shops[shop.kind_id]
                saved.x, saved.y = position
                self.shops[position] = saved
        if old_offers:
            self.town.quests.offers = old_offers
        self.items = old_items
        self._place_town_items()

    def get_monster_template(self) -> MonsterTemplate:
        pool = spawnable_monsters(all_monsters)
        min_cr = max(0.1, (self.dungeon_level - 1) * 0.5)
        max_cr = self.dungeon_level * 0.5 + 0.5
        candidates = [m for m in pool if min_cr <= m.challenge_rating <= max_cr]
        if not candidates:
            candidates = pool
        # The level's theme favours some archetypes; with none of them in range (or no bias)
        # the draw is the plain uniform one.
        theme = get_theme(self.level_theme)
        weights = [theme.archetype_weight(m.archetype) for m in candidates]
        if theme.archetypes and sum(weights) > 0 and any(w != 1.0 for w in weights):
            return random.choices(candidates, weights=weights)[0]
        return random.choice(candidates)

    def _make_unique(self, template: MonsterTemplate, x: int, y: int) -> Entity:
        """Create a unique monster; JSON stat overrides replace the CR formula."""
        enemy = self._make_enemy_from_template(template, x, y)
        overrides = template.stat_overrides
        if 'health' in overrides:
            enemy.max_health = overrides['health']
            enemy.health = overrides['health']
        if 'strength' in overrides:
            enemy.strength = overrides['strength']
        if 'dexterity' in overrides:
            enemy.dexterity = overrides['dexterity']
        if 'constitution' in overrides:
            enemy.constitution = overrides['constitution']
        if 'level' in overrides:
            enemy.level = overrides['level']
        enemy.char = template.char
        enemy.guaranteed_loot = list(template.guaranteed_loot)
        enemy.ai_state.state = "idle"
        return enemy

    def _maybe_spawn_unique(self) -> None:
        """Sometimes place one out-of-depth unique: alive, not the final boss, and a little
        tougher than the level's normal pool (CR above it by at most UNIQUE_MAX_OUT_OF_DEPTH)."""
        if random.random() >= UNIQUE_SPAWN_CHANCE:
            return
        max_cr = self.dungeon_level * 0.5 + 0.5
        on_level = {e.name for e in self.enemies} | self._cached_enemy_names()
        candidates = [
            m for m in all_monsters
            if m.unique and not m.final_boss
            and m.name not in self.slain_uniques and m.name not in on_level
            and max_cr < m.challenge_rating <= max_cr + UNIQUE_MAX_OUT_OF_DEPTH
        ]
        if not candidates:
            return
        template = random.choice(candidates)
        tiles = self.monster_spawn_tiles(
            (x, y)
            for room in self.rooms
            for x, y in self._get_room_floor(room)
            if not self._in_arrival_zone(x, y)
        )
        if not tiles:
            return
        x, y = random.choice(tiles)
        self.enemies.append(self._make_unique(template, x, y))
        self.messages.append("You feel a dreadful presence on this level.")

    def _spawn_boss(self, room: tuple[int, int, int, int]) -> None:
        """Place the final boss in its arena unless the player already carries the artifact."""
        template = find_final_boss(all_monsters)
        if template is None or self.player_has_quest_artifact():
            return
        rx, ry, rw, rh = room
        tiles = self.monster_spawn_tiles(self._get_room_floor(room))
        if not tiles:
            tiles = self.monster_spawn_tiles()
            if not tiles:
                return
        cx, cy = rx + rw // 2, ry + rh // 2
        x, y = min(tiles, key=lambda t: abs(t[0] - cx) + abs(t[1] - cy))
        self.enemies.append(self._make_unique(template, x, y))
        self.messages.append("An oppressive presence fills the air. Something terrible waits here.")

    def _make_enemy(self, x: int, y: int) -> Entity:
        """Create a level-appropriate enemy at (x, y)."""
        return self._make_enemy_from_template(self.get_monster_template(), x, y)

    def _make_enemy_from_template(self, template: MonsterTemplate, x: int, y: int) -> Entity:
        # Combat stats grow more gradually beyond CR 1 to match the player's slower advancement.
        # The deep-level health and damage multiplier still uses the template's CR.
        cr = template.challenge_rating
        combat_cr = min(1.0, cr) + max(0.0, cr - 1.0) * self.game_config.monster_cr_growth
        power = self.game_config.monster_power_factor(cr)
        health = max(3, int((random.randint(25, 45) * combat_cr + 5) * power))
        enemy = Entity(x, y, template.char, template.name, health, 0, 0)
        raw_dmg = max(1, int((random.randint(3, 6) + 4 * combat_cr) * power))
        raw_def = int(random.randint(0, 3) + 2.5 * combat_cr)
        enemy.strength = raw_dmg * 2
        # Fighting skill keeps monster attack scores in reach of a geared player's defense.
        enemy.base_damage = round(self.game_config.monster_skill_per_cr * combat_cr, 1)
        enemy.dexterity = max(1, raw_def * 3)
        enemy.constitution = max(1, raw_def * 2)
        enemy.level = max(1, round(template.challenge_rating * 2))
        enemy.xp_reward = template.xp
        enemy.gold_reward = template.gold
        enemy.loot = template.create_loot(self.dungeon_level)
        enemy.speed = template.speed
        enemy.abilities = copy.deepcopy(template.abilities)
        if enemy.abilities.spells:
            # Casters: Int grows with level and sets spell power and mana.
            enemy.intelligence = 8 + enemy.level
            pool = template.mana if template.mana is not None else max_mana_for(enemy.intelligence, enemy.level)
            enemy.max_mana = enemy.mana = pool
        self._init_ai_state(enemy)
        return enemy

    def _spawn_pack_mates(self, leader: Entity, template: MonsterTemplate) -> None:
        """Put 1-3 more of a pack monster on free floor next to ``leader``."""
        if not leader.has_flag('pack'):
            return
        wanted = random.randint(1, 3)
        spots = [
            (leader.x + dx, leader.y + dy)
            for dx in (-1, 0, 1) for dy in (-1, 0, 1)
            if (dx or dy)
        ]
        random.shuffle(spots)
        tiles = self.monster_spawn_tiles(
            (x, y) for x, y in spots if 0 <= y < self.height and 0 <= x < self.width
            and self.map[y][x] == '.' and not self._in_arrival_zone(x, y)
        )
        for x, y in tiles[:wanted]:
            mate = self._make_enemy_from_template(template, x, y)
            mate.ai_state.state = leader.ai_state.state
            self.enemies.append(mate)

    def _get_room_floor(
        self, room: tuple[int, int, int, int]
    ) -> list[tuple[int, int]]:
        rx, ry, rw, rh = room
        return [
            (rx + dx, ry + dy)
            for dy in range(rh)
            for dx in range(rw)
            if self.map[ry + dy][rx + dx] == '.'
            and not any(e.x == rx + dx and e.y == ry + dy for e in self.enemies)
            and (rx + dx, ry + dy) != (self.player.x, self.player.y)
        ]

    def _in_arrival_zone(self, x: int, y: int) -> bool:
        """True inside the room the player arrived in, or within ARRIVAL_SAFE_RADIUS of the player
        (beyond the theme's open sight radius on an open layout such as caves)."""
        px, py = self.player.x, self.player.y
        safe = max(ARRIVAL_SAFE_RADIUS, get_theme(self.level_theme).sight_radius + 1)
        if max(abs(x - px), abs(y - py)) <= safe:
            return True
        room = self.get_room(px, py)
        return room is not None and self.get_room(x, y) == room

    def _spawn_by_content_types(self) -> None:
        mg = self.map_generator
        tension_warned = False
        arrival_room = self.get_room(self.player.x, self.player.y)
        for idx, rtype in mg.room_types.items():
            room = self.rooms[idx]
            if room == arrival_room and rtype in (RoomType.MONSTER_DEN, RoomType.TENSION, RoomType.VAULT):
                # Never start a level in a monster den: the arrival room stays empty.
                continue
            if rtype == RoomType.MONSTER_DEN:
                self._spawn_den(room)
            elif rtype == RoomType.TREASURE:
                self._spawn_treasure(room)
            elif rtype == RoomType.BOSS_ARENA:
                if self.dungeon_id == self.world.primary_dungeon:
                    self._spawn_boss(room)
                else:
                    self._spawn_treasure(room)
                    occupied = {(item.x, item.y) for item in self.items}
                    tiles = self._get_room_floor(room)
                    tiles.sort(key=lambda tile: tile in occupied)
                    if self._place_artifact_cache(tiles, dungeon=self.dungeon_id):
                        tiles = tiles[1:]
                    if self.dungeon_id not in self.cleared_dungeons and tiles:
                        shard = self.make_seal_shard(self.world.locations[self.dungeon_id])
                        shard.x, shard.y = tiles[0]
                        self.items.append(shard)
                        self._spawn_tension(room)
            elif rtype == RoomType.VAULT:
                self._spawn_vault(room)
            elif rtype == RoomType.SHOP:
                self._spawn_shop(room)
            elif rtype == RoomType.TENSION:
                self._spawn_tension(room)
                if not tension_warned:
                    self.messages.append("You sense a certain tension.")
                    tension_warned = True

    def _spawn_shop(self, room: tuple[int, int, int, int]) -> None:
        """A rare dungeon shop: with ``dungeon_shop.chance`` a keeper of a random kind in the room. What perks
        change here draws from a generator of its own, so the rest of a seeded level stays as it was."""
        if not SHOP_CONFIG.dungeon_kinds:
            return
        p, roll = self.player, random.random()
        if roll >= perks.modify(p, 'dungeon_shop', SHOP_CONFIG.dungeon_chance):
            return
        spot = shopkeeper_spot(room, self.map)
        if spot is None or spot == (self.player.x, self.player.y):
            return
        x, y = spot
        self.map[y][x] = SHOPKEEPER_TILE
        own = random.Random(roll)
        rng = random.RNG if roll < SHOP_CONFIG.dungeon_chance else own
        shop = make_shop(rng.choice(SHOP_CONFIG.dungeon_kinds), x, y, self.dungeon_level,
                         perks.dungeon_markup(p, SHOP_CONFIG.dungeon_markup), rng)
        if perks.modify(p, 'stock', 0) > 0 or perks.modify(p, 'stock_worth', 1) != 1:
            shop.restock(self.dungeon_level, own, p)
        self.shops[spot] = shop
        self.messages.append("You hear the clink of coins somewhere on this level.")

    def _setup_town_shops(self, spawns: dict[str, tuple[int, int]]) -> None:
        """Stock every town shop (``shop:<id>`` spawn tags) afresh for the deepest level reached."""
        depth = max(1, self.max_depth)
        self.shops = {}
        for tag, (x, y) in spawns.items():
            if not tag.startswith(TOWN_SHOP_TAG_PREFIX):
                continue
            kind_id = tag[len(TOWN_SHOP_TAG_PREFIX):]
            if kind_id not in SHOP_CONFIG.kinds:
                continue
            if (x, y) != (self.player.x, self.player.y):
                self.map[y][x] = SHOPKEEPER_TILE
                self.shops[(x, y)] = make_shop(kind_id, x, y, depth, customer=self.player)
        training.stock_books(self)

    def add_town_shops(self) -> None:
        """Shopkeepers for a town map saved before shops existed (stamped in, freshly stocked)."""
        _map, _rooms, spawns, _meta = StaticMapLoader().load(_TOWN_MAP_PATH)
        self._setup_town_shops(spawns)
        self.invalidate_flow_field()

    def add_town_bookshop(self) -> None:
        """Add the Bookseller to a saved town, preserving other shops and their stock."""
        if any(shop.kind_id == BOOKSHOP_ID for shop in self.shops.values()):
            return
        _grid, _rooms, spawns, _meta = StaticMapLoader().load(
            self.world.locations[self.town_id].map_path or _TOWN_MAP_PATH)
        preferred = spawns.get(f'{TOWN_SHOP_TAG_PREFIX}{BOOKSHOP_ID}')
        if preferred is None:
            return
        spot = preferred
        occupied = {(obj.x, obj.y) for obj in [self.player, *self.town.npcs, *self.items]}
        if spot in occupied:
            alternatives = ((x, y) for y, row in enumerate(self.map) for x, tile in enumerate(row)
                            if tile == '.' and (x, y) not in occupied)
            spot = min(alternatives, key=lambda p: chebyshev(p, preferred), default=None)
            if spot is None:
                return
        x, y = spot
        self.map[y][x] = SHOPKEEPER_TILE
        self.shops[spot] = make_shop(BOOKSHOP_ID, x, y, max(1, self.max_depth))
        self.invalidate_flow_field()

    def open_shop(self, shop: Shop) -> None:
        """Walking into a shopkeeper opens their buy (or temple service) screen."""
        self.active_shop = shop
        self.shop_mode = True
        self.shop_selling = False
        self.shop_page = 0
        self.messages.append(f"{shop.kind.keeper} welcomes you to the {shop.name}.")

    def close_shop(self) -> None:
        self.shop_mode = False
        self.active_shop = None

    def _spawn_den(self, room: tuple[int, int, int, int]) -> None:
        template = self.get_monster_template()
        count = random.randint(2, 4)
        # Open layouts (caves) can put a den chamber right next to the arrival point.
        tiles = self.monster_spawn_tiles(t for t in self._get_room_floor(room) if not self._in_arrival_zone(*t))
        random.shuffle(tiles)
        for x, y in tiles[:count]:
            self.enemies.append(self._make_enemy_from_template(template, x, y))

    def _spawn_treasure(self, room: tuple[int, int, int, int]) -> None:
        tiles = self._get_room_floor(room)
        random.shuffle(tiles)
        for x, y in tiles[:random.randint(2, 4)]:
            item = self.create_random_item()
            item.x, item.y = x, y
            self.items.append(item)

    def _spawn_tension(self, room: tuple[int, int, int, int]) -> None:
        tiles = self.monster_spawn_tiles(t for t in self._get_room_floor(room) if not self._in_arrival_zone(*t))
        random.shuffle(tiles)
        count = max(2, min(5, len(tiles) // 5))
        for x, y in tiles[:count]:
            self.enemies.append(self._make_enemy(x, y))

    def _spawn_vault(self, room: tuple[int, int, int, int]) -> None:
        """A vault: a hoard of VAULT_ITEMS items guarded by up to VAULT_MAX_GUARDS of the level's
        monsters, asleep (unless they never sleep)."""
        tiles = self._get_room_floor(room)
        random.shuffle(tiles)
        guards = max(3, min(VAULT_MAX_GUARDS, len(tiles) // 3))
        guard_tiles = self.monster_spawn_tiles(tiles)[:guards]
        for x, y in guard_tiles:
            guard = self._make_enemy(x, y)
            if not guard.has_flag('never_sleeps'):
                guard.ai_state.state = 'asleep'  # the vault lies undisturbed until opened
            self.enemies.append(guard)
        item_tiles = [tile for tile in tiles if tile not in guard_tiles]
        if item_tiles and self._place_artifact_cache(item_tiles):
            item_tiles.pop(0)
        for x, y in item_tiles[:random.randint(*VAULT_ITEMS)]:
            item = self.create_random_item()
            item.x, item.y = x, y
            self.items.append(item)

    def _place_artifact_cache(self, tiles: list[tuple[int, int]], dungeon: str | None = None) -> bool:
        """Place a depth-appropriate artifact on the first tile once per run."""
        eligible = [entry.name for entry in artifact_caches
                    if entry.dungeon == dungeon and entry.min_depth <= self.dungeon_level
                    and entry.name not in self.placed_artifacts]
        if not tiles or not eligible:
            return False
        if dungeon is None and random.random() >= self.game_config.gear_loot.vault_artifact_chance:
            return False
        name = random.choice(eligible)
        item = create_artifact(name)
        if item is None:
            return False
        item.x, item.y = tiles[0]
        self.items.append(item)
        self.placed_artifacts.add(name)
        return True

    def _spawn_ambient(self) -> None:
        """Ambient monster and item spawning outside content rooms."""
        mg = self.map_generator
        content_room_indices = {
            idx for idx, t in mg.room_types.items()
            if t in (
                RoomType.MONSTER_DEN, RoomType.TENSION, RoomType.TREASURE,
                RoomType.SHOP, RoomType.BOSS_ARENA, RoomType.VAULT,
            )
        }
        content_room_tiles = {
            (rx + dx, ry + dy)
            for idx in content_room_indices
            for rx, ry, rw, rh in [self.rooms[idx]]
            for dy in range(rh)
            for dx in range(rw)
        }

        # Count traversable tiles for monster budget
        traversable = [
            (x, y)
            for y in range(self.height)
            for x in range(self.width)
            if self.map[y][x] in ('.', '+', '<', '>', '^', 'A', '~', 'f', 'b', '/')
        ]
        density = get_theme(self.level_theme).density
        monster_budget = int(len(traversable) // 45 * density)
        item_budget = int(len(traversable) // 35 * density)

        # Corridor tiles + empty/special room tiles for monsters
        monster_tiles = self.monster_spawn_tiles(
            (x, y) for (x, y) in traversable
            if self.map[y][x] == '.'
            and (x, y) not in content_room_tiles
            and not self._in_arrival_zone(x, y)
        )
        random.shuffle(monster_tiles)
        for x, y in monster_tiles[:monster_budget]:
            if any((e.x, e.y) == (x, y) for e in self.enemies):
                continue  # a pack mate took this tile
            template = self.get_monster_template()
            enemy = self._make_enemy_from_template(template, x, y)
            self.enemies.append(enemy)
            self._spawn_pack_mates(enemy, template)

        # Room interior tiles (non-content rooms) for items
        room_tiles = [
            (x, y)
            for idx, (rx, ry, rw, rh) in enumerate(self.rooms)
            if idx not in content_room_indices
            for dy in range(rh)
            for dx in range(rw)
            for x, y in [(rx + dx, ry + dy)]
            if self.map[y][x] == '.'
        ]
        random.shuffle(room_tiles)
        for x, y in room_tiles[:item_budget]:
            item = self.create_random_item()
            item.x, item.y = x, y
            self.items.append(item)

        food_tiles = room_tiles[item_budget:]
        if food_tiles and random.random() < STATUS_CONFIG.food_spawn_chance:
            food = self.create_food_item()
            if food is not None:
                food.x, food.y = food_tiles[0]
                self.items.append(food)

    def create_food_item(self) -> Item | None:
        """Return a copy of a random food consumable, or None if no food is defined."""
        foods = [c for c in all_consumables if c.material_type == 'food']
        if not foods:
            return None
        template = random.choice(foods)
        return Item(
            template.name,
            template.effect,
            duration=getattr(template, "duration", None),
            value=getattr(template, "value", None),
            weight=template.weight,
            effect_type=getattr(template, "effect_type", None),
            gold_value=template.gold_value,
            material_type=template.material_type,
        )

    def monster_spawn_tiles(
        self, candidates: Iterable[tuple[int, int]] | None = None
    ) -> list[tuple[int, int]]:
        """Free, walkable candidates behind cover from the player's current position."""
        if candidates is None:
            candidates = ((x, y) for y, row in enumerate(self.map)
                          for x, tile in enumerate(row) if tile == '.')
        px, py = self.player.x, self.player.y
        occupied = {(e.x, e.y) for e in self.enemies} | {(px, py)}
        return [(x, y) for x, y in candidates if (x, y) not in occupied
                and self.is_valid_move(x, y) and not self.has_line_of_sight(px, py, x, y)]

    def summon_monsters(
        self, count: int, shuffle: Callable[[list[tuple[int, int]]], None] = random.shuffle
    ) -> int:
        """Summon up to ``count`` hunting monsters within six steps, behind cover."""
        distance, _ = self.get_flow_field()
        tiles = self.monster_spawn_tiles((x, y) for (x, y), steps in distance.items()
                                         if steps <= 6 and self.map[y][x] == '.')
        shuffle(tiles)
        for x, y in tiles[:count]:
            enemy = self._make_enemy(x, y)
            enemy.ai_state.state = 'alert'
            enemy.skills.teaches = False
            self.enemies.append(enemy)
        return min(count, len(tiles))

    def spawn_enemies(self, num_enemies: int) -> None:
        for _ in range(num_enemies):
            tiles = self.monster_spawn_tiles()
            if not tiles:
                break
            x, y = random.choice(tiles)
            template = self.get_monster_template()
            enemy = self._make_enemy_from_template(template, x, y)
            self.enemies.append(enemy)
            self._spawn_pack_mates(enemy, template)

    def spawn_from_stairs(self) -> None:
        """Bring in an awake wandering monster (and its pack) behind cover, preferably by a stair."""
        spot = self._stair_entry_spot()
        if spot is None:
            tiles = self.monster_spawn_tiles()
            if not tiles:
                return
            spot = random.choice(tiles)
        template = self.get_monster_template()
        enemy = self._make_enemy_from_template(template, *spot)
        enemy.ai_state.state = "idle"
        self.enemies.append(enemy)
        self._spawn_pack_mates(enemy, template)
        self._hear_arrival(enemy)

    def _stair_entry_spot(self) -> tuple[int, int] | None:
        """A free tile on or next to a stair that the player cannot see, or ``None``."""
        stairs = [
            (x, y) for x, y in ((self.stairs_x, self.stairs_y), (self.stairs_up_x, self.stairs_up_y))
            if x is not None and y is not None
        ]
        random.shuffle(stairs)
        for sx, sy in stairs:
            around = [(sx + dx, sy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
            random.shuffle(around)
            tiles = self.monster_spawn_tiles(
                (x, y) for x, y in [(sx, sy), *around]
                if 0 <= y < self.height and 0 <= x < self.width
                and (self.map[y][x] == '.' or (x, y) == (sx, sy))
            )
            if tiles:
                return tiles[0]
        return None

    def drop_carried(self, enemy: Entity) -> None:
        """Everything a dead monster carried (worn armour, its pack) falls where it died."""
        dropped = enemy.carried_items()
        seen = 0 <= enemy.y < len(self.visible) and self.visible[enemy.y][enemy.x]
        for item in dropped:
            self.place_on_floor(item, enemy.x, enemy.y)
            item.seen = seen
            if seen:
                self.messages.append(f"{enemy.name} dropped {with_article(self.item_name(item))}!")

    def get_random_floor(self, max_attempts: int = 1000) -> tuple[int, int] | None:
        """Return coordinates of a random walkable tile or ``None`` if none are available."""
        for _ in range(max_attempts):
            x = random.randint(0, self.width - 1)
            y = random.randint(0, self.height - 1)
            if (
                self.map[y][x] == '.'
                and (x, y) != (self.player.x, self.player.y)
                and not any(e.x == x and e.y == y for e in self.enemies)
            ):
                return x, y
        return None

    def _walkable_terrain(self) -> frozenset[str]:
        if self.in_overworld:
            return WORLD_WALKABLE
        return town_life.WALKABLE_TILES if self.in_town else DUNGEON_WALKABLE_TILES

    def is_valid_move(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height and self.map[y][x] in self._walkable_terrain()

    def invalidate_flow_field(self) -> None:
        self._flow_field = None
        self._doorless_flow_field = None

    def emit_noise(self, x: int, y: int, level: float) -> None:
        self.noise_events.append((x, y, level))

    def _init_ai_state(self, enemy: Entity) -> None:
        from classes.systems.ai_system import SLEEP_SPAWN_CHANCE
        if not enemy.has_flag('never_sleeps') and random.random() < SLEEP_SPAWN_CHANCE:
            enemy.ai_state.state = "asleep"
        else:
            enemy.ai_state.state = "idle"

    def _compute_flow_field(self, doors: bool = True) -> _FlowField:
        """BFS from the player outward: (distance, predecessor) per tile. With ``doors`` false,
        closed doors are walls (the field for monsters that cannot open them). On the overworld
        it reaches ``OVERWORLD_PURSUIT_STEPS`` at most."""
        px, py = self.player.x, self.player.y
        passable = self._walkable_terrain()
        if doors:
            passable = passable | {'+'}
        dist: dict[tuple[int, int], int] = {(px, py): 0}
        prev: dict[tuple[int, int], tuple[int, int] | None] = {(px, py): None}
        queue: deque[tuple[int, int]] = deque([(px, py)])
        directions = [(0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        limit = max(OVERWORLD_PURSUIT_STEPS, self.world.sight_radius) if self.in_overworld else None
        trainers = town_life.trainer_spots(self)
        while queue:
            x, y = queue.popleft()
            if limit is not None and dist[(x, y)] >= limit:
                break  # breadth first: every cell still queued is as far
            for dx, dy in directions:
                nx, ny = x + dx, y + dy
                if (nx, ny) not in dist and 0 <= nx < self.width and 0 <= ny < self.height:
                    if (self.map[ny][nx] in passable and (nx, ny) not in self.locked_doors
                            and (nx, ny) not in trainers):
                        dist[(nx, ny)] = dist[(x, y)] + 1
                        prev[(nx, ny)] = (x, y)
                        queue.append((nx, ny))
        return (dist, prev)

    def get_flow_field(self, doors: bool = True) -> _FlowField:
        if not doors:
            if self._doorless_flow_field is None:
                self._doorless_flow_field = self._compute_flow_field(doors=False)
            return self._doorless_flow_field
        if self._flow_field is None:
            self._flow_field = self._compute_flow_field()
        return self._flow_field

    def get_flow_next_step(self, enemy: Entity) -> tuple[int, int] | None:
        """Return the next tile the enemy should move to in order to approach the player
        (around closed doors for a monster without the ``opens_doors`` flag)."""
        dist, _ = self.get_flow_field(doors=enemy.has_flag('opens_doors'))
        ex, ey = enemy.x, enemy.y
        occupied = {(e.x, e.y) for e in self.enemies if e is not enemy and e.health > 0}
        directions = [(0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        current_dist: float = dist.get((ex, ey), float('inf'))
        best: tuple[int, int] | None = None
        for dx, dy in directions:
            nx, ny = ex + dx, ey + dy
            if (nx, ny) in occupied:
                continue
            nd: float = dist.get((nx, ny), float('inf'))
            if nd < current_dist:
                current_dist = nd
                best = (nx, ny)
        return best

    def process_turn(self) -> StatusTickResult:
        if self.in_overworld:
            for enemy in self._drop_lost_pursuers():
                self.messages.append(f"The {enemy.name} gives up the chase.")
        result = self._pass_turn()
        # Stunned or asleep, the player loses turns until it ends (``classes/effects.py`` makes
        # sure it does: no second one can follow at once).
        while not self.game_over and self.player.health > 0 and effects.blocker(self.player, 'act') is not None:
            result.add(self._pass_turn())
        return result

    def _pass_turn(self) -> StatusTickResult:
        perks.settle(self)
        result = self.turn_system.process(self)  # type: ignore[arg-type]
        perks.settle(self)
        perks.tick(self)
        if not self.game_over:
            self._announce_choices()
        trap_system.passive_detect(self)
        self._note_creatures()
        self._appraise()
        if self.in_town:
            town_life.wander_npcs(self)
        return result

    def _announce_choices(self) -> None:
        """Tell the player of perks and masteries to choose, and of abilities that opened."""
        key = first_key(self.input_handler.kb.skills)
        perks.announce(self.player, self.messages, key)
        masteries.announce(self.player, self.messages, key)

    def foes_near(self) -> int:
        """Monsters next to the player that are not on its side."""
        return sum(e.health > 0 and max(abs(e.x - self.player.x), abs(e.y - self.player.y)) <= 1
                   and not effects.behaves(e, 'serve') for e in self.enemies)

    def tracked_enemies(self) -> list[Entity]:
        """The monsters out of sight that Tracking tells the player of."""
        radius = int(total(skill_system.sensing_sources(self.player)))
        if radius <= 0:
            return []
        origin = (self.player.x, self.player.y)
        # An invisible monster on a tile in view stays hidden: there is nothing there to follow.
        return [e for e in self.enemies if e.health > 0 and chebyshev(origin, (e.x, e.y)) <= radius
                and not self.visible[e.y][e.x]]

    def _note_creatures(self) -> None:
        """The first sight of each creature trains Tracking, more when it was near enough to be tracked."""
        if not self.player.skills.learns:
            return
        radius = skill_system.tracking_radius(self.player)
        origin = (self.player.x, self.player.y)
        for enemy in self.enemies:
            if skill_system.TRACKING not in enemy.skills.lessons and enemy_seen(enemy, self.visible, origin):
                self.messages.extend(skill_system.practice(
                    self.player, skill_system.TRACKING, 'creature_met', skill_system.creature_difficulty(enemy), enemy,
                    chebyshev(origin, (enemy.x, enemy.y)) <= radius))
                enemy.skills.lessons.setdefault(skill_system.TRACKING, 1)

    def _hear_arrival(self, enemy: Entity) -> None:
        """Perception: maybe hear where a monster that arrives out of sight is."""
        chance = perks.modify(self.player, 'hearing', skill_system.ambush_hearing(self.player))
        heard = chance > 0 and random.random() < chance
        if heard:
            perks.emit(self.player, 'heard')
            where = compass(enemy.x - self.player.x, enemy.y - self.player.y)
            self.messages.append(f"You hear {with_article(enemy.name)} to the {where}.")
        self.messages.extend(skill_system.practice(
            self.player, skill_system.PERCEPTION, 'ambush_heard', skill_system.creature_difficulty(enemy), enemy, heard))

    def _live_off_the_land(self) -> None:
        """Survival on a travel step: maybe no hunger, maybe a handful of berries (never more than two carried)."""
        p = self.player
        if skill_system.spares_hunger(p, self.turn_count):
            p.status_comp.hunger_ticks -= 1
        challenge = skill_system.depth_difficulty(TRAVEL_DEPTH)
        self.messages.extend(skill_system.practice(p, skill_system.SURVIVAL, 'travel_step', challenge))
        chance = perks.modify(p, 'forage', skill_system.forage_chance(p))
        wild = self.world.encounter_chances.get(self.map[p.y][p.x], 0) > 0
        if not wild or chance <= 0 or sum(n for i, n in p.inventory.items() if i.name == FORAGE_ITEM) >= 2:
            return
        if random.random() < chance:
            berries = copy.copy(next(i for i in all_consumables if i.name == FORAGE_ITEM))
            p.add_item(berries)
            self.messages.append(f"You find {self.item_name(berries)} on the way.")
            self.messages.extend(skill_system.practice(p, skill_system.SURVIVAL, 'forage', challenge))

    def _refused(self, action: str) -> bool:
        """True, with the reason logged, if a status effect keeps the player from ``action``."""
        effect = effects.blocker(self.player, action)
        if effect is None:
            return False
        self.messages.append(effect.text.get('refuse', f"You can't: you are {effect.label.lower()}."))
        return True

    def _confused_aim(self, x: int, y: int) -> tuple[int, int]:
        """Where a shot, throw or spell at (x, y) really goes: a confused player may aim anywhere."""
        stumble = effects.stumble(self.player)
        if stumble is None:
            return x, y
        self.messages.append("You are too confused to aim.")
        reach = max(abs(x - self.player.x), abs(y - self.player.y))
        px, py = self.player.x, self.player.y
        while reach > 1 and not (0 <= px + stumble[0] * reach < self.width and 0 <= py + stumble[1] * reach < self.height):
            reach -= 1
        return px + stumble[0] * reach, py + stumble[1] * reach

    def search_for_traps(self) -> None:
        """The search command: a better chance to find nearby hidden traps; takes a turn."""
        trap_system.search(self)
        self.process_turn()

    def start_disarm(self) -> None:
        """The disarm command: the one found trap in reach, or ask for a direction."""
        near = trap_system.adjacent_known_traps(self)
        if not near:
            self.messages.append("You know of no trap within reach.")
        elif len(near) == 1:
            self.disarm_trap(near[0])
        else:
            self.disarm_mode = True
            self.messages.append("Disarm in which direction?")

    def disarm_in_direction(self, dx: int, dy: int) -> None:
        trap = known_trap_at(self.traps, self.player.x + dx, self.player.y + dy)
        if trap is None:
            self.messages.append("You know of no trap there.")
            return
        self.disarm_trap(trap)

    def disarm_trap(self, trap: Trap) -> None:
        """Try to disarm ``trap`` (Dex-based; failing may set it off); takes a turn."""
        trap_system.attempt_disarm(self, trap)
        if not self.game_over:
            perks.tinkered(self)

    def check_collisions(self) -> None:
        for item in self.items[:]:
            if item.x == self.player.x and item.y == self.player.y:
                self.player.add_item(item)
                self.items.remove(item)
                self.messages.append(f"You picked up {self.item_name(item)}.")

    def next_level(self) -> None:
        if self.is_final_depth():
            self.messages.append("The dungeon goes no deeper.")
            return
        if self.descent_sealed():
            left = len(self.seals_left())
            self.messages.append(f"A seal bars the stair. Claim the seal shard{'s' if left != 1 else ''} "
                                 f"of {left} more dungeon{'s' if left != 1 else ''} to break it.")
            return
        self.messages.append(f"You descend to dungeon level {self.dungeon_level + 1}.")
        self._travel_to(self.dungeon_level + 1, 'down')

    def open_inventory(self) -> None:
        self.inventory_mode = True
        self.inventory_view.page = 0

    def place_on_floor(self, item: Item, x: int, y: int) -> None:
        """Put ``item`` on the floor at (x, y); ammo joins a stack of the same ammo already there."""
        if item.is_ammo:
            pile = next(
                (i for i in self.items if (i.x, i.y) == (x, y) and i.is_ammo and i.name == item.name),
                None,
            )
            if pile is not None:
                pile.quantity += item.quantity
                return
        item.x, item.y = x, y
        item.seen = True
        self.items.append(item)

    def pickup_item(self) -> None:
        for item in self.items:
            if item.x == self.player.x and item.y == self.player.y:
                self._take_from_floor(item)
                return
        if room_features.use_feature(self):
            return
        self.messages.append("There's nothing here to pick up.")

    def _sense_item(self, item: Item) -> None:
        """Intelligence: maybe sense what a potion or scroll of an unknown kind does."""
        ident = self.identification
        kind = kind_of(item)
        hint = effect_hint(item.effect_type)
        if kind is None or hint is None or isinstance(item, Equipment) or ident.is_kind_known(item):
            return
        if senses_kind(self.player.get_stat('intelligence'), ident.seed or 0, kind[1]):
            self.messages.append(f"You sense that the {self.item_name(item)} holds {hint}.")

    def use_backpack_item(self, item_key: str) -> None:
        inventory_items = self.player.get_inventory_items()
        index = ord(item_key) - ord('a') + self.backpack_page * self.pack_page_size
        if 0 <= index < len(inventory_items):
            item, _ = inventory_items[index]
            if isinstance(item, Equipment):
                self.equip_item(item)
            else:
                self.use_item(item)
        else:
            self.messages.append("Invalid item.")

    def drop_backpack_item(self, item: Item) -> None:
        if item not in self.player.inventory:
            self.messages.append("Invalid item.")
            return
        if item.is_ammo:
            # A stack of ammo drops whole, as a fresh floor item holding the full count.
            count = self.player.inventory.pop(item)
            self.place_on_floor(create_ammo(item, count), self.player.x, self.player.y)
            self.messages.append(f"You dropped {count} {plural(self.item_name(item), count)}.")
        else:
            self.player.remove_item(item)
            self.place_on_floor(copy.copy(item), self.player.x, self.player.y)
            self.messages.append(f"You dropped {self.item_name(item)}.")
        self.drop_mode = False

    def get_key(self) -> int:
        return ord('A')

    def display_messages(self) -> None:
        """Output queued messages to the standard screen and clear them."""
        if self.stdscr:
            for i, message in enumerate(self.messages[-3:]):
                self.stdscr.addstr(self.screen_height - 3 + i, 0, str(message)[:self.screen_width - 1])
            self.stdscr.refresh()
        else:
            for message in self.messages:
                print(message)
        self.messages.clear()

    def use_or_equip_item(self, key: str) -> None:
        inventory_items = self.player.get_inventory_items()
        index = ord(key) - ord('a')
        if 0 <= index < len(inventory_items):
            item, _ = inventory_items[index]
            if isinstance(item, Equipment):
                self.equip_item(item)
            else:
                self.use_item(item)

    def use_stairs(self, direction: str) -> None:
        if self._refused('move'):
            self.process_turn()
            return
        if self.in_overworld:
            if direction == 'down' and (site := self.world.at((self.player.x, self.player.y))) is not None:
                self._enter_location(site)
            else:
                self.messages.append('Walk onto a location to enter it.')
        elif self.in_town:
            if direction == 'down' and self.stairs_x is not None and \
                    self.player.x == self.stairs_x and self.player.y == self.stairs_y:
                self.enter_dungeon()
            elif direction == 'up':
                if self.town_gate == (self.player.x, self.player.y):
                    self.leave_location()
                else:
                    self.messages.append('Walk through the town gate to leave.')
        else:
            if direction == 'down' and self.is_final_depth():
                self.messages.append("This is the deepest level. There are no stairs leading down.")
            elif direction == 'down' and self.player.x == self.stairs_x and self.player.y == self.stairs_y:
                self.next_level()
            elif direction == 'up' and self.player.x == self.stairs_up_x and self.player.y == self.stairs_up_y:
                if self.dungeon_level > self.first_depth:
                    self.previous_level()
                else:
                    self.leave_location()

    def walk_to(self, x: int, y: int, animate: bool = False, *, fast_travel: bool = False) -> bool:
        """Automatically walk the player to the given coordinates using pathfinding.

        Returns True if the walk was interrupted by user input."""
        target_pos = (x, y)
        player_pos = (self.player.x, self.player.y)
        path: list[tuple[int, int]]
        town_travel = self.in_town and fast_travel
        dist, prev = ({}, {}) if self.in_overworld or town_travel else self.get_flow_field()
        if target_pos not in dist:
            raw_path = self.find_path(self.player, target_pos, avoid_other_locations=self.in_overworld,
                                      avoid_town_npcs=town_travel)
            if not raw_path or len(raw_path) < 2:
                self.messages.append("No path to destination.")
                return False
            path = raw_path
        else:
            path = [target_pos]
            current_pos: tuple[int, int] = target_pos
            ok = True
            while current_pos != player_pos:
                next_step = prev.get(current_pos)
                if next_step is None:
                    ok = False
                    break
                path.append(next_step)
                current_pos = next_step
            if ok:
                path.reverse()
            else:
                target = type('Target', (object,), {'x': x, 'y': y})()
                raw_path = self.find_path(self.player, target)
                if not raw_path or len(raw_path) < 2:
                    self.messages.append("No path to destination.")
                    return False
                path = raw_path

        if any(known_trap_at(self.traps, sx, sy) is not None for sx, sy in path[1:]):
            safe = trap_system.safe_path(self, target_pos)
            if safe is None:
                self.messages.append("A trap you know of blocks the way.")
                return False
            path = safe

        interrupted = False
        display = as_display(self.stdscr) if animate and self.stdscr is not None else None
        draw_steps = display is not None and not fast_travel and self.walk_speed > 0
        delay = 0

        steps = path[1:]
        if town_travel:
            # Opening a door consumes a turn before the player can step through it.
            steps = [point for point in steps for _ in range(2 if self.map[point[1]][point[0]] == '+' else 1)]
        for step in steps:
            if display is not None and display.interrupted(
                lambda: self.renderer.draw(display), delay=delay, keep_key=True,
            ):
                interrupted = True
                break

            dx = step[0] - self.player.x
            dy = step[1] - self.player.y
            prev_x, prev_y = self.player.x, self.player.y
            trap_events, depth = self.trap_events, self.dungeon_level
            was_overworld = self.in_overworld
            closed_door = town_travel and self.map[step[1]][step[0]] == '+'
            previous_hunger = hunger_state(self.player.status_comp.hunger) if fast_travel else None
            self.player_move_or_attack(dx, dy)

            if self.quit or self.player.stats.pending_stat_levels:
                interrupted = True
                break

            if fast_travel:
                hunger = hunger_state(self.player.status_comp.hunger)
                if ((was_overworld and self.in_overworld and self.enemies)
                        or (hunger != previous_hunger and hunger.name in DANGEROUS_HUNGER)):
                    self.messages.append('Fast travel interrupted.')
                    interrupted = True
                    break

            if (self.trap_events != trap_events or self.dungeon_level != depth
                    or self.in_overworld != was_overworld
                    or (self.player.x, self.player.y) not in (step, (prev_x, prev_y))):
                interrupted = True
                break

            if self.any_enemy_seen():
                self.messages.append("Monster spotted!")
                interrupted = True
                break

            if draw_steps and display is not None:
                self.renderer.draw(display)
                delay = self.walk_speed

            if (self.player.x, self.player.y) == (prev_x, prev_y):
                if closed_door and self.map[step[1]][step[0]] == '/':
                    continue
                break
            if (self.player.x, self.player.y) == (x, y):
                break

        if display is not None and not draw_steps:
            self.renderer.draw(display)

        return interrupted

    def walk_to_stairs(self, direction: str) -> None:
        if direction == 'up':
            if self.stairs_up_x is not None:
                self.walk_to(self.stairs_up_x, self.stairs_up_y, animate=True)  # type: ignore[arg-type]
            else:
                self.messages.append("There are no stairs leading up here.")
        elif direction == 'down':
            if self.stairs_x is not None:
                self.walk_to(self.stairs_x, self.stairs_y, animate=True)  # type: ignore[arg-type]
            else:
                self.messages.append("There are no stairs leading down here.")

    def find_nearest_unexplored(self, cross_traps: bool = False) -> tuple[int, int] | None:
        """Return coordinates of the nearest tile that will reveal unexplored areas.

        Found traps stop the search unless ``cross_traps`` (the bot then deals with the trap)."""
        start = (self.player.x, self.player.y)
        passable = self._walkable_terrain() | {'+'}
        heap: list[tuple[int, tuple[int, int]]] = [(0, start)]
        visited: set[tuple[int, int]] = set()

        while heap:
            d, (x, y) = heapq.heappop(heap)
            if (x, y) in visited:
                continue
            visited.add((x, y))

            if (x, y) != start:
                if not self.explored[y][x]:
                    return (x, y)

                for dx, dy in [
                    (-1, 0), (1, 0), (0, -1), (0, 1),
                    (-1, -1), (1, -1), (-1, 1), (1, 1)
                ]:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < self.width and 0 <= ny < self.height:
                        if not self.explored[ny][nx]:
                            return (x, y)

            for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1),
                           (-1, -1), (1, -1), (-1, 1), (1, 1)]:
                nx, ny = x + dx, y + dy
                if (0 <= nx < self.width and 0 <= ny < self.height and
                        self.map[ny][nx] in passable and
                        (nx, ny) not in self.locked_doors and
                        (cross_traps or known_trap_at(self.traps, nx, ny) is None) and
                        (nx, ny) not in visited):
                    heapq.heappush(heap, (d + 1, (nx, ny)))
        return None

    def toggle_borg(self) -> None:
        """Ctrl+B: hand the character to the borg, or take it back. The first use in a run
        warns that the run will be marked as played by the borg and needs a second press."""
        if self.borg is not None:
            self.stop_borg("You take back control.")
            return
        if not self.borg_used and not self.borg_confirm:
            self.borg_confirm = True
            self.messages.append(
                "The borg will play this character, and the run record will say so. "
                "Press Ctrl+B again to start it.")
            return
        self.borg_confirm = False
        self.borg_used = True
        self.borg = Borg(self)
        self.messages.append("The borg takes over. Press any key to take back control.")

    def stop_borg(self, reason: str) -> None:
        """Hand control back to the player with ``reason`` as the message."""
        self.borg = None
        self.messages.append(reason)

    def borg_turn(self) -> None:
        """One borg decision (the main loop calls this while the borg plays)."""
        if self.borg is None:
            return
        if self.shop_mode:  # walked into a shopkeeper on the way
            self.close_shop()
        self.town_menu = None  # or the quest board or bank
        self.confirm_prompt = None
        stop = self.borg.play_turn()
        if stop is not None and not self.game_over:
            self.stop_borg(f"The borg stops: {stop}.")

    def auto_explore(self) -> None:
        """Automatically explore the dungeon until a monster is seen."""
        self.auto_explore_mode = True
        attempts_without_progress = 0
        max_attempts = 10

        while self.auto_explore_mode and attempts_without_progress < max_attempts:
            if self.quit:
                break
            if self.any_enemy_seen():
                self.messages.append("Monster spotted!")
                break

            target = self.find_nearest_unexplored()
            if not target:
                self.messages.append("Nothing left to explore.")
                break

            start_x, start_y = self.player.x, self.player.y

            interrupted = self.walk_to(target[0], target[1], animate=True)
            if interrupted:
                break

            if (self.player.x, self.player.y) == (start_x, start_y):
                attempts_without_progress += 1
                self.process_turn()
            else:
                attempts_without_progress = 0

        if attempts_without_progress >= max_attempts:
            self.messages.append("Auto-explore stopped: no progress made.")

        self.auto_explore_mode = False

    def _rested(self, mana_fraction: float) -> bool:
        p = self.player
        return (p.health >= p.max_health and p.mana >= p.max_mana * mana_fraction - 1e-9
                and p.psi >= p.max_psi)

    def _practise_camping(self, undisturbed: bool) -> None:
        """A rest in the wild or a dungeon trains Survival, less each time on the same level."""
        if self.in_town:
            return
        self.messages.extend(skill_system.practice(
            self.player, skill_system.SURVIVAL, 'camp',
            skill_system.depth_difficulty(TRAVEL_DEPTH if self.in_overworld else self.dungeon_level),
            'wild' if self.in_overworld else skill_system.whole_level(self.dungeon_id, self.dungeon_level), undisturbed))

    def rest_until_healed(self, mana_fraction: float = 1.0) -> None:
        """Rest until health and psi are full and mana is at least ``mana_fraction`` of its
        maximum (full by default), or something interrupts."""
        p = self.player
        if self._rested(mana_fraction):
            self.messages.append("You are already fully rested.")
            return

        if self.any_enemy_seen():
            self.messages.append("You cannot rest with enemies nearby.")
            return

        self.messages.append("You begin to rest...")
        self.rest_mode = True
        began = self.turn_count

        display = as_display(self.stdscr) if self.stdscr is not None else None

        try:
            last_health = p.health
            last_mana = p.mana
            last_psi = p.psi
            last_msg_version = self.messages.version
            need_draw = True

            while True:
                p = self.player

                if self._rested(mana_fraction):
                    self.messages.append("You wake feeling fully rested.")
                    if self.turn_count - began >= CAMP_TURNS:
                        self._practise_camping(True)
                        perks.emit(p, 'rested')
                        perks.settle(self)
                    need_draw = True
                    break

                if self.any_enemy_seen():
                    self.messages.append("Your rest is interrupted by a nearby enemy!")
                    self._practise_camping(False)
                    need_draw = True
                    break

                if display is not None and display.interrupted(lambda: self.renderer.draw(display)):
                    self.messages.append("Rest interrupted.")
                    need_draw = True
                    break

                health_before = p.health

                status = self.process_turn()

                if self.quit or p.stats.pending_stat_levels:
                    break

                if p.health < health_before or status.interrupts_rest:
                    self.messages.append("Your rest is interrupted!")
                    need_draw = True
                    break

                if self.turn_count % 10 == 0:
                    if p.psi < p.max_psi:
                        p.psi = min(p.max_psi, p.psi + 1)

                if (p.health != last_health or p.mana != last_mana or
                        p.psi != last_psi or self.messages.version != last_msg_version):
                    need_draw = True
                    last_health = p.health
                    last_mana = p.mana
                    last_psi = p.psi
                    last_msg_version = self.messages.version

                if display is not None and need_draw:
                    self.renderer.draw(display)
                    need_draw = False

            if display is not None and need_draw:
                self.renderer.draw(display)
        finally:
            self.rest_mode = False

    def exit_game(self) -> None:
        try:
            total_value: float = sum(
                item.stat_boost for item in self.player.inventory if isinstance(item, Equipment)
            )
            total_value += sum(
                slot['item'].stat_boost for slot in self.player.equipment.values() if slot['item']
            )
            total_value += self.player.money
        except AttributeError as e:
            self.messages.append(f"Error calculating total value: {str(e)}")
            total_value = 0

        self.messages.append(f"Congratulations! You've escaped the dungeon with treasure worth {total_value} gold!")
        self.messages.append("Press any key to exit.")
        self.wait_for_key()
        sys.exit()

    def wait_for_key(self) -> None:
        if self.stdscr:
            as_display(self.stdscr).read_key()
        else:
            try:
                input()
            except EOFError:
                pass

    def handle_player_death(self) -> None:
        """Handle player death: clamp health and end the run as a loss."""
        self.player.health = max(0, self.player.health)
        self.messages.append("You die... Press Enter to continue.")
        self.end_run(victory=False)

    def end_run(self, victory: bool = False) -> None:
        """Finish the run: score it, write the morgue and score row, delete the active save.

        Sets ``quit`` so the main loop exits and shows the end screen, after which
        control returns to the main menu.  Calling it again is a no-op.
        """
        if self.game_over:
            return
        self.victory = victory
        self.game_over = True
        self.quit = True

        player = self.player
        self.final_score = morgue.compute_score(
            depth=max(self.dungeon_level, self.max_depth),
            character_level=player.level,
            gold=player.money,
            xp=player.xp,
            victory=victory,
        )
        record = morgue.RunRecord(
            name=player.name,
            race=player.race,
            player_class=player.player_class,
            borg_used=self.borg_used,
            background=background.name if (background := backgrounds.of(player)) else '',
            traits=[trait.name for trait in backgrounds.traits_of(player)],
            seed=self.seed,
            character_level=player.level,
            depth=max(self.dungeon_level, self.max_depth),
            turns=self.turn_count,
            gold=player.money,
            xp=player.xp,
            victory=victory,
            killed_by="" if victory else (self.killed_by or "something unknown"),
            score=self.final_score,
            timestamp=datetime.now().isoformat(timespec="microseconds"),
            equipment=[
                f"{slot['name']}: {true_name(slot['item'])}"
                for slot in player.equipment.values() if slot['item'] is not None
            ],
            inventory=[
                f"{true_name(item)} x{count}" if count > 1 else true_name(item)
                for item, count in player.get_inventory_items()
            ],
            messages=[str(m) for m in self.messages[-10:]],
        )
        if not victory:
            self.killed_by = record.killed_by

        try:
            self.morgue_path = str(morgue.write_morgue(record, directory=morgue.MORGUE_DIR))
        except OSError as e:
            self.morgue_path = ""
            self.messages.append(f"Could not write morgue file: {e}")
        try:
            morgue.record_score(record, path=morgue.SCORES_PATH)
        except OSError as e:
            self.messages.append(f"Could not record score: {e}")

        if self.active_save_slot is not None:
            try:
                self.save_manager.delete_save(self.active_save_slot)
            except (OSError, ValueError) as e:
                self.messages.append(f"Could not delete save: {e}")
            self.active_save_slot = None

    def previous_level(self) -> None:
        self.messages.append(f"You ascend to dungeon level {self.dungeon_level - 1}.")
        self._travel_to(self.dungeon_level - 1, 'up')

    def debug_reveal_items(self) -> None:
        """Debug helper: know every item kind and everything the player carries."""
        ident = self.identification
        ident.reveal_all()
        for item in self.player.inventory:
            ident.identify_fully(item)
        for slot in self.player.equipment.values():
            if slot['item'] is not None:
                ident.identify_fully(slot['item'])
        self.messages.append("You know every item.")

    def debug_descend_to_final_depth(self) -> None:
        """Debug helper: jump straight to the final dungeon level."""
        if self.in_town or self.in_overworld:
            self.enter_dungeon()
        if self.is_final_depth():
            self.messages.append("The dungeon goes no deeper.")
            return
        self.messages.append(f"You descend to dungeon level {self.final_depth}.")
        self._travel_to(self.final_depth, 'down')

    # ------------------------------------------------------------------
    # Persistent levels
    # ------------------------------------------------------------------
    def _travel_to(self, depth: int, via: str) -> None:
        """Leave the current dungeon level for ``depth``, going ``via`` 'down' or 'up'."""
        self._cache_current_level()
        self.dungeon_level = depth
        self._enter_depth(via)

    def _enter_depth(self, via: str) -> None:
        """Arrive on ``dungeon_level``: restore it from the cache or generate it.

        Arriving ``via`` 'down' puts the player on the level's ``<``, 'up' on its ``>``.
        """
        effects.remove(self.player, effects.ROOT)  # it held the player to a spot left behind
        self.max_depth = max(self.max_depth, self.dungeon_level)
        self.enemies = []
        self.items = []
        self.traps = []
        self.locked_doors = set()
        self.noise_events = []
        self.features = {}
        if self.options.regenerate_levels:
            self.trap_step_confirm = None
            cached = self.level_cache.pop((self.dungeon_id, self.dungeon_level), None)
            if cached is not None:
                quests.on_level_discarded(self, cached.items)
            self._generate_random_level(arrive_on_down_stair=via == 'up')
        elif not self._restore_cached_level(via):
            self._generate_seeded_level(arrive_on_down_stair=via == 'up')
        message = get_theme(self.level_theme).message
        if message:
            self.messages.append(message)
        perks.emit(self.player, 'arrive')
        perks.settle(self)

    def _generate_seeded_level(self, arrive_on_down_stair: bool = False) -> None:
        """Generate a new dungeon level from the run seed and the depth alone, so a shared seed
        gives the same levels whatever happened before; the run RNG then carries on where it
        was. Without a run seed (``seed`` is None) it just draws from the run RNG."""
        if self.seed is None:
            self._generate_random_level(arrive_on_down_stair=arrive_on_down_stair)
            return
        state = random.getstate()
        dungeon = '' if self.dungeon_id == self.world.primary_dungeon else f'{self.dungeon_id}:'
        random.seed(f"{self.seed}:level:{dungeon}{self.dungeon_level}")
        try:
            self._generate_random_level(arrive_on_down_stair=arrive_on_down_stair)
        finally:
            random.setstate(state)

    def _cache_current_level(self) -> None:
        """Store the current dungeon level or discard it when regeneration is enabled."""
        if self.in_town or self.dungeon_level < 1 or not self.map:
            return
        self.last_dungeon_visit = (self.dungeon_id, self.dungeon_level)
        if self.options.regenerate_levels:
            quests.on_level_discarded(self, self.items)
            return
        self.level_cache[(self.dungeon_id, self.dungeon_level)] = LevelState(
            map=self.map,
            rooms=list(self.rooms),
            explored=self.explored,
            items=self.items,
            enemies=self.enemies,
            stairs_x=self.stairs_x,
            stairs_y=self.stairs_y,
            stairs_up_x=self.stairs_up_x,
            stairs_up_y=self.stairs_up_y,
            left_turn=self.turn_count,
            shops=list(self.shops.values()),
            features=self.features,
            traps=self.traps,
            locked_doors=self.locked_doors,
            theme=self.level_theme,
            dark_rooms=self.dark_rooms,
        )
        self.features = {}

    def _restore_cached_level(self, via: str) -> bool:
        """Load ``dungeon_level`` from the cache, if it is there, and catch it up on elapsed turns."""
        state = self.level_cache.pop((self.dungeon_id, self.dungeon_level), None)
        if state is None:
            return False
        self.allow_enemy_spawning = True
        self.map = state.map
        self.rooms = state.rooms
        self.explored = state.explored
        self.items = state.items
        self.enemies = state.enemies
        self.shops = {(shop.x, shop.y): shop for shop in state.shops}
        self.features = state.features
        self.traps = state.traps
        self.locked_doors = state.locked_doors
        self.level_theme = state.theme
        self.dark_rooms = state.dark_rooms
        self.stairs_x, self.stairs_y = state.stairs_x, state.stairs_y
        self.stairs_up_x, self.stairs_up_y = state.stairs_up_x, state.stairs_up_y
        self.height = len(self.map)
        self.width = len(self.map[0]) if self.map else 0
        self.visible = [[False for _ in range(self.width)] for _ in range(self.height)]
        self._place_on_stairs(via)
        self.invalidate_flow_field()
        elapsed = self.turn_count - state.left_turn
        settle_enemies(self.enemies, elapsed)
        respawn = self.game_config.respawn
        if respawn.chance > 0:
            for _ in range(return_spawn_rolls(elapsed, respawn.interval)):
                if random.random() < respawn.chance:
                    self._spawn_away_from_player()
        self._clear_player_tile()
        self.update_fov()
        return True

    def _clear_player_tile(self) -> None:
        """Move a monster that stands where the player arrived to the nearest free tile."""
        start = (self.player.x, self.player.y)
        for enemy in [e for e in self.enemies if (e.x, e.y) == start]:
            taken = {(e.x, e.y) for e in self.enemies} | {start}
            seen = {start}
            queue: deque[tuple[int, int]] = deque([start])
            while queue:
                x, y = queue.popleft()
                if (x, y) not in taken and self.is_valid_move(x, y):
                    enemy.x, enemy.y = x, y
                    break
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        nxt = (x + dx, y + dy)
                        if nxt not in seen and self.is_valid_move(*nxt):
                            seen.add(nxt)
                            queue.append(nxt)

    def _place_on_stairs(self, via: str) -> None:
        """Put the player on the stair they would arrive by, or the other one if it is missing."""
        up = (self.stairs_up_x, self.stairs_up_y)
        down = (self.stairs_x, self.stairs_y)
        order = [up, down] if via == 'down' else [down, up]
        for x, y in order:
            if x is not None and y is not None:
                self.player.x, self.player.y = x, y
                return
        pos = self.get_random_floor()
        if pos is not None:
            self.player.x, self.player.y = pos

    def _spawn_away_from_player(self) -> None:
        """One level-appropriate monster on a free floor tile outside the arrival zone."""
        tiles = [t for t in self.monster_spawn_tiles() if not self._in_arrival_zone(*t)]
        if tiles:
            x, y = random.choice(tiles)
            self.enemies.append(self._make_enemy(x, y))

    def _cached_enemy_names(self) -> set[str]:
        """Names of the monsters alive on levels the player has left."""
        return {e.name for state in self.level_cache.values() for e in state.enemies}

    def heuristic(self, a: tuple[int, int], b: Any) -> int:
        bx: int
        by: int
        bx, by = (b.x, b.y) if hasattr(b, "x") else b
        return abs(bx - a[0]) + abs(by - a[1])

    def find_path(
        self,
        start: Any,
        goal: Any,
        consider_enemies: bool = False,
        *,
        avoid_other_locations: bool = False,
        avoid_town_npcs: bool = False,
    ) -> list[tuple[int, int]] | None:
        start_pos: tuple[int, int] = (start.x, start.y) if hasattr(start, "x") else start
        goal_pos: tuple[int, int] = (goal.x, goal.y) if hasattr(goal, "x") else goal
        passable = self._walkable_terrain() | {'+'}
        destinations = (SHOPKEEPER_TILE, BOARD_TILE, BANK_TILE) if self.in_town else (SHOPKEEPER_TILE,)
        in_overworld = self.in_overworld
        distance_estimate = chebyshev if in_overworld else self.heuristic

        avoid = town_life.trainer_spots(self) - {goal_pos}
        if consider_enemies:
            avoid |= {
                (e.x, e.y)
                for e in self.enemies
                if (e.x, e.y) != start_pos and (e.x, e.y) != goal_pos and e.health > 0
            }
        if avoid_other_locations:
            avoid.update(site.position for site in self.world.locations.values() if site.position != goal_pos)
        if avoid_town_npcs:
            avoid.update((npc.x, npc.y) for npc in self.town.npcs if (npc.x, npc.y) != goal_pos)

        neighbors = [(0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        close_set: set[tuple[int, int]] = set()
        came_from: dict[tuple[int, int], tuple[int, int]] = {}
        gscore: dict[tuple[int, int], float] = {start_pos: 0}
        # Open country has very many equally short paths. There, ties go to the cell nearest the
        # goal, which heads straight for it instead of searching all of them.
        open_heap: list[tuple[float, int, tuple[int, int]]] = []
        heapq.heappush(open_heap, (distance_estimate(start_pos, goal_pos), 0, start_pos))

        while open_heap:
            current = heapq.heappop(open_heap)[2]
            if current in close_set:
                continue
            if current == goal_pos:
                path: list[tuple[int, int]] = []
                while current in came_from:
                    path.append(current)
                    current = came_from[current]
                path.append(start_pos)
                path.reverse()
                return path

            close_set.add(current)

            for i, j in neighbors:
                neighbor: tuple[int, int] = (current[0] + i, current[1] + j)
                if 0 <= neighbor[0] < self.width and 0 <= neighbor[1] < self.height:
                    tile = self.map[neighbor[1]][neighbor[0]]
                    if (neighbor in self.locked_doors
                            or (in_overworld and tile not in WORLD_WALKABLE)):
                        continue
                    if tile not in passable and not (neighbor == goal_pos and tile in destinations):
                        continue
                    if neighbor in close_set or neighbor in avoid:
                        continue

                    tentative_g_score = gscore[current] + 1

                    if tentative_g_score < gscore.get(neighbor, float('inf')):
                        came_from[neighbor] = current
                        gscore[neighbor] = tentative_g_score
                        estimate = distance_estimate(neighbor, goal_pos)
                        heapq.heappush(open_heap, (tentative_g_score + estimate,
                                                   estimate if in_overworld else 0, neighbor))

        return None

    def distance(self, entity1: Entity, entity2: Entity) -> int:
        return max(abs(entity1.x - entity2.x), abs(entity1.y - entity2.y))

    def line(self, x1: int, y1: int, x2: int, y2: int) -> Iterator[tuple[int, int]]:
        """Yield points on a Bresenham line from (x1, y1) to (x2, y2)."""
        dx = abs(x2 - x1)
        dy = abs(y2 - y1)
        x, y = x1, y1
        sx = 1 if x2 > x1 else -1
        sy = 1 if y2 > y1 else -1

        if dx > dy:
            err = dx / 2.0
            while x != x2:
                yield x, y
                err -= dy
                if err < 0:
                    y += sy
                    err += dx
                x += sx
        else:
            err = dy / 2.0
            while y != y2:
                yield x, y
                err -= dx
                if err < 0:
                    x += sx
                    err += dy
                y += sy
        yield x2, y2

    def in_room(self, x: int, y: int) -> bool:
        """Return True if the coordinates are inside any generated room."""
        for rx, ry, w, h in self.rooms:
            if rx <= x < rx + w and ry <= y < ry + h:
                return True
        return False

    def get_room(self, x: int, y: int) -> tuple[int, int, int, int] | None:
        """Return the room tuple containing (x, y) or None if not in a room."""
        for room in self.rooms:
            rx, ry, w, h = room
            if rx <= x < rx + w and ry <= y < ry + h:
                return room
        return None

    def corridor_distance(self, x1: int, y1: int, x2: int, y2: int) -> float:
        """Return the number of corridor tiles between leaving the starting room and reaching (x2, y2)."""
        distance: float = 0
        left_room = False
        for px, py in self.line(x1, y1, x2, y2):
            if (px, py) == (x1, y1):
                continue
            if self.in_room(px, py):
                if left_room:
                    return float('inf')
            else:
                if not left_room:
                    left_room = True
                distance += 1
            if (px, py) == (x2, y2):
                break
        return distance

    def has_line_of_sight(self, x1: int, y1: int, x2: int, y2: int) -> bool:
        """Return True if there is a clear line of sight between two points."""
        blockers, corners = ((WORLD_SIGHT_BLOCKERS, WORLD_WALL_CORNERS) if self.in_overworld
                             else (SIGHT_BLOCKERS, WALL_CORNERS))
        prev_x, prev_y = x1, y1
        for x, y in self.line(x1, y1, x2, y2):
            if (x, y) == (x1, y1):
                continue
            if x != prev_x and y != prev_y and (x, y) != (x2, y2):
                if self.map[prev_y][x] in corners and self.map[y][prev_x] in corners:
                    return False
            if (x, y) != (x2, y2) and self.map[y][x] in blockers:
                return False
            prev_x, prev_y = x, y
        return True

    @property
    def open_sight(self) -> int:
        """The least the player sees on open ground here (the overworld, caves); 0 where walls close in."""
        if self.in_overworld:
            return self.world.sight_radius
        return 0 if self.in_town else get_theme(self.level_theme).sight_radius

    def update_fov(self, radius: int | None = None) -> None:
        """Update which tiles are visible using line of sight and mark them as explored."""
        px, py = self.player.x, self.player.y
        player_room = self.get_room(px, py)
        perception = self.player.get_stat('perception')
        open_sight = self.open_sight
        corridor_radius = int(total(sight_sources(self.player, open_sight)))
        doorway_reach = int(total(dark_sight_sources(self.player)) - 1 + total(light_sources(self.player)))
        if open_sight:
            # An open layout (caves): plain line of sight to this radius, chambers or not.
            player_room = None
        limited_sight = player_room is None or player_room in self.dark_rooms
        if radius is None:
            radius = corridor_radius if limited_sight else max(self.width, self.height)
        elif limited_sight:
            radius = min(radius, corridor_radius)
        if effects.blocker(self.player, 'see') is not None:
            radius = min(radius, 1)

        # The visible set depends only on these inputs, so the last one is reused when nothing
        # changed (resting, fighting in place): same result, a fraction of the cost.
        # Sight on the overworld never leaves the square of ``radius`` around the player, so only
        # that part of the map counts there.
        rows = self.map
        if self.in_overworld:
            x_lo, x_hi = max(0, px - radius), px + radius + 1
            rows = [row[x_lo:x_hi] for row in self.map[max(0, py - radius):py + radius + 1]]
        key = (px, py, radius, perception, open_sight, doorway_reach, limited_sight, self.in_overworld,
               self.width, self.height, tuple(self.rooms), ''.join(map(''.join, rows)))
        if self._fov_cache is not None and self._fov_cache[0] == key:
            seen = self._fov_cache[1]
        else:
            seen = self._compute_visible(px, py, radius, player_room, doorway_reach)
            self._fov_cache = (key, seen)
        if self.in_overworld and self._world_sight is not None and self._world_sight[0] is self.visible:
            # The same grid as last time: clear what it showed instead of building a new one.
            for x, y in self._world_sight[1]:
                self.visible[y][x] = False
        else:
            self.visible = [[False for _ in range(self.width)] for _ in range(self.height)]
        self._world_sight = (self.visible, seen) if self.in_overworld else None
        for x, y in seen:
            self.visible[y][x] = True
            self.explored[y][x] = True

        for item in self.items:
            if 0 <= item.y < self.height and 0 <= item.x < self.width:  # type: ignore[operator]
                if self.visible[item.y][item.x]:  # type: ignore[index]
                    item.seen = True

    def _compute_visible(self, px: int, py: int, radius: int,
                         player_room: tuple[int, int, int, int] | None,
                         doorway_reach: int) -> tuple[tuple[int, int], ...]:
        """The tiles ``update_fov`` shows from (px, py)."""
        player_in_room = player_room is not None
        seen: list[tuple[int, int]] = []
        x_lo, x_hi = max(0, px - radius), min(self.width, px + radius + 1)
        y_lo, y_hi = max(0, py - radius), min(self.height, py + radius + 1)
        if player_room is not None:
            # From a room only the room and corridor tiles within doorway reach of it can
            # show, so skip the line-of-sight trace for everything farther out.
            rx, ry, rw, rh = player_room
            reach = max(0, doorway_reach)
            x_lo, x_hi = max(x_lo, rx - reach), min(x_hi, rx + rw + reach)
            y_lo, y_hi = max(y_lo, ry - reach), min(y_hi, ry + rh + reach)

        for y in range(y_lo, y_hi):
            for x in range(x_lo, x_hi):
                if max(abs(px - x), abs(py - y)) > radius:
                    continue

                if not self.has_line_of_sight(px, py, x, y):
                    continue

                target_room = self.get_room(x, y)

                if player_in_room:
                    if target_room is None:
                        if self.corridor_distance(px, py, x, y) > doorway_reach:
                            continue
                    elif target_room != player_room:
                        continue

                seen.append((x, y))
        return tuple(seen)

    def open_equipment_screen(self) -> None:
        self.equipment_mode = True
        self.equipment_slot = None

    def equip_item(self, item_key: str | Equipment) -> None:
        eq_item: Equipment
        if isinstance(item_key, str):
            inventory_items = self.player.get_inventory_items()
            index = ord(item_key) - ord('a')
            if not (0 <= index < len(inventory_items)):
                self.messages.append("Invalid item.")
                return
            raw_item, _ = inventory_items[index]
            if not isinstance(raw_item, Equipment):
                self.messages.append(f"{self.item_name(raw_item)} is not equippable.")
                return
            eq_item = raw_item
        else:
            eq_item = item_key

        self._handle_unknown(eq_item)
        message = self.player.equip_item(eq_item)
        self.messages.append(message)

    def unequip_item(self, slot_key: str) -> None:
        message = self.player.unequip_item(slot_key)
        self.messages.append(message)

    def use_item(self, item: Item) -> None:
        if isinstance(item, Equipment) and item in self.player.inventory:
            self.equip_item(item)
        elif item in self.player.inventory and item.name in quest_artifact_names:
            self.messages.append(f"You hold the {item.name} aloft. It must be returned to Millhaven.")
        elif item in self.player.inventory and is_artifact(item):
            self.messages.append(f"You examine the {item.name}.")
        elif item in self.player.inventory:
            carried = sum(self.player.inventory.values())
            name_before = self.item_name(item)
            self._use_consumable(item, name_before)
            if sum(self.player.inventory.values()) < carried and not self.game_over and self.player.health > 0:
                killed = scripting.notify(self, 'item_used', user=self.player, item_name=item.name,
                                          effect=item.effect_type or '')
                self._script_kills(killed, f"the {item.name}")
                self._after_use(item)
        else:
            self.messages.append(f"You don't have {self.item_name(item)}")

    def _after_use(self, item: Item) -> None:
        """What perks make of a consumable just used up."""
        if item.effect_type == 'satiate':
            perks.emit(self.player, 'ate')
        chance = perks.modify(self.player, 'spare_item', 0) if item.material_type in ('potion', 'scroll') else 0
        if chance > 0 and random.random() < chance:
            self.player.add_item(item)
            self.messages.append(f"There is enough left of the {self.item_name(item)} to use it again.")

    def _script_kills(self, killed: list[Entity], cause: str) -> None:
        """Credit monsters a pack script killed to the player, and end the run if it killed them."""
        for victim in killed:
            if victim is not self.player and victim in self.enemies:
                self.messages.append(f"{victim.name} is defeated!")
                self._enemy_defeated(self.player, victim)
        if self.player.health <= 0 and not self.game_over:
            self.killed_by = cause
            self.handle_player_death()

    def _use_consumable(self, item: Item, name_before: str) -> None:
        """Use a carried consumable (spellbooks, Recall, Identify, built-in and scripted effects)."""
        if item.effect_type is None:
            self.messages.append(f"You can't use the {name_before}.")
            return
        if item.effect_type == 'learn_spell':
            self._read_spellbook(item, name_before)
            return
        if item.effect_type == SKILL_BOOK_EFFECT:
            refusal = training.book_refusal(self.player, item)
            if refusal is None:
                self.player.remove_item(item)
                refusal = f"You study the {name_before}. {training.read_book(self.player, item)}"
            self.messages.append(refusal)
            return
        if item.effect_type == 'recall':
            self._read_recall(item)
            return
        if item.effect_type == 'identify':
            self.player.remove_item(item)
            self.messages.append(f"You read the {name_before}.")
            self._learn_kind(item, name_before)
            self.start_identify()
            return
        if item.effect_type in scripting.active().item_effects:
            self.player.remove_item(item)
            self.messages.append(f"You used {name_before}.")
            self._learn_kind(item, name_before)
            ctx = scripting.run_item_effect(self, item.effect_type, self.player, item.name,
                                            item.value, item.duration)
            self._script_kills(ctx.killed, f"the {item.name}")
            return
        if item.effect_type == 'detect_magic':
            effect_result = self.detect_magic(int(item.value or DETECT_MAGIC_RADIUS))
        else:
            effect_result = item.effect(self.player) if item.effect is not None else ""
        self.player.remove_item(item)
        self.messages.append(f"You used {name_before}. {effect_result}".rstrip())
        self._learn_kind(item, name_before)
        if item.effect_type == 'light':
            self.update_fov()

    def _read_recall(self, scroll: Item) -> None:
        """Recall to the closest town or the last dungeon floor the player left."""
        outside_dungeon = self.in_town or self.in_overworld
        previous = self.last_dungeon_visit
        if outside_dungeon and previous is None:
            self.messages.append("You haven't visited a dungeon to recall to yet.")
            return

        self.player.remove_item(scroll)
        self.messages.append(f"You read the {self.item_name(scroll)}.")
        self.inventory_mode = self.backpack_mode = False
        self.trap_step_confirm = None
        if outside_dungeon and previous is not None:
            site_id, depth = previous
            self.messages.append(f"You recall to {self.world.locations[site_id].name}, depth {depth}.")
            self.enter_dungeon(site_id, depth=depth)
        else:
            x, y = self.world.locations[self.dungeon_id].position
            towns = (site for site in self.world.locations.values() if site.kind == 'town')
            nearest = min(towns, key=lambda site: (
                (site.position[0] - x) ** 2 + (site.position[1] - y) ** 2, site.id))
            self.messages.append(f"You recall to {nearest.name}.")
            self.return_to_town(nearest.id)

    def detect_magic(self, radius: int) -> str:
        """Reveal tiles containing magical items, even through walls or unexplored terrain."""
        origin = (self.player.x, self.player.y)
        found = 0
        for item in self.items:
            if item.x is None or item.y is None or chebyshev(origin, (item.x, item.y)) > radius:
                continue
            magic = (is_artifact(item) or item.material_type in ('potion', 'scroll', 'book')
                     or (item.material_type == 'crystal' and item.effect_type is not None)
                     or isinstance(item, Equipment) and (item.enchantment or item.cursed or any(
                         affix.kind == 'enchantment' for affix in item.affixes)))
            if magic:
                item.seen = True
                self.explored[item.y][item.x] = True
                found += 1
        return f"You sense {found} magical item{'s' if found != 1 else ''} nearby." if found else (
            "You sense no magical items nearby."
        )

    def _read_spellbook(self, book: Item, name: str) -> None:
        """Study a spellbook: learn its spell or (on a failed Int roll) lose the book."""
        spell = get_spell(spellbook_spells.get(book.name, ''))
        if spell is None:
            self.messages.append(f"The {name} is written in no language you know.")
            return
        if spell.id in self.player.known_spells:
            self.messages.append(f"You already know {spell.name}.")
            return
        self.player.remove_item(book)
        self.messages.append(f"You study the {name}.")
        _, message = learn_spell(self.player, spell)
        self.messages.append(message)

    def _learn_kind(self, item: Item, name_before: str) -> None:
        """Using ``item`` identifies its kind; say so when that is news."""
        if self.identification.identify(item):
            self.messages.append(f"The {name_before} was {with_article(self.item_name(item))}.")

    def identify_candidates(self) -> list[tuple[Item, int]]:
        """Inventory entries the player does not fully know yet."""
        ident = self.identification
        return [(i, n) for i, n in self.player.get_inventory_items() if not ident.is_fully_known(i)]

    def start_identify(self) -> None:
        """Open the "Identify which item?" menu (after reading a scroll of Identify)."""
        if not self.identify_candidates():
            self.messages.append("You have nothing left to identify.")
            return
        self.inventory_mode = False
        self.backpack_mode = False
        self.identify_mode = True
        self.backpack_page = 0

    def handle_identify_input(self, key: int) -> None:
        items = self.identify_candidates()
        if key == 27:
            self.identify_mode = False
            self.messages.append("The scroll's magic fades unused.")
            return
        if key in (ord('+'), ord('='), KEY_NPAGE):
            self.backpack_page = min(self.backpack_page + 1, max(0, (len(items) - 1) // self.pack_page_size))
            return
        if key in (ord('-'), KEY_PPAGE):
            self.backpack_page = max(0, self.backpack_page - 1)
            return
        if not ord('a') <= key < ord('a') + self.pack_page_size:
            return
        index = key - 97 + self.backpack_page * self.pack_page_size
        if not 0 <= index < len(items):
            return
        item, _ = items[index]
        self.identify_mode = False
        self.messages.append(self.player.identify_item(item))

    def player_move_or_attack(self, dx: int, dy: int) -> None:
        stumble = effects.stumble(self.player)
        if stumble is not None:
            self.stumble(*stumble)
            return
        self._step_or_attack(dx, dy)

    def stumble(self, dx: int, dy: int) -> None:
        """A confused step in a random direction. It walks into anything there, found traps
        included, and always takes a turn."""
        self.messages.append("You stumble.")
        x, y, turn = self.player.x + dx, self.player.y + dy, self.turn_count
        in_way = (not (0 <= x < self.width and 0 <= y < self.height) or (x, y) in self.shops
                  or town_life.npc_at(self, x, y) is not None or not self.is_valid_move(x, y))
        if not in_way:
            self.trap_step_confirm = (x, y)
            self._step_or_attack(dx, dy)
        if self.turn_count == turn and not self.game_over:
            self.process_turn()

    def _step_or_attack(self, dx: int, dy: int) -> None:
        new_x, new_y = self.player.x + dx, self.player.y + dy
        if not (0 <= new_x < self.width and 0 <= new_y < self.height):
            return
        enemy_at_position = next((e for e in self.enemies if e.x == new_x and e.y == new_y), None)

        if enemy_at_position:
            if self._refused('melee'):
                return
            self.emit_noise(self.player.x, self.player.y, perks.strike_noise(self.player, enemy_at_position))
            self.combat(self.player, enemy_at_position)
        elif (npc := town_life.npc_at(self, new_x, new_y)) is not None:
            town_life.bump_npc(self, npc)
        elif (new_x, new_y) in self.shops:
            self.open_shop(self.shops[(new_x, new_y)])
        elif self.in_town and self.map[new_y][new_x] == BOARD_TILE:
            town_life.open_board(self)
        elif self.in_town and self.map[new_y][new_x] == BANK_TILE:
            town_life.open_bank(self)
        elif (new_x, new_y) in self.locked_doors:
            self.try_locked_door(new_x, new_y)
        elif self.map[new_y][new_x] == '+':
            from classes.systems.ai_system import DOOR_NOISE
            self.map[new_y][new_x] = '/'
            self.messages.append("You open the door.")
            self.emit_noise(new_x, new_y, DOOR_NOISE)
            self.invalidate_flow_field()
            self.update_fov()
            self.process_turn()
        elif self.is_valid_move(new_x, new_y):
            from classes.systems.ai_system import FOOTSTEP_NOISE
            if self._refused('move'):
                self.process_turn()
                return
            known = known_trap_at(self.traps, new_x, new_y)
            if known is not None and self.trap_step_confirm != (new_x, new_y):
                self.trap_step_confirm = (new_x, new_y)
                self.messages.append(
                    f"There is {with_article(trap_type(known.kind).name)} there. Move again to step on it, or D to disarm it.")
                return
            self.trap_step_confirm = None
            self.player.x, self.player.y = new_x, new_y
            noise = skill_system.footstep_noise(self.player, FOOTSTEP_NOISE)
            self.emit_noise(new_x, new_y, noise)
            sleepers = self._sleepers_near_player()
            self.invalidate_flow_field()
            trap = trap_at(self.traps, new_x, new_y)
            if trap is not None:
                trap_system.trigger_trap(self, trap)
                if self.game_over:
                    return
            self.auto_pickup()
            room_features.announce_feature(self)
            site = self.world.at((new_x, new_y)) if self.in_overworld else None
            if self.in_overworld and site is None:
                self._roll_overworld_encounter()
                self._live_off_the_land()
            self.process_turn()
            if self.game_over:
                return
            if site is not None:
                self._enter_location(site)
            elif self.in_town and self.town_gate == (new_x, new_y):
                self.leave_location()
            sleepers = [e for e in sleepers if e.health > 0]
            if sleepers:
                # Sneaking past a sleeper trains Stealth, less when it wakes.
                sleeper = skill_system.best_teacher(sleepers)
                self.messages.extend(skill_system.practice(
                    self.player, skill_system.STEALTH, 'sneak_step', skill_system.creature_difficulty(sleeper),
                    sleeper, sleeper.ai_state.state == 'asleep'))

    def _sleepers_near_player(self) -> list[Entity]:
        """Sleeping monsters the player can see within ``sneak_radius`` (Stealth practice)."""
        radius = skill_system.SETTINGS.sneak_radius
        px, py = self.player.x, self.player.y
        return [
            e for e in self.enemies
            if e.ai_state.state == 'asleep' and max(abs(e.x - px), abs(e.y - py)) <= radius
            and 0 <= e.y < len(self.visible) and 0 <= e.x < len(self.visible[e.y]) and self.visible[e.y][e.x]
        ]

    def open_door(self, dx: int, dy: int) -> None:
        tx, ty = self.player.x + dx, self.player.y + dy
        if not (0 <= tx < self.width and 0 <= ty < self.height):
            self.messages.append("There is no door there.")
            return
        if (tx, ty) in self.locked_doors:
            self.try_locked_door(tx, ty)
        elif self.map[ty][tx] == '+':
            from classes.systems.ai_system import DOOR_NOISE
            self.map[ty][tx] = '/'
            self.messages.append("You open the door.")
            self.emit_noise(tx, ty, DOOR_NOISE)
            self.invalidate_flow_field()
            self.update_fov()
            self.process_turn()
        elif self.map[ty][tx] == '/':
            self.messages.append("The door is already open.")
        else:
            self.messages.append("There is no door there.")

    def try_locked_door(self, x: int, y: int) -> None:
        """Work at the locked door at (x, y); takes a turn.

        With Lockpicking (a full rank, 100) the player picks the lock (Dex, rank and depth; a failure
        makes a little noise) unless bashing is likelier to work; otherwise they try to bash the
        door open with Strength (loud, always at least ``bash_min`` per try, so nobody is stuck).
        """
        locks = skill_system.SETTINGS.locks
        p = self.player
        can_pick = skill_system.has_rank(p, skill_system.LOCKPICKING)
        chance = perks.tinkering(p, skill_system.lockpick_chance(p, self.dungeon_level)) if can_pick else 0.0
        if can_pick and chance >= skill_system.bash_chance(p):
            self.messages.append("The door is locked. You try to pick the lock...")
            challenge = (skill_system.depth_difficulty(self.dungeon_level),
                         skill_system.place(self.dungeon_id, self.dungeon_level, x, y))
            opened = random.random() < chance
            self.messages.extend(skill_system.practice(
                p, skill_system.LOCKPICKING, 'lock_attempt', *challenge, opened))
            if opened:
                self.messages.append("The lock clicks open.")
                self.messages.extend(skill_system.practice(p, skill_system.LOCKPICKING, 'lock_opened', *challenge))
                self._unlock_door(x, y)
                perks.emit(p, 'unlock')
            else:
                self.messages.append("You fail to pick the lock.")
                self.emit_noise(x, y, locks.pick_fail_noise)
            perks.tinkered(self)
            return
        else:
            self.messages.append("The door is locked. You throw your weight against it...")
            self.emit_noise(x, y, locks.bash_noise)
            if random.random() < skill_system.bash_chance(p):
                self.messages.append("The door bursts open!")
                self._unlock_door(x, y)
            else:
                self.messages.append("The door holds.")
        self.process_turn()

    def _unlock_door(self, x: int, y: int) -> None:
        self.locked_doors.discard((x, y))
        self.map[y][x] = '/'
        self.invalidate_flow_field()
        self.update_fov()

    def close_door(self, dx: int, dy: int) -> None:
        tx, ty = self.player.x + dx, self.player.y + dy
        if not (0 <= tx < self.width and 0 <= ty < self.height):
            self.messages.append("There is no door there.")
            return
        if self.map[ty][tx] == '/':
            if any(e.x == tx and e.y == ty for e in self.enemies):
                self.messages.append("Something is blocking the door.")
                return
            from classes.systems.ai_system import DOOR_NOISE
            self.map[ty][tx] = '+'
            self.messages.append("You close the door.")
            self.emit_noise(tx, ty, DOOR_NOISE)
            self.invalidate_flow_field()
            self.update_fov()
            self.process_turn()
        elif self.map[ty][tx] == '+':
            self.messages.append("The door is already closed.")
        else:
            self.messages.append("There is no door there.")

    def handle_equipment_input(self, key: int) -> None:
        if key in range(ord('a'), ord('m') + 1):
            slot_key = chr(key)
            slot = self.player.equipment[slot_key]
            equippable_items = [
                item for item in self.player.inventory
                if isinstance(item, Equipment) and item.slot == slot['name']
            ]

            if equippable_items:
                item_to_equip = equippable_items[0]
                result = self.player.equip(item_to_equip, slot_key)
                self.messages.append(result)
            else:
                self.messages.append(f"No items to equip in {slot['name']} slot")
        elif key == ord('q'):
            self.equipment_mode = False

    def gain_xp(self, amount: int) -> None:
        self.player.gain_xp(amount)

    def gain_gold(self, amount: int) -> None:
        self.player.money += amount

    def game_loop(self) -> None:
        while not self.quit:
            key = self.get_key()
            if self.handle_input(key):
                self.quit = True
                break
            if hasattr(self, 'renderer') and self.stdscr is not None:
                self.renderer.draw(self.stdscr)
            self.display_messages()

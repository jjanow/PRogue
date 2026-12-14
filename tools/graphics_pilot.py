"""Play the Chunk 41 sample dungeon from a checkout with pygame-ce installed."""
from __future__ import annotations

import argparse
import curses
from copy import copy
from pathlib import Path
from typing import Sequence, cast

try:
    import pygame
except ModuleNotFoundError as exc:
    if exc.name != "pygame":
        raise
    raise SystemExit("Install pygame-ce to run the pilot: python -m pip install pygame-ce==2.5.8") from exc

from classes import rng
from classes.ecs import STAT_NAMES
from classes.game import Game
from classes.item_loader import all_consumables
from classes.map_view import Appearance, snapshot_map
from classes.monster_loader import find_template
from classes.options import Options
from classes.tileset import load_tileset

TILE_SIZES = (16, 24, 32, 40)
DEFAULT_TILE_SIZE = 40
BUILTIN_TILESET = Path(__file__).resolve().parents[1] / "docs" / "plan" / "tiles-pilot" / "tileset.json"
BACKGROUND = (12, 15, 20)
TEXT = (228, 227, 215)
MUTED = (162, 174, 187)
ACCENT = (113, 207, 198)
COLOURS = {1: TEXT, 2: (239, 112, 104), 3: (134, 208, 132), 4: (247, 202, 108),
           5: (126, 158, 239), 6: ACCENT, 7: (224, 134, 203), 8: (98, 172, 116), 9: (98, 167, 204)}
PADDING = 18
LINE_HEIGHT = 22
MAP_TOP = 52
FOOTER = 120

SPECIAL_KEYS = {
    pygame.K_UP: curses.KEY_UP, pygame.K_DOWN: curses.KEY_DOWN,
    pygame.K_LEFT: curses.KEY_LEFT, pygame.K_RIGHT: curses.KEY_RIGHT,
    pygame.K_HOME: curses.KEY_HOME, pygame.K_END: curses.KEY_END,
    pygame.K_PAGEUP: curses.KEY_PPAGE, pygame.K_PAGEDOWN: curses.KEY_NPAGE,
    pygame.K_RETURN: 10, pygame.K_KP_ENTER: 10, pygame.K_ESCAPE: 27,
    pygame.K_BACKSPACE: 8, pygame.K_DELETE: 127,
}
KEYPAD = dict(zip(
    (pygame.K_KP0, pygame.K_KP1, pygame.K_KP2, pygame.K_KP3, pygame.K_KP4,
     pygame.K_KP5, pygame.K_KP6, pygame.K_KP7, pygame.K_KP8, pygame.K_KP9),
    map(ord, "0123456789"),
))


def translate_key(key: int, modifiers: int, text: str) -> int | None:
    """Convert a pygame key press to the integer used by the existing input handler."""
    if key == pygame.K_TAB:
        return curses.KEY_BTAB if modifiers & pygame.KMOD_SHIFT else 9
    if key in SPECIAL_KEYS:
        return SPECIAL_KEYS[key]
    if key in KEYPAD:
        return KEYPAD[key]
    if modifiers & pygame.KMOD_CTRL and pygame.K_a <= key <= pygame.K_z:
        return key - pygame.K_a + 1
    if len(text) == 1:
        return ord(text)
    return None


class PilotGame(Game):
    """Use real turns and combat in a sample dungeon with no persistent run records."""

    def end_run(self, victory: bool = False) -> None:
        self.game_over = True
        self.victory = victory
        self.borg = None


def sample_dungeon() -> Game:
    """Start with both monsters and the potion visible, and the eastern room remembered."""
    rng.seed(41)
    game = PilotGame.create_minimal(15, 33, None)
    game.seed = 41
    game.options = Options(tutorial_hints=False, more_prompt=False)
    game.allow_enemy_spawning = False
    game.map = [["#"] * game.width for _ in range(game.height)]
    game.rooms = [(2, 3, 13, 9), (18, 2, 12, 9)]
    for x, y, width, height in game.rooms:
        for row in game.map[y:y + height]:
            row[x:x + width] = ["."] * width
    game.map[7][15:18] = ["+", ".", "."]
    game.explored = [[False] * game.width for _ in range(game.height)]
    for name, x, y in (("Giant Rat", 9, 5), ("Skeleton", 12, 8)):
        template = find_template(name)
        if template is None:
            raise ValueError(f"No monster template for {name}")
        game.enemies.append(game._make_enemy_from_template(template, x, y))  # pyright: ignore[reportPrivateUsage]
    potion = copy(next(item for item in all_consumables if item.name == "Minor Health Potion"))
    potion.x, potion.y = 8, 9
    game.items.append(potion)
    game.player.x, game.player.y = 22, 6
    game.update_fov()
    game.player.x, game.player.y = 5, 7
    game.update_fov()
    game.messages.append("Bump into the oak door to open it. Walk over the potion and press , to pick it up.")
    return game


def handle_key(game: Game, key: int) -> None:
    """Send the sample dungeon's supported actions through the normal game input path."""
    kb = game.input_handler.kb
    if game.borg is not None:
        game.stop_borg("You take back control.")
    elif game.targeting_mode or game.confirm_prompt is not None or game.open_mode or game.close_mode:
        game.handle_input(key)
    elif key == 27 or (game.game_over and key == 10):
        game.quit = True
    elif not game.game_over and (game.player.stats.pending_stat_levels or key in (
        set(game.input_handler.direction_keys()) | kb.wait | kb.look | kb.pickup
        | kb.open_door | kb.close_door | kb.borg | kb.quit
    )):
        game.handle_input(key)


class PilotView:
    """Draw each ordered map layer, then the HUD and recent messages."""

    def __init__(self, tileset: Path | None = None) -> None:
        self.font = pygame.font.Font(None, 22)
        self.title = pygame.font.Font(None, 29)
        self.glyph_font = pygame.font.Font(None, 19)
        paths = (tileset, BUILTIN_TILESET) if tileset is not None else (BUILTIN_TILESET,)
        self.packs = tuple(self._load_sprites(path) for path in paths)
        self.sizes = tuple(sorted({size for pack in self.packs for size, _, _ in pack} | set(TILE_SIZES)))

    @staticmethod
    def _load_sprites(manifest: Path) -> dict[tuple[int, str, bool], pygame.Surface]:
        sprites: dict[tuple[int, str, bool], pygame.Surface] = {}
        images: dict[Path, pygame.Surface | None] = {}
        for size, entries in load_tileset(manifest).items():
            for key, entry in entries.items():
                if entry.path not in images:
                    try:
                        images[entry.path] = pygame.image.load(entry.path).convert_alpha()
                    except (OSError, pygame.error):
                        images[entry.path] = None
                image = images[entry.path]
                if image is None:
                    continue
                if entry.cell is None:
                    if image.get_size() != (size, size):
                        continue
                    sprite = image
                else:
                    col, row = entry.cell
                    if (col + 1) * size > image.get_width() or (row + 1) * size > image.get_height():
                        continue
                    sprite = image.subsurface((col * size, row * size, size, size))
                sprites[size, key, False] = sprite
                dimmed = sprite.copy()
                dimmed.fill((104, 111, 127, 255), special_flags=pygame.BLEND_RGBA_MULT)
                sprites[size, key, True] = dimmed
        return sprites

    def _sprite(self, appearance: Appearance, size: int) -> pygame.Surface | None:
        key = appearance.tile_id
        if appearance.monster_name is not None:
            name = "_".join(appearance.monster_name.casefold().split())
            keys = (f"monster.{name}", key)
        elif key.startswith("item."):
            keys = (key, "item")
        else:
            keys = (key,)
        for pack in self.packs:
            for candidate in keys:
                if (sprite := pack.get((size, candidate, appearance.dim))) is not None:
                    return sprite
        return None

    def draw_cell(self, surface: pygame.Surface, rect: pygame.Rect, appearance: Appearance, size: int) -> None:
        key = appearance.tile_id
        pair = appearance.colour_pair
        if pair is None:
            return
        colour = COLOURS.get(pair, TEXT)
        if key == "target.cursor":
            pygame.draw.rect(surface, colour, rect.inflate(-2, -2), 2)
        elif key == "target.path":
            pygame.draw.circle(surface, ACCENT, rect.center, max(1, rect.width // 10))
        else:
            if key in ("dungeon.door.closed", "dungeon.door.open"):
                floor = self._sprite(Appearance("dungeon.floor", ".", dim=appearance.dim), size)
                if floor is not None:
                    surface.blit(floor if size == rect.width else pygame.transform.scale(floor, rect.size), rect)
            sprite = self._sprite(appearance, size)
            if sprite is not None:
                if sprite.get_size() != rect.size:
                    sprite = pygame.transform.scale(sprite, rect.size)
                surface.blit(sprite, rect)
            else:
                if appearance.dim:
                    colour = (colour[0] // 2, colour[1] // 2, colour[2] // 2)
                self.glyph_font.set_bold(appearance.bold)
                glyph = self.glyph_font.render(appearance.glyph, True, colour)
                surface.blit(glyph, glyph.get_rect(center=rect.center))
            if key == "monster":
                if pair != 3:
                    pygame.draw.line(surface, colour, (rect.left, rect.bottom - 1), (rect.right - 1, rect.bottom - 1))
                if appearance.reverse:
                    indicator = self.glyph_font.render("z", True, ACCENT)
                    surface.blit(indicator, (rect.right - indicator.get_width(), rect.top))

    def draw(self, surface: pygame.Surface, game: Game, size: int, scale: int = 1) -> None:
        surface.fill(BACKGROUND)
        width, height = surface.get_size()
        pixels = size * scale
        cols = max(0, (width - 2 * PADDING) // pixels)
        rows = max(0, (height - MAP_TOP - FOOTER) // pixels)
        origin_x = (width - cols * pixels) // 2
        origin_y = MAP_TOP + max(0, height - MAP_TOP - FOOTER - rows * pixels) // 2
        for cell in snapshot_map(game, cols, rows).cells:
            rect = pygame.Rect(origin_x + cell.x * pixels, origin_y + cell.y * pixels, pixels, pixels)
            self.draw_cell(surface, rect, cell.appearance, size)

        surface.blit(self.title.render("PRogue  /  Dungeon pilot", True, TEXT), (PADDING, 15))
        scale_text = self.font.render(f"{size} px tiles  |  {scale}× scale", True, ACCENT)
        if width >= 440:
            surface.blit(scale_text, (width - PADDING - scale_text.get_width(), 18))
        y = height - FOOTER
        pygame.draw.line(surface, (53, 64, 76), (PADDING, y), (width - PADDING, y))
        player = game.player
        status = (f"HP {player.health:g}/{player.max_health:g}   "
                  f"Mana {int(player.mana)}/{int(player.max_mana)}   Turn {game.turn_count}")
        if game.borg is not None:
            status += "   Borg playing"
        if player.stats.pending_stat_levels:
            chosen = player.stats.first_stat_pick
            picks = [f"{chr(ord('a') + index)}) {stat.title()}" for index, stat in enumerate(STAT_NAMES)
                     if stat != chosen]
            lines = ["Choose a stat to raise." if chosen else "Choose two stats to raise.",
                     "   ".join(picks[:4]), "   ".join(picks[4:])]
        elif game.confirm_prompt is not None:
            lines = [f"{game.confirm_prompt.question} (y/n)"]
        else:
            lines = game.renderer.message_lines()
        for index, line in enumerate([status, *lines]):
            colour = TEXT if index <= 1 else MUTED
            surface.blit(self.font.render(line, True, colour), (PADDING, y + 9 + index * LINE_HEIGHT))
        controls = "Arrows / keypad  Move     X  Look     F2  Tile size     F3  Zoom     Esc  Close"
        surface.blit(self.font.render(controls, True, ACCENT), (PADDING, height - LINE_HEIGHT))


def run_window(size: int, tileset: Path | None = None) -> None:
    """Open the resizable sample dungeon and dispatch SDL key events."""
    pygame.display.init()
    pygame.font.init()
    try:
        game = sample_dungeon()
        desktop_width, desktop_height = pygame.display.get_desktop_sizes()[0]
        preferred_width = max(926, game.width * size + 2 * PADDING)
        preferred_height = max(570, game.height * size + MAP_TOP + FOOTER)
        window_size = (min(preferred_width, max(1, desktop_width - 64)),
                       min(preferred_height, max(1, desktop_height - 64)))
        pygame.display.set_mode(window_size, pygame.RESIZABLE)
        pygame.display.set_caption("PRogue — Dungeon pilot")
        view = PilotView(tileset)
        if size not in view.sizes:
            offered = ", ".join(map(str, view.sizes))
            raise ValueError(f"No tiles available at {size} px. Choose from {offered}.")
        scale = 1
        clock = pygame.time.Clock()
        next_borg_turn = 0
        while not game.quit:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    game.quit = True
                    break
                if event.type != pygame.KEYDOWN:
                    continue
                key = cast(int, event.key)
                if key == pygame.K_F2:
                    size = view.sizes[(view.sizes.index(size) + 1) % len(view.sizes)]
                elif key == pygame.K_F3:
                    scale = 3 - scale
                elif (code := translate_key(key, cast(int, event.mod), cast(str, event.unicode))) is not None:
                    handle_key(game, code)
                    if game.quit:
                        break
            now = pygame.time.get_ticks()
            if game.borg is not None and not game.game_over and not game.quit and now >= next_borg_turn:
                game.borg_turn()
                next_borg_turn = now + 160
            screen = pygame.display.get_surface()
            if screen is not None:
                view.draw(screen, game, size, scale)
                pygame.display.flip()
            clock.tick(30)
    finally:
        pygame.quit()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tile-size", type=int, default=DEFAULT_TILE_SIZE, help="native tile size in pixels")
    parser.add_argument("--tileset", type=Path, help="JSON manifest for replacement tiles")
    args = parser.parse_args(argv)
    size = cast(int, args.tile_size)
    if size < 1:
        parser.error("--tile-size must be positive")
    try:
        run_window(size, cast("Path | None", args.tileset))
    except (OSError, ValueError, pygame.error) as exc:
        parser.exit(1, f"Could not run the graphical pilot: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

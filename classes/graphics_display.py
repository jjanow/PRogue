"""Optional pygame-ce display and tile drawing for PRogue."""
from __future__ import annotations

import curses
import os
from collections import deque
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, cast

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from classes.display import CLOSE_WINDOW, NO_KEY, TEXT_INPUT_BASE, Display
from classes.map_view import Appearance, snapshot_map
from classes.tileset import fallback_keys, load_tileset, load_underlays

if TYPE_CHECKING:
    from classes.game import Game

TILE_SIZES = (24, 40)
DEFAULT_TILE_SIZE = 40
BUILTIN_TILESET = Path(__file__).resolve().parents[1] / "tiles" / "default" / "tileset.json"
BACKGROUND = (12, 15, 20)
TEXT = (228, 227, 215)
MUTED = (162, 174, 187)
ACCENT = (113, 207, 198)
COLOURS = {1: TEXT, 2: (239, 112, 104), 3: (134, 208, 132), 4: (247, 202, 108),
           5: (126, 158, 239), 6: ACCENT, 7: (224, 134, 203), 8: (98, 172, 116), 9: (98, 167, 204)}
PADDING = 18
# Held keys repeat after REPEAT_DELAY ms, then every REPEAT_INTERVAL ms.
REPEAT_DELAY = 250
REPEAT_INTERVAL = 70
PAIR_SHIFT = 32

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


class TileView:
    """Load the tileset once and draw map cells, falling back from specific art to glyphs."""

    def __init__(self, tileset: Path | None = None) -> None:
        self.glyph_font = pygame.font.Font(None, 19)
        paths = (tileset, BUILTIN_TILESET) if tileset is not None else (BUILTIN_TILESET,)
        self.packs = tuple(self._load_sprites(path) for path in paths)
        # A replacement pack's underlays win over the built-in ones key by key.
        self.underlays: dict[str, str] = {}
        for path in reversed(paths):
            self.underlays.update(load_underlays(path))
        self.sizes = tuple(sorted({size for pack in self.packs for size, _, _ in pack} | set(TILE_SIZES)))
        self.translucent: set[int] = set()
        for pack in self.packs:
            for sprite in pack.values():
                if pygame.mask.from_surface(sprite, 254).count() < sprite.get_width() * sprite.get_height():
                    self.translucent.add(id(sprite))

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

    def _find(self, keys: tuple[str, ...], size: int, dim: bool) -> pygame.Surface | None:
        return self._find_in(keys, size, dim, len(self.packs))[0]

    def _find_in(self, keys: tuple[str, ...], size: int, dim: bool, packs: int) -> tuple[pygame.Surface | None, int]:
        """The sprite for the first key any of the first ``packs`` packs has, and how many packs that took."""
        for number, pack in enumerate(self.packs[:packs], 1):
            for candidate in keys:
                if (sprite := pack.get((size, candidate, dim))) is not None:
                    return sprite, number
        return None, 0

    def _stack(self, tile_ids: tuple[str, ...], size: int, dim: bool, packs: int = 0) -> list[pygame.Surface]:
        """The sprites of ``tile_ids``, bottom first. A shore needs art of its own, from the pack that
        drew the water beneath (the last sprite, or one of the first ``packs`` packs) or one before it, so
        the bundled shores are never laid on another tileset's water."""
        sprites: list[pygame.Surface] = []
        for tile_id in tile_ids:
            shore = tile_id.startswith("world.shore.")
            keys, limit = ((tile_id,), packs) if shore else (fallback_keys(tile_id), len(self.packs))
            sprite, number = self._find_in(keys, size, dim, limit)
            if sprite is not None:
                sprites.append(sprite)
            if not shore:
                packs = number
        return sprites

    def _layers(self, appearance: Appearance, size: int) -> list[pygame.Surface]:
        """Everything a cell shows, bottom first; empty when its tile has no art.

        A see-through terrain sprite lies on the cell's own ground, and on the manifest's underlay
        when that ground has no art or can be seen through itself."""
        key, dim = appearance.tile_id, appearance.dim
        keys = fallback_keys(key, appearance.monster_name, appearance.monster_family)
        sprite, packs = self._find_in(keys, size, dim, len(self.packs))
        if sprite is None:
            return []
        below: list[pygame.Surface] = []
        if (id(sprite) in self.translucent and key.split(".")[0] in ("dungeon", "town", "world")
                and key != "world.monster"):
            below = self._stack(appearance.ground, size, dim)
            if all(id(layer) in self.translucent for layer in below):
                below = [*self._underlay(key, size, dim), *below]
        return [*below, sprite, *self._stack(appearance.overlays, size, dim, packs)]

    def _underlay(self, tile_id: str, size: int, dim: bool, depth: int = 0) -> list[pygame.Surface]:
        """The tiles drawn beneath a transparent terrain sprite, bottom first."""
        key = next((self.underlays[k] for k in fallback_keys(tile_id) if k in self.underlays), None)
        if key is None or key == tile_id or depth > 2:
            return []
        sprite = self._find(fallback_keys(key), size, dim)
        if sprite is None:
            return []
        below = self._underlay(key, size, dim, depth + 1) if id(sprite) in self.translucent else []
        return [*below, sprite]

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
            layers = self._layers(appearance, size)
            if layers:
                for layer in layers:
                    if layer.get_size() != rect.size:
                        layer = pygame.transform.scale(layer, rect.size)
                    surface.blit(layer, rect)
            else:
                if appearance.dim:
                    colour = (colour[0] // 2, colour[1] // 2, colour[2] // 2)
                self.glyph_font.set_bold(appearance.bold)
                glyph = self.glyph_font.render(appearance.glyph, True, colour)
                surface.blit(glyph, glyph.get_rect(center=rect.center))
            if key in ("monster", "world.monster"):
                if pair != 3:
                    pygame.draw.line(surface, colour, (rect.left, rect.bottom - 1), (rect.right - 1, rect.bottom - 1))
                if appearance.reverse:
                    indicator = self.glyph_font.render("z", True, ACCENT)
                    surface.blit(indicator, (rect.right - indicator.get_width(), rect.top))


class GraphicalDisplay(Display):
    """Draw text on a fixed grid and fit whole map tiles above the shared HUD."""

    label = "Window"
    min_rows = 19
    min_cols = 50

    def __init__(self, size: int, tileset: Path | None) -> None:
        pygame.display.init()
        if pygame.display.get_driver() in ("dummy", "offscreen") and not os.environ.get("SDL_VIDEODRIVER"):
            raise pygame.error("No desktop display is available")
        pygame.font.init()
        desktop_width, desktop_height = pygame.display.get_desktop_sizes()[0]
        window_size = (min(1230, max(1, desktop_width - 64)), min(900, max(1, desktop_height - 80)))
        self.surface = pygame.display.set_mode(window_size, pygame.RESIZABLE)
        pygame.display.set_caption("PRogue")
        # Text input stays on: without it SDL leaves KEYDOWN's unicode unshifted
        # (Shift+/ reads as "/", Shift+2 as "2"), so "?" and "@" never arrive.
        pygame.key.start_text_input()
        pygame.key.set_repeat(REPEAT_DELAY, REPEAT_INTERVAL)
        self.held: set[int] = set()
        self.repeat_blocked = False
        self.font = pygame.font.SysFont("consolas,dejavusansmono,menlo,monospace", 17)
        self.char_width = self.font.size("M")[0]
        self.line_height = self.font.get_linesize() + 2
        self.tiles = TileView(tileset)
        if size not in self.tiles.sizes:
            offered = ", ".join(map(str, self.tiles.sizes))
            raise ValueError(f"No tiles at {size} px. Choose from {offered}.")
        self.tile_size = size
        self.zoom = 1
        self.pending: deque[int] = deque()

    def getmaxyx(self) -> tuple[int, int]:
        width, height = self.surface.get_size()
        return (max(0, (height - 2 * PADDING) // self.line_height),
                max(0, (width - 2 * PADDING) // self.char_width))

    def clear(self) -> None:
        self.surface.fill(BACKGROUND)

    def addstr(self, row: int, col: int, text: str, style: int = 0) -> None:
        rows, cols = self.getmaxyx()
        if not (0 <= row < rows and 0 <= col < cols):
            return
        text = text[:cols - col]
        colour = COLOURS.get(style >> PAIR_SHIFT, TEXT)
        if style & curses.A_DIM:
            red, green, blue = colour
            colour = (red // 2, green // 2, blue // 2)
        background = None
        if style & curses.A_REVERSE:
            colour, background = BACKGROUND, colour
        self.font.set_bold(bool(style & curses.A_BOLD))
        label = self.font.render(text, True, colour, background)
        self.surface.blit(label, (PADDING + col * self.char_width, PADDING + row * self.line_height))

    def refresh(self) -> None:
        pygame.display.flip()

    def colour_pair(self, pair: int) -> int:
        # Keep the palette index above the curses attribute bits.
        return pair << PAIR_SHIFT

    def draw_map(self, game: Game) -> None:
        text_rows, _ = self.getmaxyx()
        width = self.surface.get_width()
        map_height = max(0, (text_rows - 6) * self.line_height)
        pixels = self.tile_size * self.zoom
        cols = max(0, (width - 2 * PADDING) // pixels)
        rows = map_height // pixels
        origin_x = (width - cols * pixels) // 2
        origin_y = PADDING + (map_height - rows * pixels) // 2
        for cell in snapshot_map(game, cols, rows).cells:
            rect = pygame.Rect(origin_x + cell.x * pixels, origin_y + cell.y * pixels, pixels, pixels)
            self.tiles.draw_cell(self.surface, rect, cell.appearance, self.tile_size)

    def read_key(self, timeout: int = -1, *, text: bool = False) -> int:
        if self.pending:
            return self.pending.popleft()
        deadline = monotonic() + timeout / 1000
        while True:
            if timeout < 0:
                event = pygame.event.wait()
            else:
                remaining = round((deadline - monotonic()) * 1000)
                event = pygame.event.wait(remaining) if remaining > 0 else pygame.event.poll()
            if event.type == pygame.NOEVENT:
                return NO_KEY
            if event.type == pygame.QUIT:
                return CLOSE_WINDOW
            if event.type in (pygame.WINDOWRESIZED, pygame.WINDOWEXPOSED, pygame.VIDEORESIZE):
                return curses.KEY_RESIZE
            if text and event.type == pygame.TEXTINPUT:
                self.pending.extend(TEXT_INPUT_BASE + ord(char) for char in cast(str, event.text) if char.isprintable())
                if self.pending:
                    return self.pending.popleft()
            if event.type == pygame.KEYUP:
                self.held.discard(cast(int, event.key))
                continue
            if event.type != pygame.KEYDOWN:
                continue
            key = cast(int, event.key)
            repeat = key in self.held
            self.held.add(key)
            if not repeat:
                self.repeat_blocked = False
            elif self.repeat_blocked or not pygame.key.get_pressed()[key]:
                continue  # stopped by disturb(), or the key was let go while the game was busy
            if key == pygame.K_F2 and not repeat:
                sizes = self.tiles.sizes
                self.tile_size = sizes[(sizes.index(self.tile_size) + 1) % len(sizes)]
                return curses.KEY_RESIZE
            if key == pygame.K_F3 and not repeat:
                self.zoom = 3 - self.zoom
                return curses.KEY_RESIZE
            code = translate_key(key, cast(int, event.mod), cast(str, event.unicode))
            if repeat and code not in self.repeat_keys:
                continue
            if code is not None and (not text or code in (8, 10, 27, 127)):
                return code

    def put_back(self, key: int) -> None:
        self.pending.appendleft(key)

    def disturb(self) -> None:
        # A held key stops repeating until it is pressed again.
        self.repeat_blocked = True

    def resize(self) -> None:
        surface = pygame.display.get_surface()
        if surface is not None:
            self.surface = surface
        self.clear()


def close_graphics() -> None:
    pygame.quit()

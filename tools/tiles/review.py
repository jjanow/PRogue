"""Render review frames of the shipped tileset in a valley, a town and a dungeon (checkout-only tool).

    python -m tools.tiles.review OUT.png [--tile-size 40] [--tileset MANIFEST] [--seed N]

Each frame is a real game map drawn by the graphical window: the valley around the start, Millhaven, and a
dungeon level with remembered rooms and the look cursor on the nearest visible monster (or a nearby floor tile).
Needs pygame-ce; runs without a desktop (SDL's dummy video driver).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Sequence

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from classes.game import Game
from classes.graphics_display import BACKGROUND, BUILTIN_TILESET, GraphicalDisplay
from classes.map_view import Appearance
from classes.options import Options
from classes.targeting import visible_targets
from classes.tileset import load_tileset

FRAME = (1230, 760)


def _frame(display: GraphicalDisplay, game: Game) -> pygame.Surface:
    display.clear()
    display.draw_map(game)
    return display.surface.copy()


def _target(game: Game) -> None:
    game.start_look()
    state = game.targeting
    if state is None:
        return
    targets = visible_targets(game.enemies, game.visible, (game.player.x, game.player.y))
    if targets:
        state.x, state.y = targets[0].x, targets[0].y
    else:
        state.x, state.y = game.player.x + 3, game.player.y + 1


def frames(seed: int, size: int, tileset: Path | None) -> list[tuple[str, pygame.Surface]]:
    pygame.display.init()
    pygame.display.set_mode(FRAME)
    display = GraphicalDisplay(size, tileset)
    game = Game(24, 80, display, seed=seed)
    game.options = Options(tutorial_hints=False, more_prompt=False)
    for row in game.explored:
        row[:] = [True] * len(row)
    shots = [("Valley", _frame(display, game))]
    game.return_to_town()
    game.update_fov()
    for row in game.explored:
        row[:] = [True] * len(row)
    shots.append(("Town", _frame(display, game)))
    game.enter_dungeon(depth=3)
    px, grid = game.player.x, game.map
    for y, row in enumerate(game.explored):
        for x in range(max(0, px - 24), min(len(row), px + 25)):
            row[x] = any(grid[ny][nx] != '#' for ny in range(max(0, y - 1), min(len(grid), y + 2))
                         for nx in range(max(0, x - 1), min(len(row), x + 2)))
    game.update_fov()
    _target(game)
    shots.append(("Dungeon", _frame(display, game)))
    shots.append(("Every tile, lit and remembered", _every_tile(display, size)))
    return shots


def _every_tile(display: GraphicalDisplay, size: int) -> pygame.Surface:
    """Each tile ID of the release manifest, lit then dimmed, on the floor of its context."""
    surface = pygame.Surface(FRAME)
    surface.fill(BACKGROUND)
    keys = sorted(load_tileset(BUILTIN_TILESET)[size])
    step = size * 2 + 8
    per_row = (FRAME[0] - 16) // step
    for index, key in enumerate(keys):
        x, y = 8 + (index % per_row) * step, 30 + (index // per_row) * (size + 6)
        context = key.split(".")[0]
        floor = {"town": "town.floor", "world": "world.grass"}.get(context, "dungeon.floor")
        for column, dim in enumerate((False, True)):
            rect = pygame.Rect(x + column * size, y, size, size)
            if context not in ("dungeon", "town", "world"):
                display.tiles.draw_cell(surface, rect, Appearance(floor, ".", dim=dim), size)
            if key.startswith("monster."):
                name = key.removeprefix("monster.")
                appearance = (Appearance("monster", "M", 3, dim=dim, monster_name="Unnamed",
                                          monster_family=name.removeprefix("family."))
                              if name.startswith("family.") else
                              Appearance("monster", "M", 3, dim=dim, monster_name=name.replace("_", " ")))
            else:
                appearance = Appearance(key, "?", dim=dim)
            display.tiles.draw_cell(surface, rect, appearance, size)
    return surface


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--tile-size", type=int, default=40)
    parser.add_argument("--tileset", type=Path)
    parser.add_argument("--seed", type=int, default=43)
    args = parser.parse_args(argv)
    try:
        shots = frames(args.seed, args.tile_size, args.tileset)
        pygame.font.init()
        font = pygame.font.Font(None, 28)
        sheet = pygame.Surface((FRAME[0], FRAME[1] * len(shots)))
        sheet.fill(BACKGROUND)
        for index, (label, shot) in enumerate(shots):
            sheet.blit(shot, (0, index * FRAME[1]))
            sheet.blit(font.render(label, True, (240, 240, 240)), (8, index * FRAME[1] + 2))
        pygame.image.save(sheet, args.out)
    finally:
        pygame.quit()
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

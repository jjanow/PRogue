"""Generate, review, accept and build the shipped tileset (development tool; needs Pillow).

    python -m tools.tiles.tilegen generate --batch 1 --work DIR [--candidates 3] [--only key,key] [--host u2]
    python -m tools.tiles.tilegen sheet --batch 1 --work DIR
    python -m tools.tiles.tilegen accept --work DIR key=seed [key=seed ...]
    python -m tools.tiles.tilegen build
    python -m tools.tiles.tilegen scene OUT.png [--tile-size 40] [--scale 1]

`generate` runs the pixel-sprite workflow of a local-llm checkout ($LOCAL_LLM, default ~/repos/local-llm) on an
image host that is already up, keeps each candidate under DIR/<key>/<seed>/ and writes a contact sheet.
`accept` stores the chosen candidate's master under tools/tiles/masters/ and records its seed in briefs.json.
`build` turns the masters into the packaged atlases and manifest under tiles/default/; it needs no model host.
`scene` draws a small made-up world with the packaged tiles, to judge them side by side.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from PIL import Image

from classes.world_tiles import CORNERS, GROUND, SIDES
from tools.tiles.process import shore_tiles, sprite_tile, terrain_master, terrain_tile, world_tiles

ROOT = Path(__file__).resolve().parents[2]
BRIEFS = Path(__file__).with_name("briefs.json")
MASTERS = Path(__file__).with_name("masters")
TILESET_DIR = ROOT / "tiles" / "default"
SIZES = (40, 24)
ATLAS_COLUMNS = 8
TEXTURES = ("terrain", "texture")  # kinds kept as a full frame; the others are cut out and pixelized
WORLD_KINDS = ("motif", "texture", "icon")  # drawn on the world map's coarse grid; one asset can give many tiles
UNDERLAYS = {
    "dungeon": "dungeon.floor",
    "town": "town.floor",
    "town.shopkeeper": "town.counter",
    "town.bank": "town.indoor_floor",
    "world": "world.grass",
    "world.dungeon": "world.grass",
    "world.shore": "world.water",
}
PREVIEW_FLOOR = {"dungeon": (40, 45, 54), "town": (78, 70, 62), "world": (52, 84, 50), "": (40, 45, 54)}


def load_briefs() -> dict[str, Any]:
    with BRIEFS.open(encoding="utf-8") as source:
        return json.load(source)


def save_briefs(briefs: dict[str, Any]) -> None:
    BRIEFS.write_text(json.dumps(briefs, indent=1) + "\n", encoding="utf-8")


def assets(briefs: dict[str, Any]) -> list[dict[str, Any]]:
    return [asset for batch in briefs["batches"] for asset in batch["assets"]]


def batch_assets(briefs: dict[str, Any], number: int) -> list[dict[str, Any]]:
    return briefs["batches"][number - 1]["assets"]


def world_asset_tiles(asset: dict[str, Any], master: Image.Image, size: int) -> dict[str, Image.Image]:
    masters = [master]
    if asset["key"] == "world_bridge":
        masters += [Image.open(MASTERS / f"world_{name}.png") for name in ("road", "river")]
    return world_tiles(asset["kind"], masters, asset, size)


def make_tile(asset: dict[str, Any], master: Image.Image, size: int) -> Image.Image:
    if asset["kind"] in WORLD_KINDS:
        return world_asset_tiles(asset, master, size)[asset["ids"][0]]
    if asset["kind"] == "terrain":
        return terrain_tile(master, size, tuple(asset["ramp"]))
    return sprite_tile(master, size, asset.get("width", 1.0), asset.get("height", 1.0))


def candidate_master(asset: dict[str, Any], folder: Path) -> Image.Image:
    if asset["kind"] in TEXTURES:
        return terrain_master(Image.open(folder / "raw.png"))
    return Image.open(folder / "px.png").convert("RGBA")


def generate(briefs: dict[str, Any], args: argparse.Namespace) -> None:
    local_llm = Path(os.environ.get("LOCAL_LLM", Path.home() / "repos" / "local-llm"))
    only = set(args.only.split(",")) if args.only else None
    for asset in batch_assets(briefs, args.batch):
        if only is not None and asset["key"] not in only:
            continue
        for seed in range(asset["seed"], asset["seed"] + args.candidates):
            folder = args.work / asset["key"] / str(seed)
            if (folder / ("raw.png" if asset["kind"] in TEXTURES else "px.png")).exists():
                continue
            command = [sys.executable, str(local_llm / "comfy" / "run.py"), "pixel-sprite", "--host", args.host,
                       "--seed", str(seed), "--prompt", asset["prompt"]]
            if asset["kind"] not in TEXTURES:
                command.append("--pixelize")
            result = subprocess.run(command, capture_output=True, text=True, check=False)
            lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
            report = json.loads(lines[-1]) if lines else {"error": result.stderr[-400:]}
            if "error" in report:
                raise SystemExit(f"{asset['key']} seed {seed}: {report['error']}")
            folder.mkdir(parents=True, exist_ok=True)
            for name in report["files"]:
                path = Path(name)
                target = ("px.png" if path.name.endswith("_px.png") else
                          None if path.name.endswith("_px8.png") else
                          "rgba.png" if "_rgba_" in path.name else "raw.png")
                if target is not None:
                    shutil.copy2(path, folder / target)
            print(f"{asset['key']} {seed} {report['seconds']} s", flush=True)
    sheet(briefs, args)


def sheet(briefs: dict[str, Any], args: argparse.Namespace) -> None:
    """Each candidate at 40 px on its context floor, at 2x, followed by the 24 px tile at 2x."""
    rows = [asset for asset in batch_assets(briefs, args.batch) if (args.work / asset["key"]).is_dir()]
    seeds = {asset["key"]: sorted((args.work / asset["key"]).iterdir(), key=lambda p: int(p.name)) for asset in rows}
    width = max((len(found) for found in seeds.values()), default=1)
    cell = 80 + 48 + 12
    image = Image.new("RGBA", (12 + width * cell, 12 + len(rows) * 92), (12, 15, 20, 255))
    for row, asset in enumerate(rows):
        context = asset["ids"][0].split(".")[0]
        floor = PREVIEW_FLOOR.get(context, PREVIEW_FLOOR[""])
        for col, folder in enumerate(seeds[asset["key"]]):
            master = candidate_master(asset, folder)
            for size, offset in ((40, 0), (24, 84)):
                tile = make_tile(asset, master, size)
                back = Image.new("RGBA", tile.size, (*floor, 255))
                back.alpha_composite(tile)
                image.paste(back.resize((size * 2, size * 2), Image.Resampling.NEAREST),  # pyright: ignore[reportUnknownMemberType]
                            (12 + col * cell + offset, 12 + row * 92))
    out = args.work / f"batch{args.batch}-sheet.png"
    image.save(out)
    print(out)


def accept(briefs: dict[str, Any], args: argparse.Namespace) -> None:
    by_key = {asset["key"]: asset for asset in assets(briefs)}
    MASTERS.mkdir(exist_ok=True)
    for choice in args.choices:
        key, seed = choice.split("=")
        asset = by_key[key]
        candidate_master(asset, args.work / key / seed).save(MASTERS / f"{key}.png", optimize=True)
        asset["seed"] = int(seed)
        asset["accepted"] = True
    save_briefs(briefs)


def atlas_cells(briefs: dict[str, Any], size: int) -> list[tuple[list[str], Image.Image]]:
    """Every packaged tile with the IDs that use it, in atlas order: accepted assets, then the shores."""
    cells: list[tuple[list[str], Image.Image]] = []
    for asset in assets(briefs):
        if not asset.get("accepted"):
            continue
        master = Image.open(MASTERS / f"{asset['key']}.png")
        if asset["kind"] in WORLD_KINDS:
            cells += [([tile_id], tile) for tile_id, tile in world_asset_tiles(asset, master, size).items()]
        else:
            cells.append((asset["ids"], make_tile(asset, master, size)))
    return cells + [([tile_id], tile) for tile_id, tile in shore_tiles(size).items()]


def build(briefs: dict[str, Any], out: Path = TILESET_DIR) -> None:
    manifest: dict[str, Any] = {"version": 1, "sizes": {}, "underlays": UNDERLAYS}
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for size in SIZES:
        cells = atlas_cells(briefs, size)
        count = len(cells)
        atlas = Image.new("RGBA", (ATLAS_COLUMNS * size, (count + ATLAS_COLUMNS - 1) // ATLAS_COLUMNS * size),
                          (0, 0, 0, 0))
        entries: dict[str, Any] = {}
        for index, (ids, tile) in enumerate(cells):
            col, row = index % ATLAS_COLUMNS, index // ATLAS_COLUMNS
            atlas.paste(tile, (col * size, row * size))
            for tile_id in ids:
                entries[tile_id] = {"image": f"tiles-{size}.png", "cell": [col, row]}
        atlas.save(out / f"tiles-{size}.png", optimize=True)
        manifest["sizes"][str(size)] = dict(sorted(entries.items()))
    (out / "tileset.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"{count} tiles -> {out}")


SCENE_CODES = {
    ".": "grass", "~": "water", "=": "deep_water", "h": "hill", "f": "forest", "t": "tree", "^": "mountain",
    "A": "peak", "%": "marsh", ":": "sand", ",": "scrub", ";": "savanna", "_": "tundra", "*": "snow", "I": "ice",
    "J": "jungle", "i": "taiga", "b": "badlands", "+": "road", "R": "river", "-": "bridge", "V": "town",
    "H": "town.home", "1": "dungeon", "2": "dungeon.primary", "3": "dungeon.caves", "4": "dungeon.crypts",
    "5": "dungeon.forges", "6": "dungeon.maze",
}
SCENE = """
III***AAA^^***iiiiii____i~~~~=
I****^AAA^^^*iiiiii__3_i:~~~==
***i^^^A^^hh*iiii____+__:~~===
iiii^5^^^hhhRiii.____+_..:~~==
iiiihhhhhh..R..ff....+....~~==
.i..h.hh...RR.ffff...+..t.:~~=
............Rffffff+++....:~~=
++++V+++++..R.fff..+......~~==
..t..+...+++-++++++++H+...:~~~
.....+.t....R......+..+..%%~~~
.%%..+......RR.....+..+.%%%%~~
%%%4.+.......R..,,.+2.+..%%.:~
.%%..+..;;;..R.,,,,...++++V.:~
.....+.;;;;;.RR..,,......t..:~
.hh..+;;;;;;;.R:~~:....JJJ.::~
hhhh1+;;;;;;::R~~~~:..JJJJJ.:~
hh^^bb;;b;;:::~~~==~:JJJJJJJ:~
^^^bbbbbbb;::~~====~:JJ6JJJ::~
^A^^bbbbbb;:~~====~~:JJJJJ:~~~
^^^bbbbb;;::~~~===~~::JJJ::~~=
""".strip().splitlines()
SCENE_FIGURES = {
    (20, 9): "player.world", (17, 10): "world.monster.giant_rat", (8, 9): "world.monster.kobold",
    (14, 1): "world.monster.wolf", (24, 7): "world.monster.family.animal", (8, 5): "world.monster.family.humanoid",
    (1, 9): "world.monster.family.undead", (5, 17): "world.monster",
}


def scene_layers(rows: Sequence[str], x: int, y: int) -> list[str]:
    """The tile IDs of one made-up map cell, from the ground up."""
    def at(col: int, row: int) -> str:
        return SCENE_CODES[rows[row][col]] if 0 <= row < len(rows) and 0 <= col < len(rows[row]) else ""

    name = at(x, y)
    around = {"n": (0, -1), "e": (1, 0), "s": (0, 1), "w": (-1, 0)}
    near = {side: at(x + dx, y + dy) for side, (dx, dy) in around.items()}
    corners = {side: at(x + around[side[1]][0], y + around[side[0]][1]) for side in CORNERS}
    if name in GROUND:
        number = (x * 7 + y * 13 + x * y) % 3
        layers = [f"world.{name}" + (f".v{number}" if number else "")]
        if name in ("water", "deep_water"):
            wet = ("water", "deep_water", "river", "bridge", "")
            sides = [side for side in SIDES if near[side] not in wet]
            sides += [side for side in CORNERS if corners[side] not in wet and not set(side) & set(sides)]
            layers += [f"world.shore.{side}" for side in sides]
        return layers
    votes = Counter(found for found in (*near.values(), *corners.values())
                    if found in GROUND and found not in ("water", "deep_water"))
    layers = ["world." + (votes.most_common(1)[0][0] if votes else "grass")]
    if name in ("road", "river"):
        joins = {"road": ("road", "bridge", "town", "dungeon"), "river": ("river", "bridge", "water", "deep_water")}[name]
        sides = "".join(side for side in SIDES if near[side].split(".")[0] in joins)
        return [*layers, f"world.{name}" + (f".{sides}" if sides else "")]
    return [*layers, "world.bridge.ew" if name == "bridge" else f"world.{name}"]


def scene(out: Path, size: int, scale: int) -> None:
    atlas = Image.open(TILESET_DIR / f"tiles-{size}.png")
    entries = json.loads((TILESET_DIR / "tileset.json").read_text(encoding="utf-8"))["sizes"][str(size)]
    image = Image.new("RGBA", (len(SCENE[0]) * size, len(SCENE) * size))
    for y, row in enumerate(SCENE):
        for x in range(len(row)):
            figure = SCENE_FIGURES.get((x, y))
            for tile_id in [*scene_layers(SCENE, x, y), *([figure] if figure else [])]:
                col, line = entries[tile_id]["cell"]
                image.alpha_composite(atlas.crop((col * size, line * size, (col + 1) * size, (line + 1) * size)),
                                      (x * size, y * size))
    image.resize((image.width * scale, image.height * scale), Image.Resampling.NEAREST).convert("RGB").save(out)
    print(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("generate", "sheet"):
        command = commands.add_parser(name)
        command.add_argument("--batch", type=int, required=True)
        command.add_argument("--work", type=Path, required=True)
        command.add_argument("--candidates", type=int, default=3)
        command.add_argument("--only")
        command.add_argument("--host", default="u2", choices=("u2", "u3"))
    command = commands.add_parser("accept")
    command.add_argument("--work", type=Path, required=True)
    command.add_argument("choices", nargs="+")
    command = commands.add_parser("build")
    command.add_argument("--out", type=Path, default=TILESET_DIR)
    command = commands.add_parser("scene")
    command.add_argument("out", type=Path)
    command.add_argument("--tile-size", type=int, default=40, choices=SIZES)
    command.add_argument("--scale", type=int, default=1)
    args = parser.parse_args(argv)
    briefs = load_briefs()
    if args.command == "generate":
        generate(briefs, args)
    elif args.command == "sheet":
        sheet(briefs, args)
    elif args.command == "accept":
        accept(briefs, args)
    elif args.command == "scene":
        scene(args.out, args.tile_size, args.scale)
    else:
        build(briefs, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

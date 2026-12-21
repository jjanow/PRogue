"""Generate, review, accept and build the shipped tileset (development tool; needs Pillow).

    python -m tools.tiles.tilegen generate --batch 1 --work DIR [--candidates 3] [--only key,key] [--host u2]
    python -m tools.tiles.tilegen sheet --batch 1 --work DIR
    python -m tools.tiles.tilegen accept --work DIR key=seed [key=seed ...]
    python -m tools.tiles.tilegen build

`generate` runs the pixel-sprite workflow of a local-llm checkout ($LOCAL_LLM, default ~/repos/local-llm) on an
image host that is already up, keeps each candidate under DIR/<key>/<seed>/ and writes a contact sheet.
`accept` stores the chosen candidate's master under tools/tiles/masters/ and records its seed in briefs.json.
`build` turns the masters into the packaged atlases and manifest under tiles/default/; it needs no model host.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from PIL import Image

from tools.tiles.process import sprite_tile, terrain_master, terrain_tile

ROOT = Path(__file__).resolve().parents[2]
BRIEFS = Path(__file__).with_name("briefs.json")
MASTERS = Path(__file__).with_name("masters")
TILESET_DIR = ROOT / "tiles" / "default"
SIZES = (40, 24)
ATLAS_COLUMNS = 8
TEXTURES = ("terrain", "texture")  # kinds kept as a full frame; the others are cut out and pixelized
UNDERLAYS = {
    "dungeon": "dungeon.floor",
    "town": "town.floor",
    "town.shopkeeper": "town.counter",
    "town.bank": "town.indoor_floor",
    "world": "world.grass",
    "world.dungeon": "world.grass",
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


def make_tile(asset: dict[str, Any], master: Image.Image, size: int) -> Image.Image:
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


def build(briefs: dict[str, Any], out: Path = TILESET_DIR) -> None:
    accepted = [asset for asset in assets(briefs) if asset.get("accepted")]
    rows = (len(accepted) + ATLAS_COLUMNS - 1) // ATLAS_COLUMNS
    manifest: dict[str, Any] = {"version": 1, "sizes": {}, "underlays": UNDERLAYS}
    out.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        atlas = Image.new("RGBA", (ATLAS_COLUMNS * size, rows * size), (0, 0, 0, 0))
        entries: dict[str, Any] = {}
        for index, asset in enumerate(accepted):
            col, row = index % ATLAS_COLUMNS, index // ATLAS_COLUMNS
            atlas.paste(make_tile(asset, Image.open(MASTERS / f"{asset['key']}.png"), size), (col * size, row * size))
            for tile_id in asset["ids"]:
                entries[tile_id] = {"image": f"tiles-{size}.png", "cell": [col, row]}
        atlas.save(out / f"tiles-{size}.png", optimize=True)
        manifest["sizes"][str(size)] = dict(sorted(entries.items()))
    (out / "tileset.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"{len(accepted)} tiles -> {out}")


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
    args = parser.parse_args(argv)
    briefs = load_briefs()
    if args.command == "generate":
        generate(briefs, args)
    elif args.command == "sheet":
        sheet(briefs, args)
    elif args.command == "accept":
        accept(briefs, args)
    else:
        build(briefs, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

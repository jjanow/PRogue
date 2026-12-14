"""The main menu's Mods screen: enable data packs and set their load order (shared by both displays)."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from string import ascii_lowercase

from classes import data_packs
from classes.data_packs import PackManifest

MAX_LISTED = len(ascii_lowercase)


def listed_ids(installed: Mapping[str, PackManifest], enabled: Sequence[str]) -> list[str]:
    """Screen order: enabled packs in load order, then the others by ID."""
    shown = [pid for pid in enabled if pid in installed]
    shown.extend(sorted(pid for pid in installed if pid not in shown))
    return shown[:MAX_LISTED]


def handle_mods_key(key: int, installed: Mapping[str, PackManifest], enabled: Sequence[str]) -> list[str] | None:
    """The new enabled list after ``key``: a letter enables or disables that pack (enabling puts
    it last in load order), Shift+letter loads an enabled pack one place earlier. ``None`` when
    the key changes nothing."""
    shown = listed_ids(installed, enabled)
    if not 0 <= key <= 127:
        return None
    char = chr(key)
    if char.lower() not in ascii_lowercase:
        return None
    slot = ascii_lowercase.index(char.lower())
    if slot >= len(shown):
        return None
    pack_id = shown[slot]
    order = [pid for pid in enabled if pid in installed]
    if char.islower():
        return [pid for pid in order if pid != pack_id] if pack_id in order else [*order, pack_id]
    if pack_id not in order or order.index(pack_id) == 0:
        return None
    at = order.index(pack_id)
    order[at - 1], order[at] = order[at], order[at - 1]
    return order


def mods_lines(installed: Mapping[str, PackManifest], enabled: Sequence[str], report: Sequence[str]) -> list[str]:
    lines = ["Mods (data packs)", "",
             f"Packs are folders in {data_packs.mods_dir()}",
             "Enabled packs load top to bottom after the base game; a later pack's record wins.", ""]
    shown = listed_ids(installed, enabled)
    if not shown:
        lines.append("  No packs installed.")
    order = [pid for pid in enabled if pid in installed]
    for letter, pack_id in zip(ascii_lowercase, shown):
        pack = installed[pack_id]
        mark = f"[x] {order.index(pack_id) + 1}." if pack_id in order else "[ ]   "
        scripts = "  runs scripts" if pack.scripts else ""
        lines.append(f"  {letter}) {mark} {pack.name} {pack.version}  ({pack.id}){scripts}")
    lines.extend(["", "Letter: enable or disable   Shift+letter: load earlier   Esc: return",
                  "New runs use these packs; a loaded save uses the packs it was made with.",
                  "Pack scripts are Python programs: install only packs you trust.", ""])
    lines.extend(report)
    return lines


def setup_report(installed: Mapping[str, PackManifest], enabled: Sequence[str],
                 notes: Sequence[data_packs.Diagnostic] = ()) -> list[str]:
    """What a new run would load: the merged setup's load order and diagnostics."""
    packs = [installed[pid] for pid in enabled if pid in installed]
    content = data_packs.build_content(packs)
    missing = [data_packs.Diagnostic('warning', f"enabled pack {pid!r} is not installed")
               for pid in enabled if pid not in installed]
    return [*(str(n) for n in notes), *(str(m) for m in missing), *content.report()]

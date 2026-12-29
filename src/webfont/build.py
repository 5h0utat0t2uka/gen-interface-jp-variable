"""Japanese unicode-range slicing and parallel WOFF2 workers."""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, NamedTuple

from fontTools import subset
from parallel import deferred_signals, run_parallel
from variable.micro import add_micro, japanese_glyphs
from variable.punctuation import add_pnwd, punctuation_glyphs
from variable.variations import compact_metrics, optimize_outlines, rebase_variations
from webfont.advances import sync_advances
from webfont.coverage import include_selectors, reachable, references, trim_references
from webfont.inter import QUOTE_ALIASES, use_native_inter

logging.getLogger("fontTools.ttLib.tables.otTables").setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GOOGLE_JAPANESE_SLICE = ROOT / "vendor" / "nam-files" / "slices" / "japanese_default.txt"

@dataclass(frozen=True)
class WebFontSubset:
    name: str
    codepoints: tuple[int, ...]
    note: str


def _chunk_evenly(values: list[int], chunks: int) -> list[list[int]]:
    if not values:
        return []
    chunk_size = max(1, math.ceil(len(values) / chunks))
    return [values[i : i + chunk_size] for i in range(0, len(values), chunk_size)]


def parse_slicing_strategy(path: Path) -> list[set[int]]:
    """Parse googlefonts/nam-files textproto slicing strategy files.

    The format is intentionally simple for our needs:

        subsets {
          codepoints: 12354 # あ
          ...
        }

    Only ``codepoints:`` lines are interpreted, so comment text can contain
    braces like ``# } RIGHT CURLY BRACKET``.
    """
    text = path.read_text(encoding="utf-8")
    parsed: list[set[int]] = []
    current: set[int] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if re.fullmatch(r"subsets\s*\{", line):
            if current is not None:
                raise ValueError(f"Nested subsets block in slicing strategy: {path}")
            current = set()
            continue
        if line == "}":
            if current is not None and current:
                parsed.append(current)
            current = None
            continue
        if current is None:
            continue
        match = re.match(r"codepoints:\s*(0x[0-9A-Fa-f]+|\d+)", line)
        if match:
            current.add(int(match.group(1), 0))
    if current is not None:
        raise ValueError(f"Unclosed subsets block in slicing strategy: {path}")
    if not parsed:
        raise ValueError(f"No subsets were found in slicing strategy: {path}")
    return parsed


def build_google_japanese_subset_plan(
    font_codepoints: Iterable[int],
    slice_path: Path = DEFAULT_GOOGLE_JAPANESE_SLICE,
    include_remaining: bool = True,
    remaining_slices: int = 8,
) -> list[WebFontSubset]:
    """Build subsets from googlefonts/nam-files' Japanese slicing strategy.

    The strategy file is ordered the same way as Google Fonts' unicode-range
    prioritization. We preserve that order, intersect each slice with this
    font's cmap, then optionally add any cmap codepoints not covered by the
    Japanese strategy so the self-hosted build can still serve the full font.
    """
    supported = set(font_codepoints)
    assigned: set[int] = set()
    subsets: list[WebFontSubset] = []

    for index, codepoints in enumerate(parse_slicing_strategy(slice_path)):
        usable = tuple(sorted((codepoints & supported) - assigned))
        if not usable:
            continue
        subsets.append(
            WebFontSubset(
                name=f"google-japanese-{index:03d}",
                codepoints=usable,
                note=f"googlefonts/nam-files slices/japanese_default.txt subset {index}",
            )
        )
        assigned.update(usable)

    if include_remaining:
        remaining = sorted(supported - assigned)
        for index, codepoints in enumerate(_chunk_evenly(remaining, remaining_slices)):
            subsets.append(
                WebFontSubset(
                    name=f"google-japanese-extra-{index:02d}",
                    codepoints=tuple(codepoints),
                    note="Codepoints supported by Gen Interface JP but not covered by googlefonts/nam-files Japanese slicing strategy",
                )
            )

    return subsets


def merge_codepoints_to_ranges(codepoints: Iterable[int]) -> list[tuple[int, int]]:
    values = sorted(set(codepoints))
    if not values:
        return []
    ranges: list[tuple[int, int]] = []
    start = prev = values[0]
    for cp in values[1:]:
        if cp == prev + 1:
            prev = cp
            continue
        ranges.append((start, prev))
        start = prev = cp
    ranges.append((start, prev))
    return ranges


def format_unicode_range(codepoints: Iterable[int]) -> str:
    parts = []
    for start, end in merge_codepoints_to_ranges(codepoints):
        if start == end:
            parts.append(f"U+{start:04X}")
        else:
            parts.append(f"U+{start:04X}-{end:04X}")
    return ", ".join(parts)


# Keep standard ligatures and mark composition. Exclude vertical layout and
# discretionary ligatures before GSUB closure pulls in their alternate glyphs.
LITE_FEATURES_TO_DROP = {"dlig", "vert", "vrt2", "vrtr", "vhal", "vpal", "vkrn", "valt", "vkna", "vchw"}
LITE_TABLES_TO_DROP = {"vhea", "vmtx", "VVAR", "VORG"}


def layout_tags(font) -> set[str]:
    return {
        record.FeatureTag
        for tag in ("GSUB", "GPOS") if tag in font
        for record in font[tag].table.FeatureList.FeatureRecord
    }


def _subset_options() -> subset.Options:
    options = subset.Options()
    options.flavor = "woff2"
    options.retain_gids = False
    options.glyph_names = False
    options.layout_features = ["*"]
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14, 16, 17, 25]
    options.name_legacy = False
    options.name_languages = ["*"]
    options.drop_tables = ["DSIG"]
    return options


class SubsetTask(NamedTuple):
    source: str
    target: str
    codepoints: tuple[int, ...]
    rebase: bool
    lite: bool = False
    latin: bool = False
    regular_source: str | None = None


def _protected_latin_glyphs(font):
    return reachable(font, set(font.getBestCmap()), layout_tags(font) - {"aalt", "fwid", "hwid"})


def build_woff2_subset(task: SubsetTask) -> None:
    options = _subset_options()
    options.glyph_names = task.rebase or task.latin
    font = subset.load_font(task.source, options)
    if task.lite:
        options.layout_features = sorted(layout_tags(font) - LITE_FEATURES_TO_DROP)
        options.drop_tables.extend(sorted(LITE_TABLES_TO_DROP))
    subsetter = subset.Subsetter(options=options)
    points = set(task.codepoints)
    if task.latin:
        # fwid alternates lose their Japanese cmap entries after subsetting.
        japanese = japanese_glyphs(font)
        punctuation = punctuation_glyphs(font)
        points.update(QUOTE_ALIASES)
    if task.latin or task.rebase:
        points = include_selectors(font, points)
    subsetter.populate(unicodes=sorted(points | references(points) if task.rebase else points))
    subsetter.subset(font)
    if task.rebase:
        if "avar" not in font or font["head"].unitsPerEm != 2048:
            raise ValueError("Expected mapped 2048 UPM font for non-Latin subsets")
        trim_references(font, points, layout_tags(font), options)
        rebase_variations(font)
        if font["fvar"].axes[0].defaultValue == 100:
            sync_advances(font, task.regular_source)
        compact_metrics(font)
        optimize_outlines(font)
    elif task.latin:
        use_native_inter(font, options, _protected_latin_glyphs(font))
        add_micro(font, japanese=japanese.intersection(font.getGlyphOrder()))
        add_pnwd(font, punctuation=punctuation)
    out_path = Path(task.target)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subset.save_font(font, str(out_path), options)


def _run_subset_worker(tasks_path: Path) -> None:
    """Child-process entry point: build every subset listed in *tasks_path*."""
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    for task in tasks:
        build_woff2_subset(SubsetTask(*task))


def _run_subset_tasks(tasks: list[SubsetTask], jobs: int, out_dir: Path) -> dict[str, int]:
    """Build WOFF2 subsets and return ``{output path: bytes}``.

    fontTools subsetting is pure Python, so threads serialize on the GIL.
    With multiple jobs the tasks are sharded round-robin into child
    interpreters (see ``parallel``), which keeps every core busy.
    """
    jobs = max(1, min(jobs, len(tasks)))
    print(f"Building {len(tasks)} subset WOFF2 files with {jobs} worker(s)...", flush=True)
    if jobs == 1:
        for index, task in enumerate(tasks, 1):
            build_woff2_subset(task)
            print(f"[{index:04d}/{len(tasks):04d}] {Path(task.target).relative_to(out_dir)}", flush=True)
    else:
        # Defer SIGINT/SIGTERM across the whole temp-dir lifetime so a cancel
        # during shard serialization or cleanup still removes the task files.
        with deferred_signals(), tempfile.TemporaryDirectory(prefix="webfont-tasks-") as tmp:
            commands = []
            for shard in range(jobs):
                tasks_path = Path(tmp) / f"{shard:02d}.json"
                tasks_path.write_text(json.dumps(tasks[shard::jobs]), encoding="utf-8")
                commands.append([sys.executable, "-m", "webfont.build", "--subset-worker", str(tasks_path)])
            run_parallel(
                commands,
                jobs,
                [f"subset shard {shard + 1}/{jobs}" for shard in range(jobs)],
            )
    return {task.target: Path(task.target).stat().st_size for task in tasks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subset-worker", type=Path, required=True)
    _run_subset_worker(parser.parse_args().subset_worker)

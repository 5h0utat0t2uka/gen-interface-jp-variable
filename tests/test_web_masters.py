"""Precision masters for desktop and precise fonts."""

import copy

import pytest
from fontTools.ttLib import newTable

from font.build import (
    FAMILIES,
    _parallel_task_command,
    _parse_args,
    _outline_shifts,
    _write_noto_geometry,
)


def test_precision_masters_are_opt_in_and_propagated_to_workers():
    task = (("normal", "display"), 400, "Regular", 465)
    assert not _parse_args([]).precise
    assert "--precise" not in _parallel_task_command(task)
    args = _parse_args(["all", "--precise", "--jobs", "2"])
    worker = _parse_args(_parallel_task_command(task, precise=args.precise)[3:])
    assert worker.precise and worker.jobs == 1
    assert worker.selection == ["all", "Regular"]


def test_outline_shifts_keep_source_precision(synthetic_ttf):
    family = {
        **FAMILIES["normal"],
        "tracking": 25,
        "trackingKana": 45,
        "runtimePalt": ["U+3001"],
        "glyphSpacing": {"あ": (10, 20)},
    }
    synthetic_ttf["hmtx"]["uni30A2"] = (0, 0)
    shifts = _outline_shifts(
        synthetic_ttf, family, {"uni3001": (-123, -456), "uni3042": (-50, -100)},
    )
    assert shifts["uni3001"] == pytest.approx(-123 * 0.34 + 22.5)
    assert shifts["uni3042"] == -50 + 22.5 + 10
    assert shifts["uni4E00"] == 12.5
    assert shifts["uni2500"] == shifts["uni30A2"] == 0


def test_display_translates_rounded_normal_without_reshaping(synthetic_ttf):
    noto = synthetic_ttf
    noto["vmtx"] = newTable("vmtx")
    noto["vmtx"].metrics = dict.fromkeys(noto.getGlyphOrder(), (1000, 80))
    prop = copy.deepcopy(noto)
    prop["hmtx"]["uni4E00"] = (1942, 25)
    normal = copy.deepcopy(prop)
    display = copy.deepcopy(prop)
    latin = {"A", "compositeA"}
    shifts = dict.fromkeys(noto.getGlyphOrder(), 12.5)
    display_shifts = {**shifts, "uni4E00": 6.5}

    _write_noto_geometry(normal, prop, noto, latin, shifts, shifts)
    _write_noto_geometry(display, prop, noto, latin, shifts, display_shifts)

    # Rounding the Display points independently would give xMin=12 and
    # widen the outline by one unit. Only the left bearing should change.
    base = normal["glyf"]["uni4E00"].coordinates
    shifted = display["glyf"]["uni4E00"].coordinates
    assert list(base) == [(24, 51), (1918, 51), (1918, 1567), (24, 1567)]
    assert list(shifted) == [(x - 11, y) for x, y in base]
    assert normal["hmtx"]["uni4E00"] == (1942, 24)
    assert display["hmtx"]["uni4E00"] == (1942, 13)
    assert display["vmtx"]["uni4E00"] == normal["vmtx"]["uni4E00"]
    for font in normal, display:
        assert font["glyf"]["A"].coordinates == prop["glyf"]["A"].coordinates
        assert font["hmtx"]["A"] == prop["hmtx"]["A"]

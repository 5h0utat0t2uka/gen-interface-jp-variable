"""Regression checks for variation sequences, mark support and GSUB closure."""

from types import SimpleNamespace

import pytest
from fontTools import subset
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

from webfont.build import _subset_options, layout_tags
from webfont.coverage import (
    ACUTE, check_coverage, include_selectors, reachable, references, trim_references,
    variation_sequences,
)


def _add_sequences(font):
    for table in font["cmap"].tables:
        table.cmap[0xFE00] = "uni2500"
    uvs = CmapSubtable.newSubtable(14)
    uvs.platformID, uvs.platEncID, uvs.language = 0, 5, 0
    uvs.cmap = {}
    uvs.uvsDict = {0xFE00: [(0x3001, None), (0x3031, "uni3031.vert")],
                   0xE0100: [(0x4E00, "uni3033")]}
    font["cmap"].tables.append(uvs)


@pytest.mark.parametrize("points", [{0x3001, 0x3031}, {0x4E00}, {0xFE00}, {0x41}])
def test_variation_sequences_stay_with_their_bases(synthetic_ttf, tmp_path, points):
    f = synthetic_ttf
    _add_sequences(f)
    original, sequences = f.getBestCmap().copy(), variation_sequences(f)
    options = _subset_options()
    options.glyph_names = True
    worker = subset.Subsetter(options=options)
    worker.populate(unicodes=include_selectors(f, points))
    worker.subset(f)
    path = tmp_path / "sample.woff2"
    subset.save_font(f, str(path), options)
    with TTFont(path) as web:
        assert set(web.getBestCmap()) == points
        check_coverage(web, original, sequences)
        assert variation_sequences(web) == {p: n for p, n in sequences.items() if p[0] in points}
        if 0x4E00 in points:
            next(t for t in web["cmap"].tables if t.format == 14).uvsDict[0xE0100][0] = (0x4E00, None)
            with pytest.raises(ValueError, match="Variation sequence"):
                check_coverage(web, original, sequences)


def test_helpers_do_not_pull_in_their_width_alternates(synthetic_ttf):
    f = synthetic_ttf
    points = {0x3042, 0x30A2}
    assert references(points) == {88, 111}
    assert references({0x3099}) == references({0x302B}) == {88, 111, ACUTE}
    for table in f["cmap"].tables:
        table.cmap.update({88: "A", 111: "uni2500"})
    addOpenTypeFeaturesFromString(f, """
        feature fwid { sub A by uni3034; } fwid;
        feature dlig { sub uni3042 uni30A2 by uni4E00; } dlig;
        feature vert { sub uni3042 by uni3031.vert; } vert;
    """)
    initial = subset.Subsetter(options=_subset_options())
    initial.populate(unicodes=points | references(points))
    initial.subset(f)
    trim_references(f, points, layout_tags(f), _subset_options())
    assert set(f.getBestCmap()) == points | references(points)
    assert "uni3034" not in f.getGlyphOrder()
    assert {"uni4E00", "uni3031.vert"} <= set(f.getGlyphOrder())
    protected = reachable(f, set(f.getBestCmap()), layout_tags(f) - {"dlig"})
    assert set(f.getGlyphOrder()) - protected == {"uni4E00"}


def test_mark_class_must_survive_subsetting(synthetic_ttf):
    f = synthetic_ttf
    f.getBestCmap().update({0x3099: "uni3042", ACUTE: "A"})
    original = f.getBestCmap().copy()
    with pytest.raises(ValueError, match="GDEF"):
        check_coverage(f, original, {})
    f["GDEF"] = SimpleNamespace(table=SimpleNamespace(
        GlyphClassDef=SimpleNamespace(classDefs={"A": 3})))
    check_coverage(f, original, {})

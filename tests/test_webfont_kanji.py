"""Check precise deltas, lossless IUP and partition independence."""
from io import BytesIO

import pytest
import uharfbuzz as hb
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.iup import iup_delta

from variable import variations
from webfont.build import SubsetTask, build_woff2_subset
from webfont.metrics import check_metrics

_PHANTOM = [(0, 0), (29, 0), (0, 7), (0, -5)]


def _layer(peak=1, points=4):
    support = (min(0, peak), peak, max(0, peak))
    return TupleVariation({"wght": support}, [(7, -13)] * points + _PHANTOM)


def test_iup_reconstructs_all_deltas_including_phantoms(monkeypatch):
    layer = _layer(points=16)
    coords = [(10 * i, 0) for i in range(16)] + [(0, 0)] * 4
    before = layer.coordinates.copy()
    assert variations._exact_iup(layer, coords, [15])
    assert None in layer.coordinates and layer.coordinates[-4:] == _PHANTOM
    assert iup_delta(layer.coordinates, coords, [15]) == before
    assert not variations._exact_iup(layer, coords, [15])
    monkeypatch.setattr(variations, "iup_delta", lambda *args: [(0, 0)] * 20)
    rejected = _layer(points=16)
    assert not variations._exact_iup(rejected, coords, [15])
    assert rejected.coordinates == before


@pytest.mark.parametrize("lite", [False, True])
@pytest.mark.parametrize("protected", ["alias", "component", None])
def test_regrouping_preserves_decoded_deltas(synthetic_ttf, tmp_path, lite, protected):
    # The smaller file loses the non-Han alias or the composite using 一.
    # All original deltas must survive both removals.
    font = synthetic_ttf
    name = "uni4E00"
    font["head"].unitsPerEm = 2048
    for table in font["cmap"].tables:
        table.cmap[0x4E01] = "compositeA"
        if protected == "alias":
            table.cmap[0x2F00] = name
    if protected == "component":
        font["glyf"]["compositeA"].components[0].glyphName = name
    builder = FontBuilder(font=font)
    builder.setupFvar([("wght", 100, 400, 800, "Weight")], [])
    builder.setupGvar({n: [_layer(-1), _layer()] if n == name else [] for n in font.getGlyphOrder()})
    font["avar"] = newTable("avar")
    font["avar"].segments = {"wght": {-1: -1, 0: 0, 1: 1}}
    source = tmp_path / "source.ttf"
    font.save(source)
    results = []
    for i, points in enumerate([(0x4E00,), tuple(font.getBestCmap())]):
        target = tmp_path / f"{i}.woff2"
        task = SubsetTask(str(source), str(target), points, rebase=True, lite=lite)
        build_woff2_subset(task)
        with TTFont(target) as web:
            glyph = web["glyf"][name]
            coords = list(glyph.coordinates) + [(0, 0)] * 4
            results.append([
                (v.axes, iup_delta(v.coordinates, coords, glyph.endPtsOfContours))
                for v in web["gvar"].variations[name]
            ])
    expected = (7, -13)
    assert results[0] == results[1]
    assert len(results[0]) == 2
    assert all(points == [expected] * 4 + _PHANTOM for _, points in results[0])


def test_detect_regular_outline_change_even_with_identical_advances(synthetic_ttf):
    buf = BytesIO()
    synthetic_ttf.save(buf)
    source = hb.Font(hb.Face(buf.getvalue()))
    glyph = synthetic_ttf["glyf"]["uni4E00"]
    glyph.coordinates[1] = (998, 0)
    with pytest.raises(ValueError, match="Regular outline mismatch U\\+4E00"):
        check_metrics(source, synthetic_ttf, [0x4E00], lite=True, desktop=source)


def test_shared_ligature_and_vertical_forms_keep_their_original_deltas(synthetic_ttf):
    font = synthetic_ttf
    names = ("uni3042", "uni3031.vert")
    FontBuilder(font=font).setupGvar({n: [_layer(-1), _layer()] for n in names})
    variations.optimize_outlines(font)
    for name in names:
        g = font["glyf"][name]
        for v in font["gvar"].variations[name]:
            assert iup_delta(v.coordinates, list(g.coordinates) + [(0, 0)] * 4,
                             g.endPtsOfContours) == _layer().coordinates

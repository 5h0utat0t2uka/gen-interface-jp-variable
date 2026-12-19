"""Check web-only quantization, lossless IUP and WOFF2 selection."""
from io import BytesIO
from types import SimpleNamespace

import pytest
import uharfbuzz as hb
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.iup import iup_delta

from webfont import kanji
from webfont.metrics import check_metrics

_PHANTOM = [(0, 0), (29, 0), (0, 7), (0, -5)]


def _layer(peak=1, points=4):
    support = (min(0, peak), peak, max(0, peak))
    return TupleVariation({"wght": support}, [(7, -13)] * points + _PHANTOM)


def test_only_simple_ideographs_without_non_han_aliases_or_component_use(synthetic_ttf):
    font = synthetic_ttf
    cmap = font.getBestCmap()
    cmap.update({0x2F00: "uni2500", 0x3005: "uni3030", 0x4E01: "compositeA"})
    assert list(kanji._candidates(font)) == ["uni4E00"]
    cmap[ord("!")] = "uni4E00"
    assert not list(kanji._candidates(font))
    del cmap[ord("!")]
    font["glyf"]["compositeA"].components[0].glyphName = "uni4E00"
    assert not list(kanji._candidates(font))


def test_reject_partial_sparse_and_non_linear_motion():
    light, bold = _layer(-1), _layer()
    metrics = _layer()
    metrics.coordinates[:-4] = [None] * 4
    metrics.axes = {"opsz": (0, 1, 1)}
    assert kanji._ramps([light, metrics, bold]) == [light, bold]
    assert not kanji._ramps([bold])
    assert not kanji._ramps([bold, bold])
    assert not kanji._ramps([light, _layer(0.5), bold])
    assert not kanji._ramps([light, bold, TupleVariation(metrics.axes, _layer().coordinates)])
    light.coordinates[1] = None
    assert not kanji._ramps([light, bold])


def test_quantization_bounds_and_phantom_points():
    points = [(x, -x) for x in range(-127, 128)]
    layer = _layer()
    layer.coordinates = points + _PHANTOM
    kanji._quantize(layer)
    assert layer.coordinates[-4:] == _PHANTOM
    for (a, b), (x, y) in zip(points, layer.coordinates[:-4], strict=True):
        assert a == -b and x == -y
        assert x % 4 == 0 and abs(x - a) <= 2 and abs(y - b) <= 2


def test_iup_reconstructs_all_deltas_including_phantoms(monkeypatch):
    layer = _layer(points=16)
    coords = [(10 * i, 0) for i in range(16)] + [(0, 0)] * 4
    before = layer.coordinates.copy()
    assert kanji._exact_iup(layer, coords, [15])
    assert None in layer.coordinates and layer.coordinates[-4:] == _PHANTOM
    assert iup_delta(layer.coordinates, coords, [15]) == before
    assert not kanji._exact_iup(layer, coords, [15])
    monkeypatch.setattr(kanji, "iup_delta", lambda *args: [(0, 0)] * 20)
    rejected = _layer(points=16)
    assert not kanji._exact_iup(rejected, coords, [15])
    assert rejected.coordinates == before


@pytest.mark.parametrize("sizes, winner", [((10, 11, 12), 0), ((10, 8, 8), 1), ((10, 9, 7), 2)])
def test_select_actual_woff2_size_and_prefer_fewer_changes(synthetic_ttf, monkeypatch, sizes, winner):
    font = synthetic_ttf
    layers = [_layer(-1), _layer()]
    font["gvar"] = SimpleNamespace(variations={"uni4E00": layers})
    calls = []

    def encode(font, options):
        calls.append(layers[0].coordinates.copy())
        index = len(calls) - 1
        return bytes([index]) * sizes[index]

    monkeypatch.setattr(kanji, "_encode", encode)
    assert kanji.encode_kanji_subset(font, None) == bytes([winner]) * sizes[winner]
    assert calls[0][0] == (7, -13) and calls[1][0] == (8, -12)
    assert None in calls[2] and all(coords[-4:] == _PHANTOM for coords in calls)


def test_detect_regular_outline_change_even_with_identical_advances(synthetic_ttf):
    buf = BytesIO()
    synthetic_ttf.save(buf)
    source = hb.Font(hb.Face(buf.getvalue()))
    glyph = synthetic_ttf["glyf"]["uni4E00"]
    glyph.coordinates[1] = (998, 0)
    with pytest.raises(ValueError, match="Regular outline mismatch U\\+4E00"):
        check_metrics(source, synthetic_ttf, [0x4E00], lite=True, desktop=source)


def test_only_discretionary_kana_outlines_are_rounded(synthetic_ttf, monkeypatch):
    font = synthetic_ttf
    ordinary, optional = "uni3042", "uni3031.vert"
    layers = {n: [_layer(-1), _layer()] for n in (ordinary, optional)}
    layers["uni4E00"] = []
    font["gvar"] = SimpleNamespace(variations=layers)
    monkeypatch.setattr(kanji, "_encode", lambda *_: b"")
    monkeypatch.setattr(kanji, "_exact_iup", lambda *_: False)
    kanji.encode_kanji_subset(font, None, discretionary={optional})
    for baseline, alternate in zip(layers[ordinary], layers[optional], strict=True):
        assert baseline.coordinates == _layer().coordinates
        assert alternate.coordinates[-4:] == _PHANTOM
        for source, result in zip(baseline.coordinates[:-4], alternate.coordinates[:-4], strict=True):
            assert source != result
            assert max(abs(x - y) for x, y in zip(source, result, strict=True)) == 1

"""Check the reconstructed outline independently of the residual algorithm."""
from types import SimpleNamespace

import pytest
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.models import supportScalar

from variable.variations import rebase_variations


def _layers():
    # The light side uses the actual serialized F2DOT14 locations.
    a, b = 5461 / 16384, 10923 / 16384
    supports = [(-1, -a, 0), (-1, -b, -a), (-1, -1, -b),
                (0, .25, 1), (.25, .5, 1), (.5, .75, 1), (.75, 1, 1)]
    result = []
    for i, support in enumerate(supports, 1):
        outline = [(13 * i, 2 - i), (-i, 3 * i), (0, 0)]
        phantom = [(i, 0), (-i, 0), (0, 0), (0, -i)]
        result.append(TupleVariation({"wght": support}, outline + phantom))
    return result


def _rebase(layers, *, composite=False, **kwargs):
    glyph = SimpleNamespace(isComposite=lambda: composite)
    variations = {"sample": layers}

    class Font(dict):
        def getGlyphOrder(self):
            return list(variations)

    rebase_variations(Font(glyf={"sample": glyph}, gvar=SimpleNamespace(variations=variations)), **kwargs)
    return variations["sample"]


def _delta(layers, position, optical=0):
    # None occurs only in phantom-only tuples, where all contours stay still.
    result = [0.0] * 14
    for layer in layers:
        scalar = supportScalar({"wght": position, "opsz": optical}, layer.axes)
        for i, point in enumerate(layer.coordinates):
            if point is not None:
                for axis, value in enumerate(point):
                    result[2 * i + axis] += value * scalar
    return result


def test_rebase_bounds_outline_error_without_moving_phantom_points():
    original = _layers()
    rebased = _rebase(original)
    assert [layer.axes["wght"] for layer in rebased[-2:]] == [(-1, -1, 0), (0, 1, 1)]
    assert any(layer.coordinates[:3] == [None] * 3 for layer in rebased)
    positions = {i / 64 for i in range(-64, 65)}
    positions.update(layer.axes["wght"][1] for layer in original)
    for position in positions:
        before, after = _delta(original, position), _delta(rebased, position)
        assert after[6:] == pytest.approx(before[6:], abs=1e-10, rel=0)
        limit = 0 if position in (-1, 0, 1) else 0.5
        assert after[:6] == pytest.approx(before[:6], abs=limit + 1e-10, rel=0)


def test_rebase_skips_unsupported_variations():
    layers = _layers()
    assert _rebase(layers, composite=True) is layers
    sparse = layers[:-1]
    assert _rebase(sparse) is sparse
    layers[1].coordinates[0] = None
    assert _rebase(layers) is layers
    layers = _layers()
    layers[2].axes["wght"] = (-1, -1, 0)
    assert _rebase(layers) is layers
    layers = _layers()
    layers[-1].axes["wdth"] = (0, 1, 1)
    assert _rebase(layers) is layers


def test_latin_preserves_protected_glyphs_and_small_alternate_corrections():
    original = _layers()
    for layer in original:
        layer.coordinates[:3] = [(0, 0)] * 3
    original[0].coordinates[0] = (2, -1)
    for layer, value in zip(original[3:], (3, 4, 6, 12), strict=True):
        layer.coordinates[0] = (value, 0)
    assert _rebase(original, preserve={"sample"}, linearize=False) is original
    result = _rebase(original, linearize=False)
    assert result[-1].axes == {"wght": (0, 1, 1)}
    for layer in original:
        t = layer.axes["wght"][1]
        assert _delta(result, t) == pytest.approx(_delta(original, t))


def test_motion_with_zero_endpoints_keeps_only_nonzero_corrections():
    layers = _layers()
    for layer in layers:
        layer.coordinates = [(0, 0)] * 7
    layers[0].coordinates[1] = (5, -7)
    result, = _rebase(layers)
    assert result.axes == layers[0].axes
    assert result.coordinates == layers[0].coordinates


def test_linearize_both_sides_at_limit_and_keep_phantom_motion():
    layers = _layers()
    for layer in layers:
        layer.coordinates[:3] = [(0, 0)] * 3
    # The second tent contributes 14, added to 15 * (2/3) for an exact 24.
    for layer, value in zip(layers[3:], (15, 14, 24, 48), strict=True):
        layer.coordinates[0] = (value, -value)
    layers[0].coordinates[2] = (-3, 3)
    result = _rebase(layers)
    assert len(result) == 8  # seven phantom-only tuples and one ramp
    assert all(v.coordinates[:3] == [None] * 3 for v in result[:-1])
    for t in [i / 64 for i in range(-64, 65)] + [v.axes["wght"][1] for v in layers]:
        before, after = _delta(layers, t), _delta(result, t)
        assert after[:6] == pytest.approx([48 * max(t, 0), -48 * max(t, 0), 0, 0, 0, 0])
        assert after[:6] == pytest.approx(before[:6], abs=3 + 1e-10, rel=0)
        assert after[6:] == pytest.approx(before[6:], abs=1e-10, rel=0)


def test_cumulative_error_above_limit_keeps_corrections_on_both_sides():
    layers = _layers()
    for layer in layers:
        layer.coordinates = [(0, 0)] * 7
    layers[0].coordinates[0] = (1, 0)
    # 2 + 2 * (1 - .5) / (1 - .25) > 3, even though each delta is only 2.
    layers[3].coordinates[1] = layers[4].coordinates[1] = (0, -2)
    result = _rebase(layers)
    for v in layers:
        peak = v.axes["wght"][1]
        assert _delta(result, peak) == pytest.approx(_delta(layers, peak))


@pytest.mark.parametrize("linearize", [True, False])
def test_optical_punctuation_and_cross_axis_tuples_survive_weight_rebasing(linearize):
    weights = _layers()
    for v in weights:
        v.coordinates[:3] = [(0, 0)] * 3
    weights[0].coordinates[1] = (1, 0)
    optical = TupleVariation({"opsz": (0, 1, 1)}, [(4, 2)] * 3 + [(2, 0), (-10, 0), (0, 1), (0, 2)])
    cross = TupleVariation({"opsz": (0, 1, 1), **weights[0].axes}, [(1, 2)] * 7)
    punctuation = TupleVariation({"PNWD": (-1, -1, 0)}, [None] * 3 + [(4, 0), (-6, 0), (0, 0), (0, 0)])
    original = [optical, *weights, cross, punctuation]
    result = _rebase(original, linearize=linearize)
    assert result == _rebase(weights, linearize=linearize) + [optical, cross, punctuation]
    for t in (-1, -.75, -.25, 0, .5, 1):
        for size in (0, .5, 1):
            before, after = _delta(original, t, size), _delta(result, t, size)
            assert after[6:] == pytest.approx(before[6:])
            assert after[:6] == pytest.approx(before[:6], abs=3 if linearize else .5)


def test_inter_refit_keeps_width_alternates_at_text_and_display_masters():
    from webfont.inter import _model, _refit, weight_map

    _, peaks = weight_map()
    original = _layers()
    optical = {"opsz": (0, 1, 1)}
    original.append(TupleVariation(optical, [(7, -3)] * 7))
    original.append(TupleVariation({**original[1].axes, **optical}, [(3, 2)] * 7))
    locations, model = _model(peaks)
    layers = _refit(original, locations, model)
    result = _rebase(layers, bounds=(peaks[100], peaks[800]), linearize=False)
    assert result is not layers
    for old, new in zip(locations, model.origLocations, strict=True):
        before = _delta(original, old["wght"], old["opsz"])
        after = _delta(result, new.get("wght", 0), new.get("opsz", 0))
        assert after == pytest.approx(before, abs=1, rel=0)


def test_compact_metrics_keeps_all_four_phantoms_and_moving_outlines():
    from types import SimpleNamespace

    from fontTools.varLib.iup import iup_delta
    from variable.variations import compact_metrics

    coords = [(0, 0), (100, 0), (50, 50)] + [(0, 0)] * 4
    dense = [(0, 0)] * 3 + [(1, 0), (0, 0), (0, 1), (0, -17)]
    moving = [(7, 0)] + dense[1:]
    layers = [SimpleNamespace(coordinates=pts.copy()) for pts in
              (dense, [None] * 3 + [(1, 0), None, (0, 1), (0, -17)], moving)]
    font = {"gvar": SimpleNamespace(variations={"uni3042": layers})}
    compact_metrics(font)
    for layer in layers[:2]:
        assert layer.coordinates == [None] * 3 + dense[-4:]
        assert iup_delta(layer.coordinates, coords, [2]) == dense
    assert layers[-1].coordinates == moving


def test_thin_keeps_exact_endpoint_without_quantizing_or_moving_metrics():
    layers = _layers()
    for i, layer in enumerate(layers):
        layer.axes = {"wght": (i / 7, (i + 1) / 7, 1)}
        layer.coordinates[:3] = [(0, 0)] * 3
    layers[-1].coordinates[0] = (91, -5)
    rebased = _rebase(layers)
    assert rebased[-1].axes == {"wght": (0, 1, 1)}
    assert rebased[-1].coordinates[0] == (91, -5)
    for t in [0, 1] + [i / 64 for i in range(1, 64)]:
        before, after = _delta(layers, t), _delta(rebased, t)
        assert after[:6] == pytest.approx(before[:6], abs=0 if t in (0, 1) else 0.5 + 1e-10)
        assert after[6:] == pytest.approx(before[6:], abs=1e-10)

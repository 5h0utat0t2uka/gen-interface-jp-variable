"""Keep horizontal advances independent of outline compression in Thin web fonts."""

from itertools import product
from math import ceil, floor

from fontTools import subset
from fontTools.misc.fixedTools import floatToFixed
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.builder import buildVarIdxMap
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.varLib.models import piecewiseLinearMap
from fontTools.varLib.varStore import NO_VARIATION_INDEX, OnlineVarStoreBuilder

from variable.variations import rebase_variations
from webfont.coverage import REFERENCE_LETTERS


def _advance(layer):
    left, right = layer.coordinates[-4:-2]
    return (right or (0, 0))[0] - (left or (0, 0))[0]


def _dot_variations(font, regular_path, peaks):
    """Retain the original Inter dot composites and their hinting references."""
    with TTFont(regular_path) as source:
        worker = subset.Subsetter(options=subset.Options(
            glyph_names=True, layout_closure=False, layout_features=[],
        ))
        worker.populate(unicodes={0x2026, 0x2027} | REFERENCE_LETTERS)
        worker.subset(source)
        rebase_variations(source)
        instantiateVariableFont(source, {"wght": (100, 100, 800)}, inplace=True, optimize=False)

        # Reuse the original overlapping supports. Resampling the component
        # translations or widths at integer masters can change hinted spacing.
        curve = source["avar"].segments["wght"]
        old = [floatToFixed(curve[x], 14) for x in sorted(curve) if x >= 0]
        mapping = dict(zip(old, peaks, strict=True))
        result = {}
        for name in source.getGlyphOrder()[1:]:  # skip .notdef
            if (source["hmtx"][name] != font["hmtx"][name]
                    or source["glyf"][name].getCoordinates(source["glyf"])[0]
                    != font["glyf"][name].getCoordinates(font["glyf"])[0]):
                raise ValueError(f"Incompatible Thin reference glyph: {name}")
            layers = source["gvar"].variations[name]
            for layer in layers:
                if "wght" in layer.axes:
                    layer.axes["wght"] = tuple(mapping[floatToFixed(v, 14)] for v in layer.axes["wght"])
                layer.coordinates[-2:] = [(0, 0), (0, 0)]
            # Leave the destination's vertical metrics on their own supports.
            for layer in font["gvar"].variations[name]:
                coords = layer.coordinates
                if any(p not in (None, (0, 0)) for p in coords[-2:]):
                    layers.append(TupleVariation(layer.axes, [None] * (len(coords) - 2) + coords[-2:]))
            font["gvar"].variations[name] = layers
            result[name] = [layer for layer in layers if _advance(layer)]
        return result


def build_hvar(font, masters, peaks, regular_path):
    """Encode the eight Text and Display widths directly, without nested rounding."""
    table = font["HVAR"].table
    if table.LsbMap or table.RsbMap or len(masters) != 16 or len(peaks) != 8:
        raise ValueError("Expected an eight-weight Text/Display grid and advances-only HVAR")
    dots = _dot_variations(font, regular_path, peaks)
    builder = OnlineVarStoreBuilder(["wght", "opsz"])
    indices = {}
    for name, layers in dots.items():
        builder.setSupports([layer.axes for layer in layers])
        indices[name] = builder.storeDeltas([_advance(layer) for layer in layers])

    # Each weight region is zero at both neighbouring masters. The cross
    # term carries only the part of the Display shift that varies by weight.
    weight = [{"wght": (peaks[i - 1], peaks[i], peaks[min(i + 1, 7)])} for i in range(1, 8)]
    optical = {"opsz": (0, 1, 1)}
    builder.setSupports(weight + [optical] + [w | optical for w in weight])
    order = font.getGlyphOrder()
    metrics = [master["hmtx"].metrics for master in masters]
    for name in order:
        if name in indices:
            continue
        text = [m[name][0] for m in metrics[:8]]
        shift = [m[name][0] - w for m, w in zip(metrics[8:], text, strict=True)]
        deltas = [w - text[0] for w in text[1:]] + [shift[0]] + [s - shift[0] for s in shift[1:]]
        indices[name] = builder.storeDeltas(deltas)
    table.VarStore = builder.finish()
    table.AdvWidthMap = buildVarIdxMap([indices[g] for g in order], order)


def sync_advances(font, regular_path=None):
    """Mirror HVAR in the gvar phantom points after rebasing the outlines."""
    table = font["HVAR"].table
    regions = [r.get_support(font["fvar"].axes) for r in table.VarStore.VarRegionList.Region]
    for gid, name in enumerate(font.getGlyphOrder()):
        index = table.AdvWidthMap.mapping[name] if table.AdvWidthMap else gid
        if index == NO_VARIATION_INDEX:
            continue
        data = table.VarStore.VarData[index >> 16]
        values = data.Item[index & 0xFFFF]
        deltas = [(regions[i], d) for i, d in zip(data.VarRegionIndex, values, strict=True) if d]
        if not any("wght" in axes for axes, _ in deltas):
            continue
        layers = font["gvar"].variations[name]
        if deltas == [(v.axes, _advance(v)) for v in layers if _advance(v)]:
            continue
        # Keep every left phantom on its original support and move only the
        # right-minus-left distance to the HVAR supports.
        for layer in layers:
            if _advance(layer):
                left, right = layer.coordinates[-4:-2]
                layer.coordinates[-3] = ((left or (0, 0))[0], (right or (0, 0))[1])
        for axes, delta in deltas:
            layer = next((v for v in layers if v.axes == axes), None)
            if layer is None:
                layer = TupleVariation(axes, [None] * (len(layers[0].coordinates) - 4) + [(0, 0)] * 4)
                layers.append(layer)
            x, y = layer.coordinates[-3] or (0, 0)
            layer.coordinates[-3] = (x + delta, y)
        layers[:] = [v for v in layers if any(p not in (None, (0, 0)) for p in v.coordinates)]
    if regular_path is not None:
        with TTFont(regular_path) as regular:
            _align_curve(font, regular)


def _align_curve(font, regular):
    """Keep named weights aligned in both F2DOT14 and 16.16 rasterizers."""
    grid = 1 << 14
    curve = font["avar"].segments["wght"]
    old = sorted(regular["avar"].segments["wght"].values())
    new = sorted(v for k, v in curve.items() if k >= 0)
    bridge = dict(zip(old, new, strict=True))

    def target(x):
        location = regular.normalizeLocation({"wght": 100 + x * 700 / grid})
        return grid * piecewiseLinearMap(location["wght"], bridge)

    def knots(start, direction):
        # Search within half a CSS weight of the nominal input. Both
        # endpoints must be within one F2DOT14 step of the target curve.
        for offset in range(grid // (2 * 700)):
            pos = start + direction * offset
            value = target(pos)
            for quantized in (floor(value), ceil(value)):
                yield pos, quantized, abs(value - quantized)

    # An interior weight no longer lands exactly on the input grid once
    # the default moves to Thin. Bracket it by a short linear segment when
    # a single knot cannot preserve both rounding conventions.
    out = {-1: -1, 0: 0, 1: 1}
    for i, k in enumerate(sorted(x for x in curve if 0 < x < 1), 1):
        x = i * grid / 7
        y = target(x)
        choices = []
        for left, right in product(knots(floor(x), -1), knots(ceil(x), 1)):
            a, u, lo = left
            b, v, hi = right
            slope = (v - u) / (b - a)
            if slope <= 0 or round(u + (k * grid - a) * slope) != curve[k] * grid:
                continue
            # 16.16 has four times the resolution of the stored 2.14 grid.
            if round(4 * u + (round(4 * x) - 4 * a) * slope) != round(4 * y):
                continue
            error = abs(u + (x - a) * slope - y)
            choices.append((error, max(lo, hi), b - a, a, u, b, v))
        if not choices:
            out[k] = curve[k]
            continue
        _, _, _, a, u, b, v = min(choices)
        out[a / grid], out[b / grid] = u / grid, v / grid
        # Return to the original Thin curve on both sides before the
        # next integer CSS weight. Otherwise a fractional shift at the
        # knot affects interpolation all the way to the next master.
        for edge, direction in ((a, -1), (b, 1)):
            anchors = []
            for distance in range(2, grid // 700):
                pos = edge + direction * distance
                if abs(pos - x) >= grid / 700:
                    break
                value = piecewiseLinearMap(pos / grid, curve) * grid
                anchors.append((abs(value - round(value)), pos, round(value)))
            _, pos, value = min(anchors)
            out[pos / grid] = value / grid
    if [out[x] for x in sorted(out)] != sorted(out.values()):
        raise ValueError("Non-monotone Thin weight mapping")
    font["avar"].segments["wght"] = out

"""Fit avar v1 to both continuous Inter coordinates and HarfBuzz's F2DOT14 output."""

from copy import deepcopy
from io import BytesIO
from math import ceil, floor
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from font.build import INTER_VARIABLE, INTER_VARIABLE_EDGE_WEIGHTS

# avar fixes the end points. Leave room for the remapped CSS extremes.
LATIN_BOUNDS = (99.375, 400, 801)
GRID = 1 << 14


def inter_weight(weight):
    thin = INTER_VARIABLE_EDGE_WEIGHTS["Thin"]["wght"]
    bold = INTER_VARIABLE_EDGE_WEIGHTS["ExtraBold"]["wght"]
    if weight < 200:
        return thin + (weight - 100) * (200 - thin) / 100
    if weight > 700:
        return 700 + (weight - 700) * (bold - 700) / 100
    return weight


def _brackets(inter, weight, peak):
    """Rank short, rising segments on the integer grid around a CSS weight."""
    low, default, high = LATIN_BOUNDS
    scale = default - low if weight < default else high - default
    x = (weight - default) * GRID / scale

    def target(w):
        return inter.normalizeLocation({"wght": inter_weight(w)})["wght"] * GRID

    # Adjacent integer weights are at least 40 grid units apart. The two
    # knots are local to this weight and cannot affect its neighbours.
    left, right = floor(x), ceil(x)
    y = target(weight)
    samples = {i: target(default + i * scale / GRID) for i in range(left - 5, right + 6)}
    choices = []
    for a in range(left - 5, left + 1):
        for b in range(right, right + 6):
            for u in {floor(samples[a]), ceil(samples[a])}:
                for v in {floor(samples[b]), ceil(samples[b])}:
                    if u >= v:
                        continue
                    error = abs(u + (v - u) * (x - a) / (b - a) - y)
                    # Favour the requested integer, but bound fractional error
                    # too: neither knot is more than one unit from the curve.
                    score = 4 * error + max(abs(u - samples[a]), abs(v - samples[b]))
                    choices.append((score, b - a, a, u, b, v))
    for _, _, a, u, b, v in sorted(choices):
        yield {a / GRID: u / GRID, b / GRID: v / GRID}
    # Exact fixed-point fallback for an unrepresentable sloped segment.
    yield {left / GRID: peak, right / GRID: peak}


def weight_map():
    """Batch-test the serialized knots with the same engine used for shaping."""
    source = hb.Font(hb.Face(Path(INTER_VARIABLE).read_bytes()))
    peaks = {}
    for weight in range(100, 801):
        source.set_variations({"wght": inter_weight(weight)})
        peaks[weight] = source.get_var_coords_normalized()[1]

    with TTFont(INTER_VARIABLE) as inter:
        probe = TTFont(recalcTimestamp=False)
        for tag in ("head", "maxp", "fvar", "avar"):
            probe[tag] = deepcopy(inter[tag])
        axis = probe["fvar"].axes[1]
        if axis.axisTag != "wght" or probe["avar"].majorVersion != 1:
            raise ValueError("Expected Inter 4.1 weight axis and avar v1")
        axis.minValue, axis.defaultValue, axis.maxValue = LATIN_BOUNDS
        mapping = {-1: -1, 0: 0, 1: 1}
        pending = {w: _brackets(inter, w, y) for w, y in peaks.items() if w != 400}
        while pending:
            trial = {}
            for w, candidates in pending.items():
                pair = next(candidates, None)
                if not pair:
                    raise ValueError(f"Cannot fit Inter weight {w}")
                trial[w] = pair
            segments = mapping.copy()
            for pair in trial.values():
                segments.update(pair)
            probe["avar"].segments["wght"] = segments
            data = BytesIO()
            probe.save(data)
            fitted = hb.Font(hb.Face(data.getvalue()))
            for w, pair in trial.items():
                fitted.set_variations({"wght": w})
                if fitted.get_var_coords_normalized()[1] == peaks[w]:
                    mapping.update(pair)
                    del pending[w]

    if [mapping[x] for x in sorted(mapping)] != sorted(mapping.values()):
        raise ValueError("Non-monotone Inter weight mapping")
    return mapping, peaks

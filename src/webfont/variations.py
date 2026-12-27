"""Re-encode the weight-only part of two-axis gvar deltas for better WOFF2 compression."""

from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.iup import iup_delta

MAX_RESIDUAL = 3  # font units per outline coordinate at 2048 UPM


# Only handle the nested tents produced by our eight weight positions.
# On either side, each tent peaks farther from the default, and all taper
# towards the same endpoint. Positions come from the serialized F2DOT14 data.
def _matches_side(layers, end):
    previous = 0
    for layer in layers:
        if set(layer.axes) != {"wght"}:
            return False
        start, peak, stop = layer.axes["wght"]
        if (start, stop) != (min(previous, end), max(previous, end)):
            return False
        if not previous / end < peak / end <= 1:
            return False
        previous = peak
    return previous == end


def _rebase_side(layers, *, linear_only=False):
    """Return the linear endpoint motion and the smaller residual tents."""
    end = layers[-1].axes["wght"][1]
    endpoint = layers[-1].coordinates[:-4]
    errors = [(0.0, 0.0)] * len(endpoint)
    previous = 0.0
    residuals = []
    for layer in layers:
        position = layer.axes["wght"][1] / end
        # The earlier tents and their accumulated error all decay by this
        # ratio between peaks. Subtract only the new part of the ramp.
        decay = (1 - position) / (1 - previous)
        factor = position - previous * decay
        coords = []
        for i, ((x, y), (dx, dy)) in enumerate(zip(layer.coordinates[:-4], endpoint, strict=True)):
            ex, ey = errors[i]
            x = (x + ex * decay) - dx * factor
            y = (y + ey * decay) - dy * factor
            # Test the accumulated, unrounded displacement at every peak.
            # Between peaks both outlines are piecewise linear.
            if linear_only:
                if abs(x) > MAX_RESIDUAL or abs(y) > MAX_RESIDUAL:
                    return None
                errors[i] = (x, y)
                continue
            # Fallback keeps each peak within half a unit of the input.
            rx, ry = round(x), round(y)
            errors[i] = (x - rx, y - ry)
            coords.append((rx, ry))
        previous = position

        # Keep all four metric phantom points on their original supports.
        phantom = layer.coordinates[-4:]
        if any(p != (0, 0) for p in coords):
            residuals.append(TupleVariation(layer.axes, coords + phantom))
        elif any(p != (0, 0) for p in phantom):
            sparse = [None] * len(endpoint) + [p if p != (0, 0) else None for p in phantom]
            residuals.append(TupleVariation(layer.axes, sparse))

    ramp = []
    if any(p != (0, 0) for p in endpoint):
        support = {"wght": (min(0, end), end, max(0, end))}
        ramp.append(TupleVariation(support, endpoint + [(0, 0)] * 4))
    return residuals, ramp


def rebase_variations(font, *, preserve=frozenset(), linearize=True, bounds=(-1, 1)):
    """Re-encode dense outlines, retaining all corrections when linearize is false."""
    glyf = font["glyf"]
    variations = font["gvar"].variations
    for name in font.getGlyphOrder():
        if name in preserve:
            continue
        # Each tuple contributes additively. Only the pure weight tuples
        # have the original nested supports. Keep the optical size and
        # cross-axis corrections intact, including their phantom points.
        layers = [layer for layer in variations[name] if "opsz" not in layer.axes]
        if len(layers) != 7 or glyf[name].isComposite():
            continue
        if any(None in layer.coordinates for layer in layers):
            continue
        if _matches_side(layers, 1):
            sides = (layers,)  # Thin is the minimum, so there is only one ramp.
        elif _matches_side(layers[:3], bounds[0]) and _matches_side(layers[3:], bounds[1]):
            sides = (layers[:3], layers[3:])
        else:
            continue
        # Either simplify the whole glyph or retain corrections on every side.
        encoded = [_rebase_side(side, linear_only=True) for side in sides] if linearize else []
        if not encoded or None in encoded:
            encoded = [_rebase_side(side) for side in sides]
        residuals = [layer for corrections, _ in encoded for layer in corrections]
        ramps = [layer for _, ramp in encoded for layer in ramp]
        optical = [layer for layer in variations[name] if "opsz" in layer.axes]
        variations[name] = residuals + ramps + optical


def compact_metrics(font):
    """Give metric-only tuples one shared set of four explicit phantom points."""
    for variations in font["gvar"].variations.values():
        for layer in variations:
            coords = layer.coordinates
            if not coords or any(p not in (None, (0, 0)) for p in coords[:-4]):
                continue
            # IUP infers zero on untouched contours and on omitted phantoms.
            # Leave all nonzero metrics on their original axis supports.
            layer.coordinates = [None] * (len(coords) - 4) + [p or (0, 0) for p in coords[-4:]]


def _exact_iup(layer, coords, ends):
    original = layer.coordinates
    if None in original:
        return False
    layer.optimize(coords, ends, tolerance=0)
    if None not in layer.coordinates:
        return False
    # Keep the four phantom points explicit, including zeros. Reconstruct
    # every omitted point before allowing a sparse tuple into the font.
    layer.coordinates[-4:] = original[-4:]
    if iup_delta(layer.coordinates, coords, ends) != original:
        layer.coordinates = original
        return False
    return True


def optimize_outlines(font):
    """Never let the size of a neighbouring glyph choose a different curve."""
    glyphs = font["glyf"]
    for name, layers in font["gvar"].variations.items():
        glyph = glyphs[name]
        if not layers or glyph.numberOfContours <= 0:
            continue
        # Apply the same lossless rule even to substitutions. A kana ligature
        # can also be reachable as an encoded square or a vertical alternate.
        coords = list(glyph.coordinates) + [(0, 0)] * 4
        for layer in layers:
            _exact_iup(layer, coords, glyph.endPtsOfContours)

"""Bounded compression of simple Han and discretionary ligature outlines."""

from io import BytesIO

from fontTools import subset
from fontTools.unicodedata import category, script
from fontTools.varLib.iup import iup_delta

GRID = 4  # 2048 UPM. Each endpoint moves by at most two units per coordinate.
_ENDPOINTS = ((-1, -1, 0), (0, 1, 1))


def _candidates(font):
    """Exclude shared outlines, components, radicals, marks and non-letters."""
    glyphs = font["glyf"]
    eligible, excluded = set(), set()
    for cp, name in font.getBestCmap().items():
        char = chr(cp)
        if script(char) == "Hani" and category(char) == "Lo":
            eligible.add(name)
        else:
            excluded.add(name)
    if not eligible:
        return
    for name in font.getGlyphOrder():
        glyph = glyphs[name]
        if glyph.isComposite():
            excluded.update(component.glyphName for component in glyph.components)
    for name in sorted(eligible - excluded):
        if glyphs[name].numberOfContours > 0:
            yield name


def _ramps(layers):
    # rebase_variations has already separated metric-only tuples. Only
    # accept glyphs with one dense outline ramp on each side of Regular.
    moving = [v for v in layers if any(p not in (None, (0, 0)) for p in v.coordinates[:-4])]
    if len(moving) != 2:
        return ()
    for layer, support in zip(moving, _ENDPOINTS, strict=True):
        if layer.axes != {"wght": support} or None in layer.coordinates:
            return ()
    return moving


def _quantize(layer, grid=GRID):
    # Round ties to even, symmetrically for negative and positive deltas.
    layer.coordinates[:-4] = [
        (grid * round(x / grid), grid * round(y / grid))
        for x, y in layer.coordinates[:-4]
    ]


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


def _encode(font, options):
    stream = BytesIO()
    subset.save_font(font, stream, options)
    return stream.getvalue()


def encode_kanji_subset(font, options, *, discretionary=frozenset()):
    """Choose by final WOFF2 bytes. Ties prefer the less modified encoding."""
    original = _encode(font, options)
    targets = {}
    # The kana subset also contains large optional ligatures. Only round
    # their two linear ramps, and only by one unit. All outlines reachable
    # without dlig, including vertical forms and components, are protected.
    for name in sorted(set(_candidates(font)) | discretionary):
        if font["glyf"][name].numberOfContours <= 0:
            continue
        layers = font["gvar"].variations[name]
        ramps = _ramps(layers)
        if ramps:
            for layer in ramps:
                _quantize(layer, 2 if name in discretionary else GRID)
            targets[name] = layers
    if not targets:
        return original

    quantized = _encode(font, options)
    best = min(original, quantized, key=len)
    changed = False
    for name, layers in targets.items():
        glyph = font["glyf"][name]
        # IUP treats each phantom point as a separate one-point contour.
        coords = list(glyph.coordinates) + [(0, 0)] * 4
        for layer in layers:
            if _exact_iup(layer, coords, glyph.endPtsOfContours):
                changed = True
    if changed:
        best = min(best, _encode(font, options), key=len)
    return best

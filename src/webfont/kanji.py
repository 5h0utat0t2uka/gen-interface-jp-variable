"""Choose one outline encoding per source glyph, independent of CSS partitions."""

from fontTools.unicodedata import category, script
from fontTools.varLib.iup import iup_delta

GRID = 4  # 2048 UPM. Each endpoint moves by at most two units per coordinate.
_ENDPOINTS = ((-1, -1, 0), (0, 1, 1))


def han_candidates(font):
    """Classify the complete mapped source, before any aliases are removed."""
    glyphs = font["glyf"]
    eligible, excluded = set(), set()
    for cp, name in font.getBestCmap().items():
        char = chr(cp)
        if script(char) == "Hani" and category(char) == "Lo":
            eligible.add(name)
        else:
            excluded.add(name)
    # A component can be used by a composite in a different CSS range.
    # Read the component names without expanding every simple outline.
    for name, glyph in glyphs.glyphs.items():
        if glyph.isComposite():
            excluded.add(name)
            excluded.update(glyph.getComponentNames(glyphs))
    return frozenset(eligible - excluded)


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


def _quantize(layer):
    # Round ties to even, symmetrically for negative and positive deltas.
    layer.coordinates[:-4] = [
        (GRID * round(x / GRID), GRID * round(y / GRID))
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


def optimize_outlines(font, candidates):
    """Never let the size of a neighbouring glyph choose a different curve."""
    glyphs = font["glyf"]
    for name, layers in font["gvar"].variations.items():
        glyph = glyphs[name]
        if not layers or glyph.numberOfContours <= 0:
            continue
        if name in candidates:
            for layer in _ramps(layers):
                _quantize(layer)
        # Apply the same lossless rule even to substitutions. A kana ligature
        # can also be reachable as an encoded square or a vertical alternate.
        coords = list(glyph.coordinates) + [(0, 0)] * 4
        for layer in layers:
            _exact_iup(layer, coords, glyph.endPtsOfContours)

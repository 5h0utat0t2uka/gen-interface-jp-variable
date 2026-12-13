"""Check advances and Japanese pair positioning against the unsplit variable TTF."""

from io import BytesIO
from itertools import product

import uharfbuzz as hb

from font.build import WEIGHTS
from webfont.strategy import KANA_PUNCTUATION

# Include an interpolated instance in addition to all eight masters.
_WEIGHTS = [weight for weight, _, _ in WEIGHTS] + [450]
_FEATURES = ({"kern": True}, {"kern": True, "ss09": True}, {"kern": True, "halt": True})


def _positions(font, text, features):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    buffer.language = "ja"
    hb.shape(font, buffer, features)
    # Subsetting renumbers glyphs, so compare positions rather than glyph IDs.
    return [(p.x_advance, p.x_offset, p.y_offset) for p in buffer.glyph_positions]


def check_metrics(source, subset, points):
    """Compare the CSS-assigned characters, ignoring any extra BiDi mirrors."""
    data = BytesIO()
    # HarfBuzz needs the decompressed SFNT.
    flavor = subset.flavor
    try:
        subset.flavor = None
        subset.save(data)
    finally:
        subset.flavor = flavor
    web = hb.Font(hb.Face(data.getvalue()))
    kana = sorted(KANA_PUNCTUATION.intersection(points))
    if kana and set(kana) != KANA_PUNCTUATION.intersection(source.face.unicodes):
        raise ValueError("Kana and Japanese punctuation must share one subset")

    for weight in _WEIGHTS:
        source.set_variations({"wght": weight})
        web.set_variations({"wght": weight})
        for cp in points:
            expected = source.get_glyph_h_advance(source.get_nominal_glyph(cp))
            actual = web.get_glyph_h_advance(web.get_nominal_glyph(cp))
            if actual != expected:
                raise ValueError(f"Advance mismatch U+{cp:04X} at {weight}: {expected} != {actual}")

        for left, right in product(kana, repeat=2):
            text = chr(left) + chr(right)
            for features in _FEATURES:
                expected = _positions(source, text, features)
                actual = _positions(web, text, features)
                if actual != expected:
                    raise ValueError(
                        f"Position mismatch U+{left:04X} U+{right:04X} at {weight} "
                        f"with {features}: {expected} != {actual}"
                    )

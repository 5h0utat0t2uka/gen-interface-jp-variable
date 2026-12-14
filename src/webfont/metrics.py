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


def check_metrics(source, subset, points, *, lite=False):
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
            src_gid = source.get_nominal_glyph(cp)
            web_gid = web.get_nominal_glyph(cp)
            expected = source.get_glyph_h_advance(src_gid)
            actual = web.get_glyph_h_advance(web_gid)
            if actual != expected:
                raise ValueError(f"Advance mismatch U+{cp:04X} at {weight}: {expected} != {actual}")
            if not lite and source.get_glyph_v_advance(src_gid) != web.get_glyph_v_advance(web_gid):
                raise ValueError(f"Vertical advance mismatch U+{cp:04X} at {weight}")

        # A discretionary ligature can span more than two characters.
        for text in ("キロメートル", "アパート"):
            if all(ord(c) in kana for c in text):
                expected = _positions(source, text, {"dlig": not lite})
                if expected != _positions(web, text, {"dlig": True}):
                    raise ValueError(f"Ligature mismatch for {text} at {weight}")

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

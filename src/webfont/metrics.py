"""Check advances and Latin and Japanese positioning against the unsplit TTFs."""

from io import BytesIO
from itertools import product

import uharfbuzz as hb

from font.build import WEIGHTS
from variable.build import DISPLAY, TEXT
from webfont.strategy import KANA_PUNCTUATION, LATIN

# Check intermediate weights on both sides of the default, including the
# Latin hinting regression case at 675.
_WEIGHTS = [weight for weight, _, _ in WEIGHTS] + [175, 450, 675]
_KANA_FEATURES = ({"kern": True}, {"kern": True, "ss09": True}, {"kern": True, "halt": True})
_LATIN_FEATURES = (
    {"kern": True}, {"kern": False}, {"kern": True, "tnum": True},
    {"kern": True, "fwid": True}, {"kern": True, "hwid": True},
)


def _check_regular(source, web, src_gid, web_gid, cp, location):
    from fontTools.pens.recordingPen import RecordingPen

    before, after = RecordingPen(), RecordingPen()
    source.draw_glyph_with_pen(src_gid, before)
    web.draw_glyph_with_pen(web_gid, after)
    if before.value != after.value:
        raise ValueError(f"Regular outline mismatch U+{cp:04X} at {location}")


def _positions(font, text, features):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    buffer.language = "ja"
    hb.shape(font, buffer, features)
    # Subsetting renumbers glyphs, so compare positions rather than glyph IDs.
    return [(p.x_advance, p.y_advance, p.x_offset, p.y_offset) for p in buffer.glyph_positions]


def check_metrics(source, subset, points, *, lite=False, desktop=None):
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
    latin = sorted(LATIN.intersection(points))
    if latin and set(latin) != LATIN.intersection(source.face.unicodes):
        raise ValueError("Latin letters, digits, spaces and punctuation must share one subset")

    for weight, size in product(_WEIGHTS, (TEXT, (TEXT + DISPLAY) / 2, DISPLAY)):
        location = {"wght": weight, "opsz": size}
        source.set_variations(location)
        web.set_variations(location)
        if desktop is not None:
            desktop.set_variations(location)
        for cp in points:
            src_gid = source.get_nominal_glyph(cp)
            web_gid = web.get_nominal_glyph(cp)
            expected = source.get_glyph_h_advance(src_gid)
            actual = web.get_glyph_h_advance(web_gid)
            if actual != expected:
                raise ValueError(f"Advance mismatch U+{cp:04X} at {location}: {expected} != {actual}")
            # Subsetting must be exact against its own source. The change of
            # design coordinates can move integer rounding by one font unit.
            if desktop is not None:
                if weight == 400:
                    _check_regular(source, web, src_gid, web_gid, cp, location)
                gid = desktop.get_nominal_glyph(cp)
                if abs(desktop.get_glyph_h_advance(gid) - actual) > 1:
                    raise ValueError(f"Desktop advance mismatch U+{cp:04X} at {location}")
                if not lite and desktop.get_glyph_v_advance(gid) != web.get_glyph_v_advance(web_gid):
                    raise ValueError(f"Desktop vertical advance mismatch U+{cp:04X} at {location}")
            if not lite and source.get_glyph_v_advance(src_gid) != web.get_glyph_v_advance(web_gid):
                raise ValueError(f"Vertical advance mismatch U+{cp:04X} at {location}")

        # Guard Latin pair adjustments as well as individual advances.
        for text in ("AVATAR To", "0123456789 50% OFF"):
            if all(ord(c) in points for c in text):
                features = {"kern": True}
                if _positions(source, text, features) != _positions(web, text, features):
                    raise ValueError(f"Latin position mismatch for {text} at {location}")

        # A discretionary ligature can span more than two characters.
        for text in ("キロメートル", "アパート"):
            if all(ord(c) in kana for c in text):
                expected = _positions(source, text, {"dlig": not lite})
                if expected != _positions(web, text, {"dlig": True}):
                    raise ValueError(f"Ligature mismatch for {text} at {location}")

        for group, settings in ((kana, _KANA_FEATURES), (latin, _LATIN_FEATURES)):
            for left, right in product(group, repeat=2):
                text = chr(left) + chr(right)
                for features in settings:
                    expected = _positions(source, text, features)
                    actual = _positions(web, text, features)
                    if actual != expected:
                        raise ValueError(
                            f"Position mismatch U+{left:04X} U+{right:04X} at {location} "
                            f"with {features}: {expected} != {actual}"
                        )

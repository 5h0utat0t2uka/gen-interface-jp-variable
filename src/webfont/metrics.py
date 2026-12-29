"""Check advances and Latin and Japanese positioning against the unsplit TTFs."""

from io import BytesIO
from itertools import product
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.recordingPen import RecordingPen

from font.build import INTER_VARIABLE, WEIGHTS
from variable.build import DISPLAY, MICRO, TEXT
from variable.variations import MAX_RESIDUAL
from webfont.calibrate import GRID, inter_weight
from webfont.coverage import COMBINING_MARKS, variation_sequences
from webfont.inter import QUOTE_ALIASES
from webfont.strategy import KANA_PUNCTUATION, LATIN, LATIN_MARKS

# Check intermediate weights on both sides of the default, including the
# Latin hinting regression case at 675.
_WEIGHTS = [weight for weight, _, _ in WEIGHTS] + [175, 450, 675]
_SIZES = (MICRO, (MICRO + TEXT) / 2, TEXT, (TEXT + DISPLAY) / 2, DISPLAY)
_KANA_FEATURES = ({"kern": True}, {"kern": True, "ss09": True}, {"kern": True, "halt": True})
_LATIN_FEATURES = (
    {"kern": True}, {"kern": False}, {"kern": True, "tnum": True},
    {"kern": True, "fwid": True}, {"kern": True, "hwid": True},
)


def _check_outline(source, web, src_gid, web_gid, cp, location, tolerance):
    before, after = _outline(source, src_gid), _outline(web, web_gid)
    if before == after:
        return
    if tolerance and len(before) == len(after) and all(
        op == other and len(a) == len(b) and all(
            abs(x - u) <= tolerance and abs(y - v) <= tolerance
            for (x, y), (u, v) in zip(a, b)
        )
        for (op, a), (other, b) in zip(before, after)
    ):
        return
    label = "Regular" if location["wght"] == 400 else "Endpoint"
    raise ValueError(f"{label} outline mismatch U+{cp:04X} at {location}")


def _positions(font, text, features, *, vertical=False):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    if vertical:
        buffer.direction = "ttb"
        buffer.script = "hani"
    buffer.language = "ja"
    hb.shape(font, buffer, features)
    # Subsetting renumbers glyphs, so compare positions rather than glyph IDs.
    return [(p.x_advance, p.y_advance, p.x_offset, p.y_offset) for p in buffer.glyph_positions]


def _web_font(subset):
    data = BytesIO()
    # HarfBuzz needs the decompressed SFNT.
    flavor = subset.flavor
    try:
        subset.flavor = None
        subset.save(data)
    finally:
        subset.flavor = flavor
    return hb.Font(hb.Face(data.getvalue()))


def check_metrics(source, subset, points, *, lite=False, desktop=None):
    """Compare the CSS-assigned characters, ignoring any extra BiDi mirrors."""
    web = _web_font(subset)
    # Regular is interpolated on the Thin ramp. Both endpoints must stay exact.
    thin = any(a.tag == "wght" and a.default_value == 100 for a in source.face.axis_infos)
    tolerances = {100: 0, 400: MAX_RESIDUAL, 800: 0} if thin else {400: 0}
    variants = []
    for (cp, selector), glyph in variation_sequences(subset).items():
        before = source.get_variation_glyph(cp, selector)
        after = web.get_variation_glyph(cp, selector)
        expected = subset.getGlyphID(glyph or subset.getBestCmap()[cp])
        if before is None or after != expected:
            raise ValueError(f"Variation glyph mismatch U+{cp:04X} U+{selector:04X}")
        if glyph:
            variants.append((cp, before, after))
    kana = sorted(KANA_PUNCTUATION.intersection(points))
    if kana and set(kana) != KANA_PUNCTUATION.intersection(source.face.unicodes):
        raise ValueError("Kana and Japanese punctuation must share one subset")
    latin = sorted(LATIN.intersection(points))
    if latin and set(latin) != LATIN.intersection(source.face.unicodes):
        raise ValueError("Latin letters, digits, spaces and punctuation must share one subset")

    for weight, size in product(_WEIGHTS, _SIZES):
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
            if weight in tolerances:
                _check_outline(source, web, src_gid, web_gid, cp, location, tolerances[weight])
            # Only the desktop comparison permits one unit of advance rounding.
            if desktop is not None:
                gid = desktop.get_nominal_glyph(cp)
                if abs(desktop.get_glyph_h_advance(gid) - actual) > 1:
                    raise ValueError(f"Desktop advance mismatch U+{cp:04X} at {location}")
                if not lite and desktop.get_glyph_v_advance(gid) != web.get_glyph_v_advance(web_gid):
                    raise ValueError(f"Desktop vertical advance mismatch U+{cp:04X} at {location}")
            if not lite and source.get_glyph_v_advance(src_gid) != web.get_glyph_v_advance(web_gid):
                raise ValueError(f"Vertical advance mismatch U+{cp:04X} at {location}")

        for cp, before, after in variants:
            if source.get_glyph_h_advance(before) != web.get_glyph_h_advance(after):
                raise ValueError(f"Variation advance mismatch U+{cp:04X} at {location}")
            if not lite and source.get_glyph_v_advance(before) != web.get_glyph_v_advance(after):
                raise ValueError(f"Vertical variation advance mismatch U+{cp:04X} at {location}")
            if weight in tolerances:
                _check_outline(source, web, before, after, cp, location, tolerances[weight])

        if not lite:
            for cp in COMBINING_MARKS.intersection(points):
                features = {"vert": True, "vrt2": True}
                before = _positions(source, chr(cp), features, vertical=True)
                if before != _positions(web, chr(cp), features, vertical=True):
                    raise ValueError(f"Vertical mark mismatch U+{cp:04X} at {location}")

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


def _outline(font, glyph):
    pen = RecordingPen()
    font.draw_glyph_with_pen(glyph, pen)
    return pen.value


def _width_match(expected, actual):
    # Width substitutions can mix refitted Japanese alternates and native
    # Inter figures. Only horizontal rounding against the desktop is allowed.
    return len(expected) == len(actual) and all(
        a[1:] == b[1:] and abs(a[0] - b[0]) <= 1 for a, b in zip(expected, actual)
    )


def check_latin(desktop, subset, points, *, lite=False):
    """Compare the decoded web font to the original Inter at every CSS weight."""
    if set(points) != LATIN or subset["avar"].majorVersion != 1:
        raise ValueError("Unexpected Latin character set or avar version")
    cmap = subset.getBestCmap()
    if any(cmap.get(alias) != cmap[quote] for alias, quote in QUOTE_ALIASES.items()):
        raise ValueError("Missing quotation mark aliases in Latin WOFF2")
    web = _web_font(subset)
    inter = hb.Font(hb.Face(Path(INTER_VARIABLE).read_bytes()))
    # Fractional CSS weights can occur during animations. Check the actual
    # serialized avar map, not just the model that generated it.
    for step in range(100 * 16, 800 * 16):
        w = step / 16
        inter.set_variations({"wght": inter_weight(w)})
        web.set_variations({"wght": w})
        if abs(web.get_var_coords_normalized()[0] - inter.get_var_coords_normalized()[1]) > 1 / GRID:
            raise ValueError(f"Fractional Inter axis mismatch at {w}")
    glyphs = [(cp, inter.get_nominal_glyph(cp), web.get_nominal_glyph(cp),
               desktop.get_nominal_glyph(cp)) for cp in points]
    for w, size in product(range(100, 801), _SIZES):
        location = {"wght": w, "opsz": size}
        inter.set_variations({"wght": inter_weight(w), "opsz": size})
        web.set_variations(location)
        desktop.set_variations(location)
        # Native Inter stops at Text. Below it only Japanese alternates vary.
        weight, optical, punctuation = web.get_var_coords_normalized()
        if punctuation != 0 or [weight, max(0, optical)] != inter.get_var_coords_normalized()[::-1]:
            raise ValueError(f"Inter axis mismatch at {location}")
        for cp, src, dst, original in glyphs:
            if web.get_glyph_h_advance(dst) != inter.get_glyph_h_advance(src):
                raise ValueError(f"Inter advance mismatch U+{cp:04X} at {location}")
            if _outline(web, dst) != _outline(inter, src):
                raise ValueError(f"Inter outline mismatch U+{cp:04X} at {location}")
            if not lite and web.get_glyph_v_advance(dst) != desktop.get_glyph_v_advance(original):
                raise ValueError(f"Vertical advance mismatch U+{cp:04X} at {location}")

        for text in ("AVATAR To 0V 1y. A", "0123456789 50% OFF", "“Type” – ¥1,250", "x\u0323", "x\u0304\u0301"):
            for features in ({"kern": True}, {"kern": False}):
                if _positions(web, text, features) != _positions(inter, text, features):
                    raise ValueError(f"Inter position mismatch for {text} at {location}")

        if w not in _WEIGHTS:
            continue
        for left, right in product(sorted(set(points) - LATIN_MARKS), repeat=2):
            text = chr(left) + chr(right)
            for features in _LATIN_FEATURES:
                width = "fwid" in features or "hwid" in features
                expected = _positions(desktop if width else inter, text, features)
                actual = _positions(web, text, features)
                if actual != expected and not (width and _width_match(expected, actual)):
                    raise ValueError(f"Latin pair mismatch {text!r} at {location} with {features}")
    print(f"Checked Inter outlines, advances and kerning at 701 weights × {len(_SIZES)} optical sizes")

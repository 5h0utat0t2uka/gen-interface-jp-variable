"""Check Micro spacing, merged layout and all Text and Display masters."""
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from font import build as base
from variable.build import FILE, MICRO, TEXT, THIN_FILE
from variable.punctuation import PUNCTUATION_AXIS, position_values
from webfont.calibrate import inter_weight
from webfont.metrics import _positions


def _cluster(font, text, direction, **features):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    buf.direction, buf.language = direction, "ja"
    if direction == "ttb":
        buf.script = "hani"
    hb.shape(font, buf, features)
    return [(g.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset)
            for g, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)]


def check_layout(font):
    """Check each default instance independently of masters made by the same baker."""
    weight = font.face.axis_infos[0].default_value
    font.set_variations({"wght": weight, "opsz": TEXT})
    inter = hb.Font(hb.Face(Path(base.INTER_VARIABLE).read_bytes()))
    inter.set_variations({"wght": inter_weight(weight), "opsz": TEXT})
    for text in ("x\u0323", "x\u0304\u0301"):
        if _positions(font, text, {}) != _positions(inter, text, {}):
            raise ValueError(f"Combining mark positions differ from Inter for {text!r}")

    for direction in ("ltr", "ttb"):
        for sequence, composed in (("う\u3099", "ゔ"), ("ハ\u309a", "パ")):
            if _cluster(font, sequence, direction) != _cluster(font, composed, direction):
                raise ValueError(f"Kana composition mismatch for {sequence!r} in {direction}")
        # No precomposed Unicode equivalent. This one requires the GSUB ccmp lookup.
        pair = _cluster(font, "か\u309a", direction)
        if len(pair) != 1 or not pair[0][0] or pair == _cluster(font, "か", direction):
            raise ValueError(f"Missing kana ccmp substitution in {direction}")

    origins = {font.get_glyph_v_origin(font.get_nominal_glyph(ord(c)))[1] for c in "Axg"}
    if len(origins) != 1:
        raise ValueError(f"Inconsistent vertical Latin origins: {origins}")

    # ss09 substitutes a composite, vhal positions the original. Compare actual ink.
    def dot(**features):
        (gid, _, advance, _, offset), = _cluster(font, "\u2027", "ttb", **features)
        return advance, offset + font.get_glyph_extents(gid).y_bearing

    if dot(ss09=True) != dot(vhal=True) or dot(vhal=True) == dot():
        raise ValueError("U+2027 vertical ss09 and vhal must give the same adjusted position")


def check_micro(font):
    """Check real alternate and composition paths that share no encoded glyph."""
    samples = {"日": 27, "　": 27, "か": 40, "。": 40, "か\u309a": 27, "A": 0, "〰": 0, "…": 0}
    for weight in (100, 400, 800):
        for text, extra in samples.items():
            def metrics(size):
                font.set_variations({"wght": weight, "opsz": size})
                (gid, advance, _, _, _), = _cluster(font, text, "ltr", ss09=True)
                return gid, advance, font.get_glyph_v_advance(gid)

            gid, width, height = metrics(TEXT)
            if not gid or metrics(MICRO) != (gid, width + extra, height):
                raise ValueError(f"Micro spacing mismatch for {text!r} at weight {weight}")


def check_master(variable, path, location):
    static = hb.Font(hb.Face(path.read_bytes()))
    variable.set_variations(location)
    if static.face.unicodes != variable.face.unicodes:
        raise ValueError(f"Character set mismatch at {location}")
    # Fractional weight coordinates and integer deltas can round advances
    # at intermediate weights. Both endpoints must match exactly at Regular.
    tolerance = 0 if location["wght"] == 400 else 1
    # PNWD 83 bakes 34% of each static vhal adjustment into the default
    # vertical metrics. The two-axis comparison build keeps the full height.
    cuts = {}
    if any(a.tag == PUNCTUATION_AXIS for a in variable.face.axis_infos):
        with TTFont(path) as master:
            cuts = {master.getGlyphID(n): round(value.YAdvance * base.RUNTIME_PALT_BASE_SCALE)
                    for n, value in position_values(master, "vhal")[1].items()}
    for cp in static.face.unicodes:
        src = static.get_nominal_glyph(cp)
        dst = variable.get_nominal_glyph(cp)
        if abs(static.get_glyph_h_advance(src) - variable.get_glyph_h_advance(dst)) > tolerance:
            raise ValueError(f"Horizontal advance mismatch U+{cp:04X} at {location}")
        if static.get_glyph_v_advance(src) - cuts.get(src, 0) != variable.get_glyph_v_advance(dst):
            raise ValueError(f"Vertical advance mismatch U+{cp:04X} at {location}")

    for text in ("AVATAR To 0V 1y", "「ちょっと、キャット！」", "新作コレクション 2026"):
        for features in ({"kern": True}, {"ss09": True}, {"halt": True}):
            expected = _positions(static, text, features)
            actual = _positions(variable, text, features)
            if len(expected) != len(actual) or any(
                abs(a - b) > tolerance for left, right in zip(expected, actual) for a, b in zip(left, right)
            ):
                raise ValueError(f"Position mismatch for {text} at {location} with {features}")


def check_font(path):
    variable = hb.Font(hb.Face(path.read_bytes()))
    check_layout(variable)
    if variable.face.axis_infos[1].min_value == MICRO:
        check_micro(variable)
    for family in base.FAMILIES.values():
        for weight, style, _ in base.WEIGHTS:
            master = Path(base._final_ttf_path(family, style))
            check_master(variable, master, {"wght": weight, "opsz": family["interOpsz"]})
    print(f"Checked all text and Display masters against {path}")


if __name__ == "__main__":
    for directory in sys.argv[1:]:
        check_font(Path(directory) / FILE)
        thin = Path(directory) / THIN_FILE
        if thin.is_file():
            check_font(thin)

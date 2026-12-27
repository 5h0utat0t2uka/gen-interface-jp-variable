"""Compare both optical endpoints of the built TTFs with their static masters."""
import sys
from pathlib import Path

import uharfbuzz as hb

from font import build as base
from variable.build import FILE, THIN_FILE
from webfont.metrics import _positions


def check_master(variable, path, location):
    static = hb.Font(hb.Face(path.read_bytes()))
    variable.set_variations(location)
    if static.face.unicodes != variable.face.unicodes:
        raise ValueError(f"Character set mismatch at {location}")
    # Fractional weight coordinates and integer deltas can round advances
    # at intermediate weights. Both endpoints must match exactly at Regular.
    tolerance = 0 if location["wght"] == 400 else 1
    for cp in static.face.unicodes:
        src = static.get_nominal_glyph(cp)
        dst = variable.get_nominal_glyph(cp)
        if abs(static.get_glyph_h_advance(src) - variable.get_glyph_h_advance(dst)) > tolerance:
            raise ValueError(f"Horizontal advance mismatch U+{cp:04X} at {location}")
        if static.get_glyph_v_advance(src) != variable.get_glyph_v_advance(dst):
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

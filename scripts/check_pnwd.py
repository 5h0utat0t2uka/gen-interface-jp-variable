"""Exercise punctuation spacing in the actual TTF and both CSS-selected WOFF2 sets."""
import sys
from itertools import product
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from font.build import PALT_FEATURE_CHARS
from variable.build import FILE
from webfont.metrics import _web_font
from webfont.variable import plan

FIXED = "〒＃＄＆＊￥"
HORIZONTAL = set(PALT_FEATURE_CHARS) - set(FIXED)
VERTICAL = (HORIZONTAL - set("！？；＂＇＾｀")) | {"‧"}
SAMPLES = HORIZONTAL | set(FIXED + "A!日か…‧")
# Original 2048 UPM advances at the three optical knots, including Micro tracking.
WIDTHS = {8: 1698, 14: 1658, 32: 1572}
QUESTION_WIDTHS = {8: 1837, 14: 1797, 32: 1712}


def measure(font, char, *, vertical=False, **features):
    buf = hb.Buffer()
    buf.add_str(char)
    buf.direction, buf.script, buf.language = ("ttb" if vertical else "ltr"), "hani", "ja"
    hb.shape(font, buf, features)
    info, = buf.glyph_infos
    pos, = buf.glyph_positions
    if not info.codepoint:
        raise ValueError(f"Missing glyph for {char!r}")
    box = font.get_glyph_extents(info.codepoint)
    left = pos.x_offset + box.x_bearing
    if vertical:
        return -pos.y_advance, -pos.y_offset - box.y_bearing, left
    return pos.x_advance, left, box.width


def check(font, char, *, lite):
    vertical = not lite and (char in HORIZONTAL or char in VERTICAL)
    for weight, size in product((100, 400, 800), WIDTHS):
        location = {"wght": weight, "opsz": size}
        font.set_variations(location)
        original = measure(font, char)
        narrow = measure(font, char, ss09=True)
        if vertical:
            center = measure(font, char, vertical=True)[2]
            half_vertical = measure(font, char, vertical=True, ss09=True)
        for value in (50, 66.5, 83, 91.5, 100):
            font.set_variations({**location, "PNWD": value})
            actual = measure(font, char)
            label = f"{char!r} at wght={weight}, opsz={size}, PNWD={value}"
            if char in HORIZONTAL or char == "!":
                # fwid selects the Japanese fullwidth glyph inside the Latin subset.
                normal = QUESTION_WIDTHS[size] if char == "？" else WIDTHS[size]
                expected = {50: 1024, 66.5: (1024 + normal) / 2, 83: normal,
                            91.5: (normal + 2048) / 2, 100: 2048}[value]
                advance = measure(font, char, fwid=True)[0] if char == "!" else actual[0]
                if abs(advance - expected) > .5:
                    raise ValueError(f"Horizontal advance {advance} != {expected} for {label}")
            if char not in HORIZONTAL and actual != original:
                raise ValueError(f"PNWD moved an unrelated glyph: {label}")
            if char in HORIZONTAL:
                # GPOS and glyph edges round separately between knots.
                _, ink_left, ink_width = actual
                if value == 50 and (ink_left < 0 or ink_left + ink_width > 1024):
                    raise ValueError(f"Overhang at half width for {label}")
                width, left, _ = measure(font, char, halt=True)
                if (measure(font, char, ss09=True) != narrow
                        or abs(width - narrow[0]) > 1 or abs(left - narrow[1]) > 2):
                    raise ValueError(f"Horizontal half-width override failed for {label}")
            if not vertical:
                continue
            height, _, left = measure(font, char, vertical=True)
            if abs(left - center) > 1:
                raise ValueError(f"Vertical glyph moved sideways for {label}")
            full = 2048 if char == "‧" else (1894 if size == 32 else 1911)
            cut = 947 * (100 - value) / 50 if char in VERTICAL else 0
            if abs(height - (full - cut)) > .5:
                raise ValueError(f"Vertical advance {height} != {full - cut} for {label}")
            if char in VERTICAL:
                height, top, _ = measure(font, char, vertical=True, vhal=True)
                if (half_vertical[0] != full - 947 or measure(font, char, vertical=True, ss09=True) != half_vertical
                        or abs(height - half_vertical[0]) > 1 or abs(top - half_vertical[1]) > 1):
                    raise ValueError(f"Vertical half-width override failed for {label}")


def main(desktop, standard, lite):
    path = desktop / FILE
    font = hb.Font(hb.Face(path.read_bytes()))
    for char in sorted(SAMPLES):
        check(font, char, lite=False)
    for index, group in enumerate(plan(path)):
        chars = SAMPLES.intersection(map(chr, group.codepoints))
        if not chars:
            continue
        for directory in (standard, lite):
            with TTFont(directory / "w" / f"{index:03}.woff2") as subset:
                web = _web_font(subset)
            for char in sorted(chars):
                check(web, char, lite=directory == lite)
    print(f"Checked PNWD for {len(HORIZONTAL)} punctuation marks in desktop, standard and Lite fonts")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))

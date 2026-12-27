"""Build the desktop TTF from the shared, Regular-based Noto intermediate."""
import argparse
from pathlib import Path

from fontTools.ttLib import TTFont

from font import build as base
from variable.build import FILE, axis_check, licenses, verify_font
from variable.variations import compact_metrics, optimize_outlines, rebase_variations


def inter_glyphs(font, inter):
    """Resolve Inter glyphs after merging, including unencoded alternates."""
    cmap = font.getBestCmap()
    order = set(font.getGlyphOrder())
    excluded = base.parse_codepoint_list(base.SUB_EXCLUDE_CODEPOINTS)
    encoded = {}
    for cp, name in inter.getBestCmap().items():
        if cp in excluded:
            continue
        if cp not in cmap or encoded.setdefault(name, cmap[cp]) != cmap[cp]:
            raise ValueError(f"Missing or conflicting Inter alias for U+{cp:04X}")

    # The merge renames colliding Inter outlines whose code points stay
    # with Noto (for example, the circled letters) with a .lat suffix.
    others = set(inter.getGlyphOrder()) - encoded.keys() - {".notdef"}
    names = set(encoded.values()) | {
        name + ".lat" if name + ".lat" in order else name for name in others
    }
    if len(names) != len(inter.getGlyphOrder()) - 1 or not names <= order:
        raise ValueError("Incomplete or ambiguous Inter glyph mapping")
    if any(cmap.get(cp) in names for cp in excluded):
        raise ValueError("Inter glyph mapping includes reserved Japanese glyphs")
    # ss09 copies the merged outlines, including the Inter hyphenation point.
    return names | {name + ".ss09" for name in names if name + ".ss09" in order}


def build_desktop(mapped, out):
    source = mapped / FILE
    target = out / FILE
    if source.resolve() == target.resolve():
        raise ValueError("Keep the mapped intermediate separate from the desktop output")
    with TTFont(source, recalcTimestamp=False) as font:
        axis_check(font)
        if "avar" not in font or "wght" not in font["avar"].segments:
            raise ValueError("Expected a Regular intermediate with Noto weight mapping")
        with TTFont(base.INTER_VARIABLE) as inter:
            preserve = inter_glyphs(font, inter)
        rebase_variations(font, preserve=preserve)
        compact_metrics(font)
        optimize_outlines(font)
        licenses(out)
        font.save(target)
    verify_font(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapped-input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build_desktop(args.mapped_input, args.output)

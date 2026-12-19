"""Build and check a variable family with weight and optical size axes."""
import argparse
import logging
import shutil
from pathlib import Path

from fontTools import varLib
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.ttLib import TTFont

from font import build as base

FAMILY = "Gen Interface JP Variable"
STEM = FAMILY.replace(" ", "")
FILE = STEM + ".ttf"
ROOT = Path(base.ROOT)
TEXT = base.FAMILIES["normal"]["interOpsz"]
DISPLAY = base.FAMILIES["display"]["interOpsz"]
OPTICAL_AXIS = "Optical Size"


def licenses(out):
    out.mkdir(exist_ok=True, parents=True)
    for filename, dest in [
        ("Inter-4.1/LICENSE.txt", "OFL-Inter.txt"),
        ("Noto_Sans_JP/OFL.txt", "OFL-NotoSansJP.txt"),
    ]:
        shutil.copyfile(ROOT / "vendor/fonts" / filename, out / dest)
    (out / "NOTICE.txt").write_text(
        "Copyright 2026 The Gen Interface JP Project Authors (https://github.com/yamatoiizuka/gen-interface-jp)\n"
        "Gen Interface JP Variable is an independent modification of Gen Interface JP\n"
        "by Yamato Iizuka (https://github.com/yamatoiizuka/gen-interface-jp).\n"
        "Distributed under the SIL Open Font License 1.1. See the accompanying OFL files.\n",
        encoding="utf-8",
    )


def designspace(*, mapped=False):
    space = DesignSpaceDocument()
    axis = space.addAxisDescriptor(name="Weight", tag="wght", minimum=100, default=400, maximum=800)
    if mapped:
        # Noto's fvar + avar define design coordinates. Keep the public weights
        # and sample the map only at the eight weights, including Regular.
        with TTFont(base.NOTO_VARIABLE) as noto:
            axis.map = [
                (weight, noto.normalizeLocation({"wght": value})["wght"])
                for weight, _, value in base.WEIGHTS
            ]
    space.addAxisDescriptor(name=OPTICAL_AXIS, tag="opsz", minimum=TEXT, default=TEXT, maximum=DISPLAY)
    for family_key in ("normal", "display"):
        family = base.FAMILIES[family_key]
        for weight, style, _ in base.WEIGHTS:
            location = {"Weight": axis.map_forward(weight), OPTICAL_AXIS: family["interOpsz"]}
            name = style if family_key == "normal" else f"Display {style}"
            path = base._final_ttf_path(family, style)
            space.addSourceDescriptor(name=name, path=path, location=location)
            space.addInstanceDescriptor(familyName=FAMILY, styleName=name, location=location)
    return space


class IncompatibleGlyphGuard(logging.Handler):
    def emit(self, record):
        if "incompatible masters" in record.getMessage():
            raise ValueError(record.getMessage())


def normalize_marks(font):
    """Reorder each coverage with its matching anchors, including extension lookups."""
    from copy import copy

    for lookup in font["GPOS"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            table = getattr(table, "ExtSubTable", table)
            for which, array, key in [
                ("Mark", "MarkArray", "MarkRecord"),
                ("Base", "BaseArray", "BaseRecord"),
                ("Mark1", "Mark1Array", "MarkRecord"),
                ("Mark2", "Mark2Array", "Mark2Record"),
            ]:
                if not hasattr(table, array):
                    continue
                coverage = copy(getattr(table, which + "Coverage"))
                records = copy(getattr(table, array))
                pairs = sorted(zip(coverage.glyphs, getattr(records, key), strict=True),
                               key=lambda pair: font.getGlyphID(pair[0]))
                coverage.glyphs = [glyph for glyph, _ in pairs]
                setattr(records, key, [record for _, record in pairs])
                setattr(table, which + "Coverage", coverage)
                setattr(table, array, records)


def build_font(out, *, mapped=False):
    space = designspace(mapped=mapped)
    fonts = varLib.load_masters(space)
    reference = space.findDefault().font
    for src, font in zip(space.sources, fonts):
        normalize_marks(font)
        if (font.getGlyphOrder() != reference.getGlyphOrder()
                or font.getBestCmap() != reference.getBestCmap()):
            raise ValueError(f"Master glyph order or cmap mismatch: {src.name}")
    log = logging.getLogger("fontTools.varLib")
    guard = IncompatibleGlyphGuard()
    log.addHandler(guard)
    try:
        vf, _, _ = varLib.build(space, optimize=False)
    finally:
        log.removeHandler(guard)
        for font in fonts:
            font.close()
    names = vf["name"]
    # Leave original copyright, authorship and license records intact.
    for key in (1, 2, 3, 4, 6, 8, 11, 16, 17, 21, 22, 25):
        names.removeNames(nameID=key)
    for key, value in {
        1: FAMILY, 2: "Regular", 3: f"{vf['head'].fontRevision:.3f};{STEM}-Regular",
        4: FAMILY, 6: STEM + "-Regular", 16: FAMILY, 17: "Regular", 25: STEM,
    }.items():
        names.setName(value, key, 3, 1, 0x409)
    base._validate_font_integrity(vf, FILE)
    licenses(out)
    vf.save(out / FILE)
    verify_font(out / FILE)


def axis_check(font, *, weight_bounds=(100, 400, 800)):
    axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes]
    if axes != [("wght", *weight_bounds), ("opsz", TEXT, TEXT, DISPLAY)] or "gvar" not in font:
        raise ValueError(f"Unexpected variation data: {axes}")


def verify_font(path):
    with TTFont(path) as font:
        axis_check(font)
        cmap = font.getBestCmap()
        for char in "Aか日":
            name = cmap[ord(char)]
            layers = font["gvar"].variations[name]
            for tag in ("wght", "opsz"):
                if not any(set(layer.axes) == {tag} for layer in layers):
                    raise ValueError(f"Missing {tag} deltas: {char}")
        print(f"{path.name}: {len(cmap)} codepoints, wght 100–800, opsz {TEXT}–{DISPLAY}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("font", "web", "check"))
    parser.add_argument("--input", type=Path, default=ROOT / "dist/variable")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mapped", action="store_true", help="Build the intermediate TTF with Noto weight mapping")
    parser.add_argument("--mapped-input", type=Path, help="Intermediate TTF directory for non-Latin web subsets")
    mode.add_argument("--lite", action="store_true", help="Omit vertical layout and discretionary ligatures")
    mode.add_argument("--reference", action="store_true", help="Use the original Google-based split for comparison")
    args = parser.parse_args()
    if args.action == "font":
        if args.reference or args.lite:
            parser.error("--reference and --lite apply only to web and check")
        if args.mapped_input:
            parser.error("--mapped-input applies only to web and check")
        build_font(args.output, mapped=args.mapped)
    else:
        from webfont.variable import build_web, check

        if args.mapped:
            parser.error("--mapped applies only to font")
        if args.reference and args.mapped_input:
            parser.error("--reference uses only the desktop font")
        if not args.reference and not args.mapped_input:
            parser.error("provide --mapped-input for non-Latin web subsets")
        mapped_path = args.mapped_input / FILE if args.mapped_input else None
        if args.action == "web":
            build_web(args.input / FILE, args.output, args.jobs, mapped_path=mapped_path,
                      reference=args.reference, lite=args.lite)
        else:
            check(args.input / FILE, args.output, mapped_path=mapped_path,
                  reference=args.reference, lite=args.lite)

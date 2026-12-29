"""Build and check a variable family with weight, optical size and punctuation width axes."""
import argparse
import logging
import shutil
from pathlib import Path

import uharfbuzz as hb
from fontTools import varLib
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.ttLib import TTFont

from font import build as base
from variable.micro import MICRO, add_micro
from variable.punctuation import DEFAULT, PUNCTUATION_AXIS, add_pnwd

FAMILY = "Gen Interface JP Variable"
STEM = FAMILY.replace(" ", "")
FILE = STEM + ".ttf"
THIN_FILE = STEM + "-Thin.ttf"
REGULAR_BOUNDS = (100, 400, 800)
THIN_BOUNDS = (100, 100, 800)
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


def _normalized_weight(font, weight):
    font.set_variations({"wght": weight})
    return font.get_var_coords_normalized()[0]


def _thin_mapping(font, weights):
    # Normalize the input knots with fvar alone. Rounding directly to
    # 2.14 can miss a knot after the shaper's intermediate 16.16 step.
    raw = font["fvar"].compile(font)
    plain = hb.Font(hb.Face.create_for_tables(lambda _, tag, data: raw if tag == "fvar" else b"", None))
    return {-1: -1, **{_normalized_weight(plain, w): pos for w, pos in weights}}


def designspace(*, mapped=False, thin=False):
    space = DesignSpaceDocument()
    axis = space.addAxisDescriptor(name="Weight", tag="wght", minimum=100, default=100 if thin else 400, maximum=800)
    if thin:
        # Use the exact 2.14 peaks seen by the shaper on the source font.
        noto = hb.Font(hb.Face(Path(base.NOTO_VARIABLE).read_bytes()))
        axis.map = [(w, _normalized_weight(noto, n)) for w, _, n in base.WEIGHTS]
    elif mapped:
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
    licenses(out)
    _build_font(out / FILE, mapped=mapped)
    if mapped:
        _build_font(out / THIN_FILE, mapped=True, thin=True)


def _build_font(path, *, mapped, thin=False):
    space = designspace(mapped=mapped, thin=thin)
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
        if thin:
            from webfont.advances import build_hvar

            weights = space.axes[0].map
            vf["avar"].segments["wght"] = _thin_mapping(vf, weights)
            build_hvar(vf, fonts, [pos for _, pos in weights], path.with_name(FILE))
    finally:
        log.removeHandler(guard)
        for font in fonts:
            font.close()
    style = "Thin" if thin else "Regular"
    full_name = FAMILY + " Thin" if thin else FAMILY
    postscript = f"{STEM}-{style}"
    names = vf["name"]
    # Leave original copyright, authorship and license records intact.
    for key in (1, 2, 3, 4, 6, 8, 11, 16, 17, 21, 22, 25):
        names.removeNames(nameID=key)
    for key, value in {
        1: full_name, 2: "Regular", 3: f"{vf['head'].fontRevision:.3f};{postscript}",
        4: full_name, 6: postscript, 16: FAMILY, 17: style, 25: STEM,
    }.items():
        names.setName(value, key, 3, 1, 0x409)
    if mapped:
        add_micro(vf)
        add_pnwd(vf)
    base._validate_font_integrity(vf, path.name)
    vf.save(path)
    verify_font(path, thin=thin, minimum=MICRO if mapped else TEXT)
    if thin:
        actual = hb.Font(hb.Face(path.read_bytes()))
        if any(_normalized_weight(actual, w) != pos for w, pos in weights):
            raise ValueError("Serialized Japanese weight mapping missed a master")


def axis_check(font, *, weight_bounds=REGULAR_BOUNDS, minimum=MICRO):
    axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes]
    expected = [("wght", *weight_bounds), ("opsz", minimum, TEXT, DISPLAY)]
    if minimum == MICRO:  # The unmapped reference retains the original two axes.
        expected.append((PUNCTUATION_AXIS, 50, DEFAULT, 100))
    if axes != expected or "gvar" not in font:
        raise ValueError(f"Unexpected variation data: {axes}")


def verify_font(path, *, thin=False, minimum=MICRO):
    with TTFont(path) as font:
        axis_check(font, weight_bounds=THIN_BOUNDS if thin else REGULAR_BOUNDS, minimum=minimum)
        cmap = font.getBestCmap()
        for char in "Aか日":
            name = cmap[ord(char)]
            layers = font["gvar"].variations[name]
            for tag in ("wght", "opsz"):
                if not any(set(layer.axes) == {tag} for layer in layers):
                    raise ValueError(f"Missing {tag} deltas: {char}")
        summary = ", ".join(f"{a.axisTag} {a.minValue:g}–{a.maxValue:g}" for a in font["fvar"].axes)
        print(f"{path.name}: {len(cmap)} codepoints, {summary}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("font", "web", "check"))
    parser.add_argument("--input", type=Path,
                        help="Unmapped TTF for web builds and reference checks, desktop TTF for release checks")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mapped", action="store_true", help="Build Regular and Thin intermediates with Noto weight mapping")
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
            parser.error("--reference uses only the unmapped font")
        if not args.reference and not args.mapped_input:
            parser.error("provide --mapped-input for non-Latin web subsets")
        if args.input is None:
            args.input = ROOT / ("dist/unmapped" if args.action == "web" or args.reference else "dist/variable")
        mapped_path = args.mapped_input / FILE if args.mapped_input else None
        if args.action == "web":
            build_web(args.input / FILE, args.output, args.jobs, mapped_path=mapped_path,
                      reference=args.reference, lite=args.lite)
        else:
            check(args.input / FILE, args.output, mapped_path=mapped_path,
                  reference=args.reference, lite=args.lite)

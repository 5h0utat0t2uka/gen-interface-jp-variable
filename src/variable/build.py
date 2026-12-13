"""Build and check an independent variable edition of the normal family."""
import argparse
import logging
import shutil
from pathlib import Path

from fontTools import varLib
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.ttLib import TTFont
from fontTools.unicodedata import mirrored

from font import build as base
from webfont import build as web

FAMILY = "Gen Interface JP Variable"
STEM = FAMILY.replace(" ", "")
FILE = STEM + ".ttf"
ROOT = Path(base.ROOT)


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


def designspace():
    space = DesignSpaceDocument()
    space.addAxisDescriptor(name="Weight", tag="wght", minimum=100, default=400, maximum=800)
    for weight, style, _ in base.WEIGHTS:
        location = {"Weight": weight}
        path = base._final_ttf_path(base.FAMILIES["normal"], style)
        space.addSourceDescriptor(name=style, path=path, location=location)
        space.addInstanceDescriptor(familyName=FAMILY, styleName=style, location=location)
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


def build_font(out):
    space = designspace()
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


def axis_check(font):
    axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes]
    if axes != [("wght", 100, 400, 800)] or "gvar" not in font:
        raise ValueError(f"Unexpected variation data: {axes}")


def verify_font(path):
    with TTFont(path) as font:
        axis_check(font)
        cmap = font.getBestCmap()
        for char in "Aか日":
            name = cmap[ord(char)]
            if not font["gvar"].variations[name]:
                raise ValueError(f"Missing weight deltas: {char}")
        print(f"{path.name}: {len(cmap)} codepoints, wght 100–800")


def plan(path):
    with TTFont(path) as font:
        return web.build_google_japanese_subset_plan(font.getBestCmap())


def entries(path, out):
    for i, group in enumerate(plan(path)):
        url = f"w/{i:03}.woff2"
        ranges = web.format_unicode_range(group.codepoints).replace(", ", ",")
        css = (f'@font-face{{font-family:"{FAMILY}";font-style:normal;font-weight:100 800;'
               f'font-display:swap;src:url("./{url}") format("woff2");unicode-range:{ranges};}}\n')
        yield (str(path), str(out / url), group.codepoints), css


def build_web(path, out, jobs):
    licenses(out)
    tasks, rules = zip(*entries(path, out))
    web._run_subset_tasks(list(tasks), jobs, out)
    (out / "variable.css").write_text("".join(rules), encoding="utf-8")


def check_subset_cmap(actual, points, supported):
    # fontTools retains the BiDi counterpart of mirrored characters for rtlm.
    # CSS selects only the original disjoint sets, including for these pairs.
    expected = set(points)
    mirrors = {mirrored(cp) for cp in expected} & supported
    return expected <= actual <= expected | mirrors


def check(path, out):
    verify_font(path)
    with TTFont(path) as font:
        supported = set(font.getBestCmap())
    rules = []
    for (_, target, points), rule in entries(path, out):
        with TTFont(target) as font:
            axis_check(font)
            if not check_subset_cmap(set(font.getBestCmap()), points, supported):
                raise ValueError(f"Subset cmap mismatch: {target}")
        rules.append(rule)
    if (out / "variable.css").read_text(encoding="utf-8") != "".join(rules):
        raise ValueError("Stylesheet does not match subsets")
    print(f"Checked {len(rules)} variable WOFF2 files and CSS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("font", "web", "check"))
    parser.add_argument("--input", type=Path, default=ROOT / "dist/variable")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    if args.action == "font":
        build_font(args.output)
    elif args.action == "web":
        build_web(args.input / FILE, args.output, args.jobs)
    else:
        check(args.input / FILE, args.output)

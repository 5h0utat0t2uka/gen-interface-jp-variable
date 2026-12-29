"""Package variable WOFF2 subsets, CSS and notices."""
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.ttLib import TTFont
from fontTools.unicodedata import mirrored, script

from variable.build import FAMILY, MICRO, TEXT, THIN_BOUNDS, THIN_FILE, axis_check, licenses, verify_font
from webfont import build as web
from webfont.calibrate import LATIN_BOUNDS
from webfont.coverage import check_coverage, references, variation_sequences
from webfont.inter import QUOTE_ALIASES
from webfont.strategy import build_subset_plan


def plan(path, *, reference=False):
    with TTFont(path) as font:
        supported = set(font.getBestCmap())
    planner = web.build_google_japanese_subset_plan if reference else build_subset_plan
    groups = planner(supported)
    assigned = set()
    for group in groups:
        if not group.codepoints or assigned.intersection(group.codepoints):
            raise ValueError(f"Empty or overlapping subset: {group.name}")
        assigned.update(group.codepoints)
    if assigned != supported:
        raise ValueError("Subset plan does not cover the font cmap")
    return groups


def entries(path, out, *, mapped_path=None, reference=False, lite=False):
    for i, group in enumerate(plan(path, reference=reference)):
        url = f"w/{i:03}.woff2"
        ranges = web.format_unicode_range(group.codepoints).replace(", ", ",")
        css = (f'@font-face{{font-family:"{FAMILY}";font-style:normal;font-weight:100 800;'
               f'font-display:swap;src:url("./{url}") format("woff2");unicode-range:{ranges};}}\n')
        # Latin starts from the unmapped TTF and gets a dedicated Inter map after subsetting.
        rebase = not reference and group.name != "latin"
        if rebase and mapped_path is None:
            raise ValueError("Missing mapped web font")
        source = mapped_path if rebase else path
        regular = None
        if rebase and any(script(chr(cp)) in {"Hani", "Hira", "Kana"} for cp in group.codepoints):
            source = Path(mapped_path).with_name(THIN_FILE)
            if {0x2026, 0x2027}.intersection(group.codepoints):
                regular = str(mapped_path)
        yield web.SubsetTask(str(source), str(out / url), group.codepoints, rebase, lite,
                             latin=not reference and group.name == "latin", regular_source=regular), css


def build_web(path, out, jobs, *, mapped_path=None, reference=False, lite=False):
    path, out = path.resolve(), out.resolve()
    licenses(out)
    tasks, rules = zip(*entries(path, out, mapped_path=mapped_path, reference=reference, lite=lite))
    web._run_subset_tasks(list(tasks), jobs, out)
    (out / "variable.css").write_text("".join(rules), encoding="utf-8")


def check_subset_cmap(actual, points, supported):
    # fontTools retains the BiDi counterpart of mirrored characters for rtlm.
    # CSS selects only the original disjoint sets, including for these pairs.
    expected = set(points)
    mirrors = {mirrored(cp) for cp in expected} & supported
    return expected <= actual <= expected | mirrors


def check_regrouping(thin_path, tasks, lite):
    # Splitting this real sample away from its neighbours used to change
    # eleven outlines. Find the originals by code point, never by file number.
    points = tuple(map(ord, "衛謝迷逃遅隠露養駐麗齢ＥＭ"))
    with TemporaryDirectory() as work:
        probe = Path(work) / "regrouped.woff2"
        web.build_woff2_subset(web.SubsetTask(str(thin_path), str(probe), points, True, lite))
        with TTFont(probe) as regrouped:
            for task in tasks:
                common = set(points).intersection(task.codepoints)
                if not common:
                    continue
                with TTFont(task.target) as original:
                    for cp in common:
                        a = original.getBestCmap()[cp]
                        b = regrouped.getBestCmap()[cp]
                        if (original["glyf"][a] != regrouped["glyf"][b]
                                or original["gvar"].variations[a] != regrouped["gvar"].variations[b]
                                or original["hmtx"][a] != regrouped["hmtx"][b]):
                            raise ValueError(f"Regrouping changed U+{cp:04X}")


def check(path, out, *, mapped_path=None, reference=False, lite=False):
    minimum = TEXT if reference else MICRO
    verify_font(path, minimum=minimum)
    if not reference:
        import uharfbuzz as hb
        from webfont.metrics import check_latin, check_metrics

        verify_font(mapped_path)
        thin_path = mapped_path.with_name(THIN_FILE)
        verify_font(thin_path, thin=True)
        desktop = hb.Font(hb.Face(path.read_bytes()))
        mapped = hb.Font(hb.Face(mapped_path.read_bytes()))
        thin = hb.Font(hb.Face(thin_path.read_bytes()))
        if not desktop.face.unicodes == mapped.face.unicodes == thin.face.unicodes:
            raise ValueError("Mapped and desktop character sets differ")
    with TTFont(path) as font:
        original = font.getBestCmap()
        supported = set(original)
        sequences = variation_sequences(font)
    tasks, rules = zip(*entries(path, out, mapped_path=mapped_path, reference=reference, lite=lite))
    for task in tasks:
        target, points = task.target, task.codepoints
        is_thin = task.rebase and Path(task.source).name == THIN_FILE
        with TTFont(target) as font:
            if task.latin:
                axis_check(font, weight_bounds=LATIN_BOUNDS)
            elif is_thin:
                axis_check(font, weight_bounds=THIN_BOUNDS)
            else:
                axis_check(font, minimum=minimum)
            if ("avar" in font) != (task.rebase or task.latin):
                raise ValueError(f"Unexpected weight mapping: {target}")
            expected = set(points)
            if task.latin:
                expected.update(QUOTE_ALIASES)
            elif task.rebase:
                expected.update(references(points))
            if not check_subset_cmap(set(font.getBestCmap()), expected, supported):
                raise ValueError(f"Subset cmap mismatch: {target}")
            if not reference:
                check_coverage(font, original, sequences)
                if lite:
                    unexpected = (web.layout_tags(font) & web.LITE_FEATURES_TO_DROP) | (
                        set(font.keys()) & web.LITE_TABLES_TO_DROP
                    )
                    if unexpected:
                        raise ValueError(f"Unexpected Lite features in {target}: {sorted(unexpected)}")
                if task.rebase:
                    check_metrics(thin if is_thin else mapped, font, points, lite=lite, desktop=desktop)
                else:
                    check_latin(desktop, font, points, lite=lite)
    if not reference:
        check_regrouping(thin_path, tasks, lite)
    if len(list((out / "w").glob("*.woff2"))) != len(rules):
        raise ValueError("Unexpected WOFF2 files in output")
    if (out / "variable.css").read_text(encoding="utf-8") != "".join(rules):
        raise ValueError("Stylesheet does not match subsets")
    print(f"Checked {len(rules)} variable WOFF2 files and CSS")

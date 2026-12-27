from variable import build
from webfont import variable as webfont
from webfont.build import WebFontSubset
from font import build as base


def test_axis():
    space = build.designspace()
    axis, optical = space.axes
    assert (axis.tag, axis.minimum, axis.default, axis.maximum) == ("wght", 100, 400, 800)
    assert (optical.name, optical.tag, optical.minimum, optical.default, optical.maximum) == (
        "Optical Size", "opsz", 14, 14, 32,
    )
    assert [item.location for item in space.sources] == [
        {"Weight": w, "Optical Size": size} for size in (14, 32) for w in range(100, 801, 100)
    ]
    assert space.findDefault().name == "Regular"
    assert len(space.instances) == len(space.sources) == 16
    assert len({item.styleName for item in space.instances}) == 16
    assert all(item.familyName == build.FAMILY for item in space.instances)


def test_master_inputs():
    assert [(weight, noto) for weight, _, noto in base.WEIGHTS] == [
        (100, 100), (200, 270), (300, 355), (400, 465),
        (500, 575), (600, 690), (700, 800), (800, 900),
    ]
    for source, (_, style, _) in zip(build.designspace().sources, base.WEIGHTS * 2, strict=True):
        suffix = " Display" if source.location["Optical Size"] == 32 else ""
        assert source.path.endswith(
            f"/Gen Interface JP{suffix}/GenInterfaceJP{suffix.strip()}-{style}.ttf"
        )


def test_variable_css(monkeypatch, tmp_path):
    monkeypatch.setattr(webfont, "plan", lambda path, **kwargs: webfont.build_subset_plan(
        {ord(c) for c in "Aか日"}
    ))
    covered = set()
    for task, rule in webfont.entries("font.ttf", tmp_path, mapped_path="mapped.ttf"):
        points = task.codepoints
        assert task.target.endswith(".woff2")
        assert task.latin == (ord("A") in points)
        assert task.rebase == (ord("A") not in points)
        assert task.source == (build.THIN_FILE if task.rebase else "font.ttf")
        assert "font-weight:100 800;" in rule
        assert "unicode-range:U+" in rule
        assert not covered.intersection(points)
        covered.update(points)
    assert covered == {ord(c) for c in "Aか日"}


def test_mark_coverage_preserves_anchor_association():
    from types import SimpleNamespace as NS

    coverage = NS(glyphs=["late", "early"])
    marks = NS(MarkCoverage=coverage, MarkArray=NS(MarkRecord=[20, 10]))
    other = NS(MarkCoverage=coverage, MarkArray=NS(MarkRecord=[200, 100]))
    lookup = NS(SubTable=[marks, NS(ExtSubTable=other)])

    class Font(dict):
        def getGlyphID(self, name):
            return {"early": 1, "late": 2}[name]

    build.normalize_marks(Font(GPOS=NS(table=NS(LookupList=NS(Lookup=[lookup])))))
    assert marks.MarkCoverage.glyphs == other.MarkCoverage.glyphs == ["early", "late"]
    assert marks.MarkArray.MarkRecord == [10, 20]
    assert other.MarkArray.MarkRecord == [100, 200]


def test_subset_cmap_allows_only_supported_bidi_mirrors():
    less, greater, other = map(ord, "<>A")
    all_points = {less, greater, other}
    assert webfont.check_subset_cmap({less, greater}, (less,), all_points)
    assert not webfont.check_subset_cmap({greater}, (less,), all_points)
    assert not webfont.check_subset_cmap({less, other}, (less,), all_points)
    assert not webfont.check_subset_cmap({less, greater}, (less,), {less})


def test_reference_keeps_original_variations(monkeypatch, tmp_path):
    monkeypatch.setattr(webfont, "plan", lambda path, **kwargs: [
        WebFontSubset("google-japanese-001", (ord("か"),), "reference")
    ])
    (task, _), = webfont.entries("font.ttf", tmp_path, reference=True)
    assert not task.rebase
    assert not task.latin
    assert task.source == "font.ttf"


def test_mapped_axis_preserves_css_weights_and_tracks_noto_design_coordinates():
    space = build.designspace(mapped=True)
    axis, optical = space.axes
    assert (axis.minimum, axis.default, axis.maximum) == (100, 400, 800)
    assert space.findDefault().name == "Regular"
    assert len(axis.map) == 8
    assert not optical.map
    for (weight, _, _), source, instance in zip(base.WEIGHTS * 2, space.sources, space.instances, strict=True):
        size = 32 if source.name.startswith("Display ") else 14
        assert source.location == instance.location == {
            "Weight": axis.map_forward(weight), "Optical Size": size,
        }
        assert axis.map_backward(source.location["Weight"]) == weight
    # The vendored Noto axis starts at 100. Its avar changes the normalized
    # coordinate of 465 (Regular) from 0.45625 to just over 0.5.
    assert axis.map_forward(100) == 0
    assert axis.map_forward(400) == 0.5005035400390625
    assert axis.map_forward(800) == 1


def test_thin_axis_keeps_noto_peaks_and_css_weights():
    space = build.designspace(mapped=True, thin=True)
    axis = space.axes[0]
    assert space.findDefault().name == "Thin"
    assert (axis.minimum, axis.default, axis.maximum) == build.THIN_BOUNDS
    assert axis.map == [
        (weight, peak / 16384) for weight, peak in zip(
            range(100, 801, 100), (0, 2228, 5358, 8200, 10527, 12600, 14582, 16384), strict=True,
        )
    ]
    assert [source.location for source in space.sources] == [inst.location for inst in space.instances]


def test_japanese_source_is_selected_from_coverage(monkeypatch, tmp_path):
    groups = ["①☆", "か…‧", "字", "カ"]
    monkeypatch.setattr(webfont, "plan", lambda *args, **kwargs: [
        WebFontSubset(str(index), tuple(map(ord, chars)), "test") for index, chars in enumerate(groups)
    ])
    regular = tmp_path / build.FILE
    thin = tmp_path / build.THIN_FILE
    tasks, _ = zip(*webfont.entries("font.ttf", tmp_path, mapped_path=regular))
    assert [task.source for task in tasks] == [str(regular), str(thin), str(thin), str(thin)]
    assert [task.regular_source for task in tasks] == [None, str(regular), None, None]

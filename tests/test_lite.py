import hashlib
from zipfile import ZipFile

import pytest
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont

from scripts.package_release import NOTICES, PREFIX, package
from webfont.build import SubsetTask, build_woff2_subset, layout_tags
from webfont.variable import entries


def test_lite_keeps_horizontal_features_and_character_coverage(synthetic_ttf, tmp_path):
    addOpenTypeFeaturesFromString(synthetic_ttf, """
        feature dlig { sub uni3042 uni30A2 by uni4E00; } dlig;
        feature vert { sub uni3031 by uni3031.vert; } vert;
        feature vrt2 { sub uni3031 by uni3031.vert; } vrt2;
        feature kern { pos uni3042 uni3001 -80; } kern;
        feature vhal { pos uni3001 <0 10 0 -20>; } vhal;
        feature ccmp { sub uni30A2 uni3042 by uni30FB; } ccmp;
        feature liga { sub uni3042 uni3042 by uni3030; } liga;
    """)
    source = tmp_path / "sample.ttf"
    synthetic_ttf.save(source)
    points = tuple(map(ord, "あア、〱"))
    for lite in (False, True):
        target = tmp_path / f"{lite}.woff2"
        build_woff2_subset(SubsetTask(str(source), str(target), points, rebase=False, lite=lite))
        with TTFont(target) as font:
            assert set(font.getBestCmap()) == set(points)
            assert {"kern", "ccmp", "liga"} <= layout_tags(font)
            optional = {"dlig", "vert", "vrt2", "vhal"}
            assert layout_tags(font) & optional == (set() if lite else optional)
            # Only full builds need the vertical alternate and discretionary ligature.
            assert len(font.getGlyphOrder()) == (7 if lite else 9)


def test_lite_and_standard_share_css_but_not_feature_selection(monkeypatch, tmp_path):
    from webfont import variable

    monkeypatch.setattr(variable, "plan", lambda *args, **kwargs: variable.build_subset_plan(
        set(map(ord, "A日あ。"))
    ))
    standard = list(entries("test.ttf", tmp_path, mapped_path="mapped.ttf"))
    lite = list(entries("test.ttf", tmp_path, mapped_path="mapped.ttf", lite=True))
    assert standard
    for (a, css), (b, lite_css) in zip(standard, lite, strict=True):
        assert not a.lite and b == a._replace(lite=True)
        assert css == lite_css


def test_release_packages_three_distinct_archives_with_matching_checksums(tmp_path):
    ttf, web, lite, out = (tmp_path / name for name in ("ttf", "web", "lite", "out"))
    for root in (ttf, web, lite):
        root.mkdir()
        for notice in NOTICES:
            (root / notice).write_text("license")
    (ttf / "GenInterfaceJPVariable.ttf").write_bytes(b"ttf")
    for root in (web, lite):
        (root / "w").mkdir()
        (root / "w/000.woff2").write_bytes(root.name.encode())
        (root / "variable.css").write_text('@font-face{src:url("./w/000.woff2")}')
    package(ttf, web, lite, out)
    sums = (out / "SHA256SUMS").read_text().splitlines()
    assert len(sums) == 3
    assert len(list(out.iterdir())) == 4
    for suffix, filename, content in [
        ("ttf", "GenInterfaceJPVariable.ttf", b"ttf"),
        ("webfont", "w/000.woff2", b"web"),
        ("webfont-lite", "w/000.woff2", b"lite"),
    ]:
        path = out / f"{PREFIX}-{suffix}.zip"
        assert f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" in sums
        with ZipFile(path) as z:
            assert z.read(filename) == content
            assert set(NOTICES) <= set(z.namelist())
    (lite / "variable.css").write_text('@font-face{src:url("./w/000.woff2");unicode-range:U+41}')
    with pytest.raises(ValueError, match="share CSS"):
        package(ttf, web, lite, out)

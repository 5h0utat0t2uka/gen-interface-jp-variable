"""Exercise the desktop export on a small variable font."""
from copy import deepcopy

import pytest
from fontTools import subset, varLib
from fontTools.ttLib import TTFont

from font import build as base
from variable.build import FILE, MICRO, designspace
from variable.desktop import build_desktop, inter_glyphs
from variable.punctuation import add_axis


def test_inter_names_follow_aliases_exclusions_and_alternates():
    inter = TTFont()
    inter.setGlyphOrder([".notdef", "ellipsis", "uni24B6", "A", "A.alt", "hyphendot"])
    inter.getBestCmap = lambda: {0x2026: "ellipsis", 0x24B6: "uni24B6", 65: "A", 0x2027: "hyphendot"}
    merged = TTFont()
    merged.setGlyphOrder([
        ".notdef", "ellipsis", "ellipsis.sub", "A", "A.alt", "uni24B6", "uni24B6.lat",
        "uni2027", "uni2027.ss09", "uni3001.ss09",
    ])
    merged.getBestCmap = lambda: {0x2026: "ellipsis.sub", 0x24B6: "uni24B6", 65: "A", 0x2027: "uni2027"}
    assert inter_glyphs(merged, inter) == {
        "ellipsis.sub", "A", "A.alt", "uni24B6.lat", "uni2027", "uni2027.ss09",
    }
    merged.setGlyphOrder([n for n in merged.getGlyphOrder() if n != "uni24B6.lat"])
    with pytest.raises(ValueError, match="reserved Japanese"):
        inter_glyphs(merged, inter)


def test_desktop_rebases_only_japanese_outlines(synthetic_ttf, tmp_path, monkeypatch):
    inter = deepcopy(synthetic_ttf)
    worker = subset.Subsetter(options=subset.Options(glyph_names=True))
    worker.populate(unicodes=[65])
    worker.subset(inter)
    inter.save(tmp_path / "Inter.ttf")
    monkeypatch.setattr(base, "INTER_VARIABLE", tmp_path / "Inter.ttf")

    # Give Latin and Japanese the same motion so both would simplify if
    # Inter were not explicitly protected. Keep all eight advance knots.
    space = designspace(mapped=True)
    for i, source in enumerate(space.sources):
        master = source.font = deepcopy(synthetic_ttf)
        for table in master["cmap"].tables:
            table.cmap.update({ord("か"): "uni3042", ord("日"): "uni4E00"})
        for name in ("A", "uni3042", "uni4E00"):
            points = master["glyf"][name].coordinates
            x, y = points[1]
            points[1] = x + round(100 * source.location["Weight"]), y + i // 8
            master["hmtx"][name] = 1100 + i ** 2, 0
    vf, _, _ = varLib.build(space, optimize=False)
    vf["fvar"].axes[1].minValue = MICRO
    add_axis(vf)
    vf.save(tmp_path / FILE)
    original = (tmp_path / FILE).read_bytes()
    out = tmp_path / "desktop"
    build_desktop(tmp_path, out)
    assert (tmp_path / FILE).read_bytes() == original
    with TTFont(tmp_path / FILE) as before, TTFont(out / FILE) as after:
        axis = after["fvar"].axes[-1]
        assert (axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue) == ("PNWD", 50, 83, 100)
        assert after["name"].getName(axis.axisNameID, 3, 1, 0x411).toUnicode() == "約物幅"
        assert after["STAT"].table.DesignAxisRecord.Axis[-1].AxisTag == "PNWD"
        assert {i.coordinates["PNWD"] for i in after["fvar"].instances} == {83}
        for tag in ("cmap", "glyf", "fvar", "avar", "hmtx", "HVAR"):
            assert before.reader[tag] == after.reader[tag]
        for name in ("A", "uni3042", "uni4E00"):
            layers = after["gvar"].variations[name]
            motion = [v.axes["wght"] for v in layers if "opsz" not in v.axes
                      and any(p not in (None, (0, 0)) for p in v.coordinates[:-4])]
            if name == "A":
                assert len(motion) == 7
            else:
                assert motion == [(-1, -1, 0), (0, 1, 1)]


def test_reject_overwriting_shared_intermediate(tmp_path):
    with pytest.raises(ValueError, match="separate"):
        build_desktop(tmp_path, tmp_path)

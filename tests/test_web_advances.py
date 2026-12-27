"""Exercise the Text/Display grid, including Inter composites, without release binaries."""

from copy import deepcopy

import uharfbuzz as hb
from fontTools import varLib
from fontTools.ttLib import TTFont
from fontTools.varLib.models import piecewiseLinearMap, supportScalar
from fontTools.varLib.varStore import VarStoreInstancer

from variable.build import _normalized_weight, _thin_mapping, designspace
from variable.variations import rebase_variations
from webfont.advances import build_hvar, sync_advances


def _build(font, thin):
    space = designspace(mapped=True, thin=thin)
    for i, source in enumerate(space.sources):
        display, weight = divmod(i, 8)
        master = source.font = deepcopy(font)
        for table in master["cmap"].tables:
            if table.isUnicode():
                table.cmap.update({0x2026: "compositeA", 0x2027: "A", ord("X"): "uni3042", ord("o"): "uni30A2"})
        width = 700 + 3 * weight ** 2 + display * (11 - 5 * weight)
        for name in ("compositeA", "A", "uni3001", "uni3042", "uni30A2"):
            master["hmtx"][name] = (width, 50)
    vf, _, _ = varLib.build(space, optimize=False)
    return vf, [s.font for s in space.sources], [v for _, v in space.axes[0].map]


def test_advance_grid(synthetic_ttf, tmp_path):
    regular, _, _ = _build(synthetic_ttf, False)
    regular_path = tmp_path / "regular.ttf"
    regular.save(regular_path)
    font, masters, peaks = _build(synthetic_ttf, True)
    knots = _thin_mapping(font, zip(range(100, 801, 100), peaks, strict=True))
    font["avar"].segments["wght"] = knots
    build_hvar(font, masters, peaks, regular_path)
    rebase_variations(font)
    sync_advances(font)
    assert font["avar"].segments["wght"] == knots
    sync_advances(font, regular_path)
    path = tmp_path / "thin.ttf"
    font.save(path)
    web = hb.Font(hb.Face(path.read_bytes()))
    assert [_normalized_weight(web, w) for w in range(100, 801, 100)] == peaks
    # A shift of 1/16384 here changes the ss09 spacing of …‧ at opsz 23.
    assert _normalized_weight(web, 675) == 14086 / 16384
    with TTFont(path) as font:
        # The same map must also place the 16.16 input at the recentered
        # Regular glyph position. This is the 300/opsz 23 dot regression.
        x = round(65536 * (300 - 100) / 700) / 65536
        assert round(65536 * piecewiseLinearMap(x, font["avar"].segments["wght"])) == 21431
        hvar = font["HVAR"].table
        for i, master in enumerate(masters):
            location = {"wght": peaks[i % 8], "opsz": i // 8}
            store = VarStoreInstancer(hvar.VarStore, font["fvar"].axes, location)
            for name in ("compositeA", "A", "uni3001"):
                width = font["hmtx"][name][0]
                actual = width + store[hvar.AdvWidthMap.mapping[name]]
                delta = 0
                for layer in font["gvar"].variations[name]:
                    left, right = layer.coordinates[-4:-2]
                    advance = (right or (0, 0))[0] - (left or (0, 0))[0]
                    delta += advance * supportScalar(location, layer.axes)
                assert abs(actual - width - delta) < 1e-6
                expected = master["hmtx"][name][0]
                if name == "uni3001":
                    assert actual == expected
                else:
                    assert abs(actual - expected) <= 1

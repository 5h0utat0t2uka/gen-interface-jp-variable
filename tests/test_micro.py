"""Exercise Micro on shared HVAR rows and on both weight origins."""

from copy import deepcopy
from io import BytesIO

import pytest
import uharfbuzz as hb
from fontTools import varLib
from fontTools.varLib.builder import buildVarIdxMap

from variable.build import designspace
from variable.micro import add_micro


@pytest.mark.parametrize("thin", [False, True])
def test_micro_changes_only_japanese_horizontal_spacing(synthetic_ttf, thin):
    space = designspace(mapped=True, thin=thin)
    for source in space.sources:
        master = source.font = deepcopy(synthetic_ttf)
        master["head"].unitsPerEm = 2048
        if source.location["Optical Size"] == 32:
            for name, shift in (("A", -57), ("uni4E00", -57), ("uni3042", -85), ("uni3001", -86)):
                width, lsb = master["hmtx"][name]
                master["hmtx"][name] = width + shift, lsb

    font, _, _ = varLib.build(space, optimize=False)
    hvar = font["HVAR"].table
    if not hvar.AdvWidthMap:  # varLib uses implicit indices for tiny fonts.
        order = font.getGlyphOrder()
        indices = [font.getGlyphID("A" if n == "uni4E00" else n) for n in order]
        hvar.AdvWidthMap = buildVarIdxMap(indices, order)
    widths = hvar.AdvWidthMap.mapping
    assert widths["A"] == widths["uni4E00"]
    add_micro(font, japanese={"uni4E00", "uni3042", "uni3001", "uni3030"})
    assert widths["A"] != widths["uni4E00"]
    for name, left, right in [("uni4E00", -13, 14), ("uni3042", -20, 20), ("uni3001", -20, 20)]:
        layer = font["gvar"].variations[name][-1]
        assert layer.axes == {"opsz": (-1, -1, 0)}
        assert all(p is None for p in layer.coordinates[:-4])
        assert layer.coordinates[-4:] == [(left, 0), (right, 0), None, None]

    data = BytesIO()
    font.save(data)
    result = hb.Font(hb.Face(data.getvalue()))
    for w in (100, 400, 800):
        def advances(size):
            result.set_variations({"wght": w, "opsz": size})
            return [result.get_glyph_h_advance(result.get_nominal_glyph(ord(c))) for c in "一あ、〰A"]

        text = advances(14)
        for size, expected in [(8, [27, 40, 40, 0, 0]), (11, [14, 20, 20, 0, 0]),
                               (32, [-57, -85, -86, 0, -57])]:
            assert [a - b for a, b in zip(advances(size), text, strict=True)] == expected

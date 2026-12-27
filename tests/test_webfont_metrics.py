from io import BytesIO

import pytest
import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from variable.variations import MAX_RESIDUAL
from webfont.metrics import check_metrics


def test_latin_kerning_includes_spaces_digits_and_punctuation(synthetic_ttf):
    font = synthetic_ttf
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update({32: "uni2500", 46: "uni3030", 49: "uni3031"})
    addOpenTypeFeaturesFromString(font, """
        feature kern {
            pos uni3030 uni2500 -50;
            pos uni3031 A -20;
        } kern;
    """)
    data = BytesIO()
    font.save(data)
    source = hb.Font(hb.Face(data.getvalue()))
    points = tuple(map(ord, " .1A"))
    check_metrics(source, font, points)
    with pytest.raises(ValueError, match="Latin .* must share one subset"):
        check_metrics(source, font, points[1:])
    del font["GPOS"]
    with pytest.raises(ValueError, match=r"Position mismatch U\+002E U\+0020"):
        check_metrics(source, font, points)


def test_metrics_detect_split_pairs_lost_kerning_and_changed_advances(synthetic_ttf):
    font = synthetic_ttf
    addOpenTypeFeaturesFromString(font, "feature kern { pos uni3042 uni3001 -80; } kern;")
    data = BytesIO()
    font.save(data)
    source = hb.Font(hb.Face(data.getvalue()))
    points = tuple(font.getBestCmap())
    check_metrics(source, font, points)

    with pytest.raises(ValueError, match="must share one subset"):
        check_metrics(source, font, (ord("あ"),))

    del font["GPOS"]
    with pytest.raises(ValueError, match="Position mismatch U\\+3042 U\\+3001"):
        check_metrics(source, font, points)

    font["hmtx"]["A"] = (999, 50)
    with pytest.raises(ValueError, match="Advance mismatch U\\+0041"):
        check_metrics(source, font, points)


def test_mapped_source_is_exact_and_desktop_drift_is_bounded(synthetic_ttf):
    def snapshot():
        data = BytesIO()
        synthetic_ttf.save(data)
        return hb.Font(hb.Face(data.getvalue()))

    points = (ord("A"),)
    desktop = snapshot()
    width, bearing = synthetic_ttf["hmtx"]["A"]
    synthetic_ttf["hmtx"]["A"] = (width + 1, bearing)
    mapped = snapshot()
    check_metrics(mapped, synthetic_ttf, points, lite=True, desktop=desktop)
    synthetic_ttf["hmtx"]["A"] = (width + 2, bearing)
    with pytest.raises(ValueError, match="Advance mismatch"):
        check_metrics(mapped, synthetic_ttf, points, lite=True, desktop=desktop)
    with pytest.raises(ValueError, match="Desktop advance mismatch"):
        check_metrics(snapshot(), synthetic_ttf, points, lite=True, desktop=desktop)


def test_thin_ramp_keeps_both_endpoints_and_bounds_regular(synthetic_ttf):
    builder = FontBuilder(font=synthetic_ttf)
    builder.setupFvar([("wght", 100, 100, 800, "Weight")], [])
    builder.setupGvar({name: [] for name in synthetic_ttf.getGlyphOrder()})
    data = BytesIO()
    synthetic_ttf.save(data)
    source = hb.Font(hb.Face(data.getvalue()))

    def check(peak, delta):
        points = [(0, 0), (0, delta)] + [(0, 0)] * 6
        layer = TupleVariation({"wght": (0, peak, 1)}, points)
        synthetic_ttf["gvar"].variations["uni4E00"] = [layer]
        check_metrics(source, synthetic_ttf, [0x4E00], lite=True, desktop=source)

    check(3 / 7, MAX_RESIDUAL)
    with pytest.raises(ValueError, match="Regular outline mismatch"):
        check(3 / 7, MAX_RESIDUAL + 1)
    with pytest.raises(ValueError, match="Endpoint outline mismatch.*800"):
        check(1, 1)
    synthetic_ttf["glyf"]["uni4E00"].coordinates[1] = (1000, 1)
    with pytest.raises(ValueError, match="Endpoint outline mismatch.*100"):
        check(1, -1)

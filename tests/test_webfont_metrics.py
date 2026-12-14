from io import BytesIO

import pytest
import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

from webfont.metrics import check_metrics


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

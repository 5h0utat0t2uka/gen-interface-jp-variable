"""Regression cases for the native Inter web subset."""
from io import BytesIO
from pathlib import Path

import pytest
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.varLib.models import piecewiseLinearMap

from font.build import INTER_VARIABLE
from webfont.calibrate import GRID, LATIN_BOUNDS, inter_weight, weight_map
from webfont.inter import QUOTE_ALIASES
from webfont.metrics import _width_match
from webfont.strategy import LATIN, build_subset_plan


def test_inter_design_coordinates_cover_every_integer_weight():
    weights = (100, 150, 200, 350, 400, 675, 700, 750, 800)
    assert [inter_weight(w) for w in weights] == [125, 162.5, 200, 350, 400, 675, 700, 737.5, 775]
    mapping, peaks = weight_map()
    assert [mapping[x] for x in (-1, 0, 1)] == [-1, 0, 1]
    assert [mapping[x] for x in sorted(mapping)] == sorted(mapping.values())
    assert -1 < peaks[100] < peaks[400] == 0 < peaks[800] < 1
    source = hb.Font(hb.Face(Path(INTER_VARIABLE).read_bytes()))
    low, default, high = LATIN_BOUNDS
    assert LATIN_BOUNDS == (99.375, 400, 801)
    with TTFont(INTER_VARIABLE) as inter, TTFont(INTER_VARIABLE) as probe:
        axis = probe["fvar"].axes[1]
        axis.minValue, axis.defaultValue, axis.maxValue = LATIN_BOUNDS
        probe["avar"].segments["wght"] = mapping
        buf = BytesIO()
        probe.save(buf)
        built = hb.Font(hb.Face(buf.getvalue()))
        for w in range(100, 801):
            position = (w - default) / (default - low if w < default else high - default)
            target = inter.normalizeLocation({"wght": inter_weight(w)})["wght"]
            # A continuous interpolation engine need not quantize the input.
            assert abs(piecewiseLinearMap(position, mapping) - target) * GRID < 0.2
            source.set_variations({"wght": inter_weight(w)})
            built.set_variations({"wght": w})
            assert built.get_var_coords_normalized()[1] == peaks[w] == source.get_var_coords_normalized()[1]
        # Both ends of every segment are close to Inter even between integers.
        for x, y in mapping.items():
            w = default + x * (default - low if x < 0 else high - default)
            if 100 <= w <= 800:
                target = inter.normalizeLocation({"wght": inter_weight(w)})["wght"]
                assert abs(y - target) * GRID <= 1


def test_quote_aliases_preserve_the_same_glyph_without_expanding_css():
    with TTFont(INTER_VARIABLE) as inter:
        cmap = inter.getBestCmap()
        for alias, quote in QUOTE_ALIASES.items():
            assert cmap[alias] == cmap[quote]
    plan = build_subset_plan(LATIN.union(QUOTE_ALIASES))
    assert set(plan[0].codepoints) == LATIN
    assert set(QUOTE_ALIASES).isdisjoint(plan[0].codepoints)
    assert set(QUOTE_ALIASES) == {cp for group in plan[1:] for cp in group.codepoints}


@pytest.mark.parametrize("actual", [
    [], [(1002, 0, 0, 0)], [(1000, 1, 0, 0)], [(1000, 0, 1, 0)], [(1000, 0, 0, 1)],
])
def test_width_comparison_only_tolerates_one_horizontal_unit(actual):
    expected = [(1000, 0, 0, 0)]
    assert _width_match(expected, [(999, 0, 0, 0)])
    assert not _width_match(expected, actual)

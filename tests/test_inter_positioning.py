"""Check GDEF compatibility when restoring native Inter positioning."""
from copy import deepcopy

import pytest
from fontTools import subset
from fontTools.ttLib import TTFont

from font.build import INTER_VARIABLE
from webfont.build import _subset_options
from webfont.inter import _positioning


def test_positioning_preserves_matching_merged_classes():
    with TTFont(INTER_VARIABLE) as inter:
        worker = subset.Subsetter(options=_subset_options())
        worker.populate(text="AV")
        worker.subset(inter)
        merged = deepcopy(inter)
        classes = merged["GDEF"].table.GlyphClassDef
        original = classes.classDefs.pop("A")
        with pytest.raises(ValueError, match="glyph classes"):
            _positioning(merged, inter, None)

        classes.classDefs["A"] = original
        _positioning(merged, inter, None)
        assert merged["GDEF"].table.GlyphClassDef is classes


def test_latin_keeps_combining_marks_with_their_bases():
    from webfont.inter import _lookup_key
    from webfont.strategy import LATIN, LATIN_MARKS, build_subset_plan

    with TTFont(INTER_VARIABLE) as font:
        candidates = set(range(0x0300, 0x0370)) & font.getBestCmap().keys()
        worker = subset.Subsetter(options=_subset_options())
        worker.populate(unicodes=LATIN | candidates)
        worker.subset(font)
        marks = set()
        for lookup in font["GPOS"].table.LookupList.Lookup:
            kind, coverage = _lookup_key(lookup)
            if kind in (4, 6):
                marks.update(coverage)
        cmap = font.getBestCmap()
        assert LATIN_MARKS == {cp for cp in candidates if cmap[cp] in marks}

    latin = build_subset_plan(LATIN | candidates)[0]
    assert set(map(ord, "x\u0323\u0304\u0301")) <= set(latin.codepoints)

"""Keep variation sequences and rasterizer reference glyphs local to a face."""

from copy import deepcopy

from fontTools import subset

REFERENCE_LETTERS = {ord("X"), ord("o")}
COMBINING_MARKS = {0x302A, 0x302B, 0x302C, 0x302D, 0x3099, 0x309A}
ACUTE = 0x0301


def references(points):
    # CoreText uses Latin reference shapes when rasterizing a face. A real
    # class-3 mark keeps GDEF present for Japanese and tone combining marks.
    return REFERENCE_LETTERS | ({ACUTE} if COMBINING_MARKS.intersection(points) else set())


def variation_sequences(font):
    """Return both default (None) and explicit alternate glyph mappings."""
    return {(base, selector): glyph
            for table in font["cmap"].tables if table.format == 14
            for selector, records in table.uvsDict.items() for base, glyph in records}


def include_selectors(font, points):
    """Request format 14 without importing standalone selectors into every face."""
    tables = font["cmap"].tables
    selectors = {s for table in tables if table.format == 14 for s in table.uvsDict}
    for table in tables:
        if table.isUnicode() and table.format != 14:
            for selector in selectors - points:
                table.cmap.pop(selector, None)
    return points | selectors


def reachable(font, points, features):
    """Let fontTools resolve the complete layout and composite closure."""
    reduced = deepcopy(font)
    options = subset.Options()
    options.layout_features = sorted(features)
    worker = subset.Subsetter(options=options)
    worker.populate(unicodes=points)
    worker.subset(reduced)
    return set(reduced.getGlyphOrder())


def trim_references(font, points, features, options):
    # Run on the small subset, never on a second full font. Retain all
    # substitutions reachable from real text, but not alternates reached
    # solely via the internal reference letters (e.g. fractions and widths).
    keep = reachable(font, points, features)
    trim = deepcopy(options)
    trim.layout_closure = False
    worker = subset.Subsetter(options=trim)
    worker.populate(unicodes=points | references(points), glyphs=keep)
    worker.subset(font)


def check_coverage(font, original, sequences):
    """Check actual glyph identities, including default UVS and internal letters."""
    cmap = font.getBestCmap()
    if font["post"].formatType != 2 or any(cmap[cp] != original[cp] for cp in cmap):
        raise ValueError("Unexpected post format or glyph identity")
    expected = {pair: glyph for pair, glyph in sequences.items() if pair[0] in cmap}
    if variation_sequences(font) != expected:
        raise ValueError("Variation sequence mismatch")
    if COMBINING_MARKS.intersection(cmap):
        classes = font["GDEF"].table.GlyphClassDef if "GDEF" in font else None
        if not classes or classes.classDefs.get(cmap.get(ACUTE)) != 3:
            raise ValueError("Missing GDEF mark class for combining marks")

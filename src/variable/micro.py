"""Open up Japanese horizontal spacing below the Text optical size."""

from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.unicodedata import script
from fontTools.varLib.builder import buildVarData, buildVarRegion

from font import build as base

MICRO = 8
# Display minus Text identifies the original tracking class even for unencoded
# alternates. Each class can round to two widths after scaling to 2048 UPM.
_EXTRA = {-56: 27, -57: 27, -85: 40, -86: 40}
_SUPPORT = {"opsz": (-1, -1, 0)}


def japanese_glyphs(font):
    cmap = font.getBestCmap()
    names = {
        name for cp, name in cmap.items()
        if (base._is_cjk_codepoint(cp) or base._is_kana_or_punct_codepoint(cp)
            or cp in base._TRACKING_IDEOGRAPH_ALIGNED_CODEPOINTS
            or script(chr(cp)) in {"Hani", "Hira", "Kana"})
    }
    for table in font["cmap"].tables:
        for records in getattr(table, "uvsDict", {}).values():
            names.update(n for cp, n in records if n and cmap.get(cp) in names)

    # Include unencoded kana compositions, historical forms and ss09. Do
    # this before subsetting so a glyph has the same class in every face.
    gsub = font["GSUB"].table
    marks = {cmap[0x3099], cmap[0x309A]}
    tags = {"ccmp", "jp78", "jp83", "jp90", "locl", "nlck", "ss09"}
    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag not in tags:
            continue
        for index in record.Feature.LookupListIndex:
            for sub in gsub.LookupList.Lookup[index].SubTable:
                sub = getattr(sub, "ExtSubTable", sub)
                if record.FeatureTag == "ccmp":
                    for name, ligatures in getattr(sub, "ligatures", {}).items():
                        if name in names:
                            names.update(lig.LigGlyph for lig in ligatures
                                         if len(lig.Component) == 1 and lig.Component[0] in marks)
                else:
                    names.update(dst for src, dst in getattr(sub, "mapping", {}).items() if src in names)
    return names


def horizontal_phantoms(support, coordinates, left, right):
    """Set the advance and horizontal origin, leaving contours and vertical metrics intact."""
    points = [None] * len(coordinates)
    points[-4] = (left, 0)
    points[-3] = (right, 0)
    return TupleVariation(support, points)


def add_micro(font, *, japanese=None):
    """Extend only the negative opsz region, leaving the 16 masters intact."""
    axes = font["fvar"].axes
    hvar = font["HVAR"].table
    if ([a.axisTag for a in axes] != ["wght", "opsz"] or axes[1].minValue != 14
            or font["head"].unitsPerEm != 2048 or not hvar.AdvWidthMap):
        raise ValueError("Expected the 2048 UPM Text/Display intermediate")
    axes[1].minValue = MICRO
    store = hvar.VarStore
    regions = store.VarRegionList
    supports = [r.get_support(axes) for r in regions.Region]
    display = supports.index({"opsz": (0, 1, 1)})
    regions.Region.append(buildVarRegion(_SUPPORT, ["wght", "opsz"]))
    regions.RegionCount = len(regions.Region)

    # Only four width rows are needed. A row can also be used by symbols
    # outside the Japanese set, so redirect individual glyphs, never edit it.
    mapping = hvar.AdvWidthMap.mapping
    rows = {}
    if japanese is None:
        japanese = japanese_glyphs(font)
    for name in sorted(japanese):
        index = mapping[name]
        data = store.VarData[index >> 16]
        row = data.Item[index & 0xFFFF]
        deltas = {i: d for i, d in zip(data.VarRegionIndex, row, strict=True) if d}
        if not deltas:  # combining marks and tracking exclusions
            continue
        if deltas.keys() != {display} or deltas[display] not in _EXTRA:
            raise ValueError(f"Unexpected Japanese tracking for {name}: {deltas}")
        shift = deltas[display]
        extra = _EXTRA[shift]
        mapping[name] = (len(store.VarData) << 16) | rows.setdefault((shift, extra), len(rows))

        # Mirror the advance in gvar, centering the ink via the horizontal
        # phantom points. No contour points or vertical metrics are moved.
        layers = font["gvar"].variations[name]
        half = extra // 2
        layers.append(horizontal_phantoms(_SUPPORT, layers[0].coordinates, -half, extra - half))
    store.VarData.append(buildVarData([display, len(supports)], rows))
    store.VarDataCount = len(store.VarData)

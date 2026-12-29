"""Vary Japanese punctuation without changing the Text or Display outlines."""

from copy import deepcopy

from fontTools.otlLib.builder import buildLookup, buildSinglePos, buildValue
from fontTools.pens.boundsPen import ControlBoundsPen
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._f_v_a_r import Axis
from fontTools.varLib.builder import buildVarData, buildVarDevTable, buildVarRegion, buildVarRegionAxis

from font.build import PALT_FEATURE_CHARS, RUNTIME_PALT_BASE_SCALE
from font.proportional import (
    _append_feature_index, _clear_conflicting_metrics, _scale_position_adjustment,
    _sort_feature_list_and_remap_langsys,
)
from variable.micro import horizontal_phantoms

PUNCTUATION_AXIS = "PNWD"
DEFAULT = round(100 - 50 * RUNTIME_PALT_BASE_SCALE)
# Fullwidth symbols outside the half-em punctuation group keep Gen spacing.
PUNCTUATION = tuple(c for c in PALT_FEATURE_CHARS if c not in "〒＃＄＆＊￥")
LOW = (-1, -1, 0)
HIGH = (0, 1, 1)
HALT_FIELDS = (("XPlacement", "XPlaDevice", 1), ("XAdvance", "XAdvDevice", -1))


def _lookups(font, table, tag):
    layout = font[table].table
    indices = {i for r in layout.FeatureList.FeatureRecord if r.FeatureTag == tag
               for i in r.Feature.LookupListIndex}
    for index in sorted(indices):
        yield layout.LookupList.Lookup[index]


def substitution_tables(font, tag):
    for lookup in _lookups(font, "GSUB", tag):
        for sub in lookup.SubTable:
            yield getattr(sub, "ExtSubTable", sub).mapping


def position_values(font, tag):
    lookup, = _lookups(font, "GPOS", tag)
    if lookup.LookupType != 1:
        raise ValueError(f"Expected a SinglePos lookup for {tag}")
    values = {}
    for sub in lookup.SubTable:
        for i, name in enumerate(sub.Coverage.glyphs):
            values[name] = sub.Value if sub.Format == 1 else sub.Value[i]
    return lookup, values


def replace_single_pos(lookup, values, glyphs):
    lookup.SubTable = buildSinglePos(values, glyphs)
    lookup.SubTableCount = len(lookup.SubTable)


def region_indices(font, store, supports):
    """Return store-local indices in delta order, sharing identical axis supports."""
    tags = [axis.axisTag for axis in font["fvar"].axes]
    regions = store.VarRegionList
    indices = []
    for support in supports:
        region = buildVarRegion(support, tags)
        try:
            index = regions.Region.index(region)
        except ValueError:
            index = len(regions.Region)
            regions.Region.append(region)
        indices.append(index)
    regions.RegionCount = len(regions.Region)
    return indices


def append_var_data(store, indices, rows, *, optimize=True):
    outer = len(store.VarData)
    store.VarData.append(buildVarData(indices, rows, optimize=optimize))
    store.VarDataCount = len(store.VarData)
    return outer


def alternates(font):
    return {base: target for mapping in substitution_tables(font, "ss09")
            for base, target in mapping.items()}


def add_axis(font):
    # Resolve lazy tuples and stores while the file still has two axes.
    if [a.axisTag for a in font["fvar"].axes] != ["wght", "opsz"]:
        raise ValueError("Expected weight and optical size before adding PNWD")
    stores = [font[tag].table.VarStore for tag in ("HVAR", "VVAR", "GDEF", "BASE") if tag in font]
    stat = font["STAT"].table
    avar = font["avar"]
    for name in font.getGlyphOrder():
        font["gvar"].variations[name]
    axis = Axis()
    axis.axisTag = PUNCTUATION_AXIS
    axis.axisNameID = font["name"].addName("Punctuation Width", platforms=[(3, 1, 0x409)])
    font["name"].setName("約物幅", axis.axisNameID, 3, 1, 0x411)
    axis.minValue, axis.defaultValue, axis.maxValue = 50, DEFAULT, 100
    fvar = font["fvar"]
    fvar.axes.append(axis)
    for instance in fvar.instances:
        instance.coordinates[PUNCTUATION_AXIS] = DEFAULT
    avar.segments[PUNCTUATION_AXIS] = {-1: -1, 0: 0, 1: 1}
    record = ot.AxisRecord()
    record.AxisTag, record.AxisNameID = axis.axisTag, axis.axisNameID
    record.AxisOrdering = stat.DesignAxisCount
    stat.DesignAxisRecord.Axis.append(record)
    stat.DesignAxisCount += 1
    for store in stores:
        if not store:
            continue
        regions = store.VarRegionList
        for region in regions.Region:
            region.VarRegionAxis.append(buildVarRegionAxis((0, 0, 0)))
        regions.RegionAxisCount += 1


def _vary_halt(font, supports, moves):
    """Cancel the PNWD changes when halt selects the original narrow spacing."""
    lookup, values = position_values(font, "halt")
    store = font["GDEF"].table.VarStore
    outer = len(store.VarData)
    rows = []
    for name, pairs in moves.items():
        old = values[name]
        record = {}
        for i, (field, device, sign) in enumerate(HALT_FIELDS):
            record[field] = getattr(old, field, 0)
            record[device] = buildVarDevTable((outer << 16) | len(rows))
            rows.append([sign * pair[i] for pair in pairs])
        values[name] = buildValue(record)
    append_var_data(store, region_indices(font, store, supports), rows)
    replace_single_pos(lookup, values, font.getReverseGlyphMap())


def spacing_deltas(default, half, full):
    """PNWD endpoint deltas from the baked default. Common tracking cancels."""
    return half - default, full - default


def _punctuation_moves(font, char, name, alternate):
    """Return the left phantom and advance deltas for half and full width."""
    metrics = font["hmtx"].metrics
    width, left = metrics[name]
    narrow, bearing = metrics[alternate]
    em = font["head"].unitsPerEm
    minimum = em // 2
    # Follow ss09's asymmetric placement for opening/closing brackets.
    # Extrapolate its bearing slope in the opposite direction at full width.
    slope = (left - bearing) / (width - narrow)
    shifts = [round((target - width) * slope) for target in (minimum, em)]
    if char == "？":
        # Its ss09 alternate is wider than half an em. Center Regular
        # there: centering the Thin default overhangs at ExtraBold.
        glyphs = font.getGlyphSet(location={"wght": 400})
        pen = ControlBoundsPen(glyphs)
        glyphs[name].draw(pen)
        left, _, right, _ = pen.bounds
        shifts[0] = round((minimum - left - right) / 2)
    low, high = spacing_deltas(width, minimum, em)
    return (-shifts[0], low), (-shifts[1], high)


def punctuation_glyphs(font):
    cmap = font.getBestCmap()
    return {char: cmap[ord(char)] for char in PUNCTUATION}


def add_pnwd(font, *, punctuation=None):
    """Add PNWD after Micro. Reuse both optical deltas at the default width."""
    if punctuation is None:
        punctuation = punctuation_glyphs(font)
    add_axis(font)
    ss09 = alternates(font)
    hvar = font["HVAR"].table
    store = hvar.VarStore
    optical = [{"opsz": HIGH}, {"opsz": LOW}]
    widths = [{PUNCTUATION_AXIS: side} for side in (LOW, HIGH)]
    supports = widths + [size | width for size in optical for width in widths]
    indices = region_indices(font, store, optical + supports)
    rows = []
    moves = {}
    for char, name in punctuation.items():
        if name not in hvar.AdvWidthMap.mapping:  # Only fwid alternates survive in Latin.
            continue
        layers = font["gvar"].variations[name]
        moves[name] = list(_punctuation_moves(font, char, name, ss09[name]))
        row = []
        for size in optical:
            layer, = (v for v in layers if v.axes == size)
            # The precise masters translate the contours, while Micro and
            # refitted fullwidth alternates can move the left phantom instead.
            translation, = {p[0] for p in layer.coordinates[:-4] if p is not None} or {0}
            left, right = [(p or (0, 0))[0] for p in layer.coordinates[-4:-2]]
            row.append(right - left)
            # At both endpoints, cancel the optical offset and advance.
            moves[name].extend([(translation - left, left - right)] * 2)
        for support, (dx, dw) in zip(supports, moves[name], strict=True):
            layers.append(horizontal_phantoms(support, layer.coordinates, dx, dx + dw))
            row.append(dw)
        hvar.AdvWidthMap.mapping[name] = (len(store.VarData) << 16) | len(rows)
        rows.append(row)
    append_var_data(store, indices, rows)
    _vary_halt(font, supports, moves)
    if "vmtx" in font:
        add_vertical_forms(font, moves)
        add_vertical_spacing(font, widths)


def add_vertical_forms(font, moves):
    """Keep vertical centering independent of the renderer's advance source."""
    vert = list(substitution_tables(font, "vert"))
    vrt2 = list(substitution_tables(font, "vrt2"))
    replaced = {base for mapping in vert + vrt2 for base in mapping}
    copies = {name: name + ".vert" for name in moves if name not in replaced}
    # Noto shares a SingleSubst between vert and vrt2. Update each feature
    # once even if they stop sharing it or only vert is present.
    for tables in (vert, vrt2):
        if tables:
            tables[0].update(copies)
    for mapping in substitution_tables(font, "ss09"):
        mapping.update({dst: mapping[src] for src, dst in copies.items() if src in mapping})

    hvar = font["HVAR"].table
    heights = font["VVAR"].table.AdvHeightMap.mapping
    store = hvar.VarStore
    zero = append_var_data(store, [0], [[0]]) << 16
    glyf = font["glyf"]
    metrics = font["hmtx"], font["vmtx"]
    variations = font["gvar"].variations
    if set(copies.values()).intersection(font.getGlyphOrder()):
        raise ValueError("Punctuation copy would replace an existing vertical glyph")
    font.setGlyphOrder(font.getGlyphOrder() + list(copies.values()))
    font["maxp"].numGlyphs = len(font.getGlyphOrder())
    for src, dst in copies.items():
        glyf[dst] = deepcopy(glyf[src])
        for table in metrics:
            table[dst] = table[src]
        heights[dst] = heights[src]
        hvar.AdvWidthMap.mapping[dst] = zero
        # The width-specific horizontal bearings must never shift a vertical
        # copy sideways. Its vertical PNWD adjustment lives solely in GPOS.
        variations[dst] = [deepcopy(v) for v in variations[src] if PUNCTUATION_AXIS not in v.axes]
        for term in variations[dst]:
            # -L - (W + R - L)/2 == -(L + R)/2 - W/2. Micro's
            # symmetric tracking also averages to zero on these glyphs.
            left, right = [(p or (0, 0))[0] for p in term.coordinates[-4:-2]]
            term.coordinates[-4:-2] = [(round((left + right) / 2), 0)] * 2

    for tag in ("halt", "vhal"):
        lookup, values = position_values(font, tag)
        values.update({dst: values[src] for src, dst in copies.items() if src in values})
        replace_single_pos(lookup, values, font.getReverseGlyphMap())


def add_vertical_spacing(font, supports):
    """Keep optical tracking in vmtx/VVAR. Only the body cut varies in GPOS."""
    lookup, values = position_values(font, "vhal")
    for mapping in substitution_tables(font, "vert"):
        values.update({dst: values[src] for src, dst in mapping.items() if src in values})
    ss09 = alternates(font)
    store = font["GDEF"].table.VarStore
    rows = []

    def adjustment(half, default, residual):
        fields = {}
        for (field, device), target, base in zip(
            (("YPlacement", "YPlaDevice"), ("YAdvance", "YAdvDevice")), half, default, strict=True
        ):
            row = list(spacing_deltas(base, target, 0))
            if residual:
                fields[field] = target - base
                row = [-d for d in row]
            if any(row):
                if row not in rows:
                    rows.append(row)
                fields[device] = buildVarDevTable((len(store.VarData) << 16) | rows.index(row))
        return buildValue(fields)

    normal, remaining = {}, {}
    metrics = font["vmtx"]
    for name, value in values.items():
        height, top = metrics[name]
        # vhal removes half the body even for marks with a full UPM cell.
        # The direct masters already include tracking in both advances.
        half = value.YPlacement, value.YAdvance
        if metrics[ss09[name]] != (height + half[1], top - half[0]):
            raise ValueError(f"Inconsistent vertical ss09 for {name}")
        default = _scale_position_adjustment(half, RUNTIME_PALT_BASE_SCALE)
        metrics[name] = height + default[1], top - default[0]
        # The default PNWD cut can invalidate component metrics after the merge.
        _clear_conflicting_metrics(font, name)
        normal[name] = adjustment(half, default, residual=False)
        remaining[name] = adjustment(half, default, residual=True)

    indices = region_indices(font, store, supports)
    append_var_data(store, indices, rows)
    glyphs = font.getReverseGlyphMap()
    replace_single_pos(lookup, remaining, glyphs)
    gpos = font["GPOS"].table
    vert = next((r.Feature for r in gpos.FeatureList.FeatureRecord if r.FeatureTag == "vert"), None)
    if vert is None:
        # Latin subsetting removes the old Japanese vert lookup, but fwid
        # substitutions can still reach its punctuation.
        record = ot.FeatureRecord()
        record.FeatureTag = "vert"
        vert = record.Feature = ot.Feature()
        vert.LookupListIndex = []
        index = len(gpos.FeatureList.FeatureRecord)
        gpos.FeatureList.FeatureRecord.append(record)
        for script in gpos.ScriptList.ScriptRecord:
            if script.Script.DefaultLangSys:
                _append_feature_index(script.Script.DefaultLangSys, index)
            for language in script.Script.LangSysRecord:
                _append_feature_index(language.LangSys, index)
        _sort_feature_list_and_remap_langsys(gpos)
    vert.LookupListIndex.append(len(gpos.LookupList.Lookup))
    vert.LookupCount = len(vert.LookupListIndex)
    gpos.LookupList.Lookup.append(buildLookup(buildSinglePos(normal, glyphs)))
    gpos.LookupList.LookupCount = len(gpos.LookupList.Lookup)

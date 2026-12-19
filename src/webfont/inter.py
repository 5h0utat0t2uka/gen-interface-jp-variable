"""Use native Inter 4.1 data in the shared Latin web subset."""
from math import ceil, floor
from pathlib import Path

import uharfbuzz as hb
from fontTools import subset
from fontTools.misc.fixedTools import floatToFixedToFloat
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.models import VariationModel, supportScalar
from fontTools.varLib.varStore import (
    NO_VARIATION_INDEX, Object_collect_device_varidxes, OnlineVarStoreBuilder, VarStoreInstancer,
)

from font.build import INTER_VARIABLE, INTER_VARIABLE_EDGE_WEIGHTS, WEIGHTS
from webfont.variations import rebase_variations

# avar v1 requires (-1,-1) and (1,1). Leave one unit outside each CSS
# endpoint so 100 and 800 can land *inside* Inter's original design space.
LATIN_BOUNDS = (99, 400, 801)
_GRID = 1 << 14

# Inter assigns the same outlines to these modifier letters and the closing
# quotes. Dropping the aliases can change quote rasterization in Chromium.
# Only the internal cmap needs them. CSS keeps each character in one range.
QUOTE_ALIASES = {0x02BC: 0x2019, 0x02EE: 0x201D}


def inter_weight(weight):
    """Interpolate between the two adjusted extremes and their neighbours."""
    thin = INTER_VARIABLE_EDGE_WEIGHTS["Thin"]["wght"]
    bold = INTER_VARIABLE_EDGE_WEIGHTS["ExtraBold"]["wght"]
    if weight < 200:
        return thin + (weight - 100) * (200 - thin) / 100
    if weight > 700:
        return 700 + (weight - 700) * (bold - 700) / 100
    return weight


def weight_map():
    """Bracket each integer CSS weight on the F2DOT14 grid."""
    source = hb.Font(hb.Face(Path(INTER_VARIABLE).read_bytes()))
    low, default, high = LATIN_BOUNDS
    mapping = {-1: -1, 1: 1}
    peaks = {}
    for weight in range(100, 801):
        source.set_variations({"wght": inter_weight(weight)})
        target = source.get_var_coords_normalized()[1]  # Inter order: opsz, wght
        x = (weight - default) * _GRID / (default - low if weight < default else high - default)
        mapping[floor(x) / _GRID] = mapping[ceil(x) / _GRID] = target
        peaks[weight] = target
    return mapping, peaks


def _prepare_inter(inter, font, options):
    """Resolve merge-time aliases before loading tables that use glyph IDs."""
    if [a.axisTag for a in font["fvar"].axes] != ["wght", "opsz"] or "avar" in font:
        raise ValueError("Expected the unmodified desktop axis for the Latin subset")
    if [a.axisTag for a in inter["fvar"].axes] != ["opsz", "wght"]:
        raise ValueError("Unexpected Inter axis order")
    if inter["head"].unitsPerEm != font["head"].unitsPerEm:
        raise ValueError("Incompatible Inter units per em")
    # The merged font resolves collisions with .lat and .sub. Four
    # superscript digits are named by Unicode in the merged GSUB closure.
    names = set(font.getGlyphOrder())
    aliases = {"one.sups": "uni00B9", "two.sups": "uni00B2",
               "three.sups": "uni00B3", "four.sups": "uni2074"}
    order = [next((n + suffix for suffix in (".lat", ".sub") if n + suffix in names),
                  aliases.get(n, n)) for n in inter.getGlyphOrder()]
    if len(order) != len(set(order)):
        raise ValueError("Ambiguous Inter glyph aliases")
    inter.setGlyphOrder(order)
    worker = subset.Subsetter(options=options)
    worker.populate(unicodes=font.getBestCmap())
    worker.subset(inter)
    if inter.getBestCmap() != font.getBestCmap() or not set(inter.getGlyphOrder()) <= names:
        raise ValueError("Inter glyph closure does not match the Latin subset")
    # PairPos coverages and second glyphs must be sorted by final GID.
    inter.reorderGlyphs(sorted(inter.getGlyphOrder(), key=font.getGlyphID))


def _model(peaks):
    # The remaining glyphs (e.g. full-width alternates) were built on the
    # desktop axis. Refit their existing deltas at all 16 master positions.
    locations, targets = [], []
    for size in (0, 1):
        for w, _, _ in WEIGHTS:
            old = floatToFixedToFloat((w - 400) / (300 if w < 400 else 400), 14)
            locations.append({"wght": old, "opsz": size})
            targets.append({"wght": peaks[w], "opsz": size})
    model = VariationModel(targets, axisOrder=["wght", "opsz"],
                           axisRanges={"wght": (peaks[100], peaks[800]), "opsz": (0, 1)})
    return locations, model


def _refit(layers, locations, model):
    if not layers:
        return []
    vectors = [GlyphCoordinates(v.coordinates) for v in layers]
    values = []
    for location in locations:
        total = GlyphCoordinates.zeros(len(vectors[0]))
        for v, vec in zip(layers, vectors, strict=True):
            factor = supportScalar(location, v.axes)
            if factor:
                total += vec * factor
        values.append(total)

    def rounded(vector):
        vector.toInt()
        return vector

    deltas = model.getDeltas(values, round=rounded)
    return [TupleVariation(dict(support), list(delta))
            for support, delta in zip(model.supports, deltas, strict=True)
            if support and any(x or y for x, y in delta)]


def _copy_store(builder, source, axes, indices, refit=None):
    """Reindex the referenced records, converting axes by tag, never by position."""
    mapping = {}
    if refit:
        locations, model = refit
        builder.setModel(model)
        old = VarStoreInstancer(source, axes)
    for index in sorted(set(indices)):
        if index == NO_VARIATION_INDEX:
            mapping[index] = index
        elif refit:
            values = []
            for loc in locations:
                old.setLocation(loc)
                values.append(old[index])
            _, mapping[index] = builder.storeMasters(values, round=otRound)
        else:
            data = source.VarData[index >> 16]
            regions = source.VarRegionList.Region
            builder.setSupports([regions[i].get_support(axes) for i in data.VarRegionIndex])
            mapping[index] = builder.storeDeltas(data.Item[index & 0xFFFF])
    return mapping


def _widths(font, inter, names, refit):
    builder = OnlineVarStoreBuilder(["wght", "opsz"])
    table = font["HVAR"].table
    for source, selected in ((font, set(font.getGlyphOrder()) - names), (inter, names)):
        hvar = source["HVAR"].table
        if hvar.LsbMap or hvar.RsbMap or not hvar.AdvWidthMap:
            raise ValueError("Unexpected HVAR mapping")
        widths = hvar.AdvWidthMap.mapping
        mapping = _copy_store(builder, hvar.VarStore, source["fvar"].axes,
                              (widths[n] for n in selected), refit if source is font else None)
        for name in selected:
            table.AdvWidthMap.mapping[name] = mapping[widths[name]]
    table.VarStore = builder.finish()


def _coverage(lookup):
    return {n for sub in lookup.SubTable
            for n in getattr(sub, "ExtSubTable", sub).Coverage.glyphs}


def _positioning(font, inter, refit):
    """Keep the merged scripts, feature indices and Japanese positioning."""
    target = font["GPOS"].table
    native = inter["GPOS"].table
    lookups = target.LookupList.Lookup
    replace = {}
    for lookup in native.LookupList.Lookup:
        matches = [i for i, other in enumerate(lookups)
                   if lookup.LookupType == other.LookupType and _coverage(lookup) == _coverage(other)]
        if len(matches) != 1 or matches[0] in replace or lookups[matches[0]].LookupFlag != lookup.LookupFlag:
            raise ValueError("Cannot identify unique Inter positioning lookup")
        replace[matches[0]] = lookup

    gdef = font["GDEF"].table
    source = inter["GDEF"].table
    if gdef.GlyphClassDef or gdef.MarkGlyphSetsDef or source.MarkGlyphSetsDef:
        raise ValueError("Unexpected Latin class or mark filtering data")
    gdef.GlyphClassDef = source.GlyphClassDef
    builder = OnlineVarStoreBuilder(["wght", "opsz"])
    # Drop the obsolete variation indices before collecting the remaining ones.
    for i in replace:
        lookups[i] = None
    for obj, store, vf in ((target, gdef.VarStore, font), (native, source.VarStore, inter)):
        indices = set()
        obj.collect_device_varidxes(indices)
        mapping = _copy_store(builder, store, vf["fvar"].axes, indices,
                              refit if vf is font else None)
        obj.remap_device_varidxes(mapping)
    for i, lookup in replace.items():
        lookups[i] = lookup
    gdef.VarStore = builder.finish()


def use_native_inter(font, options, protected):
    cmap = font.getBestCmap()
    if any(cmap.get(alias) != cmap[quote] for alias, quote in QUOTE_ALIASES.items()):
        raise ValueError("Unexpected Inter quotation mark aliases")
    with TTFont(INTER_VARIABLE) as inter:
        _prepare_inter(inter, font, options)
        _install(font, inter, protected)


def _install(font, inter, protected):
    mapping, peaks = weight_map()
    refit = _model(peaks)
    names = set(inter.getGlyphOrder()) - {".notdef"}
    glyphs = font["glyf"]
    data = font["gvar"].variations
    for name in font.getGlyphOrder():
        if name in names:
            glyphs[name] = inter["glyf"][name]
            font["hmtx"][name] = inter["hmtx"][name]
            data[name] = inter["gvar"].variations[name]
        else:
            data[name] = _refit(data[name], *refit)
    rebase_variations(font, preserve=protected | names, linearize=False,
                      bounds=(peaks[100], peaks[800]))
    _widths(font, inter, names, refit)
    _positioning(font, inter, refit)
    # BASE retains the merged baselines. Vertical advances only depend on opsz.
    if "VVAR" in font and any(r.VarRegionAxis[0].PeakCoord
                              for r in font["VVAR"].table.VarStore.VarRegionList.Region):
        raise ValueError("Unexpected weight-dependent vertical metrics")
    base = font["BASE"].table
    indices = set()
    Object_collect_device_varidxes(base, indices)
    builder = OnlineVarStoreBuilder(["wght", "opsz"])
    base.remap_device_varidxes(_copy_store(builder, base.VarStore, font["fvar"].axes, indices, refit))
    base.VarStore = builder.finish()
    axis = font["fvar"].axes[0]
    axis.minValue, axis.defaultValue, axis.maxValue = LATIN_BOUNDS
    font["avar"] = newTable("avar")
    font["avar"].segments = {"wght": mapping, "opsz": {-1: -1, 0: 0, 1: 1}}

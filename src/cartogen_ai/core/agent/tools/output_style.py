"""Default look for outputs that used to arrive in QGIS's raw defaults (visualization gap analysis, 2026-10-01).

Measured gaps this closes (see docs/VISUALIZATION_AND_ANALYSIS_GAP_ANALYSIS_2026-10-01.md):
- fetch_worldpop_population, hotspot_analysis and interpolate_surface added a raster with NO renderer call, so a population
  or density surface came up in QGIS's default grey stretch -- the reach figures and exposure numbers sat on top of an
  unreadable grey block.
- run_allowlisted_processing_algorithm styled nothing it created.
- load_tabular_data_as_layer drew points in a random default colour.

The pure half (ramp stops, labels, role mapping) is unit tested offline. The QGIS half uses the raster shader API the
repo already runs against QGIS 4.2.2 (raster_tools.apply_raster_stretch resolves the same enums) and is covered by
tests/test_output_style_live.py in CI.
"""
import re
from ...logger import log_event

try:
    from qgis.core import (
        QgsColorRampShader, QgsMarkerSymbol, QgsRasterShader, QgsSingleBandPseudoColorRenderer, QgsSingleSymbolRenderer,
        QgsWkbTypes,
    )
    from qgis.PyQt.QtGui import QColor
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

# kind -> [(fraction of the maximum, (r, g, b, a))]. Population and density are heavy-tailed, so the stops crowd toward the
# low end; the first stop (the zero value) is fully transparent so empty land shows the basemap.
RASTER_RAMPS = {
    "population": [
        (0.0, (255, 255, 204, 0)), (0.002, (255, 255, 204, 150)), (0.02, (254, 217, 118, 200)),
        (0.1, (253, 141, 60, 220)), (0.3, (227, 26, 28, 235)), (0.6, (177, 0, 38, 245)), (1.0, (103, 0, 13, 255)),
    ],
    "density": [
        (0.0, (255, 245, 235, 0)), (0.05, (254, 224, 144, 160)), (0.25, (253, 174, 97, 210)),
        (0.5, (244, 109, 67, 235)), (0.75, (215, 48, 39, 245)), (1.0, (165, 0, 38, 255)),
    ],
    # A continuous surface (interpolated values, slope, aspect): fully opaque, perceptually ordered.
    "surface": [
        (0.0, (68, 1, 84, 255)), (0.25, (59, 82, 139, 255)), (0.5, (33, 144, 140, 255)),
        (0.75, (93, 201, 99, 255)), (1.0, (253, 231, 37, 255)),
    ],
}

# Allowlisted algorithm -> how its OUTPUT should look.
ALGORITHM_VECTOR_ROLES = {
    "buffer": "proximity_buffer", "convexhull": "proximity_buffer", "voronoipolygons": "proximity_buffer",
    "delaunaytriangulation": "proximity_buffer",
    "clip": "selection_overlay", "intersection": "selection_overlay", "difference": "selection_overlay",
    "symmetricaldifference": "selection_overlay", "union": "selection_overlay", "dissolve": "selection_overlay",
    "extractbylocation": "selection_overlay",
    "shortestpathpointtopoint": "route_line", "shortestpathpointtolayer": "route_line",
    "serviceareafrompoint": "route_line",
}
ALGORITHM_RASTER_KINDS = {
    "slope": "surface", "aspect": "surface", "rastercalculator": "surface", "idwinterpolation": "surface",
    "tininterpolation": "surface", "cellstatistics": "surface", "reclassifybytable": "surface",
    "heatmapkerneldensityestimation": "density",
}
# Integration audit 2026-10-16: only ~8 algorithms had a look, so the outputs of the 66 raster-family, the GRASS and the mesh algorithms that
# arrived with packages D, I and the gap-closing work opened as plain greyscale. These add the ones whose result is a continuous surface or
# a distance/cost/density field, where a colour ramp over the band's own range reads better than grey. Deliberately NOT listed: hillshade and
# shaded-relief outputs (grey is right), classified or categorical results (r.clump, r.geomorphon, r.watershed, r.stream.extract, sieve,
# reclass, boolean/logical rasters, viewshed): a continuous ramp on class codes would imply an order that is not there.
ALGORITHM_RASTER_KINDS.update({
    "roughness": "surface", "tpitopographicpositionindex": "surface", "triterrainruggednessindex": "surface", "ruggednessindex": "surface",
    "totalcurvature": "surface", "proximity": "surface", "fillsinkswangliu": "surface", "fillnodata": "surface",
    "gridaverage": "surface", "griddatametrics": "surface", "gridinversedistance": "surface", "gridinversedistancenearestneighbor": "surface",
    "gridlinear": "surface", "gridnearestneighbor": "surface", "rastergaussianblur": "surface", "rasterfeaturepreservingsmoothing": "surface",
    "rescaleraster": "surface", "dtmslopebasedfilter": "surface", "cellstackpercentile": "surface", "rasterrank": "surface",
    "r.slope.aspect": "surface", "r.cost": "surface", "r.walk.rast": "surface", "r.walk.coords": "surface", "r.walk.points": "surface",
    "r.grow.distance": "surface", "r.fillnulls": "surface", "r.fill.stats": "surface", "r.fill.dir": "surface", "r.resamp.bspline": "surface",
    "r.resamp.interp": "surface", "r.resamp.rst": "surface", "r.resamp.stats": "surface", "r.surf.contour": "surface", "r.surf.fractal": "surface",
    "r.surf.gauss": "surface", "r.surf.idw": "surface", "r.surf.random": "surface", "r.random.surface": "surface", "r.param.scale": "surface",
    "r.topidx": "surface", "r.sun.insoltime": "surface", "r.sun.incidout": "surface", "r.sunhours": "surface", "r.plane": "surface",
    "meshrasterize": "surface", "v.kernel.rast": "density",
})
ALGORITHM_VECTOR_ROLES.update({
    "v.buffer": "proximity_buffer", "v.hull": "proximity_buffer", "v.voronoi": "proximity_buffer", "v.delaunay": "proximity_buffer",
    "v.overlay": "selection_overlay", "v.dissolve": "selection_overlay",
    "v.net.iso": "route_line", "v.net.spanningtree": "route_line", "v.net.steiner": "route_line",
})
# Field-name candidates for an automatic label, best first (matched case-insensitively). Only names a person would read.
LABEL_FIELD_CANDIDATES = ("name", "name_en", "facility_name", "facility", "site_name", "adm3_en", "adm2_en", "adm1_en",
                          "admin3name_en", "admin2name_en", "admin1name_en", "shapename", "name_1", "name_2", "title",
                          "label", "name_ar",
                          # OCHA COD-AB layers from HDX name their areas adm1_name / adm2_name / ... (rc11 smoke test S5: the
                          # governorates were not labelled because none of the names above match these).
                          "adm1_name", "adm2_name", "adm3_name", "adm4_name", "adm0_name")
AUTO_LABEL_MAX_FEATURES = 60          # above this a label layer is a cloud; the user can ask for labels explicitly
POINT_STYLE = {"color": "#1d6fa5", "outline": "#ffffff", "size": "2.6"}


def ramp_stops(kind, vmax, vmin=0.0):
    """[(value, (r,g,b,a), label)] for a raster ramp, values ascending between vmin and vmax. Pure.

    Population/density ramps start at 0 (transparent); a surface ramp spans vmin..vmax. A non-positive range returns
    a single opaque stop pair so a flat raster still draws."""
    base = RASTER_RAMPS.get(kind) or RASTER_RAMPS["surface"]
    try:
        top = float(vmax)
        low = float(vmin)
    except (TypeError, ValueError):
        top, low = 1.0, 0.0
    if kind in ("population", "density"):
        low = 0.0
    if top <= low:
        top = low + 1.0
    stops, last = [], None
    for fraction, rgba in base:
        value = low + fraction * (top - low)
        if last is not None and value <= last:
            continue
        stops.append((value, rgba, _label(value)))
        last = value
    return stops


def _label(value):
    v = float(value)
    if abs(v) >= 100:
        return f"{v:,.0f}"
    if abs(v) >= 1:
        return f"{v:.1f}"
    return f"{v:.3g}"


# What the colour-bar legend shows beside its numbers: a unit suffix where the values have one, otherwise words for the
# two ends of a relative scale.
RASTER_LEGEND = {"population": {"suffix": " people/cell"}, "density": {"min": "low", "max": "high"},
                 "surface": {"min": "low", "max": "high"}}
ALGORITHM_RASTER_LEGEND = {"slope": {"suffix": " \u00b0"}, "aspect": {"suffix": " \u00b0"}}


def legend_spec_for(kind, alg_id=None):
    """{'suffix'|'min'|'max': text} for a raster's colour-bar legend. Pure."""
    short = str(alg_id or "").split(":")[-1]
    return ALGORITHM_RASTER_LEGEND.get(short) or RASTER_LEGEND.get(kind) or RASTER_LEGEND["surface"]


def choose_label_field(field_names):
    """The field to label by, or None. Pure. Prefers LABEL_FIELD_CANDIDATES in order; never an id/code field."""
    lowered = {str(n).lower(): n for n in field_names or []}
    for candidate in LABEL_FIELD_CANDIDATES:
        if candidate in lowered:
            return lowered[candidate]
    return None


_GENERIC_LABEL_RE = re.compile(
    r"^\s*(?:origin|origin point|origin location|point|facility|location|feature|site)?\s*(?:\(.*\))?\s*\d*\s*$", re.IGNORECASE)


def is_generic_label_value(value):
    """True for an empty or placeholder name ("Point", "Origin Point", "Point (4902068.0, 1799912.0)"). Pure.

    rc11 smoke test (#120): a scratch origin layer's `name` field held only such placeholders, so automatic labels printed
    "Origin Point", "Point" and a coordinate pair over the map. A layer whose names are ALL placeholders is not labelled."""
    return value is None or bool(_GENERIC_LABEL_RE.match(str(value)))


def should_auto_label(feature_count, field_names, limit=AUTO_LABEL_MAX_FEATURES):
    """(label?, field). Label only a small layer that has a readable name field. Pure."""
    field = choose_label_field(field_names)
    try:
        count = int(feature_count)
    except (TypeError, ValueError):
        return False, None
    if field is None or count <= 0 or count > limit:
        return False, None
    return True, field


def algorithm_short_name(alg_id):
    return str(alg_id or "").split(":")[-1]


def vector_role_for(alg_id):
    return ALGORITHM_VECTOR_ROLES.get(algorithm_short_name(alg_id))


def raster_kind_for(alg_id):
    return ALGORITHM_RASTER_KINDS.get(algorithm_short_name(alg_id))


# ----------------------------------------------------------- QGIS half --

def style_continuous_raster(layer, kind="surface", band=1, alg_id=None):
    """Pseudocolour renderer from RASTER_RAMPS[kind] over the band's own min/max. Returns True when applied."""
    if not QGIS_AVAILABLE or layer is None:
        return False
    from .raster_tools import _COLOR_RAMP_SHADER_ITEM, _RAMP_INTERPOLATED
    if _COLOR_RAMP_SHADER_ITEM is None or _RAMP_INTERPOLATED is None:
        return False
    provider = layer.dataProvider()
    stats = provider.bandStatistics(band)
    vmin, vmax = stats.minimumValue, stats.maximumValue
    stops = ramp_stops(kind, vmax, vmin)
    shader = QgsColorRampShader(stops[0][0], stops[-1][0])
    shader.setColorRampType(_RAMP_INTERPOLATED)
    shader.setColorRampItemList([
        _COLOR_RAMP_SHADER_ITEM(value, QColor(*rgba), label) for value, rgba, label in stops])
    _set_unit_legend(shader, legend_spec_for(kind, alg_id))
    raster_shader = QgsRasterShader()
    raster_shader.setRasterShaderFunction(shader)
    renderer = QgsSingleBandPseudoColorRenderer(provider, band, raster_shader)
    set_renderer_range(renderer, stops[0][0], stops[-1][0])
    layer.setRenderer(renderer)
    layer.triggerRepaint()
    send_under_vectors(layer)
    return True


def set_renderer_range(renderer, low, high):
    """Records the stretch range on a single-band pseudo-colour renderer, not only on its shader.

    rc15 hand test D08 (2026-10-06): after apply_raster_stretch and a project save, the saved XML had classificationMin="nan" and
    classificationMax="nan" on the renderer and the reopened legend read nan/nan, although the colour items kept 35-214. The
    renderer's own range defaults to NaN and is what gets serialised and drawn in the legend; only the shader had been given the
    range. Best-effort and never raises: a QGIS build without these setters keeps the previous behaviour. Not re-run in a real
    QGIS session from the sandbox."""
    try:
        renderer.setClassificationMin(float(low))
        renderer.setClassificationMax(float(high))
        return True
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="set_renderer_range", error_class=type(_exc).__name__, error=True)
        return False


def send_under_vectors(layer):
    """Moves a raster result below every vector layer (still above the basemap) so it cannot hide the analysis on top of it.

    A fetched population raster landed on top of the cost-banded roads, the reach polygon and the classified facilities on the
    rc10 smoke test and painted over them. Only a top-level raster node is moved; visibility is kept. Never raises: ordering
    is cosmetic."""
    try:
        from qgis.core import QgsMapLayer, QgsProject
        root = QgsProject.instance().layerTreeRoot()
        node = root.findLayer(layer.id())
        if node is None or node.parent() is not root:
            return False
        children = root.children()
        last_vector = -1
        for i, child in enumerate(children):
            child_layer = getattr(child, "layer", lambda: None)()
            if child_layer is not None and child is not node and child_layer.type() == QgsMapLayer.LayerType.VectorLayer:
                last_vector = i
        if last_vector < 0 or children.index(node) > last_vector:
            return False                                   # no vectors yet, or already below them
        checked = node.itemVisibilityChecked()
        moved = root.insertChildNode(last_vector + 1, node.clone())
        root.removeChildNode(node)
        if moved is not None:
            moved.setItemVisibilityChecked(checked)
        return True
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="send_under_vectors", error_class=type(_exc).__name__, error=True)
        return False


def _set_unit_legend(shader, spec):
    """Continuous colour-bar legend whose numbers carry the unit (QgsColorRampLegendNodeSettings, QGIS >= 3.18).

    The class has no title setter (the first CI run said so: the earlier setTitle call raised and the swallowed error
    meant NO unit was applied), so the unit goes in the label suffix, or in min/max words for a relative scale.
    Best-effort: an older/odd build keeps the plain labelled entries. Returns True when applied."""
    try:
        from qgis.core import QgsColorRampLegendNodeSettings
        legend = QgsColorRampLegendNodeSettings()
        legend.setUseContinuousLegend(True)
        if spec.get("suffix"):
            legend.setSuffix(spec["suffix"])
        if spec.get("min"):
            legend.setMinimumLabel(spec["min"])
        if spec.get("max"):
            legend.setMaximumLabel(spec["max"])
        shader.setLegendSettings(legend)
        return True
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="_set_unit_legend", error_class=type(_exc).__name__, error=True)
        return False


def style_auto_labels(layer, limit=AUTO_LABEL_MAX_FEATURES):
    """Label a small named layer (facilities, admin areas) with its name field. Returns the field used, or None.

    Reuses apply_labels' halo/placement so automatic and requested labels look the same; large layers are skipped
    (a label cloud hides the map) and the user can still ask for labels explicitly."""
    if not QGIS_AVAILABLE or layer is None or not hasattr(layer, "featureCount") or hasattr(layer, "bandCount"):
        return None
    try:
        ok, field = should_auto_label(layer.featureCount(), [f.name() for f in layer.fields()], limit)
        if not ok:
            return None
        if all(is_generic_label_value(f[field]) for f in layer.getFeatures()):
            return None
        from .vector_tools import apply_labels
        from qgis.core import QgsProject
        if QgsProject.instance().mapLayer(layer.id()) is None:
            return None
        res = apply_labels(layer.name(), target_field=field, font_size=9)
        return field if isinstance(res, dict) and not res.get("error") else None
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="style_auto_labels", error_class=type(_exc).__name__, error=True)
        return None


ZOOM_LABEL_MAX_FEATURES = 2000       # beyond this even zoomed-in labels are slow to place; the user can still ask for them
ZOOM_LABEL_SCALE = 1_000_000         # labels appear when zoomed in to 1:1,000,000 or closer


def style_zoom_labels(layer, limit=ZOOM_LABEL_MAX_FEATURES, scale=ZOOM_LABEL_SCALE):
    """Name labels that show only when zoomed in, for a named layer too big to label at country scale. Returns the field used, or None.

    GitHub #127, rc48 OI-127 (2026-10-24): a downloaded ADM2 layer (about 330 districts) got no labels, because style_auto_labels skips
    anything over AUTO_LABEL_MAX_FEATURES (a label cloud hides the map). The screenshot shows a bare outline map with no names at all. Scale-
    dependent labels give both: no cloud at country scale, names as soon as the user zooms in. Not re-run in a real QGIS session here; the live
    test in CI is its first execution."""
    if not QGIS_AVAILABLE or layer is None or not hasattr(layer, "featureCount") or hasattr(layer, "bandCount"):
        return None
    try:
        ok, field = should_auto_label(layer.featureCount(), [f.name() for f in layer.fields()], limit)
        if not ok or all(is_generic_label_value(f[field]) for f in layer.getFeatures()):
            return None
        from qgis.core import QgsProject
        if QgsProject.instance().mapLayer(layer.id()) is None:
            return None
        from .vector_tools import apply_labels
        res = apply_labels(layer.name(), target_field=field, font_size=9)
        if not isinstance(res, dict) or res.get("error"):
            return None
        labeling = layer.labeling()
        settings = labeling.settings()
        settings.scaleVisibility = True
        settings.minimumScale = float(scale)
        settings.maximumScale = 0.0
        labeling.setSettings(settings)
        layer.triggerRepaint()
        return field
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="style_zoom_labels", error_class=type(_exc).__name__, error=True)
        return None


def style_points_default(layer):
    """One consistent point look (blue, white halo) instead of a random default colour. Returns True when applied."""
    if not QGIS_AVAILABLE or layer is None:
        return False
    symbol = QgsMarkerSymbol.createSimple({
        "name": "circle", "color": POINT_STYLE["color"], "outline_color": POINT_STYLE["outline"],
        "outline_width": "0.4", "size": POINT_STYLE["size"]})
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))
    layer.triggerRepaint()
    return True


def style_algorithm_output(layer, alg_id):
    """Styles a Processing output by what the algorithm made. Returns a short label of what was applied, or None."""
    if not QGIS_AVAILABLE or layer is None:
        return None
    if hasattr(layer, "bandCount"):                       # raster
        kind = raster_kind_for(alg_id)
        return f"raster:{kind}" if kind and style_continuous_raster(layer, kind, alg_id=alg_id) else None
    role = vector_role_for(alg_id)
    try:
        from ..map_intelligence import process_map_output
        if role:
            process_map_output(layer, output_role=role)
            return f"vector:{role}"
        if QgsWkbTypes.geometryType(layer.wkbType()) == QgsWkbTypes.GeometryType.PointGeometry:
            if not style_points_default(layer):
                return None
            style_auto_labels(layer)
            return "points"
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="style_algorithm_output", error_class=type(_exc).__name__, error=True)
        return None
    return None

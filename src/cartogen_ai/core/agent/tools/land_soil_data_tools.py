"""Global land cover and soil texture for runoff and exposure work: ESA WorldCover (10 m) and ISRIC SoilGrids (250 m). No key for either.

Why (2026-12-05 source inspection, accepted the same day): the flood-study registry listed both as 'not built' and the design-flood tool refuses to invent a curve number or runoff coefficient, so
a person had to find, download and read these by hand. These two tools bring them in with the facts needed to use them honestly.

  fetch_worldcover        a window of ESA WorldCover 2021 land cover as a raster in the project (the official class colours applied), with the share of each class in the window or inside a polygon
                          layer such as a delineated basin.
  fetch_soilgrids_texture sand, silt and clay by depth at a point, with SoilGrids' own uncertainty, and the USDA texture class computed from them.

What they will not do, and why it matters: neither gives a curve number or a hydrologic soil group. The curve number needs the soil group AND the cover type, a table the engineer chooses, and the soil
group needs saturated conductivity and the depth to a restrictive layer, which a global texture map does not hold. The replies say so. WorldCover is a classification from satellite images (ESA
reports an overall accuracy of about 75 to 77 percent, lower for some classes: read the product validation report before relying on a class); SoilGrids is a machine-learning prediction at 250 m
with wide uncertainty, a point value is not a measurement at the point.
Honest status: both services were read live on 2026-12-05 (a WorldCover tile answered a ranged read; SoilGrids answered a combined property and depth query); the parsers and the texture rule are
tested offline; the raster build runs in the live job."""
import datetime
import math
import os

from ...models.confidence import set_layer_confidence
from ...net import build_request as _net_build_request
from ...net import read_capped as _read_capped
from ._paths import resolve_output_path, temp_location_note
from ._urllib_retry import urlopen_with_retry
from .registry import register_tool

try:
    from qgis.core import QgsProject, QgsRasterLayer
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

WORLDCOVER_BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
WORLDCOVER_PRODUCT = "ESA WorldCover 10 m 2021 v200"
WORLDCOVER_ATTRIBUTION = "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium"
WORLDCOVER_LICENCE = "CC BY 4.0 (ESA WorldCover); confirm the current terms on esa-worldcover.org before redistributing"
WORLDCOVER_CAVEAT = ("A classification of satellite images: ESA reports an overall accuracy of about 75 to 77 percent, lower for some classes (read the product validation report). A class is not a survey of the "
                     "ground, and it is not a curve number or a runoff coefficient.")
WORLDCOVER_CLASSES = {10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up", 60: "Bare / sparse vegetation", 70: "Snow and ice", 80: "Permanent water bodies",
                      90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen"}
MAX_RADIUS_KM = 20.0
MAX_CELLS = 30_000_000
SOILGRIDS_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"
SOILGRIDS_DEPTHS = ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm")
SOILGRIDS_CITATION = "Poggio, L. et al. (2021) SoilGrids 2.0: producing soil information for the globe with quantified spatial uncertainty. SOIL 7, 217-240 (ISRIC World Soil Information, CC BY 4.0)"
_NO_HSG = ("This is a TEXTURE, not a hydrologic soil group: the group needs saturated hydraulic conductivity and the depth to a restrictive layer, which a global texture map does not hold. Take the group "
           "from the local soil survey (in the US, NRCS Web Soil Survey) and the curve number from the engineer's own table for that group and the land cover.")


class DataError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------------------------------------
# WorldCover
# ---------------------------------------------------------------------------------------------------------------------------------------------
def worldcover_tile(lat, lon):
    """Name of the 3-degree WorldCover tile whose south-west corner holds the point, e.g. 'N39W078'. Pure."""
    south, west = math.floor(lat / 3) * 3, math.floor(lon / 3) * 3
    return f"{'N' if south >= 0 else 'S'}{abs(south):02d}{'E' if west >= 0 else 'W'}{abs(west):03d}"


def worldcover_url(tile):
    return f"{WORLDCOVER_BASE}ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"


def tiles_for_box(west, south, east, north):
    """Tile names touching a box; an edge exactly on a tile edge does not pull in the next tile. Pure."""
    names = []
    lat = math.floor(south / 3) * 3
    while lat < north:
        lon = math.floor(west / 3) * 3
        while lon < east:
            names.append(worldcover_tile(lat, lon))
            lon += 3
        lat += 3
    return names


def box_around(lat, lon, radius_km):
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def class_shares(counts, cell_km2):
    """[{'code', 'name', 'cells', 'area_km2', 'percent'}] largest first, from {code: cells}; a code that is not a WorldCover class keeps its number as its name. Pure."""
    total = sum(counts.values()) or 1
    rows = [{"code": int(code), "name": WORLDCOVER_CLASSES.get(int(code), f"code {int(code)}"), "cells": int(n), "area_km2": round(n * cell_km2, 3), "percent": round(100.0 * n / total, 1)}
            for code, n in counts.items() if n]
    rows.sort(key=lambda r: r["cells"], reverse=True)
    return rows


def _plan_box(box):
    """({'box', 'tiles'}, None) or (None, refusal) for an explicit (west, south, east, north) window. Pure."""
    import math
    if not all(math.isfinite(v) for v in box):
        return None, "The polygon layer's extent is not a finite area, so no window can be planned."      # NaN would slip past the cell-count test below and crash tiles_for_box (audit 2026-12-05)
    cells = (box[2] - box[0]) * 12000 * (box[3] - box[1]) * 12000
    if cells > MAX_CELLS:
        return None, f"The window would be about {cells:,.0f} cells at 10 m (limit {MAX_CELLS:,}); the polygon is too large for one window."
    if box[1] < -60 or box[3] > 84:
        return None, "WorldCover covers latitudes 60 S to 84 N; the polygon reaches outside that."
    return {"box": box, "tiles": tiles_for_box(*box)}, None


def _mask_box(mask_layer, margin=0.02):
    """((west, south, east, north), None) of a polygon layer's extent in degrees plus a small margin, or (None, message). Main thread."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsVectorLayer
    found = QgsProject.instance().mapLayersByName(str(mask_layer))
    if not found or not isinstance(found[0], QgsVectorLayer):
        return None, f"The polygon layer '{mask_layer}' was not found in the project."
    rect = QgsCoordinateTransform(found[0].crs(), QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance()).transformBoundingBox(found[0].extent())
    if rect.isEmpty():
        return None, f"The layer '{mask_layer}' has no extent."
    dx, dy = rect.width() * margin, rect.height() * margin
    return (rect.xMinimum() - dx, rect.yMinimum() - dy, rect.xMaximum() + dx, rect.yMaximum() + dy), None


def _plan(lat, lon, radius_km):
    try:
        lat, lon, radius_km = float(lat), float(lon), float(radius_km)
    except (TypeError, ValueError):
        return None, "lat, lon and radius_km must be numbers."
    if not (-60 <= lat <= 84 and -180 <= lon <= 180):
        return None, "WorldCover covers latitudes 60 S to 84 N; the point is outside that."
    if not 0 < radius_km <= MAX_RADIUS_KM:
        return None, f"radius_km must be between 0 and {MAX_RADIUS_KM:g} (a 10 m raster of a larger area is very large)."
    box = box_around(lat, lon, radius_km)
    cells = (box[2] - box[0]) * 12000 * (box[3] - box[1]) * 12000                  # a 3-degree tile is 36,000 cells on a side: 12,000 cells per degree at 10 m
    if cells > MAX_CELLS:
        return None, f"The window would be about {cells:,.0f} cells at 10 m (limit {MAX_CELLS:,}); use a smaller radius_km."
    return {"lat": lat, "lon": lon, "radius_km": radius_km, "box": box, "tiles": tiles_for_box(*box)}, None


def _open_tiles(names):
    from osgeo import gdal
    gdal.UseExceptions()
    found, missing = [], []
    for name in names:
        try:
            ds = gdal.Open("/vsicurl/" + worldcover_url(name))
        except RuntimeError:
            ds = None
        if ds is None:
            missing.append(name)
        else:
            ds = None
            found.append("/vsicurl/" + worldcover_url(name))
    return found, missing


def _count_classes(path, mask_layer):
    """({code: cells}, cell_km2, mask_note, covered_percent) of the raster, inside the polygons of `mask_layer` when one is named; covered_percent is how much of the polygons' area the raster
    reaches (None with no mask). A count that covers only part of the polygon must never pass for a whole-polygon count. Main thread."""
    import numpy as np
    from osgeo import gdal, ogr, osr
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsDistanceArea, QgsVectorLayer
    ds = gdal.Open(path)
    arr = ds.GetRasterBand(1).ReadAsArray()
    gt = ds.GetGeoTransform()
    mask_note, covered, mask_km2 = None, None, 0.0
    inside = np.ones(arr.shape, dtype=bool)
    if mask_layer:
        found = QgsProject.instance().mapLayersByName(str(mask_layer))
        if not found or not isinstance(found[0], QgsVectorLayer):
            return None, None, f"The polygon layer '{mask_layer}' was not found in the project.", None
        to_wgs = QgsCoordinateTransform(found[0].crs(), QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
        mem = ogr.GetDriverByName("Memory").CreateDataSource("mask")
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        lyr = mem.CreateLayer("m", srs=srs, geom_type=ogr.wkbUnknown)
        area = QgsDistanceArea()
        area.setSourceCrs(QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance().transformContext())
        area.setEllipsoid("WGS84")
        n = 0
        for feat in found[0].getFeatures():
            g = feat.geometry()
            if g is None or g.isEmpty() or g.transform(to_wgs) != 0:
                continue
            # A hand-traced or very detailed outline can hold hundreds of thousands of vertices, and this runs on the GUI thread (audit 2026-12-05). A vertex closer to the line than half a raster
            # cell cannot change which cell is inside, so drop those first: the count is the same to within a boundary cell and the time no longer grows with the vertex count.
            simpler = g.simplify(abs(gt[1]) / 2.0)
            if simpler is not None and not simpler.isEmpty():
                g = simpler
            f = ogr.Feature(lyr.GetLayerDefn())
            f.SetGeometry(ogr.CreateGeometryFromWkt(g.asWkt()))
            lyr.CreateFeature(f)
            mask_km2 += area.measureArea(g) / 1e6
            n += 1
        if not n:
            return None, None, f"The layer '{mask_layer}' has no polygon to count inside.", None
        target = gdal.GetDriverByName("MEM").Create("", arr.shape[1], arr.shape[0], 1, gdal.GDT_Byte)
        target.SetGeoTransform(gt)
        gdal.RasterizeLayer(target, [1], lyr, burn_values=[1], options=["ALL_TOUCHED=FALSE"])
        inside = target.ReadAsArray().astype(bool)
        mask_note = f"inside the polygons of '{mask_layer}'"
    values, counts = np.unique(arr[inside], return_counts=True)
    centre_lat = gt[3] + gt[5] * arr.shape[0] / 2.0
    cell_km2 = abs(gt[1]) * 111.32 * math.cos(math.radians(centre_lat)) * abs(gt[5]) * 111.32
    if mask_layer and mask_km2 > 0:
        covered = round(min(100.0, 100.0 * float(counts.sum()) * cell_km2 / mask_km2), 1)
    return {int(v): int(c) for v, c in zip(values, counts, strict=True)}, cell_km2, mask_note, covered


@register_tool(
    "fetch_worldcover",
    "Download a window of ESA WorldCover 2021 land cover (10 m, 11 classes: tree cover, shrubland, grassland, cropland, built-up, bare, snow, water, wetland, mangroves, moss) around a point and add it to the "
    "project in the official colours. Free, no key; global between 60 S and 84 N. Give lat, lon and radius_km (at most 20). Optional mask_layer: the name of a polygon layer (a delineated basin) to count the "
    "class shares INSIDE (the window is then that layer's own extent, lat/lon/radius_km only locate it, and the reply says what percent of the polygon the window reaches); otherwise they are counted over the whole window. The reply gives the area and share of each class. It is a satellite classification (about 75 to 77 percent accurate overall, per "
    "ESA's validation), and it does NOT give a curve number or runoff coefficient: those need the engineer's table for the soil group and cover.",
    {"type": "object", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"}, "radius_km": {"type": "number", "description": "Half-width of the square window, at most 20."},
                                      "mask_layer": {"type": "string", "description": "Optional polygon layer to count class shares inside, e.g. 'Watershed basin'."},
                                      "output_path": {"type": "string", "description": "Optional GeoTIFF path; relative paths are anchored to the project folder."}, "output_name": {"type": "string"}},
     "required": ["lat", "lon", "radius_km"]},
    keywords=["land cover", "worldcover", "esa worldcover", "land use", "landcover", "cropland share", "built-up area share", "runoff cover", "vegetation cover of the basin"],
)
def fetch_worldcover(lat: float, lon: float, radius_km: float, mask_layer: str | None = None, output_path: str | None = None, output_name: str | None = None):
    prep = worldcover_prepare(lat, lon, radius_km, mask_layer, output_path)
    if prep.get("error"):
        return prep
    return worldcover_finish(prep, worldcover_download(prep), mask_layer, output_name)


def worldcover_prepare(lat, lon, radius_km, mask_layer=None, output_path=None):
    """Step 1 of 3, main thread and fast: the window (the mask polygon's own extent when one is named) and the output path. Split from the download so the orchestrator can run the
    download off the GUI thread (audit 2026-12-05: a 20 km window fetched 10 m tiles over the network with QGIS frozen)."""
    if not QGIS_AVAILABLE:
        return {"error": "QGIS not available"}
    if mask_layer:
        box, err = _mask_box(mask_layer)           # the window is the polygon's own extent, so the count can cover all of it
        plan, err = (None, err) if err else _plan_box(box)
    else:
        plan, err = _plan(lat, lon, radius_km)
    if err or plan is None:
        return {"error": err or "The window could not be planned."}
    path = resolve_output_path(output_path) if output_path else None
    if not path:
        import tempfile
        path = os.path.join(tempfile.mkdtemp(prefix="cartogen_worldcover_"), "worldcover_2021.tif")
    return {"plan": plan, "path": path}


def worldcover_download(prep):
    """Step 2 of 3, GDAL only (no QGIS objects), safe on a worker thread: open the tiles and write the window."""
    if prep.get("error"):
        return prep
    try:
        from osgeo import gdal
    except ImportError:
        return {"error": "GDAL python bindings are not available."}
    plan, path = prep["plan"], prep["path"]
    found, missing = _open_tiles(plan["tiles"])
    if not found:
        return {"error": "No WorldCover tile answers for this area (open sea has none) or the data host could not be reached. Check the area and the network connection."}
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    box = plan["box"]
    try:
        gdal.UseExceptions()
        vrt = gdal.BuildVRT("", found)
        out = gdal.Translate(path, vrt, projWin=[box[0], box[3], box[2], box[1]], projWinSRS="EPSG:4326", creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
        if out is None:
            return {"error": "The land-cover window could not be written."}
        cols, rows = out.RasterXSize, out.RasterYSize
        out = vrt = None
    except Exception as e:      # any GDAL failure is reported with its own text
        return {"error": f"Downloading the land-cover window failed: {e}"}
    return {"missing": missing, "cols": cols, "rows": rows}


def worldcover_finish(prep, dl, mask_layer=None, output_name=None):
    """Step 3 of 3, main thread: add the layer, style it, count the classes."""
    if prep.get("error"):
        return prep
    if dl.get("error"):
        return dl
    plan, path, missing, cols, rows = prep["plan"], prep["path"], dl["missing"], dl["cols"], dl["rows"]
    name = output_name or "ESA WorldCover 2021"
    layer = QgsRasterLayer(path, name)
    if not layer.isValid():
        return {"error": "The downloaded land cover could not be loaded."}
    retrieved = datetime.date.today().isoformat()
    for key, value in (("cartogen/source", WORLDCOVER_PRODUCT), ("cartogen/retrieved", retrieved), ("cartogen/attribution", WORLDCOVER_ATTRIBUTION), ("cartogen/caveats", WORLDCOVER_CAVEAT)):
        layer.setCustomProperty(key, value)
    QgsProject.instance().addMapLayer(layer)
    set_layer_confidence(layer, "DERIVED", "ESA WorldCover: a classification of Sentinel-1 and Sentinel-2 images, not a survey")
    styled = None
    try:
        from .land_cover_look_tool import apply_land_cover_look
        styled = apply_land_cover_look(name, "esa_worldcover")
    except Exception as e:      # the colours are a courtesy: the data is what was asked for
        styled = {"error": f"The layer was added but the official colours could not be applied: {e}"}
    counts, cell_km2, mask_note, covered = _count_classes(path, mask_layer)
    result = {"success": True, "layer_name": name, "path": path, "source": WORLDCOVER_PRODUCT, "retrieved": retrieved, "tiles_used": [t for t in plan["tiles"] if t not in missing], "columns": cols, "rows": rows,
              "pixel_size_m_approx": 10, "attribution": WORLDCOVER_ATTRIBUTION, "licence": WORLDCOVER_LICENCE, "caveats": WORLDCOVER_CAVEAT, "style": styled}
    if counts is None:
        result["class_share_error"] = mask_note
    else:
        result["class_shares"] = class_shares(counts, cell_km2)
        result["counted"] = mask_note or "over the whole window"
        if covered is not None:
            result["polygon_covered_percent"] = covered
            if covered < 98:
                result["coverage_warning"] = f"The window reaches only {covered}% of the polygon's area, so these shares describe part of it. Say so; do not present them as the whole polygon."
        result["note"] = ("These are shares of 10 m cells by class, " + result["counted"] + ". To use them for a curve number or runoff coefficient, area-weight the engineer's own table values by these shares: "
                          "this tool supplies no such value.")
    where = temp_location_note(path)
    if where:
        result["storage_note"] = where
    if missing:
        result["tiles_absent"] = missing
    return result


# ---------------------------------------------------------------------------------------------------------------------------------------------
# SoilGrids texture
# ---------------------------------------------------------------------------------------------------------------------------------------------
def usda_texture(sand, silt, clay):
    """The USDA texture class (12 classes) for percentages of sand, silt and clay that sum to about 100. Pure."""
    s, t, c = float(sand), float(silt), float(clay)
    if not 95 <= s + t + c <= 105:          # a texture triangle needs three shares of one whole; anything else is a data problem, not a soil
        return "unclassified (the three percentages do not describe a USDA class)"
    if t + 1.5 * c < 15:
        return "sand"
    if t + 1.5 * c >= 15 and t + 2 * c < 30:
        return "loamy sand"
    if (7 <= c < 20 and s > 52 and t + 2 * c >= 30) or (c < 7 and t < 50 and t + 2 * c >= 30):
        return "sandy loam"
    if 7 <= c < 27 and 28 <= t < 50 and s <= 52:
        return "loam"
    if (t >= 50 and 12 <= c < 27) or (50 <= t < 80 and c < 12):
        return "silt loam"
    if t >= 80 and c < 12:
        return "silt"
    if 20 <= c < 35 and t < 28 and s > 45:
        return "sandy clay loam"
    if 27 <= c < 40 and 20 < s <= 45:
        return "clay loam"
    if 27 <= c < 40 and s <= 20:
        return "silty clay loam"
    if c >= 35 and s > 45:
        return "sandy clay"
    if c >= 40 and t >= 40:
        return "silty clay"
    if c >= 40 and s <= 45 and t < 40:
        return "clay"
    return "unclassified (the three percentages do not describe a USDA class)"


def parse_soilgrids(payload):
    """{depth: {'sand_pct', 'silt_pct', 'clay_pct', 'uncertainty': {...}, 'texture'}} from a SoilGrids properties answer; values in g/kg are converted with the layer's own d_factor. Pure."""
    props = payload.get("properties") if isinstance(payload, dict) else None
    layers = props.get("layers") if isinstance(props, dict) else None
    layers = [layer for layer in (layers if isinstance(layers, list) else []) if isinstance(layer, dict)]
    by_depth = {}
    for layer in layers:
        prop = layer.get("name")
        if prop not in ("sand", "silt", "clay"):
            continue
        try:
            factor = float((layer.get("unit_measure") or {}).get("d_factor") or 10)
        except (TypeError, ValueError):
            factor = 10.0
        for d in layer.get("depths") or []:
            if not isinstance(d, dict) or not isinstance(d.get("values") or {}, dict) or not d.get("label"):
                continue
            vals = d.get("values") or {}
            if vals.get("mean") is None:
                continue
            entry = by_depth.setdefault(d["label"], {"uncertainty": {}})
            if not isinstance(vals["mean"], (int, float)):
                continue
            entry[f"{prop}_pct"] = round(vals["mean"] / factor, 1)
            if vals.get("uncertainty") is not None:
                entry["uncertainty"][prop] = vals["uncertainty"]
    out = {}
    for depth, e in by_depth.items():
        if all(k in e for k in ("sand_pct", "silt_pct", "clay_pct")):
            e["texture"] = usda_texture(e["sand_pct"], e["silt_pct"], e["clay_pct"])
            out[depth] = e
    return out


def fetch_soilgrids_network_phase(lat=None, lon=None, depths=None, fetch=None):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return {"error": "lat and lon must be numbers."}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return {"error": "lat must be between -90 and 90 and lon between -180 and 180."}
    chosen = [d for d in (depths or SOILGRIDS_DEPTHS[:4]) if d in SOILGRIDS_DEPTHS]
    if not chosen:
        return {"error": f"depths must be some of: {', '.join(SOILGRIDS_DEPTHS)}."}
    query = f"lon={lon:.5f}&lat={lat:.5f}&property=sand&property=silt&property=clay&value=mean&value=uncertainty" + "".join(f"&depth={d}" for d in chosen)
    try:
        import json
        text = (fetch or _get_text)(f"{SOILGRIDS_URL}?{query}")
        table = parse_soilgrids(json.loads(text))
    except (DataError, ValueError) as e:
        return {"error": str(e) if isinstance(e, DataError) else "SoilGrids answered something that is not JSON."}
    if not table:
        return {"success": True, "no_data": True, "message": "SoilGrids has no soil values at this point (water, ice or outside its land mask). Say so; do not invent a texture."}
    return {"success": True, "latitude": lat, "longitude": lon, "depths": {d: table[d] for d in chosen if d in table}, "resolution_m": 250, "citation": SOILGRIDS_CITATION,
            "uncertainty_note": "uncertainty is SoilGrids' own reliability index (derived from its prediction interval; larger means less certain; see the SoilGrids documentation for the exact definition). It is a prediction at 250 m, not a measurement at the point.",
            "not_a_soil_group": _NO_HSG, "retrieved": datetime.date.today().isoformat()}


def _get_text(url, timeout=90):
    try:
        with urlopen_with_retry(_net_build_request(url, headers={"User-Agent": "QGIS-AI-Assistant", "Accept": "application/json"}), timeout=timeout) as response:
            return _read_capped(response, 4 * 1024 * 1024).decode("utf-8", errors="replace")
    except (OSError, ValueError) as e:
        raise DataError(f"SoilGrids could not be reached or answered something unreadable ({type(e).__name__}); it is sometimes slow or limited, try again in a minute.") from e


@register_tool(
    "fetch_soilgrids_texture",
    "Get the soil texture at a point from ISRIC SoilGrids (250 m, global, free, no key): sand, silt and clay in percent for the depths 0-5, 5-15, 15-30 and 30-60 cm (also 60-100 and 100-200 on request), "
    "SoilGrids' own uncertainty, and the USDA texture class computed from them. It is a machine-learning prediction, not a measurement at the point. It does NOT give a hydrologic soil group or a curve "
    "number: the reply says so and says where the group comes from. The service can be slow (about 10 seconds).",
    {"type": "object", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"},
                                      "depths": {"type": "array", "items": {"type": "string"}, "description": "Some of 0-5cm, 5-15cm, 15-30cm, 30-60cm, 60-100cm, 100-200cm (default the first four)."}},
     "required": ["lat", "lon"]},
    keywords=["soil texture", "soilgrids", "clay content", "sand content", "soil type", "soil map", "soil for runoff", "hydrologic soil group", "curve number soil"],
)
def fetch_soilgrids_texture(lat: float, lon: float, depths: list | None = None):
    return fetch_soilgrids_network_phase(lat, lon, depths)


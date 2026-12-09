"""check_watershed_second_surface: delineate the same basin again on a second, independent elevation model and say whether the two agree.

Why (2026-12-06): R-16. Outside the US four basins that the tool called "confirmed whole" were 47 to 452 percent wrong, and at an ungauged point nothing can tell. A second surface model is the one
check that needs no published area. Measured on 36 gauges (docs/validation/hydrology_two_surface_run_2026-12-06.json) with the rule fixed beforehand (two areas differing by more than 20 percent of the
larger, or either not confirmed whole): it flagged 7 of the 9 wrong basins and 7 of 27 correct ones, four of those seven because the tool had already said "not confirmed whole". It missed two wrong
basins on which both surfaces agree or are both far off (Montana +12 percent; the English midlands 579 and 673 km2 against 105). So a DISAGREEMENT is a reason not to use the basin; AGREEMENT is not proof.

The second surface is AWS Open Data 'Terrain Tiles' (terrarium encoding, zoom 12): a composite of SRTM and national models that differs from Copernicus GLO-30, resampled here to 1 arc-second. Both are surface models
of the same ground, so a shared error (forest canopy, ponds, culverts, a wrong flow path) passes this check.

Two-phase: the tile download runs off the GUI thread (GDAL and numpy only); the main-thread phase adds the surface as a temporary layer, runs the plugin's own delineate_watershed on it, removes every
temporary layer and returns the comparison."""
import datetime
import math
import os
import tempfile
import time

from ...net import build_request as _net_build_request
from ...net import read_capped as _read_capped
from ._urllib_retry import urlopen_with_retry
from .registry import register_tool

try:
    from qgis.core import QgsProject, QgsRasterLayer
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

ZOOM = 12
DEFAULT_RADIUS_KM = 30.0
MAX_RADIUS_KM = 40.0
MAX_TILES = 200
TILE_LIMIT_BYTES = 2 * 1024 * 1024      # a terrarium tile is 256 x 256 pixels, tens of kilobytes
DISAGREE_FRACTION = 0.20       # fixed before the 36-gauge run; not tuned afterwards
TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
SOURCE = "AWS Open Data Terrain Tiles (terrarium, zoom 12)"
SOURCE_URL = "https://registry.opendata.aws/terrain-tiles/"
ATTRIBUTION = ("Terrain Tiles, Mapzen and contributors: SRTM, national elevation models and others; see https://github.com/tilezen/joerd/blob/master/docs/attribution.md")
TEMP_LAYER = "Second surface (terrain tiles)"
CHECK_PREFIX = "Second surface check"


class SecondSurfaceError(Exception):
    """A tile could not be fetched or decoded."""


def tile_xy(lat, lon, z=ZOOM):
    """Tile column and row of a point in the web-mercator tile scheme. Pure."""
    n = 2 ** z
    return int((lon + 180.0) / 360.0 * n), int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)


def bbox_around(lat, lon, radius_km):
    """(west, south, east, north) of the square window of half-width `radius_km` around a point. Pure."""
    dlat = radius_km / 110.54
    dlon = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.05))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def tiles_needed(lat, lon, radius_km):
    """(x0, y0, x1, y1) tile range covering the window, and how many tiles that is. Pure."""
    west, south, east, north = bbox_around(lat, lon, radius_km)
    x0, y1 = tile_xy(south, west)
    x1, y0 = tile_xy(north, east)
    return (x0, y0, x1, y1), (x1 - x0 + 1) * (y1 - y0 + 1)


def decode_terrarium(r, g, b):
    """Elevation in metres from the three 8-bit channels of a terrarium tile (works on numbers and on numpy arrays). Pure."""
    return r * 256.0 + g + b / 256.0 - 32768.0


def compare_areas(first, second, threshold=DISAGREE_FRACTION):
    """Verdict from two basin results {'area': km2, 'closed': bool} (second may be None or carry 'error'). Pure.

    DISAGREE when the areas differ by more than `threshold` of the larger, or when either basin is not confirmed whole; UNCHECKED when the second surface gave no basin."""
    if not first or "area" not in first:
        return {"verdict": "UNCHECKED", "reason": "the first basin's area is unknown"}
    if not second or "area" not in second:
        return {"verdict": "UNCHECKED", "reason": (second or {}).get("error") or "the second surface gave no basin"}
    a, b = float(first["area"]), float(second["area"])
    diff = abs(a - b) / max(a, b, 1e-9)
    out = {"first_km2": round(a, 3), "second_km2": round(b, 3), "difference_percent_of_larger": round(diff * 100.0, 1), "threshold_percent": round(threshold * 100.0)}
    reasons = []
    if diff > threshold:
        reasons.append(f"the two surface models give {a:.1f} and {b:.1f} km2 (they differ by {diff * 100:.0f} percent)")
    if first.get("closed") is False:
        reasons.append("the first basin was not confirmed whole")
    if second.get("closed") is False:
        reasons.append("the basin on the second surface was not confirmed whole")
    if reasons:
        out.update(verdict="DISAGREE", reason="; ".join(reasons))
    else:
        out.update(verdict="AGREE", reason=f"the two surface models agree within {threshold * 100:.0f} percent")
    return out


def _fetch_tile(url, attempts=4, timeout=60):
    """The bytes of one tile, through the plugin's network layer (QGIS proxy, SSL and authentication settings apply; core/net.py), size-capped, and retried with a growing pause: the study run lost three
    of 36 sites to one dropped connection each. Audit 2026-12-09: this used urllib directly, which CONTRIBUTING.md section 9 rule 2 forbids for new code (a user behind a QGIS-configured proxy could not
    fetch the tiles)."""
    last = None
    for k in range(attempts):
        try:
            with urlopen_with_retry(_net_build_request(url, headers={"User-Agent": "QGIS-AI-Assistant"}), timeout=timeout) as response:
                return _read_capped(response, TILE_LIMIT_BYTES)
        except (OSError, ValueError) as e:
            last = e
            time.sleep(1.5 * (k + 1))
    raise SecondSurfaceError(f"a terrain tile could not be fetched after {attempts} tries ({type(last).__name__})")


def write_terrarium_geotiff(lat, lon, radius_km, path, fetch=_fetch_tile):
    """Write the terrarium tiles around a point as a 1 arc-second EPSG:4326 GeoTIFF at `path`. `fetch(url)` returns the PNG bytes. GDAL and numpy only."""
    import numpy as np
    from osgeo import gdal, osr
    gdal.UseExceptions()
    (x0, y0, x1, y1), count = tiles_needed(lat, lon, radius_km)
    if count > MAX_TILES:
        raise SecondSurfaceError(f"the window would need {count} tiles (limit {MAX_TILES}); use a smaller radius_km.")
    west, south, east, north = bbox_around(lat, lon, radius_km)
    mosaic = np.full(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), np.nan, dtype=np.float32)
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            png = fetch(TILE_URL.format(z=ZOOM, x=tx, y=ty))
            vsi = f"/vsimem/ss_{os.getpid()}_{tx}_{ty}.png"
            gdal.FileFromMemBuffer(vsi, png)
            try:
                ds = gdal.Open(vsi)
                r, g, b = (ds.GetRasterBand(i).ReadAsArray().astype("float32") for i in (1, 2, 3))
                ds = None
            except RuntimeError as e:
                raise SecondSurfaceError("a terrain tile could not be read") from e
            finally:
                gdal.Unlink(vsi)
            mosaic[(ty - y0) * 256:(ty - y0 + 1) * 256, (tx - x0) * 256:(tx - x0 + 1) * 256] = decode_terrarium(r, g, b)
    origin = 20037508.342789244
    size = 2 * origin / (2 ** ZOOM * 256)
    mem = gdal.GetDriverByName("MEM").Create("", mosaic.shape[1], mosaic.shape[0], 1, gdal.GDT_Float32)
    mem.SetGeoTransform((-origin + x0 * 256 * size, size, 0, origin - y0 * 256 * size, 0, -size))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3857)
    mem.SetProjection(srs.ExportToWkt())
    mem.GetRasterBand(1).WriteArray(mosaic)
    step = 1.0 / 3600.0
    gdal.Warp(path, mem, dstSRS="EPSG:4326", outputBounds=(west, south, east, north), xRes=step, yRes=step, resampleAlg="bilinear", creationOptions=["COMPRESS=DEFLATE"])
    return path


def check_network_phase(lat=None, lon=None, radius_km=DEFAULT_RADIUS_KM):
    return check_with(_fetch_tile, lat, lon, radius_km)


def check_with(fetch, lat=None, lon=None, radius_km=DEFAULT_RADIUS_KM):
    """Background-thread phase with the tile download injected: validate the point and write the second surface to a temp file. No QGIS object is touched."""
    try:
        lat, lon, radius_km = float(lat), float(lon), float(radius_km)
    except (TypeError, ValueError):
        return {"error": "lat, lon and radius_km must be numbers."}
    if not (-60.0 <= lat <= 80.0 and -180.0 <= lon <= 180.0):
        return {"error": "The terrain tiles used for the second surface cover latitudes 60 S to 80 N."}
    radius_km = min(max(radius_km, 5.0), MAX_RADIUS_KM)
    try:
        path = write_terrarium_geotiff(lat, lon, radius_km, os.path.join(tempfile.mkdtemp(prefix="cartogen_second_surface_"), "terrain_tiles.tif"), fetch)
    except SecondSurfaceError as e:
        return {"error": f"The second surface could not be built: {e}"}
    except Exception as e:      # any GDAL or numpy failure is reported with its own text
        return {"error": f"The second surface could not be built: {type(e).__name__}: {e}"}
    return {"success": True, "path": path, "lat": lat, "lon": lon, "radius_km": radius_km}


def _first_basin(project, basin_layer):
    """({'area', 'closed', 'lat', 'lon', 'snap', 'radius'}, None) from a basin layer made by delineate_watershed, or (None, message). Main thread."""
    found = project.mapLayersByName(str(basin_layer or ""))
    if not found or not hasattr(found[0], "getFeatures"):
        return None, f"The basin layer '{basin_layer}' was not found in the project; give the '... basin' layer that delineate_watershed made."
    layer = found[0]
    feats = list(layer.getFeatures())
    idx = layer.fields().indexOf("area_km2")
    props = {k: layer.customProperty(f"cartogen/basin_{k}") for k in ("closed", "lat", "lon", "snap_m", "radius_km")}
    if idx < 0 or not feats or props["lat"] in (None, "") or props["lon"] in (None, ""):
        return None, f"'{basin_layer}' is not a basin made by delineate_watershed in this version (it has no area or outlet record); run delineate_watershed again."
    try:
        return {"area": float(feats[0].attributes()[idx]), "closed": str(props["closed"]).lower() == "true", "lat": float(props["lat"]), "lon": float(props["lon"]),
                "snap": float(props["snap_m"] or 300), "radius": float(props["radius_km"] or 8)}, None
    except (TypeError, ValueError):
        return None, f"The record on '{basin_layer}' could not be read; run delineate_watershed again."


def check_main_thread_phase(res, basin_layer):
    """Main-thread phase: delineate on the second surface, remove every temporary layer, return the comparison."""
    if not QGIS_AVAILABLE:
        return {"error": "QGIS not available"}
    if not isinstance(res, dict) or res.get("error"):
        return {"error": (res or {}).get("error") or "The second surface could not be built."}
    project = QgsProject.instance()
    first, err = _first_basin(project, basin_layer)
    if err:
        return {"error": err}
    from .watershed_tools import delineate_watershed
    layer = QgsRasterLayer(res["path"], TEMP_LAYER)
    if not layer.isValid():
        return {"error": "The second surface could not be opened as a raster."}
    project.addMapLayer(layer)
    made = []
    second = None
    try:
        w = delineate_watershed(lat=first["lat"], lon=first["lon"], dem_layer=TEMP_LAYER, layer_prefix=CHECK_PREFIX, snap_distance_m=first["snap"], radius_km=min(first["radius"], 15))
        made = list(w.get("layers_added") or [])
        second = {"area": w["measurements"]["watershed_area_km2"], "closed": bool(w["window"]["basin_closed"])} if w.get("success") else {"error": w.get("error")}
    finally:
        for name in [*made, TEMP_LAYER]:
            for lyr in project.mapLayersByName(name):
                project.removeMapLayer(lyr.id())
    out = {"success": True, **compare_areas(first, second), "basin_layer": basin_layer, "second_surface": SOURCE, "attribution": ATTRIBUTION, "retrieved": datetime.date.today().isoformat(),
           "caveat": ("Both are surface models of the same ground, so a shared error passes this check: in the 36-gauge test two wrong basins (+12 percent; and one 5 times too large) were not caught. "
                      "Agreement is not proof; disagreement is a reason not to use the basin.")}
    if out["verdict"] == "DISAGREE":
        out["message"] = "The two elevation models do not give the same basin (" + out["reason"] + "). Do not use this basin for a design flow; say so and give both areas."
    elif out["verdict"] == "AGREE":
        out["message"] = "The second surface gives the same basin within the threshold. Say it agrees, and that this is not proof."
    return out


@register_tool(
    "check_watershed_second_surface",
    "Check a basin made by delineate_watershed against a SECOND, independent elevation model (AWS Terrain Tiles, a SRTM and national-model composite, instead of Copernicus GLO-30): the same outlet is delineated "
    "again and the two areas are compared. Needs no published area, so it is the check for an ungauged point. DISAGREE (the areas differ by more than 20 percent of the larger, or either basin is not "
    "confirmed whole) means do not use the basin for a design flow. AGREE is not proof: both are surface models and can share an error. Measured on 36 gauges: it flagged 7 of 9 wrong basins and 7 of "
    "27 correct ones. Give basin_layer, the '... basin' layer from delineate_watershed. Adds no layer (the temporary ones are removed). Free, no key.",
    {"type": "object", "properties": {
        "basin_layer": {"type": "string", "description": "Name of the basin polygon layer made by delineate_watershed, e.g. 'Watershed basin'."},
        "radius_km": {"type": "number", "description": "Half-width of the second surface in km (default 30, 5 to 40)."}}, "required": ["basin_layer"]},
    keywords=["second surface", "second elevation model", "cross-check the basin", "check the watershed", "basin check", "verify the basin", "is the watershed right", "ungauged basin check"],
)
def check_watershed_second_surface(basin_layer: str, radius_km: float = DEFAULT_RADIUS_KM):
    if not QGIS_AVAILABLE:
        return {"error": "QGIS not available"}
    first, err = _first_basin(QgsProject.instance(), basin_layer)
    if err:
        return {"error": err}
    return check_main_thread_phase(check_network_phase(first["lat"], first["lon"], radius_km), basin_layer)

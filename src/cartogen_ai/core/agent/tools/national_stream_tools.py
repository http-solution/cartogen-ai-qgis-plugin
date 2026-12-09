"""fetch_national_stream_network: the country's own mapped stream lines (Great Britain: Ordnance Survey Open Rivers; Canada: the National Hydro Network) as a line layer to burn into a watershed DEM.

Why (2026-12-07, R-16): outside the US the Copernicus surface model alone sent water along the wrong stream at several gauges (Nova Scotia -46 and +79 percent, the English north site -85, Manitoba +10, each reported as
a basin). Burning the country's real hydrography into the DEM, with the existing stream_layer option of delineate_watershed, moved those to within 5 percent and took the basins that were closed and wrong from 6 to 2 of 27
stations (docs/validation/hydrology_real_streams_run_2026-12-07.json, rule fixed beforehand, nothing chosen per site). In the US the same job is fetch_nhd_flowlines. The lines are a mapped network, not a
survey: a basin built on them is only as good as they are.

Data (checked live 2026-12-07): Open Rivers is one 52 MB download (OGL v3, ~120 MB unpacked, kept in the project's data folder after the first use); the NHN is one zip per work unit (about 8 to 50 MB; the units that
cover the window are chosen from the 9 MB NHN work-unit index). Both hosts are public and need no key. Two-phase: the downloads and clipping run off the GUI thread with GDAL only; the layer is added on the main thread."""
import datetime
import os
import re
import shutil
import tempfile
import zipfile

from ...models.confidence import set_layer_confidence
from ._paths import temp_location_note
from .registry import register_tool

try:
    from qgis.core import QgsProject, QgsVectorLayer
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

DEFAULT_RADIUS_KM = 20.0
MAX_RADIUS_KM = 40.0
GB_BOX = (49.8, 60.9, -8.7, 1.8)           # lat min, lat max, lon min, lon max: a candidate test only; a point with no line in the data is told so
CA_BOX = (41.6, 83.2, -141.1, -52.5)
OS_URL = "https://api.os.uk/downloads/v1/products/OpenRivers/downloads?area=GB&format=GeoPackage&redirect"
NHN_BASE = "https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_nhn_rhn"
NHN_INDEX_URL = NHN_BASE + "/index/nhn_index_geobase.kmz"
_UNIT = re.compile(r"^\d\d[a-z][a-z0-9]{3,4}$", re.IGNORECASE)
SOURCES = {
    "GB": {"name": "Ordnance Survey Open Rivers", "licence": "Open Government Licence v3.0", "attribution": "Contains OS data © Crown copyright and database right {year}",
           "url": "https://www.ordnancesurvey.co.uk/products/os-open-rivers"},
    "CA": {"name": "National Hydro Network (NHN), network linear flow", "licence": "Open Government Licence - Canada", "attribution": "Contains information licensed under the Open Government Licence - Canada: Natural Resources Canada, National Hydro Network",
           "url": "https://natural-resources.canada.ca/science-and-data/science-and-research/earth-sciences/geography/topographic-information/geobase-surface-water-network/"},
}


class StreamDataError(Exception):
    """The lines could not be downloaded or read."""


def bbox_around(lat, lon, radius_km):
    """(west, south, east, north) of the square window around a point. Pure."""
    import math
    dlat = radius_km / 110.54
    dlon = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.05))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def candidate_countries(lat, lon):
    """['GB'] and/or ['CA'] for the countries whose data could hold this point, by rough box. Pure."""
    out = []
    if GB_BOX[0] <= lat <= GB_BOX[1] and GB_BOX[2] <= lon <= GB_BOX[3]:
        out.append("GB")
    if CA_BOX[0] <= lat <= CA_BOX[1] and CA_BOX[2] <= lon <= CA_BOX[3]:
        out.append("CA")
    return out


def nhn_url(unit):
    """Download address of an NHN work unit's shapefile zip, or None for an id that is not a work unit. Pure."""
    unit = str(unit or "").strip().lower()
    if not _UNIT.match(unit):
        return None
    return f"{NHN_BASE}/shp_en/{unit[:2]}/nhn_rhn_{unit}_shp_en.zip"


def _cached(download, url, cache_dir, name, tries=3, pause=1.5):
    """The local path of `url`, downloaded once into cache_dir. `download(url)` returns a temp file path. A .zip is checked before it is kept or reused: a download cut short (a dropped connection, a full disk)
    used to be cached as it was, and every later run then failed with 'File is not a zip file' (2026-12-08, 4 of 30 stations in the fresh-station run). A bad cached zip is deleted and fetched again; a failed
    download is retried with a growing pause."""
    import time
    os.makedirs(cache_dir, exist_ok=True)
    dest = os.path.join(cache_dir, name)
    is_zip = name.lower().endswith((".zip", ".kmz"))
    for attempt in range(tries):
        if os.path.exists(dest):
            if not is_zip or _zip_ok(dest):
                return dest
            os.remove(dest)
        try:
            shutil.move(download(url), dest)
        except (OSError, ConnectionError) as e:
            if attempt == tries - 1:
                raise StreamDataError(f"{name} could not be downloaded after {tries} tries ({type(e).__name__}).") from e
            time.sleep(pause * (attempt + 1))
            continue
        if is_zip and not _zip_ok(dest):
            os.remove(dest)
            if attempt == tries - 1:
                raise StreamDataError(f"{name} downloaded incomplete {tries} times (not a complete zip file).")
            time.sleep(pause * (attempt + 1))
    return dest


def _zip_ok(path):
    """True when the file is a readable zip (its central directory, written last, is present; a truncated download fails here). Pure apart from reading the file."""
    try:
        with zipfile.ZipFile(path) as z:
            return bool(z.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def _write_gb(download, cache_dir, box, out):
    from osgeo import gdal
    gpkg = os.path.join(cache_dir, "oprvrs_gb.gpkg")
    if not os.path.exists(gpkg):
        zpath = _cached(download, OS_URL, cache_dir, "oprvrs_gb_gpkg.zip")
        with zipfile.ZipFile(zpath) as z:
            member = next((n for n in z.namelist() if n.lower().endswith("oprvrs_gb.gpkg")), None)
            if not member:
                raise StreamDataError("the Open Rivers download did not hold the GeoPackage.")
            with z.open(member) as src, open(gpkg, "wb") as dst:
                shutil.copyfileobj(src, dst)
        os.remove(zpath)
    gdal.VectorTranslate(out, gpkg, format="GPKG", layerName="streams", dstSRS="EPSG:4326", spatFilter=box, spatSRS="EPSG:4326", layers=["watercourse_link"], reproject=True)
    return "Ordnance Survey Open Rivers (watercourse_link)"


def _nhn_units_for_box(download, cache_dir, box):
    """Work unit ids whose boundary meets the window, from the NHN index kml. GDAL only."""
    from osgeo import ogr
    kmz = _cached(download, NHN_INDEX_URL, cache_dir, "nhn_index_geobase.kmz")
    kml = os.path.join(cache_dir, "nhn_index.kml")
    if not os.path.exists(kml):
        with zipfile.ZipFile(kmz) as z:
            member = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
            if not member:
                raise StreamDataError("the NHN index did not hold a kml file.")
            with z.open(member) as src, open(kml, "wb") as dst:
                shutil.copyfileobj(src, dst)
    ds = ogr.Open(kml)
    if ds is None:
        raise StreamDataError("the NHN index could not be read.")
    layer = ds.GetLayer(0)
    layer.SetSpatialFilterRect(*box)
    units = sorted({str(f.GetField("Name")).strip().lower() for f in layer if f.GetField("Name")})
    return [u for u in units if _UNIT.match(u)]


def _write_ca(download, cache_dir, box, out):
    from osgeo import gdal
    units = _nhn_units_for_box(download, cache_dir, box)
    if not units:
        return None
    wrote = 0
    for unit in units:
        zpath = _cached(download, nhn_url(unit), cache_dir, f"nhn_{unit}.zip")
        with zipfile.ZipFile(zpath) as z:
            members = [n for n in z.namelist() if n.upper().endswith("_HN_NLFLOW_1.SHP")]
            if not members:
                continue
            stem = members[0][:-4]
            target = os.path.join(cache_dir, f"nhn_{unit}")
            os.makedirs(target, exist_ok=True)
            for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
                if stem + ext in z.namelist():
                    z.extract(stem + ext, target)
        gdal.VectorTranslate(out, os.path.join(target, os.path.basename(stem) + ".shp"), format="GPKG", layerName="streams", dstSRS="EPSG:4326", spatFilter=box, spatSRS="EPSG:4326",
                             accessMode="append" if wrote else None, reproject=True)
        wrote += 1
    return f"National Hydro Network (NLFLOW), work units {', '.join(units)}" if wrote else None


def _count_lines(path):
    from osgeo import ogr
    ds = ogr.Open(path)
    return ds.GetLayerByName("streams").GetFeatureCount() if ds is not None and ds.GetLayerByName("streams") is not None else 0


def lines_with(download, lat=None, lon=None, radius_km=DEFAULT_RADIUS_KM, cache_dir=None):
    """The stream lines of the country around a point, written to a temp GeoPackage. `download(url)` returns a temp file path. GDAL only; safe on a worker thread."""
    try:
        lat, lon, radius_km = float(lat), float(lon), float(radius_km)
    except (TypeError, ValueError):
        return {"error": "lat, lon and radius_km must be numbers."}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return {"error": "lat and lon are outside the valid range."}
    radius_km = min(max(radius_km, 2.0), MAX_RADIUS_KM)
    countries = candidate_countries(lat, lon)
    if not countries:
        return {"no_data": True, "message": ("No national stream network is available for this point: this tool covers Great Britain (Ordnance Survey Open Rivers) and Canada (NHN); "
                                             "the United States is fetch_nhd_flowlines. For elsewhere, OpenStreetMap waterways from fetch_osm_features (key waterway) can be passed as stream_layer.")}
    box = bbox_around(lat, lon, radius_km)
    cache_dir = cache_dir or os.path.join(tempfile.gettempdir(), "cartogen_hydrography")
    out = os.path.join(tempfile.mkdtemp(prefix="cartogen_streams_"), "streams.gpkg")
    try:
        for country in countries:
            source = (_write_gb if country == "GB" else _write_ca)(download, cache_dir, box, out)
            if source and os.path.exists(out) and (count := _count_lines(out)):
                return {"success": True, "path": out, "country": country, "source": source, "line_count": count, "radius_km": radius_km, "lat": lat, "lon": lon, **{k: SOURCES[country][k].format(year=datetime.date.today().year) for k in ("licence", "attribution", "url")}}
    except StreamDataError as e:
        return {"error": f"The stream network could not be read: {e}"}
    except Exception as e:      # a download or GDAL failure is reported with its own text
        return {"error": f"The stream network could not be fetched: {type(e).__name__}: {e}"}
    return {"no_data": True, "message": "The national data holds no stream line within this window (the point may be outside Great Britain or Canada, or in open water)."}


def _download(url):
    from .vector_tools import _prefetch_url_to_temp
    path, _ = _prefetch_url_to_temp(url)
    return path


def fetch_national_stream_network_network_phase(lat=None, lon=None, radius_km=DEFAULT_RADIUS_KM, cache_dir=None):
    return lines_with(_download, lat, lon, radius_km, cache_dir)


def national_cache_dir():
    """Folder where the large downloads are kept: next to the other cached data. Main thread (needs QgsProject)."""
    from ..local_data_loader import data_dir
    return os.path.join(os.path.dirname(data_dir()), "hydrography")


def add_stream_layer_main_thread_phase(res, layer_name=None):
    if "error" in res or res.get("no_data") or not QGIS_AVAILABLE:
        return res
    name = layer_name or f"Stream network ({res['country']})"
    for old in QgsProject.instance().mapLayersByName(name):
        QgsProject.instance().removeMapLayer(old.id())
    layer = QgsVectorLayer(res["path"] + "|layername=streams", name, "ogr")
    if not layer.isValid():
        return {"error": "The stream lines were written but could not be opened as a layer."}
    QgsProject.instance().addMapLayer(layer)
    for key, value in (("source", res["source"]), ("attribution", res["attribution"]), ("licence", res["licence"]), ("retrieved", datetime.date.today().isoformat())):
        layer.setCustomProperty(f"cartogen/{key}", value)
    set_layer_confidence(layer, "OBSERVED", f"{res['source']}: a mapped network, not a survey")
    note = temp_location_note(res["path"])
    out = {"success": True, "layer_name": name, "line_count": res["line_count"], "source": res["source"], "licence": res["licence"], "attribution": res["attribution"], "retrieved": datetime.date.today().isoformat(),
           "message": (f"'{name}' has {res['line_count']} stream line(s) within {res['radius_km']:g} km from {res['source']}. To make delineate_watershed follow them, pass stream_layer='{name}'. "
                       "Where the elevation model alone misroutes water, burning the real network moved basins to within 5 percent in 20 of 27 Canadian and UK test stations (and left two closed basins wrong); check the "
                       f"result against the area and any published figure. Name the source and licence: {res['attribution']}.")}
    if note:
        out["storage_note"] = note
    return out


@register_tool(
    "fetch_national_stream_network",
    "Add the country's own mapped stream network around a point as a line layer, for delineate_watershed's stream_layer: Great Britain (Ordnance Survey Open Rivers) and Canada (National Hydro Network). "
    "Use it where the elevation model alone gives a doubtful basin (flat, lake-rich or modified ground, a basin that will not close, or a published area that disagrees). The first use in a project downloads "
    "the national file (Open Rivers 52 MB; Canada one 8 to 50 MB file per area). US points: use fetch_nhd_flowlines. Free, no key. The lines are a mapped network, not a survey.",
    {"type": "object", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"},
                                      "radius_km": {"type": "number", "description": "Half-width of the window (default 20, at most 40); cover the whole basin."},
                                      "layer_name": {"type": "string"}}, "required": ["lat", "lon"]},
    keywords=["stream network", "river network", "river lines", "waterways", "os open rivers", "national hydro network", "nhn", "burn streams", "hydrography uk", "hydrography canada"],
)
def fetch_national_stream_network(lat: float, lon: float, radius_km: float = DEFAULT_RADIUS_KM, layer_name: str | None = None):
    return add_stream_layer_main_thread_phase(fetch_national_stream_network_network_phase(lat, lon, radius_km, national_cache_dir() if QGIS_AVAILABLE else None), layer_name)

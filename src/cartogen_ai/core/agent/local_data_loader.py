"""Downloads a Geofabrik OpenStreetMap extract once and loads roads + health facilities from it.

The user-facing side (asking first, listing other sources) is local_data_sources.py and
chat_tab_widget.py's _ask_local_data_in_chat; see local_data_sources.py's docstring for why this
exists. Split the same way as the plugin's other network tools (ingest_osm_features,
fetch_geoboundaries): resolve_region/download_extract/extract_members are plain Python and safe
on a background thread; load_layers touches QgsProject and must run on the main thread.

What was verified against the real Jordan extract (2026-09-25, via HTTP range reads of the zip's
central directory and DBF headers, not assumed from docs): the shapefile members are named
gis_osm_<layer>_free_1.*; roads carry fclass/oneway/maxspeed; pois and pois_a carry fclass; and
99 of the 201 hospitals are building outlines in pois_a, which is why both files are read.
"""
import contextlib
import json
import os
import time
from ..net import urlopen as _qgis_urlopen
import zipfile

from .coordinates import interpret_request_pair
from .local_data_sources import (
    GEOFABRIK_INDEX_URL, HEALTH_FCLASSES, extract_coordinate_pair, find_region, find_region_by_name,
)
from .tools._urllib_retry import urlopen_with_retry
from ..net import build_request as _net_build_request
from ..net import read_capped as _read_capped
from ..logger import log_event

try:
    from qgis.core import (
        QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature,
        QgsFields, QgsField, QgsProject, QgsVectorFileWriter, QgsVectorLayer, QgsWkbTypes,
    )
    from qgis.PyQt.QtCore import QMetaType
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

_UA = {"User-Agent": "QGIS-AI-Assistant"}
INDEX_MAX_AGE_S = 30 * 24 * 3600    # region outlines barely change
EXTRACT_MAX_AGE_S = 30 * 24 * 3600  # Geofabrik rebuilds daily; a month-old copy is fine to reuse
LARGE_DOWNLOAD_BYTES = 50 * 1000 * 1000   # the default; see ask_threshold_bytes()
MEMBERS = ("gis_osm_roads_free_1", "gis_osm_pois_free_1", "gis_osm_pois_a_free_1")

# Road classes a vehicle can't use. The routing tools treat every line in the road layer as drivable, so
# with these included a route could go up a flight of steps or along a footpath at 50 km/h. In the real
# Jordan extract that is 6,080 of 161,041 roads (3.8%): footway 3,218, path 1,835, steps 891,
# pedestrian 120, cycleway 14, bridleway 2. Left out by a layer filter (the shapefile itself is
# untouched). Kept on purpose: service roads and tracks (often the only access to a facility in a
# humanitarian setting) and residential streets (62% of all roads, and where most facilities are).
NON_DRIVABLE_FCLASSES = ("footway", "path", "steps", "pedestrian", "cycleway", "bridleway", "busway", "unknown")
DRIVABLE_FILTER = "fclass NOT IN ({})".format(", ".join(f"'{c}'" for c in NON_DRIVABLE_FCLASSES))

def _features(layer, label):
    """layer.getFeatures() sliced so QGIS keeps repainting and Stop works (tools/_chunked.py); imported when called."""
    from .. import _chunked
    return _chunked.features(layer, label)



def data_dir():
    """Where downloads are kept: the project's data/00_raw/osm when the project is saved (the
    layout create_project_folder_structure makes), else a folder in the QGIS profile."""
    home = QgsProject.instance().homePath() if QGIS_AVAILABLE else ""
    if home:
        return os.path.join(home, "data", "00_raw", "osm")
    base = QgsApplication.qgisSettingsDirPath() if QGIS_AVAILABLE else os.path.expanduser("~")
    return os.path.join(base, "cartogen_ai", "data", "osm")


def _fresh(path, max_age_s):
    return os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_s


def ask_threshold_bytes(read_setting=None):
    """Size above which an extract is offered as a choice rather than downloaded silently.

    rc7 smoke test F22: a 103 MB extract downloaded with no question because the fixed threshold
    was 150 MB. The default was lowered to 50 MB on the owner's decision
    (2026-09-30): it asks for most country extracts but not small ones, which balances F22 against the
    2026-09-28 report that prompts should be for "critical actions, not a routine task". It is configurable: QGIS advanced settings -> cartogen_ai/local_data_ask_above_mb
    (MB; 0 = always ask). An unreadable or negative value falls back to the default."""
    if read_setting is None:
        def read_setting():
            from qgis.core import QgsSettings
            from ...infrastructure.settings_keys import SETTINGS_LOCAL_DATA_ASK_ABOVE_MB
            return QgsSettings().value(SETTINGS_LOCAL_DATA_ASK_ABOVE_MB, None)
    try:
        value = read_setting()
        if value in (None, ""):
            return LARGE_DOWNLOAD_BYTES
        mb = float(value)
        return int(mb * 1000 * 1000) if mb >= 0 else LARGE_DOWNLOAD_BYTES
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="ask_threshold_bytes", error_class=type(_exc).__name__, error=True)
        return LARGE_DOWNLOAD_BYTES


def extract_is_cached(region, dest_dir):
    """True when download_extract() would reuse a fresh local copy, i.e. nothing crosses the network."""
    path = os.path.join(dest_dir, "{}-latest-free.shp.zip".format(region["id"]))
    if not (os.path.exists(path) and zipfile.is_zipfile(path)):
        for alt in [
            os.path.join(os.path.expanduser("~"), "cartogen_ai", "data", "osm"),
            os.path.join(QgsApplication.qgisSettingsDirPath() if QGIS_AVAILABLE else "", "cartogen_ai", "data", "osm"),
        ]:
            candidate = os.path.join(alt, "{}-latest-free.shp.zip".format(region["id"])) if alt else ""
            if candidate and os.path.exists(candidate) and zipfile.is_zipfile(candidate):
                path = candidate
                break
    return _fresh(path, EXTRACT_MAX_AGE_S) and zipfile.is_zipfile(path)


def is_metered_connection(read_metered=None):
    """True only when the OS says the current connection is metered. Never raises; False when unknown.

    Qt 6.3+ exposes QNetworkInformation.isMetered() (the Windows backend is the networklistmanager
    plugin). Where no backend supports it the property is always False, so this can only ADD a
    question for the user, never remove one. `read_metered` lets tests inject the platform answer."""
    try:
        if read_metered is not None:
            return bool(read_metered())
        from qgis.PyQt.QtNetwork import QNetworkInformation
        if QNetworkInformation.instance() is None:
            QNetworkInformation.loadDefaultBackend()
        info = QNetworkInformation.instance()
        return bool(info is not None and info.isMetered())
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="is_metered_connection", error_class=type(_exc).__name__, error=True)
        return False


def should_ask_before_download(region, online_ok, cached, threshold_bytes, metered=False):
    """Whether the user gets a download/online choice. Pure.

    Asked for a poor connection, a metered one (F22: a known size is still a data-plan cost), or an
    unknown/over-threshold size -- unless the extract is already on disk, when there is no download
    to ask about (before F22's change it was asked about anyway)."""
    if cached:
        return False
    size = (region or {}).get("size_bytes") or 0
    return (not online_ok) or bool(metered) or size == 0 or size > threshold_bytes


def load_index(cache_dir):
    """Geofabrik's region index with outlines (~3.8 MB), cached for 30 days."""
    path = os.path.join(cache_dir, "geofabrik-index-v1.json")
    if not _fresh(path, INDEX_MAX_AGE_S):
        os.makedirs(cache_dir, exist_ok=True)
        with urlopen_with_retry(_net_build_request(GEOFABRIK_INDEX_URL, headers=_UA), timeout=60) as r:
            body = _read_capped(r)
        json.loads(body)  # don't cache a truncated or error page
        with open(path, "wb") as f:
            f.write(body)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve_region(lon, lat, cache_dir, name_or_code=None):
    """{"id", "name", "shp_url", "iso2", "size_bytes"} for the area, or {"error": ...}."""
    try:
        index = load_index(cache_dir)
        region = find_region_by_name(index, name_or_code) if name_or_code else None
        if not region and lon is not None and lat is not None:
            region = find_region(index, lon, lat)
    except Exception as e:
        return {"error": f"Couldn't read Geofabrik's region list: {e}"}
    if not region:
        if name_or_code:
            return {"error": f"No Geofabrik extract covers {name_or_code}. Zoom the map to your area of interest and try again."}
        return {"error": f"No Geofabrik extract covers this location ({lat:.3f}, {lon:.3f}). Zoom the map to "
                         "your area of interest and try again."}
    region["size_bytes"] = _remote_size(region["shp_url"])  # 0 = unknown: the caller treats it as "ask first"
    return region


def _remote_size(url):
    """Size in bytes of the file at `url`, or 0 when it cannot be learned.

    A HEAD request first. The rc10 smoke test (2026-10-01) offered the Yemen extract as "of unknown size" where rc7 said
    103 MB: the HEAD either failed or carried no Content-Length (the cause was not captured). A one-byte ranged GET is the
    standard second way to learn the total -- its Content-Range header ends in the full size -- so try it before giving up."""
    with contextlib.suppress(Exception):
        req = _net_build_request(url, method="HEAD", headers=_UA)
        with urlopen_with_retry(req, timeout=30) as r:
            size = int(r.headers.get("Content-Length") or 0)
        if size:
            return size
    with contextlib.suppress(Exception):
        req = _net_build_request(url, headers={**_UA, "Range": "bytes=0-0"})
        # stream=True: a server that ignores Range sends the whole body, and only the headers are read here.
        with urlopen_with_retry(req, timeout=30, stream=True) as r:
            content_range = r.headers.get("Content-Range") or ""
            if "/" in content_range:
                total = content_range.rsplit("/", 1)[1].strip()
                if total.isdigit():
                    return int(total)
            # A server that ignored the Range header answers 200 with the whole body's length.
            if getattr(r, "status", 200) == 200:
                return int(r.headers.get("Content-Length") or 0)
    return 0


CONNECTIVITY_PROBE_TIMEOUT_S = 4


def probe_connectivity():
    """True if a fast HEAD request succeeds well within CONNECTIVITY_PROBE_TIMEOUT_S -- False
    for offline or slow-enough-to-matter connections. Deliberately its own check, not inferred
    from load_index()'s own request: that request is skipped entirely once the 30-day index
    cache is warm, so it can't tell "offline" from "already cached" on its own.

    Field/humanitarian context, 2026-09-28: a user in a low-connectivity or high-risk area
    needs an explicit choice (see chat_tab_widget.py's _offer_local_data_choice) rather than a
    silent multi-second hang trying to download, or a silent wrong guess to just go online."""
    start = time.monotonic()
    try:
        req = _net_build_request(GEOFABRIK_INDEX_URL, method="HEAD", headers=_UA)
        # stream=True (urllib): QGIS applies its own 60 s network timeout, and this probe must give up in a few seconds.
        with _qgis_urlopen(req, timeout=CONNECTIVITY_PROBE_TIMEOUT_S, stream=True):
            pass
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="probe_connectivity", error_class=type(_exc).__name__, error=True)
        return False
    return (time.monotonic() - start) < CONNECTIVITY_PROBE_TIMEOUT_S


def resolve_region_with_connectivity(lon, lat, cache_dir, name_or_code=None):
    """One background-thread call combining probe_connectivity() with the existing
    resolve_region() lookup -- chat_tab_widget.py's _maybe_ask_local_data runs this once, in
    the background, to decide silently (good connection, reasonable size -- just download it)
    versus needing to ask (poor connection, or a large/unknown-size extract), instead of always
    asking up front regardless of either."""
    return {"online_ok": probe_connectivity(), "region": resolve_region(lon, lat, cache_dir, name_or_code=name_or_code)}


def download_extract(region, dest_dir, progress=None, is_cancelled=None):
    """Downloads the region's shapefile zip (reusing a copy under a month old). Returns its path.

    Streams to a .part file and renames at the end, so a cancelled or failed download never
    leaves something that looks like a finished zip for the reuse check to pick up."""
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, "{}-latest-free.shp.zip".format(region["id"]))
    if not (os.path.exists(path) and zipfile.is_zipfile(path)):
        for alt in [
            os.path.join(os.path.expanduser("~"), "cartogen_ai", "data", "osm"),
            os.path.join(QgsApplication.qgisSettingsDirPath() if QGIS_AVAILABLE else "", "cartogen_ai", "data", "osm"),
        ]:
            candidate = os.path.join(alt, "{}-latest-free.shp.zip".format(region["id"])) if alt else ""
            if candidate and os.path.exists(candidate) and zipfile.is_zipfile(candidate):
                import shutil
                try:
                    shutil.copy2(candidate, path)
                except Exception as e:
                    log_event("osm_extract_cache_copy_failed", tag="local_data_loader",
                              error_class=type(e).__name__, error=True)
                    path = candidate
                break
    if _fresh(path, EXTRACT_MAX_AGE_S) and zipfile.is_zipfile(path):
        return path
    part = path + ".part"
    req = _net_build_request(region["shp_url"], headers=_UA)
    with urlopen_with_retry(req, timeout=60, stream=True) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0) or region.get("size_bytes") or 0
        done = 0
        while True:
            if is_cancelled and is_cancelled():
                raise InterruptedError("Download cancelled")
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(100.0 * done / total)
    if not zipfile.is_zipfile(part):
        os.remove(part)
        raise ValueError("The download from Geofabrik isn't a valid zip file.")
    os.replace(part, path)
    return path


def extract_members(zip_path, out_dir, members=MEMBERS):
    """Unzips only the shapefiles needed (all their sidecar files), not the whole extract."""
    os.makedirs(out_dir, exist_ok=True)
    found = {}
    existing = True
    for m in members:
        shp_file = os.path.join(out_dir, m + ".shp")
        if not (os.path.exists(shp_file) and os.path.getsize(shp_file) > 0):
            existing = False
            break
    if existing:
        for m in members:
            shp_file = os.path.join(out_dir, m + ".shp")
            if os.path.exists(shp_file):
                found[m] = shp_file
        return found

    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            stem, _ = os.path.splitext(os.path.basename(name))
            if stem in members:
                _extract_checked(z, name, out_dir)
                if name.endswith(".shp"):
                    found[stem] = os.path.join(out_dir, name)
    return found


EXTRACT_MEMBER_MAX_BYTES = 4 * 1024 ** 3      # one shapefile member of a regional extract; the biggest real ones (buildings of a large country) are well under this
EXTRACT_DISK_MARGIN_BYTES = 500 * 1024 ** 2


def _extract_checked(archive, name, out_dir):
    """ZipFile.extract after two checks of the member's DECLARED size, which Python's reader enforces (it never yields more than the header says): an absurd size is refused, and so is one that
    would not fit on the disk with a margin left. Audit 2026-12-09 (AUD-08): a damaged or hostile archive could otherwise fill the disk. Raises ValueError with a plain message."""
    declared = archive.getinfo(name).file_size
    if declared > EXTRACT_MEMBER_MAX_BYTES:
        raise ValueError(f"'{name}' in the downloaded archive expands to {declared / 1024 ** 3:.1f} GB, more than this tool unpacks ({EXTRACT_MEMBER_MAX_BYTES // 1024 ** 3} GB).")
    free = _free_bytes(out_dir)
    if free is not None and declared + EXTRACT_DISK_MARGIN_BYTES > free:
        raise ValueError(f"'{name}' needs {declared / 1024 ** 2:.0f} MB but only {free / 1024 ** 2:.0f} MB are free in the data folder (a margin of {EXTRACT_DISK_MARGIN_BYTES // 1024 ** 2} MB is kept).")
    archive.extract(name, out_dir)


def _free_bytes(folder):
    import shutil
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None


def download_and_extract(region, dest_dir, progress=None, is_cancelled=None):
    """The whole background-thread phase. Returns {"shapefiles", "zip_path", "region"}."""
    zip_path = download_extract(region, dest_dir, progress, is_cancelled)
    shp = extract_members(zip_path, os.path.join(dest_dir, region["id"]))
    return {"shapefiles": shp, "zip_path": zip_path, "region": region}


# ----------------------------------------------------------- main thread --

def load_layers(result, themes):
    """Adds the road network and/or health facilities to the project. Main thread only.

    Returns {"layers": [{"name", "count"}], "errors": [...]}. Health facilities are written to a
    GeoPackage next to the extract (points from pois + centres of pois_a outlines), so they
    survive saving and reopening the project; a memory layer wouldn't."""
    shp = result.get("shapefiles") or {}
    region = result["region"]
    out = {"layers": [], "errors": []}
    project = QgsProject.instance()

    if "roads" in themes:
        path = shp.get("gis_osm_roads_free_1")
        lyr = QgsVectorLayer(path or "", "OSM Roads ({})".format(region["name"]), "ogr")
        if path and lyr.isValid():
            lyr.setSubsetString(DRIVABLE_FILTER)
            project.addMapLayer(lyr)
            out["layers"].append({"name": lyr.name(), "count": lyr.featureCount(),
                                  "note": "footpaths, steps and cycleways left out"})
        else:
            out["errors"].append("The extract has no readable roads layer.")

    if "health_facilities" in themes:
        name = "Health Facilities (OSM, {})".format(region["name"])
        gpkg = os.path.join(os.path.dirname(shp.get("gis_osm_pois_free_1") or ""),
                            "health_facilities_{}.gpkg".format(region["id"]))
        count, error = _write_health_facilities(shp, gpkg)
        lyr = QgsVectorLayer(gpkg, name, "ogr") if not error else None
        if lyr is not None and lyr.isValid():
            project.addMapLayer(lyr)
            out["layers"].append({"name": name, "count": count})
        else:
            out["errors"].append(error or "Couldn't open the health facilities file.")
    return out


def _write_health_facilities(shp, gpkg):
    wanted = "fclass IN ({})".format(", ".join(f"'{c}'" for c in HEALTH_FCLASSES))
    fields = QgsFields()
    for fname in ("osm_id", "fclass", "name", "source_geom"):
        fields.append(QgsField(fname, QMetaType.Type.QString))
    crs = QgsCoordinateReferenceSystem("EPSG:4326")
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    writer = QgsVectorFileWriter.create(gpkg, fields, QgsWkbTypes.Type.Point, crs,
                                        QgsProject.instance().transformContext(), opts)
    if writer.hasError():
        return 0, f"Couldn't write {gpkg}: {writer.errorMessage()}"
    count = 0
    for stem, kind in (("gis_osm_pois_free_1", "point"), ("gis_osm_pois_a_free_1", "outline")):
        path = shp.get(stem)
        if not path:
            continue
        src = QgsVectorLayer(path, stem, "ogr")
        if not src.isValid():
            continue
        src.setSubsetString(wanted)
        for f in _features(src, "Local data: reading features"):
            geom = f.geometry()
            if geom.isEmpty():
                continue
            if kind == "outline":
                geom = geom.pointOnSurface()  # inside the building, unlike a centroid of an L-shape
            nf = QgsFeature(fields)
            nf.setGeometry(geom)
            nf.setAttributes([str(f["osm_id"]), f["fclass"], f["name"], kind])
            writer.addFeature(nf)
            count += 1
    del writer  # flushes and closes the GeoPackage
    return count, None


def project_layer_facts():
    """[{"name", "geometry"}] for the open project, for local_data_sources.themes_missing."""
    facts = []
    if not QGIS_AVAILABLE:
        return facts
    kinds = {QgsWkbTypes.GeometryType.PointGeometry: "point",
             QgsWkbTypes.GeometryType.LineGeometry: "line",
             QgsWkbTypes.GeometryType.PolygonGeometry: "polygon"}
    for lyr in QgsProject.instance().mapLayers().values():
        if hasattr(lyr, "geometryType"):
            facts.append({"name": lyr.name(), "geometry": kinds.get(lyr.geometryType())})
        else:
            facts.append({"name": lyr.name(), "geometry": "raster"})
    return facts


def canvas_center_wgs84(canvas):
    """(lon, lat) of the map canvas centre, or None. Stays on this machine: it's only used to
    pick which Geofabrik extract to download, never sent to the LLM."""
    if canvas is None:
        return None
    try:
        center = canvas.extent().center()
        src = canvas.mapSettings().destinationCrs()
        wgs = QgsCoordinateReferenceSystem("EPSG:4326")
        if src.isValid() and src != wgs:
            center = QgsCoordinateTransform(src, wgs, QgsProject.instance()).transform(center)
        return center.x(), center.y()
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="canvas_center_wgs84", error_class=type(_exc).__name__, error=True)
        return None


def query_point_wgs84(text):
    """(lon, lat) of the request's own "X,Y" coordinate (see
    local_data_sources.extract_coordinate_pair), reprojected from the project's current CRS
    -- or None if the request doesn't name one.

    Live-reported, 2026-09-28: the local-data download offer used the QGIS CANVAS's current
    view centre to pick which Geofabrik region to download, not the location the request
    actually named -- wrong when the canvas hadn't been panned there yet (a fresh/default
    project view, or one still showing a previous request's area). Both live symptoms trace
    to this: an offer naming a neighboring country's region for a point well inside another,
    and an offer for the literal, meaningless "(0.000, 0.000)". The request's own numbers are
    assumed to already be in the project's current CRS -- true in every live report of this
    flow so far (large 7-digit EPSG:3857 metre values, matching this plugin's default new-
    project CRS) -- same assumption canvas_center_wgs84 above already makes about the canvas's
    own numbers, just applied to the request's numbers instead."""
    if not QGIS_AVAILABLE:
        return None
    pair = extract_coordinate_pair(text)
    if pair is None:
        return None
    try:
        from qgis.core import QgsPointXY
        src = QgsProject.instance().crs()
        wgs = QgsCoordinateReferenceSystem("EPSG:4326")
        # F20 (rc7 smoke test, 2026-09-30): the numbers were transformed as "project CRS" with no
        # plausibility check, so switching the project to EPSG:4326 -- or typing degrees into a
        # metre project -- silently produced a wrong or meaningless point. Return None (caller
        # falls back to the canvas centre) whenever the pair cannot be read unambiguously.
        reading = interpret_request_pair(pair, project_crs_is_geographic=bool(src.isValid() and src == wgs))
        if reading is None:
            return None
        point = QgsPointXY(reading[1], reading[2])
        if src.isValid() and src != wgs:
            point = QgsCoordinateTransform(src, wgs, QgsProject.instance()).transform(point)
        return point.x(), point.y()
    except Exception as _exc:
        log_event("swallowed_exception", tag="Tools", tool="query_point_wgs84", error_class=type(_exc).__name__, error=True)
        return None

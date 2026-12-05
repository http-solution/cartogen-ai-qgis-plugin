"""Official United States hydrology data for the engineering tools: NOAA Atlas 14 design rainfall, USGS stream gauges and annual peak flows, USGS's own basin outline for a gauge, and the National
Hydrography Dataset's stream lines. No key for any of them.

Why (2026-12-05 source inspection, docs/DATA_SOURCE_INSPECTION_2026-12-05.md, accepted the same day): the hydrology work needed four things a person normally gets by hand and the plugin did not
offer: a real design storm (calculate_design_flood refuses to invent one), a gauge to check a flood estimate against, an independent outline to check a delineated basin against, and the real
stream network the stream-burn option of delineate_watershed wants. All four were read from the live services during the validation studies of this month.

Tools:
  fetch_atlas14_rainfall    NOAA's rainfall depth by duration (5 minutes to 60 days) and return period (1 to 1,000 years) for a US point, with the source sentence calculate_design_flood asks for.
  fetch_usgs_gauges         active USGS stream gauges around a point as a layer: name, drainage area, latest discharge and stage.
  get_usgs_peak_flows       the annual peak-flow record of one gauge: what was actually observed, to check a design flood against.
  fetch_usgs_basin_outline  USGS's own delineated basin for a gauge as a layer, optionally compared with a basin the plugin delineated (overlap and area difference).
  fetch_nhd_flowlines       the NHD stream lines around a point as a layer, to pass to delineate_watershed as stream_layer.

What they will not do: guess outside the United States (each says so), invent a missing value, or describe NOAA's statistics as a forecast. Atlas 14 values are point estimates of the depth for the
return period (no confidence limits are fetched), and annual peaks are what the gauge recorded, regulated or not.
Honest status: every request and response shape was read from the live services on 2026-12-05; the parsers are tested on those shapes offline; the layer builds run in the live job."""
import re
from datetime import date

from ...models.confidence import set_layer_confidence
from ...net import build_request as _net_build_request
from ...net import read_capped as _read_capped
from ._urllib_retry import urlopen_with_retry
from .registry import register_tool

try:
    from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer)
    QGIS_AVAILABLE = True
except ImportError:
    QGIS_AVAILABLE = False

_UA = {"User-Agent": "QGIS-AI-Assistant"}
ATLAS14_URL = "https://hdsc.nws.noaa.gov/cgi-bin/new/fe_text_mean.csv"
NWIS_SITE_URL = "https://waterservices.usgs.gov/nwis/site/"
NWIS_IV_URL = "https://waterservices.usgs.gov/nwis/iv/"
NWIS_PEAK_URL = "https://nwis.waterdata.usgs.gov/nwis/peak"
NLDI_BASIN_URL = "https://api.water.usgs.gov/nldi/linked-data/nwissite/USGS-{site}/basin"
NHD_URL = "https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/6/query"
CFS_TO_M3S = 0.028316846592
SQMI_TO_KM2 = 2.589988110336
FT_TO_M = 0.3048
MAX_GAUGES = 300
MAX_RADIUS_KM = 50.0
NHD_PAGE = 1000
NHD_MAX_FEATURES = 20000
NHD_TYPES = {"stream": 460, "artificial_path": 558, "canal": 336}
_SITE_NO = re.compile(r"^\d{8,15}$")
NOT_US = "This service covers the United States only (including Alaska, Hawaii and some territories); the point is outside it. Say so; do not substitute figures from elsewhere."


class UsDataError(Exception):
    pass


def _get_text(url, timeout=60, limit=24 * 1024 * 1024):
    try:
        with urlopen_with_retry(_net_build_request(url, headers=_UA), timeout=timeout) as response:
            return _read_capped(response, limit).decode("utf-8", errors="replace")
    except (OSError, ValueError) as e:
        raise UsDataError(f"The service could not be reached or answered something unreadable ({type(e).__name__}).") from e


def _get_json(url, timeout=60):
    import json
    try:
        return json.loads(_get_text(url, timeout))
    except ValueError as e:
        raise UsDataError("The service answered something that is not JSON.") from e


def _check_point(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None, "lat and lon must be numbers."
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None, "lat must be between -90 and 90 and lon between -180 and 180."
    return lat, lon, None


def bbox_around(lat, lon, radius_km):
    """[west, south, east, north] of the square of half-width radius_km around a point. Pure."""
    import math
    dlat = radius_km / 111.32
    dlon = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    return [round(lon - dlon, 5), round(lat - dlat, 5), round(lon + dlon, 5), round(lat + dlat, 5)]


# ---------------------------------------------------------------------------------------------------------------------------------------------
# NOAA Atlas 14
# ---------------------------------------------------------------------------------------------------------------------------------------------
_DURATION = re.compile(r"^(\d+)-(min|hr|day):?$")


def duration_hours(label):
    """Hours of an Atlas 14 duration label ('5-min', '24-hr', '2-day'), or None. Pure."""
    m = _DURATION.match(str(label).strip())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    return n / 60.0 if unit == "min" else (n if unit == "hr" else n * 24.0)


def parse_atlas14(text):
    """{'project_area', 'volume', 'aris', 'durations': [{'label', 'hours', 'depths_mm': {ari: depth}}]} from NOAA's CSV text, or raises UsDataError with the service's own message. Pure."""
    if "ErrorMsg" in text:
        m = re.search(r"ErrorMsg\s*=\s*'([^']*)'", text)
        msg = (m.group(1) if m else "").strip()
        if "not within a project area" in msg:
            raise UsDataError(NOT_US)
        raise UsDataError(f"NOAA answered an error: {msg or 'unknown'}.")
    area = re.search(r"Project area:\s*(.+)", text)
    volume = re.search(r"NOAA Atlas 14 Volume \d+ Version [\d.]+", text)
    aris, durations = None, []
    for line in text.splitlines():
        if line.startswith("by duration for ARI"):
            aris = [int(v) for v in line.split(":", 1)[1].split(",") if v.strip().isdigit()]
        elif aris and _DURATION.match(line.split(",", 1)[0].strip()):
            label, rest = line.split(",", 1)
            values = [float(v) for v in rest.split(",") if v.strip()]
            if len(values) == len(aris):
                durations.append({"label": label.strip().rstrip(":"), "hours": duration_hours(label), "depths_mm": dict(zip(aris, values, strict=True))})
    if not aris or not durations:
        raise UsDataError("NOAA's answer did not contain a rainfall frequency table in the expected form; the tool needs updating.")
    return {"project_area": area.group(1).strip() if area else None, "volume": volume.group(0) if volume else "NOAA Atlas 14", "aris": aris, "durations": durations}


def pick_depth(table, hours, ari):
    """(depth_mm, label) for an exact duration in hours and return period, or (None, why). Pure."""
    for d in table["durations"]:
        if abs(d["hours"] - float(hours)) <= 0.005 * d["hours"]:          # 0.5%: 5 min is 0.0833 h and people write 0.0833 or 0.08333, which an absolute 1e-6 rejected (audit 2026-12-05)
            if int(ari) in d["depths_mm"]:
                return d["depths_mm"][int(ari)], d["label"]
            return None, f"return period {ari} is not in the table; Atlas 14 lists {', '.join(str(a) for a in table['aris'])} years."
    return None, "duration of " + f"{hours:g} h is not in the table; Atlas 14 lists: " + ", ".join(d["label"] for d in table["durations"]) + "."


def fetch_atlas14_network_phase(lat=None, lon=None, duration_hours_=None, return_period_years=None, series="pds", fetch=_get_text):
    lat, lon, err = _check_point(lat, lon)
    if err:
        return {"error": err}
    series = str(series or "pds").lower()
    if series not in ("pds", "ams"):
        return {"error": "series must be 'pds' (partial duration, the usual design series) or 'ams' (annual maximum)."}
    url = f"{ATLAS14_URL}?lat={lat:.5f}&lon={lon:.5f}&data=depth&units=metric&series={series}"
    try:
        table = parse_atlas14(fetch(url))
    except UsDataError as e:
        return {"error": str(e)}
    out = {"success": True, "latitude": lat, "longitude": lon, "series": series, "project_area": table["project_area"], "volume": table["volume"], "return_periods_years": table["aris"],
           "table_mm": {d["label"]: d["depths_mm"] for d in table["durations"]},
           "source": f"{table['volume']}, NOAA National Weather Service Hydrometeorological Design Studies Center, point precipitation frequency estimates ({series.upper()}), retrieved {date.today().isoformat()}",
           "note": "Point estimates of rainfall depth in mm for each duration and return period; no confidence limits were fetched. They are statistics of past rainfall, not a forecast, and apply to a point: "
                   "over a basin of tens of square kilometres an areal reduction factor may be needed (a design decision for the engineer)."}
    if duration_hours_ is not None and return_period_years is not None:
        try:
            depth, label = pick_depth(table, float(duration_hours_), int(return_period_years))
        except (TypeError, ValueError):
            return {"error": "duration_hours and return_period_years must be numbers."}
        if depth is None:
            return {"error": label}
        out.update(depth_mm=depth, duration_label=label, duration_h=float(duration_hours_), return_period_years=int(return_period_years), mean_intensity_mm_per_h=round(depth / float(duration_hours_), 2),
                   for_calculate_design_flood={"rainfall_depth_mm": depth, "duration_h": float(duration_hours_), "return_period_years": int(return_period_years), "rainfall_source": out["source"]},
                   next_step="Give for_calculate_design_flood to calculate_design_flood together with the curve number, its source and the time of concentration.")
    return out


@register_tool(
    "fetch_atlas14_rainfall",
    "Get NOAA Atlas 14 design rainfall for a point in the United States: depth in mm for durations from 5 minutes to 60 days and return periods from 1 to 1,000 years, from NOAA's own service. Free, "
    "no key. Give duration_hours AND return_period_years (e.g. 24 and 100) to get one depth plus a ready 'for_calculate_design_flood' block with the source sentence that calculate_design_flood "
    "requires; omit them to get the whole table. US only (Alaska and Hawaii included): elsewhere it says the point is outside the service and you must say so, never substitute a figure. "
    "These are point estimates without confidence limits and are statistics of past rainfall, not a forecast.",
    {"type": "object", "properties": {
        "lat": {"type": "number"}, "lon": {"type": "number"},
        "duration_hours": {"type": "number", "description": "A duration NOAA lists: 0.0833 (5 min), 0.1667, 0.25, 0.5, 1, 2, 3, 6, 12, 24, 48, 72, 96, 168, 240, 480, 720, 1080, 1440 hours. Optional."},
        "return_period_years": {"type": "integer", "description": "1, 2, 5, 10, 25, 50, 100, 200, 500 or 1000. Optional."},
        "series": {"type": "string", "description": "'pds' (default, partial duration) or 'ams' (annual maximum)."}},
     "required": ["lat", "lon"]},
    keywords=["atlas 14", "design rainfall", "design storm", "rainfall frequency", "idf", "intensity duration frequency", "noaa rainfall", "return period rainfall", "100-year storm", "precipitation frequency"],
)
def fetch_atlas14_rainfall(lat: float, lon: float, duration_hours: float | None = None, return_period_years: int | None = None, series: str = "pds"):
    return fetch_atlas14_network_phase(lat, lon, duration_hours, return_period_years, series)


# ---------------------------------------------------------------------------------------------------------------------------------------------
# USGS gauges and peak flows
# ---------------------------------------------------------------------------------------------------------------------------------------------
def parse_rdb(text):
    """[dict] of the rows of a USGS tab-separated 'rdb' file (comment lines and the format row skipped). Pure."""
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    if len(lines) < 2:
        return []
    header = lines[0].split("\t")
    return [dict(zip(header, ln.split("\t"), strict=False)) for ln in lines[2:]]


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_latest_values(payload):
    """{site_no: {'discharge_cfs', 'stage_ft', 'time'}} from an NWIS instantaneous-values JSON answer. A value flagged as a missing-data code is dropped. Pure."""
    out = {}
    if not isinstance(payload, dict) or not isinstance(payload.get("value"), dict):
        return out        # an answer that is not the documented shape (null, a list, an error page) holds no readings
    for series in payload["value"].get("timeSeries") or []:
        site = (series.get("sourceInfo", {}).get("siteCode") or [{}])[0].get("value")
        code = (series.get("variable", {}).get("variableCode") or [{}])[0].get("value")
        values = ((series.get("values") or [{}])[0].get("value")) or []
        if not site or not values:
            continue
        last = values[-1]
        v = _float(last.get("value"))
        if v is None or v < -999:
            continue
        entry = out.setdefault(site, {})
        key = "discharge_cfs" if code == "00060" else ("stage_ft" if code == "00065" else None)
        if key:
            entry[key] = v
            entry["time"] = last.get("dateTime")
    return out


def fetch_usgs_gauges_network_phase(lat=None, lon=None, radius_km=20):
    return gauges_with(_get_text, lat, lon, radius_km)


def gauges_with(fetch, lat=None, lon=None, radius_km=20):
    """The gauge search with the HTTP call injected, so the whole of it is testable without a network. Pure given `fetch`."""
    lat, lon, err = _check_point(lat, lon)
    if err:
        return {"error": err}
    try:
        radius_km = min(max(float(radius_km), 1.0), MAX_RADIUS_KM)
    except (TypeError, ValueError):
        return {"error": "radius_km must be a number."}
    west, south, east, north = bbox_around(lat, lon, radius_km)
    box = f"{west},{south},{east},{north}"
    try:
        sites = parse_rdb(fetch(f"{NWIS_SITE_URL}?format=rdb&bBox={box}&siteType=ST&siteStatus=active&hasDataTypeCd=iv&siteOutput=expanded"))
        latest = {}
        if sites:
            import json
            latest = parse_latest_values(json.loads(fetch(f"{NWIS_IV_URL}?format=json&bBox={box}&parameterCd=00060,00065&siteStatus=active&siteType=ST")))      # a non-JSON-object answer yields no readings
    except (UsDataError, ValueError) as e:
        return {"error": str(e) if isinstance(e, UsDataError) else "USGS answered something unreadable."}
    gauges = []
    for s in sites[:MAX_GAUGES]:
        glat, glon = _float(s.get("dec_lat_va")), _float(s.get("dec_long_va"))
        if glat is None or glon is None:
            continue
        area_sqmi = _float(s.get("drain_area_va"))
        now = latest.get(s.get("site_no"), {})
        gauges.append({"site_no": s.get("site_no"), "name": s.get("station_nm"), "lat": glat, "lon": glon, "drainage_km2": round(area_sqmi * SQMI_TO_KM2, 1) if area_sqmi else None,
                       "discharge_m3s": round(now["discharge_cfs"] * CFS_TO_M3S, 3) if "discharge_cfs" in now else None,
                       "stage_m": round(now["stage_ft"] * FT_TO_M, 3) if "stage_ft" in now else None, "reading_time": now.get("time")})
    if not gauges:
        return {"success": True, "no_data": True, "message": f"No active USGS stream gauge with live data lies within {radius_km:g} km of {lat:.4f}, {lon:.4f}. Say so; outside the United States this service has none."}
    return {"success": True, "gauges": gauges, "radius_km": radius_km, "truncated": len(sites) > MAX_GAUGES, "total_found": len(sites)}


def parse_peaks(text):
    """[{'date', 'peak_cfs', 'peak_m3s', 'stage_ft', 'qualified'}] from NWIS's annual-peak rdb file, oldest first; rows with no flow value are dropped. Pure."""
    out = []
    for r in parse_rdb(text):
        cfs = _float(r.get("peak_va"))
        if cfs is None:
            continue
        out.append({"date": r.get("peak_dt") or None, "peak_cfs": cfs, "peak_m3s": round(cfs * CFS_TO_M3S, 3), "stage_ft": _float(r.get("gage_ht")), "qualified": bool((r.get("peak_cd") or "").strip())})
    out.sort(key=lambda p: p["date"] or "")
    return out


def get_usgs_peak_flows_network_phase(site_no=None, fetch=_get_text):
    site_no = str(site_no or "").strip()
    if not _SITE_NO.match(site_no):
        return {"error": "site_no must be the USGS station number, 8 to 15 digits (fetch_usgs_gauges lists them)."}
    try:
        text = fetch(f"{NWIS_PEAK_URL}?site_no={site_no}&agency_cd=USGS&format=rdb")
        name = re.search(rf"USGS {site_no} (.+)", text)
        peaks = parse_peaks(text)
    except UsDataError as e:
        return {"error": str(e)}
    if not peaks:
        return {"success": True, "no_data": True, "site_no": site_no, "message": f"USGS holds no annual peak-flow record for station {site_no} (it may be a stage-only or new station). Say so."}
    top = max(peaks, key=lambda p: p["peak_m3s"])
    return {"success": True, "site_no": site_no, "station": name.group(1).strip() if name else None, "years_of_record": len(peaks), "first_peak_date": peaks[0]["date"], "last_peak_date": peaks[-1]["date"],
            "largest_peak_m3s": top["peak_m3s"], "largest_peak_date": top["date"], "median_peak_m3s": sorted(p["peak_m3s"] for p in peaks)[len(peaks) // 2],
            "peaks": peaks[-60:], "note": "Annual maximum instantaneous discharge as recorded at the gauge (regulation, diversions and changes in the channel are not removed). Compare a design flood's peak with these: "
                                          "a 100-year design peak far below the largest recorded peak, or far above it, needs explaining. Source: U.S. Geological Survey National Water Information System."}


@register_tool(
    "get_usgs_peak_flows",
    "Get the annual peak-flow record of a USGS stream gauge: the largest instantaneous discharge in each year, in m3/s, with the date and stage. Use it to check a design flood against what the river "
    "actually did. Free, no key. site_no is the USGS station number (fetch_usgs_gauges lists them). US gauges only. It reports the observed peaks as recorded (regulated or not) and does not fit a flood-frequency "
    "curve.",
    {"type": "object", "properties": {"site_no": {"type": "string", "description": "USGS station number, e.g. '01480617'."}}, "required": ["site_no"]},
    keywords=["peak flow", "annual peak", "gauge record", "observed flood", "usgs peak", "flood record", "largest flood", "gauge discharge record"],
)
def get_usgs_peak_flows(site_no: str):
    return get_usgs_peak_flows_network_phase(site_no)


# ---------------------------------------------------------------------------------------------------------------------------------------------
# USGS basin outline and NHD stream lines (network phases; the layers are built on the main thread)
# ---------------------------------------------------------------------------------------------------------------------------------------------
def fetch_usgs_basin_outline_network_phase(site_no=None):
    return basin_with(_get_json, _get_text, site_no)


def basin_with(fetch_json, fetch, site_no=None):
    """The basin lookup with the HTTP calls injected. Pure given `fetch_json` and `fetch`."""
    site_no = str(site_no or "").strip()
    if not _SITE_NO.match(site_no):
        return {"error": "site_no must be the USGS station number, 8 to 15 digits (fetch_usgs_gauges lists them)."}
    try:
        basin = fetch_json(NLDI_BASIN_URL.format(site=site_no) + "?f=json")
        features = basin.get("features") if isinstance(basin, dict) else None
        if not isinstance(features, list) or (features and not isinstance(features[0], dict)):
            return {"error": "USGS answered in a shape this tool does not know (no list of features); the tool needs updating."}
        if not features:
            return {"success": True, "no_data": True, "site_no": site_no, "message": f"USGS has no delineated basin for station {site_no}. Say so."}
        meta = parse_rdb(fetch(f"{NWIS_SITE_URL}?format=rdb&sites={site_no}&siteOutput=expanded"))
    except UsDataError as e:
        return {"error": str(e)}
    row = meta[0] if meta else {}
    area = _float(row.get("drain_area_va"))
    if not isinstance(features[0].get("geometry"), dict):
        return {"error": "USGS returned a basin feature with no geometry."}
    return {"success": True, "site_no": site_no, "station": row.get("station_nm"), "geometry": features[0]["geometry"], "published_area_km2": round(area * SQMI_TO_KM2, 2) if area else None,
            "source": "U.S. Geological Survey, Network-Linked Data Index (NLDI) basin for the station, and National Water Information System site record"}


def nhd_where(include_canals, include_artificial):
    """The ArcGIS where-clause of the NHD flowline types to fetch. Pure."""
    codes = [NHD_TYPES["stream"]] + ([NHD_TYPES["artificial_path"]] if include_artificial else []) + ([NHD_TYPES["canal"]] if include_canals else [])
    return "FTYPE IN (" + ",".join(str(c) for c in codes) + ")"


def fetch_nhd_flowlines_network_phase(lat=None, lon=None, radius_km=10, include_canals=False, include_artificial_paths=True):
    return flowlines_with(_get_json, lat, lon, radius_km, include_canals, include_artificial_paths)


def flowlines_with(fetch_json, lat=None, lon=None, radius_km=10, include_canals=False, include_artificial_paths=True):
    """The flowline search with the HTTP call injected. Pure given `fetch_json`."""
    from urllib.parse import urlencode
    lat, lon, err = _check_point(lat, lon)
    if err:
        return {"error": err}
    try:
        radius_km = min(max(float(radius_km), 1.0), MAX_RADIUS_KM)
    except (TypeError, ValueError):
        return {"error": "radius_km must be a number."}
    west, south, east, north = bbox_around(lat, lon, radius_km)
    features, offset, truncated = [], 0, False
    try:
        while True:
            query = {"where": nhd_where(include_canals, include_artificial_paths), "geometry": f"{west},{south},{east},{north}", "geometryType": "esriGeometryEnvelope", "inSR": "4326",
                     "spatialRel": "esriSpatialRelIntersects", "outFields": "gnis_name,ftype,lengthkm,reachcode", "returnGeometry": "true", "f": "geojson", "resultOffset": offset,
                     "resultRecordCount": NHD_PAGE}
            page = fetch_json(NHD_URL + "?" + urlencode(query))
            if not isinstance(page, dict) or not isinstance(page.get("features", []), list):
                raise UsDataError("The NHD service answered in a shape this tool does not know (no list of features); the tool needs updating.")
            got = page.get("features") or []
            features.extend(got)
            if len(got) < NHD_PAGE and not page.get("exceededTransferLimit"):
                break
            offset += len(got)
            if len(features) >= NHD_MAX_FEATURES:
                truncated = True
                break
    except UsDataError as e:
        return {"error": str(e)}
    if not features:
        return {"success": True, "no_data": True, "message": f"No NHD stream line lies within {radius_km:g} km of {lat:.4f}, {lon:.4f}. The NHD covers the United States only. Say so."}
    return {"success": True, "features": features[:NHD_MAX_FEATURES], "radius_km": radius_km, "truncated": truncated}


def _remove_previous(layer_name):
    for existing in QgsProject.instance().mapLayersByName(layer_name):
        if existing.customProperty("cartogen/us_hydrology"):
            QgsProject.instance().removeMapLayer(existing.id())


def add_gauges_layer_main_thread_phase(res, layer_name=None):
    if "error" in res or res.get("no_data") or not QGIS_AVAILABLE:
        return res
    name = layer_name or "USGS stream gauges"
    _remove_previous(name)
    layer = QgsVectorLayer("Point?crs=EPSG:4326&field=site_no:string(20)&field=name:string(120)&field=drainage_km2:double&field=discharge_m3s:double&field=stage_m:double&field=reading_time:string(40)", name, "memory")
    feats = []
    for g in res["gauges"]:
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(g["lon"], g["lat"])))
        f.setAttributes([g["site_no"], g["name"], g["drainage_km2"], g["discharge_m3s"], g["stage_m"], g["reading_time"]])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(layer)
    layer.setCustomProperty("cartogen/us_hydrology", "gauges")
    set_layer_confidence(layer, "OBSERVED", "USGS National Water Information System: provisional real-time readings")
    return {"success": True, "layer_name": name, "gauge_count": len(feats), "gauges": res["gauges"][:40], "truncated": res.get("truncated", False),
            "message": f"'{name}' has {len(feats)} active USGS stream gauge(s) within {res['radius_km']:g} km. Readings are PROVISIONAL real-time values at the time shown and may be revised; a blank "
                       "value means the gauge reports no such reading now. Drainage area is USGS's published figure. Name USGS as the source."}


def add_basin_outline_layer_main_thread_phase(res, layer_name=None, compare_with=None):
    if "error" in res or res.get("no_data") or not QGIS_AVAILABLE:
        return res
    name = layer_name or f"USGS basin {res['site_no']}"
    _remove_previous(name)
    geom = QgsGeometry.fromWkt(_geojson_to_wkt(res["geometry"]))
    albers = QgsCoordinateReferenceSystem("EPSG:5070")           # an equal-area projection for the contiguous US: areas are right in it
    wgs = QgsCoordinateReferenceSystem("EPSG:4326")
    to_area = QgsCoordinateTransform(wgs, albers, QgsProject.instance())
    area_geom = QgsGeometry(geom)
    area_geom.transform(to_area)
    area_km2 = area_geom.area() / 1e6
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=site_no:string(20)&field=station:string(120)&field=area_km2:double&field=published_km2:double", name, "memory")
    f = QgsFeature(layer.fields())
    f.setGeometry(geom)
    f.setAttributes([res["site_no"], res.get("station"), round(area_km2, 2), res.get("published_area_km2")])
    layer.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(layer)
    layer.setCustomProperty("cartogen/us_hydrology", "basin")
    set_layer_confidence(layer, "OBSERVED", "USGS NLDI delineated basin of the gauge (derived by USGS from NHDPlus)")
    out = {"success": True, "layer_name": name, "site_no": res["site_no"], "station": res.get("station"), "outline_area_km2": round(area_km2, 2), "published_area_km2": res.get("published_area_km2"),
           "source": res["source"], "message": f"'{name}' is USGS's own delineated basin for station {res['site_no']}: {area_km2:.1f} km2 (USGS's published drainage area: {res.get('published_area_km2')} km2). Name USGS as the source."}
    if compare_with:
        other = QgsProject.instance().mapLayersByName(str(compare_with))
        if not other or not isinstance(other[0], QgsVectorLayer):
            out["comparison_error"] = f"The layer '{compare_with}' to compare with was not found in the project."
            return out
        parts = [QgsGeometry(feat.geometry()) for feat in other[0].getFeatures() if feat.geometry() and not feat.geometry().isEmpty()]
        if not parts:
            out["comparison_error"] = f"The layer '{compare_with}' has no geometry to compare."
            return out
        # A basin built from merged raster cells can carry self-touching rings that make GEOS refuse an intersection (seen on the live Pennsylvania run, 2026-12-05: 'side location conflict', and a
        # meaningless overlap of 0 over a union of 1). Both shapes are repaired first, and an intersection that comes out empty although the shapes touch is reported as a failure, never as a number.
        mine = _valid(QgsGeometry.unaryUnion(parts))
        mine.transform(QgsCoordinateTransform(other[0].crs(), albers, QgsProject.instance()))
        mine = _valid(mine)
        usgs = _valid(area_geom)
        inter_geom, union_geom = mine.intersection(usgs), mine.combine(usgs)
        if mine.intersects(usgs) and (inter_geom.isEmpty() or union_geom.isEmpty()):
            out["comparison_error"] = "The overlap could not be computed (the geometry operation failed); compare the two layers by eye or with the Intersection tool."
            return out
        inter = inter_geom.area() / 1e6
        union = union_geom.area() / 1e6
        mine_km2 = mine.area() / 1e6
        out["comparison"] = {"compared_layer": str(compare_with), "layer_area_km2": round(mine_km2, 2), "usgs_outline_km2": round(area_km2, 2), "overlap_km2": round(inter, 2),
                             "overlap_of_union": round(inter / union, 3) if union else None, "area_difference_percent": round((mine_km2 - area_km2) / area_km2 * 100, 1) if area_km2 else None}
        out["message"] += (f" Compared with '{compare_with}': it is {out['comparison']['area_difference_percent']:+.1f} percent of USGS's outline in area and the two overlap by "
                           f"{out['comparison']['overlap_of_union'] * 100:.0f} percent of their union. USGS's outline is itself a model product (NHDPlus), not a survey: a difference is a question to look at, not proof that either is wrong.")
    return out


def _valid(geom):
    """The geometry repaired when GEOS says it is invalid, else itself. Main thread."""
    return geom if geom.isGeosValid() else geom.makeValid()


def _geojson_to_wkt(geometry):
    """WKT of a GeoJSON Polygon or MultiPolygon. Pure."""
    def ring(r):
        return "(" + ", ".join(f"{x} {y}" for x, y in (c[:2] for c in r)) + ")"

    def polygon(p):
        return "(" + ", ".join(ring(r) for r in p) + ")"
    kind = geometry["type"]
    if kind == "Polygon":
        return "POLYGON" + polygon(geometry["coordinates"])
    if kind == "MultiPolygon":
        return "MULTIPOLYGON(" + ", ".join(polygon(p) for p in geometry["coordinates"]) + ")"
    raise UsDataError(f"The basin geometry is a {kind}, which this tool does not read.")


def add_flowlines_layer_main_thread_phase(res, layer_name=None):
    if "error" in res or res.get("no_data") or not QGIS_AVAILABLE:
        return res
    name = layer_name or "NHD stream lines"
    _remove_previous(name)
    layer = QgsVectorLayer("LineString?crs=EPSG:4326&field=gnis_name:string(120)&field=ftype:int&field=lengthkm:double&field=reachcode:string(20)", name, "memory")
    feats = []
    for ft in res["features"]:
        g = ft.get("geometry") or {}
        lines = [g["coordinates"]] if g.get("type") == "LineString" else (g["coordinates"] if g.get("type") == "MultiLineString" else [])
        if not lines:
            continue
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromMultiPolylineXY([[QgsPointXY(c[0], c[1]) for c in line] for line in lines]) if len(lines) > 1 else QgsGeometry.fromPolylineXY([QgsPointXY(c[0], c[1]) for c in lines[0]]))
        p = ft.get("properties") or {}
        f.setAttributes([p.get("gnis_name"), p.get("ftype"), p.get("lengthkm"), p.get("reachcode")])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(layer)
    layer.setCustomProperty("cartogen/us_hydrology", "nhd")
    set_layer_confidence(layer, "OBSERVED", "USGS National Hydrography Dataset flowlines (mapped streams, artificial paths through water bodies, optionally canals)")
    cap = f" Only the first {NHD_MAX_FEATURES:,} lines were read; ask for a smaller radius_km." if res.get("truncated") else ""
    return {"success": True, "layer_name": name, "line_count": len(feats), "message": f"'{name}' has {len(feats)} NHD stream line(s) within {res['radius_km']:g} km. To make delineate_watershed follow them, "
            f"pass stream_layer='{name}'. The NHD is a mapped network: check it against the area before trusting a basin built on it.{cap} Name USGS as the source."}


@register_tool(
    "fetch_usgs_gauges",
    "Add the active USGS stream gauges around a point as a point layer: station number, name, drainage area (km2) and the latest discharge (m3/s) and stage (m), provisional real-time values. Free, no "
    "key. US only: elsewhere it says there are none. Use the station numbers with get_usgs_peak_flows and fetch_usgs_basin_outline.",
    {"type": "object", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"}, "radius_km": {"type": "number", "description": "Half-width of the search square (default 20, at most 50)."},
                                      "layer_name": {"type": "string"}}, "required": ["lat", "lon"]},
    keywords=["usgs gauge", "stream gauge", "river gauge", "gauging station", "streamflow gauge", "nwis", "live discharge", "river level", "stage and discharge"],
)
def fetch_usgs_gauges(lat: float, lon: float, radius_km: float = 20, layer_name: str | None = None):
    return add_gauges_layer_main_thread_phase(fetch_usgs_gauges_network_phase(lat, lon, radius_km), layer_name)


@register_tool(
    "fetch_usgs_basin_outline",
    "Add USGS's own delineated basin for a gauge (station number) as a polygon layer, with its area and USGS's published drainage area. Give compare_with (the name of a basin layer you delineated, e.g. "
    "'Watershed basin') to get the area difference and the overlap between the two: an independent check of a delineation. Free, no key. US gauges only. USGS's outline is a model product from NHDPlus, "
    "not a survey: a difference is a question to look at, not proof that either is wrong.",
    {"type": "object", "properties": {"site_no": {"type": "string", "description": "USGS station number, e.g. '01480617'."},
                                      "compare_with": {"type": "string", "description": "Name of a polygon layer in the project to compare with (optional)."}, "layer_name": {"type": "string"}},
     "required": ["site_no"]},
    keywords=["usgs basin", "usgs watershed", "nldi", "compare watershed", "check my basin", "published drainage area", "basin outline of a gauge", "validate delineation"],
)
def fetch_usgs_basin_outline(site_no: str, compare_with: str | None = None, layer_name: str | None = None):
    return add_basin_outline_layer_main_thread_phase(fetch_usgs_basin_outline_network_phase(site_no), layer_name, compare_with)


@register_tool(
    "fetch_nhd_flowlines",
    "Add the National Hydrography Dataset's stream lines around a point as a line layer (mapped streams and the artificial paths through lakes; canals are left out unless asked). Free, no key. US "
    "only. Pass the layer's name to delineate_watershed as stream_layer to make a basin follow the real network: this fixes flat or pond-rich ground but is not a general improvement, so compare with "
    "and without when a published area exists.",
    {"type": "object", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"}, "radius_km": {"type": "number", "description": "Half-width of the square (default 10, at most 50; at most 20,000 lines are read)."},
                                      "include_canals": {"type": "boolean", "description": "Also fetch canals and ditches (default false)."},
                                      "include_artificial_paths": {"type": "boolean", "description": "Also fetch the artificial paths through lakes and wide rivers (default true)."},
                                      "layer_name": {"type": "string"}}, "required": ["lat", "lon"]},
    keywords=["nhd", "national hydrography", "stream network", "flowlines", "stream lines", "river network", "hydrography", "streams around"],
)
def fetch_nhd_flowlines(lat: float, lon: float, radius_km: float = 10, include_canals: bool = False, include_artificial_paths: bool = True, layer_name: str | None = None):
    return add_flowlines_layer_main_thread_phase(fetch_nhd_flowlines_network_phase(lat, lon, radius_km, include_canals, include_artificial_paths), layer_name)

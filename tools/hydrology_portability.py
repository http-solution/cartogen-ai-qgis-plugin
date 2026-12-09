#!/usr/bin/env python3
"""Does delineate_watershed work anywhere, or only where it was tuned? A site-independent check against drainage areas that USGS publishes for its stream gauges.

    python tools/hydrology_portability.py select > sites.json      (needs the internet; USGS NWIS site service)
    python tools/hydrology_portability.py select --target 25 --states GA,VT,OR,NM,MT,KY > holdout.json   (a second, different set: new states and a smaller target size)
    python tools/hydrology_portability.py run sites.json out.json  (inside real QGIS: runs the plugin's own fetch_dem and delineate_watershed)
    python tools/hydrology_portability.py run sites.json out.json --use-reference   (the same, giving each site's published area as reference_area_km2: a check, see delineate_watershed)
    python tools/hydrology_portability.py run sites.json out.json --second-surface   (the same, then check_watershed_second_surface on each basin; recorded as second_surface)
    python tools/hydrology_portability.py run sites.json out.json --national-streams   (the same, then fetch_national_stream_network and a second delineation with those lines burned in; recorded as with_lines)
    python tools/hydrology_portability.py run sites.json out.json --outline   (US gauges only: the same, then the overlap with the basin outline USGS publishes for that gauge; recorded as outline)
    python tools/hydrology_portability.py report sites.json out.json   (a plain table)

The rule is fixed BEFORE any run (docs/validation/hydrology_portability_sites_2026-12-04.json holds the sites it chose): for each of six states with very different terrain and climate, the
active stream gauge with instantaneous data and a published drainage area of 10 to 80 square miles that is closest to 40 square miles, ties by the lowest site number. The pass band is also
fixed beforehand: the computed area within 10 percent of the published one. No parameter is tuned per site; the DEM is fetched with the same radius everywhere.
What it proves and does not: it checks the basin's SIZE on a 30 m surface model against USGS's own published number. It says nothing about stage, discharge or flood depth."""
import json
import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATES = {"NC": "humid hills", "IA": "flat plains", "AZ": "arid", "CO": "mountains", "WA": "maritime humid", "TX": "subhumid"}
TARGET_SQMI, LOW_SQMI, HIGH_SQMI, PASS_PERCENT, SQMI_TO_KM2 = 40.0, 10.0, 80.0, 10.0, 2.58999
DEM_RADIUS_KM = 30


def choose_site(rows, target=TARGET_SQMI, low=LOW_SQMI, high=HIGH_SQMI):
    """The site of one state that the rule picks, from NWIS 'expanded' rdb rows (dicts), or None. Pure."""
    best = []
    for r in rows:
        try:
            area = float(r.get("drain_area_va") or "")
        except ValueError:
            continue
        if low <= area <= high and r.get("dec_lat_va") and r.get("dec_long_va"):
            best.append((abs(area - target), r["site_no"], area, r))
    if not best:
        return None
    _, site_no, area, r = sorted(best, key=lambda t: (t[0], t[1]))[0]
    return {"site_no": site_no, "name": r["station_nm"], "lat": float(r["dec_lat_va"]), "lon": float(r["dec_long_va"]), "published_area_sqmi": area,
            "published_area_km2": round(area * SQMI_TO_KM2, 2), "coord_datum": r.get("dec_coord_datum_cd"), "n_candidates": len(best)}


def error_percent(computed_km2, published_km2):
    """Signed error of the computed area against the published one, in percent. Pure."""
    return round((computed_km2 - published_km2) / published_km2 * 100.0, 1)


def verdict(record):
    """'pass' (within the band), 'fail' (outside it), 'flagged' (outside the band but the tool itself said the basin was not confirmed whole), 'refused' (no area). Pure."""
    if record.get("computed_km2") is None:
        return "refused"
    if abs(record["error_percent"]) <= PASS_PERCENT:
        return "pass"
    status = str((record.get("delineate") or {}).get("measurements_status") or "")
    said_so = status.startswith(("DOES NOT MATCH", "UNRELIABLE"))      # UNRELIABLE: too few analysis cells on a coarsened window (PLAN-077 rule R2)
    return "flagged" if (record.get("basin_closed") is False or said_so) else "fail"


def select(states=None, target=TARGET_SQMI):
    sites = []
    for state, climate in (states or STATES).items():
        url = f"https://nwis.waterservices.usgs.gov/nwis/site/?format=rdb&stateCd={state}&siteType=ST&hasDataTypeCd=iv&siteOutput=expanded&siteStatus=active"
        with urllib.request.urlopen(url, timeout=60) as response:
            lines = [ln for ln in response.read().decode().split("\n") if ln and not ln.startswith("#")]
        header = lines[0].split("\t")
        site = choose_site([dict(zip(header, ln.split("\t"), strict=False)) for ln in lines[2:]], target=target)
        if site:
            sites.append({"state": state, "climate": climate, **site})
    return {"rule": f"per state: active USGS stream site with instantaneous data, published drainage area 10-80 sq mi, closest to {target:g} sq mi, ties by lowest site number; chosen BEFORE any run",
            "pass_band": f"computed area within {PASS_PERCENT:g} percent of the published drainage area", "sites": sites}


# Outside the United States (audit 2026-12-05: "validated at US sites only"). Same rule, same pass band, other countries' own published drainage areas: Environment and Climate Change Canada's
# hydrometric stations (DRAINAGE_AREA_GROSS) in six provinces and the UK National River Flow Archive (catchment-area) in six regions. The rule is fixed before any run.
CANADA_PROVINCES = {"BC": "mountains and coast", "AB": "prairie and foothills", "ON": "shield and lowland", "QC": "boreal", "NS": "maritime", "NL": "oceanic boreal", "MB": "prairie and lake plain", "SK": "prairie", "NB": "maritime lowland"}
FIRST_SIX_PROVINCES = ("BC", "AB", "ON", "QC", "NS", "NL")
UK_REGIONS = {
    "UK-Scotland-north": "Scottish highlands", "UK-Scotland-south": "southern uplands", "UK-England-north": "Pennines and Cumbria", "UK-Wales-west": "Welsh uplands",
    "UK-England-midlands-east": "lowland east England", "UK-England-south-west": "south-west England",
}


def uk_region(lat, lon):
    """The UK region of a point by fixed boxes (the boxes are part of the rule). Pure."""
    if lat >= 56.0:
        return "UK-Scotland-north"
    if lat >= 54.9:
        return "UK-Scotland-south"
    if lat >= 53.4 and lon > -3.4:
        return "UK-England-north"
    if lon <= -2.9 and 51.3 <= lat < 53.4:
        return "UK-Wales-west"
    if lat < 51.3 and lon <= -2.0:
        return "UK-England-south-west"
    if 51.5 <= lat < 53.4 and lon > -1.8:
        return "UK-England-midlands-east"
    return None


def choose_by_area_km2(candidates, target_km2=TARGET_SQMI * SQMI_TO_KM2, low_km2=LOW_SQMI * SQMI_TO_KM2, high_km2=HIGH_SQMI * SQMI_TO_KM2):
    """The candidate (dicts with site_no, area_km2, lat, lon, name) whose published area is in the band and closest to the target, ties by the lowest site number, or None. Pure."""
    ok = []
    for c in candidates:
        try:
            a = float(c.get("area_km2"))
            lat, lon = float(c["lat"]), float(c["lon"])
        except (TypeError, ValueError, KeyError):
            continue
        if low_km2 <= a <= high_km2:
            ok.append((abs(a - target_km2), str(c["site_no"]), a, lat, lon, c))
    if not ok:
        return None
    _, site_no, a, lat, lon, c = sorted(ok, key=lambda x: (x[0], x[1]))[0]
    return {"site_no": site_no, "name": c.get("name"), "lat": lat, "lon": lon, "published_area_sqmi": round(a / SQMI_TO_KM2, 1), "published_area_km2": round(a, 2), "coord_datum": c.get("datum"), "n_candidates": len(ok)}


def _get_json(url):
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 - https URLs written in this file
        return json.loads(response.read().decode())


def select_international(target_sqmi=TARGET_SQMI, provinces=FIRST_SIX_PROVINCES):
    sites = []
    stations = _get_json("https://api.weather.gc.ca/collections/hydrometric-stations/items?f=json&limit=5000&STATUS_EN=Active")
    by_prov = {}
    for f in stations.get("features", []):
        pr = f.get("properties") or {}
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        if pr.get("PROV_TERR_STATE_LOC") in CANADA_PROVINCES and pr.get("DRAINAGE_AREA_GROSS") and coords[0] is not None:
            by_prov.setdefault(pr["PROV_TERR_STATE_LOC"], []).append({"site_no": pr["STATION_NUMBER"], "name": pr["STATION_NAME"], "area_km2": pr["DRAINAGE_AREA_GROSS"], "lat": coords[1], "lon": coords[0]})
    for prov, climate in ((k, v) for k, v in CANADA_PROVINCES.items() if k in provinces):
        s = choose_by_area_km2(by_prov.get(prov, []), target_km2=target_sqmi * SQMI_TO_KM2)
        if s:
            sites.append({"state": "CA-" + prov, "climate": climate, **s})
    uk = _get_json("https://nrfaapps.ceh.ac.uk/nrfa/ws/station-info?station=*&fields=id,name,catchment-area,latitude,longitude&format=json-object")
    by_region = {}
    for r in uk.get("data", []):
        if r.get("catchment-area") and r.get("latitude") is not None and r.get("longitude") is not None:
            region = uk_region(r["latitude"], r["longitude"])
            if region:
                by_region.setdefault(region, []).append({"site_no": r["id"], "name": r["name"], "area_km2": r["catchment-area"], "lat": r["latitude"], "lon": r["longitude"]})
    for region, climate in UK_REGIONS.items():
        s = choose_by_area_km2(by_region.get(region, []), target_km2=target_sqmi * SQMI_TO_KM2)
        if s:
            sites.append({"state": region, "climate": climate, **s})
    return {"rule": "per Canadian province (active Environment and Climate Change Canada station, DRAINAGE_AREA_GROSS) and per fixed UK region (UK National River Flow Archive, catchment-area): published area 25.9-207.2 km2 "
                    "(10-80 sq mi), closest to 103.6 km2 (40 sq mi), ties by the lowest station id; chosen BEFORE any run",
            "pass_band": f"computed area within {PASS_PERCENT:g} percent of the published drainage area", "sites": sites}


OUTLINE_RIGHT_PLACE_IOU = 0.8       # rules for the outline check, fixed 2026-12-09 BEFORE any run (PLAN-077 step 7). The check is a diagnosis, not a pass/fail gate:
OUTLINE_WRONG_PLACE_SHARE = 0.5     # "right place" = overlap (intersection over union) of at least 0.8; "wrong place" = less than half of OUR basin lies inside USGS's; anything else = "right place, wrong extent".


def outline_class(iou, share_of_ours_inside):
    """Pure: where a delineated basin is, compared with the outline USGS publishes. 'right place', 'right place, wrong extent' or 'wrong place'."""
    if iou >= OUTLINE_RIGHT_PLACE_IOU:
        return "right place"
    if share_of_ours_inside < OUTLINE_WRONG_PLACE_SHARE:
        return "wrong place"
    return "right place, wrong extent"


def outline_check(site_no, basin_layer_name):
    """Inside real QGIS, US gauges only: overlap of the plugin's basin with USGS's NLDI outline for the same gauge (an independent drawing, not the published area number)."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeatureRequest, QgsGeometry, QgsJsonUtils, QgsProject
    try:
        text = json.dumps(_get_json(f"https://api.water.usgs.gov/nldi/linked-data/nwissite/USGS-{site_no}/basin"))
    except Exception as exc:       # the service or the network failed: say so, do not guess
        return {"error": f"outline not fetched: {type(exc).__name__}: {exc}"}
    feats = QgsJsonUtils.stringToFeatureList(text)
    layers = QgsProject.instance().mapLayersByName(basin_layer_name)
    if not feats or not feats[0].hasGeometry() or len(layers) != 1:
        return {"error": f"no outline or no basin layer ({len(feats)} outline features, {len(layers)} layers)"}
    equal_area = QgsCoordinateReferenceSystem("EPSG:5070")
    ctx = QgsProject.instance().transformContext()
    reference = QgsGeometry(feats[0].geometry())
    reference.transform(QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), equal_area, ctx))
    ours = None
    to_equal = QgsCoordinateTransform(layers[0].crs(), equal_area, ctx)
    for f in layers[0].getFeatures(QgsFeatureRequest()):
        g = QgsGeometry(f.geometry())
        g.transform(to_equal)
        ours = g if ours is None else ours.combine(g)
    if ours is None or ours.isEmpty():
        return {"error": "the basin layer is empty"}
    ours, reference = ours.makeValid(), reference.makeValid()
    inter, union = ours.intersection(reference).area(), ours.combine(reference).area()
    iou = inter / union if union else 0.0
    share = inter / ours.area() if ours.area() else 0.0
    out = {"iou": round(iou, 3), "our_km2": round(ours.area() / 1e6, 2), "usgs_outline_km2": round(reference.area() / 1e6, 2), "share_of_ours_inside_usgs": round(share, 3),
           "share_of_usgs_covered": round(inter / reference.area(), 3) if reference.area() else 0.0,
           "centroid_offset_km": round(ours.centroid().asPoint().distance(reference.centroid().asPoint()) / 1000, 2)}
    out["class"] = outline_class(iou, share)
    return out


def _plain_download(url):
    """A plain https download to a temp file, used ONLY by the validation run in this sandbox. The shipped tool downloads through vector_tools._prefetch_url_to_temp, which checks every address with a local
    DNS lookup (SSRF guard); the sandbox's proxy resolves names itself, so that lookup fails here and the first run recorded 'URLError' for all 14 stations. The vetted download is therefore NOT exercised by this study."""
    fd, path = tempfile.mkstemp(suffix=".download")
    req = urllib.request.Request(url, headers={"User-Agent": "cartogen-ai-validation"})      # noqa: S310 - fixed https hosts of the national data
    with os.fdopen(fd, "wb") as f, urllib.request.urlopen(req, timeout=600) as r:      # noqa: S310
        while chunk := r.read(1 << 20):
            f.write(chunk)
    return path


def run(sites_path, out_path, use_reference=False, second_surface=False, national_streams=False, outline=False):
    """Inside real QGIS only: the plugin's own tools on every site. Records the area, the window report and the tool's warnings."""
    from qgis.core import QgsApplication, QgsProject
    app = QgsApplication([], True)
    app.initQgis()
    from cartogen_ai.core.agent.tools import dem_tools, watershed_tools
    spec = json.loads(Path(sites_path).read_text(encoding="utf-8"))
    work = Path(tempfile.mkdtemp(prefix="portability_"))
    results = []
    for s in spec["sites"]:
        started, rec = time.time(), {"site": s}
        QgsProject.instance().clear()
        dem = dem_tools.fetch_dem(lat=s["lat"], lon=s["lon"], radius_km=DEM_RADIUS_KM, output_path=str(work / f"dem_{s['site_no']}.tif"), output_name=f"dem_{s['site_no']}")
        rec["fetch_dem_ok"] = bool(dem.get("success"))
        if not dem.get("success"):
            rec["fetch_dem_error"] = dem.get("error")
        if dem.get("success"):
            w = watershed_tools.delineate_watershed(lat=s["lat"], lon=s["lon"], dem_layer=dem.get("layer_name"), layer_prefix=f"W{s['site_no']}",
                                                  reference_area_km2=s["published_area_km2"] if use_reference else None)
            rec["delineate"] = {k: w.get(k) for k in ("success", "error", "measurements", "outlet", "window", "warnings", "measurements_status", "reference_check", "main_stem_above_confluence")}
            if w.get("success"):
                rec["computed_km2"] = w["measurements"]["watershed_area_km2"]
                rec["error_percent"] = error_percent(rec["computed_km2"], s["published_area_km2"])
                rec["basin_closed"] = w["window"]["basin_closed"]
                if national_streams:
                    from cartogen_ai.core.agent.tools import national_stream_tools
                    national_stream_tools._download = _plain_download      # sandbox only: the shipped download vets each address by local DNS, which this sandbox cannot do (its proxy resolves names); see _plain_download
                    got = national_stream_tools.fetch_national_stream_network(lat=s["lat"], lon=s["lon"], radius_km=30, layer_name="National streams")
                    rec["national_streams"] = {k: got.get(k) for k in ("success", "line_count", "source", "error", "no_data", "message")}
                    if got.get("success"):
                        burned = watershed_tools.delineate_watershed(lat=s["lat"], lon=s["lon"], dem_layer=dem.get("layer_name"), layer_prefix=f"S{s['site_no']}", stream_layer="National streams")
                        rec["with_lines"] = ({"area": burned["measurements"]["watershed_area_km2"], "closed": bool(burned["window"]["basin_closed"])} if burned.get("success")
                                             else {"error": burned.get("error")})
                if outline:
                    rec["outline"] = outline_check(s["site_no"], f"W{s['site_no']} basin")
                if second_surface:
                    from cartogen_ai.core.agent.tools import watershed_second_surface
                    c = watershed_second_surface.check_watershed_second_surface(basin_layer=f"W{s['site_no']} basin")
                    rec["second_surface"] = {k: c.get(k) for k in ("verdict", "first_km2", "second_km2", "difference_percent_of_larger", "reason", "error")}
        rec["verdict"] = verdict(rec)
        rec["seconds"] = round(time.time() - started, 1)
        results.append(rec)
    Path(out_path).write_text(json.dumps(results, indent=1), encoding="utf-8")
    app.exitQgis()
    return results


def report(sites_path, out_path):
    results = json.loads(Path(out_path).read_text(encoding="utf-8"))
    for r in results:
        r["verdict"] = verdict(r)          # recomputed, so a file written before a rule change reads by the current rule
    lines = ["| Site | State | Published km2 | Computed km2 | Error | Basin closed | Verdict |", "|---|---|---|---|---|---|---|"]
    for r in results:
        s = r["site"]
        lines.append(f"| {s['site_no']} | {s['state']} | {s['published_area_km2']} | {r.get('computed_km2', '-')} | {r.get('error_percent', '-')} | {r.get('basin_closed', '-')} | {r['verdict']} |")
    counts = {v: sum(1 for r in results if r["verdict"] == v) for v in ("pass", "flagged", "fail", "refused")}
    return "\n".join(lines) + f"\n\n{counts}"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "select":
        opts = dict(zip(argv[1::2], argv[2::2], strict=False))
        states = dict.fromkeys(opts["--states"].split(","), "holdout") if "--states" in opts else None
        print(json.dumps(select(states, float(opts.get("--target", TARGET_SQMI))), indent=1))
    elif argv[0] == "select-intl":
        opts = dict(zip(argv[1::2], argv[2::2], strict=False))
        provinces = tuple(opts["--provinces"].split(",")) if "--provinces" in opts else FIRST_SIX_PROVINCES
        print(json.dumps(select_international(float(opts.get("--target", TARGET_SQMI)), provinces), indent=1))
    elif argv[0] == "run" and len(argv) in (3, 4):
        run(argv[1], argv[2], use_reference=len(argv) == 4 and argv[3] == "--use-reference", second_surface=len(argv) == 4 and argv[3] == "--second-surface",
            national_streams=len(argv) == 4 and argv[3] == "--national-streams", outline=len(argv) == 4 and argv[3] == "--outline")
    elif argv[0] == "report" and len(argv) == 3:
        print(report(argv[1], argv[2]))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

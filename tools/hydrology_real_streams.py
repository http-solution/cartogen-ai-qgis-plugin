#!/usr/bin/env python3
"""Does burning a REAL national stream network into the DEM fix the closed-and-wrong basins outside the US?

    python tools/hydrology_real_streams.py run out.json sites1.json [sites2.json ...]   (inside real QGIS with the internet)
    python tools/hydrology_real_streams.py report out.json

Rule fixed BEFORE the run (2026-12-07), nothing chosen per site: the same 27 stations of the two outside-the-US studies (12 in `international_sites`, 15 in `second_surface_blind_sites`, Canadian provinces and UK
regions). For each, delineate_watershed runs twice on the same Copernicus DEM, once without lines and once with the real hydrography of the country burned in at the default 5 m: United Kingdom: Ordnance Survey
Open Rivers `watercourse_link` (Open Government Licence v3); Canada: National Hydro Network (NHN) `NLFLOW` network linear flow lines (Open Government Licence - Canada), from the work units whose id starts with the
station number's first four characters and the work units one letter either side of it (the basin may cross a work-unit line; coverage is not guaranteed). The pass band is the studies' 10 percent of the published area.
What it measures: pass counts with and without the burn, and above all the number of basins that are closed and wrong. It does not test the tool on any other river network."""
import csv
import io
import json
import re
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PASS_PERCENT = 10.0
WINDOW_KM = 35
DEM_RADIUS_KM = 30
NHN_BASE = "https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_nhn_rhn"
OS_URL = "https://api.os.uk/downloads/v1/products/OpenRivers/downloads?area=GB&format=GeoPackage&redirect"
CACHE = Path("/work/.diagcache")


def is_uk(site):
    return str(site.get("state", "")).startswith("UK-")


def nhn_units(prefix, all_units):
    """Work unit ids to read for a station whose number starts with `prefix` (e.g. '02PC'): every unit whose first four characters are the prefix or the prefix with its last letter one up or down. Pure."""
    prefix = prefix.upper()
    if not re.fullmatch(r"\d\d[A-Z][A-Z]", prefix):
        return []
    wanted = {prefix}
    for step in (-1, 1):
        letter = chr(ord(prefix[3]) + step)
        if "A" <= letter <= "Z":
            wanted.add(prefix[:3] + letter)
    return sorted(u for u in all_units if u[:4].upper() in wanted)


def error_percent(computed, published):
    return round((computed - published) / published * 100.0, 1)


def verdict(area, closed, published):
    """'pass', 'flagged' (wrong but the tool said not confirmed whole) or 'fail' (closed and wrong). Pure."""
    if area is None:
        return "refused"
    if abs(error_percent(area, published)) <= PASS_PERCENT:
        return "pass"
    return "flagged" if closed is False else "fail"


def _download(url, dest):
    dest = Path(dest)
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "cartogen-ai-validation"})      # noqa: S310 - fixed https hosts above
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:      # noqa: S310
        while chunk := r.read(1 << 20):
            f.write(chunk)
    return dest


def uk_lines(lat, lon, out_path):
    from osgeo import gdal
    zpath = _download(OS_URL, CACHE / "oprvrs_gpkg.zip")
    gpkg = CACHE / "oprvrs_gb.gpkg"
    if not gpkg.exists():
        with zipfile.ZipFile(zpath) as z:
            z.extract("Data/oprvrs_gb.gpkg", CACHE / "oprvrs_x")
        (CACHE / "oprvrs_x" / "Data" / "oprvrs_gb.gpkg").rename(gpkg)
    box = _bbox(lat, lon)
    gdal.VectorTranslate(str(out_path), str(gpkg), format="GPKG", layerName="streams", dstSRS="EPSG:4326", spatFilter=box, spatSRS="EPSG:4326", where=None,
                         layers=["watercourse_link"], reproject=True)
    return out_path


def _bbox(lat, lon, km=WINDOW_KM):
    import math
    dlat = km / 110.54
    dlon = km / (111.32 * math.cos(math.radians(lat)))
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


def canada_lines(site, out_path):
    from osgeo import gdal
    index_path = _download(NHN_BASE + "/index/NHN_INDEX.csv", CACHE / "NHN_INDEX.csv")
    units = [row["DATASETNAM"] for row in csv.DictReader(io.StringIO(Path(index_path).read_text(encoding="latin-1")))]
    chosen = nhn_units(str(site["site_no"])[:4], units)
    box = _bbox(site["lat"], site["lon"])
    wrote = 0
    for u in chosen:
        region = u[:2]
        zpath = _download(f"{NHN_BASE}/shp_en/{region}/nhn_rhn_{u.lower()}_shp_en.zip", CACHE / "nhn" / f"{u}.zip")
        with zipfile.ZipFile(zpath) as z:
            members = [n for n in z.namelist() if n.upper().endswith("_HN_NLFLOW_1.SHP")]
            if not members:
                continue
            stem = members[0][:-4]
            target = CACHE / "nhn" / u
            target.mkdir(exist_ok=True)
            for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
                if stem + ext in z.namelist():
                    z.extract(stem + ext, target)
        src = target / (stem + ".shp")
        gdal.VectorTranslate(str(out_path), str(src), format="GPKG", layerName="streams", dstSRS="EPSG:4326", spatFilter=box, spatSRS="EPSG:4326",
                             accessMode="append" if wrote else None, reproject=True)
        wrote += 1
    return out_path if wrote else None, chosen


def run(out_path, site_files):
    from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
    app = QgsApplication([], True)
    app.initQgis()
    from cartogen_ai.core.agent.tools import dem_tools, watershed_tools
    sites = []
    for f in site_files:
        sites += [s for s in json.loads(Path(f).read_text(encoding="utf-8"))["sites"] if str(s.get("state", "")).startswith(("UK-", "CA-"))]      # the 15 non-US stations of the blind file
    work = Path(tempfile.mkdtemp(prefix="realstreams_"))
    results = []
    for s in sites:
        rec = {"site": s}
        QgsProject.instance().clear()
        dem = dem_tools.fetch_dem(lat=s["lat"], lon=s["lon"], radius_km=DEM_RADIUS_KM, output_path=str(work / f"dem_{s['site_no']}.tif"), output_name="dem")
        if not dem.get("success"):
            rec["error"] = dem.get("error")
            results.append(rec)
            continue
        base = watershed_tools.delineate_watershed(lat=s["lat"], lon=s["lon"], dem_layer="dem", layer_prefix="B")
        rec["baseline"] = {"area": base["measurements"]["watershed_area_km2"], "closed": bool(base["window"]["basin_closed"])} if base.get("success") else {"error": base.get("error")}
        try:
            lines_path = work / f"lines_{s['site_no']}.gpkg"
            if is_uk(s):
                uk_lines(s["lat"], s["lon"], lines_path)
                rec["lines_source"] = "OS Open Rivers watercourse_link"
            else:
                got, units = canada_lines(s, lines_path)
                rec["lines_source"] = f"NHN NLFLOW work units {units}" if got else f"no NHN NLFLOW lines found in {units}"
                if not got:
                    raise RuntimeError(rec["lines_source"])
            layer = QgsVectorLayer(str(lines_path) + "|layername=streams", "streams", "ogr")
            rec["lines_valid"], rec["line_count"] = layer.isValid(), layer.featureCount()
            QgsProject.instance().addMapLayer(layer)
            burned = watershed_tools.delineate_watershed(lat=s["lat"], lon=s["lon"], dem_layer="dem", layer_prefix="S", stream_layer="streams")
            rec["burn"] = ({"area": burned["measurements"]["watershed_area_km2"], "closed": bool(burned["window"]["basin_closed"]), "lines_used": (burned.get("stream_burn") or {}).get("lines_used")}
                           if burned.get("success") else {"error": burned.get("error")})
        except Exception as e:      # a site whose lines could not be had is recorded, not hidden
            rec["burn"] = {"error": f"{type(e).__name__}: {e}"[:300]}
        results.append(rec)
        print(s["state"], s["site_no"], rec.get("baseline"), rec.get("burn"), flush=True)
    Path(out_path).write_text(json.dumps(results, indent=1), encoding="utf-8")
    app.exitQgis()
    return results


def report(out_path):
    results = json.loads(Path(out_path).read_text(encoding="utf-8"))
    lines = ["| Site | Published | No lines | Verdict | With real lines | Verdict |", "|---|---|---|---|---|---|"]
    tally = {"base": {"pass": 0, "flagged": 0, "fail": 0, "refused": 0}, "burn": {"pass": 0, "flagged": 0, "fail": 0, "refused": 0}}
    for r in results:
        pub = r["site"]["published_area_km2"]
        cells = []
        for key, name in (("baseline", "base"), ("burn", "burn")):
            x = r.get(key) or {}
            v = verdict(x.get("area"), x.get("closed"), pub)
            tally[name][v] += 1
            shown = f"{x['area']} ({error_percent(x['area'], pub):+g}%){'' if x.get('closed') else ' open'}" if "area" in x else (x.get("error") or "-")[:40]
            cells += [shown, v]
        lines.append(f"| {r['site']['state']} {r['site']['site_no']} | {pub} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + f"\n\nwithout lines: {tally['base']}\nwith real lines: {tally['burn']}"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 3 and argv[0] == "run":
        run(argv[1], argv[2:])
    elif len(argv) == 2 and argv[0] == "report":
        print(report(argv[1]))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

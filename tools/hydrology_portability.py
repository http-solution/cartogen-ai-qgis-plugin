#!/usr/bin/env python3
"""Does delineate_watershed work anywhere, or only where it was tuned? A site-independent check against drainage areas that USGS publishes for its stream gauges.

    python tools/hydrology_portability.py select > sites.json      (needs the internet; USGS NWIS site service)
    python tools/hydrology_portability.py select --target 25 --states GA,VT,OR,NM,MT,KY > holdout.json   (a second, different set: new states and a smaller target size)
    python tools/hydrology_portability.py run sites.json out.json  (inside real QGIS: runs the plugin's own fetch_dem and delineate_watershed)
    python tools/hydrology_portability.py report sites.json out.json   (a plain table)

The rule is fixed BEFORE any run (docs/validation/hydrology_portability_sites_2026-12-04.json holds the sites it chose): for each of six states with very different terrain and climate, the
active stream gauge with instantaneous data and a published drainage area of 10 to 80 square miles that is closest to 40 square miles, ties by the lowest site number. The pass band is also
fixed beforehand: the computed area within 10 percent of the published one. No parameter is tuned per site; the DEM is fetched with the same radius everywhere.
What it proves and does not: it checks the basin's SIZE on a 30 m surface model against USGS's own published number. It says nothing about stage, discharge or flood depth."""
import json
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
    return "flagged" if record.get("basin_closed") is False else "fail"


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


def run(sites_path, out_path):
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
        if dem.get("success"):
            w = watershed_tools.delineate_watershed(lat=s["lat"], lon=s["lon"], dem_layer=dem.get("layer_name"), layer_prefix=f"W{s['site_no']}")
            rec["delineate"] = {k: w.get(k) for k in ("success", "error", "measurements", "outlet", "window", "warnings", "measurements_status")}
            if w.get("success"):
                rec["computed_km2"] = w["measurements"]["watershed_area_km2"]
                rec["error_percent"] = error_percent(rec["computed_km2"], s["published_area_km2"])
                rec["basin_closed"] = w["window"]["basin_closed"]
        rec["verdict"] = verdict(rec)
        rec["seconds"] = round(time.time() - started, 1)
        results.append(rec)
    Path(out_path).write_text(json.dumps(results, indent=1), encoding="utf-8")
    app.exitQgis()
    return results


def report(sites_path, out_path):
    results = json.loads(Path(out_path).read_text(encoding="utf-8"))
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
    elif argv[0] == "run" and len(argv) == 3:
        run(argv[1], argv[2])
    elif argv[0] == "report" and len(argv) == 3:
        print(report(argv[1], argv[2]))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Can a second, independent elevation model catch a confidently wrong basin at a point with no published area?

    python tools/hydrology_two_surface.py run out.json sites1.json [sites2.json ...]   (inside real QGIS with the internet)
    python tools/hydrology_two_surface.py report out.json

The question and the rule are fixed BEFORE the run (2026-12-06): for each site the plugin's own delineate_watershed is run on the Copernicus GLO-30 DEM it already uses and, separately, on the
AWS 'Terrain Tiles' (terrarium encoding, zoom 12, an SRTM/national-DEM composite) resampled to 1 arc-second over the same area. A basin is FLAGGED when the two areas differ by more than 20 percent
of the larger one, or when either is not confirmed whole. The flag is then scored against USGS/ECCC/NRFA published areas: how many of the basins outside the 10 percent band does it catch, and how
many of the correct ones does it flag wrongly. The 20 percent threshold is not tuned afterwards; a sensitivity table is printed for information only.
Not a validation of either model: both are surface models of the same ground and can share an error (a forest, a pond, a culvert)."""
import json
import math
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ZOOM = 12
DEM_RADIUS_KM = 30
THRESHOLD = 0.20
PASS_PERCENT = 10.0
TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def tile_xy(lat, lon, z=ZOOM):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    return int(x), int(y)


def bbox_around(lat, lon, radius_km):
    dlat = radius_km / 110.54
    dlon = radius_km / (111.32 * math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def disagreement(a, b):
    """Relative difference of two areas, of the larger. Pure."""
    return abs(a - b) / max(a, b, 1e-9)


def flagged(rec, threshold=THRESHOLD):
    """True when the two surfaces disagree by more than `threshold`, or either did not give a basin confirmed whole. Pure."""
    a, b = rec.get("cop"), rec.get("ter")
    if not a or not b or not a.get("closed") or not b.get("closed"):
        return True
    return disagreement(a["area"], b["area"]) > threshold


def terrarium_dem(lat, lon, radius_km, path):
    """Write the terrarium tiles around a point as a 1 arc-second EPSG:4326 GeoTIFF at `path`. Needs GDAL and numpy."""
    import numpy as np
    from osgeo import gdal, osr
    gdal.UseExceptions()
    west, south, east, north = bbox_around(lat, lon, radius_km)
    x0, y1 = tile_xy(south, west)
    x1, y0 = tile_xy(north, east)
    nx, ny = x1 - x0 + 1, y1 - y0 + 1
    mosaic = np.full((ny * 256, nx * 256), np.nan, dtype=np.float32)
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            with urllib.request.urlopen(TILE_URL.format(z=ZOOM, x=tx, y=ty), timeout=60) as response:      # noqa: S310 - fixed https URL
                png = response.read()
            vsi = f"/vsimem/t_{tx}_{ty}.png"
            gdal.FileFromMemBuffer(vsi, png)
            ds = gdal.Open(vsi)
            r, g, b = (ds.GetRasterBand(i).ReadAsArray().astype("float32") for i in (1, 2, 3))
            ds = None
            gdal.Unlink(vsi)
            mosaic[(ty - y0) * 256:(ty - y0 + 1) * 256, (tx - x0) * 256:(tx - x0 + 1) * 256] = r * 256.0 + g + b / 256.0 - 32768.0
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


def _delineate(dem_layer_name, s, reference=None):
    from cartogen_ai.core.agent.tools import watershed_tools
    w = watershed_tools.delineate_watershed(lat=s["lat"], lon=s["lon"], dem_layer=dem_layer_name, layer_prefix="W", reference_area_km2=reference)
    if not w.get("success"):
        return {"error": w.get("error")}
    return {"area": w["measurements"]["watershed_area_km2"], "closed": bool(w["window"]["basin_closed"])}


def run(out_path, site_files):
    from qgis.core import QgsApplication, QgsProject, QgsRasterLayer
    app = QgsApplication([], True)
    app.initQgis()
    from cartogen_ai.core.agent.tools import dem_tools
    sites = []
    for f in site_files:
        sites += json.loads(Path(f).read_text(encoding="utf-8"))["sites"]
    work = Path(tempfile.mkdtemp(prefix="twosurface_"))
    results = []
    for s in sites:
        rec = {"site": s}
        started = time.time()
        QgsProject.instance().clear()
        dem = dem_tools.fetch_dem(lat=s["lat"], lon=s["lon"], radius_km=DEM_RADIUS_KM, output_path=str(work / f"cop_{s['site_no']}.tif"), output_name="cop")
        rec["cop"] = _delineate(dem.get("layer_name"), s) if dem.get("success") else {"error": dem.get("error")}
        try:
            p = terrarium_dem(s["lat"], s["lon"], DEM_RADIUS_KM, str(work / f"ter_{s['site_no']}.tif"))
            layer = QgsRasterLayer(p, "ter")
            QgsProject.instance().addMapLayer(layer)
            rec["ter"] = _delineate("ter", s)
        except Exception as e:      # a failed second surface is recorded, not hidden
            rec["ter"] = {"error": f"{type(e).__name__}: {e}"}
        rec["seconds"] = round(time.time() - started, 1)
        results.append(rec)
        print(s["state"], s["site_no"], rec["cop"], rec["ter"], flush=True)
    Path(out_path).write_text(json.dumps(results, indent=1), encoding="utf-8")
    app.exitQgis()
    return results


def _wrong(rec, which):
    r = rec.get(which)
    if not r or "area" not in r:
        return None
    return abs((r["area"] - rec["site"]["published_area_km2"]) / rec["site"]["published_area_km2"] * 100.0) > PASS_PERCENT


def report(out_path):
    results = json.loads(Path(out_path).read_text(encoding="utf-8"))
    lines = ["| Site | Published | Copernicus | closed | Terrain tiles | closed | Differ | Flagged | Copernicus wrong |", "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        a, b = r.get("cop") or {}, r.get("ter") or {}
        diff = f"{disagreement(a['area'], b['area']) * 100:.0f}%" if "area" in a and "area" in b else "-"
        lines.append(f"| {r['site']['state']} {r['site']['site_no']} | {r['site']['published_area_km2']} | {a.get('area', '-')} | {a.get('closed', '-')} | {b.get('area', '-')} | {b.get('closed', '-')} | {diff} | {'FLAG' if flagged(r) else ''} | {'wrong' if _wrong(r, 'cop') else ''} |")
    out = "\n".join(lines) + "\n"
    for th in (0.10, 0.20, 0.30, 0.50):
        wrong = [r for r in results if _wrong(r, "cop")]
        right = [r for r in results if _wrong(r, "cop") is False]
        caught = sum(1 for r in wrong if flagged(r, th))
        false = sum(1 for r in right if flagged(r, th))
        out += f"\nthreshold {th:.0%}: flags {caught} of {len(wrong)} Copernicus-wrong basins, and {false} of {len(right)} correct ones" + ("   <- the rule fixed beforehand" if th == THRESHOLD else "")
    return out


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

# ruff: noqa
"""Case study script (Wadi Musa - Petra). Written for one-off use in the QGIS 4.2.2 CI docker image (paths /case, /repo); see CASE_STUDY.md section 9. Not part of the plugin."""
import os, sys, json, math
sys.path[:0] = ["/repo", "/repo/src"]
os.chdir("/case")
import numpy as np
from osgeo import gdal, ogr, osr
gdal.UseExceptions(); ogr.UseExceptions()
from tests.test_network_units_live import _boot
print("boot:", repr(_boot()))
from qgis.core import QgsProject, QgsRasterLayer
lay = QgsRasterLayer("out/dem.tif", "Wadi Musa DEM"); QgsProject.instance().addMapLayer(lay)
from cartogen_ai.core.agent.tools import terrain_flood_tools as t, terrain_hydrology as th
info, err = t._read_dem("Wadi Musa DEM"); assert not err, err
dem = info["array"]; gt = info["gt"]; H, W = dem.shape; cell = info["cell_area_m2"]
prep = th.prepare(dem, info["dx_m"], info["dy_m"]); acc = prep["acc"]; down = prep["down"]
def xy(r, c): return gt[0] + (c + .5) * gt[1], gt[3] + (r + .5) * gt[5]
def rc(x, y): return int((y - gt[3]) / gt[5]), int((x - gt[0]) / gt[1])
tr = osr.CoordinateTransformation((lambda s: (s.ImportFromEPSG(4326), s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER), s)[2])(osr.SpatialReference()),
                                  (lambda s: (s.ImportFromEPSG(32636), s)[1])(osr.SpatialReference()))
def to_utm(lon, lat): p = tr.TransformPoint(lon, lat); return p[0], p[1]
# --- pour point: Petra centre, snapped to the strongest channel within 400 m, then followed down the main wadi until the basin is as big as the published catchment (79.03 km2)
px, py = to_utm(35.4432, 30.3282); r0, c0 = rc(px, py)
win = [(r, c) for r in range(r0 - 13, r0 + 14) for c in range(c0 - 13, c0 + 14) if 0 <= r < H and 0 <= c < W]
r0, c0 = max(win, key=lambda p: acc[p]); flat = r0 * W + c0
path = [flat]
while down[path[-1]] >= 0 and acc.ravel()[path[-1]] * cell / 1e6 < 130 and len(path) < 4000: path.append(int(down[path[-1]]))
areas = [acc.ravel()[p] * cell / 1e6 for p in path]
print("basin area along the wadi below Petra (km2, every 10th cell):", [round(a, 1) for a in areas[::10]])
k = int(np.argmin([abs(a - 79.03) for a in areas])); path = path[:k + 1]
out_flat = path[-1]; out_r, out_c = divmod(out_flat, W)
print("petra snapped cell area km2", round(acc.ravel()[flat] * cell / 1e6, 2), "outlet for 79 km2 at", xy(out_r, out_c), "channel km below Petra", round(len(path) * 30 / 1000, 2),
      "elev", dem[out_r, out_c])
# --- basin = every cell whose D8 chain reaches out_flat
order = np.argsort(down, kind="stable"); sd = down[order]; starts = np.searchsorted(sd, np.arange(H * W)); ends = np.searchsorted(sd, np.arange(H * W), side="right")
basin = np.zeros(H * W, bool); stack = [out_flat]; basin[out_flat] = True
while stack:
    n = stack.pop(); ch = order[starts[n]:ends[n]]
    for k in ch:
        if not basin[k]: basin[k] = True; stack.append(int(k))
basin = basin.reshape(H, W)
print("basin km2", round(basin.sum() * cell / 1e6, 2), "touches DEM edge:", bool(basin[0].any() or basin[-1].any() or basin[:, 0].any() or basin[:, -1].any()))
# --- streams, HAND, slope
channel = th.channel_mask(acc, int(round(1.0e6 / cell)))
lines = th.stream_lines(prep, channel, info["dx_m"], info["dy_m"])
hand = th.hand(dem, prep, channel)
gy, gx = np.gradient(np.where(np.isfinite(dem), dem, np.nanmean(dem)), 30.0); slope = np.degrees(np.arctan(np.hypot(gx, gy)))
# --- land cover -> runoff curve number (groups as in the published study's Table 5)
gdal.Warp("out/wc30.tif", "out/worldcover.tif", dstSRS="EPSG:32636", xRes=30, yRes=30, outputBounds=(gt[0], gt[3] + gt[5] * H, gt[0] + gt[1] * W, gt[3]), resampleAlg="mode", format="GTiff")
_wc = gdal.Open("out/wc30.tif"); wc = _wc.GetRasterBand(1).ReadAsArray().astype(int); _wc = None
cn_map = {10: 66, 20: 79, 30: 79, 40: 81, 50: 98, 60: 91, 80: 100, 90: 85, 95: 85, 100: 79}
cn = np.vectorize(lambda v: cn_map.get(int(v), 85))(wc).astype(float)
def score(v, edges, rising=True):
    s = np.digitize(v, edges) + 1                          # 1..len(edges)+1
    return s if rising else (len(edges) + 2 - s)
accarea = acc * cell / 1e6
S_hand = score(np.nan_to_num(hand, nan=999), [2, 5, 10, 25], rising=False)
S_slope = score(slope, [2, 5, 10, 20], rising=False)
S_acc = score(accarea, [0.3, 1, 3, 10], rising=True)
S_cn = score(cn, [75, 85, 90, 95], rising=True)
w_ = {"hand": .19, "slope": .12, "acc": .13, "cn": .04}; sw = sum(w_.values()); w_ = {k: v / sw for k, v in w_.items()}
idx = w_["hand"] * S_hand + w_["slope"] * S_slope + w_["acc"] * S_acc + w_["cn"] * S_cn
def natural_breaks(v, k, iters=60):
    """1-D k-means on the basin's scores: the same idea as ArcGIS 'natural breaks' (Jenks), which the published study used."""
    v = np.sort(v[np.isfinite(v)]); c = np.quantile(v, np.linspace(0, 1, k + 2)[1:-1])
    for _ in range(iters):
        lab = np.abs(v[:, None] - c[None, :]).argmin(1); c = np.array([v[lab == j].mean() if (lab == j).any() else c[j] for j in range(k)])
    c = np.sort(c); return list((c[:-1] + c[1:]) / 2)
BREAKS = natural_breaks(idx[basin], 5); print("natural breaks of the 1-5 score", [round(b, 2) for b in BREAKS])
cls = np.digitize(idx, BREAKS)                                  # 0 very low .. 4 very high
names = ["Very low", "Low", "Moderate", "High", "Very high"]
shares = {n: round(float(((cls == i) & basin).sum() / basin.sum() * 100), 1) for i, n in enumerate(names)}
print("weights", {k: round(v, 3) for k, v in w_.items()}); print("hazard share % of basin", shares, "high+very high", round(shares["High"] + shares["Very high"], 1))
# --- save rasters
def save(path, arr, nodata=-9999):
    d = gdal.GetDriverByName("GTiff").Create(path, W, H, 1, gdal.GDT_Float32); d.SetGeoTransform(gt); d.SetProjection(info["projection"])
    b = d.GetRasterBand(1); b.SetNoDataValue(nodata); b.WriteArray(np.where(np.isfinite(arr), arr, nodata).astype("float32")); b.FlushCache()
save("out/hazard_class.tif", np.where(basin, cls + 1, np.nan)); save("out/hand.tif", hand); save("out/basin_mask.tif", basin.astype(float))
# --- OSM roads and buildings in the window
xs = [gt[0], gt[0] + gt[1] * W]; ys = [gt[3] + gt[5] * H, gt[3]]
inv = osr.CoordinateTransformation((lambda s: (s.ImportFromEPSG(32636), s)[1])(osr.SpatialReference()), (lambda s: (s.ImportFromEPSG(4326), s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER), s)[2])(osr.SpatialReference()))
lo = inv.TransformPoint(xs[0], ys[0]); hi = inv.TransformPoint(xs[1], ys[1])
def read(path, kind):
    ds = ogr.Open(path); lyr = ds.GetLayer(0); lyr.SetSpatialFilterRect(lo[0], lo[1], hi[0], hi[1]); res = []
    for f in lyr:
        g = f.GetGeometryRef()
        if g is None: continue
        g = g.Clone(); g.Transform(tr)
        res.append(g)
    return res
def flat_lines(gs):
    for g in gs:
        for i in range(g.GetGeometryCount()) if g.GetGeometryCount() else [None]:
            yield g if i is None else g.GetGeometryRef(i)
roads = [g for g in flat_lines(read("roads/roads.gpkg", "l")) if g.GetPointCount() > 1]; blds = read("bld/buildings.gpkg", "p")
print("roads", len(roads), "buildings", len(blds))
cent = np.array([(g.Centroid().GetX(), g.Centroid().GetY()) for g in blds]) if blds else np.zeros((0, 2))
bi = np.array([rc(x, y) for x, y in cent]) if len(cent) else np.zeros((0, 2), int)
ok = (bi[:, 0] >= 0) & (bi[:, 0] < H) & (bi[:, 1] >= 0) & (bi[:, 1] < W) if len(bi) else np.zeros(0, bool)
bi = bi[ok]; cent = cent[ok]
inb = basin[bi[:, 0], bi[:, 1]]; bcls = cls[bi[:, 0], bi[:, 1]]; bh = hand[bi[:, 0], bi[:, 1]]
expo = {"buildings_in_dem_window": int(len(bi)), "buildings_in_basin": int(inb.sum()),
        "by_hazard_class_in_basin": {n: int(((bcls == i) & inb).sum()) for i, n in enumerate(names)},
        "within_stage_m_of_channel": {f"{h} m": int(((bh <= h) & inb).sum()) for h in (1, 2, 3, 5)}}
print("exposure", json.dumps(expo))
# road length in HAND<=2 m (sampled along the lines every 30 m)
rl = {2: 0.0, 5: 0.0}; rtot = 0.0
for g in roads:
    L = g.Length(); n = max(1, int(L // 30))
    for k in range(n):
        p = g.Value(L * (k + .5) / n); r, c = rc(p.GetX(), p.GetY())
        if 0 <= r < H and 0 <= c < W and basin[r, c]:
            rtot += L / n
            for h in rl:
                if hand[r, c] <= h: rl[h] += L / n
expo["roads_in_basin_km"] = round(rtot / 1000, 1); expo["roads_within_2m_of_channel_km"] = round(rl[2] / 1000, 2); expo["roads_within_5m_of_channel_km"] = round(rl[5] / 1000, 2)
json.dump({"basin_km2": round(float(basin.sum() * cell / 1e6), 2), "hazard_share_percent": shares, "weights": {k: round(v, 3) for k, v in w_.items()}, "exposure": expo,
           "natural_breaks": [round(b, 2) for b in BREAKS], "outlet_xy": xy(out_r, out_c), "outlet_elev_m": float(dem[out_r, out_c]), "stream_reaches": len(lines), "max_strahler": max(l["strahler"] for l in lines)}, open("out/results.json", "w"), indent=1)
# --- pickle the pieces for rendering
import pickle
pickle.dump({"dem": dem, "gt": gt, "basin": basin, "cls": cls, "hand": hand, "idx": idx, "lines": [{"cells": l["cells"], "s": l["strahler"]} for l in lines],
             "roads": [[(g.GetX(i), g.GetY(i)) for i in range(g.GetPointCount())] for g in roads],
             "blds": [g.GetBoundary().ExportToWkt() if False else [(g.GetGeometryRef(0).GetX(i), g.GetGeometryRef(0).GetY(i)) for i in range(g.GetGeometryRef(0).GetPointCount())] for g in blds if g.GetGeometryCount() >= 1 and g.GetGeometryRef(0).GetPointCount() > 2],
             "outlet": xy(out_r, out_c), "petra": to_utm(35.4432, 30.3282), "wadi_musa": to_utm(35.4833, 30.3167)}, open("out/render.pkl", "wb"))
print("done")

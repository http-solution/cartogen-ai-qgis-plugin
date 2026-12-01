# ruff: noqa
"""Sensitivity tests behind AUDIT_2026-12-01.md (paths /case). Run after analysis.py, in the QGIS 4.2.2 CI image."""
import os, sys, json
sys.path[:0] = ["/repo", "/repo/src"]; os.chdir("/case")
import numpy as np
from osgeo import gdal
gdal.UseExceptions()
from cartogen_ai.core.agent.tools import terrain_hydrology as th
ref = gdal.Open("out/dem.tif"); gt = ref.GetGeoTransform(); W, H = ref.RasterXSize, ref.RasterYSize; ref = None
b = (gt[0], gt[3] + gt[5] * H, gt[0] + gt[1] * W, gt[3])
gdal.Warp("out/dem_srtm.tif", "N30E035.hgt", outputBounds=b, dstSRS="EPSG:32636", xRes=30, yRes=30, resampleAlg="bilinear", srcNodata=-32768, dstNodata=-9999, outputType=gdal.GDT_Float32)
def load(p):
    d = gdal.Open(p); band = d.GetRasterBand(1); a = band.ReadAsArray().astype(float); a[a == band.GetNoDataValue()] = np.nan; return a
cop, srtm = load("out/dem.tif"), load("out/dem_srtm.tif")
_w = gdal.Open("out/wc30.tif"); wc = _w.GetRasterBand(1).ReadAsArray().astype(int); _w = None
cn_map = {10: 66, 20: 79, 30: 79, 40: 81, 50: 98, 60: 91, 80: 100, 90: 85, 95: 85, 100: 79}
cn = np.vectorize(lambda v: cn_map.get(int(v), 85))(wc).astype(float)
OUT = (732068.8, 3360514.8)
def upstream(down, flat0):
    order = np.argsort(down, kind="stable"); sd = down[order]; n = H * W
    st = np.searchsorted(sd, np.arange(n)); en = np.searchsorted(sd, np.arange(n), side="right")
    m = np.zeros(n, bool); m[flat0] = True; stack = [flat0]
    while stack:
        k = stack.pop()
        for c in order[st[k]:en[k]]:
            if not m[c]: m[c] = True; stack.append(int(c))
    return m.reshape(H, W)
def pipeline(dem):
    prep = th.prepare(dem, 30.0, 30.0); acc = prep["acc"]; down = prep["down"]
    r, c = 178, 101                                        # the exact outlet cell of the case study (area 78.68 km2 on the Copernicus DEM)
    basin = upstream(down, r * W + c)
    chain = [r * W + c]
    for _ in range(8): chain.append(int(down[chain[-1]]))
    sens = [round(float(acc.ravel()[k] * 900 / 1e6), 1) for k in chain]
    channel = th.channel_mask(acc, int(round(1e6 / 900))); hand = th.hand(dem, prep, channel)
    gy, gx = np.gradient(np.where(np.isfinite(dem), dem, np.nanmean(dem)), 30.0); slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    return dict(sens=sens, basin=basin, acc=acc, hand=hand, slope=slope, area=float(basin.sum() * 900 / 1e6), snapped=(r, c))
def score(v, edges, rising=True):
    s = np.digitize(v, edges) + 1
    return s if rising else (len(edges) + 2 - s)
def index(p, w=(.19, .12, .13, .04), flip_slope=False, no_cn=False):
    sh = score(np.nan_to_num(p["hand"], nan=999), [2, 5, 10, 25], False); ss = score(p["slope"], [2, 5, 10, 20], flip_slope)
    sa = score(p["acc"] * 900 / 1e6, [.3, 1, 3, 10], True); sc = score(cn, [75, 85, 90, 95], True)
    ww = np.array([w[0], w[1], w[2], 0 if no_cn else w[3]]); ww = ww / ww.sum()
    return ww[0] * sh + ww[1] * ss + ww[2] * sa + ww[3] * sc, (sh, ss, sa, sc)
def nb(v, k=5):
    v = np.sort(v[np.isfinite(v)]); c = np.quantile(v, np.linspace(0, 1, k + 2)[1:-1])
    for _ in range(60):
        lab = np.abs(v[:, None] - c[None, :]).argmin(1); c = np.array([v[lab == j].mean() if (lab == j).any() else c[j] for j in range(k)])
    c = np.sort(c); return list((c[:-1] + c[1:]) / 2)
def classes(idx, mask): return np.digitize(idx, nb(idx[mask]))
def kappa(a, b):
    k = 5; m = np.zeros((k, k)); np.add.at(m, (a, b), 1); n = m.sum(); po = np.trace(m) / n; pe = (m.sum(0) * m.sum(1)).sum() / n ** 2; return (po - pe) / (1 - pe), po
out = {}
P1, P2 = pipeline(cop), pipeline(srtm)
base = P1["basin"]
d = (cop - srtm)[base & np.isfinite(cop) & np.isfinite(srtm)]
out["dem_difference_in_basin_m"] = {"mean": round(float(d.mean()), 2), "rmse": round(float(np.sqrt((d ** 2).mean())), 2), "p05": round(float(np.percentile(d, 5)), 1), "p95": round(float(np.percentile(d, 95)), 1)}
out["area_at_outlet_cell_and_each_cell_downstream_km2"] = {"copernicus": P1["sens"], "srtm": P2["sens"]}
out["basin_area_km2"] = {"copernicus": round(P1["area"], 2), "srtm_same_outlet": round(P2["area"], 2)}
inter = (P1["basin"] & P2["basin"]).sum(); uni = (P1["basin"] | P2["basin"]).sum(); out["basin_overlap_jaccard"] = round(float(inter / uni), 3)
# stage sensitivity
for s in (1, 3, 5):
    a = (P1["hand"] <= s) & base; b2 = (P2["hand"] <= s) & base
    out[f"stage_{s}m_area_km2"] = {"copernicus": round(float(a.sum() * 900 / 1e6), 2), "srtm": round(float(b2.sum() * 900 / 1e6), 2), "jaccard": round(float((a & b2).sum() / max(1, (a | b2).sum())), 3)}
out["stage_area_if_stage_is_off_by_pm_1m_at_3m_km2"] = {"2m": round(float(((P1["hand"] <= 2) & base).sum() * 900 / 1e6), 2), "3m": round(float(((P1["hand"] <= 3) & base).sum() * 900 / 1e6), 2), "4m": round(float(((P1["hand"] <= 4) & base).sum() * 900 / 1e6), 2)}
# class sensitivity
i0, sc0 = index(P1); c0 = classes(i0, base); sh0 = {n: round(float(((c0 == k) & base).sum() / base.sum() * 100), 1) for k, n in enumerate(["VL", "L", "M", "H", "VH"])}
out["base_shares"] = sh0
variants = {"equal weights": dict(w=(.25, .25, .25, .25)), "slope flipped (steep = high, as the paper's text implies)": dict(flip_slope=True), "no land-cover factor": dict(no_cn=True),
            "HAND weight halved": dict(w=(.095, .12, .13, .04))}
out["variants_vs_base"] = {}
for name, kw in variants.items():
    i1, _ = index(P1, **kw); c1 = classes(i1, base); kp, po = kappa(c0[base], c1[base]); hv = float((c1[base] >= 3).mean() * 100); hb = float((c0[base] >= 3).mean() * 100)
    both = float(((c0 >= 3) & (c1 >= 3) & base).sum() / max(1, ((c0 >= 3) | (c1 >= 3)) .__and__(base).sum()))
    out["variants_vs_base"][name] = {"kappa": round(float(kp), 2), "same_class_percent": round(po * 100, 1), "high_or_very_high_percent": round(hv, 1), "high_class_overlap_jaccard": round(both, 2)}
i2, _ = index(P2); c2 = classes(i2, base); kp, po = kappa(c0[base], c2[base]); out["srtm_instead_of_copernicus"] = {"kappa": round(float(kp), 2), "same_class_percent": round(po * 100, 1),
    "high_or_very_high_percent": round(float((c2[base] >= 3).mean() * 100), 1), "high_class_overlap_jaccard": round(float(((c0 >= 3) & (c2 >= 3) & base).sum() / max(1, (((c0 >= 3) | (c2 >= 3)) & base).sum())), 2)}
# collinearity of the factor scores (Spearman) in the basin
def rank(x): return np.argsort(np.argsort(x))
idxs = np.flatnonzero(base.ravel()); rng = np.random.default_rng(1); s = rng.choice(idxs, 20000, replace=False)
fs = [x.ravel()[s].astype(float) for x in sc0]; names = ["HAND", "slope", "accumulation", "curve number"]; R = np.corrcoef([rank(f) for f in fs])
out["spearman_between_factor_scores"] = {f"{names[i]}~{names[j]}": round(float(R[i, j]), 2) for i in range(4) for j in range(i + 1, 4)}
# buildings: how many sit on channel cells
out["note_hand_zero_cells_in_basin_percent"] = round(float(((P1["hand"] == 0) & base).sum() / base.sum() * 100), 2)
# how much does the outlet choice matter for 'agreement' (area at nearby channel cells)
print(json.dumps(out, indent=1)); json.dump(out, open("out/audit_results.json", "w"), indent=1)

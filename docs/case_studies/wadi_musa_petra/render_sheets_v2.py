# ruff: noqa
"""Draws the three v2 sheets (A3, PNG and PDF) of the case study. Colours come from core/representation/style_profiles.py (the system registry); this script defines no palette. matplotlib, paths /case and /repo. A target look drawn by a script, not made by the plugin layout engine."""
import pickle, json, textwrap, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.patheffects as pe
from matplotlib.colors import LinearSegmentedColormap, ListedColormap, to_rgb
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.patches import Rectangle, Patch, Polygon
import sys
sys.path.insert(0, "/repo/src")
from cartogen_ai.core.representation import style_profiles as sp      # the system's one colour registry; this script defines no palette of its own
PAL = {"susceptibility_5": {"colours": sp.colours("YlOrRd"), "names": ["Very low", "Low", "Moderate", "High", "Very high"]},      # the disaster_risk profile's intensity palette
       "depth_4": {"colours": sp.colours("Blues")[1:]}, "elevation_5": {"colours": sp.colours("Greys")}}                          # engineering profile: greys under hillshade
FX = {"stream": "#1f5fa8", "watershed_outline": "#262626", "watershed_halo": "#ffffff", "building_fill": "#7a7a7a", "building_outline": "#444444", "road": "#ffffff",
      "road_casing": "#9a9a9a", "label": "#1a1a1a", "uncertainty_hatch": "#1a1a1a", "neatline": "#1a1a1a"}
d = pickle.load(open("/case/out/render.pkl", "rb")); e = pickle.load(open("/case/out/render2.pkl", "rb"))
dem, gt, basin = d["dem"], d["gt"], d["basin"]; H, W = dem.shape
X = gt[0] + (np.arange(W) + .5) * gt[1]; Y = gt[3] + (np.arange(H) + .5) * gt[5]; ext = (gt[0], gt[0] + gt[1] * W, gt[3] + gt[5] * H, gt[3])
def hillshade(z, az=315, alt=40):
    z = np.where(np.isfinite(z), z, np.nanmean(z)); gy, gx = np.gradient(z, 30.0)
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy)); asp = np.arctan2(-gx, gy); a = np.radians(360 - az + 90); al = np.radians(alt)
    return np.clip(np.sin(al) * np.sin(slope) + np.cos(al) * np.cos(slope) * np.cos(a - asp), 0, 1)
hs = hillshade(dem)
streams = [([(gt[0] + (c + .5) * 30, gt[3] - (r + .5) * 30) for r, c in l["cells"]], l["s"]) for l in d["lines"]]
roads = [np.array(r) for r in d["roads"]]; bx = [np.array(p) for p in d["blds"]]
HALO = [pe.withStroke(linewidth=2.6, foreground="white")]
FIG = (16.54, 11.69); MAP = (0.03, 0.082, 0.675, 0.818)                               # A3 landscape; map frame in figure fractions
def sheet(title, subtitle, zoom, draw, legend_fn, sheet_no, scenario, notes, fname, graticule=1000):
    fig = plt.figure(figsize=FIG, facecolor="white"); ax = fig.add_axes(MAP)
    x0, x1, y0, y1 = zoom; ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
    ax.set_aspect("equal", adjustable="box"); draw(ax)
    # scale: ground metres per paper metre
    pw_m = MAP[2] * FIG[0] * 0.0254; scale = (x1 - x0) / pw_m
    # graticule + ticks on four sides
    ax.set_xticks(np.arange(np.ceil(x0 / graticule) * graticule, x1, graticule)); ax.set_yticks(np.arange(np.ceil(y0 / graticule) * graticule, y1, graticule))
    ax.grid(True, color="#7f7f7f", lw=0.4, ls=(0, (4, 4)), alpha=.55); ax.tick_params(labelsize=7.5, length=3, top=True, right=True, labeltop=True, labelright=True)
    ax.ticklabel_format(style="plain", useOffset=False); plt.setp(ax.get_yticklabels(), rotation=90, va="center"); plt.setp(ax.get_yticklabels(which="both")[:0])
    for s in ax.spines.values(): s.set_linewidth(1.4); s.set_color(FX["neatline"])
    # scale bar (alternating, 3 segments) on a white plate
    L = 500 if (x1 - x0) < 8000 else 1000; sx = x0 + (x1 - x0) * 0.035; sy = y0 + (y1 - y0) * 0.045
    ax.add_patch(Rectangle((sx - (x1 - x0) * 0.012, sy - (y1 - y0) * 0.022), L * 3 + (x1 - x0) * 0.05, (y1 - y0) * 0.085, fc="white", ec="#555", lw=.6, alpha=.93, zorder=20))
    for k in range(3): ax.add_patch(Rectangle((sx + k * L, sy), L, (y1 - y0) * 0.009, fc="#1a1a1a" if k % 2 == 0 else "white", ec="#1a1a1a", lw=.8, zorder=21))
    for k in range(4): ax.text(sx + k * L, sy + (y1 - y0) * 0.016, f"{k * L:,}" if k < 3 else f"{k * L:,} m", fontsize=7.5, ha="center", va="bottom", zorder=22)
    ax.text(sx, sy - (y1 - y0) * 0.012, f"1 : {round(scale, -2):,.0f}  (at A3, 100 %)", fontsize=7.5, va="top", zorder=22)
    # north arrow
    nx, ny = x1 - (x1 - x0) * 0.05, y1 - (y1 - y0) * 0.09; h = (y1 - y0) * 0.075
    ax.add_patch(Polygon([(nx, ny + h), (nx - h * .28, ny), (nx, ny + h * .22), (nx + h * .28, ny)], closed=True, fc="#1a1a1a", ec="#1a1a1a", zorder=21))
    ax.text(nx, ny + h * 1.08, "N", fontsize=12, fontweight="bold", ha="center", va="bottom", zorder=22, path_effects=HALO)
    # title area
    fig.text(0.03, 0.955, title, fontsize=19, fontweight="bold", va="center"); fig.text(0.03, 0.925, subtitle, fontsize=10.5, color="#333", va="center")
    fig.add_artist(plt.Line2D([0.03, 0.97], [0.907, 0.907], color="#1a1a1a", lw=1.2))
    # right-hand panel
    pn = fig.add_axes((0.72, 0.082, 0.25, 0.818)); pn.set_xlim(0, 1); pn.set_ylim(0, 1); pn.axis("off")
    yy = legend_fn(pn, 0.995)
    # key map
    ik = fig.add_axes((0.72, 0.318, 0.25 * 0.5, 0.835 * 0.17)); ik.imshow(hs, extent=ext, cmap="gray", vmin=.2, vmax=1); ik.contour(X, Y, basin.astype(float), [0.5], colors=FX["watershed_outline"], linewidths=.9)
    ik.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="none", ec="#d7191c", lw=1.4)); ik.set_xticks([]); ik.set_yticks([]); ik.set_title("Key map: this sheet (red) in the catchment", fontsize=7, loc="left")
    pn.text(0.0, 0.405, "", fontsize=7)
    # notes + disclaimer
    nb = fig.add_axes((0.72, 0.084, 0.25, 0.17)); nb.axis("off"); nb.set_xlim(0, 1); nb.set_ylim(0, 1)
    nb.text(0, 1, "DATA AND METHOD", fontsize=8, fontweight="bold", va="top")
    nb.text(0, .92, "\n\n".join(textwrap.fill(p, 74) for p in notes.split("\n\n")), fontsize=6.3, va="top", linespacing=1.3)
    fig.add_artist(Rectangle((0.72, 0.262), 0.25, 0.034, transform=fig.transFigure, fc="#fdecea", ec="#8b0000", lw=.8))
    fig.text(0.724, 0.279, textwrap.fill("DRAFT: relative screening, not a hazard map. Uncalibrated, not validated. Not for design, planning, insurance or evacuation. A licensed engineer must review before any use.", 78), fontsize=6.3, fontweight="bold", color="#8b0000", va="center", linespacing=1.25)
    # title block
    tb = fig.add_axes((0.03, 0.004, 0.94, 0.054)); tb.axis("off"); tb.set_xlim(0, 1); tb.set_ylim(0, 1); tb.add_patch(Rectangle((0, 0), 1, 1, fc="none", ec="#1a1a1a", lw=1))
    cells = [("Project", "Wadi Musa – Petra\nflash-flood screening"), ("Sheet", sheet_no), ("Scenario", textwrap.fill(scenario, 24)), ("CRS · heights", "UTM 36N, EPSG:32636\nheights EGM2008"),
             ("Scale", f"1 : {round(scale, -2):,.0f} at A3"), ("Date", "2026-12-01"), ("Prepared", "Cartogen AI (automated)"), ("Reviewed", "not reviewed")]
    for i, (k, v) in enumerate(cells):
        xx = i / len(cells); tb.add_patch(Rectangle((xx, 0), 1 / len(cells), 1, fc="none", ec="#1a1a1a", lw=.6)); tb.text(xx + .004, .72, k.upper(), fontsize=6.0, color="#555", va="center"); tb.text(xx + .004, .36, v, fontsize=6.3, va="center", linespacing=1.15)
    fig.savefig(fname + ".png", dpi=130); fig.savefig(fname + ".pdf"); plt.close(fig)
    return scale
def lg_title(pn, y, text): pn.text(0, y, text, fontsize=9.5, fontweight="bold", va="top"); return y - 0.032
def lg_patch(pn, y, fc, label, ec="#444", hatch=None, share=None):
    pn.add_patch(Rectangle((0, y - 0.018), 0.07, 0.022, fc=fc, ec=ec, lw=.7, hatch=hatch)); pn.text(0.095, y - 0.007, label, fontsize=8.2, va="center")
    if share is not None: pn.text(0.99, y - 0.007, share, fontsize=8.2, va="center", ha="right")
    return y - 0.03
def lg_line(pn, y, colour, label, lw=1.6):
    pn.add_line(plt.Line2D([0, 0.07], [y - 0.007] * 2, color=colour, lw=lw)); pn.text(0.095, y - 0.007, label, fontsize=8.2, va="center"); return y - 0.03
def base_layers(ax, shade_alpha=1.0, grey=True):
    ax.imshow(hs, extent=ext, cmap="gray", vmin=.0, vmax=1.15, alpha=shade_alpha, zorder=1)
    ax.imshow(np.where(basin, np.nan, 1.0), extent=ext, cmap=ListedColormap(["white"]), vmin=0, vmax=1, alpha=.55, zorder=2)
def vector_layers(ax, bld=True):
    ax.add_collection(LineCollection(roads, colors=FX["road_casing"], linewidths=1.05, zorder=6)); ax.add_collection(LineCollection(roads, colors=FX["road"], linewidths=0.5, zorder=7))
    if bld: ax.add_collection(PolyCollection(bx, facecolors=FX["building_fill"], edgecolors=FX["building_outline"], linewidths=.35, zorder=9))
    ax.add_collection(LineCollection([s for s, o in streams if o >= 2], colors=FX["stream"], linewidths=[0.6 + 0.5 * (o - 1) for s, o in streams if o >= 2], zorder=8))
def outline(ax):
    ax.contour(X, Y, basin.astype(float), [0.5], colors=FX["watershed_halo"], linewidths=4.2, zorder=10); ax.contour(X, Y, basin.astype(float), [0.5], colors=FX["watershed_outline"], linewidths=1.8, linestyles="solid", zorder=11)
def labels(ax):
    for (x, y), t in ((d["petra"], "Petra"), (d["wadi_musa"], "Wadi Musa")):
        ax.plot(x, y, "o", mfc="white", mec="#1a1a1a", ms=6, zorder=15); ax.text(x + 90, y + 90, t, fontsize=10, fontweight="bold", color=FX["label"], zorder=16, path_effects=HALO)
ctr = ((d["petra"][0] + d["wadi_musa"][0]) / 2 + 300, (d["petra"][1] + d["wadi_musa"][1]) / 2); hw = 3300; hh = hw * MAP[3] * FIG[1] / (MAP[2] * FIG[0]); ZOOM = (ctr[0] - hw, ctr[0] + hw, ctr[1] - hh, ctr[1] + hh)
shares = json.load(open("/case/out/results.json"))["hazard_share_percent"]; br = e["breaks"]
# ---------- Sheet 1: relative susceptibility, with the disagreement between two elevation models shown
cls = np.where(basin, e["cls_cop"], np.nan).astype(float); dis = (np.abs(e["cls_cop"] - e["cls_srtm"]) >= 2) & basin
cm = ListedColormap(PAL["susceptibility_5"]["colours"])
def draw1(ax):
    base_layers(ax); ax.imshow(cls, extent=ext, cmap=cm, vmin=-.5, vmax=4.5, alpha=.9, interpolation="nearest", zorder=3)
    plt.rcParams["hatch.color"] = FX["uncertainty_hatch"]; plt.rcParams["hatch.linewidth"] = 0.8
    ax.contourf(X, Y, dis.astype(float), levels=[.5, 1.5], colors="none", hatches=["//////"], zorder=4)
    vector_layers(ax); outline(ax); labels(ax)
def leg1(pn, y):
    y = lg_title(pn, y, "RELATIVE SUSCEPTIBILITY"); pn.text(0, y + 0.004, "score 1 (low) to 5 (high) · share of the 78.7 km² catchment", fontsize=7, color="#444", va="top"); y -= 0.028
    rng = [f"< {br[0]:.2f}", f"{br[0]:.2f} – {br[1]:.2f}", f"{br[1]:.2f} – {br[2]:.2f}", f"{br[2]:.2f} – {br[3]:.2f}", f"≥ {br[3]:.2f}"]
    for c, n, r, k in zip(PAL["susceptibility_5"]["colours"], PAL["susceptibility_5"]["names"], rng, ["Very low", "Low", "Moderate", "High", "Very high"], strict=True):
        y = lg_patch(pn, y, c, f"{n}   {r}", share=f"{shares[k]:.1f} %")
    y = lg_patch(pn, y - 0.006, "white", "Class differs by ≥ 2 between the Copernicus\nand SRTM elevation models (uncertain)", hatch="//////"); y -= 0.022
    y = lg_title(pn, y - 0.006, "MAP FEATURES")
    y = lg_line(pn, y, FX["watershed_outline"], "Catchment boundary", 2.2); y = lg_line(pn, y, FX["stream"], "Streams, Strahler order 2 and above (thicker = higher)", 1.8)
    y = lg_line(pn, y, FX["road_casing"], "Roads (OpenStreetMap)", 2.2); y = lg_patch(pn, y, FX["building_fill"], "Buildings (OpenStreetMap, incomplete)", ec=FX["building_outline"])
    return y
notes1 = ("Elevation: Copernicus GLO-30 (ESA), 30 m surface model, EGM2008; SRTM 1″ used as the\nsecond model. Roads, buildings: © OpenStreetMap contributors (ODbL) via HOT/HDX.\nLand cover: ESA WorldCover 2021 (CC BY 4.0).\n\nIndex = HAND 0.40 + slope 0.25 + flow accumulation 0.27 + curve number 0.08,\nscored 1–5; five classes by natural breaks. No rainfall, no structures. Weights adapted\nfrom Al Kuisi et al. 2024 for different factors; they are not calibrated here.\nClass boundaries move with the weights and the elevation model: see the sensitivity\ntests in the audit (agreement kappa −0.22 to 0.67).")
s1 = sheet("Relative flash-flood susceptibility", "Wadi Musa to Petra, Jordan · screening index, not a hazard map · no return period", ZOOM, draw1, leg1, "S-01 of 03", "none (no return period)", notes1, "/case/out/v2_sheet1_susceptibility")
# ---------- Sheet 2: stage scenario where the two elevation models agree
ha, hb = (e["hand_cop"] <= 3) & basin, (e["hand_srtm"] <= 3) & basin; both = ha & hb; one = (ha ^ hb)
cat = np.full(dem.shape, np.nan); cat[one] = 0; cat[both] = 1
cm2 = ListedColormap([PAL["depth_4"]["colours"][0], PAL["depth_4"]["colours"][3]])
def draw2(ax):
    base_layers(ax); ax.imshow(cat, extent=ext, cmap=cm2, vmin=-.5, vmax=1.5, alpha=.9, interpolation="nearest", zorder=3)
    plt.rcParams["hatch.color"] = FX["uncertainty_hatch"]; plt.rcParams["hatch.linewidth"] = 0.5
    ax.contourf(X, Y, one.astype(float), levels=[.5, 1.5], colors="none", hatches=["//////"], zorder=4); vector_layers(ax); outline(ax); labels(ax)
def leg2(pn, y):
    y = lg_title(pn, y, "WATER LEVEL 3 m ABOVE THE CHANNEL"); pn.text(0, y + 0.004, "assumed stage (height above nearest drainage ≤ 3 m)", fontsize=7, color="#444", va="top"); y -= 0.028
    y = lg_patch(pn, y, PAL["depth_4"]["colours"][3], "Inundated in both elevation models\n(more reliable)"); y -= 0.018
    y = lg_patch(pn, y, PAL["depth_4"]["colours"][0], "Inundated in one model only\n(unreliable: models disagree)", hatch="//////"); y -= 0.018
    pn.text(0, y - 0.004, f"Area: {both.sum() * 900 / 1e6:.2f} km² in both models; {one.sum() * 900 / 1e6:.2f} km² in one only.\nDepth is not shown: the two models differ by 6.8 m (RMS)\nin this catchment, more than the depths involved.", fontsize=7.6, va="top", linespacing=1.4); y -= 0.1
    y = lg_title(pn, y - 0.006, "MAP FEATURES"); y = lg_line(pn, y, FX["watershed_outline"], "Catchment boundary", 2.2); y = lg_line(pn, y, FX["stream"], "Streams, Strahler order 2 and above", 1.8)
    y = lg_line(pn, y, FX["road_casing"], "Roads (OpenStreetMap)", 2.2); y = lg_patch(pn, y, FX["building_fill"], "Buildings (OpenStreetMap, incomplete)", ec=FX["building_outline"]); return y
notes2 = ("Method: HAND (height above nearest drainage) from a D8 flow network, channels\nstarting at 1 km² of upstream area; a cell is inundated if its HAND is 3 m or less.\nThe 3 m stage is assumed; no discharge, rainfall, roughness, structures, culverts or\ndebris. Elevation: Copernicus GLO-30 and SRTM 1″ (30 m surface models).\nRoads, buildings: © OpenStreetMap contributors (ODbL) via HOT/HDX.\n\nA stage of 1 m more or less changes the area by about −13 % / +16 %.")
s2 = sheet("Stage scenario: where two elevation models agree", "Wadi Musa to Petra, Jordan · water level 3 m above the channel (assumed) · not a forecast", ZOOM, draw2, leg2, "S-02 of 03", "assumed stage, no return period", notes2, "/case/out/v2_sheet2_stage_agreement")
# ---------- Sheet 3: DEM with streams and boundary, full catchment window (cf. the second reference example)
el = LinearSegmentedColormap.from_list("greys", PAL["elevation_5"]["colours"])
def draw3(ax):
    ax.imshow(dem, extent=ext, cmap=el, vmin=np.nanpercentile(dem, 1), vmax=np.nanpercentile(dem, 99), zorder=1)
    ax.imshow(hs, extent=ext, cmap="gray", vmin=0, vmax=1, alpha=.45, zorder=2)
    ax.add_collection(LineCollection([s for s, o in streams if o >= 3], colors=FX["stream"], linewidths=[0.9 + 0.6 * (o - 3) for s, o in streams if o >= 3], zorder=8)); outline(ax)
    ax.plot(*d["outlet"], marker="v", mfc="white", mec="#1a1a1a", ms=9, zorder=15); ax.text(d["outlet"][0] + 250, d["outlet"][1] - 500, "Outlet 78.7 km²", fontsize=9, fontweight="bold", zorder=16, path_effects=HALO)
    labels(ax)
def leg3(pn, y):
    y = lg_title(pn, y, "ELEVATION (m, EGM2008)")
    lo, hi = np.nanpercentile(dem, 1), np.nanpercentile(dem, 99)
    for k, c in enumerate(PAL["elevation_5"]["colours"]):
        a = lo + (hi - lo) * k / 5; b = lo + (hi - lo) * (k + 1) / 5; y = lg_patch(pn, y, c, f"{a:,.0f} – {b:,.0f}")
    y -= 0.014; y = lg_title(pn, y, "MAP FEATURES"); y = lg_line(pn, y, FX["watershed_outline"], "Catchment boundary (78.7 km²)", 2.2); y = lg_line(pn, y, FX["stream"], "Stream network, Strahler order 3 and above", 2.2); return y
notes3 = ("Elevation: Copernicus GLO-30 (ESA), 30 m surface model (buildings and trees\nincluded), shown with hillshade (azimuth 315°, altitude 40°, vertical ×1).\nStreams: D8 flow directions after priority-flood depression filling, channels from\n1 km² of upstream area. The catchment is the area draining to the marked outlet,\nchosen so that its area is close to the 79.03 km² of Al Kuisi et al. 2024; one cell\n(30 m) further down it would be 101.9 km².")
_r, _c = np.where(basin); _bx0, _bx1 = X[_c.min()], X[_c.max()]; _by0, _by1 = Y[_r.max()], Y[_r.min()]
_asp = (MAP[2] * FIG[0]) / (MAP[3] * FIG[1]); _w = ext[1] - ext[0]; _h = _w / _asp                     # full width of the data; the catchment (12.6 km tall) fits in the height
_cy = min(max((_by0 + _by1) / 2, ext[2] + _h / 2), ext[3] - _h / 2); ZOOM3 = (ext[0], ext[1], _cy - _h / 2, _cy + _h / 2)
s3 = sheet("Catchment, streams and elevation", "Wadi Musa – Petra catchment, Jordan · 78.7 km² · stream order from a 30 m surface model", ZOOM3, draw3, leg3, "S-03 of 03", "not applicable", notes3, "/case/out/v2_sheet3_elevation_streams", graticule=2000)
print("scales", round(s1), round(s2), round(s3))

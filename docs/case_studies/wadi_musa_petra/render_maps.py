# ruff: noqa
"""Draws the four maps of CASE_STUDY.md from out/render.pkl written by analysis.py (matplotlib; paths /case)."""
import pickle, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.patches import Patch, Polygon
from matplotlib.lines import Line2D
d = pickle.load(open("/case/out/render.pkl", "rb"))
dem, gt, basin, cls, hand = d["dem"], d["gt"], d["basin"], d["cls"], d["hand"]; H, W = dem.shape
x0, x1 = gt[0], gt[0] + gt[1] * W; y1, y0 = gt[3], gt[3] + gt[5] * H; ext = (x0, x1, y0, y1)
X = gt[0] + (np.arange(W) + .5) * gt[1]; Y = gt[3] + (np.arange(H) + .5) * gt[5]
def hillshade(z, az=315, alt=45):
    z = np.where(np.isfinite(z), z, np.nanmean(z)); gy, gx = np.gradient(z, 30.0)
    slope = np.pi / 2 - np.arctan(np.hypot(gx, gy)); asp = np.arctan2(-gx, gy); a = np.radians(360 - az + 90); al = np.radians(alt)
    return np.clip(np.sin(al) * np.sin(slope) + np.cos(al) * np.cos(slope) * np.cos(a - asp), 0, 1)
hs = hillshade(dem)
streams = [[(gt[0] + (c + .5) * 30, gt[3] - (r + .5) * 30) for r, c in l["cells"]] for l in d["lines"]]
sw = [0.5 + 0.55 * (l["s"] - 1) for l in d["lines"]]
CRED = "Elevation: Copernicus GLO-30 (ESA). Roads and buildings: OpenStreetMap contributors (ODbL), via HOT/HDX. Land cover: ESA WorldCover 2021. Processing: Cartogen AI, QGIS 4.2."
def furniture(ax, scale_km=2, title=None, note=None, arrow_xy=(0.93, 0.93)):
    ax.set_aspect("equal"); ax.ticklabel_format(style="plain", useOffset=False); ax.tick_params(labelsize=7)
    ax.annotate("", xy=(arrow_xy[0], arrow_xy[1]), xytext=(arrow_xy[0], arrow_xy[1] - 0.09), xycoords="axes fraction", arrowprops=dict(arrowstyle="-|>", lw=2.2, color="k"))
    ax.text(arrow_xy[0], arrow_xy[1] + 0.012, "N", transform=ax.transAxes, ha="center", fontsize=13, fontweight="bold")
    xa, xb = ax.get_xlim(); ya, yb = ax.get_ylim(); sx = xa + (xb - xa) * 0.04; sy = ya + (yb - ya) * 0.04; L = scale_km * 1000
    ax.plot([sx, sx + L], [sy, sy], "k", lw=4, solid_capstyle="butt"); ax.plot([sx, sx + L / 2], [sy, sy], "w", lw=2, solid_capstyle="butt")
    ax.text(sx, sy + (yb - ya) * 0.012, "0", fontsize=7, ha="center"); ax.text(sx + L, sy + (yb - ya) * 0.012, f"{scale_km} km", fontsize=7, ha="center")
    if title: ax.set_title(title, fontsize=11, fontweight="bold", loc="left")
    ax.figure.text(0.01, 0.005, CRED + ((" " + note) if note else ""), fontsize=6, color="#444", wrap=True)
def boundary(ax, color="k", lw=1.8): ax.contour(X, Y, basin.astype(float), [0.5], colors=color, linewidths=lw)
roads = [np.array(r) for r in d["roads"]]
# ---- Map 1: watershed + streams + roads on hillshade (cf. your first example)
fig, ax = plt.subplots(figsize=(10, 9)); ax.imshow(hs, extent=ext, cmap="gray", vmin=0.2, vmax=1.0)
ax.imshow(np.where(basin, 1, np.nan), extent=ext, cmap="Blues", vmin=0, vmax=2.2, alpha=0.45)
ax.add_collection(LineCollection(roads, colors="#2b4c7e", linewidths=0.35, alpha=0.8)); boundary(ax)
ax.add_collection(LineCollection(streams, colors="#e01b1b", linewidths=sw)); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
ax.plot(*d["outlet"], "k^", ms=9); ax.annotate("Outlet (78.7 km²)", d["outlet"], (d["outlet"][0] + 600, d["outlet"][1] + 1300), fontsize=8, bbox=dict(fc="white", ec="none", alpha=.85), arrowprops=dict(arrowstyle="-", lw=.7))
ax.plot(*d["petra"], "o", mfc="yellow", mec="k", ms=7); ax.annotate("Petra", d["petra"], (d["petra"][0] - 2300, d["petra"][1] + 900), fontsize=8, bbox=dict(fc="white", ec="none", alpha=.85), arrowprops=dict(arrowstyle="-", lw=.7))
ax.legend(handles=[Patch(fc="#9ec8e8", ec="k", label="Watershed (78.7 km²)"), Line2D([], [], color="#e01b1b", lw=2, label="Stream lines (≥1 km² drained; thicker = higher Strahler order)"),
                   Line2D([], [], color="#2b4c7e", lw=1, label="Roads (OSM)")], loc="upper left", fontsize=8, title="Legend", title_fontsize=10, framealpha=.95)
furniture(ax, 2, "Wadi Musa – Petra catchment: watershed, stream network and roads")
fig.tight_layout(rect=(0, .02, 1, 1)); fig.savefig("/case/out/map1_watershed_streams.png", dpi=125); plt.close(fig)
# ---- Map 2: DEM ramp + streams + boundary (cf. your second example)
fig, ax = plt.subplots(figsize=(10, 9)); im = ax.imshow(dem, extent=ext, cmap="RdYlBu_r"); ax.imshow(hs, extent=ext, cmap="gray", alpha=0.25)
boundary(ax, "#7a1450", 1.8); ax.add_collection(LineCollection([s for s, l in zip(streams, d["lines"]) if l["s"] >= 3], colors="#0b4f9c", linewidths=2.2)); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
cb = fig.colorbar(im, ax=ax, shrink=.55, pad=.02); cb.set_label("Elevation (m, EGM2008)", fontsize=8); cb.ax.tick_params(labelsize=7)
ax.legend(handles=[Line2D([], [], color="#0b4f9c", lw=2.5, label="Stream networks (Strahler order ≥ 3)"), Patch(fc="none", ec="#7a1450", lw=1.8, label="Watershed boundary")], loc="upper left", fontsize=8, title="Legend", framealpha=.95)
furniture(ax, 2, f"Copernicus DEM ({np.nanmin(dem):.0f}–{np.nanmax(dem):.0f} m) with streams and watershed boundary")
fig.tight_layout(rect=(0, .02, 1, 1)); fig.savefig("/case/out/map2_dem_streams_boundary.png", dpi=125); plt.close(fig)
# ---- Map 3: relative flood susceptibility classes over the Wadi Musa – Petra urban reach (cf. your third example)
cx = (d["petra"][0] + d["wadi_musa"][0]) / 2 + 300; cy = (d["petra"][1] + d["wadi_musa"][1]) / 2; hw, hh = 3300, 2700
bx = [np.array(p) for p in d["blds"]]
cols = ["#eef9f9", "#9fdde3", "#4a86c8", "#f7e04a", "#e8453c"]; names = ["Very low", "Low", "Moderate", "High", "Very high"]
from matplotlib.colors import ListedColormap
def zoom_map(fname, title, layer, cmap, vmin, vmax, legend, note):
    fig, ax = plt.subplots(figsize=(9.5, 8)); ax.imshow(hs, extent=ext, cmap="gray", vmin=.15, vmax=1.0)
    ax.imshow(layer, extent=ext, cmap=cmap, vmin=vmin, vmax=vmax, alpha=0.62, interpolation="nearest")
    ax.add_collection(LineCollection(roads, colors="#333", linewidths=0.5, alpha=.8))
    ax.add_collection(PolyCollection(bx, facecolors="#1a1a1a", edgecolors="#1a1a1a", linewidths=.3, alpha=.85))
    ax.set_xlim(cx - hw, cx + hw); ax.set_ylim(cy - hh, cy + hh)
    ax.legend(handles=legend, loc="lower right", fontsize=8, title="Legend", framealpha=.95); furniture(ax, 1, title, note)
    ax.ticklabel_format(style="plain", useOffset=False); ax.set_xlabel("Easting (m, UTM 36N)", fontsize=7); ax.set_ylabel("Northing (m)", fontsize=7)
    fig.tight_layout(rect=(0, .03, 1, 1)); fig.savefig(fname, dpi=125); plt.close(fig)
hz = np.where(basin, cls, np.nan)
zoom_map("/case/out/map3_susceptibility_classes.png", "Relative flash-flood susceptibility (5 natural-break classes) – Wadi Musa to Petra", hz, ListedColormap(cols), -.5, 4.5,
         [Patch(fc=c, ec="k", label=n) for c, n in zip(cols, names)] + [Patch(fc="#1a1a1a", label="Buildings (OSM)")], "Screening index, not a calibrated hazard map: no rainfall input, weights from a published AHP.")
# ---- Map 4: stage-based inundation scenario from HAND (depth = stage - HAND)
stage = 3.0; depth = np.where(np.isfinite(hand) & (hand <= stage) & basin, stage - hand, np.nan)
dcols = ["#c6e6ff", "#6db3f2", "#2a6fd1", "#0b2f8f"]; dcl = np.digitize(depth, [0.5, 1.5, 2.5]).astype(float); dcl[~np.isfinite(depth)] = np.nan
zoom_map("/case/out/map4_stage_inundation_3m.png", "Scenario: river stage 3 m above the channel (HAND method) – Wadi Musa to Petra", dcl, ListedColormap(dcols), -.5, 3.5,
         [Patch(fc=c, ec="k", label=n) for c, n in zip(dcols, ["< 0.5 m", "0.5 – 1.5 m", "1.5 – 2.5 m", "> 2.5 m"])] + [Patch(fc="#1a1a1a", label="Buildings (OSM)")],
         "Scenario, not a forecast: a stage is assumed; no discharge, no hydraulics.")
print("rendered")

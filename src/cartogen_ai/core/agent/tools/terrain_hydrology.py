"""Terrain and flood arithmetic for the engineering tools (PLAN-023 R4): stream network, HAND, a bathtub flood footprint with depth classes, and cut and fill.

Pure numpy and Python, no QGIS: every function is tested offline on small terrain with known answers (tests/test_terrain_hydrology.py). It reuses the D8 chain of
watershed_delineation.py (priority-flood fill, steepest-descent directions, flow accumulation) instead of copying it.

What these are, and are not (the tools repeat this in every reply):
* A stream network is where D8 flow accumulation passes a threshold on the DEM. It is not a surveyed river map; a small threshold gives many small channels.
* HAND (Height Above Nearest Drainage) is each cell's height above the channel cell it drains to; it is a terrain index, not a flood depth.
* The bathtub footprint is a STATIC water level: every cell below the level and connected to a source is flooded. There is no flow, no time, no rainfall, no
  defences and no hydraulic simulation. It is a scenario ('if the water stood at this level'), not a forecast.
* Depth classes are screening bands of the static depth, not a regulatory hazard classification.
* Cut and fill is the per-cell difference of two surfaces times the cell area; its sign convention and datum are the caller's to state."""
from itertools import pairwise

from . import watershed_delineation as wd

DEPTH_EDGES_M = (0.5, 1.5, 2.5)
DEPTH_CLASS_NAMES = ("Low (under 0.5 m)", "Moderate (0.5 to 1.5 m)", "High (1.5 to 2.5 m)", "Very high (2.5 m and more)")
MAX_CELLS = 400_000          # the pure-Python depression fill takes a few seconds at this size (same ceiling as delineate_watershed)


def _np():
    import numpy as np
    return np


def prepare(dem, dx_m, dy_m):
    """The shared D8 chain for a DEM window: {'nodata', 'filled', 'down', 'acc'} (acc is 2-D). NaN cells are treated as low ground (sea or a gap) so water drains into them. Pure."""
    np = _np()
    dem = np.asarray(dem, dtype=np.float64)
    if dem.ndim != 2 or min(dem.shape) < 3:
        raise ValueError("the DEM is too small (it needs at least 3 x 3 cells).")
    if not (dx_m > 0 and dy_m > 0):
        raise ValueError("the DEM cell size could not be determined.")
    nodata = ~np.isfinite(dem)
    if nodata.all():
        raise ValueError("the DEM has no valid cells.")
    low = float(np.nanmin(dem)) - 10.0
    work = np.where(nodata, low, dem)
    filled = wd.fill_depressions(work)
    down = wd.flow_directions(filled, dx_m, dy_m)
    acc = wd.flow_accumulation(filled, down).reshape(dem.shape)
    return {"nodata": nodata, "filled": filled, "down": down, "acc": acc}


def channel_mask(acc, threshold_cells):
    """Boolean array: cells that collect at least `threshold_cells` cells (the stream network). Pure."""
    np = _np()
    if not float(threshold_cells) >= 1:
        raise ValueError("the threshold must be at least 1 cell.")
    return np.asarray(acc) >= float(threshold_cells)


def nearest_drainage(prep, channel):
    """Flat index of the channel cell each cell drains to along its D8 chain (itself for a channel cell), -1 where the flow leaves the window without meeting one. Pure; the mapping behind HAND,
    reused to carry a solved water level from a channel across the ground that drains to it."""
    np = _np()
    h, w = prep["filled"].shape
    down = prep["down"]
    order = np.argsort(prep["filled"].ravel(), kind="stable").tolist()        # downstream cells are strictly lower after the fill, so they come first
    chan = channel.ravel().tolist()
    d = down.tolist()
    drain = [-1] * (h * w)
    for i in order:
        if chan[i]:
            drain[i] = i
        elif d[i] >= 0:
            drain[i] = drain[d[i]]
    return np.asarray(drain, dtype=np.int64)


def hand(dem, prep, channel):
    """Height Above Nearest Drainage: for each cell, its DEM height minus the DEM height of the channel cell it drains to (never below 0). NaN where the cell has no data or its
    flow leaves the window without meeting a channel. Pure."""
    np = _np()
    h, w = prep["filled"].shape
    drain = nearest_drainage(prep, channel).tolist()
    z = np.asarray(dem, dtype=np.float64).ravel()
    out = np.full(h * w, np.nan)
    for i in range(h * w):
        j = drain[i]
        if j >= 0 and np.isfinite(z[i]) and np.isfinite(z[j]):
            out[i] = max(0.0, z[i] - z[j])
    return out.reshape(h, w)


def stream_lines(prep, channel, dx_m, dy_m):
    """The stream network as polylines: [{'cells': [(row, col), ...], 'strahler': int, 'length_m': float}]. A line starts at a channel head or a confluence and runs downstream
    to the next confluence or the window edge. Strahler order: a head is 1; where two or more tributaries of the highest order meet, the order goes up by one. Pure."""
    np = _np()
    h, w = prep["filled"].shape
    down = prep["down"].tolist()
    chan = channel.ravel().tolist()
    n = h * w
    upstream = [0] * n                          # how many channel cells drain straight into each channel cell
    for i in range(n):
        if chan[i] and down[i] >= 0 and chan[down[i]]:
            upstream[down[i]] += 1
    order = np.argsort(-prep["filled"].ravel(), kind="stable").tolist()       # upstream first
    best, ties, strahler = [0] * n, [0] * n, [0] * n
    for i in order:
        if not chan[i]:
            continue
        strahler[i] = 1 if best[i] == 0 else best[i] + (1 if ties[i] >= 2 else 0)
        t = down[i]
        if t >= 0 and chan[t]:
            if strahler[i] > best[t]:
                best[t], ties[t] = strahler[i], 1
            elif strahler[i] == best[t]:
                ties[t] += 1

    def step_m(a, b):
        (ra, ca), (rb, cb) = divmod(a, w), divmod(b, w)
        return ((dx_m * (ca - cb)) ** 2 + (dy_m * (ra - rb)) ** 2) ** 0.5

    lines = []
    for start in range(n):
        if not chan[start] or upstream[start] == 1:
            continue                                   # not a head or a confluence: the line through it is started upstream
        cells, length, cur = [start], 0.0, start
        while True:
            t = down[cur]
            if t < 0 or not chan[t]:
                break
            length += step_m(cur, t)
            cells.append(t)
            if upstream[t] != 1:
                break                                  # reached a confluence: the line ends there
            cur = t
        if len(cells) >= 2:
            lines.append({"cells": [divmod(i, w) for i in cells], "strahler": strahler[start], "length_m": length})
    return lines


def bathtub(dem, level_m, sources, connectivity=8):
    """The static flood footprint: cells whose height is below `level_m` AND that connect (through such cells) to a source cell. `sources` is a list of (row, col); a source whose
    cell is not below the level floods nothing and is listed in 'dry_sources'. Returns {'depth': 2-D (0 where dry), 'flooded': bool 2-D, 'excluded_cells': below the level but not
    connected, 'excluded_components': how many separate such pools, 'dry_sources': [(row, col)]}. Pure."""
    np = _np()
    if connectivity not in (4, 8):
        raise ValueError("connectivity must be 4 or 8.")
    z = np.asarray(dem, dtype=np.float64)
    h, w = z.shape
    below = np.isfinite(z) & (z < float(level_m))
    steps = ((-1, 0), (1, 0), (0, -1), (0, 1)) + (((-1, -1), (-1, 1), (1, -1), (1, 1)) if connectivity == 8 else ())
    flooded = np.zeros((h, w), dtype=bool)
    dry = []
    stack = []
    for r, c in sources:
        if not (0 <= r < h and 0 <= c < w) or not below[r, c]:
            dry.append((r, c))
        elif not flooded[r, c]:
            flooded[r, c] = True
            stack.append((r, c))
    while stack:
        r, c = stack.pop()
        for dr, dc in steps:
            nr, nc = r + dr, c + dc
            if 0 <= nr < h and 0 <= nc < w and below[nr, nc] and not flooded[nr, nc]:
                flooded[nr, nc] = True
                stack.append((nr, nc))
    left = below & ~flooded
    components, seen = 0, np.zeros((h, w), dtype=bool)
    for r0, c0 in zip(*np.nonzero(left), strict=True):
        if seen[r0, c0]:
            continue
        components += 1
        seen[r0, c0] = True
        todo = [(int(r0), int(c0))]
        while todo:
            r, c = todo.pop()
            for dr, dc in steps:
                nr, nc = r + dr, c + dc
                if 0 <= nr < h and 0 <= nc < w and left[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    todo.append((nr, nc))
    depth = np.where(flooded, float(level_m) - z, 0.0)
    return {"depth": depth, "flooded": flooded, "excluded_cells": int(left.sum()), "excluded_components": components, "dry_sources": dry}


def depth_classes(depth, flooded, edges=DEPTH_EDGES_M):
    """Integer class per cell: 0 not flooded, 1 to len(edges)+1 by static depth (class 1 below the first edge). `edges` must be increasing and positive. Pure."""
    np = _np()
    edges = [float(e) for e in edges]
    if not edges or any(b <= a for a, b in pairwise(edges)) or edges[0] <= 0:
        raise ValueError("the depth class edges must be positive and increasing, for example 0.5, 1.5, 2.5.")
    out = np.searchsorted(np.asarray(edges), np.asarray(depth, dtype=np.float64), side="right") + 1
    return np.where(flooded, out, 0).astype(np.int16)


def cut_fill(before, after, cell_area_m2, mask=None):
    """Per-cell difference after - before and the volumes in the DEM's vertical unit x m2 (metres, so m3): fill = where after is higher, cut = where lower. Cells that are NaN in either
    surface, or outside `mask` (True = inside), are left out and counted. Pure. Returns {'diff', 'fill_m3', 'cut_m3', 'net_m3', 'cells_used', 'cells_left_out', 'fill_area_m2', 'cut_area_m2'}."""
    np = _np()
    b, a = np.asarray(before, dtype=np.float64), np.asarray(after, dtype=np.float64)
    if b.shape != a.shape:
        raise ValueError("the two surfaces must have the same size.")
    ok = np.isfinite(b) & np.isfinite(a)
    if mask is not None:
        ok &= np.asarray(mask, dtype=bool)
    diff = np.where(ok, a - b, np.nan)
    gain, loss = diff > 0, diff < 0
    fill = float(np.nansum(np.where(gain, diff, 0.0))) * cell_area_m2
    cut = float(-np.nansum(np.where(loss, diff, 0.0))) * cell_area_m2
    return {"diff": diff, "fill_m3": fill, "cut_m3": cut, "net_m3": fill - cut, "cells_used": int(ok.sum()), "cells_left_out": int(ok.size - ok.sum()),
            "fill_area_m2": float(gain.sum()) * cell_area_m2, "cut_area_m2": float(loss.sum()) * cell_area_m2}


def subbasin_labels(prep, channel, lines):
    """Label every cell with the stream reach it drains into: a 2-D int array, 0 where the flow leaves the DEM without meeting a channel (and on NoData cells), else the 1-based index
    of the reach in `lines` (the order of stream_lines). A confluence cell belongs to the reach that starts there, so each reach owns itself and the ground draining straight to it
    (a sub-basin of the 'one per reach' kind). Pure."""
    np = _np()
    h, w = prep["filled"].shape
    owner = [0] * (h * w)
    for k, line in enumerate(lines, start=1):
        for r, c in line["cells"]:
            owner[r * w + c] = k
    for k, line in enumerate(lines, start=1):
        r, c = line["cells"][0]
        owner[r * w + c] = k                       # the cell where a reach starts is its own, even when it is also the end of the reaches above it
    order = np.argsort(prep["filled"].ravel(), kind="stable").tolist()       # downstream cells come first
    down = prep["down"].tolist()
    chan = channel.ravel().tolist()
    label = [0] * (h * w)
    for i in order:
        if chan[i]:
            label[i] = owner[i]
        elif down[i] >= 0:
            label[i] = label[down[i]]
    out = np.array(label, dtype=np.int32).reshape(h, w)
    out[prep["nodata"]] = 0
    return out

"""Watershed delineation from a DEM array: the GIS phase the hydrology tools said they did not have (showcase S1).

Why: engineering_tools.py computes Tc and the Rational Method discharge from numbers the caller supplies, but nothing measured the numbers.
The owner's live request ("determine watershed area, stream length, H, slope, return period 20 year, intensity, Tc and peak flow at this location")
was refused for lack of a basin (2026-10-04, by design: it must never be invented). This module measures them.

Method, the textbook D8 chain (O'Callaghan & Mark 1984; Barnes et al. 2014 for the depression filling):
  1. Priority-flood depression filling with a small epsilon so every cell has a strictly lower neighbour on a path to the edge.
  2. D8 flow direction: each cell drains to its steepest-descent neighbour (diagonals use the longer distance).
  3. Flow accumulation: cells counted from upstream, processed in descending filled elevation.
  4. The requested outlet is snapped to the highest-accumulation cell inside a snap distance (a coordinate read from a map is rarely on the
     DEM's derived channel); how far it moved is reported.
  5. The basin is everything that drains to the snapped outlet; its area is cell count x cell area.
  6. The longest hydraulic flow path is the upstream cell with the greatest flow distance to the outlet, followed downstream; H is the ORIGINAL
     (unfilled) DEM elevation there minus the outlet's, so filling does not change the reported drop.

Pure numpy and Python: no QGIS, so it is unit tested offline on synthetic terrain with known answers. Not a replacement for a hydrology package:
it is D8 on a ~30 m surface model, and the reply states the resolution, the snap distance and whether the basin touches the DEM edge (a
truncated basin). Cell sizes are taken as constant over the window (fine for a basin of a few tens of kilometres).
"""
import heapq
import math

_NEIGHBOURS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
EPSILON = 1e-3          # metres added per step while filling: enough to order cells, far below DEM vertical accuracy
DEFAULT_MIN_ACCUMULATION = 25   # cells: a snap target must drain at least this many cells to count as a channel


def _np():
    import numpy as np
    return np


def fill_depressions(dem, eps=EPSILON):
    """Priority-flood fill (Barnes et al. 2014) of a 2-D float array with no NaN: returns a copy in which every cell drains to the border."""
    np = _np()
    h, w = dem.shape
    z = dem.astype(np.float64).ravel().tolist()
    closed = bytearray(h * w)
    heap = []
    for r in range(h):
        for c in range(w):
            if r in (0, h - 1) or c in (0, w - 1):
                i = r * w + c
                closed[i] = 1
                heap.append((z[i], i))
    heapq.heapify(heap)
    while heap:
        level, i = heapq.heappop(heap)
        r, c = divmod(i, w)
        for dr, dc in _NEIGHBOURS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < h and 0 <= nc < w:
                j = nr * w + nc
                if not closed[j]:
                    closed[j] = 1
                    if z[j] <= level:
                        z[j] = level + eps
                    heapq.heappush(heap, (z[j], j))
    return np.array(z, dtype=np.float64).reshape(h, w)


def flow_directions(filled, dx, dy):
    """Flat index of the cell each cell drains to (-1 for a cell with no lower neighbour: border outlets). Steepest descent over 8 neighbours."""
    np = _np()
    h, w = filled.shape
    best = np.zeros((h, w))
    target = np.full((h, w), -1, dtype=np.int64)
    padded = np.pad(filled, 1, mode="constant", constant_values=np.inf)      # +inf: nothing drains off the grid except by being an outlet
    rows, cols = np.indices((h, w))
    for dr, dc in _NEIGHBOURS:
        step = math.hypot(dc * dx, dr * dy)
        neighbour = padded[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]
        slope = (filled - neighbour) / step
        better = slope > best
        best = np.where(better, slope, best)
        index = (rows + dr) * w + (cols + dc)
        target = np.where(better, index, target)
    return target.ravel()


def flow_accumulation(filled, down):
    """Number of cells draining through each cell (itself included), as a flat int array."""
    np = _np()
    order = np.argsort(-filled.ravel(), kind="stable").tolist()
    acc = [1] * down.size
    d = down.tolist()
    for i in order:
        t = d[i]
        if t >= 0:
            acc[t] += acc[i]
    return np.array(acc, dtype=np.int64)


def snap_to_channel(acc, row, col, radius_cells, min_accumulation=DEFAULT_MIN_ACCUMULATION, mode="highest", anchor_cells=None):
    """(row, col, moved_cells, on_channel): where the outlet goes within `radius_cells` of (row, col).

    mode "highest": the highest-accumulation cell, ties broken toward the original point (the first window, where the caller's coordinate may be off the channel).
    mode "nearest_main": the cell NEAREST to (row, col) among those holding at least half the largest accumulation in the circle. Used for the later, coarser windows of a growing
    delineation, which already know the outlet: 'highest' would step one cell further downstream every window, and a plain re-snap can land on a tiny side channel.
    `anchor_cells` (nearest_main only): the accumulation, in cells, the carried stream is expected to hold (half the previous window's area). When some cell in the circle holds it, the bar is the LOWER of
    that and half the circle's largest accumulation, so a small gauged stream beside a larger river is kept instead of the river (England north 26013, 2026-12-07: the outlet was right at 12 km, 50 against 53
    published, and jumped to a 164 km2 neighbour at 18 km). Pure."""
    np = _np()
    h, w = acc.shape
    r0, r1 = max(0, row - radius_cells), min(h, row + radius_cells + 1)
    c0, c1 = max(0, col - radius_cells), min(w, col + radius_cells + 1)
    window = acc[r0:r1, c0:c1]
    rr, cc = np.indices(window.shape)
    dist = np.hypot(rr + r0 - row, cc + c0 - col)
    inside = dist <= radius_cells
    if mode == "nearest_main":
        values = np.where(inside, window, -1).astype(np.float64)
        bar = 0.5 * values.max()
        if anchor_cells is not None and anchor_cells <= values.max():
            bar = min(bar, anchor_cells)
        main = inside & (values >= bar)
        k = int(np.argmin(np.where(main, dist, np.inf)))
    else:
        score = np.where(inside, window, -1).astype(np.float64) - dist * 1e-6
        k = int(np.argmax(score))
    r, c = int(rr.ravel()[k] + r0), int(cc.ravel()[k] + c0)
    return r, c, float(math.hypot(r - row, c - col)), bool(acc[r, c] >= min_accumulation)


def snap_to_line(acc, line_mask, row, col, radius_cells, min_accumulation=DEFAULT_MIN_ACCUMULATION, anchor_cells=None):
    """(row, col, moved_cells, True) of the cell of a SUPPLIED stream line nearest to (row, col) within `radius_cells`, or None when no line cell qualifies. Pure.

    A qualifying cell drains at least `min_accumulation` cells and, when `anchor_cells` is given (a later window that already knows the stream's size), at least that many; if none holds the anchor the
    ones that hold `min_accumulation` are used. Why (R-16, 2026-12-07): with a real network burned in, the gauged river IS the nearest mapped line, but the default snap still takes the highest
    accumulation in the circle, which is a bigger neighbouring river when there is one (England north, Manitoba, Ontario)."""
    np = _np()
    h, w = acc.shape
    r0, r1 = max(0, row - radius_cells), min(h, row + radius_cells + 1)
    c0, c1 = max(0, col - radius_cells), min(w, col + radius_cells + 1)
    window = acc[r0:r1, c0:c1]
    lines = np.asarray(line_mask, dtype=bool)[r0:r1, c0:c1]
    rr, cc = np.indices(window.shape)
    dist = np.hypot(rr + r0 - row, cc + c0 - col)
    ok = lines & (dist <= radius_cells) & (window >= min_accumulation)
    if not ok.any():
        return None
    # VARIANT 2 (2026-12-07, declared before its run): of the supplied-line cells in the circle, only the MAIN ones count: those holding at least half the largest line-cell accumulation there. The first
    # version took the nearest line cell of any size and picked small drains and tributaries beside the river (7 closed-and-wrong basins against 2).
    ok = ok & (window >= 0.5 * float(window[ok].max()))
    if anchor_cells is not None and (ok & (window >= anchor_cells)).any():
        ok = ok & (window >= anchor_cells)
    k = int(np.argmin(np.where(ok, dist, np.inf)))
    r, c = int(rr.ravel()[k] + r0), int(cc.ravel()[k] + c0)
    return r, c, float(math.hypot(r - row, c - col)), True


def upstream_cells(down, outlet_index):
    """Flat indices of every cell that drains to `outlet_index` (itself included), in breadth-first order from the outlet."""
    np = _np()
    n = down.size
    has_target = down >= 0
    sources = np.nonzero(has_target)[0]
    order = np.argsort(down[has_target], kind="stable")
    sorted_sources = sources[order].tolist()
    sorted_targets = down[has_target][order]
    starts = np.searchsorted(sorted_targets, np.arange(n), side="left").tolist()
    ends = np.searchsorted(sorted_targets, np.arange(n), side="right").tolist()
    queue, seen = [outlet_index], {outlet_index}
    head = 0
    while head < len(queue):
        i = queue[head]
        head += 1
        for k in range(starts[i], ends[i]):
            j = sorted_sources[k]
            if j not in seen:
                seen.add(j)
                queue.append(j)
    return queue


CREDIBLE_ANCHOR_CELLS = 200      # a carried outlet that drained fewer cells than this at the new resolution is not trusted as 'the stream'; the older, larger-stream rule applies
REFERENCE_TOLERANCE = 0.10      # a basin within 10 percent of a known (published) area counts as the same basin: the pass band of the portability studies
REFERENCE_SEARCH_M = 1500.0


def pick_by_reference(acc, row, col, cell_km2, reference_km2, current_rc, min_accumulation=DEFAULT_MIN_ACCUMULATION, radius_m=REFERENCE_SEARCH_M, cell_m=30.0):
    """(row, col, picked): the channel cell within `radius_m` of (row, col) whose drainage area is closest to `reference_km2`, ties toward the point, but only when it is within
    REFERENCE_TOLERANCE of the reference and better than the current outlet; otherwise the current outlet, picked False. Pure.

    Why (2026-12-06, four closed-and-wrong basins outside the US: Ontario +74, Quebec -94, Nova Scotia -47, English midlands +452 percent, all reported 'confirmed whole'): the tool cannot tell
    which of several streams near a gauge is the gauged one. A person with a gauge knows its published drainage area; that is the one independent fact that says which cell is meant."""
    np = _np()
    h, w = acc.shape
    radius = max(1, round(radius_m / max(cell_m, 1e-9)))
    r0, r1, c0, c1 = max(0, row - radius), min(h, row + radius + 1), max(0, col - radius), min(w, col + radius + 1)
    window = acc[r0:r1, c0:c1].astype(np.float64)
    rr, cc = np.indices(window.shape)
    dist = np.hypot(rr + r0 - row, cc + c0 - col)
    err = np.abs(window * cell_km2 - reference_km2) / reference_km2
    ok = (dist <= radius) & (window >= min_accumulation) & (err <= REFERENCE_TOLERANCE)
    if not ok.any():
        return current_rc[0], current_rc[1], False
    cur_err = abs(float(acc[current_rc]) * cell_km2 - reference_km2) / reference_km2
    score = np.where(ok, err + dist * 1e-4, np.inf)
    k = int(np.argmin(score))
    if err.ravel()[k] >= cur_err:
        return current_rc[0], current_rc[1], False
    return int(rr.ravel()[k] + r0), int(cc.ravel()[k] + c0), True


def delineate(dem, dx_m, dy_m, row, col, snap_radius_m=300.0, min_accumulation=DEFAULT_MIN_ACCUMULATION, snap_mode="highest", keep_area_km2=None, reference_area_km2=None, line_mask=None):
    """Delineate the basin draining to the point (row, col) of `dem` (2-D array of metres, NaN = no data; cell sizes dx_m, dy_m in metres).

    Returns a dict (see the keys below) or {"error": ...}. Pure."""
    np = _np()
    dem = np.asarray(dem, dtype=np.float64)
    if dem.ndim != 2 or min(dem.shape) < 5:
        return {"error": "The DEM window is too small to delineate a basin."}
    h, w = dem.shape
    if not (0 <= row < h and 0 <= col < w):
        return {"error": "The outlet lies outside the DEM window."}
    if not (dx_m > 0 and dy_m > 0):
        return {"error": "The DEM cell size could not be determined."}
    nodata = ~np.isfinite(dem)
    if nodata.mean() > 0.2:
        return {"error": f"{nodata.mean() * 100:.0f}% of the DEM window has no data (sea or a gap); choose an inland outlet or another DEM."}
    low = float(np.nanmin(dem)) - 10.0
    work = np.where(nodata, low, dem)
    filled = fill_depressions(work)
    down = flow_directions(filled, dx_m, dy_m)
    acc2d = flow_accumulation(filled, down).reshape(h, w)
    radius = max(0, round(snap_radius_m / min(dx_m, dy_m)))
    anchor_cells = None
    if keep_area_km2 and snap_mode == "nearest_main" and keep_area_km2 * 1e6 / (dx_m * dy_m) >= CREDIBLE_ANCHOR_CELLS:
        anchor_cells = 0.5 * keep_area_km2 * 1e6 / (dx_m * dy_m)          # only when the carried stream was a real channel (not the tiny side cell of the Montana holdout)
    def snap(rad):
        found = snap_to_line(acc2d, line_mask, row, col, rad, min_accumulation, anchor_cells) if line_mask is not None else None
        return found or snap_to_channel(acc2d, row, col, rad, min_accumulation, mode=snap_mode, anchor_cells=anchor_cells)

    orow, ocol, moved_cells, on_channel = snap(radius)
    if keep_area_km2:
        # Carrying an outlet into a coarser window: the averaged channel can lie several cells from where it was. Look further out (up to 4x the distance) until the cell drains at least
        # half the area the previous window gave, so the outlet stays on the same stream instead of a side cell.
        floor = 0.5 * keep_area_km2 * 1e6 / (dx_m * dy_m)
        for widen in (2, 3, 4):
            if acc2d[orow, ocol] >= floor:
                break
            orow, ocol, moved_cells, on_channel = snap(radius * widen)
    reference_picked = False
    if reference_area_km2:
        cell_km2 = dx_m * dy_m / 1e6
        if abs(float(acc2d[orow, ocol]) * cell_km2 - reference_area_km2) / reference_area_km2 > REFERENCE_TOLERANCE:
            prow, pcol, reference_picked = pick_by_reference(acc2d, row, col, cell_km2, reference_area_km2, (orow, ocol), min_accumulation, cell_m=min(dx_m, dy_m))
            if reference_picked:
                orow, ocol = prow, pcol
                moved_cells, on_channel = math.hypot(orow - row, ocol - col), True
    outlet = orow * w + ocol
    cells = upstream_cells(down, outlet)
    mask = np.zeros(h * w, dtype=bool)
    mask[cells] = True
    # flow distance to the outlet, along the D8 path, for every basin cell (BFS order: a cell's downstream neighbour is done first)
    dist = {outlet: 0.0}
    d = down.tolist()
    for i in cells[1:]:
        t = d[i]
        ri, ci = divmod(i, w)
        rt, ct = divmod(t, w)
        dist[i] = dist[t] + math.hypot((ci - ct) * dx_m, (ri - rt) * dy_m)
    far = max(cells, key=lambda i: dist[i])
    path, i = [], far
    while True:
        path.append(divmod(i, w))
        if i == outlet:
            break
        i = d[i]
    z_far, z_out = float(dem.ravel()[far]), float(dem.ravel()[outlet])
    mask2d = mask.reshape(h, w)
    touches_edge = bool(mask2d[0, :].any() or mask2d[-1, :].any() or mask2d[:, 0].any() or mask2d[:, -1].any())
    length = dist[far]
    drop = z_far - z_out
    return {
        "success": True,
        "mask": mask2d,
        "cells": len(cells),
        "area_km2": len(cells) * dx_m * dy_m / 1e6,
        "outlet_rc": (orow, ocol),
        "requested_rc": (row, col),
        "snap_moved_m": moved_cells * min(dx_m, dy_m),
        "snapped_to_channel": on_channel,
        "reference_picked": reference_picked,
        "outlet_accumulation_cells": int(acc2d[orow, ocol]),
        "longest_flow_path_m": length,
        "path_rc": path,                         # upstream end first, outlet last
        "upstream_rc": divmod(far, w),
        "upstream_elevation_m": z_far,
        "outlet_elevation_m": z_out,
        "H_m": drop,
        "main_channel_slope_m_per_m": (drop / length) if length > 0 and drop > 0 else None,
        "max_basin_elevation_m": float(np.nanmax(np.where(mask2d, dem, -np.inf))),
        "mean_basin_elevation_m": float(np.nanmean(np.where(mask2d, dem, np.nan))),
        "touches_dem_edge": touches_edge,
        "outlet_check": outlet_position_check(down, acc2d.ravel(), outlet, w, dx_m, dy_m),
    }


OUTLET_JUMP_FRACTION = 0.10     # a basin that grows by more than this where the outlet sits, or within OUTLET_LOOKAHEAD_CELLS below it, is flagged
OUTLET_LOOKAHEAD_CELLS = 3
MIN_BRANCH_CELLS = 10           # a branch is at least this many cells ...
MIN_BRANCH_SHARE = 0.05         # ... and at least this share of the outlet's area


def outlet_position_check(down, acc_flat, outlet, w, dx_m, dy_m):
    """Where the chosen outlet sits relative to a confluence. Pure; a dict whose entries are None when there is nothing to report.

    Why (audit of the Wadi Musa case study, 2026-12-01): on a real 79 km2 catchment the plugin's snapped outlet had 101.9 km2 while the main stem 30 to 60 m above it had 78.7 km2 (+30 %),
    because a tributary joined there, and nothing in the reply said so. A basin area that jumps by a third over one or two 30 m cells is an outlet-position question the user must answer, not a
    number to quote.
      confluence_at_outlet: the outlet cell itself has several real branches and the largest carries less than (1 - OUTLET_JUMP_FRACTION) of its area.
      confluence_upstream: the same, found 1 to OUTLET_LOOKAHEAD_CELLS cells up the main stem (the basin just above that junction is smaller by the other branches' area).
      confluence_downstream: within OUTLET_LOOKAHEAD_CELLS cells below the outlet the accumulated area grows by more than OUTLET_JUMP_FRACTION."""
    cell_km2 = dx_m * dy_m / 1e6
    here = float(acc_flat[outlet])
    out = {"confluence_at_outlet": None, "confluence_upstream": None, "confluence_downstream": None}
    cur, step = outlet, 0
    while step <= OUTLET_LOOKAHEAD_CELLS:
        area = float(acc_flat[cur])
        # a branch counts only if it carries a real share of the basin: single hillside cells also drain into a channel cell and are not tributaries
        floor = max(MIN_BRANCH_CELLS, MIN_BRANCH_SHARE * area)
        inflow = [i for i in _inflowing(down, cur) if float(acc_flat[i]) >= floor]
        if not inflow:
            break
        main = max(inflow, key=lambda i: float(acc_flat[i]))
        if len(inflow) > 1 and float(acc_flat[main]) < area * (1 - OUTLET_JUMP_FRACTION):
            found = {"branches": len(inflow), "outlet_area_km2": round(here * cell_km2, 2), "area_at_junction_km2": round(area * cell_km2, 2),
                     "largest_branch_km2": round(float(acc_flat[main]) * cell_km2, 2), "other_branches_km2": round((area - float(acc_flat[main]) - 1) * cell_km2, 2)}
            if step == 0:
                out["confluence_at_outlet"] = found
            else:
                out["confluence_upstream"] = dict(found, cells_above_outlet=step, distance_m=round(step * min(dx_m, dy_m), 1))
            break
        cur, step = main, step + 1
    cur, step = outlet, 0
    while step < OUTLET_LOOKAHEAD_CELLS:
        nxt = int(down[cur])
        if nxt < 0 or nxt == cur:
            break
        step += 1
        if float(acc_flat[nxt]) > here * (1 + OUTLET_JUMP_FRACTION):
            out["confluence_downstream"] = {"cells_below_outlet": step, "distance_m": round(step * min(dx_m, dy_m), 1), "outlet_area_km2": round(here * cell_km2, 2),
                                            "area_there_km2": round(float(acc_flat[nxt]) * cell_km2, 2)}
            break
        cur = nxt
    return out


def _inflowing(down, cell):
    """Flat indexes of the cells whose D8 direction points at `cell`."""
    np = _np()
    return np.flatnonzero(down == cell).tolist()


def mask_to_row_runs(mask):
    """[(row, first_col, last_col)] of the consecutive True cells in each row: a few hundred rectangles describe a basin, which is much
    faster to union into one polygon than one square per cell."""
    np = _np()
    runs = []
    for r in range(mask.shape[0]):
        cols = np.nonzero(mask[r])[0]
        if cols.size == 0:
            continue
        breaks = np.nonzero(np.diff(cols) > 1)[0]
        first = 0
        for b in [*breaks.tolist(), cols.size - 1]:
            runs.append((r, int(cols[first]), int(cols[b])))
            first = b + 1
    return runs


def cell_size_metres(geotransform, latitude, geographic):
    """(dx_m, dy_m) of one cell. A geographic grid (degrees) is converted at `latitude`; a projected one is taken to be in metres."""
    px, py = abs(geotransform[1]), abs(geotransform[5])
    if geographic:
        return px * 111320.0 * math.cos(math.radians(latitude)), py * 110574.0
    return px, py

# --- a window that grows until the basin closes -------------------------------------------------------------------------------------------------------------------
GROWTH_RADII_KM = (8.0, 12.0, 18.0, 27.0, 40.0)    # successive half-widths tried; the caller's first radius replaces the first entry
MAX_ANALYSIS_CELL_M = 120.0                        # cells are coarsened (never beyond this) only to stay inside the cell budget; below ~100 m a D8 basin of tens of km2 is still resolved
CLOSURE_TOLERANCE = 0.02                           # the basin is closed when it does not touch the window edge AND the next larger window changes its area by at most this share


def block_mean(array, factor):
    """The NaN-aware mean of `factor` x `factor` blocks of a 2-D array (a remainder row or column is dropped), so a big window fits the cell budget. Pure."""
    np = _np()
    a = np.asarray(array, dtype=np.float64)
    if factor <= 1:
        return a
    h, w = (a.shape[0] // factor) * factor, (a.shape[1] // factor) * factor
    blocks = a[:h, :w].reshape(h // factor, factor, w // factor, factor)
    valid = np.isfinite(blocks)
    count = valid.sum(axis=(1, 3))
    total = np.where(valid, blocks, 0.0).sum(axis=(1, 3))
    return np.where(count > 0, total / np.maximum(count, 1), np.nan)


def block_any(mask, factor):
    """True where any cell of a `factor` x `factor` block of a boolean array is True (a remainder row or column is dropped); the line cells of a stream network on a coarser grid. Pure."""
    np = _np()
    a = np.asarray(mask, dtype=bool)
    if factor <= 1:
        return a
    h, w = (a.shape[0] // factor) * factor, (a.shape[1] // factor) * factor
    return a[:h, :w].reshape(h // factor, factor, w // factor, factor).any(axis=(1, 3))


def burn_streams(array, line_cells, depth_m):
    """The DEM with `depth_m` metres taken off wherever `line_cells` is True (no-data stays no-data), so that water follows a supplied stream network. Pure.

    Why (2026-12-05, Pennsylvania gauge 01480617: the same gauge gave 106 km2 at the DEM's own cells and 118 to 170 km2 on coarser ones, USGS 143): in an urban, pond-rich valley a surface
    model cannot see the culverts and channels that decide where water goes, and the answer depends on cell size and alignment. A supplied network (national hydrography, OpenStreetMap
    waterways, a digitised line) is the missing information. This is the plain 'burn-in': a fixed cut, not a hydrologic correction, so the depth is reported with the result."""
    np = _np()
    a = np.asarray(array, dtype=np.float64)
    lines = np.asarray(line_cells, dtype=bool)
    if lines.shape != a.shape:
        raise ValueError("the stream raster and the DEM window must have the same shape")
    return np.where(lines & np.isfinite(a), a - float(depth_m), a)


def growth_radii(first_km, max_km):
    """The half-widths to try, from the caller's first radius up to max_km. Pure."""
    radii = [float(first_km)]
    radii += [r for r in GROWTH_RADII_KM if r > radii[0] * 1.1 and r <= max_km]
    return radii


def delineate_growing(read, extent, row, col, dx_m, dy_m, radii_km, max_cells, snap_radius_m=300.0, read_streams=None, burn_depth_m=0.0, reference_area_km2=None):
    """Delineate with a window that grows until the basin is closed, instead of one fixed window.

    Why (2026-12-04 portability study on six USGS gauges, areas published by USGS): with a fixed 8 km window, four of six sites were refused by the cell limit and the other two came out
    43 and 57 percent too small; the basin-touches-the-edge flag alone missed the Texas case (cells near the edge drain out of the window instead of touching it). A basin is therefore called
    closed only when it does not touch the window edge AND the next larger window gives the same area (within CLOSURE_TOLERANCE).

    `read(x0, y0, x1, y1)` returns the DEM window (NaN = no data) from the raster of size `extent` = (width, height); (row, col) is the outlet cell; dx_m, dy_m the cell size. A window above
    `max_cells` is coarsened by block means, never beyond MAX_ANALYSIS_CELL_M. Returns the last delineation (see `delineate`) plus window metadata and a `growth` record, or {"error": ...}. Pure given `read`."""
    width, height = extent
    attempts, last, previous_area = [], None, None
    anchor = None          # the snapped outlet of the previous window in raster cells (row, col): later windows look for the channel THERE, not at the original coordinate again
    closed, limit = False, "the largest window tried still changed the area, or the basin still touches the window edge"
    for radius_km in radii_km:
        half_x, half_y = max(5, round(radius_km * 1000.0 / dx_m)), max(5, round(radius_km * 1000.0 / dy_m))
        x0, y0, x1, y1 = max(0, col - half_x), max(0, row - half_y), min(width, col + half_x + 1), min(height, row + half_y + 1)
        cells = (x1 - x0) * (y1 - y0)
        factor = 1 if cells <= max_cells else math.ceil(math.sqrt(cells / max_cells))
        if min(dx_m, dy_m) * factor > MAX_ANALYSIS_CELL_M:
            attempts.append({"radius_km": radius_km, "stopped": f"the cell budget would need {min(dx_m, dy_m) * factor:.0f} m cells, coarser than the {MAX_ANALYSIS_CELL_M:.0f} m allowed"})
            if last is not None:
                limit = f"a larger window would need cells coarser than {MAX_ANALYSIS_CELL_M:.0f} m"
                break
            return {"error": f"A {radius_km:g} km window needs {min(dx_m, dy_m) * factor:.0f} m cells to fit the {max_cells:,}-cell limit, coarser than the {MAX_ANALYSIS_CELL_M:.0f} m allowed; use a smaller radius_km."}
        array = block_mean(read(x0, y0, x1, y1), factor)
        burned, lines = 0, None
        if read_streams is not None and burn_depth_m:
            lines = block_any(read_streams(x0, y0, x1, y1), factor)[:array.shape[0], :array.shape[1]]      # burned AFTER averaging: averaging first would dilute the cut over the block
            array = burn_streams(array, lines, burn_depth_m)
            burned = int(lines.sum())
        # The first window snaps the caller's coordinate with the caller's distance. Every later window snaps the PREVIOUS snapped outlet, with the same distance, to the NEAREST cell that
        # holds at least half the circle's largest accumulation. Why: re-snapping the original coordinate to the HIGHEST cell stepped downstream each window, and a radius of only a cell and
        # a half missed the channel altogether (Montana holdout, 2026-12-04: the averaged channel lay 5 coarse cells, 215 m, from the carried outlet, so the 12 km window put the outlet on a
        # 0.05 km2 side cell and the area went 41, 0.05, 0.04, 0.7, 77 km2 against a published 68.6).
        req_row, req_col = (row, col) if anchor is None else anchor
        snap_here = snap_radius_m if anchor is None else max(snap_radius_m, 1.5 * max(dx_m, dy_m) * factor)
        result = delineate(array, dx_m * factor, dy_m * factor, min(max((req_row - y0) // factor, 0), array.shape[0] - 1), min(max((req_col - x0) // factor, 0), array.shape[1] - 1),
                           snap_radius_m=snap_here, snap_mode="highest" if anchor is None else "nearest_main",
                           keep_area_km2=previous_area, reference_area_km2=reference_area_km2, line_mask=lines)
        if "error" in result:
            if last is not None:
                attempts.append({"radius_km": radius_km, "stopped": result["error"]})
                limit = "a larger window could not be analysed: " + result["error"]
                break
            return result
        orow, ocol = result["outlet_rc"]
        anchor = (y0 + orow * factor + factor // 2, x0 + ocol * factor + factor // 2)
        result["snap_moved_m"] = math.hypot((anchor[0] - row) * dy_m, (anchor[1] - col) * dx_m)      # measured from the caller's coordinate, not from the previous window's outlet
        full_window = (x0, y0, x1, y1) == (0, 0, width, height)
        change = None if previous_area is None else abs(result["area_km2"] - previous_area) / max(result["area_km2"], 1e-9)
        attempts.append({"radius_km": radius_km, "cells": int(array.size), "resample_factor": factor, "area_km2": round(result["area_km2"], 3), "touches_edge": result["touches_dem_edge"],
                         "change_from_previous": None if change is None else round(change, 4)})
        result["burned_cells"] = burned
        result.update({"window_origin": (x0, y0), "resample_factor": factor, "analysis_cell_m": (dx_m * factor, dy_m * factor), "window_km": radius_km})
        last, previous_area = result, result["area_km2"]
        converged = change is not None and change <= CLOSURE_TOLERANCE
        if not result["touches_dem_edge"] and converged:
            closed, limit = True, None
            break
        if full_window:                                     # the raster is used up: it cannot grow further
            closed = (not result["touches_dem_edge"]) and (change is None or converged)      # a full-raster window whose area still changed from the last one is NOT confirmed (Montana holdout: 0.7 to 77 km2)
            limit = (None if closed else "the DEM layer is not larger than this window and the area still changed from the previous window: fetch a larger DEM to check the basin is whole"
                     if not result["touches_dem_edge"] else "the DEM layer is not larger than this window and the basin touches its edge: fetch a larger DEM to check the basin is whole")
            break
    last["growth"] = {"closed": bool(closed), "limit": limit, "attempts": attempts}
    return last


"""Cross-sections from a DEM, a water surface along a channel path, and the water level carried over the ground that drains to it (PLAN-075 item C2 and C3). Pure numpy; no QGIS; no site,
country or coordinate system is assumed: a caller passes a DEM array with its cell size in metres and a channel path as grid cells.

The chain: `build_sections` cuts a section perpendicular to the channel every `spacing_m` metres (nearest-cell sampling, so no more detail than the DEM has); `solve_reach` runs the
one-dimensional steady core (open_channel_hydraulics.py) with the regime handling below; `corridor_depth` gives every cell that drains to the channel the water level of the channel cell it
drains to, minus its ground height, so the depth comes from the solved profile and not from one assumed stage.

Regime handling (a screening choice, stated in every reply): the normal-depth Froude number of every section decides. All below 1: a subcritical profile from the downstream end. All 1 or
above: a supercritical profile from the upstream end. A mix: both passes are run, the higher water level at each section is kept (conservative for extent) and the reach is flagged,
because hydraulic jumps are not modelled and the true profile may differ between the two.

Limits repeated by every caller: one dimension and steady (a constant peak discharge, no hydrograph, no storage); only the channel path given (tributaries are not modelled, so cells that drain
to them stay dry); the sections are no better than the DEM (a 30 m surface model cannot show a channel a few metres wide, so the channel conveyance is a guess and the roughness
a textbook value); no structures; no debris. A screening model until an engineer has validated it."""
import math

from . import open_channel_hydraulics as oc

MIN_SLOPE = 1e-4          # m/m: below this the normal-depth boundary is meaningless
MAX_SECTIONS = 400
MAX_NAN_SHARE = 0.15      # a section with more no-data than this is off the DEM


def _np():
    import numpy as np
    return np


def _sample(dem, r, c):
    h, w = dem.shape
    ri, ci = round(r), round(c)
    if 0 <= ri < h and 0 <= ci < w:
        return float(dem[ri, ci])
    return float("nan")


def build_sections(dem, dx_m, dy_m, path_rc, spacing_m, half_width_m, n_channel, n_overbank, channel_half_m=None, n_grid=None):
    """Sections perpendicular to the path. `path_rc` is a list of (row, col) cells ordered from upstream to downstream. Returns a dict: sections [(stations, elevations, n per segment)] ordered
    upstream to downstream, centres [(row, col)], lines [((row, col), (row, col)) section end points], distance [m along the path], lengths [m between sections], thalweg [m], half_width_m (as used). Raises ValueError with a plain sentence when the path is too short,
    a section leaves the DEM, or the settings are impossible. Pure."""
    np = _np()
    dem = np.asarray(dem, dtype=np.float64)
    if not (dx_m > 0 and dy_m > 0 and spacing_m > 0 and half_width_m > 0):
        raise ValueError("cell size, section spacing and half-width must be above 0 m.")
    if not (n_channel > 0 and n_overbank > 0):
        raise ValueError("Manning's n must be above 0.")
    if len(path_rc) < 3:
        raise ValueError("the channel path is too short to cut sections along.")
    pts = np.array([(c * dx_m, -r * dy_m) for r, c in path_rc], dtype=np.float64)
    seg = np.hypot(*(pts[1:] - pts[:-1]).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(cum[-1])
    count = int(total // spacing_m) + 1
    if count < 3:
        raise ValueError(f"the path is {total:.0f} m long: too short for sections every {spacing_m:g} m. Use a smaller spacing or a longer reach.")
    if count > MAX_SECTIONS:
        raise ValueError(f"{count} sections would be needed; the limit is {MAX_SECTIONS}. Increase the section spacing.")
    dist = [k * spacing_m for k in range(count)]
    if total - dist[-1] > 0.5 * spacing_m:
        dist.append(total)
    step = min(dx_m, dy_m)
    half_cells = max(1, round(half_width_m / step))         # whole cells each side so that the centre (the thalweg) is always a station
    half_width_m = half_cells * step
    offsets = step * np.arange(-half_cells, half_cells + 1)
    channel_half = step if channel_half_m is None else float(channel_half_m)
    sections, centres, thalweg, lines = [], [], [], []
    for s in dist:
        centre = np.array([np.interp(s, cum, pts[:, 0]), np.interp(s, cum, pts[:, 1])])
        a, b = np.array([np.interp(max(s - spacing_m, 0.0), cum, pts[:, 0]), np.interp(max(s - spacing_m, 0.0), cum, pts[:, 1])]), np.array(
            [np.interp(min(s + spacing_m, total), cum, pts[:, 0]), np.interp(min(s + spacing_m, total), cum, pts[:, 1])])
        t = b - a
        norm = float(np.hypot(*t))
        if norm == 0:
            raise ValueError("the channel path doubles back on itself; a section direction cannot be found.")
        t = t / norm
        nrm = np.array([-t[1], t[0]])
        z, nn = [], []
        for off in offsets:
            x, y = centre + off * nrm
            col, row = x / dx_m, -y / dy_m
            z.append(_sample(dem, row, col))
            if n_grid is not None:
                v = _sample(np.asarray(n_grid, dtype=np.float64), row, col)
                nn.append(v if v > 0 else (n_channel if abs(off) <= channel_half else n_overbank))
            else:
                nn.append(n_channel if abs(off) <= channel_half else n_overbank)
        z = np.array(z)
        bad = ~np.isfinite(z)
        if bad.mean() > MAX_NAN_SHARE:
            raise ValueError(f"the section at {s:.0f} m along the channel leaves the DEM or crosses no-data; use a smaller half-width or a larger DEM window.")
        if bad.any():
            z[bad] = np.interp(np.flatnonzero(bad), np.flatnonzero(~bad), z[~bad])
        stations = (offsets + half_width_m).tolist()
        sections.append((stations, z.tolist(), nn[:-1]))
        centres.append((-centre[1] / dy_m, centre[0] / dx_m))
        left, right = centre + offsets[0] * nrm, centre + offsets[-1] * nrm
        lines.append(((-left[1] / dy_m, left[0] / dx_m), (-right[1] / dy_m, right[0] / dx_m)))
        mid = len(offsets) // 2
        thalweg.append(float(z[mid]))
    lengths = [dist[i + 1] - dist[i] for i in range(len(dist) - 1)]
    return {"sections": sections, "centres": centres, "distance": dist, "lengths": lengths, "thalweg": thalweg, "lines": lines, "half_width_m": half_width_m}


def _slopes(thalweg, distance):
    """Bed slope at each section by a central difference over neighbours (one-sided at the ends); a falling bed is positive. Pure."""
    k = len(thalweg)
    out = []
    for i in range(k):
        a, b = max(i - 1, 0), min(i + 1, k - 1)
        out.append((thalweg[a] - thalweg[b]) / (distance[b] - distance[a]) if distance[b] > distance[a] else 0.0)
    return out


def solve_reach(built, discharge, boundary_wse=None, contraction=oc.CONTRACTION, expansion=oc.EXPANSION):
    """Water surface along the sections of `build_sections`. Returns a dict: rows (one per section, upstream to downstream: wse, depth, velocity, froude, controlled, reached_edge),
    regime ('subcritical', 'supercritical', 'mixed'), warnings (plain sentences). `boundary_wse` is a known downstream water level; without it the downstream boundary is normal depth.
    Raises ValueError when no boundary can be made (a flat reach with no boundary given). Pure."""
    if not discharge > 0:
        raise ValueError("the discharge must be above 0 m3/s: give the discharge the model is to carry, and where it came from.")
    secs, lengths, thalweg, distance = built["sections"], built["lengths"], built["thalweg"], built["distance"]
    slopes = _slopes(thalweg, distance)
    warnings = []
    fr_normal = []
    normal_wse = []
    for i, sec in enumerate(secs):
        s = max(slopes[i], MIN_SLOPE)
        w = oc.normal_depth_wse(*sec, discharge, s)
        normal_wse.append(w)
        fr_normal.append(oc.froude(*sec, discharge, w) if w is not None else float("nan"))
    flat_down = slopes[-1] < MIN_SLOPE
    flat_up = slopes[0] < MIN_SLOPE
    if flat_down:
        warnings.append(f"The bed at the downstream end falls less than {MIN_SLOPE:g} m/m (flat or noisy terrain): normal depth is not a usable boundary there.")
    if boundary_wse is None and flat_down:
        raise ValueError("the reach is flat at its downstream end: give the downstream water level (boundary_wse) from a gauge, a lake, a tide or a larger model.")
    if any(w is None for w in normal_wse):
        raise ValueError("no normal depth exists at some section: the bed slope is not above zero there.")
    rev_secs = list(reversed(secs))
    rev_len = list(reversed(lengths))

    def sub_pass():
        bw = boundary_wse if boundary_wse is not None else normal_wse[-1]
        res = oc.profile(rev_secs, rev_len, discharge, bw, supercritical=False, contraction=contraction, expansion=expansion)
        return list(reversed(res))

    def sup_pass():
        return oc.profile(secs, lengths, discharge, normal_wse[0], supercritical=True, contraction=contraction, expansion=expansion)
    all_sub = all(f < 1.0 for f in fr_normal)
    all_sup = all(f >= 1.0 for f in fr_normal)
    if boundary_wse is not None or all_sub:
        rows, regime = sub_pass(), "subcritical"
    elif all_sup:
        rows, regime = sup_pass(), "supercritical"
        if flat_up:
            warnings.append("The upstream bed is nearly flat but the normal-depth flow is supercritical there: check the terrain.")
    else:
        a, b = sub_pass(), sup_pass()
        rows = []
        for ra, rb in zip(a, b, strict=True):
            rows.append(dict(ra if ra["wse"] >= rb["wse"] else rb, controlled=ra["controlled"] or rb["controlled"], reached_edge=ra["reached_edge"] or rb["reached_edge"]))
        regime = "mixed"
        warnings.append("The flow changes between subcritical and supercritical along this reach. Hydraulic jumps are not modelled: the water level shown is the higher of the two passes at each "
                        "section (conservative for extent), and the true profile may differ.")
    if any(r["controlled"] for r in rows):
        warnings.append("At some sections the energy could not carry the profile and critical depth was imposed (a control: a steep drop or a constriction).")
    if any(r["reached_edge"] for r in rows):
        warnings.append("At some sections the water reaches the end of the cross-section: widen the half-width, the model cannot say where the water stops there.")
    return {"rows": rows, "regime": regime, "warnings": warnings, "normal_froude": fr_normal, "slopes": slopes}


def corridor_depth(dem, drain, path_cells, built, solved, dx_m, dy_m, half_width_m):
    """Depth and velocity rasters over the ground that drains to the channel path. `drain` is terrain_hydrology.nearest_drainage for a channel mask holding only the path cells, `path_cells` the
    flat indexes of those cells in order from upstream to downstream. Each such cell takes the water level (and velocity) of the channel cell it drains to, interpolated between sections by
    distance along the path; depth = that level minus the ground; only cells within `half_width_m` of their channel cell and below the water are wet. Returns (depth, velocity) arrays, NaN where
    dry. Pure."""
    np = _np()
    dem = np.asarray(dem, dtype=np.float64)
    h, w = dem.shape
    dist = np.array(built["distance"], dtype=np.float64)
    wse = np.array([r["wse"] for r in solved["rows"]], dtype=np.float64)
    vel = np.array([r["velocity"] for r in solved["rows"]], dtype=np.float64)
    pts = np.array([divmod(i, w) for i in path_cells], dtype=np.float64)
    seg = np.hypot((pts[1:, 1] - pts[:-1, 1]) * dx_m, (pts[1:, 0] - pts[:-1, 0]) * dy_m)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    wse_at = dict(zip(path_cells, np.interp(cum, dist, wse).tolist(), strict=True))
    vel_at = dict(zip(path_cells, np.interp(cum, dist, vel).tolist(), strict=True))
    depth = np.full(h * w, np.nan)
    speed = np.full(h * w, np.nan)
    z = dem.ravel()
    d = drain.tolist()
    for i in range(h * w):
        j = d[i]
        if j < 0 or j not in wse_at or not math.isfinite(z[i]):
            continue
        ri, ci = divmod(i, w)
        rj, cj = divmod(j, w)
        if math.hypot((ci - cj) * dx_m, (ri - rj) * dy_m) > half_width_m + max(dx_m, dy_m):
            continue
        dep = wse_at[j] - z[i]
        if dep > 0:
            depth[i] = dep
            speed[i] = vel_at[j]
    return depth.reshape(h, w), speed.reshape(h, w)

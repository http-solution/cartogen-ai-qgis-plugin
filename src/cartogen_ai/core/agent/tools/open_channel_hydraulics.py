"""One-dimensional steady open-channel hydraulics: the pure core of the plugin's own water-surface model (PLAN-075 item C1, owner decision 2026-12-01 to build the solver inside the plugin).

Pure numpy and Python, no QGIS, so every rule is tested offline against closed-form answers. Nothing in here knows a place: no country, no coordinate system, no roughness table; a
caller passes cross-sections (station, elevation), a Manning's n per segment and a discharge, in metres and cubic metres per second.

Method, the textbook one (Chow, Open-Channel Hydraulics, 1959; US Army Corps of Engineers, HEC-RAS Hydraulic Reference Manual, 'Basic Data Requirements' and 'Steady Flow Water
Surface Profiles'):
  * section properties at a water surface elevation: wet area, wetted perimeter and top width of an irregular section, clipped where the water meets the ground, and the conveyance
    K = sum over roughness subdivisions of (1/n) A R^(2/3), with the kinetic-energy coefficient alpha = (sum K_i^3 / A_i^2) / (K^3 / A^2);
  * normal depth: the water surface at which K sqrt(S) = Q for a given friction slope S;
  * critical depth: the water surface at which Q^2 T / (g A^3) = 1;
  * the standard-step method: the energy equation between neighbouring sections, WS2 + alpha2 V2^2/2g = WS1 + alpha1 V1^2/2g + hf + hc, with friction loss hf = L Sf over the reach,
    Sf from the average conveyance, and contraction or expansion loss hc = C |change of velocity head|; solved by bisection on the subcritical branch (marching upstream from a
    downstream control) or on the supercritical branch (marching downstream from an upstream control). Where the energy cannot be carried (a subcritical profile would need less
    than critical depth) the section is set to critical depth and flagged as a control.

What it is NOT, and every caller must say: one-dimensional and steady (a peak discharge held constant, no hydrograph, no storage); no hydraulic jumps (a reach that changes regime is
reported as an envelope of the two passes and flagged); no bridges, culverts, weirs or levees; no sediment or debris; cross-section geometry is only as good as the terrain it was cut
from. A screening model until an engineer has validated it against measurements or an accepted model such as HEC-RAS."""
import math
from itertools import pairwise

G = 9.80665          # m/s2
CONTRACTION = 0.1    # HEC-RAS default contraction coefficient
EXPANSION = 0.3      # HEC-RAS default expansion coefficient
WALL = 1000.0        # m, height of the vertical walls added at the ends of a section so water that reaches the edge is flagged, not lost


def check_section(stations, elevations, n_values):
    """(stations, elevations, n per segment) as float lists, or raises ValueError with a plain sentence. Stations must not decrease; every n must be positive."""
    x = [float(v) for v in stations]
    z = [float(v) for v in elevations]
    if len(x) != len(z) or len(x) < 3:
        raise ValueError("a cross-section needs at least 3 points, one elevation per station.")
    if any(b < a for a, b in pairwise(x)):
        raise ValueError("cross-section stations must increase from left to right.")
    if isinstance(n_values, (int, float)):
        n = [float(n_values)] * (len(x) - 1)
    else:
        n = [float(v) for v in n_values]
        if len(n) == len(x):                      # one n per point: the segment takes its left point's value
            n = n[:-1]
        if len(n) != len(x) - 1:
            raise ValueError("give one Manning's n for the whole section, or one per segment (or per point).")
    if any(not (v > 0) for v in n):
        raise ValueError("Manning's n must be above 0.")
    return x, z, n


def _extend(x, z, n):
    """The section with a vertical wall at each end, so a water surface above the lower end point is still a closed channel. Returns the extended lists and the flag index."""
    top = max(z) + WALL
    return [x[0], *x, x[-1]], [top, *z, top], [n[0], *n, n[-1]]


def properties(stations, elevations, n_values, wse):
    """Hydraulic properties of the section at water surface elevation `wse`: a dict with area, perimeter, top_width, conveyance, alpha, hydraulic_depth, reached_edge. Pure.

    reached_edge is True when the water is higher than either end point of the section as given: the section is too short for this water level (the walls added at its ends keep the
    arithmetic finite, but the result is not to be trusted)."""
    x, z, n = check_section(stations, elevations, n_values)
    reached = wse > min(z[0], z[-1])
    xs, zs, ns = _extend(x, z, n)
    runs = []                      # subdivisions are CONTIGUOUS stretches of one roughness (left overbank, channel, right overbank), not every segment that shares a value
    top_width = 0.0
    for i in range(len(xs) - 1):
        x0, x1, z0, z1 = xs[i], xs[i + 1], zs[i], zs[i + 1]
        d0, d1 = wse - z0, wse - z1
        if d0 <= 0 and d1 <= 0:
            continue
        dx, length = x1 - x0, math.hypot(x1 - x0, z1 - z0)
        if d0 >= 0 and d1 >= 0:
            area, perim, width = dx * (d0 + d1) / 2.0, length, dx
        elif d0 > 0:
            f = d0 / (d0 - d1)
            area, perim, width = 0.5 * d0 * dx * f, f * length, dx * f
        else:
            f = d1 / (d1 - d0)
            area, perim, width = 0.5 * d1 * dx * f, f * length, dx * f
        if not runs or runs[-1][3] != i - 1 or runs[-1][0] != ns[i]:
            runs.append([ns[i], 0.0, 0.0, i])
        runs[-1][1] += area
        runs[-1][2] += perim
        runs[-1][3] = i
        top_width += width
    area_total = sum(r[1] for r in runs)
    if area_total <= 0:
        return {"area": 0.0, "perimeter": 0.0, "top_width": 0.0, "conveyance": 0.0, "alpha": 1.0, "hydraulic_depth": 0.0, "reached_edge": reached}
    conv_sum, conv3_over_a2 = 0.0, 0.0
    for nn, a, p, _last in runs:
        if a <= 0 or p <= 0:
            continue
        k = (1.0 / nn) * a ** (5.0 / 3.0) / p ** (2.0 / 3.0)
        conv_sum += k
        conv3_over_a2 += k ** 3 / a ** 2
    alpha = (conv3_over_a2 / (conv_sum ** 3 / area_total ** 2)) if conv_sum > 0 else 1.0
    return {"area": area_total, "perimeter": sum(r[2] for r in runs), "top_width": top_width, "conveyance": conv_sum,
            "alpha": max(alpha, 1.0), "hydraulic_depth": area_total / top_width if top_width > 0 else 0.0, "reached_edge": reached}


def _bisect(f, lo, hi, iterations=80):
    """Root of a function that changes sign between lo and hi, or None when it does not."""
    flo, fhi = f(lo), f(hi)
    if flo == 0:
        return lo
    if fhi == 0:
        return hi
    if flo * fhi > 0:
        return None
    for _ in range(iterations):
        mid = 0.5 * (lo + hi)
        fm = f(mid)
        if fm == 0:
            return mid
        if flo * fm < 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return 0.5 * (lo + hi)


def _range(z, headroom=60.0):
    return min(z) + 1e-6, max(z) + headroom


def normal_depth_wse(stations, elevations, n_values, discharge, slope):
    """Water surface elevation of uniform flow (K sqrt(S) = Q), or None when there is no such level. Needs discharge > 0 and slope > 0. Pure."""
    if not discharge > 0:
        raise ValueError("the discharge must be above 0 m3/s.")
    if not slope > 0:
        return None
    x, z, n = check_section(stations, elevations, n_values)
    lo, hi = _range(z)
    return _bisect(lambda w: properties(x, z, n, w)["conveyance"] * math.sqrt(slope) - discharge, lo, hi)


def critical_wse(stations, elevations, n_values, discharge):
    """Water surface elevation at which the Froude number is 1 (Q^2 T / g A^3 = 1), searching upward from the lowest point; the lowest such level when a section has several. Pure."""
    if not discharge > 0:
        raise ValueError("the discharge must be above 0 m3/s.")
    x, z, n = check_section(stations, elevations, n_values)
    lo, hi = _range(z)

    def f(w):
        pr = properties(x, z, n, w)
        if pr["area"] <= 0 or pr["top_width"] <= 0:
            return 1e9
        return discharge ** 2 * pr["top_width"] / (G * pr["area"] ** 3) - 1.0
    return _bisect(f, lo, hi)


def froude(stations, elevations, n_values, discharge, wse):
    pr = properties(stations, elevations, n_values, wse)
    if pr["area"] <= 0 or pr["hydraulic_depth"] <= 0:
        return float("inf")
    return (discharge / pr["area"]) / math.sqrt(G * pr["hydraulic_depth"])


def _energy(pr, wse, discharge):
    v = discharge / pr["area"]
    return wse + pr["alpha"] * v * v / (2 * G), v


def _step(sec_from, wse_from, sec_to, length, discharge, supercritical, contraction, expansion):
    """One standard step from a known section to the next one (upstream when subcritical, downstream when supercritical). (wse, controlled, reached_edge)."""
    x2, z2, n2 = sec_to
    wc = critical_wse(x2, z2, n2, discharge)
    p1 = properties(*sec_from, wse_from)
    e1, _v1 = _energy(p1, wse_from, discharge)
    lo, hi = _range(z2)
    if wc is None:
        wc = min(z2)

    def residual(w):
        p2 = properties(x2, z2, n2, w)
        if p2["area"] <= 0:
            return -1e9
        e2, _v2 = _energy(p2, w, discharge)
        k_avg = 0.5 * (p1["conveyance"] + p2["conveyance"])
        hf = length * (discharge / k_avg) ** 2 if k_avg > 0 else 0.0
        dhv = (p2["alpha"] * (discharge / p2["area"]) ** 2 - p1["alpha"] * (discharge / p1["area"]) ** 2) / (2 * G)
        # looking upstream (subcritical) the flow contracts when the downstream velocity head is the larger; looking downstream (supercritical) when the downstream one is
        # the larger too, which is the section we are solving for
        contracting = (dhv < 0) if not supercritical else (dhv > 0)
        hc = (contraction if contracting else expansion) * abs(dhv)
        if supercritical:                      # marching downstream: E1 = E2 + hf + hc
            return e1 - e2 - hf - hc
        return e2 - e1 - hf - hc               # marching upstream: E2 = E1 + hf + hc
    root = _bisect(residual, lo, wc) if supercritical else _bisect(residual, wc, hi)
    if root is None:
        # not enough energy to hold this branch: critical depth is the control
        return wc, True, properties(x2, z2, n2, wc)["reached_edge"]
    return root, False, properties(x2, z2, n2, root)["reached_edge"]


def profile(sections, lengths, discharge, boundary_wse, supercritical=False, contraction=CONTRACTION, expansion=EXPANSION):
    """Standard-step water surface profile. `sections` is a list of (stations, elevations, n) ordered from the control outward: for a subcritical profile from the DOWNSTREAM section
    upstream, for a supercritical one from the UPSTREAM section downstream. `lengths[i]` is the reach length between sections i and i+1 (metres). `boundary_wse` is the water surface
    at sections[0]. Returns one dict per section: wse, depth, velocity, froude, controlled (critical depth imposed), reached_edge. Pure."""
    if not discharge > 0:
        raise ValueError("the discharge must be above 0 m3/s.")
    if len(lengths) != len(sections) - 1:
        raise ValueError("give one reach length between each pair of neighbouring sections.")
    if any(not (v > 0) for v in lengths):
        raise ValueError("reach lengths must be above 0 m.")
    secs = [check_section(*s) for s in sections]
    out = []
    wse = float(boundary_wse)
    for i, sec in enumerate(secs):
        controlled, edge = False, False
        if i > 0:
            wse, controlled, edge = _step(secs[i - 1], out[-1]["wse"], sec, lengths[i - 1], discharge, supercritical, contraction, expansion)
        pr = properties(*sec, wse)
        edge = edge or pr["reached_edge"]
        out.append({"wse": wse, "depth": wse - min(sec[1]), "velocity": discharge / pr["area"] if pr["area"] > 0 else 0.0, "froude": froude(*sec, discharge, wse),
                    "controlled": controlled, "reached_edge": edge})
    return out

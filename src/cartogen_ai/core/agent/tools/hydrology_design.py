"""Design flood from a rainfall depth: curve-number runoff, the NRCS dimensionless unit hydrograph and a storm pattern, as a pure core (PLAN-075 item B). No QGIS, no site, no country: the caller
passes an area, a curve number, a time of concentration and a rainfall depth with its duration, and says where each came from.

Every formula was read in the primary document, not recalled (2026-12-01):
  * Runoff: NRCS National Engineering Handbook Part 630, Chapter 2, equations 2-1 to 2-4: Q = (P - Ia)^2 / (P - Ia + S) for P > Ia, else 0; Ia = 0.2 S; CN = 1000 / (10 + S) with S in inches.
    Here in millimetres: S = 25.4 (1000 / CN - 10).
  * Unit hydrograph: NEH Part 630, Chapter 16, equations 16A-6, 16A-7 and 16A-13 and Table 16-1: duration of unit excess dD = 0.133 Tc; time to peak Tp = dD / 2 + L with the lag L = 0.6 Tc; peak
    qp = 484 A Q / Tp (A in square miles, Q in inches, qp in cubic feet per second), the shape being the dimensionless hydrograph of Table 16-1, embedded below exactly as printed. In SI the
    constant 484 becomes 0.2083 (m3/s per km2 per mm, hours), derived by unit conversion in the tests rather than quoted.
  * The same chapter advises dividing a watershed into sub-areas that do not exceed 20 square miles (about 52 km2) and whose largest-to-smallest ratio does not exceed 10; it also notes the peak rate
    factor 484 can reach about 600 in very steep terrain. Both appear as warnings.

What it is NOT: the curve-number method was developed on small agricultural watersheds in the United States; its use elsewhere, in drylands (where infiltration into dry channel beds removes flow, a
loss not modelled), in snowmelt or on frozen ground is an assumption the caller owns. The rainfall depth is an input, not computed here; a fitted extreme-value depth is offered (Gumbel, at least 15
annual maxima) and the temporal pattern is the caller's choice (uniform, or a power-law depth-duration pattern with an exponent the caller states), never a regional table applied silently."""
import math

# NRCS NEH Part 630 Chapter 16, Table 16-1 (time ratios t/Tp, discharge ratios q/qp), as printed.
DUH_TIME = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.2, 2.4, 2.6, 2.8, 3.0, 3.2, 3.4, 3.6, 3.8, 4.0, 4.5, 5.0)
DUH_Q = (0.000, 0.030, 0.100, 0.190, 0.310, 0.470, 0.660, 0.820, 0.930, 0.990, 1.000, 0.990, 0.930, 0.860, 0.780, 0.680, 0.560, 0.460, 0.390, 0.330, 0.280, 0.207, 0.147, 0.107, 0.077, 0.055,
         0.040, 0.029, 0.021, 0.015, 0.011, 0.005, 0.000)
# The metric peak rate factor follows from the printed 484 by unit conversion (1 cfs = 0.0283168 m3/s, 1 mi2 = 2.589988 km2, 1 inch = 25.4 mm).
PRF_US = 484.0
PRF_SI = PRF_US * 0.0283168466 / (2.589988110 * 25.4)
MIN_ANNUAL_MAXIMA = 15
MAX_SUBAREA_KM2 = 20 * 2.589988110       # the chapter's 20 square miles
MAX_STEPS = 2000


def scs_storage_mm(cn):
    """S in millimetres from a curve number (NEH 630 ch.2 eq. 2-4 solved for S, inches converted at 25.4 mm). Pure."""
    cn = float(cn)
    if not (0 < cn <= 100):
        raise ValueError("a curve number must be above 0 and at most 100.")
    return 25.4 * (1000.0 / cn - 10.0)


def scs_runoff_mm(rain_mm, cn, ia_ratio=0.2):
    """Direct runoff depth in mm for a rainfall depth (eq. 2-1 with Ia = ia_ratio * S; the handbook's 0.2 is the default). Pure."""
    p = float(rain_mm)
    if p < 0:
        raise ValueError("rainfall cannot be negative.")
    if not (0 <= ia_ratio < 1):
        raise ValueError("the initial abstraction ratio must be at least 0 and below 1.")
    s = scs_storage_mm(cn)
    ia = ia_ratio * s
    if p <= ia:
        return 0.0
    return (p - ia) ** 2 / (p - ia + s)


def composite_cn(areas, cns):
    """Area-weighted curve number of several land-cover parts. Pure."""
    if len(areas) != len(cns) or not areas:
        raise ValueError("give one curve number for each area.")
    if any(a < 0 for a in areas) or sum(areas) <= 0:
        raise ValueError("areas must be positive.")
    for cn in cns:
        scs_storage_mm(cn)
    return sum(a * c for a, c in zip(areas, cns, strict=True)) / sum(areas)


def gumbel_depth(annual_maxima_mm, return_period_years):
    """(depth mm, parameters) for a return period from annual maximum rainfall depths of ONE duration, by a Gumbel distribution fitted by moments (location = mean - 0.5772 beta, beta = s sqrt(6) /
    pi). Refuses under MIN_ANNUAL_MAXIMA values or a return period at or below 1 year. A simple, widely taught fit; heavy-tailed rainfall can need a GEV, and a short record gives a wide error, so
    the sample size is returned. Pure."""
    xs = [float(v) for v in annual_maxima_mm]
    if len(xs) < MIN_ANNUAL_MAXIMA:
        raise ValueError(f"{len(xs)} annual maxima are too few for a return-period depth: at least {MIN_ANNUAL_MAXIMA} years are needed. Give a stated rainfall depth instead, and say where it came from.")
    if any(x < 0 for x in xs):
        raise ValueError("rainfall depths cannot be negative.")
    t = float(return_period_years)
    if not t > 1.0:
        raise ValueError("the return period must be above 1 year.")
    n = len(xs)
    mean = sum(xs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1))
    beta = sd * math.sqrt(6.0) / math.pi
    mu = mean - 0.5772156649 * beta
    depth = mu - beta * math.log(-math.log(1.0 - 1.0 / t))
    return depth, {"location_mm": mu, "scale_mm": beta, "sample_size": n}


def hyetograph(depth_mm, duration_h, step_h, pattern="uniform", exponent=None):
    """Incremental rainfall depths (mm) per step for a storm of `duration_h`. 'uniform' is constant intensity. 'alternating_block' builds the storm from the power-law depth-duration relation
    P(t) = depth (t / duration) ** exponent, the exponent (0 < exponent < 1) stated by the caller, by the alternating-block method (Chow, Maidment and Mays, Applied Hydrology, 1988): the
    increments of that relation, the largest in the middle, the others alternating either side. Pure."""
    d, dur, dt = float(depth_mm), float(duration_h), float(step_h)
    if d < 0 or not dur > 0 or not dt > 0:
        raise ValueError("rainfall depth must not be negative; duration and step must be above 0 hours.")
    n = max(1, round(dur / dt))
    if n > MAX_STEPS:
        raise ValueError(f"{n} time steps are too many (limit {MAX_STEPS}); use a longer step.")
    if pattern == "uniform":
        return [d / n] * n
    if pattern != "alternating_block":
        raise ValueError("pattern must be 'uniform' or 'alternating_block'.")
    if exponent is None or not (0 < float(exponent) < 1):
        raise ValueError("the alternating-block pattern needs the depth-duration exponent (between 0 and 1) from the caller: it is not guessed.")
    k = float(exponent)
    blocks = [d * (((i + 1) * dt / (n * dt)) ** k - (i * dt / (n * dt)) ** k) for i in range(n)]       # increments, largest first
    out = [0.0] * n
    centre = (n - 1) // 2
    out[centre] = blocks[0]
    left, right = centre - 1, centre + 1
    for i, b in enumerate(blocks[1:], start=1):
        if i % 2 == 1 and right < n:
            out[right] = b
            right += 1
        elif left >= 0:
            out[left] = b
            left -= 1
        elif right < n:
            out[right] = b
            right += 1
    return out


def excess_series(incremental_rain_mm, cn, ia_ratio=0.2):
    """Incremental runoff per step from the cumulative-rainfall curve-number relation. Pure."""
    out, cum, prev = [], 0.0, 0.0
    for r in incremental_rain_mm:
        cum += r
        q = scs_runoff_mm(cum, cn, ia_ratio)
        out.append(q - prev)
        prev = q
    return out


def unit_hydrograph(area_km2, tc_h, step_h, prf_si=PRF_SI):
    """Ordinates (m3/s) at multiples of `step_h` of the hydrograph from 1 mm of excess falling in one step, from the dimensionless hydrograph of Table 16-1: Tp = step/2 + 0.6 Tc,
    qp = prf * A * 1 mm / Tp. Returns (ordinates, tp_h, qp_m3s). Pure."""
    a, tc, dt = float(area_km2), float(tc_h), float(step_h)
    if not (a > 0 and tc > 0 and dt > 0):
        raise ValueError("area, time of concentration and time step must be above 0.")
    tp = dt / 2.0 + 0.6 * tc
    qp = prf_si * a / tp
    n = math.ceil(5.0 * tp / dt) + 1
    ordinates = []
    for i in range(n + 1):
        ratio = i * dt / tp
        if ratio >= DUH_TIME[-1]:
            ordinates.append(0.0)
            continue
        j = max(k for k in range(len(DUH_TIME)) if DUH_TIME[k] <= ratio)
        if j == len(DUH_TIME) - 1:
            ordinates.append(0.0)
        else:
            f = (ratio - DUH_TIME[j]) / (DUH_TIME[j + 1] - DUH_TIME[j])
            ordinates.append(qp * (DUH_Q[j] + f * (DUH_Q[j + 1] - DUH_Q[j])))
    return ordinates, tp, qp


def design_flood(area_km2, cn, tc_h, depth_mm, duration_h, step_h=None, pattern="uniform", exponent=None, ia_ratio=0.2):
    """The flood hydrograph for a storm: dict with peak_m3s, time_to_peak_h, runoff_mm, runoff_volume_m3, rainfall_mm, hydrograph [(hour, m3/s)], warnings. The time step defaults to the
    handbook's unit duration 0.133 Tc (at least 1 minute). Pure."""
    a, tc = float(area_km2), float(tc_h)
    if not (a > 0 and tc > 0):
        raise ValueError("area and time of concentration must be above 0.")
    dt = float(step_h) if step_h else max(1.0 / 60.0, 0.133 * tc)
    rain = hyetograph(depth_mm, duration_h, dt, pattern, exponent)
    excess = excess_series(rain, cn, ia_ratio)
    uh, tp, qp = unit_hydrograph(a, tc, dt)
    total = len(excess) + len(uh)
    q = [0.0] * total
    for k, e in enumerate(excess):
        if e <= 0:
            continue
        for i, u in enumerate(uh):
            q[k + i] += e * u
    peak = max(q)
    i_peak = q.index(peak)
    runoff = sum(excess)
    warnings = []
    if a > MAX_SUBAREA_KM2:
        warnings.append(f"The area is {a:.1f} km2; the handbook advises sub-areas not larger than 20 square miles (about {MAX_SUBAREA_KM2:.0f} km2). Divide the basin (delineate_subbasins) and route, or treat the "
                        "peak as rough.")
    if runoff <= 0:
        warnings.append("The rainfall does not exceed the initial abstraction: no runoff, no flood from this storm under this curve number.")
    if duration_h < tc:
        warnings.append(f"The storm lasts {duration_h:g} h, shorter than the time of concentration {tc:g} h: the whole basin does not contribute at once; the peak is for the storm as stated.")
    warnings.append("The curve-number method was developed on small agricultural watersheds in the United States: applying it elsewhere, in drylands (no transmission loss is modelled), on frozen ground or in "
                    "snowmelt is an assumption; the handbook notes the peak rate factor can reach about 600 in steep terrain, which would raise the peak.")
    return {"peak_m3s": peak, "time_to_peak_h": i_peak * dt, "runoff_mm": runoff, "runoff_volume_m3": runoff * a * 1000.0, "rainfall_mm": float(depth_mm), "step_h": dt, "unit_hydrograph_tp_h": tp,
            "unit_hydrograph_qp_m3s_per_mm": qp, "hydrograph": [(round(i * dt, 4), round(v, 3)) for i, v in enumerate(q)], "warnings": warnings}

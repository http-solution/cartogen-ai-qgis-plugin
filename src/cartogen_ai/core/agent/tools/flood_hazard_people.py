"""Flood hazard to people from depth and velocity (PLAN-075 item D), pure Python, with the rule and the numbers taken from the primary document and quoted in it.

Source (read 2026-12-01): Defra and Environment Agency, Flood and Coastal Defence R&D Programme, 'Flood Risks to People, Phase 2, Guidance Document', FD2321/TR2, section 'Flood Hazard':
    HR = d x (v + 0.5) + DF      d = depth of flooding (m), v = velocity (m/s), DF = debris factor from its Table 3.1
  Table 3.1 (debris factor by depth and dominant land use):
    depth 0 to 0.25 m ................................. pasture/arable 0,   woodland 0,   urban 0
    depth 0.25 to 0.75 m .............................. pasture/arable 0,   woodland 0.5, urban 1
    depth above 0.75 m and/or velocity above 2 m/s .... pasture/arable 0.5, woodland 1,   urban 1
  Categories of flood hazard (its table): Class 1 from 0.75 to 1.50 'danger for some'; Class 2 from 1.50 to 2.50 'danger for most'; Class 3 from 2.50 to 20.00 'danger for all'. Below 0.75 the
  document names no class; here it is called 'low (below the first class)'.

What this is and is not: a screening convention from United Kingdom research on danger to people in floods, used here because its formula and thresholds are published and checkable. It is not a
local standard: other countries publish their own depth and velocity limits (Australia's guidelines, for example), and the thresholds must be checked against local guidance before any use. It says
nothing about vulnerability, warning time or evacuation, and the velocities it is fed are those of a one-dimensional screening model."""
HAZARD_SOURCE = "Defra and Environment Agency, Flood Risks to People Phase 2, Guidance Document (FD2321/TR2): HR = d x (v + 0.5) + DF"
LAND_USES = ("pasture_arable", "woodland", "urban")
CLASS_NAMES = ("Low (below 0.75)", "Class 1: danger for some (0.75 to 1.5)", "Class 2: danger for most (1.5 to 2.5)", "Class 3: danger for all (2.5 and above)")
CLASS_EDGES = (0.75, 1.5, 2.5)
_DF = {"pasture_arable": (0.0, 0.0, 0.5), "woodland": (0.0, 0.5, 1.0), "urban": (0.0, 1.0, 1.0)}


def debris_factor(depth_m, velocity_ms, land_use):
    """Table 3.1 of the source. Pure."""
    if land_use not in _DF:
        raise ValueError(f"land_use must be one of {', '.join(LAND_USES)}.")
    if depth_m > 0.75 or velocity_ms > 2.0:
        return _DF[land_use][2]
    if depth_m > 0.25:
        return _DF[land_use][1]
    return _DF[land_use][0]


def hazard_rating(depth_m, velocity_ms, land_use):
    """HR = d (v + 0.5) + DF. Pure."""
    if depth_m < 0 or velocity_ms < 0:
        raise ValueError("depth and velocity cannot be negative.")
    return depth_m * (velocity_ms + 0.5) + debris_factor(depth_m, velocity_ms, land_use)


def hazard_class(rating):
    """0 low, 1 to 3 the source's classes. A rating exactly on an edge belongs to the higher class (the source's ranges start at their lower figure). Pure."""
    return sum(1 for edge in CLASS_EDGES if rating >= edge)


def hazard_arrays(depth, speed, land_use):
    """(rating array, class array 1 to 4) over numpy arrays of depth and velocity, NaN where either is NaN. Class 1 here is 'low'. Pure."""
    import numpy as np
    if land_use not in _DF:
        raise ValueError(f"land_use must be one of {', '.join(LAND_USES)}.")
    d = np.asarray(depth, dtype=np.float64)
    v = np.asarray(speed, dtype=np.float64)
    ok = np.isfinite(d) & np.isfinite(v)
    df0, df1, df2 = _DF[land_use]
    df = np.where((d > 0.75) | (v > 2.0), df2, np.where(d > 0.25, df1, df0))
    hr = np.where(ok, d * (v + 0.5) + df, np.nan)
    cls = np.where(ok, 1 + (hr >= CLASS_EDGES[0]).astype(int) + (hr >= CLASS_EDGES[1]).astype(int) + (hr >= CLASS_EDGES[2]).astype(int), 0)
    return hr, cls

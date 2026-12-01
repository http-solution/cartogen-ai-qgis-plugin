"""HEC-RAS exchange: write the plugin's cross-sections as a HEC-RAS GIS import file, and compare an engineer's HEC-RAS results with the plugin's own water surface (PLAN-075 item C5).

Pure Python, no QGIS, so every rule is tested offline. Nothing in here knows a place: coordinates and units are whatever the caller passes (metres only: the export refuses US customary).

WHAT THE FORMATS ARE. Both are documented by the US Army Corps of Engineers in the HEC-RAS 5.0 User's Manual, Appendix B, "HEC-RAS Import/Export Files for Geospatial Data" (the file HEC-GeoRAS writes for
RAS Mapper's Import Geometry, and the file HEC-RAS writes back):
  * Import file ("RAS GIS Import File"): BEGIN HEADER, a stream network (ENDPOINT and REACH with a CENTERLINE of x, y, z, station) and CROSS-SECTION objects with STREAM ID, REACH ID, STATION,
    BANK POSITIONS, REACH LENGTHS, NVALUES (fraction along the cut line, n), CUT LINE and SURFACE LINE. Stationing is in kilometres for a data set in metres. Sections run left to right looking downstream.
  * Export file ("RAS GIS Export File"): the same objects with WATER ELEVATION (one value per profile) and PROFILE ID blocks of VELOCITIES (fraction along the cut line, velocity).
  * The profile output table that HEC-RAS can save as text/CSV (River Sta, Profile, Q Total, Min Ch El, W.S. Elev, Crit W.S., E.G. Elev, E.G. Slope, Vel Chnl, Flow Area, Top Width, Froude # Chl).

WHAT HAS NOT BEEN CONFIRMED. The writer follows the manual's record layout and its sample file. It has NOT been opened in HEC-RAS (not available here), so whether HEC-RAS accepts the file is unverified until an
engineer imports it. The parsers are tested against files shaped like the manual's samples, not against a real HEC-RAS run. The comparison is only evidence about the plugin's solver once an engineer has run
HEC-RAS on the same sections and discharge."""
import csv
import io
import math
import re

# Our convention (our own, change with the caller): a model is "in step" with HEC-RAS when it is within these. They were fixed here, before any run, so a result cannot move the goalposts.
DEFAULT_BAND = {"max_abs_wse_m": 0.15, "mean_abs_wse_m": 0.05, "max_abs_froude": 0.15}
STATION_TOLERANCE_KM = 1e-5      # 1 cm along the channel: a station written at 6 decimals reads back equal


def orient_left_to_right(stations, elevations, n_per_segment):
    """The plugin cuts sections with station 0 on the RIGHT bank looking downstream (its normal is the left-hand normal and offsets start negative). HEC-RAS wants left to right looking downstream, so
    reverse the section. Returns (stations, elevations, n per segment) with stations again starting at 0. Pure."""
    total = stations[-1]
    return [total - s for s in reversed(stations)], list(reversed(elevations)), list(reversed(n_per_segment))


def n_value_fractions(stations, n_per_segment):
    """HEC-RAS NVALUES: (fraction along the cut line where the n starts, n) for each contiguous stretch of one roughness. Pure."""
    width = stations[-1] - stations[0]
    if not width > 0:
        raise ValueError("a cross-section needs a width above 0 m.")
    out = []
    for i, n in enumerate(n_per_segment):
        if not out or out[-1][1] != n:
            out.append(((stations[i] - stations[0]) / width, n))
    return out


def bank_fractions_from_n(stations, n_per_segment, channel_n):
    """HEC-RAS BANK POSITIONS (left, right) as fractions of the cut line: the first and last point of the stretch whose roughness is the channel's. None when the channel and the banks share one
    roughness (no bank can be told from the data) or the channel roughness does not occur. Pure."""
    idx = [i for i, n in enumerate(n_per_segment) if n == channel_n]
    if not idx or len(idx) == len(n_per_segment):
        return None
    width = stations[-1] - stations[0]
    return ((stations[idx[0]] - stations[0]) / width, (stations[idx[-1] + 1] - stations[0]) / width)


def utm_epsg(lon, lat):
    """EPSG code of the UTM zone that holds a WGS84 point: a planar, metric system anywhere on Earth (the poles excepted), used when the DEM is in degrees. Pure."""
    if not (-80.0 <= float(lat) <= 84.0):
        raise ValueError("UTM is not defined beyond 80 S and 84 N: give a DEM in a projected system in metres.")
    zone = int((float(lon) + 180.0) // 6.0) % 60 + 1
    return (32600 if float(lat) >= 0 else 32700) + zone


def station_km(distance_from_upstream_m, total_length_m):
    """HEC-RAS stations count up in the upstream direction from the downstream end of the reach, in kilometres for metres. The plugin's distance counts from the upstream end. Pure."""
    return max(0.0, (total_length_m - distance_from_upstream_m)) / 1000.0


def _fmt(v, places=3):
    return f"{v:.{places}f}"


def write_import_sdf(stream_id, reach_id, centerline, sections, units="METRIC", software="the Cartogen AI QGIS plugin"):
    """The text of a RAS GIS Import File (RASImport.sdf) for one reach. `centerline` is a list of (x, y, z, distance_downstream_m) from upstream to downstream. `sections` is a list, upstream to
    downstream, of dicts: station_km, cut_xy [(x, y) left end, right end], stations, elevations, n_per_segment (already left to right looking downstream), bank_fractions (left, right) or None,
    reach_lengths (left, channel, right, metres to the next section downstream). Raises ValueError for units other than METRIC or an empty reach. Pure."""
    if str(units).upper() != "METRIC":
        raise ValueError("the export writes metric data only (UNITS: METRIC); convert the terrain to metres first.")
    if len(centerline) < 2 or len(sections) < 2:
        raise ValueError("a reach needs a centreline of at least 2 points and at least 2 cross-sections.")
    if not stream_id.strip() or not reach_id.strip():
        raise ValueError("give a river name and a reach name.")
    xs = [p[0] for p in centerline] + [v for s in sections for v, _ in s["cut_xy"]]
    ys = [p[1] for p in centerline] + [v for s in sections for _, v in s["cut_xy"]]
    lines = [f"# RAS GIS import file written by {software}. Layout: HEC-RAS 5.0 User's Manual, Appendix B. Not confirmed to open in HEC-RAS until an engineer imports it.",
             "BEGIN HEADER:", f"  UNITS: {units.upper()}", "  NUMBER OF REACHES: 1", f"  NUMBER OF CROSS-SECTIONS: {len(sections)}", "  BEGIN SPATIAL EXTENT:",
             f"    XMIN: {min(xs):.3f}", f"    YMIN: {min(ys):.3f}", f"    XMAX: {max(xs):.3f}", f"    YMAX: {max(ys):.3f}", "  END SPATIAL EXTENT:", "END HEADER:", "",
             "BEGIN STREAM NETWORK:", "",
             f"  ENDPOINT: {centerline[0][0]:.3f}, {centerline[0][1]:.3f}, {centerline[0][2]:.3f}, 1",
             f"  ENDPOINT: {centerline[-1][0]:.3f}, {centerline[-1][1]:.3f}, {centerline[-1][2]:.3f}, 2", "",
             "  REACH:", f"    STREAM ID: {stream_id.strip()}", f"    REACH ID: {reach_id.strip()}", "    FROM POINT: 1", "    TO POINT: 2", "    CENTERLINE:"]
    for x, y, z, m in centerline:
        lines.append(f"      {x:.3f}, {y:.3f}, {z:.3f}, {m:.3f}")
    lines += ["  END:", "", "END STREAM NETWORK:", "", "BEGIN CROSS-SECTIONS:", ""]
    for s in sections:
        st, z, n = s["stations"], s["elevations"], s["n_per_segment"]
        (x0, y0), (x1, y1) = s["cut_xy"]
        width = st[-1] - st[0]
        lines += ["  CROSS-SECTION:", f"    STREAM ID: {stream_id.strip()}", f"    REACH ID: {reach_id.strip()}", f"    STATION: {s['station_km']:.6f}", "    NODE NAME:"]
        if s.get("bank_fractions"):
            lines.append(f"    BANK POSITIONS: {s['bank_fractions'][0]:.5f}, {s['bank_fractions'][1]:.5f}")
        lines.append("    REACH LENGTHS: " + ", ".join(_fmt(v) for v in s["reach_lengths"]))
        lines.append("    NVALUES:")
        for frac, nv in n_value_fractions(st, n):
            lines.append(f"      {frac:.5f}, {nv:g}")
        lines += ["    CUT LINE:", f"      {x0:.3f}, {y0:.3f}", f"      {x1:.3f}, {y1:.3f}", "    SURFACE LINE:"]
        for si, zi in zip(st, z, strict=True):
            f = (si - st[0]) / width
            lines.append(f"      {x0 + f * (x1 - x0):.3f}, {y0 + f * (y1 - y0):.3f}, {zi:.3f}")
        lines += ["  END:", ""]
    lines.append("END CROSS-SECTIONS:")
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------------------- reading what HEC-RAS wrote back

def _to_float(text):
    try:
        return float(str(text).strip().rstrip("*").replace(",", ""))
    except ValueError:
        return None


_COLUMNS = {"station": ("river sta",), "profile": ("profile",), "q": ("q total",), "min_ch_el": ("min ch el",), "wse": ("w.s. elev", "ws elev", "w.s. elev (m)"),
            "crit": ("crit w.s.",), "velocity_total": ("vel total",), "velocity_channel": ("vel chnl", "vel chan"), "froude": ("froude # chl", "froude # chnl", "froude # total", "froude"),
            "top_width": ("top width",), "flow_area": ("flow area",)}


def parse_profile_table(text):
    """Rows of a HEC-RAS profile output table saved as CSV or tab-separated text: a list of dicts with station (as written, a string), station_value (float), profile, q, wse, crit, velocity,
    velocity_kind ('total' or 'channel'), froude, min_ch_el, interpolated (True for a station marked with a star). Title lines before the header and the units row after it are skipped. Raises ValueError
    with a plain sentence when no header with 'River Sta' and 'W.S. Elev' is found. Pure."""
    sample = text[:4000]
    delim = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    header_at, index = None, {}
    for i, row in enumerate(rows):
        low = [c.strip().lower() for c in row]
        found = {key: low.index(name) for key, names in _COLUMNS.items() for name in names if name in low}
        if "station" in found and "wse" in found:
            header_at, index = i, found
            break
    if header_at is None:
        raise ValueError("this does not look like a HEC-RAS profile output table: no header row with 'River Sta' and 'W.S. Elev'. In HEC-RAS use View > Profile Table > Standard Table 1, "
                         "then File > Save as CSV (or Export to Excel and save as CSV).")
    out = []
    last_profile = ""
    for row in rows[header_at + 1:]:
        if len(row) <= max(index.values()):
            continue
        sta_text = row[index["station"]].strip()
        sta = _to_float(sta_text)
        wse = _to_float(row[index["wse"]])
        if sta is None or wse is None:
            continue                                  # the units row, a blank row or a trailing note
        profile = row[index["profile"]].strip() if "profile" in index else ""
        last_profile = profile or last_profile
        vel_key = "velocity_total" if "velocity_total" in index else ("velocity_channel" if "velocity_channel" in index else None)
        out.append({"station": sta_text, "station_value": sta, "interpolated": sta_text.endswith("*"), "profile": last_profile, "wse": wse,
                    "q": _to_float(row[index["q"]]) if "q" in index else None, "crit": _to_float(row[index["crit"]]) if "crit" in index else None,
                    "min_ch_el": _to_float(row[index["min_ch_el"]]) if "min_ch_el" in index else None,
                    "velocity": _to_float(row[index[vel_key]]) if vel_key else None, "velocity_kind": vel_key.split("_")[1] if vel_key else None,
                    "froude": _to_float(row[index["froude"]]) if "froude" in index else None})
    if not out:
        raise ValueError("the table has a header but no result rows I can read.")
    return out


def parse_export_sdf(text):
    """Rows from a RAS GIS Export File (RASExport.sdf), one per cross-section and profile: station_value, profile, wse, velocity (the largest of its VELOCITIES records, which is a
    maximum, not a section mean), interpolated False. Also returns units. Raises ValueError when the file is not an export file or lists no profiles. Pure."""
    units = re.search(r"^\s*UNITS:\s*(.*)$", text, re.M)
    names_block = re.search(r"PROFILE NAMES:\s*\n((?:\s*[^\n:]+\n)+)", text)
    profiles = [ln.strip() for ln in names_block.group(1).splitlines() if ln.strip()] if names_block else []
    rows = []
    for block in re.split(r"^\s*CROSS-SECTION:\s*$", text, flags=re.M)[1:]:
        sta = re.search(r"STATION:\s*([-0-9.eE+]+)", block)
        wse = re.search(r"WATER ELEVATION:\s*([^\n]+)", block)
        if not sta or not wse:
            continue
        values = [_to_float(v) for v in wse.group(1).split(",") if v.strip()]
        if not profiles:
            profiles = [f"Profile {k + 1}" for k in range(len(values))]
        vel_by_profile = {}
        for pm in re.finditer(r"PROFILE ID:\s*([^\n]+)\n\s*VELOCITIES:\s*\n((?:\s*[-0-9.eE+]+\s*,\s*[-0-9.eE+]+\s*\n)+)", block):
            vs = [_to_float(ln.split(",")[1]) for ln in pm.group(2).splitlines() if "," in ln]
            vel_by_profile[pm.group(1).strip()] = max(v for v in vs if v is not None) if vs else None
        for name, w in zip(profiles, values, strict=False):
            if w is not None:
                rows.append({"station": sta.group(1), "station_value": float(sta.group(1)), "interpolated": False, "profile": name, "wse": w, "q": None, "crit": None, "min_ch_el": None,
                             "velocity": vel_by_profile.get(name), "velocity_kind": "max", "froude": None})
    if not rows:
        raise ValueError("no WATER ELEVATION records found: this is not a HEC-RAS export file (RASExport.sdf) with results.")
    return rows, (units.group(1).strip() if units else "")


def read_results(text):
    """Parse a results file of either kind. Returns (rows, units_text). Pure."""
    if "BEGIN HEADER" in text.upper() or "WATER ELEVATION:" in text:
        return parse_export_sdf(text)
    return parse_profile_table(text), ""


# ----------------------------------------------------------------------------------------- comparison

def compare(plugin_rows, ras_rows, profile=None, band=None, discharge_m3s=None):
    """Compare the plugin's per-station results with HEC-RAS's. `plugin_rows`: dicts with station_km, wse, velocity, froude. `ras_rows`: from read_results. Matches on station within 1 cm of
    chainage. Returns a dict: matched, unmatched_plugin, unmatched_ras, interpolated_skipped, profile, per_station rows (delta_wse_m, delta_velocity_ms, delta_froude), statistics, band, verdict
    ('within band', 'outside band') and plain notes. Raises ValueError (plain sentence) when no profile can be chosen, the stations do not line up, or the discharges differ. Pure."""
    band = dict(DEFAULT_BAND, **(band or {}))
    profiles = sorted({r["profile"] for r in ras_rows if r["profile"]})
    if profile is None:
        if len(profiles) > 1:
            raise ValueError(f"the HEC-RAS file holds several profiles ({', '.join(profiles)}): say which one to compare (profile).")
        profile = profiles[0] if profiles else None
    chosen = [r for r in ras_rows if (r["profile"] == profile or not profiles)]
    if not chosen:
        raise ValueError(f"profile '{profile}' is not in the HEC-RAS file (it holds: {', '.join(profiles) or 'none named'}).")
    real = [r for r in chosen if not r["interpolated"]]
    skipped = len(chosen) - len(real)
    if discharge_m3s:
        qs = {round(r["q"], 3) for r in real if r["q"] is not None}
        if qs and all(abs(q - discharge_m3s) > max(0.5, 0.01 * discharge_m3s) for q in qs):
            raise ValueError(f"the HEC-RAS profile carries Q = {', '.join(f'{q:g}' for q in sorted(qs))} m3/s but the plugin's run used {discharge_m3s:g} m3/s: the two are not the same case.")
    pairs, ras_left = [], list(real)
    unmatched_plugin = []
    for p in plugin_rows:
        hit = next((r for r in ras_left if abs(r["station_value"] - p["station_km"]) <= STATION_TOLERANCE_KM), None)
        if hit is None:
            unmatched_plugin.append(p["station_km"])
            continue
        ras_left.remove(hit)
        pairs.append((p, hit))
    if len(pairs) < max(2, math.ceil(0.5 * len(plugin_rows))):
        seen = ", ".join(f"{r['station']}" for r in real[:6])
        raise ValueError(f"only {len(pairs)} of the plugin's {len(plugin_rows)} stations match the HEC-RAS file (stations in km, e.g. {seen}). Import the plugin's own export file so the "
                         "stations agree, run HEC-RAS on it without renumbering, and compare again.")
    per = []
    for p, r in pairs:
        dv = (r["velocity"] - p["velocity"]) if r["velocity"] is not None else None
        df = (r["froude"] - p["froude"]) if r["froude"] is not None else None
        per.append({"station_km": round(p["station_km"], 6), "plugin_wse_m": round(p["wse"], 3), "hecras_wse_m": round(r["wse"], 3), "delta_wse_m": round(p["wse"] - r["wse"], 3),
                    "delta_velocity_ms": None if dv is None else round(p["velocity"] - r["velocity"], 3), "delta_froude": None if df is None else round(p["froude"] - r["froude"], 3)})
    d = [abs(x["delta_wse_m"]) for x in per]
    fr = [abs(x["delta_froude"]) for x in per if x["delta_froude"] is not None]
    stats = {"stations_compared": len(per), "max_abs_wse_m": round(max(d), 3), "mean_abs_wse_m": round(sum(d) / len(d), 3),
             "bias_wse_m": round(sum(x["delta_wse_m"] for x in per) / len(per), 3), "rmse_wse_m": round(math.sqrt(sum(v * v for v in d) / len(d)), 3),
             "max_abs_froude": round(max(fr), 3) if fr else None}
    ok = stats["max_abs_wse_m"] <= band["max_abs_wse_m"] and stats["mean_abs_wse_m"] <= band["mean_abs_wse_m"] and (stats["max_abs_froude"] is None or stats["max_abs_froude"] <= band["max_abs_froude"])
    kinds = {r["velocity_kind"] for _, r in pairs if r["velocity"] is not None}
    notes = ["delta = plugin minus HEC-RAS: a positive delta_wse_m means the plugin's water is higher."]
    if kinds:
        notes.append("Velocity is reported but not part of the verdict: the plugin's value is the whole-section mean (Q / area), HEC-RAS's is " + "/".join(sorted(kinds)) +
                     " velocity (a channel or a maximum value), so they are not the same quantity.")
    if stats["max_abs_froude"] is None:
        notes.append("This HEC-RAS file has no Froude number, so only the water level is judged.")
    if not ok:
        worst = max(per, key=lambda x: abs(x["delta_wse_m"]))
        notes.append(f"The largest difference is {worst['delta_wse_m']:+.2f} m at station {worst['station_km']:g} km. Check the section geometry, roughness, and the downstream boundary in both models before deciding which is right.")
    return {"profile": profile, "matched": len(pairs), "unmatched_plugin_stations_km": [round(v, 6) for v in unmatched_plugin], "unmatched_hecras_stations": len(ras_left),
            "interpolated_hecras_rows_skipped": skipped, "statistics": stats, "band": band, "verdict": "within band" if ok else "outside band", "per_station": per, "notes": notes}

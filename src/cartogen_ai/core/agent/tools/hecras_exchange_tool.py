"""export_hecras_geometry and compare_with_hecras_results: the bridge between the plugin's own water-surface model and HEC-RAS (PLAN-075 item C5).

export_hecras_geometry runs the plugin's model (the same inputs and the same code as calculate_water_surface_profile) and writes two files: a HEC-RAS GIS import file (RASImport.sdf) holding the
plugin's cross-sections, roughness and reach lengths, for an engineer to import into HEC-RAS (RAS Mapper > Import geometry), and a small results file of the plugin's own water level, velocity and
Froude number per station. compare_with_hecras_results then reads what HEC-RAS produced for the same sections and the same discharge and reports the differences against a pass band fixed beforehand.

Honest status, repeated in every reply: the import file follows the layout in the HEC-RAS 5.0 User's Manual, Appendix B, but has not been opened in HEC-RAS (it is not available here); the comparison
means something only after an engineer has run HEC-RAS on those sections with the same discharge, downstream boundary and roughness. Until then the solver stays a screening model.

No place is assumed. A DEM in degrees is carried to the UTM zone of the outlet (planar metres anywhere on Earth) so HEC-RAS gets planar coordinates."""
import json
import os
from itertools import pairwise

from . import hecras_exchange as hx
from . import hydraulic_profile_tool as hp
from ._paths import resolve_output_path, safe_file_stem
from .registry import register_tool
from .terrain_flood_tools import QGIS_AVAILABLE, _geographic_point, _read_dem

EXPORT_STATUS = ("The import file follows the layout documented in the HEC-RAS 5.0 User's Manual (Appendix B) but has NOT been confirmed to open in HEC-RAS: an engineer must import it, check the "
                 "geometry looks right, and set the same discharge and the same downstream boundary before running.")
COMPARE_STATUS = ("A comparison is evidence about the plugin's solver only if HEC-RAS was run on the plugin's own export with the same discharge, downstream boundary and roughness. Passing the band is "
                  "not validation of the terrain, the roughness or the discharge, and an engineer's judgement is still required.")


def _planar_transform(info, lon, lat):
    """(transform or None, crs authid) taking DEM map coordinates to a planar metric system: the DEM's own when it is projected in metres, else the UTM zone of the outlet. Needs QGIS."""
    from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject
    crs = info["crs"]
    if not crs.isGeographic() and crs.mapUnits() == Qgis.DistanceUnit.Meters:
        return None, crs.authid()
    target = QgsCoordinateReferenceSystem(f"EPSG:{hx.utm_epsg(lon, lat)}")
    return QgsCoordinateTransform(crs, target, QgsProject.instance()), target.authid()


def _xy(info, transform, r, c):
    from qgis.core import QgsPointXY
    gt = info["gt"]
    x, y = gt[0] + (c + 0.5) * gt[1], gt[3] + (r + 0.5) * gt[5]
    if transform is not None:
        p = transform.transform(QgsPointXY(x, y))
        return p.x(), p.y()
    return x, y


def build_import(info, transform, main, nc, no, river, reach):
    """(sdf text, sidecar rows) from a finished model run. Needs QGIS only through `transform`. Raises ValueError from the pure writer."""
    built, solved = main["built"], main["solved"]
    total = built["distance"][-1]
    dem = info["array"]
    centre = []
    for r, c in main["path"]:
        centre.append((*_xy(info, transform, r, c), float(dem[r, c]), 0.0))
    # distance downstream along the path, measured on the planar coordinates so it agrees with the section stations
    acc = [0.0]
    for a, b in pairwise(centre):
        acc.append(acc[-1] + ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5)
    centre = [(x, y, z, acc[-1] - d) for (x, y, z, _), d in zip(centre, acc, strict=True)]
    sections, rows = [], []
    for i, ((st, z, n), line, dist, res) in enumerate(zip(built["sections"], built["lines"], built["distance"], solved["rows"], strict=True)):
        (r0, c0), (r1, c1) = line                       # the plugin's station 0 is the RIGHT bank looking downstream; HEC-RAS wants left to right
        right_xy, left_xy = _xy(info, transform, r0, c0), _xy(info, transform, r1, c1)
        st2, z2, n2 = hx.orient_left_to_right(st, z, n)
        length = built["lengths"][i] if i < len(built["lengths"]) else 0.0
        km = hx.station_km(dist, total)
        sections.append({"station_km": km, "cut_xy": [left_xy, right_xy], "stations": st2, "elevations": z2, "n_per_segment": n2,
                         "bank_fractions": hx.bank_fractions_from_n(st2, n2, nc) if nc != no else None, "reach_lengths": (length, length, length)})
        rows.append({"station_km": round(km, 6), "wse": res["wse"], "velocity": res["velocity"], "froude": res["froude"], "controlled": bool(res["controlled"])})
    return hx.write_import_sdf(river, reach, centre, sections), rows


@register_tool(
    "export_hecras_geometry",
    "Write the plugin's own cross-sections as a HEC-RAS GIS import file (RASImport.sdf, the documented layout of the HEC-RAS 5.0 manual, Appendix B) so an engineer can import them into "
    "HEC-RAS and run the same case, and save the plugin's own water level, velocity and Froude number per station beside it for compare_with_hecras_results. Takes the same inputs as "
    "calculate_water_surface_profile (DEM layer, outlet, discharge_m3s with discharge_source, optional roughness, reach length, half-width, spacing, downstream_water_level_m) plus output_folder. "
    "Never invents a flow. A DEM in degrees is carried to the UTM zone of the outlet. The file has NOT been confirmed to open in HEC-RAS; the reply says so.",
    {"type": "object", "properties": {
        "dem_layer": {"type": "string", "description": "Name of the DEM raster layer (metres)."},
        "discharge_m3s": {"type": "number", "description": "Discharge in cubic metres per second. Required; never guessed."},
        "discharge_source": {"type": "string", "description": "Where the discharge came from. Required; written into the results file."},
        "outlet_lat": {"type": "number", "description": "Latitude of the outlet (WGS84 decimal degrees)."},
        "outlet_lon": {"type": "number", "description": "Longitude of the outlet (WGS84 decimal degrees)."},
        "output_folder": {"type": "string", "description": "Folder to write into (a relative path is anchored to the project folder). Default: the profile export folder."},
        "file_stem": {"type": "string", "description": "Start of the two file names (default 'cartogen_reach')."},
        "river_name": {"type": "string", "description": "River name written to the file (default 'River')."},
        "reach_name": {"type": "string", "description": "Reach name written to the file (default 'Reach 1')."},
        "reach_length_km": {"type": "number", "description": "How far upstream of the outlet to model, km (default: the whole main channel in the DEM)."},
        "n_channel": {"type": "number", "description": "Manning's n of the channel (default 0.035, assumed)."},
        "n_overbank": {"type": "number", "description": "Manning's n of the banks and floodplain (default 0.06, assumed)."},
        "half_width_m": {"type": "number", "description": "How far each side of the channel the sections reach, metres (default 150)."},
        "section_spacing_m": {"type": "number", "description": "Distance between cross-sections, metres (default 50, at least two cells)."},
        "downstream_water_level_m": {"type": "number", "description": "A known water level at the outlet (the DEM's own datum); needed where the bed is flat."},
        "channel_threshold_km2": {"type": "number", "description": "Upstream area in km2 that makes a cell channel (default 1)."},
        "confirmed": {"type": "boolean", "description": "Set by the confirmation step when an existing file would be replaced."}},
     "required": ["dem_layer", "discharge_m3s", "discharge_source", "outlet_lat", "outlet_lon"]},
    keywords=["export to hec-ras", "hec-ras geometry", "hec-ras import file", "rasimport", "send cross-sections to hec-ras", "hec-geo-ras", "hecras", "export cross sections for hydraulic model",
              "validate against hec-ras", "ras mapper import"],
)
def export_hecras_geometry(dem_layer, discharge_m3s, discharge_source, outlet_lat, outlet_lon, output_folder=None, file_stem=None, river_name=None, reach_name=None, reach_length_km=None,
                           n_channel=None, n_overbank=None, half_width_m=150.0, section_spacing_m=None, downstream_water_level_m=None, channel_threshold_km2=1.0, confirmed=False):
    if not QGIS_AVAILABLE:
        return {"error": "QGIS not available"}
    refusal = hp.refusal_for_inputs(discharge_m3s, discharge_source)
    if refusal:
        return {"error": refusal}
    info, err = _read_dem(dem_layer)
    if err:
        return err
    cell = _geographic_point(info, outlet_lon, outlet_lat)
    if cell is None:
        return {"error": "The outlet lies outside the DEM window. Give an outlet inside it, or fetch a DEM that covers it."}
    q = float(discharge_m3s)
    assumed = n_channel is None or n_overbank is None
    nc = float(n_channel) if n_channel is not None else hp.DEFAULT_N_CHANNEL
    no = float(n_overbank) if n_overbank is not None else hp.DEFAULT_N_OVERBANK
    dx, dy = info["dx_m"], info["dy_m"]
    spacing = float(section_spacing_m) if section_spacing_m else max(50.0, 2 * max(dx, dy))
    boundary = float(downstream_water_level_m) if downstream_water_level_m is not None else None
    main = hp._run_model(info, cell, q, reach_length_km, nc, no, half_width_m, spacing, boundary, channel_threshold_km2)
    if "error" in main:
        return main
    try:
        transform, crs_id = _planar_transform(info, float(outlet_lon), float(outlet_lat))
        sdf, rows = build_import(info, transform, main, nc, no, (river_name or "River"), (reach_name or "Reach 1"))
    except ValueError as e:
        return {"error": f"HEC-RAS export: {e}"}
    folder = resolve_output_path(output_folder) if output_folder else resolve_output_path("cartogen_ai_hecras")
    stem = safe_file_stem(file_stem or "cartogen_reach", "cartogen_reach")
    sdf_path, json_path = os.path.join(folder, f"{stem}_RASImport.sdf"), os.path.join(folder, f"{stem}_cartogen_results.json")
    if not confirmed:
        from .export_tools import overwrite_preview
        args = {"dem_layer": dem_layer, "discharge_m3s": discharge_m3s, "discharge_source": discharge_source, "outlet_lat": outlet_lat, "outlet_lon": outlet_lon, "output_folder": output_folder,
                "file_stem": file_stem, "river_name": river_name, "reach_name": reach_name, "reach_length_km": reach_length_km, "n_channel": n_channel, "n_overbank": n_overbank,
                "half_width_m": half_width_m, "section_spacing_m": section_spacing_m, "downstream_water_level_m": downstream_water_level_m, "channel_threshold_km2": channel_threshold_km2}
        for target in (sdf_path, json_path):
            preview = overwrite_preview("export_hecras_geometry", args, target)
            if preview:
                return preview
    sidecar = {"format": "cartogen-hecras-results", "version": 1, "discharge_m3s": q, "discharge_source": discharge_source.strip(), "n_channel": nc, "n_overbank": no, "roughness_assumed": assumed,
               "downstream_water_level_m": boundary, "regime": main["solved"]["regime"], "river_name": river_name or "River", "reach_name": reach_name or "Reach 1", "crs": crs_id, "units": "METRIC",
               "stations": rows, "warnings": main["solved"]["warnings"],
               "note": "The plugin's own one-dimensional steady screening model, not validated. Stations are HEC-RAS stations in km (upstream positive, 0 at the downstream end)."}
    try:
        os.makedirs(folder, exist_ok=True)
        with open(sdf_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(sdf)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(sidecar, f, indent=1)
    except OSError as e:
        return {"error": f"The files could not be written to '{folder}' ({e}). Give another output_folder."}
    from .export_tools import remember_written
    remember_written(sdf_path)
    remember_written(json_path)
    return {"success": True, "import_file": sdf_path, "results_file": json_path, "sections": len(rows), "reach_length_km": round(main["built"]["distance"][-1] / 1000.0, 3), "coordinate_system": crs_id,
            "discharge": {"m3_per_s": q, "source": discharge_source.strip()},
            "roughness": {"n_channel": nc, "n_overbank": no, "assumed": assumed},
            "regime": main["solved"]["regime"], "warnings": main["solved"]["warnings"],
            "status": EXPORT_STATUS,
            "next_steps": ["In HEC-RAS: RAS Mapper > Import geometry, choose the .sdf, and check the cross-sections sit on the channel facing downstream.",
                           f"Enter steady flow Q = {q:g} m3/s and the same downstream condition ({'water level ' + format(boundary, 'g') + ' m' if boundary is not None else 'normal depth at the plugin slope'}).",
                           "Run, then save the Standard Table 1 profile output as CSV (or export RASExport.sdf) and call compare_with_hecras_results with that file and the results file above."],
            "limits": hp.MODEL_LIMITS}


@register_tool(
    "compare_with_hecras_results",
    "Compare what HEC-RAS computed with the plugin's own water surface at the same stations. Give results_path (a HEC-RAS profile output table saved as CSV, or its RASExport.sdf) and "
    "plugin_results_path (the _cartogen_results.json written by export_hecras_geometry). Reports per-station differences in water level, velocity and Froude number, their maximum, mean, bias and "
    "RMSE, and whether they are within a pass band fixed beforehand (max 0.15 m, mean 0.05 m, Froude 0.15; the caller may change it, and the reply says it did). Refuses when the discharges differ, "
    "when several profiles are present and none is named (profile_name), or when the stations do not line up. Reads files only; changes nothing.",
    {"type": "object", "properties": {
        "results_path": {"type": "string", "description": "Path of the HEC-RAS profile output CSV or RASExport.sdf."},
        "plugin_results_path": {"type": "string", "description": "Path of the _cartogen_results.json written by export_hecras_geometry."},
        "profile_name": {"type": "string", "description": "Which HEC-RAS profile to use when the file holds several."},
        "max_abs_wse_m": {"type": "number", "description": "Pass band: largest allowed water-level difference, metres (default 0.15)."},
        "mean_abs_wse_m": {"type": "number", "description": "Pass band: largest allowed mean absolute water-level difference, metres (default 0.05)."},
        "max_abs_froude": {"type": "number", "description": "Pass band: largest allowed Froude-number difference (default 0.15)."}},
     "required": ["results_path", "plugin_results_path"]},
    keywords=["compare with hec-ras", "hec-ras results", "validate hydraulic model", "compare water surface profile", "hec-ras comparison", "check against hec-ras", "model validation hec-ras",
              "read hec-ras output"],
)
def compare_with_hecras_results(results_path, plugin_results_path, profile_name=None, max_abs_wse_m=None, mean_abs_wse_m=None, max_abs_froude=None):
    rpath, ppath = resolve_output_path(results_path), resolve_output_path(plugin_results_path)
    for p, what in ((rpath, "HEC-RAS results file"), (ppath, "plugin results file")):
        if not os.path.isfile(p):
            return {"error": f"The {what} '{p}' does not exist."}
    try:
        with open(ppath, encoding="utf-8") as f:
            plug = json.load(f)
        if plug.get("format") != "cartogen-hecras-results":
            return {"error": "plugin_results_path is not a results file written by export_hecras_geometry."}
        with open(rpath, encoding="utf-8-sig", errors="replace") as f:
            ras_rows, units = hx.read_results(f.read())
    except (OSError, ValueError) as e:
        return {"error": f"Comparison: {e}"}
    if units and units.upper() not in {"METRIC", "METERS", "METRES", "M"}:
        return {"error": f"The HEC-RAS file says its units are '{units}'. The comparison is in metres only: re-run HEC-RAS in metric units."}
    given = {k: v for k, v in (("max_abs_wse_m", max_abs_wse_m), ("mean_abs_wse_m", mean_abs_wse_m), ("max_abs_froude", max_abs_froude)) if v is not None}
    try:
        res = hx.compare(plug["stations"], ras_rows, profile=profile_name, band=given, discharge_m3s=float(plug["discharge_m3s"]))
    except (ValueError, KeyError, TypeError) as e:
        return {"error": f"Comparison: {e}"}
    res.update({"success": True, "plugin_discharge_m3s": plug["discharge_m3s"], "plugin_roughness_assumed": plug.get("roughness_assumed"), "status": COMPARE_STATUS,
                "band_changed_by_caller": bool(given), "per_station": res["per_station"] if len(res["per_station"]) <= 40 else res["per_station"][:: max(1, len(res["per_station"]) // 40)]})
    return res

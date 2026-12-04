"""compare_flood_depth_rasters: compare the plugin's flood-depth raster with a depth raster an engineer exported from HEC-RAS (RAS Mapper > export depth grid) (PLAN-075, the 'import of RAS Mapper depth rasters' item).

Two things are measured on the cells both rasters cover, after the reference is resampled onto the plugin's grid: how well the WET areas agree (fit index F = both wet / either wet, the measure used in flood-model
benchmarking, Bates and De Roo 2000), and how far the depths differ where both are wet (bias, mean absolute, maximum, root mean square). The pass band is fixed here, before any comparison, and stated in every reply:
F at least 0.80 and mean absolute depth difference at most 0.15 m. That band is OUR OWN convention, not a standard; a caller may change it and the reply says so.

Honest status, repeated in every reply: agreement with HEC-RAS is evidence about the plugin's solver only if HEC-RAS was run on the same terrain, discharge, downstream boundary and roughness; passing is not validation of any of those and an
engineer's judgement is still required. Nothing here has been run against a real RAS Mapper export (HEC-RAS is not available to the developer)."""
import math

from ._paths import resolve_output_path
from .registry import register_tool
from .terrain_flood_tools import QGIS_AVAILABLE

DEFAULT_BAND = {"min_fit": 0.80, "max_mean_abs_depth_m": 0.15}
DEFAULT_WET_M = 0.05
STATUS = ("Agreement with HEC-RAS is evidence about the plugin's solver only if HEC-RAS was run on the same terrain, discharge, downstream boundary and roughness. Passing the band is not validation of the terrain, "
          "the roughness or the discharge, and an engineer's judgement is still required. The band is this plugin's own convention, not a standard.")


def depth_agreement(ours, reference, wet_m=DEFAULT_WET_M, band=None):
    """Statistics over two equal-length sequences of depths in metres, None or NaN meaning no data. Cells with no data in either are left out. Raises ValueError on unequal lengths or no shared cells. Pure."""
    if len(ours) != len(reference):
        raise ValueError("the two rasters do not have the same number of cells after resampling")
    limits = {**DEFAULT_BAND, **(band or {})}
    both_wet = a_only = b_only = dry = used = 0
    diffs = []
    for a, b in zip(ours, reference, strict=True):
        if a is None or b is None or (isinstance(a, float) and math.isnan(a)) or (isinstance(b, float) and math.isnan(b)):
            continue
        used += 1
        wa, wb = a >= wet_m, b >= wet_m
        if wa and wb:
            both_wet += 1
            diffs.append(a - b)
        elif wa:
            a_only += 1
        elif wb:
            b_only += 1
        else:
            dry += 1
    if not used:
        raise ValueError("the two rasters share no cells with data")
    either = both_wet + a_only + b_only
    fit = both_wet / either if either else None
    out = {"cells_compared": used, "wet_in_both": both_wet, "wet_only_in_plugin": a_only, "wet_only_in_reference": b_only, "dry_in_both": dry, "fit_index": None if fit is None else round(fit, 4),
           "wet_threshold_m": wet_m}
    if diffs:
        n = len(diffs)
        out.update({"depth_bias_m": round(sum(diffs) / n, 4), "mean_abs_depth_diff_m": round(sum(abs(d) for d in diffs) / n, 4), "max_abs_depth_diff_m": round(max(abs(d) for d in diffs), 4),
                    "rmse_m": round(math.sqrt(sum(d * d for d in diffs) / n), 4)})
    problems = []
    if fit is None:
        problems.append("neither raster has any wet cell, so there is nothing to compare")
    elif fit < limits["min_fit"]:
        problems.append(f"wet-area fit {fit:.2f} is below {limits['min_fit']:.2f}")
    if diffs and out["mean_abs_depth_diff_m"] > limits["max_mean_abs_depth_m"]:
        problems.append(f"mean absolute depth difference {out['mean_abs_depth_diff_m']:.2f} m is above {limits['max_mean_abs_depth_m']:.2f} m")
    if not diffs and fit is not None:
        problems.append("no cell is wet in both rasters, so depths cannot be compared")
    out.update({"band": limits, "within_band": not problems, "outside_band_because": problems})
    return out


def _read_pair(ours_source, reference_source):
    """(ours, reference) flat lists on the plugin raster's grid, the reference resampled by bilinear warp. Needs GDAL and numpy."""
    from osgeo import gdal

    from . import raster_numpy
    values, valid, info = raster_numpy.read_bands(ours_source, [1])
    ours_ds = gdal.Open(ours_source)
    warped = gdal.Warp("", reference_source, format="MEM", width=ours_ds.RasterXSize, height=ours_ds.RasterYSize, outputBounds=_bounds(ours_ds), dstSRS=info["projection"] or None,
                       resampleAlg="bilinear", dstNodata=-9999)
    if warped is None:
        raise ValueError("the reference raster could not be resampled onto the plugin raster's grid (do they overlap and have a coordinate system?)")
    ref = warped.GetRasterBand(1).ReadAsArray().astype("float64")
    ref_valid = ref != -9999
    a = values[..., 0].astype("float64")
    a_list = [float(x) if v else None for x, v in zip(a.ravel().tolist(), valid.ravel().tolist(), strict=True)]
    b_list = [float(x) if v else None for x, v in zip(ref.ravel().tolist(), ref_valid.ravel().tolist(), strict=True)]
    return a_list, b_list


def _bounds(ds):
    gt = ds.GetGeoTransform()
    x0, y0 = gt[0], gt[3]
    x1, y1 = x0 + gt[1] * ds.RasterXSize, y0 + gt[5] * ds.RasterYSize
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


@register_tool(
    "compare_flood_depth_rasters",
    "Compare the plugin's flood-depth raster with a flood-depth raster exported from HEC-RAS (RAS Mapper > export depth grid, a GeoTIFF). Give both as raster layer names or file paths. The reference is resampled onto the "
    "plugin raster's grid. Reports how well the wet areas agree (fit index, cells wet in only one) and, where both are wet, the depth bias, mean absolute, maximum and RMS difference in metres, against a pass band fixed "
    "beforehand (fit at least 0.80, mean absolute depth difference at most 0.15 m; the caller may change it, and the reply says so). Reads files only; changes nothing. Agreement is evidence about the plugin's solver only "
    "if HEC-RAS used the same terrain, discharge, boundary and roughness; it is not validation.",
    {"type": "object", "properties": {
        "plugin_depth_raster": {"type": "string", "description": "The plugin's depth raster: a loaded layer name or a file path."},
        "reference_depth_raster": {"type": "string", "description": "The HEC-RAS depth raster (GeoTIFF): a loaded layer name or a file path."},
        "wet_threshold_m": {"type": "number", "description": "Depth at or above which a cell counts as wet (default 0.05 m)."},
        "min_fit": {"type": "number", "description": "Pass band: smallest allowed wet-area fit index, 0 to 1 (default 0.80)."},
        "max_mean_abs_depth_m": {"type": "number", "description": "Pass band: largest allowed mean absolute depth difference, metres (default 0.15)."}},
     "required": ["plugin_depth_raster", "reference_depth_raster"]},
    keywords=["compare flood depth", "compare depth raster", "hec-ras depth grid", "ras mapper depth", "compare flood extent with hec-ras", "validate flood depth raster"],
)
def compare_flood_depth_rasters(plugin_depth_raster, reference_depth_raster, wet_threshold_m=None, min_fit=None, max_mean_abs_depth_m=None):
    if not QGIS_AVAILABLE:
        return {"error": "QGIS not available"}
    import os

    from qgis.core import QgsProject, QgsRasterLayer

    def source_of(name):
        layers = [layer for layer in QgsProject.instance().mapLayersByName(name) if isinstance(layer, QgsRasterLayer)]
        if layers:
            return layers[0].source()
        path = resolve_output_path(name)
        return path if os.path.isfile(path) else None

    sources = [source_of(plugin_depth_raster), source_of(reference_depth_raster)]
    for name, source in zip((plugin_depth_raster, reference_depth_raster), sources, strict=True):
        if source is None:
            return {"error": f"'{name}' is neither a loaded raster layer nor an existing file."}
    wet = DEFAULT_WET_M if wet_threshold_m is None else float(wet_threshold_m)
    if wet < 0:
        return {"error": "wet_threshold_m cannot be negative."}
    given = {k: float(v) for k, v in (("min_fit", min_fit), ("max_mean_abs_depth_m", max_mean_abs_depth_m)) if v is not None}
    try:
        ours, ref = _read_pair(*sources)
        res = depth_agreement(ours, ref, wet_m=wet, band=given)
    except (ValueError, ImportError) as e:
        return {"error": f"Depth comparison: {e}"}
    res.update({"success": True, "status": STATUS, "band_changed_by_caller": bool(given), "reference_resampled": "bilinear, onto the plugin raster's grid"})
    return res

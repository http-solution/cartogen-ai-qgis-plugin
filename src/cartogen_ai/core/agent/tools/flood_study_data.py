"""Which data a flood or watershed study needs, which open global sources exist for it, and what only a local authority can supply (PLAN-075; owner instruction 2026-12-01: the agent finds
its data from accurate sources, names them, and the solution works anywhere).

Pure Python: a registry of sources with coverage rules, and `plan_for(lat, lon, radius_km)` that answers from coordinates alone. Nothing here names a country, a basin or a gauge: a source
either covers a latitude band or it must be checked on its provider's own map, and local data (rainfall gauges, river gauges, flood records, structures, surveyed sections) is NEVER
filled in: the plan names the kind of body that holds it and says it is missing until the user supplies it.

Rules the registry keeps, so it cannot drift from the plugin:
  * a source is `built` only if the named tool is a registered tool (tests/test_flood_study_data.py checks this); otherwise it is `planned` (a PLAN-023 slot) or `not built`;
  * licence and access are quoted as the provider states them, with a reminder to confirm before redistribution; the Copernicus DEM licence text itself is carried by `fetch_dem`;
  * coverage is a rule on latitude where the provider publishes one, otherwise `None` ("check the provider's coverage map"), never a guess."""
import math

from .registry import register_tool

BUILT, PLANNED, NOT_BUILT = "built", "planned", "not built"

SOURCES = [
    {"id": "dem_copernicus_glo30", "need": "terrain (DEM)", "name": "Copernicus DEM GLO-30", "provider": "ESA / Copernicus programme, hosted on AWS Open Data",
     "url": "https://registry.opendata.aws/copernicus-dem/", "detail": "about 30 m, a surface model (buildings and trees included), heights in EGM2008", "coverage": "global",
     "coverage_note": "global, but the public release leaves out some tiles (fetch_dem says which are missing and refuses ocean-only tiles)", "tool": "fetch_dem", "status": BUILT,
     "access": "open, no key", "licence": "Copernicus WorldDEM-30 licence (attribution text is printed by fetch_dem)", "use": "streams, basins, HAND, cross-sections for the hydraulic model",
     "caveat": "a 30 m surface model cannot show a channel a few metres wide; use a finer survey or lidar DEM where one exists"},
    {"id": "land_cover_worldcover", "need": "land cover and roughness", "name": "ESA WorldCover (10 m, 2020 and 2021)", "provider": "ESA",
     "url": "https://esa-worldcover.org/", "detail": "11 classes, 10 m", "coverage": "check", "coverage_note": "global land; confirm the area on the provider's map (high latitudes and some islands are limited)",
     "tool": None, "status": PLANNED, "access": "open, no key", "licence": "CC BY 4.0 as stated by ESA; confirm before redistribution",
     "use": "Manning's n and curve-number classes; the official legend look exists (apply_land_cover_look); the loader is PLAN-023 R7-2", "caveat": "classes are broad: bare rock and bare soil are one class"},
    {"id": "soil_soilgrids", "need": "soil (runoff losses)", "name": "SoilGrids (250 m)", "provider": "ISRIC World Soil Information", "url": "https://soilgrids.org/",
     "detail": "250 m soil properties", "coverage": "check", "coverage_note": "global land; confirm on the provider's map", "tool": None, "status": NOT_BUILT, "access": "open, no key",
     "licence": "stated by ISRIC as CC BY 4.0; confirm before redistribution", "use": "hydrologic soil group for the loss model (item B of PLAN-075)", "caveat": "modelled, coarse; local soil maps are better where they exist"},
    {"id": "rain_chirps", "need": "rainfall", "name": "CHIRPS daily precipitation (about 5 km)", "provider": "UC Santa Barbara Climate Hazards Center (Funk et al., 2015, Scientific Data)",
     "url": "https://www.chc.ucsb.edu/data/chirps", "detail": "daily, about 0.05 degree, 1981 to near present", "coverage": "lat50", "coverage_note": "50 degrees south to 50 degrees north",
     "tool": None, "status": PLANNED, "access": "open, no key", "licence": "open data, cite Funk et al. 2015", "use": "rainfall series and annual maxima for a design storm (PLAN-023 R7-3)",
     "caveat": "a 5 km blend of satellite and stations: it smooths the short, intense storms that cause flash floods"},
    {"id": "rain_imerg", "need": "rainfall", "name": "GPM IMERG precipitation (about 10 km, half-hourly)", "provider": "NASA", "url": "https://gpm.nasa.gov/data/imerg",
     "detail": "half-hourly, 0.1 degree, 2000 to near present", "coverage": "lat60", "coverage_note": "reliable between 60 degrees south and 60 degrees north",
     "tool": None, "status": NOT_BUILT, "access": "free NASA Earthdata account", "licence": "NASA open data policy", "use": "sub-daily rainfall where no gauge exists", "caveat": "satellite estimate; underestimates short convective bursts"},
    {"id": "rain_era5", "need": "rainfall", "name": "ERA5 and ERA5-Land reanalysis", "provider": "ECMWF, through the Copernicus Climate Data Store", "url": "https://cds.climate.copernicus.eu/",
     "detail": "hourly, about 9 to 31 km, 1940 to near present", "coverage": "global", "coverage_note": "global", "tool": None, "status": NOT_BUILT, "access": "free account and API key (kept in the QGIS Auth Manager)",
     "licence": "Copernicus licence to use ERA5; confirm", "use": "a long hourly record for fitting extremes where gauges are missing", "caveat": "a model product: storms are smoothed and biased low in the tails"},
    {"id": "discharge_glofas", "need": "river discharge", "name": "GloFAS river discharge reanalysis", "provider": "Copernicus Emergency Management Service, through the Climate Data Store",
     "url": "https://www.globalfloods.eu/", "detail": "gridded daily discharge of a few km, 1979 to near present", "coverage": "global", "coverage_note": "global river network above a size threshold",
     "tool": None, "status": NOT_BUILT, "access": "free account and API key", "licence": "Copernicus licence; confirm", "use": "a first estimate of flood discharges at an ungauged river",
     "caveat": "coarse and uncalibrated for small basins; not a substitute for gauge records"},
    {"id": "buildings_roads_osm", "need": "buildings and roads (exposure)", "name": "OpenStreetMap", "provider": "OpenStreetMap contributors, extracts by HOT on HDX",
     "url": "https://data.humdata.org/organization/hot", "detail": "vector buildings, roads, facilities", "coverage": "global", "coverage_note": "global, completeness varies a lot by place",
     "tool": "fetch_osm_features", "status": BUILT, "access": "open, no key", "licence": "ODbL (credit OpenStreetMap contributors)", "use": "exposure counts; roads and buildings on the map",
     "caveat": "state the completeness: counts are minimums for what is mapped, not what exists"},
    {"id": "population_worldpop", "need": "population (exposure)", "name": "WorldPop", "provider": "WorldPop, University of Southampton", "url": "https://www.worldpop.org/",
     "detail": "gridded population by country", "coverage": "global", "coverage_note": "by country code (ISO3)", "tool": "fetch_worldpop_population", "status": BUILT, "access": "open, no key",
     "licence": "as stated per dataset by WorldPop; confirm before redistribution", "use": "people exposed per depth class", "caveat": "a model that spreads census counts; not a count of who is there at a given hour"},
    {"id": "humanitarian_datasets_hdx", "need": "flood extents and boundaries for past events", "name": "Humanitarian Data Exchange", "provider": "UN OCHA Centre for Humanitarian Data", "url": "https://data.humdata.org/",
     "detail": "datasets contributed by agencies (flood extents mapped by UNOSAT and others, boundaries, facilities)", "coverage": "check", "coverage_note": "depends on the event and country",
     "tool": "search_hdx_datasets", "status": BUILT, "access": "open, no key", "licence": "set per dataset; read it", "use": "observed flood extents to check a model against", "caveat": "only events someone mapped"},
    {"id": "water_jrc_gsw", "need": "history of surface water and flooding", "name": "JRC Global Surface Water", "provider": "European Commission Joint Research Centre (Pekel et al., 2016, Nature)",
     "url": "https://global-surface-water.appspot.com/", "detail": "30 m water occurrence and change from Landsat, 1984 onwards", "coverage": "check", "coverage_note": "global land within Landsat coverage",
     "tool": None, "status": NOT_BUILT, "access": "open", "licence": "Copernicus open data policy; confirm", "use": "where water has been seen: context for validating a footprint", "caveat": "optical: clouds hide short floods"},
    {"id": "floods_gfd", "need": "observed flood extents", "name": "Global Flood Database", "provider": "Cloud to Street with Dartmouth Flood Observatory (Tellman et al., 2021, Nature)",
     "url": "https://global-flood-database.cloudtostreet.ai/", "detail": "flood extents of large events from satellite imagery, 2000 to 2018", "coverage": "check",
     "coverage_note": "only mapped events; confirm the area and the event dates", "tool": None, "status": NOT_BUILT, "access": "open", "licence": "stated by the provider; confirm",
     "use": "an independent extent to compare a modelled footprint with", "caveat": "coarse (about 250 m) and only large events"},
    {"id": "floods_cems", "need": "observed flood extents", "name": "Copernicus Emergency Management Service rapid mapping", "provider": "European Commission", "url": "https://emergency.copernicus.eu/mapping/",
     "detail": "event maps made when a service activation was requested", "coverage": "check", "coverage_note": "only activated events", "tool": None, "status": NOT_BUILT, "access": "open products",
     "licence": "Copernicus open data policy; confirm", "use": "delineated flood extent and damage for a specific event", "caveat": "exists only where the event was activated"},
    {"id": "basins_hydrosheds", "need": "global basin boundaries (cross-check)", "name": "HydroSHEDS and HydroBASINS", "provider": "WWF and partners (Lehner et al., 2008)", "url": "https://www.hydrosheds.org/",
     "detail": "global hydrography and nested basins", "coverage": "check", "coverage_note": "global land within the product's extent", "tool": None, "status": NOT_BUILT, "access": "open, registration for some files",
     "licence": "stated by the provider; confirm", "use": "cross-check a delineated basin and its area", "caveat": "coarse; for small basins the DEM delineation is better"},
]

LOCAL_INPUTS = [
    {"input": "rainfall gauge records and rainfall depth-duration-frequency (IDF) curves", "held_by": "the national or regional meteorological or hydrological service", "needed_for": "a design storm for a stated return period",
     "never_invented": True},
    {"input": "river gauge discharge and stage records, rating curves", "held_by": "the national hydrological service, the river basin authority or the dam or water operator", "needed_for": "calibrating and checking discharge",
     "never_invented": True},
    {"input": "flood records: dates, high-water marks, incident points, post-event survey reports", "held_by": "the civil protection or disaster management authority and local government", "needed_for": "validating a model against what happened",
     "never_invented": True},
    {"input": "structures: dams, weirs, bridges, culverts, levees, drainage and diversion works", "held_by": "the owner or operator of each structure, the roads authority, the water or drainage utility", "needed_for": "routing and storage the DEM cannot show",
     "never_invented": True},
    {"input": "surveyed cross-sections, bathymetry, lidar or drone terrain", "held_by": "a survey or mapping agency, or the project itself", "needed_for": "a channel narrower than the DEM's cells",
     "never_invented": True},
    {"input": "roughness checks and land-use plans for the site", "held_by": "the project engineer, the planning authority", "needed_for": "Manning's n and future conditions", "never_invented": True},
]

LATITUDE_RULES = {"lat50": 50.0, "lat60": 60.0}


def covers(rule, lat):
    """True if latitude `lat` is inside the coverage rule, False if outside, None when the provider's own map must be checked. Pure."""
    if rule == "global":
        return True
    if rule in LATITUDE_RULES:
        return abs(lat) <= LATITUDE_RULES[rule]
    return None


def check_location(lat, lon, radius_km):
    """(lat, lon, radius_km) as floats, or raises ValueError with a plain sentence. Pure."""
    try:
        la, lo, r = float(lat), float(lon), float(radius_km)
    except (TypeError, ValueError):
        raise ValueError("lat, lon and radius_km must be numbers.") from None
    if not (-90.0 <= la <= 90.0) or not (-180.0 <= lo <= 180.0) or not math.isfinite(la + lo):
        raise ValueError("lat must be between -90 and 90 and lon between -180 and 180 (WGS84 decimal degrees).")
    if not (0 < r <= 200):
        raise ValueError("radius_km must be above 0 and at most 200.")
    return la, lo, r


def plan_for(lat, lon, radius_km=10.0, registered_tools=None):
    """The data plan for a flood or watershed study around a point: every source with whether the point is covered, what the plugin can fetch now and what is missing. `registered_tools` (a set of
    names) lets the caller downgrade a source whose tool is not available in this session. Pure."""
    la, lo, r = check_location(lat, lon, radius_km)
    rows = []
    for src in SOURCES:
        covered = covers(src["coverage"], la)
        status = src["status"]
        if status == BUILT and registered_tools is not None and src["tool"] not in registered_tools:
            status = NOT_BUILT
        rows.append({"id": src["id"], "need": src["need"], "name": src["name"], "provider": src["provider"], "url": src["url"], "detail": src["detail"],
                     "covers_this_point": covered, "coverage_note": src["coverage_note"], "plugin_status": status, "plugin_tool": src["tool"], "access": src["access"], "licence": src["licence"],
                     "use": src["use"], "caveat": src["caveat"]})
    fetchable = [x["plugin_tool"] for x in rows if x["plugin_status"] == BUILT and x["covers_this_point"] is not False]
    outside = [x["name"] for x in rows if x["covers_this_point"] is False]
    return {"location": {"lat": la, "lon": lo, "radius_km": r}, "sources": rows, "fetch_now_with": sorted(set(fetchable)), "outside_coverage": outside,
            "local_inputs_not_in_any_global_dataset": [dict(x) for x in LOCAL_INPUTS],
            "rules": ["Name the source, its provider and its licence in any answer that uses its data.",
                      "Never state a gauge value, rainfall total, flood date or structure you did not fetch or were not given: say it is missing and name who holds it.",
                      "A source marked planned or not built cannot be fetched by the plugin yet: say so and offer the manual route (the provider's page) instead of pretending.",
                      "A model result needs a discharge with a stated source; an open global estimate is a starting point to be replaced by gauge-based values."]}


@register_tool(
    "plan_flood_study_data",
    "Plan the data for a flood or watershed study around a point, anywhere in the world: from latitude and longitude it lists the open global sources (terrain, land cover, soil, rainfall, "
    "river discharge, buildings, population, past flood extents) with their provider, link, licence, whether the point is inside each source's coverage, which the plugin can fetch now "
    "and with which tool, and which are only a manual download or not built. It also lists the local inputs no global dataset holds (rain gauges and rainfall curves, river gauges, flood "
    "records and high-water marks, structures, surveyed sections) and the kind of body that holds each, and it never fills them in. Use it FIRST in a flood or hydrology request, quote the "
    "sources it names, and say what is missing instead of inventing it. It changes nothing in the project.",
    {"type": "object", "properties": {
        "lat": {"type": "number", "description": "Latitude of the study point (WGS84 decimal degrees)."},
        "lon": {"type": "number", "description": "Longitude of the study point (WGS84 decimal degrees)."},
        "radius_km": {"type": "number", "description": "Half-width of the study area in km (default 10)."}},
     "required": ["lat", "lon"]},
    keywords=["flood data sources", "where to get data for a flood study", "rainfall data source", "hydrology data", "watershed data", "river discharge data", "open data for flood modelling",
              "what data do i need for a flood map", "data for hazard mapping", "gauge data", "flood study data plan"],
)
def plan_flood_study_data(lat, lon, radius_km=10.0):
    from .registry import TOOL_REGISTRY
    try:
        return {"success": True, **plan_for(lat, lon, radius_km, registered_tools=set(TOOL_REGISTRY))}
    except ValueError as e:
        return {"error": str(e)}

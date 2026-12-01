# Case study: flash-flood mapping for the Wadi Musa - Petra catchment, Jordan

Date: 2026-12-01. Status: prototype run on real data; **a screening study, not a hazard assessment**. **Corrected the same day after an independent audit: read `AUDIT_2026-12-01.md` first; where this page and the audit differ, the audit and the corrections marked "corrected" below win.** Written because the owner asked for maps like three reference
examples (a watershed and stream map, a DEM map with streams and a boundary, and a four-class flood hazard map of a town) and said the earlier answer avoided the work.
Everything below was run for real in QGIS 4.2.2 on downloaded data; the numbers are in `results.json`, the maps are the four PNG files in this folder.

## 1. What was asked, and what was measured

| Reference example | What it shows | Reproduced here as |
|---|---|---|
| 1. Watersheds, stream lines and city roads over satellite imagery (ArcGIS) | Sub-watershed outlines, red stream lines, roads | `map1_watershed_streams.png`: watershed, streams by Strahler order, OSM roads, on a hillshade (no satellite basemap, see section 7) |
| 2. DEM colour ramp with stream networks and a watershed boundary | One watershed over a coloured elevation surface | `map2_dem_streams_boundary.png`: very close in content and layout |
| 3. Four-class flood hazard (low to very high) over a grey aerial image of a town, UTM grid | Classified hazard polygons, buildings visible | `map3_susceptibility_classes.png`: five relative susceptibility classes over buildings and roads, UTM axes. Plus `map4_stage_inundation_3m.png`, a depth scenario |

**Read `INTEGRATION_AUDIT_2026-12-01.md` before this page: it re-runs this study through the plugin's own tools and records what fits the system and what did not.** **Maps: the four `map*.png` files are the first version and are superseded** (cartographic faults listed in `docs/cartography/CARTOGRAPHIC_STANDARD.md`). The redrawn A3 sheets are `v2_sheet1_susceptibility`, `v2_sheet2_stage_agreement` and `v2_sheet3_elevation_streams` (PNG and PDF). They show class limits and area shares, a lightness-ordered colour ramp, hatching where the two elevation models disagree, a graticule, scale ratio, key map and title block. They were drawn by a script from the system's colour registry, not by the plugin; they are a target look. `plugin_only_sheet.png` is what the plugin's own tools produce today from the same data (headless).

## 2. Study area and the published benchmark

Site: the Wadi Musa - Petra catchment (Ma'an Governorate), which drains west towards Wadi Araba. Chosen because there is a peer-reviewed flood study of exactly this
catchment to measure against: Al Kuisi, Al Azzam, Hyarat and Farhan, "Flood Hazard and Risk Assessment of Flash Floods for Petra Catchment Area Using Hydrological and
Analytical Hierarchy (AHP) Modeling", *Water* 2024, 16(16), 2283, <https://doi.org/10.3390/w16162283>. Facts taken from it (read from the paper's text and tables):

- Catchment area 79.03 km2: four sub-catchments, A 15.45, B 25.32, C 9.50, D 28.76 km2 (its Table 4). Average curve number 86.63 (Table 5).
- Flood record (its Table 1): 1963 (100-year), 1991 (50-year), 1995, 1996, 2001 and May 2018 (10-year each), November 2018 (100-year). For the November 2018 event it
  models a peak of 292 m3/s and 3.15 million m3 towards Wadi Araba (HEC-HMS). It reports floods every 2-3 years in Petra and Wadi Musa.
- Method: nine AHP-weighted factors (its Table 11 weights: rainfall intensity 0.27, elevation 0.19, drainage density 0.13, slope 0.12, flood control points 0.12,
  land use 0.04, cropland 0.06, transportation 0.04, population 0.03), a DEM of 12.5 m (5 m for the hydrology), classes by natural breaks.
- Result: five classes, very low 13 %, low 24.2 %, moderate 30.95 %, high 22.5 %, very high 9.24 % (about 32 % high or very high). The abstract says "approximately 37 %
  ... high or very high risk" while the body text says 37 % is the very low to low share; the paper is not consistent on this, so this study compares with the body's class table.

## 3. Data: what exists, what was actually downloaded, what is missing

| Need | Source | Resolution / size | Licence (as listed by the provider) | Status in this study |
|---|---|---|---|---|
| Elevation | Copernicus DEM GLO-30, AWS open data bucket `copernicus-dem-30m`, tile N30E035 | 30 m, 43 MB tile | Copernicus DEM licence (free, attribution). A surface model (buildings and trees included); the public release does not cover every country | **Downloaded and used** (window 603 x 532 cells, 414 - 1,733 m) |
| Elevation (cross-check) | SRTM 1 arc-second, AWS terrain tiles, tile N30E035 | 30 m, 26 MB | public domain (NASA/USGS) | Downloaded, not used |
| Roads | OpenStreetMap through Humanitarian OpenStreetMap Team / HDX, `hotosm_jor_roads` | GeoPackage 86 MB (all Jordan) | ODbL | **Downloaded and used** (1,461 line parts in the window) |
| Buildings | same, `hotosm_jor_buildings` | GeoPackage 83 MB (all Jordan) | ODbL | **Downloaded and used** (1,315 buildings in the window; OSM completeness here is not checked) |
| Land cover / runoff | ESA WorldCover 2021 v2.00, 10 m, tile N30E033 | read through a window of the cloud-optimised file | CC BY 4.0 | **Used** (mapped to curve numbers using the paper's Table 5 groups) |
| Soil texture | SoilGrids (ISRIC) | 250 m | CC BY 4.0 | Reachable, **not used** (needs a hydrologic soil group rule) |
| Population | WorldPop for Jordan on HDX (`worldpop-population-counts-for-jordan`, `jordan-high-resolution-population-density-maps-demographic-estimates`) | 100 m / 30 m | listed "Other" and "CC BY" on HDX, to be confirmed before redistribution | **Not downloaded** (my direct file URL returned 404; needs the HDX resource link) |
| Rainfall intensity, IDF, return-period storms | Jordan Ministry of Water and Irrigation gauge records (the paper used daily data 1960-2020, four stations); satellite option CHIRPS (daily, 5 km) or NASA GPM IMERG | gauge: not public; CHIRPS: file path to find; IMERG: Earthdata login | gauge data by request | **Missing: the biggest gap** (rainfall is 0.27 of the paper's weight) |
| Observed floods (for validation) | Civil Defence / Petra Development and Tourism Region Authority incident records; news and UAV surveys | points | not public | **Missing** |
| Detailed terrain for the Siq and town | UAV DEM of Wadi Hremiyyeh, 0.5 m (Abdelal et al., 2021, *Hydrological assessment ... Nabataean flood control system in Petra*) | 0.5 m | from the authors | **Missing** |
| Satellite imagery for a basemap like example 1 | Sentinel-2 L2A through the Earth Search STAC (reachable), 10 m | 10 m | free (Copernicus) | Reachable, **not used** |
| Geology, flood control structures (dams, terraces) | Natural Resources Authority of Jordan; Nabataean terraces from the studies above | - | by request | **Missing** |

## 4. What was run

All hydrology used the plugin's own code (`terrain_hydrology.py`, `terrain_flood_tools.py`, `watershed_tools.py`): priority-flood depression filling, D8 flow
directions, flow accumulation, Strahler order, HAND. Steps (scripts: `analysis.py`, `render_maps.py`):

1. Clip and reproject the Copernicus tile to a 603 x 532 cell, 30 m grid in EPSG:32636 (UTM 36N).
2. `extract_stream_network` at 2 km2: 68 reaches, 127 km, highest Strahler order 3 (first trial). The maps use a 1 km2 threshold: 150 reaches, order 4.
3. `delineate_watershed` with an outlet at the centre of Petra (snapped 376 m onto the channel): 59.5 km2, longest flow path 15.1 km, drop 771 m, main-channel slope 5.1 %.
4. Followed the wadi downstream and measured the basin at every cell, then took the basin at the outlet whose area is closest to the published 79.03 km2.
5. `calculate_hand` (height above nearest drainage, 1 km2 channels).
6. Prototype **susceptibility index** (script only, not yet a plugin tool): four factors scored 1 (low) to 5 (high), weights taken from the paper's Table 11 and renormalised.
   HAND (in place of the paper's elevation) 0.396, slope 0.250, flow accumulation (in place of drainage density) 0.271, runoff curve number from land cover 0.083.
   Scores: HAND <= 2 / 5 / 10 / 25 m, slope < 2 / 5 / 10 / 20 degrees (flat = high, the flood-inundation convention), accumulation 0.3 / 1 / 3 / 10 km2, curve number 75 / 85 / 90 / 95.
   Classes by natural breaks (1-D k-means, the same idea as the paper's ArcGIS natural breaks), five classes.
7. **Stage scenario**: depth = stage - HAND for cells within the stage of a channel (3 m shown), depth classes < 0.5, 0.5-1.5, 1.5-2.5, > 2.5 m.
8. Exposure: OSM building centroids and road lengths sampled at 30 m, counted by class and by stage.

## 4b. Through the plugin's own tools only

The streams (150 reaches, order 4), the basin, HAND, slope, a two-factor screening surface (HAND and slope scored with `native:reclassifybytable`, combined with `weighted_overlay_analysis`) and an `engineering_sheet` layout with its title block were reproduced by the agent's own tools. Not reproducible that way: the four-factor index (no tool outputs flow accumulation or a curve-number raster; the raster calculator refuses `if()`), classes with limits and shares, uncertainty. The run found three styling defects (HAND and slope as raw grey above every vector layer; engineering colours not from the registry), now fixed. Details and the table of steps: `INTEGRATION_AUDIT_2026-12-01.md` section 4.

## 5. Results

**Catchment (corrected: consistent, not validated).** Measured on the real DEM, the basin reaches 78.1-78.3 km2 and stays there for about 1.2 km of channel before a large tributary
(+23 km2) joins. The basin at 3.87 km below the centre of Petra, elevation 555 m, is **78.68 km2, consistent with the published 79.03 km2**. Through the plugin's own tool (`delineate_watershed`, 12 km window) the snapped outlet drains **101.88 km2**, and since 2026-12-01 its reply says why: a confluence lies 30 m above, the main stem just above it drains 78.68 km2 and a tributary adds 23.2 km2. This is not a validation: the outlet cell was chosen to be the one closest to the published area; the cell 30 m further down has 101.9 km2 (+30 %); the same cell on the SRTM DEM has area 0; only the area was compared, not the shape; and the paper gives no outlet coordinates and used its own 12.5 m and 5 m DEMs. The tool run with its default 8 km window gave 73.85 km2 and warned
that the basin touches the DEM edge, which is correct behaviour but means a user needs a bigger DEM for a basin this size (finding G2 in the plan).

**Susceptibility classes in the basin** (prototype, relative, uncalibrated): very low 32.2 %, low 33.1 %, moderate 25.1 %, high 7.0 %, very high 2.6 % (breaks 1.39 / 1.67 /
2.12 / 3.15 on the 1-5 score). The published map has 13 / 24.2 / 31 / 22.5 / 9.2 %. **These do not agree** and are not expected to: the prototype has no rainfall (0.27 of the paper's weight) and no
flood control points (0.12), uses different scoring tables, and natural breaks spread whatever distribution it is given. The class shares prove nothing either way. What can be
compared is where the high classes fall: the paper says highest susceptibility is where the three main wadis meet at the base of the mountains in the west and centre. The prototype puts
its high and very high classes along the main wadis and at their junctions (`map3`), but that is circular: HAND, flow accumulation and slope are computed from the channel network, so the classes follow the channels by construction. It is not evidence of agreement. The audit shows the classes change a great deal with defensible alternative weights and DEMs (kappa -0.22 to 0.67; 9 % to 58 % of the basin in the high classes).

**Exposure (OSM only; corrected: unreliable at this resolution).** The counts within 1 m and 2 m of channel height are identical (17), which means those buildings sit on channel cells of a 30 m surface model; two DEMs of this ground differ by 6.8 m RMSE, more than the stages mapped. Of 1,162 buildings in the basin, 15 are in the very high and 166 in the high class (15.6 % together); 17 stand within 1 m of a channel's height, 34 within 5 m.
Roads: 267.8 km in the basin, 19.5 km (7.3 %) within 2 m of channel height, 28.1 km within 5 m. OSM is incomplete in places, so these are minimums for the mapped objects, not counts of what exists.

## 6. What this does and does not show

- Shows: the plugin's hydrology runs on a real 79 km2 catchment and finds a natural outlet at an area consistent with the published one (not a validation, see section 5); the maps of examples 1 and 2 can be produced from open data in minutes; open data for a hazard-style map exists and downloads.
- Does **not** show: that the susceptibility map is right. It is uncalibrated and unvalidated, has no rainfall, and its class shares differ from the published ones. The stage map is a scenario (a water level is assumed; no discharge, no hydraulics, no culverts, no debris) and is **not robust at 30 m**: the footprints from two DEMs overlap by 55 %, and a stage off by 1 m changes the area by -13 % / +16 %. Its depth classes below the DEM's vertical error carry no information. Neither may be used for design, insurance, evacuation or planning decisions.
- A DEM at 30 m smooths a Siq a few metres wide. Street-level hazard like example 3 needs the 0.5 m UAV terrain or a lidar DEM.

## 7. Gaps against the reference maps

1. No satellite or aerial basemap (examples 1 and 3). Sentinel-2 at 10 m is open; sub-metre imagery is licensed and cannot be redistributed.
2. No rainfall, return-period storm, runoff or hydrograph, so no discharge to compare with the paper's 292 m3/s.
3. The susceptibility index, the stage-inundation map and an exposure summary are scripts here, not plugin tools.
4. The layout has no poster template with a coordinate grid, per-layer legend and inset map; `engineering_sheet` is a drawing sheet.
5. No validation data (recorded flood points).

## 8. Next steps (revised after the audit)

See `docs/plans/PLAN-075-flood-hazard-mapping-programme.md` for phases, tools to build, data to obtain, validation metrics and the decisions needed from the owner.

## 9. Reproducing

Download the three inputs (the Copernicus tile, `hotosm_jor_roads_osm_gpkg.zip`, `hotosm_jor_buildings_osm_gpkg.zip`, the WorldCover window) into one folder, then run `analysis.py` and
`render_maps.py` inside the pinned QGIS 4.2.2 image used by CI with the repository mounted at `/repo`. Runs took about two minutes. Not run on Windows.

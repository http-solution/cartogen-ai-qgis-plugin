# PLAN-075: Flood and watershed hazard mapping, from the Wadi Musa - Petra case study to plugin tools

Status: in progress

## Goal
The owner asked (2026-12-01) for maps like three reference examples (watershed and streams, DEM with streams and boundary, four-class flood hazard of a town), a real case study with data sources, and a professional implementation plan, after an earlier answer that did not do the work. Afterwards a user can ask the plugin, on open data, for the watershed and stream map, the DEM map, a classified flood susceptibility map with exposure counts and a stage-based inundation scenario, each on a labelled layout, and the reply says what is modelled, what is assumed and what is missing. Case study with real numbers: `docs/case_studies/wadi_musa_petra/CASE_STUDY.md`. Relates to PLAN-023 R4 (engineering package) and master-list rows PR-R4, OWN-14, HT-4.

## Scope
In, in this order (each phase is its own pull request with tests and a ledger entry; nothing below is built yet except Phase 0):
- **Phase 0, done:** the case study on real data (Copernicus 30 m DEM, OSM roads and buildings, ESA WorldCover), benchmark = Al Kuisi et al., Water 2024, 16, 2283 (catchment 79.03 km2; our 78.68 km2).
- **Phase 1, hydrology gaps found by the case study** (about 1 week):
  - G2: `delineate_watershed` default 8 km window cut a 78.7 km2 basin to 73.9 km2 (it warned). Grow the window automatically until the basin closes or the cell limit is reached, and say so.
  - G1: tools read the DEM whole, limit 400,000 cells. Add tiled or coarser-resolution handling so a 300 km2 catchment at 30 m works, or refuse with a resampling offer.
  - G3: `flood_footprint_bathtub` is wrong for steep wadis (a horizontal water level across kilometres of sloping channel). Add `flood_extent_from_stage` (depth = stage - HAND, depth classes, scenario label), and make the bathtub tool's reply point to it when the channel slope is steeper than a stated limit.
- **Phase 1b, portability: prove it is not a Petra tool** (about 1 week, runs beside Phase 1): re-run the whole case-study pipeline, unchanged, on two further sites chosen to differ from Petra, and fix what breaks before Phase 2 builds on it.
  - Site selection rule: each site needs a published flood study or observed flood extent to measure against, open elevation data, and a climate and terrain unlike Petra. Required: (a) a flat or low-gradient river floodplain, (b) a humid site (temperate or tropical), (c) ideally one outside the Middle East with poor OSM coverage. Candidates to check for data and benchmark before choosing (not yet verified): the Ahr valley, Germany, July 2021 (humid, steep, well documented, open lidar); the Kelantan River basin, Malaysia, December 2014 (tropical, flat floodplain); a lower Jordan Valley or Zarqa reach (same country, flat). **The owner picks; if the owner has a site of their own, it replaces a candidate.**
  - Pass criteria set before the runs: each site delineates its published catchment area within 5 %; streams and HAND complete without edits to the code; the stage scenario is refused or labelled where the channel is too flat for it, rather than drawn; every input gap (no OSM buildings, no rainfall) is named in the reply; no step uses a Petra constant (UTM zone, weights, class breaks, curve numbers). Anything Petra-specific found in the scripts or tools is moved into user-supplied settings, with the Petra values kept only as a labelled example.
  - Output: one case-study page per site in `docs/case_studies/`, each with the same tables, and a portability table in the plan's status log (site, climate, DEM source, area error, what failed, what was changed).
- **Phase 2, susceptibility and exposure tools** (about 2 weeks):
  - `flood_susceptibility_index`: factors chosen by the user from HAND, slope, flow accumulation, curve number from land cover, elevation, drainage density, distance to channel and any raster layer; scores by user-given class breaks; weights given directly or by an AHP pairwise matrix with the consistency ratio checked (must be <= 0.1); natural-break or user classes; the reply lists the factors, weights, breaks and what is NOT included (rainfall, structures). Defaults copied from a named published study are labelled "published, uncalibrated".
  - `exposure_summary`: buildings, roads, population and facilities per class or per stage, with the source and completeness caveat of each input.
  - Land-cover to curve-number lookup (SCS groups, soil group when soil data is given).
- **Phase 3, rainfall and runoff** (about 3 weeks; the largest gap, rainfall was 0.27 of the benchmark's weight):
  - Rainfall ingest: gauge CSV (the user's Ministry data), CHIRPS daily, NASA GPM IMERG (login), with the source and period stated.
  - Return-period design storm from a user-given IDF table or a fitted Gumbel/GEV on annual maxima (sample size stated, refuse under 15 years).
  - SCS-CN runoff and SCS unit hydrograph (or Clark) per sub-basin with routing by reach, giving peak discharge and volume, compared with the benchmark's 292 m3/s and 3.15 million m3 for November 2018 as the acceptance test. Methods limits stated (not HEC-HMS).
- **Phase 4, presentation** (about 2 weeks): `hazard_poster` layout template: basemap (Sentinel-2 from the Earth Search STAC, or the user's imagery), UTM graticule, north arrow, scale bar, per-layer legend taken from the actual styles, inset locator, data credits, scenario/screening statement on the sheet. Reuses `engineering_sheet`'s title block and its "never guess" rule.
- **Phase 5, optional, needs an engineer:** export to a hydraulic model (HEC-RAS 2D or similar) with the DEM, roughness from land cover, boundary hydrograph from Phase 3; or a small 2-D diffusive-wave solver on a clipped domain. Hazard classes such as depth x velocity only from this phase.

Out: landslide, earthquake, drought hazard maps (a screening task exists with user weights); any claim of design-grade or insurance-grade results; real-time forecasting; releasing a "hazard map" label before Phase 5 plus validation.

## Data plan (owner decisions marked)
Open and already proven reachable and downloaded: Copernicus GLO-30, SRTM (cross-check), OSM roads and buildings (HOT/HDX), ESA WorldCover. Reachable, not yet used: SoilGrids, Sentinel-2 (Earth Search). To obtain: WorldPop/Meta population (HDX resource link and licence check), CHIRPS file path. **Owner to supply or request:** Ministry of Water and Irrigation daily rainfall 1960-2020 for the four Petra-area gauges; Civil Defence or Petra Authority flood incident points and dates; the 0.5 m UAV DEM of Wadi Hremiyyeh (authors of Abdelal et al., 2021); the engineer's report and site if a second site is wanted (OWN-14). **Ask the authors of Al Kuisi et al. for their hazard raster** so the overlay comparison can be measured rather than judged by eye.

## Validation plan
1. Catchment area against a published value: done, 78.68 vs 79.03 km2 (-0.4 %).
2. Peak discharge and volume against the benchmark's November 2018 values, with the Ministry rainfall (Phase 3). Pass band set before the run: within 30 % on peak, stated as a screening agreement only.
3. Susceptibility against observed flooded points (Phase 2 plus owner data): ROC AUC and the share of observed points in the high and very high classes against the share of area in them; reported with the sample size. Without observed points the index is only ever called "relative susceptibility".
4. Overlay with the published raster: Cohen's kappa on the five classes and the share of high or very high cells in common.
5. Every new tool gets a known-answer test on synthetic terrain (offline) and a live QGIS test; the case study is re-run after each phase and its numbers logged below.

## Risks
Portability is unproven until Phase 1b: today the pipeline has run on synthetic terrain and one arid, steep, mountainous catchment. Flat terrain (flow direction unreliable), dense urban drainage, coastal and dam-break floods are outside what these methods represent and the tools must say so.
Rainfall data access (Ministry data is not public): without it Phase 3 stops at a user-supplied storm. Coarse DEM in narrow canyons (Siq): needs the UAV DEM. OSM completeness varies: every count says so. The benchmark paper is internally inconsistent on its headline percentage (37 % vs 32 %): comparisons use its class table and say so. A susceptibility map can be read as a hazard map: labels, legends and sheet text carry the screening statement and the tool refuses the word "hazard" in titles until Phase 5 plus validation.

## Acceptance
- Phase 1b: both extra sites pass the criteria above, or the plan states for each failure what the tool cannot do there. The plan's claim "usable anywhere" may be made only for the kinds of site that passed (arid steep, flat floodplain, humid), never for the world at large.
- Phase 1: a 79 km2 catchment at 30 m delineates fully with the default settings; the stage tool agrees with a hand calculation on a synthetic V-valley; offline plus live CI. Hand row on the owner's Windows run.
- Phase 2: the case-study susceptibility map is reproduced by the tool, not the script, with identical class shares; AHP consistency ratio refusal tested; exposure counts equal the script's. Offline plus live CI.
- Phase 3: November 2018 peak within the pass band using the owner's rainfall; if the data is not supplied, the phase stays open and the log says so.
- Phase 4: the three reference maps are produced by one request each and judged by the owner against the examples (hand).
- The case study is re-run at the end of each phase and its table of results is appended to the status log.

## Guard tests
None yet, because only Phase 0 exists and it is documentation plus one-off scripts (`docs/case_studies/wadi_musa_petra/`). Each phase adds `tests/test_<tool>.py` (offline known answers), `tests/test_<tool>_live.py` (real QGIS) and a ledger entry in `docs/FEATURE_LEDGER.json`.

## Rollback
Phase 0 is documents only: delete the folder and this plan. Later phases add tools; rolling back is reverting that phase's pull request (the tool count, snapshot and reference regenerate).

## Status log
- 2026-12-01: written. Phase 0 run in QGIS 4.2.2 on real data (Copernicus GLO-30, OSM, ESA WorldCover) and published in `docs/case_studies/wadi_musa_petra/`: catchment 78.68 km2 vs 79.03 km2 published (-0.4 %), 150 stream reaches (order 4), prototype susceptibility classes 32.2 / 33.1 / 25.1 / 7.0 / 2.6 % (published 13 / 24.2 / 31 / 22.5 / 9.2 %, not expected to match: no rainfall, different scoring), 181 of 1,162 OSM buildings in the high or very high class, 34 within 5 m of channel height. Findings G1 to G3 recorded above. Nothing validated against observed floods; Linux QGIS only, not run on Windows.
- 2026-12-01: owner asked whether the plan works anywhere in the world or only for Petra. Answer recorded: the tools are generic (any elevation model and coordinate system; global open data) but only one real site has been run; rainfall, weights, class breaks, curve numbers and validation points are local. Phase 1b added (two further, deliberately different sites with pass criteria set in advance); no site chosen yet, owner to pick. Not run.

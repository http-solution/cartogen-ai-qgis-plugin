# Integration audit: the Wadi Musa - Petra case study, the audit, the standard and the plan against the system as it is

Date: 2026-12-01. Requested by the owner after the first two audits: act as a professional engineer in GIS and water-infrastructure planning, self-audit every output and the case study, and make them integrated with the current implementation. The earlier audit (`AUDIT_2026-12-01.md`) tested the numbers; this one tests the **fit with the system** and found that the case study, the cartographic standard and the plan were largely a parallel track beside the plugin. Method: inventory of the registered tools, personas, task register, style and layout modules, ledger and the owner-approved programme (`docs/plans/PLAN-023`); then the whole case study re-run **through the plugin's own tools only**; then fixes. Limits: one reviewer, Linux QGIS 4.2.2 headless, nothing run on Windows, no external review.

## 1. Verdict

1. The system already contains most of the building blocks the first plan proposed as new, and an owner-approved programme (PLAN-023: R3 indices and CHIRPS, R4 terrain and flood, R7 connectors and rainfall, R8 standards and provenance) that already places the rest. My plan duplicated some, contradicted others and ignored the release rules.
2. Run through the plugin's own tools, the case study **is partly reproducible** (streams: 150 reaches, order 4; the tool's outlet reports 101.88 km2; a two-factor screening surface; a title-blocked A3 sheet) and **partly not** (the four-factor index, the 78.68 km2 headline as a tool result, class limits, uncertainty, shares). Running it also exposed four defects in the shipped tool chain, three of them in my own tools from earlier today. All four are fixed in this change with tests.
3. Several statements I made were wrong about the system (section 5).

## 2. What the system already has for this domain (inventory)

| Need | Already in the system | Where |
|---|---|---|
| Get a DEM | `fetch_dem`, `add_layer_from_path`, `load_stac_assets` | dem_tools, vector_tools, stac_load_tool |
| Basin, flow path, Rational peak flow | `delineate_watershed`, `assess_watershed_hydrology_request`, `calculate_rational_watershed_peak_flow` (refuses to invent inputs) | watershed_tools, engineering_tools |
| Streams, HAND, sub-basins, static flood footprint, cut and fill, viewshed, contours | `extract_stream_network`, `calculate_hand`, `delineate_subbasins`, `flood_footprint_bathtub`, `calculate_cut_fill`, `viewshed_analysis`, `generate_contours` | terrain_flood_tools, corridor_tools (added 2026-12-01, PR 745) |
| Weighted overlay (suitability or risk), indices, severity | `weighted_overlay_analysis` (weights normalised, inputs must already be scaled), `calculate_severity_index`, `calculate_damage_exposure_severity` | raster_tools, humanitarian tools |
| Reclassify a raster by class table | `run_allowlisted_processing_algorithm` with `native:reclassifybytable` (the raster calculator refuses `if()`) | processing allowlist |
| Exposure | `estimate_population_exposure`, `calculate_population_in_need`, `fetch_worldpop_population`, `fetch_gdacs_disaster_alerts` | analysis and hazard tools |
| Relief and ramps | `create_shaded_relief` (default BrBG), `set_raster_relief`, `apply_raster_stretch`, `output_style.style_continuous_raster` and `send_under_vectors` | raster_tools, symbology tools, output_style |
| One colour registry with colour-vision rules | `core/representation/style_profiles.py` (PALETTES, persona PROFILES: disaster_risk uses YlOrRd 5, engineering uses Greys for terrain and PuOr for cut and fill) and `colour_rules.py` (CIEDE2000 under three deficiencies; ramp neighbours at least 5, categorical at least 10); `tests/test_style_profiles.py` | representation |
| Looks and hatch | `style_looks.py` (HATCHES, index looks), `apply_land_cover_look`, `apply_engineering_look` | representation, tools |
| Layouts | `create_print_layout` (templates incl. `engineering_sheet`, A1 to A4 via page scale, title, legend model of visible layers only, scale bar, north arrow, graticule (QgsLayoutItemMapGrid, softened), inset locator map, credits from the basemap table, classification line, preparation date), `set_layout_map`, `add_overview_map`, `export_layout` (draft/web/print presets, publication gate), layout geometry and export checks | layout_*.py |
| QA and provenance | dataset status gate (INGESTED to PUBLICATION_READY, `get_dataset_status`), layer confidence (`set_layer_confidence`, used by the terrain tools), sensitivity tags, evidence folders, ledger, R8-1 provenance sidecar (planned) | models, evidence |
| Personas, tasks, guardrails | personas `engineering` and `disaster_risk` (workflows, readiness, guardrails, style profile), the task register (39.07 flood scenario, 39.10 landslide screening), smoke rows | personas/*.json, task_register.json |
| Standing decisions | disaster_risk readiness: "hydraulic simulation: out of scope, the plugin does not fake a flood model; it states exposure to a stated level"; rainfall grids "R7 (1.25.0)"; hazard brief layout "after the profile packages" | disaster_risk.json, PLAN-023 |

## 3. Collisions between my deliverables and the system, and what was done

| # | Collision | Resolution |
|---|---|---|
| D1 | `docs/cartography/palettes.json` and `tests/test_cartographic_palettes.py` duplicated the registry (same ColorBrewer ramps) with weaker maths (CIELAB dE76 against the system's CIEDE2000) | **Removed.** The sheets and the tools read `style_profiles` |
| D2 | My cut and fill look used reds and blues; the registry names PuOr (orange, purple) for the engineering profile so that neither is red or green | **Fixed**: ramps, depth colours and HAND read the registry; a test ties them to it |
| D3 | `CARTOGRAPHIC_STANDARD.md` restated two standards that already exist (`PERSONA_TOOLS_STYLING_PLAN_2026-10-04.md`, `HUMANITARIAN_CARTOGRAPHY_STANDARDS.md`) | **Rewritten as a delta**: only what is new, each item assigned to the module that would carry it |
| D4 | Plan phase "flood_susceptibility_index" as a new tool duplicated `weighted_overlay_analysis` plus `reclassifybytable`, and contradicted PLAN-023 R4-6 ("landslide-susceptibility is not a new tool: a documented task using `weighted_overlay_analysis`") | **Plan changed**: extend the overlay (class table scoring, AHP consistency, classes with limits, sensitivity) and use a documented task |
| D5 | Plan put a hydraulic solver in scope; the persona record says out of scope | **Not decided here. Owner decision D1** (section 7); the plan carries the recommended option |
| D6 | Plan's rainfall ingest duplicated R7-3 `fetch_chirps_rainfall`; land cover duplicated R7-2 and the existing WorldCover look | **Plan changed**: reuse the planned items; add only what is missing (design storm, losses, unit hydrograph) |
| D7 | Plan's "provenance in layer metadata" duplicated the dataset status gate, layer confidence and R8-1's sidecar | **Plan changed**: reuse |
| D8 | Standard claimed the layout engine lacks a graticule and a key map | **Wrong**: both exist (graticule, inset locator, `add_overview_map`); corrected |
| D9 | `disaster_risk.json` readiness said the flood footprint and landslide screening were "not built" although the tools and tasks exist and its own workflow `drr.flood_scenario` lists them | **Fixed**; a new "not built" line records flood extent and depth for a return period |
| D10 | The plan ignored the programme rules (release order, hand rows, ledger, plan updates, the twelve touch-points of a new tool) | **Plan rewritten** with an integration checklist and release slots |

## 4. The case study run through the plugin's own tools

Tools called exactly as the agent would (registry functions, project CRS set as QGIS does on the first layer), on the same Copernicus DEM, OSM roads and buildings.

| Step | Tool | Result | Finding |
|---|---|---|---|
| Load DEM, roads, buildings | `add_layer_from_path` | worked; a two-layer GeoPackage warns which sublayer opened | none |
| Basin at the Petra outlet | `delineate_watershed` (radius 12 km) | **101.88 km2**, longest path 19.7 km, drop 1,084 m. Default window gave 73.85 km2 and warned of truncation | the snapped outlet sits 30 m below a confluence; before this change the reply said nothing, now: "main stem just above it drains **78.68 km2**, the other branch adds 23.2 km2" (the number in the case study) |
| Streams at 1 km2 | `extract_stream_network` | 150 reaches, 197.6 km, order 4 | identical to the script; reproducible |
| HAND | `calculate_hand` | worked | **defect (mine)**: arrived as raw grey **above all vector layers**; a layout showed a grey picture and hid the basin, streams, roads. Fixed: styled with the registry's Blues and placed under the vectors |
| Slope | `slope_analysis` | worked | **defect (existing)**: same raw grey on top. Fixed with the system's own `style_continuous_raster` |
| Score the factors | `raster_calculator` with `if()` | refused: only abs, trig, ln, log10, max, min, sqrt allowed | no conditional scoring there; the route that works is `run_allowlisted_processing_algorithm("native:reclassifybytable")`, which scored HAND and slope in one call each; the persona workflows do not say so |
| Combine | `weighted_overlay_analysis` | worked with two factors; output a continuous viridis surface | cannot reproduce my four-factor index: no tool found that outputs a flow-accumulation raster, a curve-number raster from land cover or a distance-to-channel raster (not tested: GRASS or SAGA algorithms in the allowlist may offer accumulation); no classes, limits or shares |
| Sheet | `create_print_layout(template="engineering_sheet", title_block=...)`, `set_layout_map`, `export_layout` | PDF and PNG written; title block (project, datum, units, revision, drawn by, sheet), sources, standing "AI-generated" and non-endorsement lines, note on survey grade all printed | in this headless run the legend listed one layer (the outlet), the info row read "Scale unavailable" and the inset was blank: the legend and scale are built before the map extent exists headless. **Not shown to be a product fault**; to be checked in a live QGIS session (Phase 1 hand row) |
| Exit | | segmentation fault at interpreter exit | the known headless exit crash recorded in CLAUDE.md |

Reading: the plugin can already produce an honest, titled screening sheet from a real DEM in about ten calls. It cannot yet produce a classified susceptibility map with legend limits, uncertainty, or anything for a return period; and the chain had three defects that made its maps unreadable.

## 5. Statements of mine that were wrong about the system

| Statement | Truth |
|---|---|
| "The plugin's layout engine does not produce a graticule or a key map" | It does (graticule, inset locator, `add_overview_map`) |
| "Phase 5: build a flood_susceptibility_index tool" | `weighted_overlay_analysis` plus `reclassifybytable` exist; PLAN-023 R4-6 says not a new tool |
| "Hydraulics is optional / in scope, Phase 3 solver" | Recorded decision: out of scope; options in section 7 |
| "Provenance in layer metadata (new)" | Status gate, confidence, evidence and the R8-1 sidecar exist or are planned |
| "A new colour registry with a colour test" | One exists, with stricter maths |
| "`calculate_hand` is finished" (merged earlier today) | It worked numerically but arrived unreadable on top of the map |
| The disaster_risk persona says the flood footprint is not built | It is; the record was stale |
| The case study "reproduces" the catchment | Only my script gives 78.68 as a headline; the tool's reply is 101.88 with the junction now explained |

## 6. Fixes made in this change (each with a test)

1. `delineate_watershed` reports confluences at, above and below the outlet (`watershed_delineation.outlet_position_check`, warnings in `watershed_tools`); real-data reply quoted above. Tests: `tests/test_watershed_outlet_check.py` (synthetic Y-junction with known branch sizes; hillside cells are not tributaries). Ledger: `watershed-outlet-confluence-check`.
2. `calculate_hand`, `calculate_cut_fill`, the flood depth raster and `slope_analysis` arrive styled and under the vector layers. Live tests in `tests/test_terrain_flood_tools_live.py` and `tests/test_output_style_live.py`; 15 terrain live tests pass in real QGIS 4.2.2. Ledger: `hand-height-above-drainage`, `slope-result-styled-under-vectors`.
3. Engineering colours come from `style_profiles` (cut orange, fill purple, HAND and depth Blues); offline test ties them. Ledger: `engineering-look-cut-fill-hand`.
4. Duplicate palette registry and test removed; the redrawn A3 sheets draw only from the registry (YlOrRd, Blues, Greys).
5. `disaster_risk` readiness corrected; `docs/PERSONA_CATALOGUE.md` regenerated.
6. The cartographic standard rewritten as a delta; PLAN-075 rewritten as a delta on PLAN-023.

## 7. Decisions for the owner

- **D1 hydraulics.** (A, recommended) The plugin never simulates; it imports results from HEC-RAS or HEC-HMS (depth grids, hydrographs) that an engineer runs, maps, classes, checks and presents them, and exports the DEM, cross sections and roughness for the engineer. Consistent with "does not fake a flood model". (B) Build a 1-D standard-step solver inside the plugin: reverses the recorded decision, needs an engineer to validate it, and is the larger job. The benchmark study itself used HEC-RAS.
- **D2 release slot.** Recommend: the foundations (outlet check, styling, registry) ship in the next release candidate before 1.20 stable; rainfall, design flood and scenario hazard follow as PLAN-023 packages after the R4 hand rows return (the programme's own order rule).
- **D3 data.** Ministry rainfall, 2018 high-water marks and incident points, the UAV DEM: only the owner can request them.
- **D4 reviewer.** An external engineer or university partner before any output leaves the project.

## 8. Register of the outputs of this thread

| Output | Status after this audit |
|---|---|
| Engineering tools merged in PR 745 | Numbers verified on synthetic terrain and Linux QGIS; three presentation defects found and fixed here; never run on a real site by an engineer |
| `CASE_STUDY.md`, results.json | Facts correct; headline wording corrected; scripts are secondary to the plugin-only run (section 4) |
| `AUDIT_2026-12-01.md` (numbers audit) | Findings stand (outlet sensitivity, DEM RMS 6.8 m, class sensitivity); its cartography addendum had wrong gap statements, corrected here |
| `CARTOGRAPHIC_STANDARD.md` | Rewritten as a delta |
| `palettes.json`, `test_cartographic_palettes.py` | Removed (duplicates) |
| `v2_sheet1..3` (PNG, PDF) | Target look, drawn by a script from the registry; not produced by the plugin |
| `map1..4` | Superseded first drafts, kept for the record |
| `PLAN-075` | Rewritten as a delta on PLAN-023 |
| Chat claims about styling and the layout engine | Corrected in section 5 |

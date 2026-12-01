# Cartographic standard for flood and watershed sheets: delta against the existing standards (draft 2, 2026-12-01)

This replaces draft 1. Draft 1 restated two standards that already exist and added a duplicate palette registry. The system's cartography rules live in `docs/PERSONA_TOOLS_STYLING_PLAN_2026-10-04.md` (layers L0 global rules, L1 role defaults, L2 persona profiles), `docs/HUMANITARIAN_CARTOGRAPHY_STANDARDS.md`, `src/cartogen_ai/core/representation/` (`style_profiles.py` palettes and profiles, `colour_rules.py` colour-vision maths, `style_looks.py` looks and hatch) and `tests/test_style_profiles.py`. Read those first. This page lists only what the Wadi Musa case study found missing, and which existing module should carry each item. Nothing here is built unless it says so.

## 1. Already covered by the system (do not redo)

Palettes and the colour-vision rule (CIEDE2000, three deficiencies; ramp neighbours at least 5, categorical at least 10); persona profiles (disaster_risk: YlOrRd 5 for hazard intensity with "the legend carries the scenario name and assumptions"; engineering: Greys for terrain, PuOr for cut and fill); typography and panels, a legend of visible layers only, scale bar, north arrow, graticule (softened), inset locator map, credits taken from the basemap table, classification line, preparation date (`layout_style.py`, `layout_tools.py`); A1 to A4 pages (`layout_page_scale.py`); layout geometry checks and export checks with a publication gate (`layout_geometry_checks.py`, `layout_export_checks.py`); the `engineering_sheet` title block that never guesses a datum; a brush-pattern hatch registry (`style_looks.HATCHES`); output rasters arrive in an ordered ramp under the vectors (`output_style.py`).

## 2. What the case study found missing (the delta)

| ID | Gap | Evidence | Carried by (not built unless stated) |
|---|---|---|---|
| X1 | A continuous surface cannot be turned into N named classes with limits: the plugin draws a viridis stretch, and a reader cannot say what "high" means | plugin-only run, `weighted_overlay` | a class-table step (reclassify to classes, legend labels from the limits), reusing `native:reclassifybytable` and `style_looks.index_class_labels`; palette from the persona profile |
| X2 | Legend does not give the share of the study area in each class | worked example `v2_sheet1` | `layout_style` legend, area shares computed from the class raster |
| X3 | No look for uncertainty: where two elevation models or two weight sets disagree | audit: kappa 0.67 between DEMs, 9 % to 58 % high across weights | a hatch entry in `style_looks.HATCHES` ("uncertain") and a layer produced by the analysis; the sheet legend names why |
| X4 | Break method not stated; natural breaks make maps of different places or scenarios incomparable | audit | rule: hazard by return period uses fixed physical thresholds (for example depth 0.5, 1.5, 2.5 m, already the flood tool's edges); natural breaks only for a labelled relative index; a check in `layout_export_checks` |
| X5 | A sheet can say "hazard" with no return period | audit | rule and check: a title or legend containing "hazard" needs a scenario or return period; otherwise "relative susceptibility" (persona guardrail text exists: "A scenario is not a forecast") |
| X6 | Depth classes finer than the elevation data's error | two 30 m DEMs differ by 6.8 m RMS | rule in the flood tools: refuse or flag classes below the stated vertical error (Phase 1) |
| X7 | The sheet does not carry vertical datum and the DEM's nature (surface model) beyond the title block text | plugin-only run printed the datum the caller typed | take it from the DEM's own metadata where it exists and say "surface model" |
| X8 | `create_shaded_relief` defaults to BrBG (a diverging ramp) for elevation; the engineering profile says Greys under hillshade; a third convention is in use | code read | owner decision whether elevation tints are allowed; if so, add one tested tint to the registry (draft 1's tint failed a lightness-order check before it was fixed) |
| X9 | Default colour of a freshly loaded vector layer (the OSM roads came up magenta) | plugin-only run | existing behaviour of layer loading; a calm default for context layers (roads, buildings) in the engineering and disaster_risk profiles |
| X10 | Legend and scale text are built before the map extent exists in a headless layout; whether it happens in a live session is unknown | plugin-only run | live hand check, then fix order if confirmed |
| X11 | Output is vector PDF and PNG; no CMYK, no PDF/A | | not planned; a print shop's request decides |

## 3. Checklist (additions to the existing export checks)

- [ ] Palette from `style_profiles` (the registry's test passes)
- [ ] Class limits with units in the legend; shares of area given for classed rasters (X1, X2)
- [ ] Break method stated; fixed thresholds if the map will be compared (X4)
- [ ] Scenario or "no return period" on the title and in the title block; "hazard" refused without one (X5)
- [ ] Uncertainty drawn or its absence stated with the reason (X3)
- [ ] Depth classes not finer than the data's error (X6)
- [ ] Datum and the DEM's nature on the sheet (X7)

## 4. Worked example

`docs/case_studies/wadi_musa_petra/v2_sheet1..3` (PNG and PDF): drawn by a matplotlib script from the registry (YlOrRd for susceptibility, Blues for the stage scenario, Greys under hillshade), with class limits and shares, hatching where two elevation models disagree, graticule, scale ratio, key map, title block and a disclaimer box. They are a **target look**, not plugin output. `plugin_only_sheet.png` is what the plugin's own tools produce today from the same data (headless).

## 5. Limits

No cartographer has reviewed this. The sheets were not produced by the plugin layout engine, not tested on Windows, and use hillshade where the reference examples use satellite imagery (Sentinel-2 through `load_stac_assets` is the open route).

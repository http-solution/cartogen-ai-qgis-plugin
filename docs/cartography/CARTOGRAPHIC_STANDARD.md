# Cartographic standard for Cartogen AI map output (draft 1, 2026-12-01)

Why this exists: the owner pointed out, after the first case study and its audit, that neither said anything about map styling, colour codes or how the data is shown, and that the maps were "still not professional enough". That was a real gap: a hazard map is read by people who decide things from its colours, so the colours, the legend, the scale and what the map admits it does not know are part of its correctness, not decoration.
This page is the specification. `palettes.json` is the machine-readable colour registry, `tests/test_cartographic_palettes.py` checks it, and the three `v2_sheet*` files in `docs/case_studies/wadi_musa_petra/` are the worked example. **Status: specification plus a worked example drawn by a script (matplotlib). The plugin's own layout engine does not produce these sheets yet (section 7).**

## 1. What was wrong with the first maps (cartographic audit)

| # | Fault in the first versions (`map1` to `map4`) | Why it matters |
|---|---|---|
| C1 | Class colours ran cyan, blue, yellow, red. Lightness is not in class order (yellow is lighter than the class below it), measured with CIELAB | The order cannot be read in greyscale print or by colour-blind readers; "very low" was nearly white on a grey base |
| C2 | The legend gave class names only, no value ranges, no share of area | A reader cannot tell what "high" means or how much of the area is in it |
| C3 | Natural-break classes with no statement that the breaks move with the data | Maps of two sites or two scenarios cannot be compared; the classes mean something different each time |
| C4 | Stage map showed depth classes below 0.5 m | Finer than the elevation data's error (two models differ by 6.8 m RMS), false precision |
| C5 | No uncertainty shown anywhere | The audit showed classes change with the elevation model (kappa 0.67) and the weights |
| C6 | Legend inside the map, over the data; scale bar without a ratio; north arrow free-floating | Hides data; a ratio is needed to measure; the ratio is only valid at a stated paper size |
| C7 | No graticule or coordinate labels beyond a few ticks; no CRS, datum or date on the sheet | A map without its coordinate system cannot be put back into a GIS or checked |
| C8 | Roads and buildings drawn with one thin colour on a busy raster; stream width constant | Linework lost on the raster; stream order not readable |
| C9 | No title block, no "prepared by / reviewed by", no status, no scenario line, no disclaimer on the sheet | Map can leave the project looking authoritative |
| C10 | Fonts and sizes ad hoc; labels without halos | Place names unreadable over classes |
| C11 | Elevation drawn with a rainbow-like diverging ramp (blue to red) | Elevation is ordered, not diverging; hue order is not perceived as lightness order |
| C12 | Output PNG only, 125 dpi | No vector PDF, not print resolution |

## 2. Colour registry (`palettes.json`)

| Use | Palette | Hex, low to high | Source | Checks (adjacent classes, CIELAB dE76; "cvd" = worst of protan, deutan, tritan) |
|---|---|---|---|---|
| Relative susceptibility or hazard class (5, ordered) | `susceptibility_5` | #ffffb2 #fecc5c #fd8d3c #f03b20 #bd0026 | ColorBrewer YlOrRd 5 | lightness monotonic; dE 24.5 normal, 13.1 cvd (limit 12) |
| Flood depth classes (4) | `depth_4` | #bdd7e7 #6baed6 #3182bd #08519c | ColorBrewer Blues, lightest step dropped | monotonic; dE 20.4 normal, 14.9 cvd (limit 12) |
| Elevation tint under hillshade (7) | `elevation_hypsometric_7` | #eaf1dc #d2e2b4 #dcd48e #d9bd83 #c09a6c #a37b5a #85604d | custom hypsometric | monotonic; dE 11.7 normal, 6.2 cvd (limit 6: read by lightness under hillshade, not class by class) |
| Cut and fill (7, diverging, centred on zero) | `cut_fill_diverging_7` | #2166ac #67a9cf #d1e5f0 #f7f7f7 #fddbc7 #ef8a62 #b2182b | ColorBrewer RdBu 7 | lightness peaks at the centre; dE 11.5 normal, 9.4 cvd (limit 9) |
| Fixed features | stream #1f5fa8; catchment outline #262626 with a white halo; building fill #7a7a7a, outline #444444; road white with #9a9a9a casing; labels #1a1a1a | | | |

The cyan-blue-yellow-red ramp of your third reference example is a common hazard-map convention. It fails check C1, so it is not in the registry. If a client requires that look, it may be offered as a named "reference look" that prints a note on the sheet that class order is not carried by lightness; it is never the default.

## 3. How the data is shown (rules)

1. **Ordered data gets a sequential ramp, light for low, dark or saturated for high; diverging ramps only for data with a meaningful centre (cut and fill, anomalies).** No rainbow ramps.
2. **At most five classes for a susceptibility or hazard map, four for depth.** More classes than the data's reliability supports is false precision.
3. **Class limits are printed in the legend with units, plus the share of the study area in each class.** Names alone ("high") are not enough.
4. **Break method is stated on the sheet.** Hazard by return period uses fixed physical thresholds (for example depth 0.5, 1.5, 2.5 m), because statistical breaks (natural breaks, quantiles) change with the data and make maps of different sites or scenarios non-comparable. Natural breaks are allowed only for a relative index of one place and are labelled so.
5. **Uncertainty is part of the map.** Where the result differs between elevation models, weights or ensemble members, the area is hatched and the legend says why; where two inputs disagree on depth by more than the depth shown, depth is not drawn (sheet 2 shows the area inundated in both models solid and in one model only hatched).
6. **A map states what it is: scenario and return period, or "relative screening, no return period".** The word hazard is not used without a return period (PLAN-075).
7. **Base map is quiet.** Light greyscale hillshade; the area outside the study catchment is veiled 55 % white; classes are drawn at 90 % opacity so the ramp keeps its true colours; the hillshade is a neutral grey so it cannot be mistaken for a data class.
8. **Linework carries information.** Streams drawn thicker with Strahler order; roads with a casing so they stay visible over any class; catchment boundary with a white halo; buildings in a neutral grey with an outline.
9. **Labels have a halo and a hierarchy:** places in bold, no more than the places that orient the reader; consistent sans-serif; nothing below 6 pt at A3.

## 4. Sheet layout (A3 landscape worked example)

Title and subtitle (what, where, scenario) above a rule; map frame about two thirds of the sheet, with a neatline, a dashed graticule every 1 km (2 km on the catchment sheet) and coordinate labels on all four sides; north arrow; alternating scale bar with ratio and the statement that the ratio holds at A3 and 100 %; right-hand panel with the legend (ranges, shares, hatch), map-features legend, key map showing the sheet extent, a red disclaimer box ("DRAFT ... a licensed engineer must review before any use"), and a data-and-method note with every source, licence and the factors and weights used; title block along the bottom: project, sheet, scenario, CRS and vertical datum, scale, date, prepared by, reviewed by ("not reviewed" until someone has).
Delivered as vector PDF plus PNG at 130 dpi (screen). Not done: 300 dpi print PNG, CMYK conversion for a print shop, PDF/A.

## 5. Cartographic QA checklist (run before any sheet leaves the project)

- [ ] Palette comes from the registry and passes `tests/test_cartographic_palettes.py` (automatic)
- [ ] Legend shows class limits, units and area share; hatch explained
- [ ] Break method named; fixed thresholds used if the map will be compared with another
- [ ] Scenario or "no return period" in the title and the title block; no "hazard" without one
- [ ] Uncertainty shown or its absence stated with the reason
- [ ] CRS, vertical datum, scale ratio with its paper size, date, sources and licences on the sheet
- [ ] North arrow, scale bar, graticule labelled
- [ ] Checked in greyscale and in a colour-vision-deficiency simulation (automatic for the palette; by eye for the sheet)
- [ ] Labels readable over every class; nothing under 6 pt at A3
- [ ] Prepared / reviewed fields true ("not reviewed" if nobody did)

## 6. Findings from drawing the worked example

- The honest sheet is less impressive than the first one: the hatching shows how much of the susceptibility map depends on the elevation model, and the stage map shows that only 2.0 km2 of 3.6 km2 is inundated in both models. That is the point of the rules above.
- 30 m cells show as visible blocks at 1:23,000. A professional product at that scale needs a finer DEM (the 0.5 m UAV model for the Siq) rather than smoothing.
- OSM buildings are plainly incomplete over parts of the town; the legend says so.

## 7. What is not done (stated plainly)

1. These sheets were made by a matplotlib script (`render_sheets_v2.py`), **not by the plugin**. The plugin's layout and style code (`layout_style.py`, `layout_tools.py`, `engineering_sheet`, `apply_engineering_look`) does not yet read `palettes.json`, build legends with class limits and area shares, draw hatching for uncertainty, produce a graticule or a key map, or fill a title block like this. Existing engineering styles already use ColorBrewer Blues and RdBu ramps (`DEPTH_COLOURS`, the cut/fill and HAND ramps in `terrain_flood_tools.py`), so alignment there is small; hazard and susceptibility classes have no style at all.
2. Not tested in the QGIS layout engine, on Windows fonts, or with a real basemap (Sentinel-2 or the user's imagery). The reference examples show satellite or aerial imagery under the data; mine show hillshade.
3. No external cartographer or engineer has reviewed this standard.
4. Palette checks use CIELAB dE76 and a published colour-vision simulation; they are screening checks, not a substitute for testing with colour-blind readers.

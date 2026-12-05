# Does the watershed tool work anywhere? A check against USGS's own published areas (2026-12-04)

**Why.** The flood and watershed tools had been built and tuned on one case-study site. The owner's rule is that nothing in them may be site-specific. This study tests that on six sites the tool was never tuned on, against numbers someone else published.

**Method (fixed before any run; see `hydrology_portability_sites_2026-12-04.json`, committed first).** For each of six states with very different terrain and climate (NC humid hills, IA flat plains, AZ arid, CO mountains, WA maritime, TX subhumid): the active USGS stream gauge with a published drainage area of 10 to 80 square miles closest to 40 square miles. The plugin's own `fetch_dem` and `delineate_watershed` ran inside real QGIS 4.2.2 with default settings, on the Copernicus 30 m DEM, with the same DEM radius (30 km) at every site and no per-site tuning. **Pass band: computed area within 10 percent of the published area.** The script is `tools/hydrology_portability.py`; the results are in this folder.

## Run 1: the tool as it was (before any change). 0 of 6 pass.
| Site | State | Published km2 | Result |
|---|---|---|---|
| 03441000 | NC | 104.6 | refused: the default window exceeds the tool's own cell limit |
| 05388310 | IA | 112.9 | refused: same |
| 09502900 | AZ | 105.9 | ran, 60.5 km2 (-43 percent), cut off |
| 402114105350101 | CO | 103.1 | refused: same |
| 12025700 | WA | 103.6 | refused: same |
| 08065925 | TX | 104.4 | ran, 44.5 km2 (-57 percent), **no warning at all** |

**Causes found.** The delineation itself (D8 on a priority-flood-filled DEM) is sound: on larger windows the areas converge to the published values. What failed was the fixed window: too small for a basin of 100 km2, refused by the cell budget at 8 km, and the "basin touches the window edge" test missed the Texas case, because cells near the edge drain out of the window instead of touching it.

## Run 2: after the window was made to grow until the basin closes. 5 of 6 pass.
| Site | State | Published km2 | Computed km2 | Error | Basin closed | Verdict |
|---|---|---|---|---|---|---|
| 03441000 | NC | 104.64 | 104.60 | 0.0 percent | yes | pass |
| 05388310 | IA | 112.92 | 113.72 | +0.7 percent | yes | pass |
| 402114105350101 | CO | 103.08 | 105.51 | +2.4 percent | yes | pass |
| 12025700 | WA | 103.60 | 102.97 | -0.6 percent | yes | pass |
| 08065925 | TX | 104.38 | 102.45 | -1.9 percent | yes | pass |
| 09502900 | AZ | 105.93 | 562.77 | +431 percent | **no** | flagged |

**The change.** The window starts at 8 km and grows (12, 18, 27, 40 km) until two things hold: the basin does not touch the window edge AND the next larger window gives the same area within 2 percent. When the cell budget is exceeded the DEM is averaged to coarser cells, never coarser than 120 m, and the reply says so (the passing sites were analysed at 63 to 123 m cells). The reply now reports the window used, the resolution and whether the basin closed.

## Blind holdout and run 3: twelve sites, the final tool. 10 of 12 pass.
After run 2 a second, different set of six sites was fixed (`hydrology_portability_holdout_sites_2026-12-04.json`, committed before it was run: new states GA, VT, OR, NM, MT, KY and a smaller target size of 25 sq mi). Its first run found two real faults the six first sites did not show, and both were fixed in the tool (not per site): (1) a window that used up the whole DEM was called closed even when its area had still changed; (2) each coarser window re-snapped the caller's coordinate from scratch, so the outlet stepped onto a side cell (Montana: 41, 0.05, 0.04, 0.7, 77 km2 across windows). A later window now starts from the outlet the previous one found (nearest main-channel cell within the caller's snap distance, searched up to four times further out until it drains at least half the previous area). Run 3 is all twelve sites with that final code (`hydrology_portability_run3_2026-12-04.json`).

| Site | State | Published km2 | Computed km2 | Error | Basin closed | Verdict |
|---|---|---|---|---|---|---|
| 03441000 | NC | 104.64 | 104.54 | -0.1 percent | yes | pass |
| 05388310 | IA | 112.92 | 113.72 | +0.7 percent | yes | pass |
| 402114105350101 | CO | 103.08 | 105.52 | +2.4 percent | yes | pass |
| 12025700 | WA | 103.60 | 102.97 | -0.6 percent | yes | pass |
| 08065925 | TX | 104.38 | 102.45 | -1.9 percent | yes | pass |
| 09502900 | AZ | 105.93 | 563.31 | +431.8 percent | **no** | flagged |
| 02392950 | GA | 66.04 | 64.96 | -1.6 percent | yes | pass |
| 01150900 | VT | 60.61 | 55.78 | -8.0 percent | yes | pass |
| 14200100 | OR | 64.75 | 65.04 | +0.4 percent | yes | pass |
| 08252500 | NM | 65.01 | 65.24 | +0.3 percent | yes | pass |
| 03293500 | KY | 64.23 | 65.15 | +1.4 percent | yes | pass |
| 12323840 | MT | 68.63 | 76.92 | **+12.1 percent** | yes | **fail** |

**Montana is a real miss and is left as one.** The basin closes (the area is stable at 76 to 78 km2 over the last three windows) but is 12 percent over USGS's number. A stable wrong answer is the worst kind for a size check, so it is recorded as a fail, not explained away; the cause is only partly established. Probe on the same DEM (2026-12-05): the area moves by about 5 percent with nothing but the block alignment of the averaged cells (74.5 to 82.1 km2 over four alignments at 43 to 123 m cells), so a 10 percent band is close to the noise of the coarse analysis for a basin this size; at the finest cells that fit (43 m) it is still 74.5 km2, +8.6 percent, so resolution alone does not explain the gap. What remains open is the surface model (Copernicus shows canopy, not ground) or a difference in USGS's own figure (diversions, non-contributing area). Vermont passes at -8.0, closer to the band edge than the rest; both are on 86 to 123 m cells.

**Honest reading.** The tool never tuned on these sites gets the area within 10 percent at 10 of 12, within 2.4 percent at 9. Two are not good: one refused (never closes, flat terrain, flagged so no peak flow is computed), one wrong and not flagged (Montana). The third batch of sites, if any, must be chosen by the same rule before it is run.

## Third blind set: six more states, larger basins (2026-12-05). 5 of 6 within the band, 3 of the 5 not confirmed whole.
Fixed before the run (`hydrology_portability_third_sites_2026-12-05.json`, committed first as 6ef4b595): states PA, WI, CA, OK, ME, UT, the same rule with a larger target of 55 sq mi (about 140 km2), so the tool is tested on bigger basins than before. The tool is exactly the one merged in the previous change; nothing was adjusted after seeing these sites. Results are in `hydrology_portability_run4_third_2026-12-05.json`.

| Site | State | Published km2 | Computed km2 | Error | Basin closed | Verdict |
|---|---|---|---|---|---|---|
| 01480617 | PA | 142.45 | 117.90 | **-17.2 percent** | yes | **fail** |
| 04073468 | WI | 138.56 | 144.62 | +4.4 percent | **no** | pass |
| 10336610 | CA | 142.19 | 139.57 | -1.8 percent | yes | pass |
| 07191322 | OK | 147.99 | 145.79 | -1.5 percent | yes | pass |
| 01030350 | ME | 126.65 | 128.05 | +1.1 percent | **no** | pass |
| 10133800 | UT | 148.15 | 143.33 | -3.3 percent | **no** | pass |

**Honest reading.** Only two of the six (CA, OK) are both inside the band and confirmed whole. WI, ME and UT land inside the band but the tool did not confirm the basin whole (the area still changed between the last windows: ME went 103, 11, 128 km2 across windows, so the carried outlet still jumps on that site), and it says so and refuses to go on to a peak flow; the pre-set rule counts them as passes because the area is within 10 percent, and that is a lucky result, not a confirmed one. **Pennsylvania is a closed basin 17 percent too small** (the outlet was moved 322 m onto the derived channel; the gauge may sit on a tributary or the surface model may be cutting the divide); it is recorded as a miss and not explained away.

## All eighteen sites
Within the 10 percent band: 15 of 18 (the first twelve: 10; the third set: 5). Of the 15, three are not confirmed whole. Closed and wrong: Montana (+12.1) and Pennsylvania (-17.2). Flagged: Arizona. Where the tool says a basin is confirmed whole it has been right within 10 percent at 12 of 14 sites; the two closed misses are the weak spot, and the method's error on a closed basin is wider than the first two sets suggested.

## What is NOT solved
- **Arizona (Del Rio Springs): flagged, not solved.** The basin never closed up to 40 km (area still growing: 76, 336, 517, 563 km2). It is a flat, spring-fed valley where D8 on a surface model is known to fail; USGS's 105.9 km2 may also be a contributing area that excludes ground that does not drain to the gauge. The tool did not give a silent wrong answer: it says the basin is NOT confirmed whole, and it now refuses to send such a basin on to a peak-flow calculation. The number it returns is not usable.
- **Flat and internally drained ground in general** is the weak case of this method.
- **Eighteen sites, one country.** All are USGS gauges in the United States because that is where an independent published area is easy to get. Outside it, this has not been tested; the Copernicus DEM and the method are global, but only US sites have been checked here.
- **Size only.** This checks the basin area. It says nothing about discharge, stage or flood depth: the hydraulic model (`calculate_water_surface_profile`) has not been validated against HEC-RAS or a gauge, and a surface model such as Copernicus GLO-30 shows the water surface, not the channel bed, so in-bank hydraulics cannot come from it.
- **Resolution cost.** Larger basins are analysed on coarser cells (about 60 to 120 m). The five passes were within 2.4 percent at that resolution, but the boundary and the flow path are less precise, and the reply says so.

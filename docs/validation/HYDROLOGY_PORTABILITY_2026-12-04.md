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

## Why the two closed misses (Montana +12.1, Pennsylvania -17.2): investigated 2026-12-05
USGS's own basin outlines for the two gauges (NLDI service, `nldi_basin_*.json` in this folder; areas 69.1 and 143.2 km2, within 1 percent of the published figures) were laid over the tool's basins, and the outlet was moved along the channel and the resolution changed, on the same Copernicus DEM, to see what moves the answer.

**Montana (published 68.6).** The shapes agree well (overlap 0.84 of the union; the tool adds 10 km2 that USGS leaves out, misses 2 km2). The answer is **not** mainly a resolution effect and not an outlet error: at the DEM's own 21 m cells with a window large enough to hold the basin it is 74.0 km2 (+7.8 percent), at 43 m 74.5, and the 86 m cells the cell budget forces add another 2 to 3 percent (76.9, and about 5 percent of alignment noise between 74.5 and 82). So about 8 of the 12 points are a real difference between this DEM's flow paths and USGS's outline (NHDPlus uses a burned-in stream network and a different elevation model); the rest is the coarsening the cell limit forces. The gauge coordinate lies 270 to 520 m from the DEM's own channel in a wide valley floor, which is why the outlet had to be moved.

**Pennsylvania (published 142.45).** The overlap with USGS's outline is poor (0.53 at the tool's result, 0.80 at best) and **the area is unstable with resolution and alignment**: 105.7 to 106.6 km2 at the DEM's own 24 m cells (the same in 12, 16 and 20 km windows, so this is the converged native answer, 25 percent low), but 117.9 at 71 m cells, 119.7 and 169.6 at 47 m cells that differ only in where the window starts. The tool's own result (117.9) is therefore not a trustworthy near-miss: it was nearer the truth than the native answer by chance. The basin has about 53 km2 of USGS's outline to the north that this DEM routes to a different stream (and 28 km2 to the west that USGS does not include); at the native resolution the channel only reaches USGS's area about 3 km below the gauge. That is a flow-path difference of the kind a stream-burn from the national hydrography fixes and a bare surface model does not: an urban, quarry and pond-rich valley where culverts and ponds decide where water goes and a surface model of canopy and roofs cannot see them.

**What this means for the tool (no change made, deliberately).** Two checks were tried and discarded: an outlet-ambiguity warning (candidate outlet cells within the snap distance draining very different areas) did not fire on Pennsylvania and fired on a site that was right (New Mexico), so it explains nothing and adds noise; and no per-site correction is allowed. What the evidence supports saying to users, and the reply already says part of it: a basin is a screening number, the cell-budget coarsening can move it by a few percent to tens of percent in low-relief ground, and a published area, where one exists, should be checked. The one real fix on the table is **burning a supplied stream network into the DEM before filling** (the user or the agent supplies lines, for example from OpenStreetMap or national hydrography); it is a feature, not a tweak, and is recorded as R-16 for a decision.

## Stream burn: what supplying the real stream network does (2026-12-05)
**What was built.** `delineate_watershed` accepts a line layer (`stream_layer`) and burns it into the DEM (`burn_depth_m`, default 5 m) before the flow directions are computed, so water follows the supplied network. It is opt-in and the reply says it was used. The lines here were the USGS National Hydrography flowlines (stream/river, artificial path, canal/ditch) for each gauge, 0.6 degree box. Results: `hydrology_stream_burn_2026-12-05.json`.

**Procedure, stated so the numbers are not over-read.** The 18 gauges of sets 1 to 3 were run at 10, 5 and 3 m after their no-burn results were known. The default of 5 m was then fixed from a stated reason (about the vertical error of the Copernicus DEM, under 4 m at 90 percent), not from the best row. The fourth set (NY, TN, MN, NV, NE, VA; same rule, target 40 sq mi; frozen in commit 10cc3692 before any run) was then run once, at 5 m, as the test the default had not seen.

| 24 gauges | Within 10 percent | Of those, confirmed whole | Closed and wrong | Not confirmed whole and out of band |
|---|---|---|---|---|
| No burn | 20 | 16 | 2 (MT, PA) | 2 (AZ, MN) |
| Burn, 5 m | 20 | 18 | 4 (NM, MT, PA, NY) | 0 |

| Site | No burn | Burned, 5 m |
|---|---|---|
| Arizona (flat valley) | +431.8 percent, never closes | -4.3 percent, closes |
| Minnesota (flat peatland, fourth set) | +27.3 percent, not confirmed whole | -6.2 percent, not confirmed whole |
| Vermont | -8.0 | +0.3 |
| Utah, Maine, Wisconsin | in band, not confirmed whole | in band, confirmed whole (WI +9.1) |
| North Carolina | -0.1 (at 10 m: +15.0) | +0.1 |
| New Mexico | +0.3 | **+26.6, closed, wrong** |
| New York (fourth set) | -2.1, not confirmed whole | **-14.3, closed, wrong** |
| Pennsylvania | -17.2 | **+18.0**, closed (overshoots instead of undershooting) |
| Montana | +12.1 | +10.2 (just outside the band) |

**Reading.** The burn does what it is for: it removes the flat-terrain failure (Arizona closes at -4.3 instead of a number that never settles) and gets basins to close, because the water is told where the channels are. It is **not a general improvement**: where the supplied network disagrees with what the DEM and the real ground do (NM, NY, PA), the burn can turn a result that happened to be right into a confident wrong one, and a basin that closes is no longer evidence that it is right. The depth matters (10 m made North Carolina +15 percent; 3 and 5 m did not), the network matters (this run burned every NHD stream, canal and artificial path), and a stream network is only as good as its source. The tool therefore keeps the burn opt-in, says in the reply that the basin follows the supplied lines, and the guidance is: use it where the DEM alone fails (flat, pond-rich or urban ground) or a published area disagrees; compare with and without when a published area exists; never read "closed" as "correct" when lines were burned. Only US lines were tried.

## What is NOT solved
- **Arizona (Del Rio Springs): flagged, not solved.** The basin never closed up to 40 km (area still growing: 76, 336, 517, 563 km2). It is a flat, spring-fed valley where D8 on a surface model is known to fail; USGS's 105.9 km2 may also be a contributing area that excludes ground that does not drain to the gauge. The tool did not give a silent wrong answer: it says the basin is NOT confirmed whole, and it now refuses to send such a basin on to a peak-flow calculation. The number it returns is not usable.
- **Flat and internally drained ground in general** is the weak case of this method.
- **Eighteen sites, one country.** All are USGS gauges in the United States because that is where an independent published area is easy to get. Outside it, this has not been tested; the Copernicus DEM and the method are global, but only US sites have been checked here.
- **Size only.** This checks the basin area. It says nothing about discharge, stage or flood depth: the hydraulic model (`calculate_water_surface_profile`) has not been validated against HEC-RAS or a gauge, and a surface model such as Copernicus GLO-30 shows the water surface, not the channel bed, so in-bank hydraulics cannot come from it.
- **Resolution cost.** Larger basins are analysed on coarser cells (about 60 to 120 m). The five passes were within 2.4 percent at that resolution, but the boundary and the flow path are less precise, and the reply says so.

## Outside the United States (2026-12-06)

Fixed before the run (`hydrology_portability_international_sites_2026-12-06.json`, committed first): one station per Canadian province (BC, AB, ON, QC, NS, NL; Environment and Climate Change Canada, gross drainage area) and per fixed UK region (six; UK National River Flow Archive catchment area), the same band (25.9 to 207.2 km2) and target (103.6 km2) as the US study, same pass band of 10 percent, the tool exactly as merged, nothing adjusted afterwards. Results: `hydrology_portability_international_run_2026-12-06.json`.

| Station | Region | Published km2 | Computed km2 | Error | Confirmed whole | Verdict |
|---|---|---|---|---|---|---|
| 08KB006 | CA-BC | 102.6 | 107.2 | +4.5 | yes | pass |
| 07BA003 | CA-AB | 104.5 | 101.7 | -2.7 | yes | pass |
| 02FD003 | CA-ON | 103.1 | 179.1 | +73.7 | yes | **fail** |
| 02PC019 | CA-QC | 101.4 | 6.6 | -93.5 | yes | **fail** |
| 01DG003 | CA-NS | 95.35 | 51.0 | -46.5 | yes | **fail** |
| 02ZK004 | CA-NL | 102.8 | 106.0 | +3.1 | yes | pass |
| 11006 | UK Scotland north | 103.4 | 100.9 | -2.4 | yes | pass |
| 84017 | UK Scotland south | 103.1 | 104.2 | +1.1 | yes | pass |
| 27076 | UK England north | 103.1 | 15.8 | -84.7 | no | flagged |
| 57004 | UK Wales west | 103.3 | 106.9 | +3.5 | yes | pass |
| 39088 | UK England midlands/east | 105.0 | 579.4 | +451.8 | yes | **fail** |
| 45008 | UK England south-west | 104.2 | 109.6 | +5.2 | yes | pass |

**Honest reading.** 7 of 12 within 10 percent (US: 15 of 18, then 20 of 24 with the burn); one flagged by the tool itself as not confirmed whole; four wrong, and **four of the five problem sites were reported as confirmed whole** (three outright misses: Ontario, Quebec, Nova Scotia, plus the English midlands site), which is the dangerous kind because the tool's own check did not catch them. The upland and hilly sites (BC, AB, NL, Scotland, Wales, south-west England) are all within 6 percent. The four misses are small, low-relief or modified catchments (a lake-shore stream in Ontario, a small Quebec stream, a Nova Scotia site, the Chess in the Chilterns/Thames edge with chalk groundwater and a canal nearby). Causes were not investigated: the stream-burn option was not tried here, because no UK or Canadian hydrography was loaded. So: the tool is credible on defined-valley terrain in these countries and unreliable on low-relief or modified ones, and a size from it needs the published area beside it wherever one exists. No tool change was made.

### The closed-and-wrong misses: diagnosis and what was changed (2026-12-06)

Diagnosis (native 30 m cells, a 12 km window around each of the 12 stations, `docs/validation/` has the site list; the per-site numbers were not kept as evidence because they are single-window and not the tool's own pipeline): at Ontario, Quebec, Nova Scotia, Newfoundland, England north and Wales, **no stream cell within 3 km of the gauge drains an area within 10 percent of the published one**. Snapping cannot find a basin the surface model does not contain, so no snap rule fixes these; at the English midlands site a right-sized cell exists 706 m away, at the Scottish sites 540 to 600 m away. The tool's problem is therefore not only which cell it snaps to: the 30 m surface model sends water differently from the real river at those places (flat land, lakes, groundwater-fed or modified channels).

What was changed: `delineate_watershed` takes an optional `reference_area_km2` (a drainage area you already know for the point). The outlet is then the stream cell within 1.5 km whose basin is within 10 percent of it; with no such cell the basin is marked **DOES NOT MATCH THE REFERENCE AREA** and no design inputs are asked for. It never runs unless the area is given, so ungauged points behave exactly as before.

Same 12 stations, run once with each station's published area as the reference (`hydrology_portability_international_reference_run_2026-12-06.json`): 8 within 10 percent, 4 flagged by the tool (Ontario: matched by the reference but the window did not close, so still unconfirmed; Quebec and Nova Scotia: flagged as not matching, not a basin to use; England north and the English midlands: not confirmed whole), **none left as a confidently wrong basin**. The 8 passes include the ones where the reference chose the outlet, so for those the area agreement is circular; only the flags are new evidence. Quebec (-93.5 percent) and Nova Scotia (+13.9) still do not produce the right basin: the tool now says so, it does not fix them. Without a known area nothing changed: closed-and-wrong basins at ungauged points are still possible, and the only defence there is to compare with any regional figure and a second source.

## The second-surface check (2026-12-06)

**The check.** `check_watershed_second_surface` repeats a basin on a second elevation model (AWS Terrain Tiles, a SRTM and national-model composite) and says DISAGREE when the two areas differ by more than 20 percent of the larger or either basin is not confirmed whole. It needs no published area. The rule and the 20 percent were fixed before the first run and never tuned.

**Study on the 36 gauges already seen** (`hydrology_two_surface_run_2026-12-06.json`, same site files as the earlier studies): flagged 7 of the 9 wrong Copernicus basins and 7 of 27 correct ones (four of those seven were already "not confirmed whole" by the tool; two are a failed second download; one real false alarm, Wales).

**Blind confirmation of the built tool** (`hydrology_second_surface_blind_sites_2026-12-06.json`, committed before the run: 27 stations at a smaller target size, 12 new US states, 9 Canadian provinces, 6 UK regions; none in an earlier study; `hydrology_second_surface_blind_run_2026-12-06.json`):

- Wrong basins (outside 10 percent of the published area): **11 of 27**. DISAGREE on **9 of the 11**. Six of those nine were already "not confirmed whole" by the tool itself (Michigan, Louisiana, Quebec, Nova Scotia, Manitoba, England north). The check's own contribution is the other three: **Illinois (-31 percent), South Carolina (-97.5) and Ontario (-48), all reported as confirmed whole**.
- Missed (AGREE while wrong): **Kansas (+18.6 percent)** and **British Columbia (+122 percent)**. Both surface models give the same wrong basin (BC: 172 and 164 km2 against 77.5 published), so a second surface cannot see it.
- Correct basins: 16, **3 flagged**: Saskatchewan (the tool had already said not confirmed whole), Alberta (second surface 22 percent larger and not closed, first basin right) and New Brunswick (second surface not confirmed whole, areas within 4.5 percent): two real false alarms.

**Across both studies, basins that were wrong while the tool called them confirmed whole:** 11 (six in the first, five in the blind run); the check catches 7 (Pennsylvania, Ontario twice, Quebec, Nova Scotia, Illinois, South Carolina) and misses 4 (Montana, English midlands, Kansas, British Columbia). So: **it catches about two in three of the confidently wrong basins, and a basin that passes it can still be wrong.** The tool states this in every reply. Nothing was tuned between the studies.

## Real national stream networks (2026-12-07)

Fixed before the run (`tools/hydrology_real_streams.py`, committed first): the 27 Canadian and UK stations of the two outside-the-US studies (`hydrology_portability_international_sites_2026-12-06.json`, and the 15 non-US ones of `hydrology_second_surface_blind_sites_2026-12-06.json`); for each, delineate_watershed on the same Copernicus DEM without lines and with the country's own hydrography burned in at the 5 m default: Ordnance Survey Open Rivers (United Kingdom) and the National Hydro Network network-linear-flow lines (Canada; the work units with the station's four-character prefix and the letter either side). Results: `hydrology_real_streams_run_2026-12-07.json`.

| | pass (within 10 percent) | flagged (wrong, tool said not confirmed whole) | closed and wrong |
|---|---|---|---|
| without lines | 16 | 5 | **6** |
| with real lines | **20** | 5 | **2** |

No basin that passed without lines failed with them. Nova Scotia's two basins went from -46 and +79 percent to +0.7 and -0.2; the English north basin from -85 percent (open) to +4; Manitoba from +10 (open) to +5. Not fixed: Ontario 02FD003 (+71 percent), British Columbia 08NM165 (+125, the case on which both elevation models agree), and the English midlands site 39088 (+453, still open, so flagged), Ontario 02HD009, Quebec 02PC019 and 02PD024 (still wrong, but now open or flagged, not confidently wrong).

**Honest reading.** This is the same 27 stations that were seen before, with the rule fixed beforehand and no per-site choice, so it shows the burn works where the DEM misroutes water, not that it works on any river. The earlier US run with National Hydrography lines was mixed (four closed-and-wrong basins against two without); here nothing got worse. The two remaining closed-and-wrong basins are Ontario 02FD003 and British Columbia 08NM165 (on which both elevation models agree); their cause is not established.

### The shipped tool on a fresh set (2026-12-07)

`fetch_national_stream_network` (Great Britain and Canada) was built from the experiment above and run exactly as shipped (radius 30 km, default 5 m burn) on **14 stations never used before** (`hydrology_national_streams_blind_sites_2026-12-07.json`, committed before the run: per Canadian province and per UK region, the station closest to 20 sq mi; `hydrology_national_streams_blind_run_2026-12-07.json`).

| | pass (within 10 percent) | flagged (wrong, tool said not confirmed whole) | closed and wrong |
|---|---|---|---|
| without lines | 9 | 2 | **3** |
| with the fetched lines | **12** | 0 | **2** |

Fixed: Quebec 02PL015 (-36 to -2 percent), Scotland south 19003 (-78 to 0), Ontario 02LB036 (-95, open, to -6). Not fixed: Manitoba 05OA801 (-29 to -16 percent, still wrong), and **England north 26013 (+158 percent) was flagged before and is closed and wrong with the lines**: the burn changed the closure test's answer without changing the wrong area, so the one warning the tool used to give was lost on that basin. Scotland north 9008 passes at -9.6 percent, on the edge of the band.

Two honest limits. (1) The first run of this study failed at all 14 stations ("stream network could not be fetched"): the shipped download checks every address with a local DNS lookup, and this sandbox's proxy resolves names itself, so the lookup cannot work here. The re-run used a plain download (`_plain_download` in `tools/hydrology_portability.py`, labelled). **The vetted download is therefore not exercised by this study**; it is exercised only on a normal machine (smoke row C39). (2) 14 stations is a small set: 12 of 14 within 10 percent is a good result and not a guarantee.

Taken with the earlier steps, the workflow that now exists for a basin outside the US is: delineate; if it is open, or there is any reason to doubt it, fetch the national stream network and delineate again with it; then check the result against a second elevation model (`check_watershed_second_surface`) and, where a gauge area is published, against `reference_area_km2`. None of them is proof.

### The England north regression and the carried outlet (2026-12-07)

**Cause.** With the national lines burned in, England north 26013 (Driffield Trout Stream, published 53.3 km2) was right at the 12 km window (50.2 km2) and then jumped to a 164 km2 neighbouring river at 18 km and stayed there; the closure rule only compares the last two windows, so a stable wrong answer reads as closed. The jump comes from how a later window re-finds the outlet: the nearest cell holding at least half of the largest accumulation in the circle, which a small gauged stream beside a larger river never satisfies.

**Change.** `snap_to_channel(..., mode="nearest_main", anchor_cells=...)`: when the carried outlet was a real channel (at least 200 cells at the new resolution), the bar is the LOWER of half the circle's largest accumulation and half the previous window's area, so a stream of the size already found is kept. When the previous result was a tiny side cell (the Montana case) or no cell reaches the anchor, the old rule applies unchanged.

**Regression rule, fixed before the run:** re-run all 77 stations of the earlier studies with the changed tool (`hydrology_carry_fix_regression_2026-12-07/`); no station that passed may stop passing, the number of closed-and-wrong basins may not rise, and England north must improve.

**Result.** 74 of 77 baselines unchanged (area within 2 percent, same verdict); three changed: Ontario 02FD003 (+74 percent closed and wrong, now -23 percent and open, so flagged), the English midlands 39088 (+452, now +542 and open, flagged) and Nova Scotia 01DD002 (+79 open, now -81 open, still flagged). **Passes 52 to 52; closed-and-wrong 14 to 12; nothing got worse.** England north with the national lines: 137.55 closed and wrong, now **50.77 km2 (-4.8 percent), closed, a pass**; without the lines it is unchanged and still flagged. On the 14 fresh stations with lines: 12 to 13 passes, closed-and-wrong 2 to 1 (Manitoba remains).

These are the same stations as before, so this shows the change did no harm and fixed the case it was made for, not that it works on every river. Two sites that were confidently wrong are now flagged rather than right: the carried outlet no longer reaches them with a wrong answer, but it does not find the right basin either.

### Snapping to the supplied line nearest the gauge: tried, not adopted (2026-12-07)

**Idea.** With the real national lines burned in, the gauged river is the nearest mapped line, but the default snap takes the highest accumulation in the circle, which is a bigger neighbouring river when one is near. `snap_to_line` moved the outlet to the NEAREST cell of the supplied line draining at least 25 cells (with the carried stream's size as a preference in later windows). The code is on the branch `line-snap-experiment`; it is not in the product.

**Rule, fixed before the run:** on the 41 Canadian and UK stations (the 12 of the first study, the 15 of the blind set, the 14 of the national-lines set), run the same tool with lines twice, snap off and on; no station that passes with lines may stop passing, and the closed-and-wrong count with lines may not rise. Results: `hydrology_line_snap_experiment_2026-12-07/`.

**Result: the rule was broken, so the change is dropped.** Passes 33 to 31; closed-and-wrong 2 to **7**. Fixed: England north 25007 (+438 to +7 percent, now a pass) and British Columbia 08NM165 (+125 to +21 percent, still wrong). Broken: Scotland north 11006 (103 km2 published, now 10.8) and 9008 (53, now 47.5, outside the band), England north 27076 (103, now 0.29), the English midlands 39088 (flagged at +452, now 94 and closed-and-wrong), Quebec 02PD024 (flagged, now closed-and-wrong at 0.21 km2). **Why it fails (cause inferred from the results, not checked cell by cell):** the nearest mapped line to a gauge is often a small tributary or a drain beside the river, and a rule of 'nearest line cell' takes it.

Not retried: a variant (for example, the nearest line cell holding at least half of the largest line cell in the circle) would be tuned on stations already seen; it needs a fresh set chosen beforehand before it can be believed.

### The line-snap variant on fresh stations: not adopted (2026-12-08)

**Variant, declared before any run.** Snap the outlet to the nearest cell of the supplied line among the MAIN line cells of the circle (those holding at least half the largest line-cell accumulation there); the first version took the nearest line cell of any size and failed (above). Code on the branch `line-snap-variant`, not in the product.

**Adoption rule, fixed before the run** (`hydrology_line_snap_variant_fresh_sites_2026-12-08.json`: 30 stations never used before, per Canadian province and UK region, at 35 and at 65 sq mi): no station that passes with the snap off may stop passing; closed-and-wrong must not rise; passes must rise by at least 2; and if adopted, the 41 earlier stations must show no pass turned fail.

**Fresh 30 (results in `hydrology_line_snap_variant_2026-12-08/`; eight stations were re-run after infrastructure failures, below):** passes 20 to 21, flagged 6 to 7, closed-and-wrong 4 to 2, nothing stopped passing. The variant fixed the English midlands 39143 (+75 to -2 percent), made Ontario 02ED007 (-95 to -11) and England north 27060 (+470 to +368) closer and flagged Quebec 02OH012 (-31 to -20). **It missed the pass-count condition by one pass.**

**The 41 earlier stations (`regression_41/`, 39 comparable; two had no result for lack of a line download):** passes 33 to 32, closed-and-wrong 2 to 4. Scotland north 9008 went from -9.6 percent (pass) to -10.4 (just outside the band) and Quebec 02PD024 from flagged to closed-and-wrong at 0.21 km2. England north 25007 (+461 to +354) and British Columbia 08NM165 (+125 to +21) improved and are still wrong.

**Verdict.** The variant fails the rule on both sets (one pass short on the fresh stations; a pass turned fail and two more closed-and-wrong basins on the earlier ones). Over all 69 comparable stations: passes 53 to 53, closed-and-wrong 6 to 6, so it moves errors around and does not reduce them. **Not adopted.** The remaining basins (Manitoba, Montana, Pennsylvania, Ontario 02FD003, the English midlands 39088, Nova Scotia 01DD002, British Columbia 08NM165, Quebec 02PC019 and 02PD024) are unchanged by this work.

**A defect found on the way, fixed.** Twelve station runs in the fresh set failed with "File is not a zip file" or a dropped connection: the national-streams download kept a download cut short in its cache and reused it on every later run. Zips are now checked before they are kept or reused, a bad cached one is deleted and fetched again, and failed downloads are retried (`national_stream_tools._cached`, tests in `test_national_stream_tools_live.py`). Eight stations were re-run after the fix; the adoption rule was not changed.

## 2026-12-09: all 36 US stations compared with USGS's own basin outlines

**What was run.** The plugin's `fetch_dem` and `delineate_watershed` on every US station from every earlier site file (36, no new selection), then each basin compared with the outline USGS publishes for the same gauge (NLDI), by overlap (intersection over union) and by how much of our basin lies inside theirs. Rules fixed before the run, in `tools/hydrology_portability.py`: right place = overlap of at least 0.8; wrong place = under half of our basin inside USGS's outline; anything else = right place, wrong extent. Diagnostic only; nothing about the delineation was changed. Evidence: `hydrology_us_outline_run_2026-12-09.json` (every row), `hydrology_outline_sites_2026-12-09.json` (the stations). One run each. The earlier area errors reproduced exactly (Montana 76.92 km2, Pennsylvania 117.90 km2), so the run is deterministic.

**Result (area verdict against overlap class):**

| Area verdict | Right place | Right place, wrong extent | Wrong place | Total |
|---|---|---|---|---|
| pass (area within 10 percent) | 26 | 1 | 0 | 27 |
| flagged (tool says the basin is not confirmed whole) | 0 | 2 | 2 | 4 |
| fail (closed and wrong by area) | 2 | 2 | 1 | 5 |

- **A passing area was almost always the right basin:** 26 of 27 passes overlap at 0.83 or better (median 0.95). One pass (New York 04245840, area -2.1 percent) overlaps only 0.77: the area was right by luck of cancelling errors, so an area pass is strong evidence, not proof.
- **All four flagged basins include two that are in the wrong place** (Arizona 09502900, 431 percent too large and 8 km off; Louisiana 07350900, 2.6 km2 against 67). The tool already says "NOT CONFIRMED WHOLE" for both, which is the intended behaviour: a wrong answer that is flagged.
- **The five failures:**
  - Kansas 06914950 (+18.6 percent) is the right basin (overlap 0.81). The tool's own warning names the cause: a confluence 96 m above the outlet; the main stem alone drains **73.64 km2, within 1 percent of USGS's 74.33**, and the other branch adds 14.39 km2. The outlet snapped to just below the junction. The correct figure is in the warning text, but it is not the headline number.
  - Montana 12323840 (+12.1 percent) is the right basin (overlap 0.84, centre 0.9 km off), a marginal miss of the 10 percent band, 13 percent of our basin outside USGS's outline.
  - Pennsylvania 01480617 (-17.2 percent) and Illinois 05530990 (-30.6 percent): right place, but only 63 and 58 percent of USGS's outline is covered, so the upstream part is cut short (cause not diagnosed here).
  - South Carolina 021473428: **closed, confidently wrong**: 1.89 km2 against 76.9, 7 km from USGS's outline (overlap 0.004). The outlet snapped 394 m onto a small channel; the tool warns "a tributary joins 102 m below the outlet: the basin grows from 1.89 to 2.93 km2" but not that the figure is implausible. This is the one case where a person could be misled, and it is a single station of 36.

**What this does and does not show.** It shows where the area-only check was blind: it cannot tell a right basin that is a little large (Kansas, Montana) from a wrong one (South Carolina). It covers US gauges only; the non-US failures (Manitoba, Ontario, English midlands, Nova Scotia, British Columbia, Quebec, England north) have no independent outline fetched yet, so they stay unchanged. It is not a fix: no delineation rule was changed. 30 m DEMs coarsened to about 100 m for the window (the 400,000-cell limit) are a likely contributor to several of these and were not tested here.

## 2026-12-09: the two fixes (R1 main-stem figure, R2 too few analysis cells), tested

**Rules, fixed in docs/plans/PLAN-077-open-audit-items.md before any change or run.** R1: when a confluence lies above the outlet the result also carries the main-stem figure as `main_stem_above_confluence`; the headline area is not changed. R2: if the window was coarsened (factor 2 or more) and the basin spans fewer than 1,000 analysis cells, `measurements_status` says UNRELIABLE and the basin is not treated as confirmed. **Adoption rule:** no passing station flagged, closed-and-wrong not rising, headline areas identical, full offline suite and live job green.

**Result on the 36 US stations** (`hydrology_us_outline_run_r1r2_2026-12-09.json`, one run): headline area identical for **36 of 36**; passes 27 to 27; flagged 4 to 5; failures 5 to 4. The one change: South Carolina 021473428 went from "fail" (closed, 1.89 km2 against 76.9) to **flagged** (UNRELIABLE: "the basin spans only about 152 of those coarsened cells"). Kansas 06914950 now carries `main_stem_above_confluence` = **73.64 km2** (published 74.33, minus 0.9 percent) beside the unchanged 88.12 km2 headline.

**Offline check of R2 on everything saved** (448 records, 107 stations, every earlier run): the rule fires on exactly five stations (021473428, 02LB036, 02PD024, 07350900, 19003), all of them wrong in the saved runs, and on **no** passing record. The smallest passing basin has 3,742 cells.

**What this does not show.** (1) The rule was suggested by South Carolina, so the five stations it flags are not an independent test; the fresh-station set is. (2) R2 stops a confident wrong answer, it does not make the answer right: South Carolina still has no basin. (3) Kansas's headline is still 88.12 km2; R1 puts the better number beside it, it does not choose for the user. (4) Pennsylvania, Illinois and Montana are unchanged. (5) Non-US basins have no independent outline, so their remaining misses are unchanged. Closed-and-wrong on the US set: 5 to 4.


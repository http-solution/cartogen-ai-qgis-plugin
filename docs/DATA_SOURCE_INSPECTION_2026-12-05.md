# Where to get trusted, real data for the map: a second inspection (2026-12-05)

**What this is.** A live check of web sources for humanitarian, security and engineering data that could be put on a QGIS map, run from this project's cloud sandbox on 2026-12-05. It starts from what the plugin already has (`data_sources.json`, the flood-study registry in `flood_study_data.py`, the HDX tools built this month) so it finds gaps, not repeats. 55 endpoints were called; the status of each is in `docs/validation/source_inspection_probe_2026-12-05.json` (statuses only, no payloads).

**What "tested" means here, so nothing is over-read.** *Tested* = the endpoint answered with real data from this sandbox today and I looked at a record. *Not verified* = it failed from the sandbox; that is not proof the service is down, because this sandbox blocks some hosts (the connection is reset), and three services the plugin already uses (Overpass, Geofabrik, GDELT) fail the same way here. Licences marked *confirm* are from my knowledge of the provider, not read from the provider's terms today: confirm each before redistributing a layer. Nothing in this document was built; it is a recommendation, and the choice of what to build is yours.

**Trust tiers used below.** **A** = the primary official source (a UN agency, a government service, the data's owner). **B** = a scientific or academic product with a published method. **C** = a model or reanalysis (estimates, not observations). **D** = media- or crowd-derived (needs a warning on the map).

---

## The short answer

| Priority | What to add | Why | Key needed | Effort |
|---|---|---|---|---|
| 1 | **OCHA HAPI** (one tool, nine themes) **BUILT 2026-12-05 as `fetch_hapi_data`; run against the live service for Sudan** | The plugin has none of it. One harmonised, source-cited feed for population, food security (IPC), who-is-working-where (3W), displacement, humanitarian needs, funding, food prices, rainfall and aggregated conflict events, by admin area, all joinable to the boundaries the plugin already loads | no (a free app name, no secret) | medium |
| 2 | **US engineering data set**: NOAA Atlas 14 rainfall (IDF), USGS NWIS live gauges, USGS NLDI basin outline, USGS NHD flowlines | Closes the loops this month's hydrology work left open: a real design storm instead of one the user types, a gauge to check discharge against (tracker R-17), USGS's own basin outline to check a delineation (R-16), and the stream lines the new burn feature needs | no | medium |
| 3 | **ESA WorldCover** and **SoilGrids** | Land cover and soil for runoff coefficients and exposure, global, 10 m and 250 m; both already listed "not built" in the flood-study registry | no | small each |
| 4 | **Copernicus Emergency Mapping activations** | Observed flood and damage extents for real events: independent ground truth | no | medium |
| 5 | **Security topic finders on HDX** (aid-worker incidents, attacks on health care, UNOSAT damage, WFP road-access constraints, border crossings) | The data is there and current (all updated in the last two weeks); the existing `load_hdx_resource` already loads it; what is missing is the search recipe and the safety wording | no | small |
| 6 | **IODA internet-outage signals** | A real, measured security signal (connectivity) that nothing in the plugin covers | no | small to medium |
| 7 | **Overture Maps** (buildings, places) | Buildings and facilities, no key; needs a check that QGIS's GDAL can read GeoParquet before anything is built | no | unknown until checked |

Needs you (not me): register a **ReliefWeb app name** (its API refuses an unregistered one, tested 403) and decide on **ACLED**, **IOM DTM**, **FEWS NET**, **OpenTopography** and **NASA FIRMS** keys. Several of these have a keyless route through HAPI or HDX (below), so a key is only worth it for what those cannot give.

---

## 1. Humanitarian

| Source | What appears on the map | Access | Trust | Tested today | In the plugin | Verdict |
|---|---|---|---|---|---|---|
| **OCHA HAPI** (hapi.humdata.org) | Choropleths and tables by admin 1/2: population by age and sex, IPC food-security phase and people in phase, operational presence by organisation and sector, IDPs, people in need, funding vs requirement, market food prices, dekadal rainfall and anomaly, conflict events and fatalities | open; free app identifier (an app name and a contact string encoded, no secret) | A (each row names its source dataset on HDX) | **yes, all 9 themes returned real Sudan records** | no | **build first** |
| **HDX CKAN** (data.humdata.org) | Anything an agency published: boundaries, facilities, flood extents | open | A to B (per dataset) | yes | yes (`search_hdx_datasets`, `load_hdx_resource`, `find_hdx_official_datasets`) | keep; add the topic finders below |
| **Copernicus EMS rapid mapping** | Flood and damage extents for an activation (EMSR code) | open products | A | yes: the activations list answers (270 activations, codes and countries) | no | **build**; product file links not yet inspected |
| **UNHCR population statistics API** | Refugees, asylum-seekers, IDPs, stateless by country of origin and asylum, by year | open | A | yes | no (only a name in a validator) | via HAPI first; direct only for the long series |
| **UNHCR border crossing points** | Points: crossings, status | open (HDX, updated 2026-12-05) | A | yes (found by search) | through `load_hdx_resource` | use as a topic finder |
| **WFP HungerMap API** | Country food-insecurity and population figures | open | A | partly: the country list answers; the sub-national path I guessed is 404 | no | optional; HAPI carries IPC and prices |
| **WHO Global Health Observatory** (OData) | Country health indicators (no geometry) | open | A | yes (indicator list) | no | low map value; later |
| **World Bank indicators API** | Country indicators (no geometry) | open | A | yes | no | low map value; later |
| **ReliefWeb** | Disaster list and reports (no coordinates) | API needs a registered app name | A | **API 403**; RSS answers | RSS only | owner: register an app name |
| **IOM DTM** | Displacement tracking | key | A | API 404/401 | no | owner decision; HAPI already carries DTM-derived IDP counts |
| **FEWS NET** | IPC-style food-security outlooks | probably registration | A | returned empty without a login | no | not verified |
| **INFORM Risk Index** | Country risk scores | web; data also on HDX | A | site answers; API path not verified | no | via HDX |
| **ThinkHazard (GFDRR)** | Hazard level by admin area | open | A | site answers; the JSON path I tried is 404 | no | not verified |
| **GDACS, NASA EONET, FIRMS, FTS, USGS earthquakes, UCDP candidates, WorldPop, geoBoundaries, OSM** | as built | | A to C | EONET and HDX answer again today | yes | keep |
| **Overture Maps** | Buildings, places (health, schools), roads, divisions as GeoParquet from a public bucket | open; release 2026-11-18.0 lists seven themes | B to C (conflated from several sources) | yes: the bucket lists | only a mention in local-data hints | check GDAL's Parquet driver first |
| **Global Human Settlement Layer** | Built-up and settlement grids | open | B | site answers, file listing times out | no | not verified |

**HAPI in one paragraph.** Every record names the HDX resource it came from, so provenance is built in. Geography is by admin code (`admin1_code`, `admin2_code`), so a HAPI result joins to the COD boundaries the plugin already fetches (`fetch_hdx_admin_boundaries`) and becomes a styled layer. Coverage differs by country and theme and the data is exactly what the source published: a tool must show the reference period and the source on every layer and say when a theme has nothing for the country. Licences are those of the underlying datasets (shown per resource): *confirm*.

## 2. Security (conflict, incidents, access, connectivity)

Scope, stated plainly: this is about **aggregated, published situational data for humanitarian planning** (where conflict is, which roads and crossings are blocked, where services were attacked, where connectivity is down). It is not about tracking people or groups, and the tools should not plot individuals.

| Source | What appears on the map | Access | Trust | Tested today | In the plugin | Verdict |
|---|---|---|---|---|---|---|
| **UCDP candidate events** | Georeferenced conflict events | open CSV download | B | the plugin's tool uses the public CSV; the token API now answers **401** | yes (`fetch_ucdp_conflict_events`) | keep (the tool does not use the token API) |
| **ACLED** | Event-level conflict data | key and login | B | web answers; API needs credentials | no | keyless aggregates exist: HAPI conflict events (events and fatalities by admin and month) and HDX "Conflict Events" country datasets (849 found); owner decides on a key for point-level data |
| **Aid Worker Security Database** | Incidents involving aid workers, by country (HDX, updated 2026-12-04) | open | A (Humanitarian Outcomes) | yes (545 related datasets) | via `load_hdx_resource` | topic finder; show at admin level by default |
| **Insecurity Insight: attacks on health care** | Incidents affecting health facilities and workers (HDX, updated 2026-11-30); WHO's Ukraine surveillance (updated 2026-12-05) | open | A | yes (1,241 related datasets) | via `load_hdx_resource` | topic finder |
| **UNOSAT damage assessments** | Damage to buildings and roads (Gaza governorates, Gaza road network, others; HDX, updated 2025-11) | open | A | yes (2,284 related datasets) | via `load_hdx_resource` | topic finder |
| **WFP road access constraints and global obstacles** | Roads and obstacles that limit access (HDX; Somalia updated 2026-11-17) | open | A | yes (212 related datasets) | via `load_hdx_resource` | topic finder |
| **Border crossing points** | Points (UNHCR global, Kenya, Iraq) | open | A | yes (1,338 related datasets) | via `load_hdx_resource` | topic finder |
| **OCHA security incidents** | Incident points | open | A | yes, but the Ukraine and South Sudan sets are from 2023 | via `load_hdx_resource` | stale: show the date |
| **IODA internet outage signals** (Georgia Tech) | Connectivity time series by country and region | open | B (measurement) | **yes: entity list and a signals query answered** | no | **build** (small); licence *confirm* |
| **GDELT** | News-derived events with coordinates | open | **D** (media reports, not verified events) | not verified: connection reset from this sandbox | named in web-research code only | only with a "media reports, unverified" label; test from a normal machine |
| **Explosive ordnance and landmine contamination** | -- | -- | -- | HDX holds only 2 related datasets (UNMAS, an IED mitigation project) | no | **gap**: no systematic open source found; say so instead of implying coverage |
| **NASA FIRMS, EONET, NWS alerts** | Fires, natural events, US weather alerts | key (FIRMS), none, none | A | EONET and NWS answer | FIRMS, EONET yes | keep |

**Rules for the security layers (proposed, for your decision).** Every layer carries its source, its date and its licence on the map and in the reply. Incident data is shown at admin level unless the user asks for points and the source allows it. Media-derived data (D) is never mixed with verified data without a visible flag. A model or a count is never described as an observation. Nothing is inferred about who did what.

## 3. Engineering (hydrology, terrain, infrastructure, hazards)

| Source | What appears on the map | Access | Trust | Tested today | In the plugin | Verdict |
|---|---|---|---|---|---|---|
| **NOAA Atlas 14** (US) | Rainfall depth by duration (5 minutes to 60 days) and return period (1 to 1,000 years) with confidence limits, for any US point | open, public domain | A | **yes: a real table returned for a Pennsylvania point** | no | **build**: removes "the user must supply the IDF" in the US for `calculate_design_flood` |
| **USGS NWIS instantaneous values** (US) | Live discharge and stage at a gauge, history on request | open | A | **yes: current discharge and stage for gauge 01480617** | no | **build**: the gauge to validate hydraulics against (R-17) |
| **USGS NLDI basin outline** (US) | USGS's own delineated basin for a gauge | open | A | **yes** (used in this month's study) | no (study only) | **build**: "compare my basin with USGS's" check (R-16) |
| **USGS NHD flowlines** (US) | The real stream network | open | A | **yes** (used in the stream-burn study) | no (study only) | **build**: feeds the new `stream_layer` option |
| **USGS 3DEP elevation** (US) | 10 m (1/3 arc-second) and, where flown, 1 m lidar DEM | open | A | answers (one 504 first, then 200) | no | better than Copernicus where it exists; build as a `fetch_dem` source |
| **ESA WorldCover 10 m** | Land cover classes | open, CC BY 4.0 *confirm* | B | **yes: tile available, 46 MB** | no (listed not built) | **build**: runoff coefficient and exposure |
| **SoilGrids** (ISRIC) | Soil properties by depth at 250 m | open, CC BY 4.0 *confirm* | B/C | **yes: clay % at a point** | no (listed not built) | **build**: hydrologic soil group |
| **Open-Meteo Flood API** (GloFAS-based) | River discharge forecast and history anywhere, about 5 km | open for non-commercial use, no key | C | **yes: daily discharge returned** | no | a first estimate where there is no gauge; model, coarse, rate-limited; licence terms *confirm* |
| **NASA POWER** | Daily rainfall and other variables, global, about 0.5 degree | open | C | **yes** | no | rough totals only, not design storms |
| **CHIRPS** | Daily rainfall since 1981 at about 5 km | open files | B | rate-limited (429) from this sandbox | listed not built | build later; check the limit from a user machine |
| **HydroRIVERS / HydroBASINS** | Global river network and basins | open files | B | **yes: file reachable** (Africa 105 MB) | no | the stream network outside the US, coarse |
| **WRI Global Power Plant Database** | Power plants with capacity and fuel (points) | open, CC BY 4.0 *confirm* | B | **yes: file reachable** (11.7 MB CSV) | no | critical-infrastructure layer |
| **Copernicus EMS activations** | Flood and damage extents of real events | open | A | yes | no | see humanitarian table |
| **OpenStreetMap (Overpass, Geofabrik)** | Roads, buildings, waterways | open | B | not verifiable here (reset) | yes | keep; test from a normal machine |
| **FABDEM** (bare-earth DEM, forests and buildings removed) | A DEM without canopy | open for non-commercial use *confirm* | B/C | not verified (timeout) | no | worth testing: the surface-model bias is a known cause of this month's closed misses |
| **OpenTopography** | Global DEMs | key | A | 401 without a key | no | owner decision |
| **NASA Global Landslide Catalog** | Landslide points | open | B | the link I used is 404 | no | find the current link first |
| **NWS alerts** (US) | Weather warnings | open | A | yes | no | low priority |

**Two honest notes on the hydrology sources.** (1) Of the rainfall and discharge sources only Atlas 14 (US) and the gauges are observations or official design values; GloFAS, POWER, CHIRPS and ERA5 are model or satellite estimates, and a tool must say so on the layer and in the reply. (2) A result built from a coarse source is a screening number: the portability study showed a basin area can move by 5 to 40 percent with resolution alone.

---

## What I could not verify, and why

- **Blocked from this sandbox (connection reset):** GDELT, Overpass, Geofabrik. The plugin already depends on the last two, so test them from a normal machine.
- **Timed out:** GHSL file listing, FABDEM download page. **Rate-limited here:** CHIRPS (429), Open-Meteo archive (daily limit hit, 429; the flood endpoint answered).
- **Wrong path or moved:** ThinkHazard JSON, NASA landslide catalogue, the WFP sub-national path, IOM DTM.
- **Needs credentials:** ACLED, UCDP token API, ReliefWeb app name, IOM DTM, OpenTopography, FIRMS, FEWS NET.
- **Not inspected at all:** Global Terrorism Database (registration), Landmine Monitor, EM-DAT (registration), Global Dam Watch, per-product file links inside Copernicus EMS activations.
- **Licences marked *confirm*** were not read from the provider's terms today.

## Recommended order, and what is needed from you

1. **HAPI tool** (humanitarian and security aggregates). Needs: your go-ahead. No key.
2. **US engineering set** (Atlas 14, NWIS, NLDI, NHD). Needs: your go-ahead. No key. Lets the hydrology work be checked against official numbers.
3. **WorldCover and SoilGrids.** No key.
4. **Security topic finders on HDX**, with the safety rules above. Needs: your approval of the rules.
5. **Copernicus EMS activations**, **IODA**. No key.
6. **Overture** after a GDAL GeoParquet check on the Windows build.
7. Your decisions: ReliefWeb app name; whether ACLED, DTM, FEWS NET and OpenTopography keys are worth getting once HAPI and HDX cover what they can.

Each of these, when built, follows the repository rules: a ledger entry with guard tests, a live check against the real service, source, date and licence on every layer, and an honest line in the reply about what the data is and is not.

---

## Status after the build round (2026-12-05, same day; "accept all recommendations")

| # | What | Result |
|---|---|---|
| 1 | OCHA HAPI | **Built** as `fetch_hapi_data`; run live for Sudan with real OCHA boundaries; two defects found by that run were fixed |
| 2 | US engineering set | **Built**: `fetch_atlas14_rainfall`, `fetch_usgs_gauges`, `get_usgs_peak_flows`, `fetch_usgs_basin_outline` (with a comparison against a delineated basin), `fetch_nhd_flowlines`; run live for USGS station 01480617 |
| 3 | WorldCover and SoilGrids | **Built**: `fetch_worldcover` (class shares inside a basin, and how much of the polygon the window covers) and `fetch_soilgrids_texture` (texture only, never a soil group); run live |
| 4 | Security topic finders | **Built** as `find_hdx_security_datasets`, with the five handling rules in every reply |
| 5 | Copernicus EMS and IODA | **Built**: `find_copernicus_ems_activations`, `load_copernicus_ems_activation` (EMSR936 loaded as 11 real layers), `fetch_internet_outage_events` |
| 6 | Overture | **Not built, by the check I set**: the pinned QGIS 4.2.2 image's GDAL 3.10.3 has no Parquet or Arrow driver and no pyarrow or DuckDB, so Overture's GeoParquet cannot be read. It stays on the list until a QGIS build with a Parquet driver is the minimum; OSM and the Microsoft footprints cover buildings meanwhile. |

Defects the live runs found before release (each fixed and pinned by a test): people-in-need summed overlapping breakdowns (12.3 million in a state of 5.4 million); a rainfall availability name; a GEOS failure that printed a meaningless basin overlap; WorldCover class counts that covered only part of a basin larger than the window (104 of 143 km2); duplicate EMS layer names. CI found two more: a crash on JSON `null` and `[]` answers, and type errors.

Still not verified, and unchanged: GDELT, Overpass and Geofabrik from this sandbox; every tool above was tried for one place only and none has been seen in desktop QGIS on Windows (hand rows C31 to C36, tracker R-18 to R-23).

### Update 2026-12-06 (superseding the "not verified" lines above)

- **GDELT: verified.** The earlier connection reset was transient; today the DOC API answered, and the plugin's own `parse_gdelt_articles` read five real articles (a Sudan query, one request, spaced from the rate limit that answers 429 when requests come faster than every few seconds). The parser matches the real shape.
- **Overpass and Geofabrik: still not verifiable here.** The sandbox's network setting is already unrestricted, so no setting can unblock them: the proxy resets the connection to `overpass-api.de` and `download.geofabrik.de` (a mirror, `overpass.kumi.systems`, answers HTTP 500). Test from a normal machine.
- **Overture: reconfirmed not buildable.** The pinned QGIS image has no Parquet or Arrow driver in GDAL and no pyarrow or DuckDB (checked again today); the bucket itself is reachable.


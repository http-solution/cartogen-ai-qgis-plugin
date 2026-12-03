# Stage 1 hand checks (one sitting, Windows QGIS 4.2.3, the current release zip)

Every Stage 1 defect already has its fix merged and checked in real QGIS in CI. What is left is only what a person (or a model run) can see. Mark each line Pass / Fail with a screenshot or the chat text.

| # | Row | Do this | Pass looks like |
|---|---|---|---|
| 1 | LR-8 | Set project CRS, then ellipsoid, reopen Project Properties | Ellipsoid still set |
| 2 | DEF-31 / A2 | Settings > Connections, Gemini, wrong key, Test | One plain sentence about the key, no JSON |
| 3 | DEF-32 / V1 | Send a request, untick the plugin while it runs | Log has no CRITICAL line for it |
| 4 | DEF-33 / B1 p5, B2 p8 | Ask for a chart; ask to import a humanitarian table | No "tool not available" stop |
| 5 | DEF-35 / D3 | JIAF finalize with write_fields | Card shows statement and open validation items |
| 6 | DEF-37 / E3 | Add chart and elevation profile to a layout | New page, nothing overlapping |
| 7 | DEF-10 / R1, A13, P5 | Ask for Sentinel-2 scenes for a Taiz box | Scenes and a layer |
| 8 | DEF-11 / P2, D6 | Change detection on two .asc files | Change layer made |
| 9 | DEF-18 / C5 | Run C5 twice | No loop-guard stop; same figure; reply states speed basis |
| 10 | DEF-22 | Filter Taiz districts on your data | 0-feature reply names the field that holds Taiz |
| 11 | DEF-17 | (done by measurement 2026-12-03) | owner decision: close or keep open |

# Developer run of the live-run follow-up rows LR-1, LR-2, LR-8, LR-9, LR-13, LR-19 (2026-12-01)

The owner could not test, and asked for the rows to be run by the developer as a human tester would. This is what that was and what it was not.

**What it was.** Real QGIS 4.2.2 in the CI-pinned image (`qgis/qgis@sha256:6ffe6b31...`), Linux, headless (offscreen). The plugin's real tools and real dispatcher (`CartogenAi._execute_tool`, `_real_execute_tool`, `execute_confirmed`) were called with the arguments a model would send. Pictures were rendered by the real dock widget and map renderer and read by eye. Network rows ran through the sandbox proxy with its certificate authority installed in the container.

**What it was not.** Not Windows. Not 4.2.3. No language model was run, so nothing here shows what a model chooses to call. No dialog of QGIS itself (Project Properties) was opened.

| Row | Result | What changed |
|---|---|---|
| LR-1 rename after the gate | No run-without-click path found. A rename of a protected layer waits for a card; confirming one card renames only that layer. | Regression test `tests/test_rename_gate_live.py`. Closed. |
| LR-2 STAC confirm control | The button is on screen at 340 and 420 px. It read "Apply edit" and nothing said typing "confirm" works. | Label "Confirm" for a step that changes nothing, plus a typed-confirm hint (not on the cloud-override card). Closed; the Windows tester's "no control" was not reproduced. |
| LR-8 ellipsoid | Cause found: the tool stored "WGS84"; the dialog lists "EPSG:7030". | Tool stores the listed acronym. Row stays open until someone sees the dialog show WGS 84. |
| LR-9 identify | Radius refusal, `radius_m` and the hidden-layer rule all behave as the card expects. | No change. Closed. |
| LR-13 card dock | Obsolete: the dock was deleted on 2026-11-25. | Closed as a record. |
| LR-19 unreached rows | Passed: H1 to H21; C21 and C22 step 5 against PySAL 2.9.0 (identical to 4 decimals); W1, W2, W3, W5; D1 steps 1 to 5; R1-H1 steps 1 to 4. | Persona panel wording fixed; D1 row text corrected. Not done: C23 step 5 (SaTScan), C24 step 6 (R or GeoDa), C26 and C27 (model key), W12 (a person), R1-H1 steps 5 and 6. |

**Findings that are not fixed.**
- The HDX ranking gave "Education Facilities of Yemen" the same top score as "Health Facilities of Yemen" for the query "health facilities Yemen": the ranking weighs licence, recency and country but not how well the title matches the query.
- The confirmation card for a rename says it "would send protected data to the cloud provider". A rename sends only a name; the wording is cautious, not wrong.

The numbers behind the PySAL comparison: Moran's I queen 0.3383 and rook 0.4114 on `smoke_districts_cases` (100 districts); Gi* z for D44 8.7267, D33 3.2244, D00 -0.5857; 13 hot spots without correction. Fixtures come from `tools/make_full_smoke_fixtures.py`.

# Stage 2 hand checks (Windows QGIS 4.2.3, the current release zip)

| # | Row | Do this | Pass looks like |
|---|---|---|---|
| 1 | HU-4 | Load a population DENSITY raster (people per km2) named pop.tif, run estimate_population_exposure on a district layer, leaving the unit at people per cell | The result carries raster_unit_warning naming a density raster |
| 2 | HU-4 | Same on a normal WorldPop count raster | No warning |
| 3 | RM-B | Click the map button, send a request on Gemini, then Claude, then a non-vision Ollama model | Gemini and Claude describe the map; Ollama says it cannot see images |
| 4 | RM-D | Run the service-coverage example, then write_workflow_report | Report lists sources, checks, assumptions, a rerun recipe |
| 5 | LR-24 | Save a project after a live run of the 12 C26 requests and the C16 chart; run tools/request_costs.py | Calls and tokens per request printed with TARGET verdicts |

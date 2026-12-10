# PLAN-078: Close the test package gaps and cut tool-call cost (HT-3, LR-15, LR-16, LR-24)

Status: in progress

## Goal
Before 1.20.0 the owner asked for the open parts of four master-list rows: HT-3 (measure which tool a model picks, with a stand-in project that is not built from the prompt's own words), LR-15 (hand rows a click-only agent cannot run), LR-16 (screenshots taken outside QGIS) and LR-24 (fewer, cheaper tool calls with a budget per request class in a test). After this, a tester's headless run checks the MCP server and the workflow export without a terminal, the eval harness can answer look-first calls as a real fixture project would, and a user who switches the new setting on sends about a third less tool-schema text on every model call.

## Scope
In:
- HT-3: `tools/eval_tool_choice.py --two-turn --canned fixtures` answers look-first calls from a project holding every file `tools/make_test_fixtures.py` writes (names, kinds, geometry, counts and fields read from the files). `--compact` offers tools in the compact form, so the setting below can be measured.
- LR-15: rows H22 (W6, MCP probe against the plugin's own server, then the stopped server), H23 (W7, Deny / no answer / Allow once / SENSITIVE, with the approval dialog replaced by a function) and H24 (W8, export with lineage, preview, written file judged by the plugin's validator and the leak scan) in `docs/AGENT_RUN_ROWS.json`, with new runner step kinds `mcp_probe`, `mcp_call`, `check_workflow_output` and `tool ... lineage`.
- LR-24: compact tool schemas (`core/services/schema_compaction.py`) behind `cartogen_ai/compact_tool_schemas`, OFF by default (owner decision 2026-12-10, card in the project thread); a called compacted tool is sent in full for the rest of the turn. Budget tests per request class (`tests/test_request_budgets.py`).
- A bug found on the way: the MCP egress check returned the whole gate decision when it could not run, so a blocked call reached the client as a success (BUG-2026-12-10-2).
Out: turning the setting on (needs a measured model run); prompt rule packs (the other option on the owner's card, not chosen); the dialog wording of W7, the model's own tool choice in W8 and the W6 dialog screenshot (still person checks); LR-16's proof, which only a Windows run can give.

## Acceptance
- Offline: `tests/test_eval_tool_choice.py`, `tests/test_schema_compaction.py`, `tests/test_request_budgets.py`, `tests/test_headless_mcp_and_export_rows.py`, `tests/test_mcp_server.py` pass.
- CI-live: `tests/test_run_smoke_headless_live.py` runs every row, so H22 to H24 must come out PASS in the QGIS 4.2.2 job.
- Hand / model: `python tools/eval_tool_choice.py --provider claude_cli --two-turn --canned fixtures --repeats 3` and the same with `--compact`, on a machine with a signed-in CLI; turn the setting on only if `--compact` is not worse. A Windows headless run shows H22 to H24 PASS. LR-16 closes when a Windows run's watcher.log shows 'screen picture saved (screen capture)'.

## Guard tests
- `tests/test_schema_compaction.py::TestTheLoop::test_off_by_default_sends_exactly_the_routers_schemas`
- `tests/test_schema_compaction.py::TestTheLoop::test_on_sends_short_forms_and_the_called_tool_in_full_afterwards`
- `tests/test_schema_compaction.py::TestMeasuredSaving::test_the_saving_over_the_routing_rows_is_what_the_module_says`
- `tests/test_request_budgets.py::TestRounds::test_the_app_adds_no_round_to_any_recorded_session`
- `tests/test_request_budgets.py::TestPayloadPerClass::test_no_request_passes_its_class_ceiling`
- `tests/test_headless_mcp_and_export_rows.py::TestMcpProbeAgainstTheRealServer::test_the_layer_free_checks_pass_and_a_stopped_server_cannot_be_reached`
- `tests/test_eval_tool_choice.py::TestFixtureProject::test_the_second_turn_gets_the_fixture_answer_for_the_layer_the_model_named`
- `tests/test_mcp_server.py::TestEgressCheckFailureIsAnError::test_a_gate_that_cannot_run_gives_the_blocked_result_and_the_client_sees_an_error`

## Rollback
The compact schemas are off unless `cartogen_ai/compact_tool_schemas` is set true; set it false (or remove it) to return to full schemas. The new headless rows can be dropped from `docs/AGENT_RUN_ROWS.json`. Everything else is a revert of the pull request.

## Status log
- 2026-12-10: built. Measured offline with the real router over the 168 routing rows: offered schemas median 21,250 characters per call (worst 60,458); compact form with 6 full tools besides the bookkeeping ones gives median 16,024 (worst 31,057), -34 % in total. System prompt median 23,855 characters, untouched. Replaying the 26 recorded rc40 sessions, the loop makes exactly one model call per recorded tool call plus the answer (no added rounds). The MCP probe was run offline against the real server (P1 to P3 and the stopped-server check pass; P4 and P5 need layers, so they first run in the QGIS CI job). Not measured: any model's tool choice with the compact form or the fixture stand-in; no model is reachable from the cloud sandbox (the Claude CLI there is not signed in).
- 2026-12-10 (merged, PR 802, squash a75a2c8): CI green on the merge head edb97baa, including both QGIS live jobs (4.2.2 and 4.4.0), where rows H22-mcp-read-only-probe, H23-mcp-write-approval and H24-workflow-export each printed PASS inside `test_every_shipped_row_passes_with_complete_evidence`. So the MCP probe P4/P5, the approval outcomes and the export-with-lineage path have run in real QGIS (Linux docker), not yet on the owner's Windows 4.2.3. Still not done: a model run of `eval_tool_choice --canned fixtures` and `--compact` (the setting stays off until then), and LR-16's Windows capture line.

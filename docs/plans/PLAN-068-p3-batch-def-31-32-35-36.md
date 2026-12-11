# PLAN-068: The four small defects from the round-3 tester CSV (DEF-31, DEF-32, DEF-35, DEF-36)

Status: in progress

## Goal
Four P3 findings from `4_RESULTS.csv` of round 3: a Gemini bad-key Test that printed raw JSON (A2), a CRITICAL log line when the plugin is unticked mid-request (V1), a JIAF write card that hides the statement and the open validation items (D3), and the undo test changing a shared input file (V9).

## Scope
- DEF-31: `providers/base.py` `format_http_error` treats an HTTP 400 whose body names the reason `API_KEY_INVALID` (what Gemini sends for a bad key) as an authentication failure: same plain sentence, body withheld. Any other 400 keeps the provider's own text.
- DEF-32: `agent_orchestrator.py`: a provider error that arrives after Stop or an unload is a stop (reply "[Agent stopped] Stopped by user.", model_call outcome `cancelled`, logged at INFO). `cli_bridge.py`: a cancelled CLI call logs `cli_bridge_cancelled`. The CLI bridge line was already INFO; only the orchestrator's model_call line was CRITICAL.
- DEF-35: `jiaf_engine.py` `preview_card_text` puts the standing statement, the ids of the open validation items and the empty-severity warning into the preview's `rationale`, which is what the card shows. The payload keeps the full texts.
- DEF-36: row text, no plugin change. V9, E4 and E5 say to work on a copy of the whole test-files folder; the package README tells the tester to run `verify_inputs.py` again at the end and write down any CHANGED file.

## Acceptance
`tests/test_gemini_bad_key_wording.py`, `tests/test_cancelled_call_is_not_critical.py`, `tests/test_jiaf_preview_card_text.py` and `TestRowsThatWriteDataWorkOnACopy` pass; the live JIAF test also asserts the card text; ruff, mypy and the ledger guard pass. Live: A2 with a bad Gemini key (plain sentence), V1 untick mid-request (no CRITICAL line), D3 JIAF write card, and a package run in which `smoke_data.gpkg` is unchanged.

## Guard tests
The tests named above; ledger features `settings-api-provider-test-button`, `jiaf-write-preview-carries-statement-and-blockers`, `full-smoke-package` and the new `cancelled-request-is-a-stop-not-an-error`.

## Rollback
Revert the commit; each change is independent.

## Status log
- 2026-11-09: built, offline tests pass; CI only, none seen live. DEF-32 correction found while building it: the first draft also made ordinary CLI bridge errors CRITICAL, which was wrong because `cli_bridge_error` was INFO already; reverted before commit. Cause of the card gap (DEF-35) is read from the card code path (it shows `rationale` and the code), not seen on screen.
- 2026-12-10: DEF-32 follow-up before 1.20.0: the orchestrator's exception path (a client that raises when Stop or an unload cuts the request) still recorded outcome `exception` at error level before asking whether Stop was pressed; it now asks first and records `cancelled` (`TestARaisedCancelIsAlsoAStop`, fails on the old code). DEF-31 and DEF-35 re-read, nothing left to build; all three still wait on the owner's hand check (Stage 1 sheet rows 2, 3, 5). CI only.
- 2026-12-11: DEF-32 second follow-up (BUG-2026-12-11-1 and -2). The rc13 re-run check of card V1 (real plugin and dock, slow test server) saw a model call run its full 45 s after the plugin was unticked. Cause, found on re-check before merge: unload() already cancels the panel's request (QGIS-002), and net.py and the CLI bridge honour that, but the requests path that Ollama uses never looked at Stop. Fix: `base._requests_call` runs the call on a helper thread, polls Stop every 0.25 s and shuts the socket on Stop (-2). Also `task_runner`: should_stop also answers True once the plugin is retired, for tasks the panel does not track (-1, safety net). Guards: `tests/test_requests_path_stops.py`, `tests/test_untick_stops_request.py`, `tests/test_untick_stops_request_live.py` (both live cases pass on QGIS 4.2.2 and 4.4.0; the requests-path test fails on main). Not hand-verified on Windows yet (re-run card V1).

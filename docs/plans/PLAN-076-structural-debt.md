# PLAN-076: Structural debt after LEAD-4 (split the largest modules, burn down broad excepts, typed result shapes)

Status: in progress

## Goal
After LEAD-4 closed, the code base still has four modules that are hard to read and review, and a long list of handlers that hide why a tool failed. Afterwards a contributor can open one focused file per concern, a swallowed error is logged with its class, and one tool family returns a checked result shape. No user-visible behaviour changes. Master list: LEAD-7, run together with AR-6 (PLAN-040) in one stage after the 1.20.0 release (owner decision 2026-12-04).

## Scope
Measured 2026-12-04: `vector_tools.py` 2,818 lines, `agent_orchestrator.py` 2,403 (102 functions), `analysis_tools.py` 1,357, `layout_tools.py` 1,317. The broad-handler review (`tools/broad_except_review.py`) counts 590 broad handlers: 13 re-raise, 376 use the error, 201 swallow it and return a default (ratchet `MAX_SWALLOW_AND_RETURN = 201`), plus 167 `contextlib.suppress(Exception)` blocks.
In: (1) ~~split each of the four modules~~ DROPPED 2026-12-04: PLAN-040 measured that 583 tests patch module globals (`QGIS_AVAILABLE`, `QgsProject`) on these modules, and a function moved to a new module stops seeing those patches; an alias module does not carry the patch to the moved code. The cost is above the benefit and nothing in the owner's decisions asks for it, so the split is not done unless the owner reopens it; (2) log the exception class in the swallow-and-return handlers file by file (largest files first: agent_orchestrator 21, logistics_tools 21, humanitarian_style 17, export_tools 17, vector_tools 17) and lower the ratchet in the same pull request; (3) one typed result shape (a TypedDict) for one tool family, chosen with the owner.
Out: moving tool files into subpackages (PLAN-040 does not recommend it); any change to a tool's arguments, name or reply; embeddings or new dependencies.

## Acceptance
1. Offline: the full suite passes unchanged after each split; `tests/test_tool_schema_snapshot.py`, `tests/test_import_architecture.py` and the ledger guard pass; no test is edited to make a move pass, except a path it names.
2. Offline: each burn-down pull request lowers `MAX_SWALLOW_AND_RETURN` by exactly the number of handlers it fixed (the test already fails if it is not lowered or if a new one is added).
3. CI-live: the live QGIS job is green on every pull request.
4. Hand: none needed for a pure move; one smoke row on the Windows machine after the last split.

## Guard tests
`tests/test_import_architecture.py`, `tests/test_tool_schema_snapshot.py`, `tests/test_broad_except_review.py`, `tests/test_tool_reachability.py`, `tools/ledger_guard.py`. A new test per split asserting the old import path still resolves to the same object.

## Rollback
Each pull request is one module move or one file of handlers; revert that pull request. The alias module keeps callers working while a split is half done.

## Status log
- 2026-12-04: written from the measurements above after the owner accepted "AR-6 as its own stage after the release". No code. Starts after LR-27 (the 1.20.0 cut), which waits for the hand checks.
- 2026-12-04 (AR-6 started): correction to Scope (1) above, the module split is dropped for the PLAN-040 reason stated there. Item (2) started and first slice done: `tools/broad_except_review.py` found 201 swallow-and-return handlers; 119 of them in 28 files now log the exception class (`log_event("swallowed_exception", ...)`, the repo's existing form) and the handler's return is untouched, so no behaviour changes; `MAX_SWALLOW_AND_RETURN` lowered from 201 to 82. The remaining 82 are in files that do not import `log_event` (provenance, export_tools, egress_gate, sensitivity and others) and need the import added and a read of each handler. Full offline suite (7,542) passes; the live QGIS job covers the QGIS-bound handlers on the pull request. CI only.
- 2026-12-04 (AR-6 continued): second slice. The remaining swallow-and-return handlers got the same log line (the error class, the return untouched); 42 files that did not import the logger now import `log_event` from `core/logger.py` (the leaf logger, so no layering or cycle rule moves: `tests/test_import_architecture.py` passes). `MAX_SWALLOW_AND_RETURN` lowered from 82 to 1; the one left is `infrastructure/settings_keys.py`, a constants module that should not import the logger, so it is deliberately left. Full offline suite (7,542), ruff and mypy pass; the live QGIS job covers the QGIS-bound handlers on the pull request. CI only. Item (2) of Scope is done; item (3), one typed result shape, needs the owner to choose the tool family.

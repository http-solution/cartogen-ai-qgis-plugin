# Completion plan for every open item (2026-12-03)

Source: `docs/MASTER_TASK_LIST_2026-10-27.csv` (139 rows: 62 closed, 77 open = 53 In progress, 13 Blocked, 11 Waiting on you).
Rule for this plan: Claude builds everything in a stage without stopping to test each change (only the fast offline checks run per commit);
**testing happens once, at the end of each stage**, in the order: offline suite, real-QGIS CI job, then the hand rows only a person can do.
A stage ends with one PR. Nothing merges without "merge N". Items that need you are listed per stage as **YOU**: they are the only things that can stall a stage.

## Stage 1 - Defects and small fixes (all Claude, no dependency)
DEF-7, 10, 11, 12, 13, 14, 16, 17, 18, 19, 21, 22, 31, 32, 33, 35, 37, 38; HU-5; TR-1; HT-7 (router wording); LR-25 (faster CI).
Test gate 1: offline suite + live-QGIS CI. Hand rows: LR-8 (ellipsoid, 2 minutes), C5, B7, B8, D6, E3 re-runs from the runbook.
YOU: LR-8 hand check; say "close" or "keep open" for DEF-17.

## Stage 2 - Trust layer (result gate, provenance, report)
RM-A (result gate), RM-C (provenance on every fetch), RM-B (canvas image), RM-D (verified report), HU-4 (unit/CRS checks), LR-24 (cheaper tool calls), HT-3 (two-turn eval rows).
Test gate 2: offline + live-QGIS CI; hand: one worked example end to end (RM-D report opened and read).
YOU: none blocking.

## Stage 3 - Feature releases that need no outside input
PR-R2 spatial statistics, PR-R3 indices/STAC, PR-R4 terrain/flood/engineering, PR-R9 geometry editing, PR-R10 attributes/project/raster rows, PR-R11 Processing models, RM-E (discovery ranking + STAC), RM-F (MCP transport), HU-3 and AR-4 (speed), LEAD-8/9 (CLI bridge + settings panel).
Test gate 3: offline + live-QGIS CI per release; hand rows from the smoke list for each release.
YOU: OWN-14 real-data samples (case counts, a DEM site) - without them PR-R2/PR-R4 ship as "screening, unvalidated"; PR-R5 and PR-R6 stay Blocked on the same samples.

## Stage 4 - Decisions that unlock Blocked rows (only you can do these; one message each)
LEAD-1 (positioning), RT-1 (router slots A/B/C), ML-1 (languages), BUD-1 (token counting), LEAD-10 (agy provider yes/no), AR-6 (structure audit go/no-go), OWN-7 (profiles).
Once answered Claude builds: PR-R1 (profiles), AR-1/LEAD-7 (redesign, split modules; XL, own stage), LEAD-5 (benchmark).

## Stage 5 - Credentials and outside material
OWN-10 (ACLED, ReliefWeb, Kobo/ODK, GloFAS/CHIRPS, Logistics Cluster keys) -> HU-1, PR-R7, PR-R8.
OWN-9 (JIAF validation material) -> HU-2, PR-R12.
Test gate 5: each connector tested with the real key once.

## Stage 6 - Release and housekeeping
OWN-11 (clean-profile install and upgrade test of the release zip), OWN-12 (plugins.qgis.org upload), OWN-13 (secret alert), OWN-15 (Claude-provider rerun), OWN-16 (Connections window on Windows), LR-19 (seven untried rows), LR-27 (cut 1.20.0), HT-4/HT-5 (verification debt), LEAD-6 (directory pack), PR-R12 (close-out), HY-1/HY-2/HY-4 (plan statuses, tracker sweep, branch pruning), LR-15/LR-16 (typed-command rows, screenshots).
Test gate 6: the full smoke list by hand, once, on the release zip.

## What "no exception" cannot mean
About 25 rows are yours: credentials, decisions, hand tests on Windows/macOS, uploads. Claude will prepare each one (script, checklist, exact click path) so it takes minutes, but cannot do it for you. Those rows close only on your result.

## Where we are (status, 2026-12-04)

| Stage | What it was | State |
|---|---|---|
| 1 Defects and small fixes | DEF-7 to DEF-38, HU-5, TR-1, HT-7, LR-25 | Built and merged (PR 753). DEF-17 and LR-25 closed by the owner. The other defects are fixed on CI evidence; they close only on the hand checks (docs/STAGE1_HAND_CHECKS_2026-12-03.md, 11 rows). |
| 2 Trust layer | RM-A to RM-F, HU-4, LR-24, HT-3 | Built and merged (PR 754). Open: hand rows (docs/STAGE2_HAND_CHECKS_2026-12-03.md, 5 rows). |
| 3 Features needing no outside input | PR-R2, R3, R4, R9, R10, R11 and more | Already built; the one gap that needed no input, the RAS Mapper depth comparison, merged (PR 755). The rest needs an engineer or hand rows. |
| 4 Decisions | RT-1, ML-1, BUD-1, LEAD-1, LEAD-10, AR-6, LR-27 | Decided by the owner on 2026-12-04 ("accept all recommendations"). LEAD-5 benchmark built (PR 758). |
| 5 Keys, data, material | OWN-9, OWN-10, OWN-14 and the rows they block | NOT STARTED: waits on the owner. |
| 6 Release and housekeeping | 1.20.0, upload, clean install, branches | Stable 1.20.0 cut and merged (PR 760, on the owner's instruction, before the hand rows). The draft GitHub release, the upload, the clean-install test, the alert dismissal and the branch pruning wait on the owner (cloud session blocked). |

### Added outside the original plan (each at the owner's request)
- AR-6 and LEAD-7 broad-exception burn-down: 201 to 1 swallowed-error handlers (PRs 761, 762).
- HDX data path, three slices under RM-E: ranked search with resource ids (earlier), `load_hdx_resource` (PR 764), `find_hdx_official_datasets` (PR 765). They are part of 1.20.0 (merged before it is published; the 1.20.0 notes were updated on 2026-12-04); hand row C30 covers them.
- The owner pack (docs/OWNER_PACK_2026-12-04.md): everything left that only the owner can do.

### What is next, in plan order
1. Owner: run the 16 hand rows plus C30 on Windows and send the Pass/Fail list (Stages 1 and 2).
2. Claude: fix what failed in a follow-up 1.20.1 if the stable 1.20.0 has already been published by then; if not, the fixes go into 1.20.0 itself.
3. Owner: keys and data (Stage 5), and the Stage 6 actions the sandbox cannot do.

## The list to follow from 2026-12-04: docs/RELEASE_1.20_TRACKER.md

After a code-level audit (code, tests, ledger, the four open GitHub issues, persona readiness files, the master list and the full git history) every open item is in `docs/RELEASE_1.20_TRACKER.md` (data: `docs/RELEASE_1.20_TRACKER.csv`) with a release gate (MUST, DEFER, INFO), an exact state, an owner and its evidence. The gate command `python tools/release_tracker.py gate` prints every MUST row that is not Done; 1.20.0 is published when it prints nothing. This plan stays as the history of how we got here; the tracker is the list to work from.

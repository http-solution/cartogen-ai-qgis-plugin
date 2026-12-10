# Open issues, status on 2026-12-10

Supersedes `OPEN_ISSUES_STATUS_2026-10-25_v2.md` (kept as written). Read from the GitHub API on 2026-12-10, not from memory. Policy is unchanged: no issue is closed without a hand-verified pass or an owner decision.

## Still open (4 issues, all waiting on a person)
| # | Issue | State | Needs |
|---|---|---|---|
| 380 | Plain requests answered with an unrelated task plan | Code merged and CI-green; the replay of the 385 plain prompts fell from 34 confident wrong matches to 2 (both right) | Hand rows V3-contour, V7-merge, V8-raster |
| 510 | OWN-16: Connections window and guided Claude Code / Codex setup on Windows | CI with stand-ins only; no real Claude Code or Codex was run | The owner's Windows run and screenshots |
| 576 | Round-2 rerun: legend, dashboard and result-check fixes on a real QGIS | CI only; round 2 was run by an agent, not a person | A person's run of the round-2 package (rows DEF-27, DEF-28, DEF-29) |
| 635 | R2 and tracker 1.26: spatial statistics, public-health look, persona routing, geocoding refusal | CI only; no real model asked the routing questions | A person's run; real-data rows wait on OWN-14 (a case-count file) |

## Closed since the last status file
- #362 (animate, elevation profile, linked charts) closed 2026-11-09.

## Pull requests open on 2026-12-10
- #798 Release plan: record candidate rc12 (docs only).

The hand-check rows for 1.20.0 are in `docs/RELEASE_1.20_TRACKER.md`; the release state is in `docs/RELEASE_PLAN.md`.

# Owner pack: everything that is left, in one sitting (about 45 minutes)

Claude built and merged everything that needs no outside input (PRs 753 to 755 closed Stages 1 to 3). Every item below is something only you, a Windows machine, a key or an engineer can finish. Reply in one message; "accept all recommendations" is a valid answer to Part A.

## Part A: decisions (answer in words, nothing to run)
| # | Row | Question | Recommendation |
|---|---|---|---|
| 1 | LR-27 | Cut release 1.20.0 stable now (version bump, Help, README, CHANGELOG, counts), or hold until the hand checks pass? | Hold until Part B rows 1-11 pass; then Claude cuts it in one PR |
| 2 | RT-1 | Router slots: you chose the find_tools route; add the better tie-break (B)? | Yes, B; needs your 40 real long prompts to measure |
| 3 | ML-1 | Languages beyond English | Arabic first; needs a fluent Yemeni-Arabic reader for tools/language_review.py |
| 4 | LEAD-10 | Build an Antigravity (agy) CLI provider | No, until a signed-in agy exists to test against |
| 5 | AR-6 | Structure audit and staged reorganisation (PLAN-040) | Yes, as its own XL stage after the release |
| 6 | HY-2 | Is the tracker sweep done enough (top block fixed, duplicates numbered, rest not re-read line by line)? | Yes, close it |
| 7 | DEF-12, 14, 16, 19, 21, 22, 31, 32, 33, 35, 37, 38 | Close on CI evidence, or keep open until hand-verified? | Keep open until Part B passes |

## Part B: hand checks (Windows QGIS 4.2.3, the release zip)
Stage 1 sheet: docs/STAGE1_HAND_CHECKS_2026-12-03.md (11 rows). Stage 2 sheet: docs/STAGE2_HAND_CHECKS_2026-12-03.md (5 rows). Each row says what to do and what a pass looks like. Send the Pass/Fail list and Claude closes the rows that passed and fixes the rest.

## Part C: things Claude is blocked from from inside its sandbox (verified, not assumed)
| Row | What | How, 2 minutes |
|---|---|---|
| OWN-13 | Secret-scanning alert (the GitHub API path is refused to Claude: HTTP 403) | Repository > Security > Secret scanning: open the alert, read what it matched, dismiss with the reason if it is a revoked test string |
| HY-4 | 190 remote branches (the git proxy refuses every push except Claude's own branch) | From a clone with push rights: `python tools/prune_branches.py` (dry run), then `--execute`; send the output |
| OWN-11 | Clean-profile install and in-place upgrade of the release zip | Install the zip in a fresh QGIS profile, then upgrade over it; note any error |
| OWN-12 | Upload to plugins.qgis.org | Needs your login; only after OWN-11 |

## Part D: keys, data and people (Stage 5 and the engineer)
- OWN-10: ACLED key, ReliefWeb app name, Kobo/ODK access, GloFAS/CHIRPS terms, Logistics Cluster access (unlocks HU-1, PR-R7, PR-R8).
- OWN-9: JIAF validation material (Flags dashboard export or country records, the flag-6 historical table) (unlocks HU-2, PR-R12).
- OWN-14: a case-count file, a DEM site and an engineer (unlocks PR-R2 validation, PR-R4 validation against HEC-RAS and gauges, PR-R5, PR-R6).
- OWN-15: if you ever get an Anthropic or Gemini API key, run `python tools/eval_tool_choice.py --provider claude --repeats 3`.

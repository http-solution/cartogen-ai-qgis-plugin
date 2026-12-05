#!/usr/bin/env python3
"""The 1.20 release tracker: one CSV is the data, the Markdown is generated from it, and a gate says whether the release may be published.

    python tools/release_tracker.py render          write docs/RELEASE_1.20_TRACKER.md from the CSV
    python tools/release_tracker.py check           exit 1 when the CSV is invalid or the Markdown is not what the CSV gives
    python tools/release_tracker.py set ID STATE ["note"]
                                                    change a row's state (and append the note to its evidence), then re-render
    python tools/release_tracker.py gate            list every MUST row that is not Done; exit 1 if there is one (this is the release gate)

Gates: MUST = blocks publishing 1.20 stable; DEFER = not in 1.20 and not claimed anywhere in the product; INFO = worth doing, does not block.
A row is never deleted: a finished row is set to Done with its evidence. Pure standard library, no QGIS."""
import csv
import datetime
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "docs" / "RELEASE_1.20_TRACKER.csv"
MD_PATH = ROOT / "docs" / "RELEASE_1.20_TRACKER.md"
FIELDS = ["id", "workstream", "item", "kind", "gate", "state", "owner", "next", "evidence", "old_ids"]
GATES = ("MUST", "DEFER", "INFO")
STATES = ("Done", "Decision", "To do", "Fix built (awaiting hand check)", "Built (awaiting hand check)", "In progress", "Not built", "Blocked (external)")
KINDS = ("Defect", "Feature", "Verification", "Cleanup", "Decision", "Release", "External")
OWNERS = ("Claude", "Owner", "Both")

HEADER = """# Release 1.20 tracker

**Target: a clean stable 1.20.0 with working code, nothing half done, nothing planned shown to users.** This file is the single list to follow for that release. It was built on 2026-12-04 from a code-level audit, the master task list
(`docs/MASTER_TASK_LIST_2026-10-27.csv`, every open row is carried here with its old id), the feature ledger, the four open GitHub issues, the persona readiness files and the full git history.
The CSV is the data; this page is generated from it (`python tools/release_tracker.py render`) and `check` fails if they differ.

**How to read it.** *Gate*: MUST blocks publishing; DEFER is not in 1.20 and is not claimed in the product; INFO does not block. *State* says exactly where a row is. `python tools/release_tracker.py gate` is the release gate: the release may be published when it prints nothing.

## What the audit found (2026-12-04)
- **Code:** 363 tools, every one named by at least one test; ruff and mypy clean; broad swallowed-error handlers 201 to 1; the only unfinished-code marker is the Cartogen API provider stub (R-01). Four UI modules have no test naming them (R-09).
- **Verification is the real gap:** of 253 ledger features only 9 are hand-verified; 226 rest on CI evidence only; 12 are offline by design. Only 4 issues are open on GitHub, all of them hand verification (R-08).
- **Planned features shown to users:** 40 persona readiness lines say "not built" (R-03); 2 are wrong because viewshed_analysis exists (R-02).
- **History:** no tool was ever removed; removed code is listed in R-12.
"""


def read_rows(path=CSV_PATH):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_rows(rows, path=CSV_PATH):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    Path(path).write_text(out.getvalue(), encoding="utf-8")


def problems(rows):
    """A list of plain-language problems with the rows; empty when the tracker is valid. Pure."""
    out, seen = [], set()
    for r in rows:
        rid = r.get("id", "?")
        if rid in seen:
            out.append(f"{rid}: the id is used twice")
        seen.add(rid)
        for field, allowed in (("gate", GATES), ("state", STATES), ("kind", KINDS), ("owner", OWNERS)):
            if r.get(field) not in allowed:
                out.append(f"{rid}: {field} '{r.get(field)}' is not one of {list(allowed)}")
        out.extend(f"{rid}: {field} is empty" for field in ("item", "next", "evidence", "workstream") if not (r.get(field) or "").strip())
        if r.get("gate") == "DEFER" and r.get("state") == "Done":
            out.append(f"{rid}: a DEFER row cannot be Done (it is not in this release)")
        if r.get("gate") == "MUST" and r.get("state") in ("Not built",):
            out.append(f"{rid}: a MUST row cannot be 'Not built': build it or change its gate with the owner's decision")
    return out


def gate_open(rows):
    """The MUST rows that are not Done. Pure."""
    return [r for r in rows if r["gate"] == "MUST" and r["state"] != "Done"]


def counts(rows):
    table = {}
    for r in rows:
        table.setdefault(r["gate"], {}).setdefault(r["state"], 0)
        table[r["gate"]][r["state"]] += 1
    return table


def render(rows):
    lines = [HEADER, "## Counts", "", "| Gate | State | Rows |", "|---|---|---|"]
    table = counts(rows)
    for gate in GATES:
        lines.extend(f"| {gate} | {state} | {table[gate][state]} |" for state in STATES if table.get(gate, {}).get(state))
    must = sum(1 for r in rows if r["gate"] == "MUST")
    done = sum(1 for r in rows if r["gate"] == "MUST" and r["state"] == "Done")
    lines += ["", f"**Release gate: {done} of {must} MUST rows are Done.**", ""]
    for ws in dict.fromkeys(r["workstream"] for r in rows):
        lines += [f"## {ws}", "", "| ID | Item | Gate | State | Owner | Next step | Evidence |", "|---|---|---|---|---|---|---|"]
        for r in rows:
            if r["workstream"] == ws:
                cells = [r["id"], r["item"], r["gate"], r["state"], r["owner"], r["next"], r["evidence"]]
                lines.append("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |")
        lines.append("")
    log = [ln for ln in (MD_PATH.read_text(encoding="utf-8").split("## Change log")[1].strip().splitlines() if MD_PATH.exists() and "## Change log" in MD_PATH.read_text(encoding="utf-8") else []) if ln.strip()]
    lines += ["## Change log", ""] + (log or ["- 2026-12-04: tracker created from the code-level audit."])
    return "\n".join(lines) + "\n"


def with_log(rows, line=None):
    base = render(rows)
    if line:
        base = base.rstrip("\n") + f"\n{line}\n"
    return base


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    rows = read_rows()
    if cmd == "render":
        MD_PATH.write_text(render(rows), encoding="utf-8")
        return 0
    if cmd == "check":
        found = problems(rows)
        if not MD_PATH.exists() or MD_PATH.read_text(encoding="utf-8") != render(rows):
            found.append("docs/RELEASE_1.20_TRACKER.md is not what the CSV gives: run python tools/release_tracker.py render")
        for p in found:
            print(p)
        print("tracker in step" if not found else f"{len(found)} problem(s)")
        return 1 if found else 0
    if cmd == "gate":
        open_rows = gate_open(rows)
        for r in open_rows:
            print(f"{r['id']:8s} {r['state']:34s} {r['owner']:6s} {r['item'][:90]}")
        return 1 if open_rows else 0
    if cmd == "set":
        if len(rest) < 2:
            print("usage: set ID STATE [note]", file=sys.stderr)
            return 2
        rid, state = rest[0], rest[1]
        note = rest[2] if len(rest) > 2 else ""
        row = next((r for r in rows if r["id"] == rid), None)
        if row is None or state not in STATES:
            print(f"unknown id '{rid}' or state '{state}' (states: {list(STATES)})", file=sys.stderr)
            return 2
        old = row["state"]
        row["state"] = state
        stamp = datetime.date.today().isoformat()
        if note:
            row["evidence"] = f"{row['evidence']} | {stamp}: {note}"
        problem = problems(rows)
        if problem:
            print("\n".join(problem), file=sys.stderr)
            return 1
        write_rows(rows)
        existing = MD_PATH.read_text(encoding="utf-8") if MD_PATH.exists() else ""
        log = existing.split("## Change log")[1].strip().splitlines() if "## Change log" in existing else []
        log.append(f"- {stamp}: {rid} {old} -> {state}" + (f". {note}" if note else ""))
        text = render(rows).split("## Change log")[0] + "## Change log\n\n" + "\n".join(ln for ln in log if ln.strip()) + "\n"
        MD_PATH.write_text(text, encoding="utf-8")
        return 0
    print(f"unknown command '{cmd}'", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

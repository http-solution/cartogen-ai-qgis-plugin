"""The readiness panel text (PLAN-023 R1-3), pure Python: what the plugin can and cannot do for the chosen persona(s), generated from the persona files so the screen can never say more than the files do.

The Settings and onboarding pickers show this text under the two persona dropdowns. Headings, in this order, only when they have entries:
  Built and seen working        capabilities a live run saw working (none until docs/LIVE_RESULTS.json records one)
  Available (checked by tests)  the tool exists and an automatic test covers it; no person has necessarily seen it on real data
  Out of scope / Declined       with the reason
Not shown to users (release 1.20 rule, owner 2026-12-04: "no missing features or planned activities"): the "not built" entries. They stay in the persona files and in docs/PERSONA_CATALOGUE.md as the roadmap, so the screen says
only what the product can do or deliberately does not do; it never promises a feature that does not exist.
The secondary persona, when chosen, follows the primary under its own title. No persona hides or blocks a tool: the text says so once at the end."""
from . import get

HEADINGS = (("built", "Built and seen working"), ("CI-checked", "Available (checked by automatic tests)"), ("not built", "Not built yet"), ("out of scope", "Out of scope"), ("declined", "Declined"))
USER_STATES = ("built", "CI-checked", "out of scope", "declined")      # the "not built" state is roadmap data, not shown on the screen
NOTE = "Every tool stays available whichever persona is chosen; the choice only changes which tools are suggested first and how the assistant words its guidance."


def _line(item):
    text = item["capability"]
    state = item["state"]
    if state == "not built":
        # LR-19 / row R1-H1: two items carry since="user-supplied only" (licensed data the user must bring), which printed "due in user-supplied only".
        # A release label (R5, 1.23.0) is a "due in"; anything else is a plain status and is shown as written.
        since = str(item["since"])
        text += f" - due in {since}" if since[:1].isdigit() or (since[:1] in "Rr" and since[1:2].isdigit()) else f" - {since}"
        if item.get("reason"):
            text += f" ({item['reason']})"
    elif state in ("out of scope", "declined"):
        text += f" - {item['reason']}"
    elif item.get("tool"):
        text += f" [{item['tool']}]"
    return text


def sections(persona):
    """[(heading, [line, ...])] for one persona dict, in HEADINGS order, empty groups left out. Pure."""
    out = []
    for state, heading in HEADINGS:
        if state not in USER_STATES:
            continue
        lines = [_line(item) for item in persona["readiness"] if item["state"] == state]
        if lines:
            out.append((heading, lines))
    return out


def persona_text(persona_id, title=None, source_lines=None):
    """The text block of one persona, or '' for an unknown id. `source_lines` are the data sources the persona can read, as ready-made lines (the caller, in the UI layer, gets them from the data-source catalogue; this package may not import the agent). Pure."""
    persona = get(persona_id)
    if persona is None:
        return ""
    parts = [f"{title or persona['label']}: {persona['label']}" if title else persona["label"], persona["summary"]]
    for heading, lines in sections(persona):
        parts.append(f"{heading}:")
        parts.extend(f"  - {line}" for line in lines)
    if source_lines:
        parts.append("Data it can read:")
        parts.extend(f"  - {line}" for line in source_lines)
    if persona.get("guardrails"):
        parts.append("The assistant will:")
        parts.extend(f"  - {g}" for g in persona["guardrails"])
    return "\n".join(parts)


def panel_text(primary, secondary="", sources_for=None):
    """The full panel for the chosen primary and optional secondary persona (ids). `sources_for(persona_id)` returns that persona's data-source lines, or is None to leave the section out. Pure."""
    lines = sources_for or (lambda _persona_id: None)
    blocks = [persona_text(primary, "Primary", lines(primary))]
    if secondary and secondary != primary:
        blocks.append(persona_text(secondary, "Secondary", lines(secondary)))
    blocks = [b for b in blocks if b]
    return ("\n\n".join(blocks) + "\n\n" + NOTE) if blocks else ""

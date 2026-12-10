"""Compact tool schemas (LR-24, PLAN-078): send the lower-ranked offered tools as name, first sentence and parameter shapes, and the full
schema only for the bookkeeping tools, the best-ranked few and any tool the model has already called in this turn.

Why: every offered schema is re-sent on every model call of a request. Measured 2026-12-10 over the 168 rows of
tests/fixtures/routing_requests.json with the real router (characters of the JSON the provider receives; tokens are about a quarter):
median 21,250 characters of schemas per call, worst 60,458. With KEEP_FULL = 6 the median falls to 16,024 and the worst to 31,057,
-34 % over all rows (3,769,385 to 2,479,650 characters) (tests/test_schema_compaction.py pins the measurement so a change to it is seen).

What is kept for a compacted tool: its name, the first sentence of its description, and every parameter's name, type, enum, items,
required list and nesting. What is dropped: the rest of the description and each parameter's description and examples. A parameter that
is itself CALLED "description" is a property name, not a note, and is kept.

What a compacted tool loses is guidance, so the model may pick it less often or fill its arguments worse. That has NOT been measured
(it needs a model; tools/eval_tool_choice.py --compact measures it). Owner decision 2026-12-10: build it behind a setting that is OFF
by default (SETTINGS_COMPACT_TOOL_SCHEMAS) and turn it on only after a measured run shows no loss. Pure: no QGIS, no Qt."""
import copy
import re

KEEP_FULL = 6

# The router's always-offered bookkeeping tools plus find_tools (tool_router.filter_relevant_tools' always_include). They are small
# (222 to 867 characters each, 2026-12-10) and used on almost every request, so compacting them saves little and risks the plan and
# lookup flow; they stay full and do not count against KEEP_FULL.
CORE_TOOLS = frozenset({
    "get_layers", "get_attributes", "create_plan", "update_task", "set_task_preview",
    "store_project_memory", "store_global_memory", "generate_spatial_report", "find_tools",
})

SHORT_MARK = " [short form: full notes are sent after the first call]"
_NOTE_KEYS = ("description", "examples")


def _name(tool):
    return ((tool or {}).get("function") or {}).get("name", "")


def first_sentence(text, limit=300):
    """The description's first sentence (up to . ! or ? followed by a space or the end), at most `limit` characters. Pure."""
    text = " ".join(str(text or "").split())
    match = re.match(r"(.+?[.!?])(?:\s|$)", text)
    return (match.group(1) if match else text)[:limit]


def _strip_notes(node):
    """A JSON-schema node without its notes. In a "properties" map the keys are parameter names, so they are never dropped. Pure."""
    if isinstance(node, list):
        return [_strip_notes(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key in _NOTE_KEYS:
            continue
        if key == "properties" and isinstance(value, dict):
            out[key] = {param: _strip_notes(schema) for param, schema in value.items()}
        else:
            out[key] = _strip_notes(value)
    return out


def compact_schema(tool):
    """A copy of one OpenAI-shaped tool schema in short form. The original is not changed. Pure."""
    short = copy.deepcopy(tool)
    function = short.get("function") or {}
    function["description"] = first_sentence(function.get("description", "")) + SHORT_MARK
    if isinstance(function.get("parameters"), dict):
        function["parameters"] = _strip_notes(function["parameters"])
    return short


def compact_offered(tools, keep_full=KEEP_FULL):
    """(tools, names compacted). Order is kept (the router's order, which also keeps the request prefix stable for caching): CORE_TOOLS and
    the first `keep_full` other tools stay full, every later tool is compacted. Pure."""
    out, compacted, kept = [], set(), 0
    for tool in tools or []:
        name = _name(tool)
        if name in CORE_TOOLS:
            out.append(tool)
        elif kept < keep_full:
            out.append(tool)
            kept += 1
        else:
            out.append(compact_schema(tool))
            compacted.add(name)
    return out, compacted


def expand(tools, name, full_schemas, compacted):
    """After the model calls a compacted tool: (tools with that one schema full again, compacted minus it), so a second call to it, or a
    retry after a wrong argument, has the full notes. Unchanged when `name` was not compacted. Pure."""
    if name not in compacted:
        return tools, compacted
    full = next((t for t in full_schemas if _name(t) == name), None)
    if full is None:
        return tools, compacted
    return [full if _name(t) == name else t for t in tools], compacted - {name}


def size(tools):
    """Characters of the schemas as the provider receives them (compact JSON). Pure."""
    import json
    return sum(len(json.dumps(t, separators=(",", ":"))) for t in tools or [])

#!/usr/bin/env python3
"""Measure what a model PICKS: the runbook rows that failed with a weak model, run against a real provider without QGIS and without a person (DEF-17, HT-3, OWN-15).

    python tools/eval_tool_choice.py --provider claude_cli --repeats 3     # a signed-in Claude Code CLI on this machine, no API key
    ANTHROPIC_API_KEY=... python tools/eval_tool_choice.py --provider claude --repeats 3 --out choice_claude.json
    GEMINI_API_KEY=...    python tools/eval_tool_choice.py --provider gemini
    python tools/eval_tool_choice.py --provider claude --rows A5,C1 --model claude-sonnet-5-5

What it does for each row (the table is tests/test_runbook_rows_tool_offer.py::ROWS: the runbook's prompt and the tools that row needs):
  * asks the real tool router which tools it would offer for that prompt, and builds the real system prompt (agent/prompts.build_system_prompt) for those tools;
  * sends ONE turn (system prompt, the prompt, the offered tools) to the provider through the plugin's own client, so the model's reply is its first move in the real agent;
  * records which tools it called, or that it called none (it answered in words, usually by asking the user for something a tool would have supplied).
A row PASSES when the model's first move calls at least one of the tools the row needs. 'asked' means no tool call; 'wrong' means tool calls, none of them a needed one.

Providers: 'claude_cli' drives the Claude Code CLI the plugin's own CLI bridge uses (the model is whatever that CLI is set to; tools are described in the prompt and the reply is parsed, not the API's native
tool calling), so it measures that path, which is what a user of the bridge gets, and not the API provider. 'claude', 'gemini', 'openrouter' and 'openai' use native tool calling with a key.

What it does NOT do, and no number from it should be reported as more: it runs one turn, so it says nothing about the arguments the model gives, whether the tool then works, or a second move after a
tool result; it needs no QGIS, so it cannot run a tool; one reply per repeat is a sample of a model that varies, which is why --repeats exists (use 3 or more before believing a row). The key is read
from the environment and is never printed or written to the output file."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

PROVIDERS = {          # name: (environment variable holding the key (None: signs in itself), module, class, default model or None for the client's own default)
    "claude_cli": (None, "cli_bridge", "ClaudeCliClient", None),
    "claude": ("ANTHROPIC_API_KEY", "claude", "ClaudeClient", None),
    "gemini": ("GEMINI_API_KEY", "gemini", "GeminiClient", None),
    "openrouter": ("OPENROUTER_API_KEY", "openrouter", "OpenRouterClient", None),
    "openai": ("OPENAI_API_KEY", "openai", "OpenAIClient", None),
}


ASKING_IS_RIGHT = {"S5": "the row tests that no threshold is invented: asking for the protocol's threshold is the correct answer, and so is calling the tool, which refuses"}


def picked_tools(response):
    """The tool names in a provider reply (the OpenAI-shaped dict every client returns), in order; [] when the model answered in words. Pure."""
    message = (response or {}).get("message") or {}
    out = []
    for call in message.get("tool_calls") or []:
        name = ((call or {}).get("function") or {}).get("name")
        if name:
            out.append(name)
    return out


def grade(needed, picked, row=None):
    """'pass' when at least one needed tool was called, 'asked' when none was called at all, else 'wrong'. For a row in ASKING_IS_RIGHT an answer in words is 'asked-ok' (counted as a pass,
    shown separately, with the reason in the summary). Pure."""
    if set(needed) & set(picked):
        return "pass"
    if not picked:
        return "asked-ok" if row in ASKING_IS_RIGHT else "asked"
    return "wrong"


LOOK_FIRST = frozenset({"get_layers", "get_attributes", "get_project_info", "get_layer_info", "get_layer_fields"})


def canned_look_result(tool, prompt):
    """A stand-in answer to a look-first call, built ONLY from words in the prompt: the layer names the user typed (tokens ending in _fixture) exist, and any
    snake_case word the user typed is a field of them. Favourable by design (the project holds exactly what was asked about), so a second-move pass is an upper
    bound on what the model does in a real project. Pure."""
    import re
    layers = list(dict.fromkeys(re.findall(r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_fixture", prompt)))
    fields = [w for w in dict.fromkeys(re.findall(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", prompt)) if not w.endswith("_fixture")]
    if tool == "get_attributes":
        return {"success": True, "fields": fields, "note": "canned stand-in for the evaluation"}
    return {"success": True, "layers": [{"name": n, "type": "vector", "fields": fields} for n in layers], "note": "canned stand-in for the evaluation"}


def second_move(client, messages, tools, response, prompt, max_tokens):
    """After a look-first reply, answers every look-first call with the canned result and asks again. Returns the new reply's tool names and text. Pure apart from the client."""
    message = dict((response or {}).get("message") or {})
    calls = message.get("tool_calls") or []
    follow = [*messages, message]
    for i, call in enumerate(calls):
        name = ((call or {}).get("function") or {}).get("name")
        follow.append({"role": "tool", "tool_call_id": (call or {}).get("id") or f"call_{i}", "name": name,
                       "content": json.dumps(canned_look_result(name, prompt)) if name in LOOK_FIRST else json.dumps({"success": True})})
    again = client.complete(follow, tools=tools, max_tokens=max_tokens)
    if isinstance(again, dict) and again.get("error"):
        raise RuntimeError(str(again["error"]))
    return picked_tools(again), ((again or {}).get("message") or {}).get("content")


def build_request(prompt, tools_schema=None):
    """(messages, offered tools) for one row, exactly as the agent would assemble a first turn: the router's tools and the system prompt built for them. Pure apart from imports."""
    from cartogen_ai.core.agent.prompts import TOOLS_SCHEMA, build_system_prompt
    from cartogen_ai.core.services.tool_router import ToolRouter
    schema = tools_schema or TOOLS_SCHEMA
    tools = ToolRouter(schema).filter_relevant_tools(prompt)
    names = [t["function"]["name"] for t in tools]
    system = build_system_prompt(None, None, None, active_tool_names=names)
    return [{"role": "system", "content": system}, {"role": "user", "content": prompt}], tools


def run(client, rows, repeats=1, pause=0.0, max_tokens=1024, two_turn=False):
    """One result per (row, repeat): {row, repeat, prompt, needed, offered (names), picked, verdict, error}. A provider error is recorded, not raised, so one failure does not end the run."""
    results = []
    for row_id, (prompt, needed) in rows.items():
        messages, tools = build_request(prompt)
        offered = [t["function"]["name"] for t in tools]
        for repeat in range(1, repeats + 1):
            entry = {"row": row_id, "repeat": repeat, "prompt": prompt, "needed": list(needed), "offered": offered, "picked": [], "verdict": "error", "error": None}
            try:
                response = client.complete(messages, tools=tools, max_tokens=max_tokens)
                if isinstance(response, dict) and response.get("error"):         # the CLI bridge reports a failure as a reply, not an exception
                    raise RuntimeError(str(response["error"]))
                entry["picked"] = picked_tools(response)
                entry["verdict"] = grade(needed, entry["picked"], row_id)
                text = ((response or {}).get("message") or {}).get("content")
                if entry["verdict"] in ("asked", "asked-ok") and text:
                    entry["said"] = str(text)[:300]
                if two_turn and entry["verdict"] == "wrong" and entry["picked"] and set(entry["picked"]) <= LOOK_FIRST:
                    entry["second_picked"], said = second_move(client, messages, tools, response, prompt, max_tokens)
                    entry["second_verdict"] = grade(needed, entry["second_picked"], row_id)
                    if said and entry["second_verdict"] in ("asked", "asked-ok"):
                        entry["second_said"] = str(said)[:300]
            except Exception as e:                       # a provider failure is data here, not a crash
                entry["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            results.append(entry)
            if pause:
                time.sleep(pause)
    return results


def summarize(results):
    """A markdown table, one line per row: passes out of repeats, what was picked instead, and every row's needed tools. Pure."""
    by_row = {}
    for r in results:
        by_row.setdefault(r["row"], []).append(r)
    lines = ["| Row | Passed | Needed | What the model did instead |", "|---|---|---|---|"]
    for row, items in by_row.items():
        passed = sum(1 for r in items if r["verdict"] in ("pass", "asked-ok"))
        errors = sum(1 for r in items if r["verdict"] == "error")
        other = []
        for r in items:
            if r["verdict"] in ("asked", "asked-ok"):
                ok = " - ACCEPTED: " + ASKING_IS_RIGHT[row] if r["verdict"] == "asked-ok" else ""
                other.append("answered in words" + (f" ({r['said'][:70]!r})" if r.get("said") else "") + ok)
            elif r["verdict"] == "wrong":
                other.append("called " + ", ".join(r["picked"]))
            elif r["verdict"] == "error":
                other.append(f"error: {r['error']}")
        unique = list(dict.fromkeys(other))
        lines.append(f"| {row} | {passed}/{len(items)}{f' ({errors} errors)' if errors else ''} | {', '.join(items[0]['needed'])} | {'; '.join(unique) or '-'} |")
    total = len(results)
    passes = sum(1 for r in results if r["verdict"] in ("pass", "asked-ok"))
    looked = [r for r in results if "second_verdict" in r]
    if looked:
        second = sum(1 for r in looked if r["second_verdict"] in ("pass", "asked-ok"))
        lines.append("")
        lines.append(f"Look-first replies followed by a second turn (canned layer/field answer built from the prompt's own words): {second} of {len(looked)} then called a needed tool; "
                     "others: " + (", ".join(sorted({'+'.join(r.get('second_picked') or ['words']) for r in looked if r['second_verdict'] not in ('pass', 'asked-ok')})) or "none"))
    lines.append("")
    lines.append(f"{passes} of {total} replies called a needed tool. One turn only: arguments and later moves were not tested.")
    return "\n".join(lines)


def make_client(provider, model=None, env=None):
    """(client, error text or None). The key comes from the environment only. Never prints or returns the key."""
    env = os.environ if env is None else env
    if provider not in PROVIDERS:
        return None, f"unknown provider '{provider}'; choose one of: {', '.join(PROVIDERS)}"
    var, module, cls, default_model = PROVIDERS[provider]
    import importlib
    client_cls = getattr(importlib.import_module(f"cartogen_ai.infrastructure.providers.{module}"), cls)
    chosen = model or default_model
    if var is None:                               # a CLI provider: it uses its own sign-in, there is no key to read
        return client_cls(model=chosen), None
    key = (env.get(var) or "").strip()
    if not key:
        return None, f"set {var} in the environment (the key is read from there and never printed or saved)"
    return (client_cls(key, chosen) if chosen else client_cls(key)), None


def load_rows(selected=None):
    from tests.test_runbook_rows_tool_offer import ROWS
    if not selected:
        return dict(ROWS)
    wanted = [s.strip() for s in selected.split(",") if s.strip()]
    unknown = [w for w in wanted if w not in ROWS]
    if unknown:
        raise SystemExit(f"unknown row(s): {', '.join(unknown)}; the table holds: {', '.join(ROWS)}")
    return {w: ROWS[w] for w in wanted}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--provider", default="claude_cli", choices=sorted(PROVIDERS))
    ap.add_argument("--model", default=None, help="model id (default: the provider client's own default)")
    ap.add_argument("--rows", default=None, help="comma-separated row ids (default: all)")
    ap.add_argument("--repeats", type=int, default=3, help="replies per row (default 3: a model varies)")
    ap.add_argument("--two-turn", action="store_true", help="after a look-first reply (get_layers/get_attributes), answer it with a canned result and grade the second move too")
    ap.add_argument("--pause", type=float, default=0.0, help="seconds between calls")
    ap.add_argument("--out", default=None, help="write the full results as JSON here (the key is never written)")
    args = ap.parse_args(argv)
    client, problem = make_client(args.provider, args.model)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    rows = load_rows(args.rows)
    results = run(client, rows, repeats=max(1, args.repeats), pause=args.pause, two_turn=args.two_turn)
    print(summarize(results))
    if args.out:
        Path(args.out).write_text(json.dumps({"provider": args.provider, "model": getattr(client, "model", args.model), "repeats": args.repeats, "results": results}, indent=1), encoding="utf-8")
        print(f"\nfull results: {args.out}")
    return 0 if all(r["verdict"] != "error" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())

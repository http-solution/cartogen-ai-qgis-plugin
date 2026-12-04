# Cartogen AI tool-choice benchmark: scoring definition

Written BEFORE any table (LEAD-5): what is measured, how a row is scored, and what a number does not mean. A result file is accepted into the public table only if it follows this definition.

## What is measured
For each case the harness `tools/eval_tool_choice.py` builds the first turn the real agent would send (the real system prompt and the tools the real router offers for that prompt) and sends it to one provider through the plugin's own client. It records the tools the model called first.

## Cases
The cases are `tests/test_runbook_rows_tool_offer.py::ROWS` (10 rows: A5, A6, C1, C3, C4, C6, D3, D4, E2, S5). Each has a plain-language prompt and the tools that satisfy it. Cases are only ever added, never removed or reworded after a result is published; a reworded case is a new case with a new id.

## Scoring (one reply = one sample)
| Verdict | Meaning | Counts as |
|---|---|---|
| pass | the reply called at least one needed tool | 1 |
| asked-ok | no tool call, on a row where asking is the correct answer (S5: no threshold may be invented) | 1 |
| asked | no tool call, on any other row | 0 |
| wrong | tools called, none of them needed | 0 |
| error | the provider returned an error | excluded and counted separately |

Second move (`--two-turn`, optional): when the first move is only a look at the project (get_layers, get_attributes), it is answered with a canned result built from the prompt's own words and the second reply is scored the same way. A second-move score is reported separately and never added to the first-move score. A second move that asks for an input the canned project lacks is a limit of the canned project, not of the model.

## Reporting rules
- At least 3 repeats per row; the table shows passes out of replies.
- State provider, model, path (native tool calling, or the CLI bridge that describes tools in the prompt), date and repeats.
- One turn only: arguments, tool success and later steps are not tested; no number here says a model completes a task.
- Rows are never pooled across providers into one headline number.
- The table is regenerated from result files by `tools/benchmark_report.py`; nothing is typed by hand.

## What a number does not mean
It is not a measure of answer quality, of safety, or of behaviour on your data. It measures which tool a model reaches for first on ten fixed prompts.

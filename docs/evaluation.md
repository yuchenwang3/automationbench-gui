# Evaluation

## One episode

`cuanything.evaluate.evaluate(task, policy)` starts a fresh local workbench. The policy is a callable that receives an [Observation](../cuanything/evaluate.py). Its fields are `instruction`, `system_prompt`, `png`, `width`, `height`, `step` and `max_steps`. The source prompt’s tool-turn budget is removed. Screens are 1920 × 1080 PNGs. The default budget is 400 actions, with steps numbered from one.

Return one action dictionary per step, or return `None` to stop and grade. The [input validator](../cuanything/input_policy.py) checks each action before the browser executes it.

| Action | Example |
| --- | --- |
| Click | `{"action": "click", "x": 320, "y": 180}` |
| Move | `{"action": "move", "x": 450, "y": 300}` |
| Drag | `{"action": "drag", "from_xy": [400, 300], "to_xy": [450, 300]}` |
| Scroll | `{"action": "scroll", "x": 400, "y": 500, "dx": 0, "dy": 320}` |
| Type | `{"action": "type", "text": "Example"}` |
| Press a key | `{"action": "key", "keys": "Enter"}` |
| Wait | `{"action": "wait", "seconds": 1}` |

The policy interface supplies pixels and task text. The evaluator keeps the browser and grading state. This local Python adapter expects trusted policy code. Independent evaluation of untrusted agents requires a separate isolation boundary.

## Run a set of tasks

`task_ids()` returns the 600 scored task IDs in source order. Calling `task_ids(scored_only=False)` also includes the 200 practice tasks. The example below evaluates a no-action baseline on one scored task per domain. Replace `new_policy` with a factory that constructs a fresh agent for each episode.

```python
from pathlib import Path
from cuanything.benchmark import run_suite
from cuanything.evaluate import task_ids

def new_policy():
    return lambda observation: None

sample = {}
for task in task_ids():
    sample.setdefault(task.split("-")[0], task)

summary = run_suite(new_policy, Path("runs/six.jsonl"), tasks=sample.values())
print(summary)
```

Omit `tasks` to run all scored AutomationBench workflows. Every run writes to a new file. Each completed episode contributes one JSON line. Execution stops at the first error, leaving the completed rows available for inspection. The caller should report task coverage and any failures. Do not treat an interrupted run as a complete evaluation.

## Read a score

- **Full** is the percentage of workflows where the source grader awards full credit.
- **Partial** is the mean of each workflow’s partial credit, expressed as a percentage. Each workflow has equal weight.
- **At limit** counts episodes that used their entire action budget. Reaching the cap does not imply a failed task.
- **Operations** counts workbench calls. One operation can require several clicks and keystrokes.
- **OfficeQA exact** is the share of answers accepted by the OfficeQA scorer at zero tolerance. Score these library tasks separately.

The batch evaluator rejects duplicate IDs, mixed budgets, mixed renderers, practice tasks and episodes with flagged operations. Use separate files for each configuration. Record the policy revision, model settings, dependency versions and task split alongside your results.

## What is reproducible here?

| Component | Scope |
| --- | --- |
| AutomationBench | Task export, schema-to-form conversion, REST execution and grading with the pinned upstream dependency |
| GUI | Local browser, validated physical inputs, screenshot observations, typed-tool controls and readback tests |
| Renamed variants | A deterministic mapping per task. Initial assertion results are compared before and after renaming. A fallback is explicitly marked if a rewrite cannot be used. |
| OfficeQA | An importer for an authorized snapshot, a local search index, the library UI and the original scorer |
| Reported numbers | Aggregate GUI scores and paired counts from arXiv v1. The standard-library check recomputes paired margins. |

The published AutomationBench GUI runs use the REST profile and native operation results. The matched API and GUI runs shared task IDs, starting states and graders, while service coverage, agent loops and budgets differed. Only DeepSeek V4.1 Flash has the task-level paired counts in Table 3. The paper evaluates APIs and GUIs. It contains no controlled CLI comparison.

The [paper and its supplement](https://arxiv.org/pdf/2612.02927v1) describe the model-specific configurations. This portable implementation supplies a local adapter. Model-provider orchestration, archived model traces and historical agent revisions are outside its scope. A run with a new policy is a new experiment. The separately generated renamed variants use a new deterministic seed and are excluded from the reported original-task comparison.

See the [reproduction guide](analysis.md) for source checks, a paired browser replay and comparisons between your own JSONL files.

## Verify locally

```bash
.venv/bin/python -m pytest -q tests/test_evaluate.py
.venv/bin/python -m pytest -q tests/test_gui.py::test_scored_solution_through_broker
.venv/bin/python -m pytest -q tests/test_officeqa.py
python3 scripts/check_results.py
```

The first group checks the task split, screenshot adapter, stopping rules and all 600 initial REST scores. The second completes a specific sales workflow through the typed GUI, using both the original and renamed variants. The last group exercises a synthetic OfficeQA library through answer submission. Test helpers can locate controls using the page structure. The agent interface receives screenshots.

[Back to the README](../README.md)

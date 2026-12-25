# Reproduce the checks

The commands below use the local simulator and the original grader. After [setup](setup.md), run them from the repository root. They need no provider credentials. The [paper](https://arxiv.org/abs/2612.02927) reports separate model experiments.

## Check the workflow export

```bash
.venv/bin/python -m analysis.verify_tasks
.venv/bin/python -m analysis.workspace
.venv/bin/python -m analysis.plugin_audit --output runs/plugins.json
```

| Check | Expected result on a fresh checkout |
| --- | --- |
| [Workflow export](../analysis/verify_tasks.py) | 800 source rows, including 100 scored tasks in each of six domains and 200 practice tasks |
| Renamed variants | 788 rewritten, 12 with nothing to rename. All 9,855 initial assertion outcomes agree. |
| [REST forms](../analysis/workspace.py) | 786 operations across 47 services, including 306 reads and 480 writes. The scored tasks use 43 services. |
| Untouched tasks | 0 of 600 workflows completed, 0 of 5,729 scored checks passed |
| [Typed tools](../analysis/plugin_audit.py) | 48 service specifications match the generator, covering 560 typed tools. The Treasury Library adds one separate specification. |

The export check reconstructs each task’s instructions, initial state, assertions and allowed apps from the pinned source. It also regenerates each renamed task and its mapping, then compares initial assertion outcomes. An exception in the source grader stops the check. Initial agreement alone cannot establish that every workflow has a solution.

The two assertion totals cover different sets. The first includes initial assertions across all tasks, including practice tasks and guard conditions. The second counts the checks that contribute to the score of the 600 evaluated workflows. The REST catalog counts operation forms, including unavailable entries. Each task sees a subset of services plus utility cards. The typed-tool catalog is a separate interface.

To preview the mapping for one task without rewriting files, run `.venv/bin/python -m cuanything.perturb --task sales-0002 --show`. To write a separate export, pass a fresh directory with `--output`. The plugin report also requires a new file.

## Compare the simulator and the GUI

```bash
.venv/bin/python -m analysis.form_replay
.venv/bin/python -m pytest -q tests/test_form_replay_gui.py
```

1. [Spreadsheet replay](../analysis/form_replay.py) starts two copies of a fictional spreadsheet. It looks up a row and clears a cell. One copy receives the original simulator calls and the other receives the corresponding form values. Both responses and the full state must match after each operation. This exercises the form adapter in memory.
2. [Sales replay](../tests/test_form_replay_gui.py) runs a fixed example on the original and renamed `sales-0002` tasks. A test locates onscreen controls, clicks them and types into the REST forms. It updates an opportunity and creates a note. The source call and the browser action must advance the official grade from 0 to 1/4 to 4/4. The check compares scores because the simulator generates IDs and timestamps independently.

These examples test particular transformations. The paper’s 60-workflow replay study used additional trajectories. The examples do not reconstruct those trajectories or evaluate a model. See [evaluation](evaluation.md) to supply a screenshot policy.

## Compare two runs by task ID

To try the file format, run the same no-action policy twice on two tasks. Use new filenames for each run.

```bash
.venv/bin/python -m cuanything.benchmark --limit 2 --output runs/a.jsonl
.venv/bin/python -m cuanything.benchmark --limit 2 --output runs/b.jsonl
.venv/bin/python -m analysis.paired runs/a.jsonl runs/b.jsonl
```

Both no-action runs should leave the two workflows incomplete. For actual comparisons, use [run_suite](../cuanything/benchmark.py) or provide one JSON object per line. The minimum fields are a string `task` ID and a boolean `passed`. Use only scored original tasks. If present, `partial_credit` is a fraction in [0, 1]. Include it for every row in a file. Include `stop_reason` throughout a file to report how often the agent hit its limit.

[The comparison](../analysis/paired.py) matches by ID and rejects missing or repeated IDs, mixed configurations within a file, invalid scores, and flagged operations. The two files can use different budgets and renderers. Record those differences in your report. The output counts successes in both, first only, second only and neither. The signed difference is first minus second in percentage points. Check `paired_tasks` before treating a sample as a full run.

## Verify the published arithmetic

```bash
python3 scripts/check_results.py
```

This command works without setup. [Table 3](https://arxiv.org/pdf/2612.02927v1#page=6) gives the DeepSeek V4.1 Flash counts below.

| | GUI completed | GUI incomplete | Total |
| :--- | ---: | ---: | ---: |
| API completed | 47 | 290 | 337 |
| API incomplete | 8 | 255 | 263 |
| Total | 55 | 545 | 600 |

The [check](../scripts/check_results.py) validates the four [published cells](../results/paired.csv) and recomputes the API and GUI completion rates, 56.17% and 9.17%. It checks the GUI margin against the [aggregate scores](../results/results.csv). These files contain no per-task model traces. The 47 percentage point difference describes two agent configurations with different budgets, loops and service coverage.

[Back to the README](../README.md)

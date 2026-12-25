# Local setup

## Install

From the checkout root, run `bash scripts/setup.sh`. The script needs Git and [uv](https://docs.astral.sh/uv/). Its first run needs network access for Python, the pinned source checkout, Python packages and a headless browser. The script creates the following local files.

| Path | Contents |
| --- | --- |
| `vendor/automationbench/` | [AutomationBench 1.0.6](https://github.com/zapier/AutomationBench/tree/6d210543b7a046f0f451c828cd2dadef774276eb) |
| `.venv/` | Python 3.13 and the dependencies in [uv.lock](../uv.lock) |
| `tasks/` | 600 scored workflows and 200 simple practice tasks |
| `tasks_renamed/` | Consistently renamed variants and their mappings |
| `plugins/` | Local application specifications for typed tools and the Treasury Library |

Existing generated tasks are validated and retained. Move an old export aside before regenerating it. If the vendor checkout differs from the pinned revision, setup stops without resetting local changes.

The [REST workbench](../cuanything/rest_backend.py) builds operation forms from upstream endpoint definitions. To use the separate typed-tool interface, start the demo with `--tool-contract automationbench-1.0.6`. The paper’s AutomationBench-GUI results use `automationbench-rest-1.0.6`, the default for the demo and evaluation entry points.

## Browser choices

Setup installs the Chromium headless shell matched to the locked Playwright version. On Linux, system browser libraries may also be required. See the [Playwright browser installation guide](https://playwright.dev/python/docs/browsers).

To use an existing Chrome executable, set `CUANYTHING_CHROME` in the same terminal before setup and leave it set while running tests. For example, on macOS you can run the following commands.

```bash
export CUANYTHING_CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
bash scripts/setup.sh
.venv/bin/python -m pytest -q
```

Playwright starts a fresh browser context for each evaluation. Demo mode shows grading controls and is limited to the local machine. Keep it separate from agent evaluation.

## Optional OfficeQA library

1. Review the access terms on the [Databricks OfficeQA dataset page](https://huggingface.co/datasets/databricks/officeqa). Use an authorized copy of the Full and Pro splits and the transformed Treasury Bulletins. The archive is several hundred megabytes.
2. Place the two CSV files and the transformed issues in the layout below. The builder expects the original OfficeQA Full and Pro splits with 246 and 133 rows respectively, and 697 issues. The separate Pro V2 corpus has a different format.
3. Build the local index. The builder needs SQLite with FTS5 support. It creates `tasks_officeqa/` and `data_officeqa/` and refuses to replace either directory.

```text
officeqa/
├── officeqa_full.csv
├── officeqa_pro.csv
└── treasury_bulletins_parsed/
    └── transformed/
        └── *.txt
```

```bash
.venv/bin/python -m cuanything.build_officeqa /path/to/officeqa
.venv/bin/python -m cuanything.server --demo --task "$(head -n 1 tasks_officeqa/full.txt)"
```

The library lets you search the text, open an issue, read the surrounding lines and submit a final answer. The [scorer](../cuanything/officeqa_reward.py) compares the last submitted answer at zero tolerance. The release tests use a fictional bulletin so they can run without access to the dataset.

Keep the downloaded material and all generated files outside version control. Please follow the [upstream terms](../THIRD_PARTY_NOTICES.md) for the dataset, including restrictions on the use of answer keys.

[Back to the README](../README.md)

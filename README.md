# AutomationBench-GUI

**[CUAnything: Turning Programmatic Workflows into Computer-Use Environments](https://arxiv.org/abs/2612.02927)**

Yuchen Wang, Xiaoying Xing, Tianyu Liu, Kunyu Shi · Alibaba Group

[Project](https://yuchenwang3.github.io/projects/cuanything/) · [arXiv:2612.02927](https://arxiv.org/abs/2612.02927) · [Paper PDF](https://arxiv.org/pdf/2612.02927v1) · [Reproduction guide](docs/analysis.md) · [Results](results/results.csv) · [BibTeX](citation.bib)

Can an agent complete the same workflow when it has to click and type? AutomationBench-GUI turns the operations in [AutomationBench](https://github.com/zapier/AutomationBench) into forms that an agent can use from screenshots. The original grader checks the resulting state across **600 scored workflows** in six domains.

Try a workflow in your browser, plug in a screenshot policy, or [check how tasks and scores are preserved](docs/analysis.md). The demo and tests run locally without a model API key. The optional [OfficeQA library](docs/setup.md#optional-officeqa-library) takes a separately downloaded dataset.

![The local Mail workbench shows a message search form. Required fields, inclusion modes and help text come from the operation schema.](docs/workbench.png)

## Try the workbench

Use a macOS or Linux machine with Git, Bash and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/yuchenwang3/automationbench-gui.git
cd automationbench-gui
bash scripts/setup.sh
.venv/bin/python -m cuanything.server --demo --task finance-4035
```

Open [the local demo](http://127.0.0.1:8000/). Close the task instructions, choose **Mail → Users · Messages · List**, enter `me` for **User id**, and click **Retrieve**. Use **Instruction** to reopen the goal and **Evaluate** to inspect the checks. **Tasks** loads a fresh workflow. Press Ctrl+C in the terminal to stop the server.

The setup script uses Python 3.13, fetches a pinned AutomationBench checkout, installs locked dependencies and builds 600 scored tasks plus 200 practice tasks. It also generates the optional renamed variants and installs a headless Chromium build. The [setup notes](docs/setup.md) cover existing browsers and the separate OfficeQA download.

## Evaluate an agent

Capture the initial 1920 × 1080 screen and grade the untouched state.

```bash
.venv/bin/python -m cuanything.evaluate --task finance-4035 --screenshot runs/first.png
.venv/bin/python -m cuanything.benchmark --limit 2 --output runs/smoke.jsonl
.venv/bin/python -m pytest -q
```

The first two commands use a no-action policy. They create new output files and refuse to overwrite previous runs. A policy can also act on each screenshot.

```python
from cuanything.evaluate import evaluate

def look_once(observation):
    if observation.step == 1:
        return {"action": "move", "x": 400, "y": 300}
    return None

result = evaluate("finance-4035", look_once, max_steps=10)
print(result)
```

See [Evaluation](docs/evaluation.md) for the input format, multi-task runs, score definitions and reproducibility limits. The local policy runs in the same Python process as the evaluator. Use only trusted implementations.

## Check the conversion

Run these checks from the repository root after setup.

```bash
.venv/bin/python -m analysis.verify_tasks
.venv/bin/python -m analysis.workspace
.venv/bin/python -m analysis.form_replay
.venv/bin/python -m pytest -q tests/test_form_replay_gui.py
```

The [reproduction guide](docs/analysis.md) gives the expected counts, shows how to inspect the typed tools, and explains how to compare two score files by task ID. The sales test submits two writes through the browser and compares the original grader after each one. It uses fixed inputs, so it measures the conversion and supplies no evidence about agent performance.

## What the paper found

On the same 600 AutomationBench workflows, DeepSeek V4.1 Flash completed **337 by API and 55 by GUI**. Both runs used the same starting states and graders. The API agent had 50 model turns. The GUI agent had 400 steps, reaching that limit on 432 workflows. The two configurations also differed in their agent loops and available services.

[Table 2](https://arxiv.org/pdf/2612.02927v1#page=6) reports percentages. The first three score columns refer to AutomationBench. The last column covers 246 OfficeQA questions.

| Model | API full | GUI full | GUI partial | OfficeQA GUI exact |
| :--- | ---: | ---: | ---: | ---: |
| Qwen3.8 Max | 43.50 | 35.50 | 59.77 | 58.54 |
| Kimi K3 | 46.67 | 40.67 | 59.56 | 66.67 |
| GPT-6.1 Sol | 49.3 | 55.83 | 83.23 | 73.58 |
| GPT-6 Astra | 52.0ᵃ | 54.83 | 83.74 | 73.17 |
| Gemini 4 Argon | — | **65.50** | **91.08** | **78.05** |
| DeepSeek V4.1 Flash | 56.17ᵇ | 9.17 | 29.62 | 60.16 |

The API column combines reference results from different sources. ᵃ The source for Astra does not specify the task count. ᵇ The DeepSeek run used the native tool-calling runner. Only this row has paired outcomes in Table 3. The paper gives no API result for Gemini. See [Table 2 and its notes](https://arxiv.org/pdf/2612.02927v1#page=6) for sources and configurations.

[GUI scores](results/results.csv) and [paired counts](results/paired.csv) are the published aggregates. Run `python3 scripts/check_results.py` to check the four paired counts and recompute both margins with the standard library. Re-running the six models requires separate agent implementations and provider access.

## Citation and attribution

Please cite [CUAnything](https://doi.org/10.48550/arXiv.2612.02927) using [BibTeX](citation.bib) or [CITATION.cff](CITATION.cff). Original code is available under [Apache-2.0](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for AutomationBench, the OfficeQA scorer and data access conditions.

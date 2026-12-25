# Third-party notices

## AutomationBench

Zapier, Inc. © 2026. The setup script fetches [AutomationBench 1.0.6](https://github.com/zapier/AutomationBench/tree/6d210543b7a046f0f451c828cd2dadef774276eb) separately. The [upstream MIT license and scope note](licenses/AutomationBench-MIT.txt) apply to Zapier’s original contributions. The scope note distinguishes functional API schema representations and third-party rights.

The local exporter reads the upstream workflows, mock initial states, assertions and tool signatures. It builds task folders, renamed variants and application specifications. `cuanything/rest_extras.py` describes operations from the pinned router. `cuanything/rest_hr_fixes.py` annotates form fields. The workbench uses the upstream REST handlers and grader. Generated exports and the dependency checkout stay local.

## OfficeQA

Copyright (2025) Databricks, Inc. [OfficeQA](https://github.com/databricks/officeqa/tree/7b9a3c154ef9fb40215bb67934afc43e6799de16) identifies `reward.py` as Apache-2.0 software. We include [the scorer](cuanything/officeqa_reward.py) verbatim under a new filename. See the [original license](licenses/OfficeQA-Apache-2.0.txt) and [upstream notice](licenses/OfficeQA-NOTICE.txt).

The separately distributed [Databricks OfficeQA dataset](https://huggingface.co/datasets/databricks/officeqa) identifies its Full and Pro CSV files as [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Downloading the data requires acceptance of its access conditions. The optional builder adds task instructions, answer checks and a searchable local index to an authorized copy. Please preserve attribution, identify transformations and follow the applicable share-alike terms if you share derived material. No OfficeQA question files, gold answers, Treasury corpus or search index are distributed here. The unit tests use a fictional example written for this repository.

## Other dependencies

Python packages are resolved through [uv.lock](uv.lock). The setup script can install Playwright’s Chromium build. Dependencies and browser binaries retain their own licenses and are fetched separately.

The [Apache License, Version 2.0](LICENSE) covers original code in this repository. Third-party materials retain the terms stated above. The paper and benchmark data are distributed separately by their respective authors.

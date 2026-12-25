"""Build the local workbench from the pinned dependency without replacing user files."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from cuanything import PLUGINS_DIR, ROOT, TASKS_DIR, TASKS_RENAMED_DIR, apps, build_tasks, perturb


def inspect_tasks(folder: Path) -> list[dict]:
    index = json.loads((folder / "index.json").read_text())
    ids = {t["id"] for t in index}
    scored = Counter(t["domain"] for t in index if t["scored"])
    expected = {"sales", "marketing", "operations", "support", "finance", "hr"}
    if (
        len(index) != 800
        or len(ids) != 800
        or scored != Counter({name: 100 for name in expected})
        or any(t["domain"] != "simple" for t in index if not t["scored"])
    ):
        raise ValueError(f"Unexpected split in {folder}. Expected 600 scored and 200 practice tasks.")
    for item in index:
        task_id = item["id"]
        task = json.loads((folder / task_id / "task.json").read_text())
        if any(task[field] != item[field] for field in ("id", "scored", "domain", "apps")):
            raise ValueError(f"Inconsistent index for {task_id}")
    return index


def main():
    with TemporaryDirectory(dir=ROOT, prefix=".prepare-") as tmp:
        base = Path(tmp)
        if not TASKS_DIR.exists():
            staged = base / "tasks"
            build_tasks.export(staged)
            inspect_tasks(staged)
            staged.rename(TASKS_DIR)
        original = inspect_tasks(TASKS_DIR)
        print(f"AutomationBench · {len(original)} tasks · 600 scored · 200 practice", flush=True)
        if not TASKS_RENAMED_DIR.exists():
            staged = base / "tasks_renamed"
            perturb.export(staged)
            inspect_tasks(staged)
            staged.rename(TASKS_RENAMED_DIR)
        renamed = inspect_tasks(TASKS_RENAMED_DIR)
        if [i["id"] for i in renamed] != [i["id"] for i in original]:
            raise ValueError("The renamed task index does not match the original export.")
        for source, item in zip(original, renamed, strict=True):
            if any(source[k] != item[k] for k in ("domain", "scored", "apps")):
                raise ValueError(f"Variant metadata differs for {item['id']}")
            if not (TASKS_RENAMED_DIR / item["id"] / "mapping.json").is_file():
                raise ValueError(f"Missing renamed mapping for {item['id']}")
        specs = {name: apps.build_spec(name) for name in apps.SERVICES}
        specs["officeqa"] = {
            "app": "officeqa",
            "label": "Treasury Library",
            "icon": "▤",
            "view": "officeqa",
            "enabled": True,
            "collections": [],
            "hidden_tools": [],
            "record_actions": {},
            "actions": [],
        }
        PLUGINS_DIR.mkdir(exist_ok=True)
        for name, spec in specs.items():
            target = PLUGINS_DIR / f"{name}.json"
            if not target.exists():
                staged = base / target.name
                staged.write_text(json.dumps(spec, indent=1, default=str))
                staged.rename(target)
            if json.loads(target.read_text()).get("app") != name:
                raise ValueError(f"Inconsistent app specification in {target}")
        print(f"Workbench · {len(specs)} app specifications available")


if __name__ == "__main__":
    main()

"""Export AutomationBench tasks into one folder per task: tasks/<id>/task.json.

python -m cuanything.build_tasks            # all 800 (600 scored + 200 simple)
"""

from __future__ import annotations

import argparse
import json

from automationbench.domains import DOMAINS, PUBLIC_DOMAINS
from automationbench.runner import compute_allowed_services, strip_none_values

from cuanything import TASKS_DIR


def task_id(domain: str, example_id: int) -> str:
    return f"{domain}-{int(example_id):04d}"


def export(out=TASKS_DIR) -> list[dict]:
    if out.exists():
        raise FileExistsError(f"{out} already exists. Move it before exporting a new set.")
    out.mkdir(parents=True)
    index = []
    for domain, loader in DOMAINS.items():
        for row in loader():
            info = row["info"]
            info = json.loads(info) if isinstance(info, str) else info
            init = strip_none_values(info.get("initial_state", {}))
            assertions = [strip_none_values(a) for a in info.get("assertions", [])]
            tools = info.get("zapier_tools", [])
            apps = compute_allowed_services(init, assertions, tools)
            prompt = row["prompt"]
            system = next((m["content"] for m in prompt if m["role"] == "system"), "")
            user = "\n\n".join(m["content"] for m in prompt if m["role"] == "user")
            tid = task_id(domain, row["example_id"])
            t = {
                "id": tid,
                "domain": domain,
                "example_id": row["example_id"],
                "scored": domain in PUBLIC_DOMAINS,
                "system_prompt": system,
                "instruction": user,
                "apps": apps,
                "zapier_tools": tools,
                "initial_state": init,
                "assertions": assertions,
            }
            d = out / tid
            d.mkdir()
            (d / "task.json").write_text(json.dumps(t, indent=1, default=str))
            index.append({k: t[k] for k in ("id", "domain", "scored", "apps")})
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return index


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    idx = export()
    sc = sum(t["scored"] for t in idx)
    print(f"exported {len(idx)} tasks ({sc} scored, {len(idx) - sc} simple) -> {TASKS_DIR}")

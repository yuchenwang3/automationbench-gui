"""Verify the exported workflow state, instructions and grader against AutomationBench."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from automationbench.domains import DOMAINS, PUBLIC_DOMAINS
from automationbench.runner import compute_allowed_services, strip_none_values

from cuanything import TASKS_DIR, TASKS_RENAMED_DIR
from cuanything.perturb import _check_all, build_variant
from cuanything.prepare import inspect_tasks


def canonical(value):
    return json.dumps(value, sort_keys=True, default=str, allow_nan=False)


def check_row(task: dict, domain: str, row: dict) -> list[str]:
    """Compare separately reconstructed source fields with one generated task."""
    info = row["info"]
    if isinstance(info, str):
        info = json.loads(info)
    initial = strip_none_values(info.get("initial_state", {}))
    assertions = [strip_none_values(a) for a in info.get("assertions", [])]
    tools = info.get("zapier_tools", [])
    messages = row["prompt"]
    expected = {
        "id": f"{domain}-{int(row['example_id']):04d}",
        "domain": domain,
        "example_id": row["example_id"],
        "scored": domain in PUBLIC_DOMAINS,
        "instruction": "\n\n".join(m["content"] for m in messages if m["role"] == "user"),
        "system_prompt": next((m["content"] for m in messages if m["role"] == "system"), ""),
        "initial_state": initial,
        "assertions": assertions,
        "zapier_tools": tools,
        "apps": sorted(compute_allowed_services(initial, assertions, tools)),
    }
    actual = {**task, "apps": sorted(task["apps"])}
    return [
        field for field, value in expected.items() if canonical(actual.get(field)) != canonical(value)
    ]


def verify(originals: Path = TASKS_DIR, variants: Path = TASKS_RENAMED_DIR) -> dict:
    index = {r["id"]: r for r in inspect_tasks(originals)}
    renamed = {r["id"]: r for r in inspect_tasks(variants)}
    seen = set()
    counts = Counter()
    rewritten = 0
    checked = 0
    for domain, rows in DOMAINS.items():
        for row in rows():
            name = f"{domain}-{int(row['example_id']):04d}"
            if name in seen or name not in index or name not in renamed:
                raise ValueError(f"Duplicate or missing workflow {name}")
            seen.add(name)
            task = json.loads((originals / name / "task.json").read_text())
            if mismatches := check_row(task, domain, row):
                raise ValueError(f"{name} differs in {', '.join(mismatches)}")
            variant = json.loads((variants / name / "task.json").read_text())
            expected, mapping, reason = build_variant(task)
            stored = json.loads((variants / name / "mapping.json").read_text())
            if canonical(variant) != canonical(expected) or canonical(stored) != canonical(mapping):
                raise ValueError(f"{name} differs from a fresh rewrite or its mapping")
            if variant["renamed"] != renamed[name]["renamed"] or reason != renamed[name].get("reason"):
                raise ValueError(f"{name} has inconsistent variant metadata")
            original_results = _check_all(task["initial_state"], task["assertions"])
            variant_results = _check_all(variant["initial_state"], variant["assertions"])
            if original_results != variant_results:
                raise ValueError(f"{name} changed initial assertion outcomes after renaming")
            checked += len(original_results)
            rewritten += int(variant["renamed"])
            counts[domain] += 1
    if seen != set(index) or seen != set(renamed):
        raise ValueError("Task IDs differ from the pinned source")
    return {
        "source_rows_checked": len(seen),
        "scored": sum(counts[k] for k in PUBLIC_DOMAINS),
        "domains": dict(counts),
        "initial_assertions_checked": checked,
        "renamed": rewritten,
        "unchanged_variants": len(seen) - rewritten,
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))

"""Count task-visible operation cards and regrade every untouched REST state."""

from __future__ import annotations

import json
from collections import Counter
from statistics import mean, median

from cuanything import rest_backend
from cuanything.evaluate import task_ids
from cuanything.server import Hub, specs_for
from cuanything.tool_contracts import REST


def distribution(values):
    return {
        "min": min(values),
        "median": median(values),
        "mean": round(mean(values), 2),
        "max": max(values),
    }


def collect():
    catalog = rest_backend.catalog()
    services = {entry["service"] for entry in catalog.values()}
    forms = [rest_backend.form(key, entry) for key, entry in catalog.items()]
    app_counts, card_counts = [], []
    seen = set()
    domains = Counter()
    total_checks = passed_checks = finished = 0
    hub = Hub(False, tool_contract=REST)
    for task in task_ids():
        session = hub.load(task)
        workbench = specs_for(session)
        domains[session.task["domain"]] += 1
        visible = {app["app"] for app in workbench}
        if visible != set(session.task["apps"]):
            raise ValueError(f"Service selection differs for {task}")
        seen.update(visible)
        app_counts.append(len(visible))
        card_counts.append(sum(len(app["actions"]) for app in workbench))
        grade = session.evaluate()
        if grade["grader_error"] or grade["actions"] or not grade["scored_task"]:
            raise ValueError(f"Invalid untouched-state grade for {task}")
        total_checks += grade["n_scored"]
        passed_checks += grade["n_passed"]
        finished += int(grade["passed"])
    return {
        "tasks": len(app_counts),
        "tasks_by_domain": dict(domains),
        "services_in_rest_catalog": len(services),
        "distinct_services_in_scored_tasks": len(seen),
        "operations": len(forms),
        "read_forms": sum(f["kind"] == "read" for f in forms),
        "write_forms": sum(f["kind"] == "write" for f in forms),
        "form_fields": sum(len(f["fields"]) for f in forms),
        "apps_per_task": distribution(app_counts),
        "cards_per_task_including_utilities": distribution(card_counts),
        "untouched": {
            "checks": total_checks,
            "passed_checks": passed_checks,
            "completed_tasks": finished,
        },
    }


if __name__ == "__main__":
    print(json.dumps(collect(), indent=2))

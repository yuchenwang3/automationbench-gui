"""Evaluate a fixed set of AutomationBench tasks with one fresh policy per episode."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Iterable
from dataclasses import asdict
from pathlib import Path
from statistics import mean

from cuanything.evaluate import Policy, Result, evaluate, task_ids


def summarize(rows: list[Result]) -> dict:
    """Aggregate matched, scored episodes. Refuse invalid or repeated observations."""
    if not rows or len({r.task for r in rows}) != len(rows):
        raise ValueError("Expected a nonempty set of distinct task IDs")
    if any(not r.scored or r.flagged_operations for r in rows):
        raise ValueError("Only scored tasks without flagged operations can be aggregated")
    if len({(r.renderer, r.variant, r.max_steps) for r in rows}) != 1:
        raise ValueError("Expected a single renderer, task variant and step budget")
    if any(
        type(r.passed) is not bool
        or type(r.steps) is not int
        or type(r.max_steps) is not int
        or r.max_steps < 1
        or not 0 <= r.steps <= r.max_steps
        or r.stop_reason not in {"step_limit", "finished"}
        or (r.stop_reason == "step_limit") != (r.steps == r.max_steps)
        for r in rows
    ):
        raise ValueError("Invalid completion flag, step count or stop reason")
    if any(
        type(r.partial_credit) not in (float, int)
        or not 0 <= r.partial_credit <= 1
        or (r.passed and r.partial_credit != 1)
        for r in rows
    ):
        raise ValueError("Invalid partial score")
    return {
        "tasks": len(rows),
        "renderer": rows[0].renderer,
        "variant": rows[0].variant,
        "max_steps": rows[0].max_steps,
        "full_count": sum(r.passed for r in rows),
        "full_pct": round(100 * mean(r.passed for r in rows), 2),
        "partial_pct": round(100 * mean(r.partial_credit for r in rows), 2),
        "at_limit": sum(r.stop_reason == "step_limit" for r in rows),
    }


def run_suite(
    factory: Callable[[], Policy],
    output: Path,
    *,
    tasks: Iterable[str] | None = None,
    max_steps: int = 400,
    renderer: str = "rest",
    variant: str = "original",
) -> dict:
    """Write one score per completed task to a new file. Stop on the first error."""
    if type(max_steps) is not int or max_steps < 1:
        raise ValueError("max_steps must be a positive integer")
    if variant not in ("original", "renamed") or renderer not in ("rest", "typed"):
        raise ValueError("Unrecognized task variant or renderer")
    available = task_ids()
    selected = available if tasks is None else list(tasks)
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(available):
        raise ValueError("Select distinct scored AutomationBench tasks")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with output.open("x", encoding="utf-8") as stream:
        for task in selected:
            row = evaluate(task, factory(), max_steps=max_steps, renderer=renderer, variant=variant)
            if row.task != task or not row.scored or row.flagged_operations:
                raise ValueError(f"Invalid episode for {task}")
            stream.write(json.dumps(asdict(row), allow_nan=False) + "\n")
            stream.flush()
            rows.append(row)
    return summarize(rows)


def main():
    p = argparse.ArgumentParser(
        description="Check a short no-action run on scored AutomationBench tasks."
    )
    p.add_argument("--limit", type=int, default=1)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    available = task_ids()
    if not 1 <= args.limit <= len(available):
        p.error(f"Choose 1 to {len(available)} tasks")
    report = run_suite(lambda: lambda obs: None, args.output, tasks=available[: args.limit])
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

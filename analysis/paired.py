"""Compute paired completion outcomes for two result files with the same task IDs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean


def load(path: Path) -> dict:
    by_task = {}
    configs = set()
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"Expected a JSON object at {path}:{line_no}")
            task = row.get("task")
            if not isinstance(task, str) or not task.strip() or task in by_task:
                raise ValueError(f"Missing or duplicate ID at {path}:{line_no}")
            if type(row.get("passed")) is not bool:
                raise ValueError(f"Expected boolean passed at {path}:{line_no}")
            if (
                row.get("scored", True) is not True
                or row.get("grader_error")
                or row.get("flagged_operations")
            ):
                raise ValueError(f"Invalid score for {task}")
            if row.get("variant", "original") != "original":
                raise ValueError("Use the original task variants for paired analysis")
            if "partial_credit" in row:
                value = row["partial_credit"]
                if (
                    type(value) not in (float, int)
                    or not 0 <= value <= 1
                    or (row["passed"] and value != 1)
                ):
                    raise ValueError(f"Invalid partial credit for {task}")
            budget, steps, stop = (row.get(k) for k in ("max_steps", "steps", "stop_reason"))
            if "max_steps" in row and (type(budget) is not int or budget <= 0):
                raise ValueError(f"Invalid action budget for {task}")
            if "steps" in row and (
                type(steps) is not int or steps < 0 or (budget is not None and steps > budget)
            ):
                raise ValueError(f"Invalid action count for {task}")
            if "stop_reason" in row:
                if stop not in ("finished", "step_limit"):
                    raise ValueError(f"Invalid stop reason for {task}")
                if (
                    steps is not None
                    and budget is not None
                    and (stop == "step_limit") != (steps == budget)
                ):
                    raise ValueError(f"Stop reason disagrees with action count for {task}")
            if any(k in row and not isinstance(row[k], str) for k in ("renderer", "model")):
                raise ValueError(f"Expected text for renderer and model for {task}")
            configs.add(
                (
                    row.get("renderer"),
                    budget,
                    row.get("model"),
                    "partial_credit" in row,
                    "stop_reason" in row,
                )
            )
            by_task[task] = row
    if not by_task or len(configs) != 1:
        raise ValueError("Use one nonempty file per agent and configuration")
    return by_task


def compare(left: Path, right: Path) -> dict:
    first, second = load(left), load(right)
    if first.keys() != second.keys():
        raise ValueError(
            f"Task sets differ: {len(first.keys() - second.keys())} only in first, "
            f"{len(second.keys() - first.keys())} only in second"
        )
    outcomes = Counter((first[k]["passed"], second[k]["passed"]) for k in first)
    n = len(first)

    def summarize(rows):
        passed = sum(int(r["passed"]) for r in rows.values())
        result = {"full": passed, "full_pct": round(100 * passed / n, 2)}
        if all("partial_credit" in r for r in rows.values()):
            result["partial_pct"] = round(100 * mean(r["partial_credit"] for r in rows.values()), 2)
        if all("stop_reason" in r for r in rows.values()):
            result["at_limit"] = sum(r["stop_reason"] == "step_limit" for r in rows.values())
        return result

    a, b = summarize(first), summarize(second)
    return {
        "paired_tasks": n,
        "first": a,
        "second": b,
        "both": outcomes[True, True],
        "first_only": outcomes[True, False],
        "second_only": outcomes[False, True],
        "neither": outcomes[False, False],
        "first_minus_second_pp": round(100 * (a["full"] - b["full"]) / n, 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.first, args.second), indent=2))


if __name__ == "__main__":
    main()

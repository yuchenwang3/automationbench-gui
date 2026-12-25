"""Recompute Table 3 margins and compare them with Table 2's aggregate GUI score."""

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "results"


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def check(root=ROOT):
    rows = read(root / "results.csv")
    if len(rows) != 6 or len({r["model"] for r in rows}) != 6:
        raise ValueError("Expected six distinct GUI agents")
    required = {
        "model",
        "automationbench_gui_full_pct",
        "automationbench_gui_partial_pct",
        "officeqa_gui_exact_pct",
    }
    for row in rows:
        if set(row) != required or not row["model"]:
            raise ValueError("Expected the three GUI metrics and the model name")
        for name in required - {"model"}:
            try:
                number = Decimal(row[name])
            except (InvalidOperation, TypeError) as error:
                raise ValueError(f"Missing or invalid value in {name}") from error
            if not number.is_finite() or not 0 <= number <= 100:
                raise ValueError(f"Invalid value in {name}")
    pairs = read(root / "paired.csv")
    if len(pairs) != 4 or {r["model"] for r in pairs} != {"DeepSeek V4.1 Flash"}:
        raise ValueError("Expected four paired DeepSeek outcomes")
    counts = {(int(r["api_full"]), int(r["gui_full"])): int(r["workflow_count"]) for r in pairs}
    if set(counts) != {(1, 1), (1, 0), (0, 1), (0, 0)} or min(counts.values()) < 0:
        raise ValueError("The four binary outcomes must be mutually exclusive and complete")
    n = sum(counts.values())
    if n != 600:
        raise ValueError("Expected the full paired set of 600 workflows")
    api = counts[1, 1] + counts[1, 0]
    gui = counts[1, 1] + counts[0, 1]
    (ref,) = (r for r in rows if r["model"] == pairs[0]["model"])
    if ref["automationbench_gui_full_pct"] != f"{100 * gui / n:.2f}":
        raise ValueError("Table 2 GUI completion disagrees with the paired margins")
    if f"{100 * api / n:.2f}" != "56.17":
        raise ValueError("The API margin disagrees with Table 2")
    if counts != {(1, 1): 47, (1, 0): 290, (0, 1): 8, (0, 0): 255}:
        raise ValueError("Individual paired cells disagree with Table 3")
    return rows, n, api, gui


if __name__ == "__main__":
    rows, n, api, gui = check()
    print("AutomationBench GUI  ·  published aggregate results")
    for r in rows:
        print(
            f"{r['model']:<23} Full {r['automationbench_gui_full_pct']:>5}%   Partial {r['automationbench_gui_partial_pct']:>5}%"
        )
    print(f"\nDeepSeek V4.1 Flash  ·  {n} paired workflows")
    print(f"API {api}/{n} ({100 * api / n:.2f}%)   GUI {gui}/{n} ({100 * gui / n:.2f}%)")
    print(f"Gap {100 * (api - gui) / n:.2f} percentage points")

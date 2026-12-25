"""Build a local OfficeQA workbench from an authorized dataset snapshot."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from cuanything import ROOT

SYSTEM = (
    "You are a research agent working in a screen-only desktop. Answer the question using the U.S. Treasury "
    "Bulletin archive in the Treasury Library app. Do not ask clarifying questions. You have a budget of ~50 turns."
)
INSTRUCTION = (
    "Question: {q}\n\nThe Treasury Library app holds the U.S. Treasury Bulletin issues from 1939 to 2025. Search all issues or "
    "browse by year, and read tables in the open issue. When you have the answer, type only the final value (a number with units "
    "if relevant, or the short text or list the question asks for) into the Final answer box and click Submit answer. The status "
    "line shows the recorded answer; if you submit again, the last answer counts. Then finish."
)


def _rows(path: Path, required: set[str]) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if missing := required - set(reader.fieldnames or ()):
            raise ValueError(f"{path.name} lacks {sorted(missing)}")
        rows = list(reader)
    seen = set()
    for row in rows:
        uid = row["uid"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", uid or "") or uid in seen:
            raise ValueError(f"Invalid or duplicate UID in {path.name}")
        if any(not (row[k] or "").strip() for k in required - {"source_files"}):
            raise ValueError(f"Incomplete row for {uid}")
        seen.add(uid)
    return rows


def _task(row: dict, pro: set[str]) -> dict:
    uid = row["uid"]
    return {
        "id": f"officeqa-{uid}",
        "domain": "officeqa_pro" if uid in pro else "officeqa_full_only",
        "example_id": uid,
        "scored": True,
        "difficulty": row["difficulty"],
        "pro": uid in pro,
        "system_prompt": SYSTEM,
        "instruction": INSTRUCTION.format(q=row["question"]),
        "apps": ["officeqa"],
        "zapier_tools": [],
        "initial_state": {"meta": {"current_time": "2026-02-03T09:00:00Z"}},
        "source_files": (row["source_files"] or "").split(),
        "assertions": [{"type": "officeqa_answer", "answer": row["answer"]}],
    }


def _index(db_path: Path, files: list[Path]) -> None:
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript("""
            CREATE TABLE docs(file TEXT PRIMARY KEY, year INT, month INT, n_lines INT);
            CREATE TABLE doc_lines(file TEXT, lineno INT, body TEXT, PRIMARY KEY(file, lineno)) WITHOUT ROWID;
            CREATE VIRTUAL TABLE lines USING fts5(body, file UNINDEXED, lineno UNINDEXED, year UNINDEXED);
        """)
        for path in files:
            date = re.search(r"(\d{4})_(\d{2})", path.name)
            if not date or not 1 <= int(date[2]) <= 12:
                raise ValueError(f"Expected YYYY_MM in {path.name}")
            year, month = int(date[1]), int(date[2])
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            db.execute("INSERT INTO docs VALUES(?,?,?,?)", (path.name, year, month, len(lines)))
            db.executemany(
                "INSERT INTO doc_lines VALUES(?,?,?)",
                ((path.name, i, t) for i, t in enumerate(lines)),
            )
            db.executemany(
                "INSERT INTO lines VALUES(?,?,?,?)",
                ((t[:4000], path.name, i, year) for i, t in enumerate(lines) if t.strip()),
            )
        db.execute("INSERT INTO lines(lines) VALUES('optimize')")


def build(snapshot: Path, output: Path = ROOT, *, full: bool = True) -> tuple[int, int, int]:
    """Validate the snapshot before publishing any generated files locally."""
    dest = output / "tasks_officeqa"
    data = output / "data_officeqa"
    if any(p.exists() for p in (dest, data)):
        raise FileExistsError(
            "Move existing tasks_officeqa and data_officeqa directories before rebuilding."
        )
    pro = {r["uid"] for r in _rows(snapshot / "officeqa_pro.csv", {"uid"})}
    rows = _rows(
        snapshot / "officeqa_full.csv", {"uid", "question", "answer", "difficulty", "source_files"}
    )
    if not rows or not pro.issubset({r["uid"] for r in rows}):
        raise ValueError("Expected a nonempty Full split containing every Pro UID")
    files = sorted((snapshot / "treasury_bulletins_parsed" / "transformed").glob("*.txt"))
    if not files:
        raise ValueError("No transformed .txt issues found in this snapshot")
    sizes = (len(rows), len(pro), len(files))
    if full and sizes != (246, 133, 697):
        raise ValueError(f"Expected 246 Full, 133 Pro and 697 issues. Found {sizes}.")
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".officeqa-", dir=output) as tmp:
        tasks = Path(tmp) / "tasks"
        tasks.mkdir()
        names = []
        for row in rows:
            item = _task(row, pro)
            folder = tasks / item["id"]
            folder.mkdir()
            (folder / "task.json").write_text(json.dumps(item, indent=1), encoding="utf-8")
            names.append(item["id"])
        (tasks / "full.txt").write_text("".join(f"{t}\n" for t in names))
        (tasks / "pro.txt").write_text("".join(f"officeqa-{uid}\n" for uid in sorted(pro)))
        staged = Path(tmp) / "data"
        staged.mkdir()
        _index(staged / "corpus.sqlite", files)
        staged.rename(data)
        try:
            tasks.rename(dest)
        except Exception:
            data.rename(staged)
            raise
    return sizes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "snapshot", type=Path, help="Directory containing both CSV files and the transformed corpus"
    )
    args = p.parse_args()
    n, pro, docs = build(args.snapshot)
    print(f"OfficeQA · {n} Full · {pro} Pro · {docs} issues")


if __name__ == "__main__":
    main()

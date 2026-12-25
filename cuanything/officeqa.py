"""OfficeQA as a GUI task: Treasury Bulletin library screens, graded by the official reward.py.

The corpus sits in a read-only SQLite file on the trusted host. The agent only sees it through
screenshots of the library screens. The answer key stays in tasks_officeqa/ and is read only here.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time

from cuanything import ROOT, tool_contracts
from cuanything.officeqa_reward import score_answer
from cuanything.session import Session

TASKS = ROOT / "tasks_officeqa"
CORPUS = ROOT / "data_officeqa" / "corpus.sqlite"
TOOLS = {"officeqa_list_issues", "officeqa_search", "officeqa_read", "officeqa_submit_answer"}
PAGE_LINES = 40
SEARCH_PAGE = 15


def is_officeqa(task_id: str) -> bool:
    return task_id.startswith("officeqa-")


def _fts_query(text: str) -> str:
    terms = re.findall(r"[A-Za-z0-9][A-Za-z0-9.,'-]*", text or "")
    return " ".join('"' + t.replace('"', "") + '"' for t in terms[:12])


class OfficeQASession(Session):
    """Same call/evaluate surface as Session, with a library instead of an AutomationBench world."""

    def __init__(
        self, task_id, variant="original", toolset="workspace", tool_contract=tool_contracts.LEGACY
    ):
        if variant != "original":
            raise FileNotFoundError(f"OfficeQA has no {variant} variant")
        p = TASKS / task_id / "task.json"
        if not p.exists():
            raise FileNotFoundError(f"no task {task_id}")
        self.lock = threading.RLock()
        self.task = json.loads(p.read_text())
        self.toolset, self.tool_contract, self.variant = toolset, tool_contract, variant
        self.allowed_tools = None
        self.log: list[dict] = []
        self.started = time.time()
        self.submitted: str | None = None
        self.db = sqlite3.connect(
            f"file:{CORPUS}?mode=ro&immutable=1", uri=True, check_same_thread=False
        )

    def close(self):
        """Release the read-only library after a task switch or completed episode."""
        with self.lock:
            self.db.close()

    def _list(self, year=None, **_):
        rows = self.db.execute("SELECT DISTINCT year FROM docs ORDER BY year").fetchall()
        years = [r[0] for r in rows]
        docs = []
        if year not in (None, ""):
            docs = [
                {"file": f, "month": m, "lines": n}
                for f, m, n in self.db.execute(
                    "SELECT file, month, n_lines FROM docs WHERE year=? ORDER BY month", (int(year),)
                )
            ]
        return {"years": years, "year": int(year) if year not in (None, "") else None, "issues": docs}

    def _search(self, query="", file=None, year_from=None, year_to=None, page=1, **_):
        q = _fts_query(query)
        if not q:
            return {"error": "Enter words to search for."}
        where, args = ["lines MATCH ?"], [q]
        if file:
            where.append("lines.file = ?")
            args.append(file)
        if year_from not in (None, ""):
            where.append("lines.year >= ?")
            args.append(int(year_from))
        if year_to not in (None, ""):
            where.append("lines.year <= ?")
            args.append(int(year_to))
        page = max(1, int(page or 1))
        order = "CAST(lineno AS INTEGER)" if file else "rank"
        sql = (
            f"SELECT file, lineno, snippet(lines, 0, '[', ']', ' ... ', 32) FROM lines WHERE {' AND '.join(where)} "
            f"ORDER BY {order} LIMIT ? OFFSET ?"
        )
        rows = self.db.execute(sql, args + [SEARCH_PAGE + 1, (page - 1) * SEARCH_PAGE]).fetchall()
        return {
            "query": query,
            "page": page,
            "has_more": len(rows) > SEARCH_PAGE,
            "hits": [{"file": f, "line": int(n), "text": s} for f, n, s in rows[:SEARCH_PAGE]],
        }

    def _read(self, file="", start=0, **_):
        row = self.db.execute("SELECT n_lines FROM docs WHERE file=?", (file,)).fetchone()
        if not row:
            return {"error": "That issue is not in the library."}
        start = max(0, min(int(start or 0), max(0, row[0] - 1)))
        rows = self.db.execute(
            "SELECT lineno, body FROM doc_lines WHERE file=? AND lineno>=? AND lineno<? ORDER BY lineno",
            (file, start, start + PAGE_LINES),
        ).fetchall()
        return {
            "file": file,
            "start": start,
            "total": row[0],
            "page_lines": PAGE_LINES,
            "lines": [{"n": n, "text": t} for n, t in rows],
        }

    def call(
        self,
        tool,
        args,
        channel="gui",
        provenance=None,
        *,
        with_receipt=False,
        request_id=None,
        allow_duplicate=False,
    ):
        if tool not in TOOLS:
            return {"ok": False, "result": {"error": f"unknown tool {tool}"}}
        args = args if isinstance(args, dict) else {}
        entry = {
            "t": round(time.time() - self.started, 3),
            "tool": tool,
            "args": args,
            "channel": channel,
            "provenance": provenance or {},
        }
        with self.lock:
            try:
                if tool == "officeqa_list_issues":
                    res = self._list(**args)
                elif tool == "officeqa_search":
                    res = self._search(**args)
                elif tool == "officeqa_read":
                    res = self._read(**args)
                else:
                    answer = str(args.get("answer", "")).strip()
                    if not answer:
                        res = {"error": "Enter an answer first."}
                    else:
                        self.submitted = answer
                        res = {"recorded": answer}
            except (ValueError, TypeError, sqlite3.Error) as e:
                res = {"error": f"{type(e).__name__}: {e}"}
            entry["ok"] = "error" not in res
            entry["result"] = (
                {"recorded": res["recorded"]}
                if "recorded" in res
                else {"hits": len(res.get("hits", [])), "lines": len(res.get("lines", []))}
            )
            self.log.append(entry)
            return {"ok": entry["ok"], "result": res}

    def view(self, app_names=None):
        # The year list is page furniture: it arrives with state so opening the app needs no logged action.
        years = [r[0] for r in self.db.execute("SELECT DISTINCT year FROM docs ORDER BY year")]
        return {"officeqa": {"submitted": self.submitted, "years": years}}

    def clock(self):
        return self.task["initial_state"]["meta"]["current_time"]

    def evaluate(self):
        gold, answer = self.task["assertions"][0]["answer"], self.submitted
        exact = score_answer(gold, answer, 0.0) if answer else 0.0
        tol1 = score_answer(gold, answer, 0.01) if answer else 0.0
        result = {
            "type": "officeqa_answer",
            "passed": exact == 1.0,
            "gold": gold,
            "submitted": answer,
            "score_tol0": exact,
            "score_tol1pct": tol1,
        }
        return {
            "task": self.task_id,
            "variant": self.variant,
            "scored_task": True,
            "tool_contract": self.tool_contract,
            "score_contract": "officeqa-reward-py",
            "partial_credit": exact,
            "passed": exact == 1.0,
            "n_scored": 1,
            "n_passed": int(exact == 1.0),
            "guards_held": 0,
            "assertions": [result],
            "grader_error": None,
            "actions": len(self.log),
            "actions_by_channel": {
                "gui": sum(1 for e in self.log if not e["provenance"].get("flagged"))
            },
            "officeqa": {
                "submitted": answer,
                "score_tol1pct": tol1,
                "difficulty": self.task["difficulty"],
                "pro": self.task["pro"],
            },
        }

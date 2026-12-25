"""Run an in-process screenshot policy against a fresh local workbench.

The caller supplies trusted Python code. This is an evaluation convenience,
not a process isolation boundary. The policy receives task text and PNG bytes.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import secrets
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

import uvicorn

from cuanything import TASKS_DIR
from cuanything.browser import TrustedBrowser
from cuanything.officeqa import is_officeqa
from cuanything.server import Hub, gui_app
from cuanything.tool_contracts import LEGACY, REST


@dataclass(frozen=True, slots=True)
class Observation:
    instruction: str
    system_prompt: str
    png: bytes
    step: int
    max_steps: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Result:
    task: str
    variant: str
    renderer: str
    scored: bool
    passed: bool
    partial_credit: float
    steps: int
    max_steps: int
    stop_reason: str
    operations: int
    flagged_operations: int


Policy = Callable[[Observation], dict | None]


def task_ids(*, scored_only: bool = True) -> list[str]:
    """Return AutomationBench task IDs in the order of the local export."""
    path = TASKS_DIR / "index.json"
    if not path.is_file():
        raise FileNotFoundError("Run bash scripts/setup.sh to prepare the tasks.")
    return [x["id"] for x in json.loads(path.read_text()) if x["scored"] or not scored_only]


@contextmanager
def workbench(hub: Hub) -> Iterator[TrustedBrowser]:
    """Bind an ephemeral loopback socket and start a clean, isolated browser context."""
    gui_token = secrets.token_urlsafe(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                gui_app(hub, gui_token),
                host="127.0.0.1",
                port=port,
                log_level="error",
                ws="none",
                access_log=False,
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Could not start the local GUI server")
                time.sleep(0.02)
            browser = TrustedBrowser(
                f"http://127.0.0.1:{port}/",
                gui_token,
                width=1920,
                height=1080,
                executable_path=os.getenv("CUANYTHING_CHROME") or None,
                native_runtime=True,
            )
            try:
                yield browser
            finally:
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def evaluate(
    task: str, policy: Policy, *, max_steps: int = 400, variant: str = "original", renderer: str = "rest"
) -> Result:
    """Run one episode. Return None from the policy to stop and grade early."""
    if type(max_steps) is not int or max_steps < 1:
        raise ValueError("max_steps must be a positive integer")
    if variant not in ("original", "renamed"):
        raise ValueError("Unknown variant")
    if renderer not in ("rest", "typed"):
        raise ValueError("Choose the rest or typed renderer")
    if not task or Path(task).name != task or task in {".", ".."}:
        raise ValueError("Expected one task ID")
    library = is_officeqa(task)
    if library and variant != "original":
        raise ValueError("OfficeQA supports only the original variant")
    if not library and task not in task_ids(scored_only=False):
        raise ValueError(f"Unknown AutomationBench task {task!r}")
    hub = Hub(False, tool_contract=REST if renderer == "rest" and not library else LEGACY)
    session = hub.load(task, variant)
    # Preserve the task text while removing the source tool runner's turn budget.
    system = (
        session.task["system_prompt"]
        .replace(
            "You have a budget of ~50 tool-using turns — favor parallel tool calls and avoid duplicate searches. ",
            "",
        )
        .replace(" You have a budget of ~50 turns.", "")
    )
    steps, reason = 0, "step_limit"
    try:
        with workbench(hub) as browser:
            for step in range(1, max_steps + 1):
                observation = Observation(
                    session.task["instruction"],
                    system,
                    browser.capture(),
                    step,
                    max_steps,
                    browser.w,
                    browser.h,
                )
                action = policy(observation)
                if action is None:
                    reason = "finished"
                    break
                browser.input(action)
                steps += 1
            grade = session.evaluate()
            if grade.get("grader_error"):
                raise RuntimeError(grade["grader_error"])
            partial = float(grade["partial_credit"])
            if not math.isfinite(partial) or not 0 <= partial <= 1:
                raise ValueError("Grader returned an invalid partial score")
            flagged = sum(bool(e["provenance"].get("flagged")) for e in session.log)
            return Result(
                task,
                variant,
                "officeqa" if library else renderer,
                grade["scored_task"],
                grade["passed"],
                partial,
                steps,
                max_steps,
                reason,
                grade["actions"],
                flagged,
            )
    finally:
        if library:
            session.close()


def main():
    p = argparse.ArgumentParser(description="Capture the initial GUI and score a no-action baseline.")
    p.add_argument("--task", default="finance-4035")
    p.add_argument("--variant", choices=["original", "renamed"], default="original")
    p.add_argument("--renderer", choices=["rest", "typed"], default="rest")
    p.add_argument("--screenshot", type=Path, help="Write the first screen to a new PNG file")
    args = p.parse_args()

    def no_action(obs):
        if args.screenshot:
            args.screenshot.parent.mkdir(exist_ok=True, parents=True)
            with args.screenshot.open("xb") as out:
                out.write(obs.png)
        return None

    result = evaluate(args.task, no_action, variant=args.variant, renderer=args.renderer)
    print(json.dumps(asdict(result), indent=2))


if __name__ == "__main__":
    main()

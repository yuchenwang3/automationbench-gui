"""One running task: its world, the action log, and grading via AutomationBench."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import time

from automationbench.rubric import partial_credit
from automationbench.schema.world import WorldState
from automationbench.tools.api import API_TOOLS

from cuanything import TASKS_DIR, TASKS_RENAMED_DIR, apps, tool_contracts
from cuanything.receipts import state_receipt

API = {t.__name__: t for t in API_TOOLS}


def task_dir(variant: str):
    return TASKS_RENAMED_DIR if variant == "renamed" else TASKS_DIR


def load_task(task_id: str, variant: str = "original") -> dict:
    p = task_dir(variant) / task_id / "task.json"
    if not p.exists():
        raise FileNotFoundError(f"no task {task_id} ({variant})")
    return json.loads(p.read_text())


def coerce(
    tool: str,
    args: dict,
    tool_contract: str = tool_contracts.LEGACY,
    *,
    explicit_empty_fields: list[str] | None = None,
) -> dict:
    """Turn GUI form strings into the types the tool signature expects."""
    fields = {}
    if tool in apps.TOOLS:
        fields = {f["name"]: f for f in apps.tool_form(tool, legacy_numeric_unions=False)["fields"]}
    explicit = explicit_empty_fields or []
    if not isinstance(explicit, list) or any(
        not isinstance(k, str)
        or k not in fields
        or fields[k]["type"] != "string"
        or (args or {}).get(k) != ""
        for k in explicit
    ):
        raise ValueError("Explicit blank fields must name submitted text fields with empty values")
    out = {}
    for k, v in (args or {}).items():
        if k in explicit:
            out[k] = ""
            continue
        if v is None or v == "" or (isinstance(v, dict) and not v):
            continue
        f = fields.get(k)
        t = f["type"] if f else None
        try:
            if t == "number" and isinstance(v, str):
                v = float(v) if any(c in v for c in ".eE") else int(v)
            elif t == "boolean" and isinstance(v, str):
                v = v.strip().lower() in ("1", "true", "yes", "on")
            elif t == "list" and isinstance(v, str):
                s = v.strip()
                v = (
                    json.loads(s)
                    if s.startswith("[")
                    else [x.strip() for x in s.split(",") if x.strip()]
                )
            elif t == "json" and isinstance(v, str):
                v = json.loads(v)
        except (ValueError, json.JSONDecodeError):
            pass
        out[k] = v
    return out


class Session:
    def __init__(
        self,
        task_id: str,
        variant: str = "original",
        toolset: str = "workspace",
        tool_contract: str = tool_contracts.LEGACY,
    ):
        if toolset not in {"workspace", "limited"}:
            raise ValueError("unknown toolset")
        if tool_contract not in tool_contracts.PROFILES:
            raise ValueError("unknown tool contract")
        self.lock = threading.RLock()
        self.task = load_task(task_id, variant)
        self.toolset = toolset
        self.tool_contract = tool_contract
        self.allowed_tools = (
            set(self.task["zapier_tools"])
            if toolset == "limited" and tool_contract != tool_contracts.REST
            else None
        )
        self.rest_responses = {app: [] for app in self.task["apps"]}
        self.variant = variant
        self.initial = copy.deepcopy(self.task["initial_state"])
        self.world = WorldState(**copy.deepcopy(self.initial))
        self.world.meta.allowed_services = list(self.task["apps"])
        self.log: list[dict] = []
        self._requests: dict[str, tuple[str, dict]] = {}
        self._saved: dict[str, tuple[str, dict]] = {}
        self.started = time.time()

    @property
    def task_id(self) -> str:
        return self.task["id"]

    def call(
        self,
        tool: str,
        args: dict,
        channel: str = "gui",
        provenance: dict | None = None,
        *,
        with_receipt: bool = False,
        request_id: str | None = None,
        allow_duplicate: bool = False,
        explicit_empty_fields: list[str] | None = None,
    ) -> dict:
        if self.tool_contract == tool_contracts.REST:
            return self._rest_call(tool, args, channel, provenance, request_id=request_id)
        if self.allowed_tools is not None and tool not in self.allowed_tools:
            return {"ok": False, "error": f"{tool} is not available for this task"}
        fn = apps.TOOLS.get(tool) or API.get(tool)
        if fn is None:
            return {"ok": False, "error": f"unknown tool {tool}"}
        svc = apps.service_of(tool)
        if svc and svc not in self.task["apps"]:
            return {"ok": False, "error": f"{svc} is not connected in this workspace"}
        try:
            kwargs = coerce(tool, args, self.tool_contract, explicit_empty_fields=explicit_empty_fields)
        except ValueError as error:
            return {"ok": False, "result": {"error": str(error)}}
        if request_id is not None and (
            not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", request_id)
        ):
            return {"ok": False, "result": {"error": "invalid request identifier"}}
        if type(allow_duplicate) is not bool:
            return {"ok": False, "result": {"error": "invalid duplicate choice"}}
        writing = tool in apps.TOOLS and apps.tool_form(tool)["kind"] == "write"
        key = hashlib.sha256(
            json.dumps([tool, kwargs], sort_keys=True, default=str).encode()
        ).hexdigest()

        def visible(payload, replayed=False):
            result = copy.deepcopy(payload)
            if replayed:
                result["replayed"] = True
                if result.get("receipt"):
                    result["receipt"]["replayed"] = True
                    result["receipt"]["original_request_id"] = result["receipt"]["request_id"]
                    result["receipt"]["request_id"] = request_id
            if not with_receipt:
                result.pop("receipt", None)
            return result

        def remember(mapping, cache_key, value):
            mapping[cache_key] = value
            while len(mapping) > 512:
                mapping.pop(next(iter(mapping)))

        entry = {
            "t": round(time.time() - self.started, 3),
            "tool": tool,
            "args": kwargs,
            "channel": channel,
            "provenance": provenance or {},
        }
        with self.lock:
            if writing and request_id and request_id in self._requests:
                prior_key, payload = self._requests[request_id]
                if prior_key != key:
                    return {
                        "ok": False,
                        "result": {"error": "request identifier was already used for different fields"},
                    }
                return visible(payload, True)
            observe = writing and (
                with_receipt or self.tool_contract in {tool_contracts.PERSISTED, tool_contracts.WORKFLOW}
            )
            before = self.view([svc])[svc] if observe else None
            digest = (
                hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest()
                if observe
                else None
            )
            if (
                writing
                and self.tool_contract in {tool_contracts.PERSISTED, tool_contracts.WORKFLOW}
                and not allow_duplicate
                and key in self._saved
                and self._saved[key][0] == digest
            ):
                payload = self._saved[key][1]
                if request_id:
                    remember(self._requests, request_id, (key, payload))
                return visible(payload, True)
            try:

                def native():
                    return (
                        fn(world=self.world, **kwargs)
                        if "world" in fn.__code__.co_varnames
                        else fn(**kwargs)
                    )

                res = tool_contracts.invoke(self.world, tool, kwargs, native, self.tool_contract)
                entry["ok"] = True
            except Exception as e:  # tool rejected the input; show the message like a real app would
                res = json.dumps({"error": f"{type(e).__name__}: {e}"})
                entry["ok"] = False
            entry["result"] = res if isinstance(res, str) else json.dumps(res, default=str)
            try:
                parsed = json.loads(entry["result"])
            except (TypeError, json.JSONDecodeError):
                parsed = entry["result"]
            if isinstance(parsed, dict) and (
                parsed.get("error")
                or (
                    self.tool_contract in {tool_contracts.PERSISTED, tool_contracts.WORKFLOW}
                    and parsed.get("success") is False
                )
            ):
                entry["ok"] = False
            payload = {"ok": entry["ok"], "result": parsed}
            if observe:
                after = self.view([svc])[svc]
                payload["receipt"] = state_receipt(
                    svc, tool, kwargs, before, after, entry["ok"], request_id
                )
                entry["receipt"] = payload["receipt"]
                after_digest = hashlib.sha256(json.dumps(after, sort_keys=True).encode()).hexdigest()
                if digest != after_digest:
                    remember(self._saved, key, (after_digest, copy.deepcopy(payload)))
            self.log.append(entry)
            if writing and request_id:
                remember(self._requests, request_id, (key, copy.deepcopy(payload)))
            return visible(payload)

    def _rest_call(self, tool, args, channel, provenance, *, request_id=None):
        from cuanything import rest_backend

        service = rest_backend.service_of(tool)
        if service is None and tool not in {"rest.utility.search", "rest.utility.encode"}:
            return {
                "ok": False,
                "result": {"error": "Only REST operations are available in this version"},
            }
        if not isinstance(args, dict):
            return {"ok": False, "result": {"error": "Expected operation fields"}}
        entry = {
            "t": round(time.time() - self.started, 3),
            "tool": tool,
            "args": copy.deepcopy(args),
            "channel": channel,
            "provenance": provenance or {},
        }
        with self.lock:
            try:
                raw = rest_backend.invoke(self.world, tool, args)
                entry["result"] = raw
                try:
                    result = json.loads(raw)
                except (TypeError, json.JSONDecodeError):
                    result = raw
                entry["ok"] = not (isinstance(result, dict) and result.get("error"))
            except Exception as error:
                result = {"error": type(error).__name__ + ": " + str(error)}
                entry.update(ok=False, result=json.dumps(result))
            self.log.append(entry)
            if service in self.rest_responses:
                self.rest_responses[service].append(
                    {"operation": tool, "result": copy.deepcopy(result), "ok": entry["ok"]}
                )
            return {"ok": entry["ok"], "result": result}

    def view(self, app_names: list[str] | None = None) -> dict:
        names = [a for a in (app_names or self.task["apps"]) if a in self.task["apps"]]
        with self.lock:
            if self.tool_contract == tool_contracts.REST:
                return {a: {"responses": copy.deepcopy(self.rest_responses[a])} for a in names}
            return {a: getattr(self.world, a).model_dump(mode="json") for a in names}

    def clock(self) -> str:
        return self.world.meta.current_time.isoformat()

    def evaluate(self) -> dict:
        state = {
            "info": {"assertions": copy.deepcopy(self.task["assertions"])},
            "world": self.world,
            "initial_state": copy.deepcopy(self.initial),
        }
        try:
            with self.lock:
                score = partial_credit(state)
            err = None
        except Exception as e:
            score, err = 0.0, f"{type(e).__name__}: {e}"
        results = state.get("_assertion_results", [])
        scored = [r for r in results if not r.get("excluded")]
        return {
            "task": self.task_id,
            "variant": self.variant,
            "scored_task": self.task["scored"],
            "tool_contract": self.tool_contract,
            "score_contract": tool_contracts.SCORE_CONTRACT,
            "partial_credit": score,
            "passed": bool(score == 1.0 and scored),
            "n_scored": len(scored),
            "n_passed": sum(r["passed"] for r in scored),
            "guards_held": sum(1 for r in results if r.get("excluded") and r["passed"]),
            "assertions": results,
            "grader_error": err,
            "actions": len(self.log),
            "actions_by_channel": _count(self.log),
        }


def _count(log):
    c: dict[str, int] = {}
    for e in log:
        k = e["channel"] + ("_flagged" if e.get("provenance", {}).get("flagged") else "")
        c[k] = c.get(k, 0) + 1
    return c

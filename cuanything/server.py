"""CUAnything server.

Trusted-browser port (GUI, $CUANYTHING_GUI_TOKEN): the web app plus /ui/* routes. It never exposes assertions or answers.
Admin port (127.0.0.1 only, token from $CUANYTHING_ADMIN_TOKEN or --admin-token-file): load a
task, read state and the action log, and grade. Demo mode also puts the admin routes and
a task picker on the GUI port, for people trying the apps by hand.

    CUANYTHING_ADMIN_TOKEN=... CUANYTHING_GUI_TOKEN=... python -m cuanything.server --task sales-0519 --port 8000 --admin-port 8001
    python -m cuanything.server --demo --port 8000          # task picker + Evaluate button, no token
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from cuanything import TASKS_DIR, WEB_DIR, apps
from cuanything.officeqa import OfficeQASession, is_officeqa
from cuanything.session import Session
from cuanything.tool_contracts import LEGACY, PROFILES, REST, SCORE_CONTRACT

TRUST_WINDOW_S = 4.0  # a GUI action must follow a trusted input event within this window


class Hub:
    """Holds the one running task and the provenance state of the browser session."""

    def __init__(self, demo: bool, toolset: str = "workspace", tool_contract: str = LEGACY):
        self.demo = demo
        self.toolset = toolset
        self.tool_contract = tool_contract
        self.protected_gui = False
        self.session: Session | None = None
        self.sid = secrets.token_urlsafe(18)
        self.last_trusted = 0.0
        self.trusted_events = 0
        self.causal_events = {}
        self.causal_results = {}
        self.lock = threading.Lock()

    def load(self, task_id: str, variant: str = "original") -> Session:
        with self.lock:
            cls = OfficeQASession if is_officeqa(task_id) else Session
            current = self.session
            replacement = cls(task_id, variant, self.toolset, self.tool_contract)
            if isinstance(current, OfficeQASession):
                current.close()
            self.session = replacement
            self.sid = secrets.token_urlsafe(18)
            self.last_trusted = 0.0
            self.trusted_events = 0
            self.causal_events.clear()
            self.causal_results.clear()
            return self.session

    def need(self) -> Session:
        if self.session is None:
            raise HTTPException(409, "no task loaded")
        return self.session


def causal_session(sess: Session) -> bool:
    return is_officeqa(sess.task_id) or sess.tool_contract == "automationbench-rest-1.0.6"


def specs_for(sess: Session) -> list[dict]:
    if not is_officeqa(sess.task_id) and sess.tool_contract == "automationbench-rest-1.0.6":
        from cuanything import rest_backend

        return [rest_backend.spec(app) for app in sess.task["apps"]]
    on = apps.enabled()
    out = []
    for a in sess.task["apps"]:
        if a in on:
            s = apps.load(a, literal_unions=True)
            hidden = set(s.get("hidden_tools", []))
            s["actions"] = [
                x
                for x in s["actions"]
                if x["tool"] not in hidden
                and (sess.allowed_tools is None or x["tool"] in sess.allowed_tools)
            ]
            out.append(s)
    return out


def gui_router(hub: Hub) -> APIRouter:
    r = APIRouter()

    @r.get("/ui/bootstrap")
    def bootstrap(request: Request):
        s = hub.need()
        body = {
            "apps": specs_for(s),
            "clock": s.clock(),
            "user": "agent@company.example.com",
            "demo": hub.demo,
            "contracts": {
                "tools": s.tool_contract,
                "score": "officeqa-reward-py" if is_officeqa(s.task_id) else SCORE_CONTRACT,
                "observation": (
                    "native-rest-results-v1"
                    if s.tool_contract == "automationbench-rest-1.0.6" and not is_officeqa(s.task_id)
                    else "visible-state-v3"
                ),
            },
        }
        if hub.demo:
            body.update(
                task=s.task_id,
                variant=s.variant,
                instruction=s.task["instruction"],
                domain=s.task["domain"],
                scored=s.task["scored"],
            )
        resp = JSONResponse(body)
        resp.set_cookie("cuanything_sid", hub.sid, httponly=True, samesite="strict")
        return resp

    @r.get("/ui/state")
    def state(apps_: str | None = None):
        s = hub.need()
        names = apps_.split(",") if apps_ else None
        return {"clock": s.clock(), "state": s.view(names)}

    @r.post("/ui/event")
    async def event(request: Request):
        ev = await request.json()
        if causal_session(hub.need()):
            # This endpoint is still protected by the private trusted-browser
            # credential. The browser code reports only genuine DOM input events;
            # an event token alone is not evidence against a compromised browser.
            if (
                request.cookies.get("cuanything_sid") != hub.sid
                or ev.get("trusted") is not True
                or ev.get("type") not in {"click", "keydown"}
            ):
                raise HTTPException(403, "trusted GUI event required")
            event_id = secrets.token_urlsafe(32)
            with hub.lock:
                # Bound unused grants; consumed request records remain for the
                # whole task so an old request can never execute a second time.
                if len(hub.causal_events) >= 4096:
                    del hub.causal_events[next(iter(hub.causal_events))]
                hub.causal_events[event_id] = {"type": ev["type"], "registered_at": time.time()}
                hub.last_trusted = time.time()
                hub.trusted_events += 1
            return {"ok": True, "event_id": event_id}
        if request.cookies.get("cuanything_sid") == hub.sid and ev.get("trusted") is True:
            hub.last_trusted = time.time()
            hub.trusted_events += 1
        return {"ok": True}

    @r.post("/ui/action")
    async def action(request: Request):
        s = hub.need()
        body = await request.json()
        if causal_session(s):
            return officeqa_causal_action(hub, request, body)
        prov = provenance(hub, request)
        return s.call(
            body.get("tool", ""),
            body.get("args") or {},
            channel=prov["channel"],
            provenance=prov,
            with_receipt=True,
            request_id=body.get("request_id"),
            allow_duplicate=body.get("allow_duplicate", False),
            **(
                {"explicit_empty_fields": body["explicit_empty_fields"]}
                if body.get("explicit_empty_fields")
                else {}
            ),
        )

    return r


def provenance(hub: Hub, request: Request, *, check_age: bool = True) -> dict:
    """Classify a write: did it come from the page right after a real click or key press?"""
    reasons = []
    if request.cookies.get("cuanything_sid") != hub.sid:
        reasons.append("no page session cookie")
    if request.headers.get("x-cuanything-page") != "1":
        reasons.append("not sent by the page script")
    origin = request.headers.get("origin") or request.headers.get("referer") or ""
    host = request.headers.get("host", "")
    if not origin or host not in origin:
        reasons.append("missing or foreign Origin")
    age = time.time() - hub.last_trusted
    if check_age and age > TRUST_WINDOW_S:
        reasons.append(f"no trusted input event in the last {TRUST_WINDOW_S:.0f}s")
    return {
        "channel": "gui" if not reasons else "direct",
        "flagged": bool(reasons),
        "reasons": reasons,
        "input_age_s": round(age, 2),
    }


def officeqa_causal_action(hub: Hub, request: Request, body: dict):
    """Consume one trusted-event grant for one immutable GUI operation.

    Grants survive transport/CPU delays. They never authorize a second distinct
    operation, and retries of an identical request return the saved result.
    """
    prov = provenance(hub, request, check_age=False)
    origin = request.headers.get("origin") or request.headers.get("referer") or ""
    if prov["flagged"] or urlsplit(origin).netloc != request.headers.get("host", ""):
        raise HTTPException(403, "invalid page provenance")
    event_id, request_id = body.get("event_id"), body.get("request_id")
    if not all(isinstance(x, str) and 0 < len(x) <= 200 for x in (event_id, request_id)):
        raise HTTPException(403, "event_id and request_id required")
    intent = {
        "tool": body.get("tool", ""),
        "args": body.get("args") or {},
        "allow_duplicate": bool(body.get("allow_duplicate", False)),
    }
    digest = hashlib.sha256(
        json.dumps(intent, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    with hub.lock:
        prior = hub.causal_results.get(request_id)
        if prior is not None:
            if prior["event_id"] != event_id or prior["intent_sha256"] != digest:
                raise HTTPException(409, "request identity changed")
            if "response" not in prior:
                raise HTTPException(409, "request outcome unresolved; do not replay")
            return {**prior["response"], "replayed": True}
        event = hub.causal_events.pop(event_id, None)
        if event is None:
            raise HTTPException(403, "unknown or consumed event")
        record = {"event_id": event_id, "intent_sha256": digest}
        hub.causal_results[request_id] = record
        prov.update(
            event_id=event_id,
            request_id=request_id,
            intent_sha256=digest,
            input_event_type=event["type"],
            event_registered_at=event["registered_at"],
            causal_contract="cuanything-single-operation-event-v2",
        )
        # Persist the identity before execution. An unexpected exception leaves
        # an unresolved record and cannot be retried as another mutation.
        response = hub.need().call(
            intent["tool"],
            intent["args"],
            channel="gui",
            provenance=prov,
            with_receipt=True,
            request_id=request_id,
            allow_duplicate=intent["allow_duplicate"],
        )
        record["response"] = response
        return response


def admin_router(hub: Hub, token: str | None) -> APIRouter:
    r = APIRouter()

    def check(request: Request):
        if token is None:
            return
        got = request.headers.get("x-admin-token", "")
        if not hmac.compare_digest(got, token):
            raise HTTPException(403, "forbidden")

    @r.post("/admin/load")
    async def load(request: Request):
        check(request)
        b = await request.json()
        s = hub.load(b["task"], b.get("variant", "original"))
        return {"ok": True, "task": s.task_id, "variant": s.variant, "apps": s.task["apps"]}

    @r.get("/admin/task")
    def task(request: Request):
        check(request)
        return hub.need().task

    @r.get("/admin/state")
    def st(request: Request):
        check(request)
        s = hub.need()
        return s.view()

    @r.get("/admin/log")
    def log(request: Request):
        check(request)
        return hub.need().log

    @r.get("/admin/evaluate")
    def evaluate(request: Request):
        check(request)
        s = hub.need()
        res = s.evaluate()
        flagged = [e for e in s.log if e["provenance"].get("flagged")]
        res["integrity"] = {
            "flagged_actions": len(flagged),
            "trusted_input_events": hub.trusted_events,
            "protected_gui": hub.protected_gui,
            "examples": [
                {"tool": e["tool"], "reasons": e["provenance"]["reasons"]} for e in flagged[:5]
            ],
        }
        return res

    @r.get("/admin/tasks")
    def tasks(request: Request):
        check(request)
        items = json.loads((TASKS_DIR / "index.json").read_text())
        directory = TASKS_DIR.parent / "tasks_officeqa"
        if (directory / "full.txt").is_file():
            items.extend(
                {"id": t, "domain": "officeqa", "scored": True, "apps": ["officeqa"]}
                for t in (directory / "full.txt").read_text().splitlines()
                if t
            )
        return items

    return r


def basic_auth_mw(app: FastAPI, path: str):
    users = {}
    for line in Path(path).read_text().splitlines():
        if ":" in line:
            u, p = line.strip().split(":", 1)
            users[u] = p

    @app.middleware("http")
    async def mw(request: Request, call_next):
        h = request.headers.get("authorization", "")
        if h.startswith("Basic "):
            try:
                u, p = base64.b64decode(h[6:]).decode().split(":", 1)
                if u in users and hmac.compare_digest(users[u], p):
                    return await call_next(request)
            except Exception:
                pass
        return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="CUAnything"'})


def gui_app(hub: Hub, gui_token: str | None = None) -> FastAPI:
    if not hub.demo and not gui_token:
        raise ValueError("a private GUI token is required outside demo mode")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    hub.protected_gui = bool(gui_token)

    @app.middleware("http")
    async def content_policy(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
            "object-src 'none'; frame-src 'none'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    if gui_token:

        @app.middleware("http")
        async def protect_gui(request: Request, call_next):
            if not hmac.compare_digest(request.headers.get("x-cuanything-gui-token", ""), gui_token):
                return JSONResponse({"detail": "forbidden"}, status_code=403)
            return await call_next(request)

    app.include_router(gui_router(hub))
    if hub.demo:
        app.include_router(admin_router(hub, None))

        @app.post("/demo/load")
        async def demo_load(request: Request):
            b = await request.json()
            task, variant = b["task"], b.get("variant", "original")
            if variant not in {"original", "renamed"} or (is_officeqa(task) and variant != "original"):
                raise HTTPException(400, "This variant is unavailable for the selected task.")
            s = hub.load(task, variant)
            return {"ok": True, "task": s.task_id}

    @app.get("/")
    def index():
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--task", default="finance-4035")
    ap.add_argument("--variant", default="original", choices=["original", "renamed"])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--admin-port", type=int, default=8001)
    ap.add_argument("--admin-token-file")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--basic-auth-file")
    ap.add_argument("--toolset", choices=["workspace", "limited"], default="workspace")
    ap.add_argument("--tool-contract", choices=PROFILES, default=REST)
    a = ap.parse_args()

    if a.demo and a.host not in {"localhost", "127.0.0.1"}:
        ap.error("demo mode only accepts a loopback host")
    gui_token = os.environ.pop("CUANYTHING_GUI_TOKEN", None)
    if not a.demo and not gui_token:
        ap.error("set CUANYTHING_GUI_TOKEN for the trusted browser (or use --demo)")
    hub = Hub(a.demo, a.toolset, a.tool_contract)
    hub.load(a.task, a.variant)
    gui = gui_app(hub, gui_token)
    if a.basic_auth_file:
        basic_auth_mw(gui, a.basic_auth_file)

    if not a.demo:
        token = os.environ.pop("CUANYTHING_ADMIN_TOKEN", None)
        if a.admin_token_file:
            token = Path(a.admin_token_file).read_text().strip()
        if not token:
            ap.error("set CUANYTHING_ADMIN_TOKEN or --admin-token-file (or use --demo)")
        adm = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        adm.include_router(admin_router(hub, token))
        cfg = uvicorn.Config(adm, host="127.0.0.1", port=a.admin_port, log_level="warning")
        threading.Thread(target=uvicorn.Server(cfg).run, daemon=True).start()
    uvicorn.run(gui, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()

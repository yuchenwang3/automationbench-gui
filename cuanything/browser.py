"""Trusted browser process. Agents receive pixels and input RPC, never a page handle."""

from __future__ import annotations

import base64
import hmac
import json
import os
import queue
import threading
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request

from cuanything.input_policy import native_key, validate_input


class TrustedBrowser:
    def __init__(
        self,
        url: str,
        gui_token: str,
        width=1280,
        height=768,
        executable_path=None,
        native_runtime=False,
    ):
        self.url, self.w, self.h = url, width, height
        self.gui_token, self.executable_path = gui_token, executable_path
        self.native_runtime = native_runtime
        self.q = queue.Queue()
        self.ready = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        if not self.ready.wait(600 if self.native_runtime else 60):
            raise TimeoutError("trusted browser did not start")
        if self.error:
            raise RuntimeError(self.error)

    def _loop(self):
        from playwright.sync_api import sync_playwright

        try:
            self.pw = sync_playwright().start()
            executable = self.executable_path or os.getenv("CUANYTHING_CHROME") or None
            if (
                executable is None
                and not self.native_runtime
                and Path(self.pw.chromium.executable_path).is_file()
            ):
                executable = self.pw.chromium.executable_path
            launch_options = {"executable_path": executable, "args": ["--disable-dev-shm-usage"]}
            if self.native_runtime:
                # Let Playwright select its matching headless shell. Do not
                # force the full Chrome binary used by historical harnesses.
                launch_options.update(headless=True, timeout=180000)
                launch_options["args"].append("--disable-gpu")
            self.browser = self.pw.chromium.launch(**launch_options)
            self.context = self.browser.new_context(
                viewport={"width": self.w, "height": self.h},
                device_scale_factor=1,
                service_workers="block",
                accept_downloads=False,
                extra_http_headers={"x-cuanything-gui-token": self.gui_token},
            )
            allowed = urlsplit(self.url)

            def route(request_route):
                target = urlsplit(request_route.request.url)
                if (target.scheme, target.netloc) != (allowed.scheme, allowed.netloc):
                    return request_route.abort()
                if request_route.request.is_navigation_request() and target.path != "/":
                    return request_route.abort()
                request_route.continue_()

            self.context.route("**/*", route)
            self.page = self.context.new_page()
            self.page.on("dialog", lambda dialog: dialog.dismiss())
            self.page.on("popup", lambda page: page.close())
            self.page.goto(
                self.url, wait_until="networkidle", timeout=180_000 if self.native_runtime else 45_000
            )
            if self.native_runtime:
                # Network idle can precede the asynchronous first app render.
                # This trusted readiness predicate never reaches the agent.
                self.page.wait_for_function(
                    """() => {const m=document.querySelector('#main');
                    return m && m.children.length>0 && ![...m.querySelectorAll('.empty')]
                      .some(n=>/^Loading(?:…|\\.{3})$/.test(n.textContent.trim()));} """,
                    timeout=90000,
                )
        except Exception as error:
            self.error = f"trusted browser start failed: {error}"
            if hasattr(self, "browser"):
                self.browser.close()
            if hasattr(self, "pw"):
                self.pw.stop()
            self.ready.set()
            return
        self.ready.set()
        try:
            while True:
                operation, reply = self.q.get()
                if operation is None:
                    break
                try:
                    reply["value"] = operation(self.page)
                except Exception as error:
                    reply["error"] = error
                reply["done"].set()
        finally:
            self.browser.close()
            self.pw.stop()

    def run(self, operation):
        reply = {"done": threading.Event()}
        self.q.put((operation, reply))
        if not reply["done"].wait(120):
            raise TimeoutError("trusted browser operation timed out")
        if "error" in reply:
            raise reply["error"]
        return reply.get("value")

    def capture(self):
        if not self.native_runtime:
            return self.run(lambda page: page.screenshot(type="png"))

        def capture_native(page):
            from playwright.sync_api import TimeoutError as PlaywrightTimeout

            try:
                return page.screenshot(type="png", timeout=30000)
            except PlaywrightTimeout:
                # Same page, same PNG API, within the existing 120s RPC budget.
                return page.screenshot(type="png", timeout=60000)

        return self.run(capture_native)

    def input(self, body):
        body = validate_input(body, self.w, self.h)

        def execute(page):
            action = body["action"]
            modifiers = body.get("modifiers", [])
            for modifier in modifiers:
                page.keyboard.down(modifier)
            try:
                if action == "click":
                    page.mouse.click(
                        body["x"],
                        body["y"],
                        button=body.get("button", "left"),
                        click_count=body.get("click_count", 1),
                        delay=40,
                    )
                elif action == "move":
                    page.mouse.move(body["x"], body["y"])
                elif action == "drag":
                    page.mouse.move(*body["from_xy"])
                    page.mouse.down(button=body.get("button", "left"))
                    page.mouse.move(*body["to_xy"], steps=12)
                    page.mouse.up(button=body.get("button", "left"))
                elif action == "scroll":
                    page.mouse.move(body["x"], body["y"])
                    page.mouse.wheel(body["dx"], body["dy"])
                elif action == "type":
                    for i, part in enumerate(body["text"].split("\n")):
                        if i:
                            page.keyboard.press("Shift+Enter")
                        page.keyboard.insert_text(part)
                elif action == "key":
                    page.keyboard.press(native_key(body["keys"]))
                elif action == "wait":
                    page.wait_for_timeout(body["seconds"] * 1000)
            finally:
                for modifier in reversed(modifiers):
                    page.keyboard.up(modifier)
            try:
                page.wait_for_load_state("networkidle", timeout=3000)
            except Exception:
                pass
            page.wait_for_timeout(100)

        self.run(execute)

    def close(self):
        self.q.put((None, None))
        self.thread.join(timeout=10)


def make_app(browser, token: str, log_path: Path | None = None):
    if not token:
        raise ValueError("a CUA token is required")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    inputs = []
    lock = threading.Lock()

    def check(request):
        if not hmac.compare_digest(request.headers.get("x-cua-token", ""), token):
            raise HTTPException(403, "forbidden")

    @app.get("/screen")
    def screen(request: Request):
        check(request)
        return {
            "width": browser.w,
            "height": browser.h,
            "png_b64": base64.b64encode(browser.capture()).decode(),
        }

    @app.post("/input")
    def input_(request: Request, body: dict):
        check(request)
        try:
            validate_input(body, browser.w, browser.h)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        with lock:
            try:
                browser.input(body)
                entry = {"sequence": len(inputs) + 1, "action": body["action"], "ok": True}
            except Exception as error:
                entry = {
                    "sequence": len(inputs) + 1,
                    "action": body["action"],
                    "ok": False,
                    "error": f"{type(error).__name__}: {error}",
                }
            inputs.append(entry)
            if log_path:
                with log_path.open("a") as stream:
                    stream.write(json.dumps(entry) + "\n")
        return entry

    return app

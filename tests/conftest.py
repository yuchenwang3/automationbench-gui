"""Shared fixture for local screenshot and input tests."""

import os
import socket
import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient

from cuanything.browser import TrustedBrowser, make_app
from cuanything.server import Hub, gui_app


@pytest.fixture
def screen(tmp_path):
    executable = os.environ.get("CUANYTHING_CHROME")
    hub = Hub(False)
    hub.load("sales-0002")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            gui_app(hub, "test-browser-secret"), host="127.0.0.1", port=port, log_level="error"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(500):
        if server.started:
            break
        time.sleep(0.01)
    browser = None
    try:
        browser = TrustedBrowser(
            f"http://127.0.0.1:{port}/", "test-browser-secret", executable_path=executable
        )
        client = TestClient(make_app(browser, "test-agent-token", tmp_path / "inputs.jsonl"))
        client.headers["x-cua-token"] = "test-agent-token"

        def input_(action, **args):
            result = client.post("/input", json={"action": action, **args})
            assert result.status_code == 200, result.text
            assert result.json()["ok"], result.json()

        def click(locator):
            # Tests use the DOM to locate a control. Actual drags, scrolls and
            # clicks go through the same physical input path as a policy.
            def position(page):
                return locator(page).evaluate("""el => {
                    const box = el.getBoundingClientRect();
                    const x = box.left + box.width / 2, y = box.top + box.height / 2;
                    for (let p = el.parentElement; p; p = p.parentElement) {
                        if (!['auto','scroll'].includes(getComputedStyle(p).overflowY)) continue;
                        const rect = p.getBoundingClientRect();
                        if (y >= rect.top && y < rect.bottom) continue;
                        const cy = (rect.top + rect.bottom) / 2;
                        return {x: (rect.left + rect.right) / 2, y: cy,
                                dy: Math.max(-1500, Math.min(1500, y - cy))};
                    }
                    return {x, y};
                }""")

            for _ in range(8):
                point = browser.run(position)
                if "dy" not in point:
                    input_("click", **point)
                    return
                input_("scroll", dx=0, **point)
            raise AssertionError("Could not bring the control into view")

        yield hub, browser, input_, click, tmp_path
    finally:
        if browser:
            browser.close()
        server.should_exit = True
        thread.join(10)

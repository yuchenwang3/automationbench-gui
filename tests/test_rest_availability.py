"""Regression for misleading executable controls on absent native endpoints."""

import json
import socket
import threading
import time

import uvicorn
from automationbench.tools.api import api_fetch

from cuanything import rest_backend
from cuanything.server import Hub, gui_app
from cuanything.session import Session


def test_unavailable_deposit_preserves_native_error_and_state():
    key = "rest.quickbooks.quickbooks.deposit.create"
    entry = rest_backend.catalog()[key]
    action = rest_backend.form(key, entry)
    assert action["available"] is False
    session = Session("finance-4093", tool_contract=rest_backend.PROFILE)
    before = session.world.model_dump(mode="json")
    args = {"path": {"companyId": "company"}, "body_text": "{}"}
    # The control label does not implement a synthetic deposit or alter grading.
    native = api_fetch(world=session.world.model_copy(deep=True), **rest_backend.compile_call(key, args))
    got = session.call(key, args)
    assert got["ok"] is False and got["result"] == json.loads(native)
    assert session.world.model_dump(mode="json") == before


def test_absent_endpoints_are_not_confused_with_custom_routes():
    statuses = [rest_backend.route_support(k) for k in rest_backend.catalog()]
    assert statuses.count(False) == 229
    assert statuses.count(None) == 41
    assert statuses.count(True) == 516
    # Availability is task-independent. A supported read remains available.
    key = "rest.quickbooks.quickbooks.query"
    if key not in rest_backend.catalog():
        key = next(
            k
            for k, e in rest_backend.catalog().items()
            if e["service"] == "quickbooks" and rest_backend.route_support(k) is True
        )
    assert rest_backend.form(key, rest_backend.catalog()[key])["available"] is True


def test_real_browser_cannot_submit_absent_deposit(tmp_path):
    from cuanything.browser import TrustedBrowser

    hub = Hub(False, tool_contract=rest_backend.PROFILE)
    hub.load("finance-4093")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    service = uvicorn.Server(
        uvicorn.Config(
            gui_app(hub, "fixture-only-secret"), host="127.0.0.1", port=port, log_level="error"
        )
    )
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    for _ in range(1000):
        if service.started:
            break
        time.sleep(0.01)
    browser = None
    try:
        browser = TrustedBrowser(f"http://127.0.0.1:{port}/", "fixture-only-secret", native_runtime=True)

        def click(selector):
            box = browser.run(lambda page: page.locator(selector).bounding_box())
            assert box
            browser.input(
                {"action": "click", "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
            )

        click('[data-app="quickbooks"]')
        key = "rest.quickbooks.quickbooks.deposit.create"
        title = rest_backend.form(key, rest_backend.catalog()[key])["title"]
        selector = "button.tool:has(h4:text-is(" + json.dumps(title, ensure_ascii=False) + "))"
        browser.run(lambda page: page.locator(selector).scroll_into_view_if_needed())
        assert browser.run(lambda page: page.locator(selector).is_disabled())
        assert "Unavailable in this workspace." in browser.run(
            lambda page: page.locator(selector).inner_text()
        )
        click(selector)
        assert not hub.session.log
        assert browser.run(lambda page: page.locator(".modal").count()) == 0
        (tmp_path / "unavailable-deposit.png").write_bytes(browser.capture())
    finally:
        if browser:
            browser.close()
        service.should_exit = True
        thread.join(10)

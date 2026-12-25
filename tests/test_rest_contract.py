"""Offline REST conversion regressions; these never issue model/API network calls."""

import copy
import json
import re
import socket
import threading
import time
from datetime import datetime

import pytest
import uvicorn
from automationbench.schema.world import WorldState
from automationbench.tools.api import api_fetch
from automationbench.tools.api.fetch import _url_to_internal_path

from cuanything import rest_backend
from cuanything.server import Hub, gui_app
from cuanything.session import Session

PROFILE = rest_backend.PROFILE


def test_preserve_omission_empty_null_false_array_and_leading_zero():
    for key, entry in rest_backend.catalog().items():
        assert all(
            f["type"] == "string"
            for f in rest_backend.form(key, entry)["fields"]
            if f["location"] == "path"
        )
    tool = "rest.pipefy.pipefy.cards.move"
    assert rest_backend.compile_call(tool, {"path": {"cardId": "00123"}}) == {
        "method": "POST",
        "url": "https://api.pipefy.com/graphql/cards/00123/move",
    }
    args = {
        "path": {"cardId": "00123"},
        "query": {"empty": "", "null": None, "false": False, "array": [None, False, "", "00123"]},
        "body_text": "",
    }
    call = rest_backend.compile_call(tool, args)
    assert json.loads(call["params"]) == args["query"]
    assert call["body"] == ""
    args["body_text"] = "null"
    assert rest_backend.compile_call(tool, args)["body"] == "null"
    args["body_text"] = '{"empty":"","null":null,"false":false,"array":[]}'
    assert rest_backend.compile_call(tool, args)["body"] == args["body_text"]


def test_identifier_encoding_matches_original_router():
    tool = "rest.google_sheets.sheets.spreadsheets.values.get"
    call = rest_backend.compile_call(
        tool, {"path": {"spreadsheetId": "00123", "range": "Exec Briefings!A1/B2"}}
    )
    path, _ = _url_to_internal_path(call["url"])
    assert path == "sheets/v4/spreadsheets/00123/values/Exec Briefings!A1/B2"
    # This retains upstream decoding (including slash); the adapter adds no ID coercion.
    assert "%2F" in call["url"] and "%20" in call["url"]


def test_original_service_denial_and_parse_error_preserved():
    gui = Session("support-1432", tool_contract=PROFILE)
    for tool, args in [
        ("rest.pipefy.pipefy.cards.move", {"path": {"cardId": "00123"}, "body_text": "{}"}),
        (
            "rest.gorgias.gorgias.tickets.create_message",
            {"path": {"ticket_id": "gm_t1"}, "body_text": "{broken"},
        ),
    ]:
        native = api_fetch(
            world=gui.world.model_copy(deep=True), **rest_backend.compile_call(tool, args)
        )
        actual = gui.call(tool, args)
        assert actual["result"] == json.loads(native)
        assert actual["ok"] is False
    assert gui.call("gorgias_create_ticket_message", {})["ok"] is False


def test_rest_read_and_write_equal_native_and_change_official_score(monkeypatch):
    import automationbench.tools.api.impl.gorgias as impl
    from automationbench.schema.gorgias import GorgiasMessage

    fixed = datetime(2026, 1, 1, 0, 0)

    class Clock:
        @staticmethod
        def now():
            return fixed

    monkeypatch.setattr(impl, "datetime", Clock)
    monkeypatch.setattr(
        impl, "GorgiasMessage", lambda **kw: GorgiasMessage(id="fixed-message", created_at=fixed, **kw)
    )
    gui = Session("support-1432", tool_contract=PROFILE)
    native = gui.world.model_copy(deep=True)
    before = gui.evaluate()["n_passed"]
    assert gui.view()["gorgias"] == {"responses": []}
    for tool, args in [
        ("rest.gorgias.gorgias.tickets.list", {}),
        (
            "rest.gorgias.gorgias.tickets.create_message",
            {
                "path": {"ticket_id": "gm_t1"},
                "body_text": json.dumps(
                    {
                        "body_text": "migrated",
                        "channel": "internal-note",
                        "from_agent": False,
                        "via": "helpdesk",
                        "public": False,
                    }
                ),
            },
        ),
    ]:
        expected = api_fetch(world=native, **rest_backend.compile_call(tool, args))
        actual = gui.call(tool, args)
        assert actual["ok"]
        assert actual["result"] == json.loads(expected)
        assert gui.world.model_dump(mode="json") == native.model_dump(mode="json")
    message = gui.world.gorgias.get_ticket_by_id("gm_t1").messages[-1]
    assert message.channel == "internal-note" and message.sender_type == "customer"
    assert gui.evaluate()["n_passed"] == before + 1
    assert all("receipt" not in row for row in gui.log)
    assert set(gui.view()["gorgias"]) == {"responses"}


@pytest.mark.parametrize("service", ["bamboohr", "recruitee", "basecamp3", "hubspot"])
def test_documented_url_adapter_fixes_reach_unchanged_router(service):
    import inspect

    chosen = {
        "bamboohr": "rest.bamboohr.bamboohr.employees.directory",
        "recruitee": "rest.recruitee.recruitee.offers.list",
        "basecamp3": "rest.basecamp3.basecamp3.todos.create",
        "hubspot": "rest.hubspot.hubspot.crm.deals.contacts.add",
    }
    key = chosen[service]
    entry = rest_backend.catalog()[key]
    args = {"path": {name: "00123" for name in re.findall(r"\{([^{}]+)\}", entry["endpoint"]["path"])}}
    call = rest_backend.compile_call(key, args)
    path, router = _url_to_internal_path(call["url"])
    assert any(
        method == call["method"] and re.match(pattern, path)
        for method, pattern, _ in inspect.getclosurevars(router).nonlocals["routes"]
    )
    # Exact unchanged api_fetch is also the service-gating implementation.
    world = WorldState()
    world.meta.allowed_services = []
    assert rest_backend.invoke(world, key, args) == api_fetch(world=world, **call)


@pytest.mark.parametrize(
    "key",
    [
        k
        for k, e in rest_backend.catalog().items()
        if e["endpoint"].get("source") == "pinned-native-router"
    ],
)
def test_extra_native_operation_reaches_exact_declared_handler(key):
    import inspect

    entry = rest_backend.catalog()[key]
    args = {"path": {name: "00123" for name in re.findall(r"\{([^{}]+)\}", entry["endpoint"]["path"])}}
    call = rest_backend.compile_call(key, args)
    path, router = _url_to_internal_path(call["url"])
    matches = [
        handler
        for method, pattern, handler in inspect.getclosurevars(router).nonlocals["routes"]
        if method == call["method"] and re.match(pattern, path)
    ]
    assert matches[0] == entry["endpoint"]["handler"]


def test_extra_native_sheets_lookup_and_format_update_match_upstream(monkeypatch):
    import cuanything.session as sm

    task = {
        "id": "rest-sheets-fixture",
        "apps": ["google_sheets"],
        "zapier_tools": [],
        "scored": False,
        "assertions": [],
        "initial_state": {
            "google_sheets": {
                "spreadsheets": [{"id": "sheet-a", "title": "Fixture"}],
                "worksheets": [{"id": "tab-a", "spreadsheet_id": "sheet-a", "title": "Sheet1"}],
                "rows": [
                    {
                        "id": "row-a",
                        "spreadsheet_id": "sheet-a",
                        "worksheet_id": "tab-a",
                        "row_id": 1,
                        "cells": {"A": "x"},
                        "background_color": "red",
                    }
                ],
            }
        },
    }
    monkeypatch.setattr(sm, "load_task", lambda *a, **k: copy.deepcopy(task))
    gui = Session(task["id"], tool_contract=PROFILE)
    native = gui.world.model_copy(deep=True)
    cases = [
        (
            "rest.google_sheets.google_sheets.native.values_lookup",
            {
                "path": {"spreadsheetId": "sheet-a", "worksheetId": "tab-a"},
                "query": {"lookupKey": "A", "lookupValue": "x"},
            },
        ),
        (
            "rest.google_sheets.google_sheets.native.values_rows_update",
            {
                "path": {"spreadsheetId": "sheet-a", "worksheetId": "tab-a", "rowId": "1"},
                "body_text": '{"cells":{"A":""},"textFormatBold":false}',
            },
        ),
    ]
    for key, args in cases:
        expected = json.loads(api_fetch(world=native, **rest_backend.compile_call(key, args)))
        result = gui.call(key, args)
        assert result["ok"] and result["result"] == expected
        assert gui.world.model_dump(mode="json") == native.model_dump(mode="json")
    assert gui.world.google_sheets.rows[0].cells["A"] == ""


def test_real_browser_rest_read_write_and_trusted_provenance(tmp_path):
    from cuanything.browser import TrustedBrowser

    h = Hub(False, tool_contract=PROFILE)
    h.load("support-1432")
    before = h.session.evaluate()["n_passed"]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    service = uvicorn.Server(
        uvicorn.Config(gui_app(h, "fixture-only-secret"), host="127.0.0.1", port=port, log_level="error")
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
            assert box, selector
            browser.input(
                {"action": "click", "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
            )

        def typein(selector, value):
            click(selector)
            browser.input({"action": "type", "text": value})

        click('[data-app="gorgias"]')
        click('button.tool:has(h4:text-is("Tickets · List"))')
        click('.modal button:text-is("Retrieve")')
        browser.run(
            lambda page: page.wait_for_selector('.modal header span:text-is("Tickets · List — Result")')
        )
        assert len(h.session.log) == 1 and h.session.log[0]["ok"]
        click('.modal button:text-is("Close")')
        click('button.tool:has(h4:text-is("Tickets · Create message"))')
        typein('[aria-label="Ticket id"]', "gm_t1")
        click('[aria-label="Include details"]')
        typein(
            '[aria-label="Details"]',
            json.dumps(
                {
                    "body_text": "migrated",
                    "channel": "internal-note",
                    "from_agent": True,
                    "via": "helpdesk",
                }
            ),
        )
        click('.modal button:text-is("Save")')
        browser.run(
            lambda page: page.wait_for_selector(
                '.modal header span:text-is("Tickets · Create message — Result")'
            )
        )
        assert len(h.session.log) == 2 and h.session.log[-1]["ok"]
        assert h.session.world.gorgias.get_ticket_by_id("gm_t1").messages[-1].channel == "internal-note"
        assert h.session.evaluate()["n_passed"] == before + 1
        for entry in h.session.log:
            assert entry["provenance"]["causal_contract"] == "cuanything-single-operation-event-v2"
            assert entry["provenance"]["flagged"] is False
        screenshot = browser.capture()
        (tmp_path / "rest-result.png").write_bytes(screenshot)
        (tmp_path / "rest-browser-evidence.json").write_text(
            json.dumps(
                {
                    "before_passed": before,
                    "after_passed": h.session.evaluate()["n_passed"],
                    "log": h.session.log,
                },
                indent=2,
            )
        )
    finally:
        if browser:
            browser.close()
        service.should_exit = True
        thread.join(10)


def test_rest_bootstrap_and_state_expose_only_native_operation_results():
    from fastapi.testclient import TestClient

    h = Hub(False, tool_contract=PROFILE)
    h.load("support-1432")
    c = TestClient(gui_app(h, "fixture-only-secret"))
    c.headers["x-cuanything-gui-token"] = "fixture-only-secret"
    bootstrap = c.get("/ui/bootstrap").json()
    assert bootstrap["contracts"]["observation"] == "native-rest-results-v1"
    assert "instruction" not in bootstrap and "assertions" not in bootstrap
    assert all(app["view"] == "rest" and app["collections"] == [] for app in bootstrap["apps"])
    state = c.get("/ui/state").json()
    assert all(value == {"responses": []} for value in state["state"].values())

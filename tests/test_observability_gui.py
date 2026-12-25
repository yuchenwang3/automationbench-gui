"""New readback surfaces, exercised with physical broker inputs on synthetic worlds."""

import os
from pathlib import Path

import pytest


def synthetic_workspace(monkeypatch, hub, apps, state, profile="automationbench-1.0.6"):
    from cuanything import session as module

    monkeypatch.setattr(
        module,
        "load_task",
        lambda *args: {
            "id": "ui-unit",
            "apps": apps,
            "zapier_tools": [],
            "assertions": [],
            "scored": False,
            "initial_state": state,
        },
    )
    hub.tool_contract = profile
    hub.load("ui-unit")


def visual(browser, path, name):
    png = browser.capture()
    (path / name).write_bytes(png)
    if os.environ.get("CUANYTHING_VISUAL_DIR"):
        output = Path(os.environ["CUANYTHING_VISUAL_DIR"])
        output.mkdir(parents=True, exist_ok=True)
        (output / name).write_bytes(png)


@pytest.mark.parametrize("width", [1280, 640])
def test_read_sheet_shows_all_rows_columns_without_selection_or_writes(screen, monkeypatch, width):
    hub, browser, input_, click, path = screen
    headers = ["Name", "Condition", "Action", "Minimum", "Maximum", "Owner", "Contact", "Notes"]
    note = "Observe the complete source condition before saving. " * 5
    synthetic_workspace(
        monkeypatch,
        hub,
        ["google_sheets"],
        {
            "google_sheets": {
                "spreadsheets": [{"id": "book-read", "title": "Operating manual"}],
                "worksheets": [
                    {
                        "id": "tab-read",
                        "spreadsheet_id": "book-read",
                        "title": "Rules",
                        "headers": headers,
                    }
                ],
                "rows": [
                    {
                        "id": f"row-{i}",
                        "spreadsheet_id": "book-read",
                        "worksheet_id": "tab-read",
                        "row_id": i + 2,
                        "cells": {h: note if h == "Notes" else f"Literal source {i}" for h in headers},
                    }
                    for i in range(3)
                ],
            }
        },
    )
    browser.run(lambda page: page.set_viewport_size({"width": width, "height": 800}))
    browser.run(lambda page: page.reload(wait_until="networkidle"))
    click(lambda page: page.get_by_role("button", name="Read sheet", exact=True))
    assert browser.run(lambda page: page.locator("#overlay .sh-full-table tbody tr").count()) == 3
    assert (
        browser.run(lambda page: page.locator("#overlay .sh-full-table thead th").all_text_contents())
        == ["Row"] + headers
    )
    assert note in browser.run(lambda page: page.locator("#overlay").inner_text())
    assert browser.run(
        lambda page: page.locator("#overlay .sh-full-table td").evaluate_all(
            "nodes => nodes.every(n => getComputedStyle(n).whiteSpace !== 'nowrap')"
        )
    )
    visual(browser, path, f"read-sheet-{width}.png")
    click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Close", exact=True))
    assert hub.need().log == []


def test_opaque_identifier_form_reaches_native_action_without_losing_prefixes(screen, monkeypatch):
    hub, browser, input_, click, path = screen
    synthetic_workspace(monkeypatch, hub, ["pipefy"], {"pipefy": {"actions": {}}}, profile="workflow-v3")
    browser.run(lambda page: page.reload(wait_until="networkidle"))
    click(lambda page: page.get_by_role("tab", name="Actions", exact=True))
    click(lambda page: page.get_by_role("heading", name="Move card", exact=True))
    assert "including prefixes" in browser.run(lambda page: page.locator("#overlay").inner_text())
    args = {"card_id": "request-neutral", "phase_id": "stage-neutral"}
    for key, value in args.items():
        click(lambda page, key=key: page.locator(f'#overlay [name="{key}"]'))
        input_("type", text=value)
    visual(browser, path, "opaque-identifiers.png")
    click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Run", exact=True))
    browser.run(lambda page: page.locator("#overlay").wait_for(state="hidden"))
    assert hub.need().log[-1]["args"] == args
    assert hub.need().world.pipefy.actions["move_card"][-1].params == args


@pytest.mark.parametrize("width", [1280, 640])
def test_read_row_exposes_every_column_without_writes(screen, monkeypatch, width):
    hub, browser, input_, click, path = screen
    headers = ["Role", "Condition", "Action", "Minimum", "Maximum", "Owner", "Contact", "Notes"]
    note = (
        "A customer-history condition applies to every covered action. Read the complete condition before saving. "
        * 3
    )
    synthetic_workspace(
        monkeypatch,
        hub,
        ["google_sheets"],
        {
            "google_sheets": {
                "spreadsheets": [{"id": "book-unit", "title": "Workflow rules"}],
                "worksheets": [
                    {
                        "id": "tab-unit",
                        "spreadsheet_id": "book-unit",
                        "title": "Rules",
                        "headers": headers,
                    }
                ],
                "rows": [
                    {
                        "id": "row-a",
                        "spreadsheet_id": "book-unit",
                        "worksheet_id": "tab-unit",
                        "row_id": 2,
                        "cells": {h: note if h == "Notes" else "Source value" for h in headers},
                    },
                    {
                        "id": "row-b",
                        "spreadsheet_id": "book-unit",
                        "worksheet_id": "tab-unit",
                        "row_id": 3,
                        "cells": {"Role": "Second rule", "Notes": "An exception is stated in this row."},
                    },
                ],
            }
        },
    )
    browser.run(lambda page: page.set_viewport_size({"width": width, "height": 800}))
    browser.run(lambda page: page.reload(wait_until="networkidle"))
    click(lambda page: page.locator('td.sh-cell[data-row="2"]').first)
    click(lambda page: page.get_by_role("button", name="Read row", exact=True))
    assert (
        browser.run(lambda page: page.locator("#overlay .read-fields dt").all_text_contents()) == headers
    )
    assert note in browser.run(lambda page: page.locator("#overlay .read-fields").inner_text())
    assert browser.run(
        lambda page: page.locator("#overlay .read-fields dd").last.evaluate(
            "n => n.scrollWidth <= n.clientWidth"
        )
    )
    visual(browser, path, f"row-reader-{width}.png")
    click(lambda page: page.get_by_role("button", name="Next row", exact=True))
    assert "Second rule" in browser.run(lambda page: page.locator("#overlay").inner_text())
    click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Close", exact=True))
    assert browser.run(lambda page: page.locator("td.sh-on").get_attribute("data-row")) == "3"
    assert hub.need().log == []


def test_saved_receipt_and_repeat_recovery_through_physical_inputs(screen, monkeypatch):
    hub, browser, input_, click, path = screen
    synthetic_workspace(
        monkeypatch,
        hub,
        ["gorgias"],
        {
            "gorgias": {
                "tickets": [
                    {
                        "id": "ticket-alpha",
                        "subject": "Customer request",
                        "status": "open",
                        "channel": "email",
                        "messages": [],
                    }
                ]
            }
        },
        profile="persisted-v2",
    )
    browser.run(lambda page: page.reload(wait_until="networkidle"))
    click(lambda page: page.get_by_role("tab", name="Actions", exact=True))

    def submit():
        click(lambda page: page.get_by_role("heading", name="Create ticket message", exact=True))
        for key, value in {
            "ticket_id": "ticket-alpha",
            "channel": "internal-note",
            "body_text": "Moved to the new help desk.",
        }.items():
            for _ in range(4):
                box = browser.run(
                    lambda page, key=key: page.locator(f'#overlay [name="{key}"]').bounding_box()
                )
                if 100 < box["y"] and box["y"] + box["height"] < 700:
                    break
                input_("scroll", x=950, y=550, dx=0, dy=450 if box["y"] > 400 else -450)
            click(lambda page, key=key: page.locator(f'#overlay [name="{key}"]'))
            input_("type", text=value)
        click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Run", exact=True))
        browser.run(lambda page: page.locator("#overlay").wait_for(state="hidden"))
        browser.run(lambda page: page.locator("#save-receipt").wait_for(state="visible"))

    submit()
    assert hub.need().world.gorgias.tickets[0].messages[0].channel == "internal-note"
    assert "internal-note" in browser.run(lambda page: page.locator("#save-receipt").inner_text())
    visual(browser, path, "saved-message-receipt.png")
    click(lambda page: page.get_by_role("button", name="Close saved changes", exact=True))
    submit()
    assert len(hub.need().world.gorgias.tickets[0].messages) == len(hub.need().log) == 1
    assert (
        browser.run(lambda page: page.locator("#save-receipt header strong").inner_text())
        == "Already saved"
    )
    visual(browser, path, "repeat-protected.png")
    click(lambda page: page.get_by_role("button", name="Repeat as new…", exact=True))
    click(lambda page: page.locator("#overlay footer").get_by_role("button", name="Repeat", exact=True))
    browser.run(lambda page: page.locator("#overlay").wait_for(state="hidden"))
    assert len(hub.need().world.gorgias.tickets[0].messages) == len(hub.need().log) == 2
    assert all(not action["provenance"]["flagged"] for action in hub.need().log)

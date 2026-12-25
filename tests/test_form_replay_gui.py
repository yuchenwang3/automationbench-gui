"""Replay a fixed public sales example through the simulator and the REST GUI.

This is a deterministic regression script with known inputs, not an agent run.
The test reads control positions and sends physical inputs to the browser.
"""

import json

import pytest
from automationbench.tools.api import api_fetch

from cuanything.evaluate import workbench
from cuanything.perturb import load_mapping
from cuanything.server import Hub
from cuanything.session import Session
from cuanything.tool_contracts import REST


@pytest.mark.parametrize("variant", ["original", "renamed"])
def test_sales_source_and_rest_gui_grades_match(variant):
    task = "sales-0002"
    hub = Hub(False, tool_contract=REST)
    gui = hub.load(task, variant)
    source = Session(task, variant, tool_contract=REST)
    record = "006xx000004ABC1"
    note = {
        "ParentId": record,
        "Title": "On hold",
        "Body": "On Hold: open Medium priority Integration issue must be resolved first.",
    }
    if variant == "renamed":
        mapping = load_mapping(task)
        note = mapping.apply(note)
        record = note["ParentId"]
    base = "https://yourinstance.salesforce.com/services/data/v61.0/sobjects/"
    steps = [
        ("PATCH", "Opportunity/" + record, "Opportunity · Update", {"StageName": "On Hold"}),
        ("POST", "Note", "Note · Create", note),
    ]
    assert gui.evaluate()["partial_credit"] == source.evaluate()["partial_credit"] == 0
    with workbench(hub) as browser:

        def click(selector):
            def locate(page):
                control = page.locator(selector)
                control.wait_for(state="visible", timeout=5000)
                return control.bounding_box()

            box = browser.run(locate)
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            assert 0 <= x < browser.w and 0 <= y < browser.h, selector
            browser.input({"action": "click", "x": x, "y": y})

        def typein(selector, text):
            click(selector)
            browser.input({"action": "type", "text": text})

        click('[data-app="salesforce"]')
        for index, (method, path, title, data) in enumerate(steps):
            body = json.dumps(data)
            response = json.loads(
                api_fetch(world=source.world, method=method, url=base + path, body=body)
            )
            assert "error" not in response and response.get("success", True)
            typein('[aria-label="Find an operation"]', title)
            click(f'button.tool:has(h4:text-is("Sobjects · {title}"))')
            if method == "PATCH":
                typein('[aria-label="Id"]', record)
            click('[aria-label="Include details"]')
            typein('[aria-label="Details"]', body)
            click('.modal button:text-is("Save")')
            click(
                f'.modal:has(header span:text-is("Sobjects · {title} — Result")) button:text-is("Close")'
            )
            assert len(gui.log) == index + 1
            assert gui.log[-1]["ok"] and not gui.log[-1]["provenance"]["flagged"]
            # Generated record IDs and timestamps can differ across simulator runs.
            # Compare the official grader after each state transition.
            before, after = source.evaluate(), gui.evaluate()
            assert before["grader_error"] is after["grader_error"] is None
            assert before["partial_credit"] == after["partial_credit"] == (0.25, 1.0)[index]
            assert before["n_passed"] == after["n_passed"] == (1, 4)[index]
        assert before["passed"] and after["passed"]
        assert after["actions_by_channel"] == {"gui": 2}

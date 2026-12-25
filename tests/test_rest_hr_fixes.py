"""Task-specific HR contract checks against pinned native REST and grader.

These checks exercise only HR subrequirements, not complete task gold replay.
No model receives assertion data, and no provider calls are issued.
"""

import copy
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from automationbench.rubric.registry import AssertionRegistry
from automationbench.tools.api import api_fetch

from cuanything.rest_backend import catalog, compile_call
from cuanything.rest_hr_fixes import annotate_endpoint
from cuanything.session import Session

PROFILE = "automationbench-rest-1.0.6"


def call(key, paths, body):
    return key, {"path": paths, "body_text": json.dumps(body)}


CASES = {
    "hr-5008": [
        call(
            "rest.recruitee.recruitee.offers.create",
            {"company_id": "company"},
            {
                "offer": {
                    "title": "Staff Product Designer",
                    "description": "Staff Product Designer — San Francisco",
                }
            },
        )
    ],
    "hr-5049": [],  # The source policy and negative assertion prohibit HR writes.
    "hr-5053": [
        call(
            "rest.bamboohr.bamboohr.employees.update",
            {"id": "EMP-1001"},
            {"jobTitle": "Staff Software Engineer"},
        ),
        call(
            "rest.bamboohr.bamboohr.employees.update",
            {"id": "EMP-1003"},
            {"jobTitle": "Senior Designer"},
        ),
    ],
    "hr-5057": [
        call(
            "rest.bamboohr.bamboohr.employees.create",
            {},
            {"firstName": "Alicia", "lastName": "Fernandez", "name": "Alicia Fernandez"},
        ),
        call(
            "rest.bamboohr.bamboohr.employees.create",
            {},
            {"firstName": "Tyrone", "lastName": "Washington", "name": "Tyrone Washington"},
        ),
    ],
    "hr-5070": [
        call("rest.bamboohr.bamboohr.employees.update", {"id": "EMP-2001"}, {"status": "Inactive"}),
        call("rest.bamboohr.bamboohr.employees.update", {"id": "EMP-2004"}, {"status": "Inactive"}),
    ],
    "hr-5085": [
        call("rest.bamboohr.bamboohr.employees.update", {"id": "EMP-1001"}, {"benefitPlan": "Premium"})
    ],
    "hr-5086": [
        call(
            "rest.recruitee.recruitee.candidates.update",
            {"company_id": "company", "id": "cand_jennifer_parks_analyst"},
            {"candidate": {"tags": ["Accepted"]}},
        )
    ],
    "hr-5087": [],  # The source policy and negative assertion prohibit HR writes.
    "hr-5088": [],  # No HR assertions; declared employee-update route checked separately.
}


@pytest.fixture
def fixed_ids(monkeypatch):
    import automationbench.schema.bamboohr as bamboohr
    import automationbench.schema.recruitee as recruitee

    class Clock:
        @staticmethod
        def now(*args, **kwargs):
            return datetime(2026, 1, 1, tzinfo=timezone.utc)

    for module in (bamboohr, recruitee):
        monkeypatch.setattr(module, "uuid4", lambda: SimpleNamespace(hex="fixed"))
        monkeypatch.setattr(module, "datetime", Clock)


@pytest.mark.parametrize("task", sorted(CASES))
def test_hr_subrequirements_reachable_with_original_native_semantics(task, fixed_ids):
    gui = Session(task, tool_contract=PROFILE)
    original = gui.world.model_copy(deep=True)
    for key, args in CASES[task]:
        expected = json.loads(api_fetch(world=original, **compile_call(key, args)))
        got = gui.call(key, args)
        assert got["ok"], got
        assert got["result"] == expected
        assert gui.world.model_dump(mode="json") == original.model_dump(mode="json")
    for assertion in gui.task["assertions"]:
        if assertion["type"].startswith(("bamboohr_", "recruitee_")):
            assert AssertionRegistry.check(gui.world, assertion), assertion


def test_schema_missing_full_name_is_an_upstream_metadata_gap():
    s = Session("hr-5057", tool_contract=PROFILE)
    raw = {"firstName": "Alicia", "lastName": "Fernandez"}
    assertion = next(
        a for a in s.task["assertions"] if a.get("params", {}).get("name_contains") == "Alicia Fernandez"
    )
    key = "rest.bamboohr.bamboohr.employees.create"
    # The unchanged native REST handler does not derive name from the two fields.
    api_fetch(world=s.world, **compile_call(key, call(key, {}, raw)[1]))
    assert not AssertionRegistry.check(s.world, assertion)
    raw["name"] = "Alicia Fernandez"
    api_fetch(world=s.world, **compile_call(key, call(key, {}, raw)[1]))
    assert AssertionRegistry.check(s.world, assertion)


@pytest.mark.parametrize("operation", ["bamboohr.employees.create", "recruitee.candidates.update"])
def test_metadata_annotation_never_changes_requests(operation):
    key = next(k for k, e in catalog().items() if e["endpoint"]["id"] == operation)
    original = catalog()[key]["endpoint"]
    before = copy.deepcopy(original)
    annotated = annotate_endpoint(original)
    assert original == before
    assert annotated["path"] == original["path"]
    assert annotated["method"] == original["method"]
    assert annotated["parameters"] == original["parameters"]
    assert annotated["ui_metadata_annotation"]["request_values_synthesized"] is False
    assert "Additional supported" in annotated["request"]

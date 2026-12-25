"""End-to-end checks for the portable policy adapter."""

from dataclasses import asdict, fields
from io import BytesIO

import pytest
from PIL import Image

from cuanything.evaluate import Observation, evaluate, task_ids


def test_public_split():
    public = task_ids()
    all_ids = task_ids(scored_only=False)
    assert len(public) == len(set(public)) == 600
    assert len(all_ids) == len(set(all_ids)) == 800
    assert set(public) < set(all_ids)
    assert "finance-4035" in public


def test_screenshot_and_no_action():
    observations = []

    def finish(obs):
        observations.append(obs)

    result = evaluate("finance-4035", finish)
    (obs,) = observations
    assert obs.step == 1 and obs.max_steps == 400
    assert {f.name for f in fields(Observation)} == {
        "instruction",
        "system_prompt",
        "png",
        "step",
        "max_steps",
        "width",
        "height",
    }
    assert obs.instruction and "~50 tool-using" not in obs.system_prompt
    assert Image.open(BytesIO(obs.png)).size == (obs.width, obs.height) == (1920, 1080)
    assert result.renderer == "rest" and result.scored
    assert result.steps == result.operations == result.flagged_operations == 0
    assert result.stop_reason == "finished" and 0 <= result.partial_credit <= 1
    assert "assertions" not in asdict(result)


def test_enforce_step_limit():
    result = evaluate("sales-0002", lambda obs: {"action": "move", "x": 200, "y": 150}, max_steps=1)
    assert result.steps == 1 and result.stop_reason == "step_limit"
    assert result.operations == 0 and result.flagged_operations == 0


@pytest.mark.parametrize("kwargs", [{"max_steps": 0}, {"variant": "other"}, {"renderer": "other"}])
def test_invalid_setting(kwargs):
    with pytest.raises(ValueError):
        evaluate("sales-0002", lambda _: None, **kwargs)


def test_all_scored_rest_workflows_start_and_grade():
    """Check all six domains with the upstream scorer and no agent actions."""
    import json
    from collections import Counter

    from cuanything.server import Hub, specs_for
    from cuanything.tool_contracts import REST

    hub = Hub(False, tool_contract=REST)
    domains = Counter()
    checks = 0
    for task_id in task_ids():
        session = hub.load(task_id)
        forms = specs_for(session)
        assert len(forms) == len(session.task["apps"])
        json.dumps(forms, allow_nan=False)
        grade = session.evaluate()
        assert grade["grader_error"] is None and grade["actions"] == 0
        assert not grade["passed"] and grade["partial_credit"] == 0
        checks += grade["n_scored"]
        domains[session.task["domain"]] += 1
    assert len(domains) == 6 and set(domains.values()) == {100}
    assert checks == 5729

import json
from dataclasses import replace

import pytest

from cuanything import benchmark
from cuanything.evaluate import Result

ROW = Result("one", "original", "rest", True, True, 1.0, 12, 50, "finished", 2, 0)


def test_summary_distinguishes_full_partial_and_limits():
    other = replace(
        ROW, task="two", passed=False, partial_credit=0.25, stop_reason="step_limit", steps=50
    )
    report = benchmark.summarize([ROW, other])
    assert report["tasks"] == 2 and report["full_count"] == report["at_limit"] == 1
    assert report["full_pct"] == 50 and report["partial_pct"] == 62.5


@pytest.mark.parametrize(
    "changes",
    [
        {"task": "one"},
        {"scored": False},
        {"max_steps": 70},
        {"variant": "renamed"},
        {"renderer": "typed"},
        {"flagged_operations": 1},
        {"partial_credit": float("nan")},
    ],
)
def test_invalid_comparison(changes):
    other = replace(replace(ROW, task="two"), **changes)
    with pytest.raises(ValueError):
        benchmark.summarize([ROW, other])


def test_suite_fresh_policy_and_new_file(tmp_path, monkeypatch):
    seen = []

    def fake_evaluate(task, policy, **kwargs):
        seen.append(policy)
        return replace(ROW, task=task)

    monkeypatch.setattr(benchmark, "task_ids", lambda: ["one", "two"])
    monkeypatch.setattr(benchmark, "evaluate", fake_evaluate)
    out = tmp_path / "results.jsonl"

    def factory():
        return lambda obs: None

    report = benchmark.run_suite(factory, out)
    assert report["tasks"] == 2 and seen[0] is not seen[1]
    assert [json.loads(line)["task"] for line in out.read_text().splitlines()] == ["one", "two"]
    with pytest.raises(FileExistsError):
        benchmark.run_suite(factory, out)
    with pytest.raises(ValueError):
        benchmark.run_suite(factory, tmp_path / "bad.jsonl", tasks=["one", "one"])


@pytest.mark.parametrize(
    "options", [{"max_steps": 0}, {"max_steps": True}, {"renderer": "unknown"}, {"variant": "other"}]
)
def test_invalid_settings_never_create_an_output_file(tmp_path, options):
    path = tmp_path / "bad.jsonl"
    with pytest.raises(ValueError):
        benchmark.run_suite(lambda: lambda _: None, path, tasks=["sales-0002"], **options)
    assert not path.exists()


@pytest.mark.parametrize(
    "changes",
    [
        {"steps": -1},
        {"steps": 51},
        {"stop_reason": "step_limit"},
        {"passed": 1},
        {"partial_credit": 0.5},
    ],
)
def test_reject_inconsistent_episode(changes):
    with pytest.raises(ValueError):
        benchmark.summarize([replace(ROW, **changes)])

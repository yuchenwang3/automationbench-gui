"""Reproducibility checks use the local simulator and synthetic model outputs."""

import json

import pytest

from analysis import form_replay, paired, plugin_audit, verify_tasks
from cuanything import perturb


def test_export_and_initial_grades_match_every_source_task():
    stats = verify_tasks.verify()
    assert stats["source_rows_checked"] == 800
    assert stats["scored"] == 600
    assert stats["renamed"] == 788
    assert stats["unchanged_variants"] == 12
    assert stats["initial_assertions_checked"] == 9855


def test_typed_plugins():
    summary, _ = plugin_audit.collect()
    assert summary["plugins_identical_to_generator_output"] == 48
    assert not summary["plugins_differing_from_generator_output"]
    assert not summary["missing_services"]
    assert summary["automationbench_typed_tools_total"] == 560


def test_grader_exceptions_are_not_comparable_outcomes(monkeypatch):
    def fail(world, assertion):
        raise RuntimeError("grader failed")

    monkeypatch.setattr(perturb.AssertionRegistry, "check", staticmethod(fail))
    with pytest.raises(RuntimeError, match="grader failed"):
        perturb._check_all({}, [{}])


def test_preview_does_not_write_a_variant(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(perturb, "TASKS_RENAMED_DIR", tmp_path)
    perturb.main(["--task", "sales-0002", "--show"])
    assert "Fallback: None" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())
    with pytest.raises(FileExistsError):
        perturb.export(tmp_path, task_id="sales-0002")


def test_local_spreadsheet_read_and_write():
    checks = form_replay.replay_example()
    assert len(checks) == 2
    assert all(item["same_result"] and item["same_state"] for item in checks)


def test_replay_requires_unambiguous_query_and_visible_app():
    url = "https://sheets.googleapis.com/v4/spreadsheets/sheet-a/values/tab-a:lookup"
    with pytest.raises(ValueError, match="Repeated query"):
        form_replay.realize({"url": url + "?lookupKey=A&lookupKey=B"}, {"google_sheets"})
    with pytest.raises(ValueError, match="outside"):
        form_replay.realize({"url": url}, {"gmail"})


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_pair_by_task_id_even_if_order_and_budgets_differ(tmp_path):
    def rows(outcomes, budget):
        return [
            {
                "task": str(i),
                "passed": passed,
                "max_steps": budget,
                "partial_credit": 1 if passed else 0.25,
            }
            for i, passed in enumerate(outcomes)
        ]

    first = write(tmp_path / "first", rows([True, True, False, False], 50))
    second = write(tmp_path / "second", reversed(rows([True, False, True, False], 400)))
    report = paired.compare(first, second)
    assert report["paired_tasks"] == 4
    assert [report[k] for k in ("both", "first_only", "second_only", "neither")] == [1, 1, 1, 1]
    assert report["first"]["partial_pct"] == 62.5
    assert report["first_minus_second_pp"] == 0


def test_no_silent_intersection(tmp_path):
    first = write(tmp_path / "a", [{"task": "one", "passed": True}])
    second = write(tmp_path / "b", [{"task": "two", "passed": True}])
    with pytest.raises(ValueError, match="Task sets differ"):
        paired.compare(first, second)


@pytest.mark.parametrize(
    "change",
    [
        {"task": "one"},
        {"task": ""},
        {"passed": 0},
        {"max_steps": 50},
        {"max_steps": 0},
        {"variant": "renamed"},
        {"scored": False},
        {"partial_credit": 0.9},
        {"grader_error": "error"},
        {"flagged_operations": 1},
        {"stop_reason": "step_limit", "steps": 1},
    ],
)
def test_reject_invalid_rows(tmp_path, change):
    one = {"task": "one", "passed": True, "max_steps": 400}
    two = {**one, "task": "two", **change}
    with pytest.raises(ValueError):
        paired.load(write(tmp_path / "score", [one, two]))

"""Use an entirely synthetic bulletin and a made-up question for regression tests."""

from __future__ import annotations

import csv

import pytest

from cuanything import officeqa
from cuanything.build_officeqa import build
from cuanything.evaluate import workbench
from cuanything.server import Hub


def write_snapshot(root):
    root.mkdir()
    (root / "officeqa_pro.csv").write_text("uid\nsample\n")
    with (root / "officeqa_full.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["uid", "question", "answer", "difficulty", "source_files"])
        writer.writerow(
            [
                "sample",
                "How many bicycles did Exampletown buy?",
                "27",
                "synthetic",
                "example_2001_01.txt",
            ]
        )
    docs = root / "treasury_bulletins_parsed" / "transformed"
    docs.mkdir(parents=True)
    (docs / "example_2001_01.txt").write_text(
        "Fictional issue\nExampletown bought 27 bicycles for its park.\n"
    )


@pytest.fixture
def library(tmp_path, monkeypatch):
    snapshot = tmp_path / "source"
    write_snapshot(snapshot)
    out = tmp_path / "build"
    assert build(snapshot, out, full=False) == (1, 1, 1)
    monkeypatch.setattr(officeqa, "TASKS", out / "tasks_officeqa")
    monkeypatch.setattr(officeqa, "CORPUS", out / "data_officeqa/corpus.sqlite")
    return snapshot, out


def test_partial_input_never_installs_a_full_snapshot(tmp_path):
    write_snapshot(tmp_path / "source")
    with pytest.raises(ValueError, match="246 Full"):
        build(tmp_path / "source", tmp_path / "out")
    assert not (tmp_path / "out/tasks_officeqa").exists()


def test_build_preserves_existing_data(library):
    snapshot, out = library
    before = officeqa.CORPUS.read_bytes()
    with pytest.raises(FileExistsError):
        build(snapshot, out, full=False)
    assert officeqa.CORPUS.read_bytes() == before
    assert (officeqa.TASKS / "pro.txt").read_text() == "officeqa-sample\n"


def test_search_read_and_rescore(library):
    session = officeqa.OfficeQASession("officeqa-sample")
    try:
        assert not session.evaluate()["passed"]
        (hit,) = session.call("officeqa_search", {"query": "bicycles"})["result"]["hits"]
        line = session.call("officeqa_read", {"file": hit["file"]})["result"]["lines"][hit["line"]]
        assert "27 bicycles" in line["text"]
        session.call("officeqa_submit_answer", {"answer": "11"})
        assert not session.evaluate()["passed"]
        session.call("officeqa_submit_answer", {"answer": "27"})
        assert session.evaluate()["passed"]
    finally:
        session.db.close()


def test_library_gui_roundtrip(library):
    hub = Hub(False)
    session = hub.load("officeqa-sample")
    try:
        with workbench(hub) as browser:

            def click(selector):
                def locate(page):
                    control = page.locator(selector).first
                    control.wait_for(state="visible")
                    return control.bounding_box()

                box = browser.run(locate)
                browser.input(
                    {
                        "action": "click",
                        "x": box["x"] + box["width"] / 2,
                        "y": box["y"] + box["height"] / 2,
                    }
                )

            click("#oq-query")
            browser.input({"action": "type", "text": "bicycles"})
            click("#oq-search")
            click(".oq-hit")
            assert "27 bicycles" in browser.run(lambda p: p.locator("#oq-doc").inner_text())
            click("#oq-answer")
            browser.input({"action": "type", "text": "27"})
            click("#oq-submit")
            assert "Recorded answer: 27" in browser.run(lambda p: p.locator(".oq-status").inner_text())
            result = session.evaluate()
            assert result["passed"] and result["actions_by_channel"] == {"gui": 3}
    finally:
        session.db.close()


def test_switching_tasks_closes_the_previous_library(library):
    import sqlite3

    hub = Hub(False)
    session = hub.load("officeqa-sample")
    hub.load("sales-0002")
    with pytest.raises(sqlite3.ProgrammingError):
        session.db.execute("SELECT 1")

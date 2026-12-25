"""Replay two local spreadsheet operations through the source and generated form paths.

The URLs here are keys for the pinned AutomationBench simulator. Both worlds live
in memory. No service requests, accounts or model calls are involved.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from urllib.parse import parse_qsl, unquote, urlsplit

from automationbench.schema.world import WorldState
from automationbench.tools.api import api_fetch

from cuanything import rest_backend


@lru_cache(maxsize=1)
def templates():
    by_method = {}
    for key, spec in rest_backend.catalog().items():
        template = spec["url"]
        names = re.findall(r"\{([^{}]+)\}", template)
        pattern = re.escape(template)
        for name in names:
            pattern = pattern.replace(re.escape("{" + name + "}"), "([^/?#]+)")
        specificity = len(re.sub(r"\{[^{}]+\}", "", template))
        by_method.setdefault(spec["endpoint"]["method"], []).append(
            (re.compile(pattern), names, key, specificity)
        )
    return by_method


def realize(call: dict, apps: set[str]) -> tuple[str, dict]:
    """Map one local api_fetch request to typed input for a visible operation."""
    method = call.get("method", "GET").upper()
    parts = urlsplit(call["url"])
    base = parts._replace(query="", fragment="").geturl()
    matches = []
    for pattern, names, key, specificity in templates().get(method, []):
        if match := pattern.fullmatch(base):
            path = {name: unquote(v) for name, v in zip(names, match.groups(), strict=True)}
            matches.append((specificity, key, path))
    if not matches:
        raise ValueError("No generated form matches this operation")
    matches.sort(key=lambda m: m[0], reverse=True)
    if len(matches) > 1 and matches[0][0] == matches[1][0]:
        raise ValueError("Ambiguous form mapping")
    _, key, path = matches[0]
    entry = rest_backend.catalog()[key]
    if entry["service"] not in apps:
        raise ValueError("Operation is outside this task's workspace")
    form = rest_backend.form(key, entry)
    if form["available"] is False:
        raise ValueError("The form is disabled in this workbench")
    allowed = {f["name"] for f in form["fields"] if f["location"] == "path"}
    fields = {"path": {k: v for k, v in path.items() if k in allowed}}
    query = parse_qsl(parts.query, keep_blank_values=True)
    if len(dict(query)) != len(query):
        raise ValueError("Repeated query keys cannot be represented by one form field")
    params = call.get("params", {})
    if params in (None, ""):
        params = {}
    if isinstance(params, str):
        params = json.loads(params)
    if not isinstance(params, dict):
        raise ValueError("Query parameters must be an object")
    if query or "params" in call:
        fields["query"] = {**dict(query), **params}
    if "body" in call:
        if not form["supports_body"]:
            raise ValueError("This operation has no request body editor")
        body = call["body"]
        fields["body_text"] = body if isinstance(body, str) else json.dumps(body)
    return key, fields


def fixture():
    return WorldState(
        google_sheets={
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
    )


def replay_example():
    source = fixture()
    gui = source.model_copy(deep=True)
    base = "https://sheets.googleapis.com/v4/spreadsheets/sheet-a/values/tab-a"
    calls = [
        {
            "method": "GET",
            "url": base + ":lookup",
            "params": json.dumps({"lookupKey": "A", "lookupValue": "x"}),
        },
        {"method": "PUT", "url": base + "/rows/1", "body": '{"cells":{"A":""},"textFormatBold":false}'},
    ]
    checks = []
    for call in calls:
        tool, fields = realize(call, {"google_sheets"})
        expected = json.loads(api_fetch(world=source, **call))
        actual = json.loads(rest_backend.invoke(gui, tool, fields))
        if isinstance(expected, dict) and ("error" in expected or expected.get("success") is False):
            raise ValueError(f"Simulator rejected the example for {tool}")
        if expected != actual or source.model_dump(mode="json") != gui.model_dump(mode="json"):
            raise ValueError(f"Response or state differs for {tool}")
        checks.append({"form": tool, "same_result": True, "same_state": True})
    if gui.google_sheets.rows[0].cells["A"] != "":
        raise ValueError("The write did not reach the simulated spreadsheet")
    return checks


if __name__ == "__main__":
    print(json.dumps(replay_example(), indent=2))

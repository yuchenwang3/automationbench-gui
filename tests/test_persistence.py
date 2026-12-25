import copy

import pytest

from cuanything import session as session_module
from cuanything.receipts import state_receipt
from cuanything.session import Session
from cuanything.tool_contracts import LEGACY, PERSISTED, SCORE_CONTRACT


@pytest.fixture
def make_session(monkeypatch):
    task = {
        "id": "unit-workspace",
        "apps": ["gmail", "gorgias"],
        "zapier_tools": [],
        "scored": False,
        "assertions": [],
        "initial_state": {
            "gmail": {
                "messages": [
                    {
                        "id": "mail-alpha",
                        "subject": "Status update",
                        "body_plain": "For reference.",
                        "label_ids": ["INBOX", "UNREAD"],
                        "is_read": False,
                    }
                ]
            },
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
            },
        },
    }
    monkeypatch.setattr(session_module, "load_task", lambda *args: copy.deepcopy(task))
    return lambda profile=LEGACY: Session("unit-workspace", tool_contract=profile)


def message_args(channel="internal-note"):
    return {
        "ticket_id": "ticket-alpha",
        "body_text": "Transferred to the new help desk.",
        "sender_type": "agent",
        "channel": channel,
    }


def test_versioned_message_channel_and_actual_persistence_receipt(make_session):
    old = make_session()
    legacy = old.call("gorgias_create_ticket_message", message_args(), with_receipt=True)
    assert old.world.gorgias.tickets[0].messages[-1].channel == "email"
    assert {"field": "channel", "submitted": "internal-note", "saved": "email"} in legacy["receipt"][
        "mismatches"
    ]
    fixed = make_session(PERSISTED)
    result = fixed.call("gorgias_create_ticket_message", message_args(), with_receipt=True)
    assert fixed.world.gorgias.tickets[0].messages[-1].channel == "internal-note"
    assert result["receipt"]["outcome"] == "changed" and not result["receipt"]["mismatches"]
    assert any(c["fields"].get("channel") == "internal-note" for c in result["receipt"]["changes"])
    assert old.evaluate()["score_contract"] == fixed.evaluate()["score_contract"] == SCORE_CONTRACT


def test_undefined_label_rejected_only_in_opt_in_contract_then_create_and_apply(make_session):
    args = {"message_id": "mail-alpha", "label_name": "REVIEWED"}
    old = make_session()
    assert old.call("gmail_add_label_to_email", args)["ok"]
    assert old.world.gmail.labels == []
    fixed = make_session(PERSISTED)
    rejected = fixed.call("gmail_add_label_to_email", args, with_receipt=True)
    assert not rejected["ok"] and "create it before" in rejected["result"]["error"]
    assert "REVIEWED" not in fixed.world.gmail.messages[0].label_ids
    assert rejected["receipt"]["outcome"] == "error" and not rejected["receipt"]["changes"]
    created = fixed.call("gmail_create_label", {"name": "REVIEWED"}, with_receipt=True)
    assert created["ok"] and fixed.world.gmail.labels[0].name == "REVIEWED"
    assert fixed.call("gmail_add_label_to_email", args)["ok"]
    assert "REVIEWED" in fixed.world.gmail.messages[0].label_ids


def test_request_replay_never_executes_twice_and_identifier_cannot_change_fields(make_session):
    s = make_session()
    a = s.call(
        "gorgias_create_ticket_message", message_args(), with_receipt=True, request_id="request-alpha"
    )
    b = s.call(
        "gorgias_create_ticket_message", message_args(), with_receipt=True, request_id="request-alpha"
    )
    assert a["result"] == b["result"] and b["receipt"]["replayed"]
    assert len(s.world.gorgias.tickets[0].messages) == len(s.log) == 1
    changed = s.call("gorgias_create_ticket_message", message_args("email"), request_id="request-alpha")
    assert not changed["ok"] and len(s.log) == 1


def test_state_sensitive_repeat_protection_and_deliberate_repeat(make_session):
    s = make_session(PERSISTED)
    a = s.call(
        "gorgias_create_ticket_message", message_args(), with_receipt=True, request_id="request-alpha"
    )
    b = s.call(
        "gorgias_create_ticket_message", message_args(), with_receipt=True, request_id="request-beta"
    )
    assert a["result"] == b["result"] and b["replayed"]
    assert len(s.world.gorgias.tickets[0].messages) == 1
    c = s.call(
        "gorgias_create_ticket_message", message_args(), allow_duplicate=True, request_id="request-gamma"
    )
    assert c["ok"] and not c.get("replayed") and len(s.world.gorgias.tickets[0].messages) == 2


def test_receipt_does_not_call_action_log_a_changed_business_record():
    r = state_receipt(
        "notes_app",
        "notes_app_create",
        {"title": "Note"},
        {"actions": []},
        {"actions": [{"title": "Note"}]},
        True,
    )
    assert r["outcome"] == "recorded" and r["changes"][0]["action_log"]
    assert "assertions" not in str(r)


def test_receipt_contains_nested_saved_fields_and_reports_truncation():
    before = {"rows": [{"id": "row-a", "cells": {"Status": "Pending", "Notes": "Keep unchanged"}}]}
    after = copy.deepcopy(before)
    after["rows"][0]["cells"]["Status"] = "Processing"
    r = state_receipt("sheets", "sheets_update", {}, before, after, True)
    assert r["changes"][0]["fields"]["cells"] == {"Status": "Processing", "Notes": "Keep unchanged"}
    many = state_receipt(
        "sheets",
        "sheets_append",
        {},
        {"rows": []},
        {"rows": [{"id": str(i), "value": i} for i in range(30)]},
        True,
    )
    assert many["truncated"] and many["change_count"] == 30 and len(many["changes"]) == 24


def test_failed_mutation_receipt_retains_partial_changes():
    r = state_receipt(
        "workspace", "workspace_write", {}, {"rows": []}, {"rows": [{"id": "saved-before-error"}]}, False
    )
    assert r["outcome"] == "error" and r["changes"]


def test_partial_failure_cannot_be_blindly_repeated_with_a_new_request(make_session, monkeypatch):
    native = session_module.apps.TOOLS["gorgias_create_ticket_message"]

    def broken(world, ticket_id: str, body_text: str, **kwargs):
        native(world, ticket_id=ticket_id, body_text=body_text, **kwargs)
        raise RuntimeError("response failed after saving")

    monkeypatch.setitem(session_module.apps.TOOLS, "gorgias_create_ticket_message", broken)
    s = make_session(PERSISTED)
    a = s.call(
        "gorgias_create_ticket_message", message_args(), with_receipt=True, request_id="request-alpha"
    )
    b = s.call(
        "gorgias_create_ticket_message", message_args(), with_receipt=True, request_id="request-beta"
    )
    assert not a["ok"] and a["receipt"]["changes"]
    assert not b["ok"] and b["replayed"] and b["receipt"]["outcome"] == "error"
    assert len(s.world.gorgias.tickets[0].messages) == 1


def test_unknown_tool_profile_is_rejected(make_session):
    with pytest.raises(ValueError, match="tool contract"):
        make_session("unversioned")

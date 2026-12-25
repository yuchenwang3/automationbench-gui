"""Opt-in tool semantics. The pinned AutomationBench implementation stays intact."""

from __future__ import annotations

import json

LEGACY = "automationbench-1.0.6"
PERSISTED = "persisted-v2"
WORKFLOW = "workflow-v3"
REST = "automationbench-rest-1.0.6"
PROFILES = (LEGACY, PERSISTED, WORKFLOW, REST)
SCORE_CONTRACT = "automationbench-1.0.6-native"
SYSTEM_LABELS = {
    "INBOX",
    "SENT",
    "DRAFT",
    "TRASH",
    "SPAM",
    "UNREAD",
    "STARRED",
    "IMPORTANT",
    "CATEGORY_PERSONAL",
    "CATEGORY_SOCIAL",
    "CATEGORY_PROMOTIONS",
    "CATEGORY_UPDATES",
    "CATEGORY_FORUMS",
}


def invoke(world, tool, args, call, profile):
    if profile == LEGACY:
        return call()
    if profile not in {PERSISTED, WORKFLOW}:
        raise ValueError("unknown tool contract")
    if tool == "gmail_add_label_to_email":
        value = next(
            (args[k] for k in ("new_label_ids", "label", "label_name", "label_id") if args.get(k)), ""
        )
        labels = {str(x) for label in world.gmail.labels for x in (label.id, label.name)} | SYSTEM_LABELS
        unknown = [x.strip() for x in value.split(",") if x.strip() and x.strip() not in labels]
        if unknown:
            raise ValueError("Label is not defined; create it before applying it: " + ", ".join(unknown))
    if tool == "gorgias_create_ticket_message" and args.get("channel") is not None:
        channel = args["channel"]
        if not isinstance(channel, str) or not channel.strip() or len(channel) > 100:
            raise ValueError("channel must be nonempty text")
        raw = call()
        result = json.loads(raw) if isinstance(raw, str) else raw
        if result.get("success"):
            ticket = world.gorgias.get_ticket_by_id(args["ticket_id"])
            saved = next((m for m in ticket.messages if str(m.id) == str(result["message_id"])), None)
            if saved is None:
                raise ValueError("created message could not be read back")
            saved.channel = channel
        return raw
    return call()

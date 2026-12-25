"""Visible persistence receipts, derived only from connected app state.

These are observations of saved fields, not policy decisions or grader feedback.
"""

from __future__ import annotations

import copy

ID_KEYS = ("id", "gid", "Id", "uuid", "key", "row_id")
CONTEXT_KEYS = ID_KEYS + ("name", "title", "subject", "email", "to", "from_", "parent_id")


def _identity(record, index):
    if isinstance(record, dict):
        for key in ID_KEYS:
            if record.get(key) is not None:
                return f"{key}={record[key]}"
    return f"item={index + 1}"


def state_receipt(service, tool, args, before, after, ok, request_id=None):
    changes = []
    total = 0

    def emit(path, operation, fields, context=None):
        nonlocal total
        total += 1
        if len(changes) < 24:
            changes.append(
                {
                    "path": " / ".join(path),
                    "operation": operation,
                    "fields": copy.deepcopy(fields),
                    "context": context or {},
                    "action_log": any(p in {"actions", "action_log"} for p in path),
                }
            )

    def walk(left, right, path, context=None):
        if left == right:
            return
        if (
            isinstance(left, list)
            and isinstance(right, list)
            and all(isinstance(x, dict) for x in left + right)
        ):
            old = {_identity(x, i): x for i, x in enumerate(left)}
            new = {_identity(x, i): x for i, x in enumerate(right)}
            # Duplicate or absent identities must not silently discard an observation.
            if len(old) != len(left) or len(new) != len(right):
                emit(path, "updated", {"value": right}, context)
                return
            for key, record in new.items():
                if key not in old:
                    emit(path + [key], "created", record, context)
                else:
                    walk(old[key], record, path + [key], context)
            for key in old.keys() - new.keys():
                emit(path + [key], "removed", old[key], context)
        elif isinstance(left, dict) and isinstance(right, dict):
            own_context = {k: right[k] for k in CONTEXT_KEYS if k in right}
            own_context = {**(context or {}), **own_context}
            fields = {}
            for key, value in right.items():
                previous = left.get(key)
                if previous == value:
                    continue
                if isinstance(value, list) and all(isinstance(x, dict) for x in value):
                    walk(
                        previous if isinstance(previous, list) else [], value, path + [key], own_context
                    )
                elif isinstance(value, dict) and not any(k in right for k in ID_KEYS):
                    walk(
                        previous if isinstance(previous, dict) else {}, value, path + [key], own_context
                    )
                else:
                    fields[key] = value
            for key in left.keys() - right.keys():
                fields[key] = None
            if fields:
                emit(path, "updated", fields, own_context)
        else:
            emit(path, "updated", {"value": right}, context)

    walk(before, after, [service])
    mismatches = []
    for change in changes:
        if change["action_log"] or change["operation"] == "removed":
            continue
        for key, value in change["fields"].items():
            requested = args.get(key)
            if (
                key in args
                and isinstance(value, (str, int, float, bool))
                and isinstance(requested, type(value))
                and value != requested
            ):
                mismatches.append({"field": key, "submitted": requested, "saved": value})
    outcome = (
        "error"
        if not ok
        else "changed"
        if any(not c["action_log"] for c in changes)
        else "recorded"
        if changes
        else "no_change"
    )
    return {
        "schema": "visible-state-v2",
        "service": service,
        "tool": tool,
        "request_id": request_id,
        "outcome": outcome,
        "submitted": copy.deepcopy(args),
        "changes": changes,
        "change_count": total,
        "truncated": total > len(changes),
        "mismatches": mismatches,
    }

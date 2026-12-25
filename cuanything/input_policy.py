"""Shared literal input policy. The trusted broker always revalidates agent requests."""

from __future__ import annotations

import math
import sys


def safe_key(keys: str) -> str:
    if not isinstance(keys, str) or not 0 < len(keys) <= 100:
        raise ValueError("invalid keyboard input")
    parts = keys.split("+")
    modifiers, key = parts[:-1], parts[-1]
    if len(set(modifiers)) != len(modifiers) or any(
        m not in {"Control", "Meta", "Shift"} for m in modifiers
    ):
        raise ValueError("unsupported keyboard modifiers")
    navigation = {
        "Enter",
        "Tab",
        "Escape",
        "Backspace",
        "Delete",
        "Home",
        "End",
        "ArrowLeft",
        "ArrowRight",
        "ArrowUp",
        "ArrowDown",
        "PageUp",
        "PageDown",
        "Space",
    }
    if key not in navigation and not (len(key) == 1 and key.isascii() and key.isalnum()):
        raise ValueError("unsupported key; use literal text input for punctuation")
    # Editing only: exclude developer tools, console, address bar, source, save/open,
    # browser menus and operating-system launch shortcuts, including Shift variants.
    if {"Control", "Meta"} & set(modifiers):
        if key.lower() not in {"a", "c", "v", "x", "z", "y"} and key not in {
            "Backspace",
            "Delete",
            "Home",
            "End",
            "ArrowLeft",
            "ArrowRight",
            "ArrowUp",
            "ArrowDown",
        }:
            raise ValueError("browser/system shortcuts are disabled")
    return keys


def native_key(keys: str, platform: str | None = None) -> str:
    """Map portable editing accelerators after validating the original shortcut."""
    safe_key(keys)
    parts = keys.split("+")
    if parts[-1].lower() in {"a", "c", "v", "x", "z", "y"}:
        primary = "Meta" if (platform or sys.platform) == "darwin" else "Control"
        modifiers = [primary if p in {"Control", "Meta"} else p for p in parts[:-1]]
        return "+".join(list(dict.fromkeys(modifiers)) + [parts[-1]])
    return keys


def validate_input(body: dict, width: int, height: int) -> dict:
    fields = {
        "click": {"x", "y", "button", "click_count", "modifiers"},
        "move": {"x", "y"},
        "drag": {"from_xy", "to_xy", "button", "modifiers"},
        "scroll": {"x", "y", "dx", "dy"},
        "type": {"text"},
        "key": {"keys"},
        "wait": {"seconds"},
    }
    if not isinstance(body, dict):
        raise ValueError("input must be an object")
    action = body.get("action")
    if not isinstance(action, str) or action not in fields or set(body) - fields[action] - {"action"}:
        raise ValueError("unsupported browser input")

    def number(value):
        return type(value) in (int, float) and math.isfinite(value)

    def point(x, y):
        if not number(x) or not number(y) or not (0 <= x < width and 0 <= y < height):
            raise ValueError("coordinates outside the screen")

    if action in {"click", "move", "scroll"}:
        point(body.get("x"), body.get("y"))
    if action == "drag":
        for key in ("from_xy", "to_xy"):
            if not isinstance(body.get(key), list) or len(body[key]) != 2:
                raise ValueError("drag requires two coordinate pairs")
            point(*body[key])
    if action in {"click", "drag"}:
        if body.get("button", "left") != "left":
            raise ValueError("CUAnything supports left mouse input only")
        modifiers = body.get("modifiers", [])
        if not isinstance(modifiers, list) or any(
            not isinstance(x, str) or x not in {"Control", "Meta", "Shift"} for x in modifiers
        ):
            raise ValueError("unsupported mouse modifiers")
        # Ctrl/Meta-click can open links in another tab; CUAnything forms need Shift only.
        if set(modifiers) - {"Shift"}:
            raise ValueError("browser mouse shortcuts are disabled")
    if action == "click" and (
        type(body.get("click_count", 1)) is not int or body.get("click_count", 1) not in (1, 2, 3)
    ):
        raise ValueError("unsupported click count")
    if action == "scroll":
        if any(not number(body.get(k)) or abs(body[k]) > 2000 for k in ("dx", "dy")):
            raise ValueError("invalid scroll amount")
    if action == "type" and (not isinstance(body.get("text"), str) or len(body["text"]) > 20_000):
        raise ValueError("invalid text input")
    if action == "key":
        safe_key(body.get("keys"))
    if action == "wait" and (not number(body.get("seconds")) or not 0 <= body["seconds"] <= 30):
        raise ValueError("invalid wait duration")
    return body

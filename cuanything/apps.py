"""App plugins. Every AutomationBench service is an app described by plugins/<app>.json.

The spec is generated from AutomationBench's own data model (collections) and tool
signatures (forms). Edit the JSON to rename things, pick columns, hide tools, attach a
record-page action, or point "view" at a custom JS screen in web/js/apps/<view>.js.

    python -m cuanything.apps list
    python -m cuanything.apps add <app> | add --all
    python -m cuanything.apps enable|disable|remove|show <app>
"""

from __future__ import annotations

import argparse
import inspect
import json
import re
import typing
from typing import Any

import automationbench.tools as _abt
from automationbench.schema.world import WorldState
from automationbench.tools import ALL_TOOLS, TOOL_METADATA

from cuanything import PLUGINS_DIR

SERVICES = sorted(f for f in WorldState.model_fields if f != "meta")
_BY_LEN = sorted(SERVICES, key=len, reverse=True)


def _collect_tools() -> dict:
    out = {t.__name__: t for t in ALL_TOOLS}
    for n in getattr(_abt, "__all__", []):
        f = getattr(_abt, n, None)
        if inspect.isfunction(f) and "world" in inspect.signature(f).parameters and service_of(n):
            out.setdefault(n, f)
    return out


# Real product each service imitates, an icon glyph, and a hand-built view if one exists.
PRODUCTS: dict[str, tuple[str, str, str | None]] = {
    "gmail": ("Mail", "✉", "mail"),
    "slack": ("Chat", "#", "chat"),
    "google_sheets": ("Sheets", "▦", "sheets"),
    "google_drive": ("Drive", "▲", "drive"),
    "google_calendar": ("Calendar", "◷", "calendar"),
    "salesforce": ("CRM", "☁", "crm"),
    "zoom": ("Zoom", "◉", None),
    "asana": ("Asana", "◎", None),
    "hubspot": ("HubSpot", "⚙", None),
    "jira": ("Jira", "◆", None),
    "zendesk": ("Zendesk", "Z", None),
    "linkedin": ("LinkedIn", "in", None),
    "airtable": ("Airtable", "▤", None),
    "docusign": ("DocuSign", "✍", None),
    "quickbooks": ("QuickBooks", "Q", None),
    "freshdesk": ("Freshdesk", "F", None),
    "zoho_desk": ("Zoho Desk", "Zd", None),
    "trello": ("Trello", "▥", None),
    "intercom": ("Intercom", "☏", None),
    "buffer": ("Buffer", "≡", None),
    "calendly": ("Calendly", "▣", None),
    "chatgpt": ("ChatGPT", "✦", None),
    "monday": ("Monday", "M", None),
    "notion": ("Notion", "N", None),
    "twilio": ("Twilio", "✆", None),
    "helpscout": ("Help Scout", "H", None),
    "mailchimp": ("Mailchimp", "✉", None),
    "hiver": ("Hiver", "Hv", None),
    "reamaze": ("Re:amaze", "R", None),
    "gorgias": ("Gorgias", "G", None),
    "xero": ("Xero", "X", None),
    "confluence": ("Confluence", "C", None),
    "bamboohr": ("BambooHR", "B", None),
    "google_ads": ("Google Ads", "Ad", None),
    "wave": ("Wave", "W", None),
    "helpcrunch": ("HelpCrunch", "Hc", None),
    "pipefy": ("Pipefy", "P", None),
    "basecamp3": ("Basecamp", "Bc", None),
    "recruitee": ("Recruitee", "Rc", None),
    "canva": ("Canva", "Cv", None),
    "facebook_pages": ("Facebook Pages", "f", None),
    "twitter": ("Twitter / X", "X", None),
    "instagram": ("Instagram", "Ig", None),
    "facebook_conversions": ("FB Conversions", "fc", None),
    "facebook_lead_ads": ("FB Lead Ads", "fl", None),
    "linkedin_ads": ("LinkedIn Ads", "La", None),
    "linkedin_conversions": ("LinkedIn Conv.", "Lc", None),
    "linkedin_leadgen_forms": ("LinkedIn Forms", "Lf", None),
}
WRITE_TYPES = {"write", "search_or_write"}


def service_of(name: str) -> str | None:
    for s in _BY_LEN:
        if name == s or name.startswith(s + "_"):
            return s
    return None


TOOLS = _collect_tools()


def _doc_args(fn) -> dict[str, str]:
    doc = inspect.getdoc(fn) or ""
    m = re.search(r"\n\s*Args:\s*\n(.*?)(\n\s*(Returns?|Raises|Example)s?:|\Z)", doc, re.S)
    out: dict[str, str] = {}
    if m:
        cur = None
        for line in m.group(1).splitlines():
            mm = re.match(r"\s*([A-Za-z_][\w]*)\s*(\([^)]*\))?:\s*(.*)", line)
            if mm:
                cur = mm.group(1)
                out[cur] = mm.group(3).strip()
            elif cur and line.strip():
                out[cur] += " " + line.strip()
    return out


def _field_type(ann, *, legacy_numeric_unions=False) -> tuple[str, list | None]:
    origin = typing.get_origin(ann)
    args = [a for a in typing.get_args(ann) if a is not type(None)]
    if origin is typing.Union or str(origin) == "<class 'types.UnionType'>":
        if not legacy_numeric_unions and str in args and any(a in (int, float) for a in args):
            return "string", None
        return (
            _field_type(args[0], legacy_numeric_unions=legacy_numeric_unions)
            if args
            else ("string", None)
        )
    if origin is typing.Literal:
        vals = list(typing.get_args(ann))
        return ("number" if all(isinstance(v, (int, float)) for v in vals) else "string", vals)
    if ann is bool:
        return "boolean", None
    if ann in (int, float):
        return "number", None
    if origin in (list, typing.List):
        return "list", None
    if origin in (dict, typing.Dict) or ann is dict:
        return "json", None
    return "string", None


def tool_form(name: str, *, legacy_numeric_unions=False) -> dict[str, Any]:
    fn = TOOLS[name]
    meta = TOOL_METADATA.get(fn, {})
    docs = _doc_args(fn)
    hints = typing.get_type_hints(fn)
    fields = []
    for p in inspect.signature(fn).parameters.values():
        if p.name == "world":
            continue
        annotation = hints.get(p.name, str)
        ftype, choices = _field_type(annotation, legacy_numeric_unions=legacy_numeric_unions)
        f = {
            "name": p.name,
            "label": p.name.rstrip("_").replace("_", " ").capitalize(),
            "type": ftype,
            "required": p.default is inspect.Parameter.empty,
            "help": docs.get(p.name, docs.get(p.name.rstrip("_"), "")),
        }
        args = typing.get_args(annotation)
        if not legacy_numeric_unions and str in args and any(a in (int, float) for a in args):
            f["accepts_literal_text"] = True
            if p.name == "id" or p.name.endswith("_id"):
                f["help"] = (
                    f["help"] + " Copy the full identifier, including prefixes and leading zeros."
                ).strip()
        if p.default is not inspect.Parameter.empty and p.default is not None:
            f["default"] = p.default
        if choices:
            f["choices"] = choices
        fields.append(f)
    first = (inspect.getdoc(fn) or "").strip().split("\n")[0]
    return {
        "tool": name,
        "kind": "write" if meta.get("type", "write") in WRITE_TYPES else "read",
        "title": _title(name),
        "summary": first,
        "fields": fields,
    }


def _title(tool: str) -> str:
    svc = service_of(tool) or ""
    return tool[len(svc) + 1 :].replace("_", " ").capitalize() if svc else tool


def build_spec(app: str) -> dict[str, Any]:
    label, icon, view = PRODUCTS.get(app, (app.replace("_", " ").title(), app[:2], None))
    model = WorldState.model_fields[app].annotation
    collections = [
        {"key": k, "label": k.replace("_", " ").capitalize(), "columns": []} for k in model.model_fields
    ]
    tools = sorted(t for t in TOOLS if service_of(t) == app)
    return {
        "app": app,
        "label": label,
        "icon": icon,
        "view": view or "generic",
        "enabled": True,
        "collections": collections,
        "hidden_tools": [],
        "record_actions": {},
        "actions": [tool_form(t) for t in tools],
    }


def load(app: str, *, literal_unions=False) -> dict[str, Any]:
    p = PLUGINS_DIR / f"{app}.json"
    spec = json.loads(p.read_text()) if p.exists() else build_spec(app)
    if literal_unions:
        for action in spec.get("actions", []):
            if action["tool"] not in TOOLS:
                continue
            generated = {f["name"]: f for f in tool_form(action["tool"])["fields"]}
            for field in action.get("fields", []):
                fresh = generated.get(field["name"], {})
                if fresh.get("accepts_literal_text"):
                    field.update(type="string", accepts_literal_text=True)
                    field["help"] = fresh["help"]
    return spec


def save(spec: dict) -> None:
    PLUGINS_DIR.mkdir(exist_ok=True)
    (PLUGINS_DIR / f"{spec['app']}.json").write_text(json.dumps(spec, indent=1, default=str))


def installed() -> list[str]:
    return sorted(p.stem for p in PLUGINS_DIR.glob("*.json"))


def enabled() -> set[str]:
    return {a for a in installed() if load(a).get("enabled", True)}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("cmd", choices=["list", "add", "enable", "disable", "remove", "show"])
    ap.add_argument("app", nargs="?")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        inst = set(installed())
        for s in SERVICES:
            st = ("enabled" if load(s).get("enabled", True) else "disabled") if s in inst else "-"
            n = len([t for t in TOOLS if service_of(t) == s])
            print(f"{s:24} {PRODUCTS.get(s, (s,))[0]:16} {st:9} {n:3} tools")
        return
    targets = SERVICES if (a.cmd == "add" and a.all) else [a.app]
    if not targets or targets == [None]:
        ap.error("app name required")
    for app in targets:
        if app not in SERVICES:
            ap.error(f"unknown app {app}; known: {', '.join(SERVICES)}")
        if a.cmd == "add":
            save(build_spec(app))
        elif a.cmd in ("enable", "disable"):
            s = load(app)
            s["enabled"] = a.cmd == "enable"
            save(s)
        elif a.cmd == "remove":
            (PLUGINS_DIR / f"{app}.json").unlink(missing_ok=True)
        elif a.cmd == "show":
            print(json.dumps(load(app), indent=1, default=str)[:4000])
    if a.cmd != "show":
        print(f"{a.cmd}: {', '.join(targets) if len(targets) < 6 else f'{len(targets)} apps'}")


if __name__ == "__main__":
    main()

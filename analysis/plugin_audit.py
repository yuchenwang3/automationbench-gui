"""Compare stored typed-tool specifications to freshly generated forms and count view coverage."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from cuanything import PLUGINS_DIR, ROOT, apps


def gen_spec(app, legacy):
    label, icon, view = apps.PRODUCTS.get(app, (app.replace("_", " ").title(), app[:2], None))
    model = apps.WorldState.model_fields[app].annotation
    collections = [
        {"key": k, "label": k.replace("_", " ").capitalize(), "columns": []} for k in model.model_fields
    ]
    tools = sorted(t for t in apps.TOOLS if apps.service_of(t) == app)
    return {
        "app": app,
        "label": label,
        "icon": icon,
        "view": view or "generic",
        "enabled": True,
        "collections": collections,
        "hidden_tools": [],
        "record_actions": {},
        "actions": [apps.tool_form(t, legacy_numeric_unions=legacy) for t in tools],
    }


def norm(x):
    return json.loads(json.dumps(x, default=str))


def diff_spec(stored, fresh):
    out = {
        "top_level_diffs": [],
        "actions_stored": len(stored.get("actions", [])),
        "actions_generated": len(fresh["actions"]),
        "tools_only_in_stored": [],
        "tools_only_in_generated": [],
        "actions_identical": 0,
        "actions_differing": 0,
        "field_diffs": [],
    }
    for k in sorted(set(stored) | set(fresh)):
        if k == "actions":
            continue
        if norm(stored.get(k)) != norm(fresh.get(k)):
            out["top_level_diffs"].append(k)
    s_actions = {a["tool"]: a for a in stored.get("actions", [])}
    g_actions = {a["tool"]: norm(a) for a in fresh["actions"]}
    out["tools_only_in_stored"] = sorted(set(s_actions) - set(g_actions))
    out["tools_only_in_generated"] = sorted(set(g_actions) - set(s_actions))
    for tool in sorted(set(s_actions) & set(g_actions)):
        s, g = norm(s_actions[tool]), g_actions[tool]
        if s == g:
            out["actions_identical"] += 1
            continue
        out["actions_differing"] += 1
        for k in sorted(set(s) | set(g)):
            if k == "fields" or s.get(k) == g.get(k):
                continue
            out["field_diffs"].append(
                {"tool": tool, "key": k, "stored": s.get(k), "generated": g.get(k)}
            )
        sf = {f["name"]: f for f in s.get("fields", [])}
        gf = {f["name"]: f for f in g.get("fields", [])}
        if [f["name"] for f in s.get("fields", [])] != [f["name"] for f in g.get("fields", [])]:
            out["field_diffs"].append(
                {
                    "tool": tool,
                    "key": "field_order_or_set",
                    "stored": [f["name"] for f in s.get("fields", [])],
                    "generated": [f["name"] for f in g.get("fields", [])],
                }
            )
        for name in sorted(set(sf) & set(gf)):
            for kk in sorted(set(sf[name]) | set(gf[name])):
                if sf[name].get(kk) != gf[name].get(kk):
                    out["field_diffs"].append(
                        {
                            "tool": tool,
                            "field": name,
                            "key": kk,
                            "stored": sf[name].get(kk),
                            "generated": gf[name].get(kk),
                        }
                    )
    return out


def collect():
    services = list(apps.SERVICES)
    plugin_files = sorted(PLUGINS_DIR.glob("*.json"))
    if not plugin_files:
        raise FileNotFoundError("Generate application specifications with bash scripts/setup.sh")
    rows = []
    for p in plugin_files:
        app = p.stem
        stored = json.loads(p.read_text())
        row = {
            "app": app,
            "bytes": p.stat().st_size,
            "view": stored.get("view"),
            "n_actions": len(stored.get("actions", [])),
            "n_collections": len(stored.get("collections", [])),
            "hidden_tools": len(stored.get("hidden_tools", [])),
            "record_actions": len(stored.get("record_actions", {})),
            "collections_with_custom_columns": sum(
                1 for c in stored.get("collections", []) if c.get("columns")
            ),
            "n_fields": sum(len(a.get("fields", [])) for a in stored.get("actions", [])),
        }
        if app in services:
            best = None
            for legacy in (False, True):
                d = diff_spec(stored, gen_spec(app, legacy))
                score = (
                    len(d["top_level_diffs"]),
                    d["actions_differing"],
                    len(d["tools_only_in_stored"]) + len(d["tools_only_in_generated"]),
                )
                if best is None or score < best[0]:
                    best = (score, legacy, d)
            row["generator_variant_best_match"] = (
                "legacy_numeric_unions=True" if best[1] else "legacy_numeric_unions=False"
            )
            row.update({k: v for k, v in best[2].items() if k != "field_diffs"})
            row["n_field_diffs"] = len(best[2]["field_diffs"])
            row["field_diff_kinds"] = dict(Counter(x["key"] for x in best[2]["field_diffs"]))
            row["field_diff_examples"] = best[2]["field_diffs"][:6]
            row["generated_identical"] = (
                not best[2]["top_level_diffs"]
                and not best[2]["actions_differing"]
                and not best[2]["tools_only_in_stored"]
                and not best[2]["tools_only_in_generated"]
            )
        else:
            row["generated_identical"] = None
            row["note"] = "not an AutomationBench service (hand-written 1-line spec)"
        rows.append(row)

    # ---------- specialized views: hard-wired tools vs app tools ----------
    VIEW_FILES = {
        "mail": "gmail",
        "chat": "slack",
        "sheets": "google_sheets",
        "drive": "google_drive",
        "calendar": "google_calendar",
        "crm": "salesforce",
    }
    views = []
    for view, app in VIEW_FILES.items():
        src = (ROOT / "web/js/apps" / (view + ".js")).read_text()
        app_tools = sorted(t for t in apps.TOOLS if apps.service_of(t) == app)
        refs = sorted(set(re.findall(r"""["'`](%s_[A-Za-z0-9_]+)["'`]""" % re.escape(app), src)))
        # template-built names such as `salesforce_${obj}_create`
        templ = sorted(set(re.findall(r"`(%s_[^`]*\$\{[^`]*)`" % re.escape(app), src)))
        wired = [t for t in refs if t in app_tools]
        views.append(
            {
                "view": view,
                "app": app,
                "lines": src.count("\n"),
                "nonblank_lines": sum(1 for line in src.splitlines() if line.strip()),
                "bytes": len(src.encode()),
                "app_tools": len(app_tools),
                "tools_hard_wired_literal": len(wired),
                "hard_wired_tools": wired,
                "other_literal_refs_not_tools": [t for t in refs if t not in app_tools],
                "template_tool_refs": templ,
                "uses_generic_fallback": {
                    k: (k in src)
                    for k in (
                        "OS.generic.toolGrid",
                        "OS.generic.showResult",
                        "OS.generic.columnsFor",
                        "OS.formFor",
                        "openTool",
                    )
                },
            }
        )

    summary = {
        "automationbench_services_WorldState_fields": len(services),
        "automationbench_typed_tools_total": len(apps.TOOLS),
        "typed_tools_per_service": {
            s: len([t for t in apps.TOOLS if apps.service_of(t) == s]) for s in services
        },
        "plugin_files": len(plugin_files),
        "plugin_files_for_AB_services": sum(1 for r in rows if r["app"] in services),
        "plugin_bytes_total": sum(r["bytes"] for r in rows),
        "plugin_actions_total": sum(r["n_actions"] for r in rows),
        "plugin_fields_total": sum(r["n_fields"] for r in rows),
        "plugins_identical_to_generator_output": sum(1 for r in rows if r["generated_identical"]),
        "plugins_differing_from_generator_output": [
            r["app"] for r in rows if r["generated_identical"] is False
        ],
        "customization_hooks_used": {
            "hidden_tools": sum(r["hidden_tools"] for r in rows),
            "record_actions": sum(r["record_actions"] for r in rows),
            "collections_with_custom_columns": sum(r["collections_with_custom_columns"] for r in rows),
        },
        "views": dict(Counter(r["view"] for r in rows)),
        "PRODUCTS_table_entries": len(apps.PRODUCTS),
        "PRODUCTS_with_custom_view": sorted(k for k, v in apps.PRODUCTS.items() if v[2]),
        "specialized_views": views,
    }

    summary["missing_services"] = sorted(set(services) - {p.stem for p in plugin_files})
    return summary, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional new JSON file for per-service details")
    args = parser.parse_args()
    summary, rows = collect()
    print(
        json.dumps(
            {
                k: v
                for k, v in summary.items()
                if k not in {"typed_tools_per_service", "specialized_views"}
            },
            indent=2,
        )
    )
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump({"summary": summary, "services": rows}, stream, indent=2, default=str)
    if summary["missing_services"] or summary["plugins_differing_from_generator_output"]:
        raise SystemExit("Regenerated specifications do not match the installed set.")


if __name__ == "__main__":
    main()

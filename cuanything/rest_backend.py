"""GUI operations backed exclusively by the pinned AutomationBench REST toolset.

Schemas supply labels/forms only. Execution uses upstream api_fetch, including its
routing, service gate, argument handling, errors and state mutations. No Zapier
fallback, state-diff receipt or direct WorldState read is exposed to the GUI.
"""

from __future__ import annotations

import inspect
import json
import re
from functools import lru_cache
from urllib.parse import quote

from automationbench.tools.api import api_fetch, api_search, base64_encode
from automationbench.tools.api.fetch import _url_to_internal_path
from automationbench.tools.api.search import _compute_url, _load_schemas

from cuanything import apps

PROFILE = "automationbench-rest-1.0.6"


def label(name):
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", name.replace("_", " ")).capitalize()


@lru_cache(maxsize=1)
def catalog():
    from cuanything.rest_hr_fixes import annotate_endpoint

    result = {}
    schemas = _load_schemas()
    for api, schema in sorted(schemas.items()):
        service = "chatgpt" if api == "openai" else api
        for endpoint in schema.get("endpoints", []):
            endpoint = annotate_endpoint(endpoint)
            key = f"rest.{service}.{endpoint['id']}"
            assert key not in result, key
            url = _compute_url(api, schema.get("baseUrl", ""), endpoint["path"])
            # Upstream search omits the internal-prefix entries for these two
            # services. Use URLs already accepted by the unchanged api_fetch.
            if api in {"bamboohr", "recruitee"}:
                url = "https://api." + api + ".com/" + endpoint["path"].removeprefix(api + "/")
            if api == "basecamp3":
                url = "https://3.basecampapi.com/" + endpoint["path"].removeprefix("basecamp3/")
            if endpoint["id"] == "hubspot.crm.deals.contacts.add":
                url = url.replace("/associations/contact/", "/associations/contacts/")
            result[key] = {"service": service, "api": api, "endpoint": endpoint, "url": url}
    from cuanything.rest_extras import operations

    for api, endpoint in operations():
        key = f"rest.{api}.{endpoint['id']}"
        assert key not in result, key
        result[key] = {
            "service": api,
            "api": api,
            "endpoint": endpoint,
            "url": _compute_url(api, schemas[api].get("baseUrl", ""), endpoint["path"]),
        }
    return result


def service_of(tool):
    return catalog().get(tool, {}).get("service")


@lru_cache(maxsize=1024)
def route_support(tool):
    """Distinguish absent native routes from routes whose business inputs matter.

    This uses only the pinned router registry, never task state or assertions.
    A matching route does not certify every possible body or operation succeeds.
    Wave's body-dependent custom router remains unknown rather than guessed.
    """
    entry = catalog()[tool]
    url = re.sub(r"\{[^{}]+\}", "route-check-id", entry["url"])
    path, router = _url_to_internal_path(url)
    routes = inspect.getclosurevars(router).nonlocals.get("routes")
    if routes is None:
        return None
    return any(
        method == entry["endpoint"]["method"] and re.match(pattern, path)
        for method, pattern, _ in routes
    )


def form(key, entry):
    ep = entry["endpoint"]
    fields = []
    for name, param in ep.get("parameters", {}).items():
        fields.append(
            {
                "name": name,
                "label": label(name),
                "type": "string" if param.get("location") == "path" else param.get("type", "string"),
                "location": param.get("location", "query"),
                "required": bool(param.get("required")),
                "help": param.get("description", ""),
                **({"default": param["default"]} if "default" in param else {}),
                **({"choices": param["enum"]} if "enum" in param else {}),
            }
        )
    # Some pinned schemas describe path placeholders only in the URL. Expose each
    # of those as a literal ID field; never invent a task record or rewrite an ID.
    declared = {f["name"] for f in fields}
    for name in re.findall(r"\{([^{}]+)\}", ep["path"]):
        if name not in declared:
            fields.append(
                {
                    "name": name,
                    "label": label(name),
                    "type": "string",
                    "location": "path",
                    "required": True,
                    "help": "Copy the complete identifier.",
                }
            )
    supported = route_support(key)
    return {
        "tool": key,
        "kind": "read" if ep["method"] in {"GET", "HEAD"} else "write",
        "available": supported is not False,
        "availability_note": "" if supported is not False else "Unavailable in this workspace.",
        "title": ep.get("title") or " · ".join(label(x) for x in ep["id"].split(".")[1:]),
        "summary": ep.get("description", ""),
        "fields": fields,
        "rest_form": True,
        "body_help": ep.get("request", ""),
        "response_help": ep.get("response", ""),
        "supports_body": ep["method"] not in {"GET", "HEAD"} or "request" in ep,
    }


def spec(service):
    title, icon, _ = apps.PRODUCTS.get(service, (label(service), service[:2], None))
    actions = [form(k, e) for k, e in catalog().items() if e["service"] == service]
    actions.extend(
        [
            {
                "tool": "rest.utility.search",
                "kind": "read",
                "title": "Find available operations",
                "summary": "Search the original operation descriptions and parameter documentation.",
                "rest_form": True,
                "fields": [
                    {
                        "name": "query",
                        "label": "Search words",
                        "type": "string",
                        "location": "utility",
                        "required": True,
                    },
                    {
                        "name": "top_k",
                        "label": "Number of results",
                        "type": "integer",
                        "location": "utility",
                        "default": 5,
                    },
                ],
            },
            {
                "tool": "rest.utility.encode",
                "kind": "read",
                "title": "Encode message text",
                "summary": "Encode text into the message format required by mail attachments and message bodies.",
                "rest_form": True,
                "fields": [
                    {
                        "name": "text",
                        "label": "Text",
                        "type": "string",
                        "location": "utility",
                        "required": True,
                    }
                ],
            },
        ]
    )
    return {
        "app": service,
        "label": title,
        "icon": icon,
        "view": "rest",
        "enabled": True,
        "collections": [],
        "actions": actions,
        "backend": PROFILE,
    }


def compile_call(tool, args):
    """Accept already typed GUI values, preserving omission, null, false and ''."""
    entry = catalog().get(tool)
    if entry is None:
        raise ValueError("Unknown REST operation")
    if not isinstance(args, dict) or set(args) - {"path", "query", "body_text"}:
        raise ValueError("Invalid operation input")
    paths, query = args.get("path", {}), args.get("query", {})
    if not isinstance(paths, dict) or not isinstance(query, dict):
        raise ValueError("Operation fields must be objects")
    ep = entry["endpoint"]
    url = entry["url"]
    allowed = set(re.findall(r"\{([^{}]+)\}", ep["path"]))
    if set(paths) - allowed:
        raise ValueError("Unknown record identifier field")
    for name in allowed:
        if name not in paths:
            raise ValueError("Missing identifier: " + name)
        value = paths[name]
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError("Identifier must be text or number: " + name)
        url = url.replace("{" + name + "}", quote(str(value), safe=""))
    call = {"method": ep["method"], "url": url}
    if "query" in args:
        call["params"] = json.dumps(query, ensure_ascii=False, separators=(",", ":"))
    if "body_text" in args:
        if not isinstance(args["body_text"], str):
            raise ValueError("Details must be text")
        call["body"] = args["body_text"]
    return call


def invoke(world, tool, args):
    if tool == "rest.utility.search":
        return api_search(**args)
    if tool == "rest.utility.encode":
        return base64_encode(**args)
    return api_fetch(world=world, **compile_call(tool, args))

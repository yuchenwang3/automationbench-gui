"""Document supported HR request fields; do not change requests or native state.

Pinned REST handlers preserve arbitrary supplied employee/candidate fields. The
search schema omits two fields that the original task semantics use. These UI
annotations make those accepted inputs discoverable without synthesizing values,
adding handlers, altering graders, or invoking the Zapier adapter.
"""

from copy import deepcopy

ANNOTATIONS = {
    "bamboohr.employees.create": {
        "description": "Add an employee, including their full display name and separate first and last names.",
        "request": "Additional supported field: name (full display name). Supply name explicitly along with firstName and lastName when recording the full display name; these fields are stored independently.",
        "native_source": "tools/api/impl/bamboohr.py:bamboohr_employees_create",
    },
    "recruitee.candidates.update": {
        "description": "Update a candidate's profile information, including candidate tags.",
        "request": "Additional supported candidate field: tags (text or a list of text values). Include tags in the candidate object together with any other profile changes.",
        "native_source": "tools/api/impl/recruitee.py:recruitee_candidates_update",
    },
}


def annotate_endpoint(endpoint):
    """Return display metadata only; the original schema object stays unchanged."""
    annotation = ANNOTATIONS.get(endpoint.get("id"))
    if annotation is None:
        return endpoint
    result = deepcopy(endpoint)
    result["description"] = annotation["description"]
    result["request"] = endpoint.get("request", "") + " " + annotation["request"]
    result["ui_metadata_annotation"] = {
        "contract": "native-handler-supported-field-doc-v1",
        "source": annotation["native_source"],
        "request_values_synthesized": False,
    }
    return result

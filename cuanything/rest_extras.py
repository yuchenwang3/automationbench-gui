"""Operations present in pinned REST routers but omitted from their search schemas.

Only declarations live here. All calls execute the original api_fetch handler.
Paths/field names are read from routes/*.py and the called impl signatures; this
file adds no business behavior and does not dispatch to Zapier tools.
"""

import re


def operations():
    rows = [
        (
            "buffer",
            "updates_sent",
            "GET",
            "buffer/1/profiles/{profile_id}/updates/sent.json",
            "List sent updates",
            {"count": "integer", "page": "integer"},
            "",
        ),
        (
            "calendly",
            "users_list",
            "GET",
            "calendly/users",
            "Find users",
            {"q": "string", "email": "string"},
            "",
        ),
        (
            "docusign",
            "workspace_users_add",
            "POST",
            "docusign/v2.1/accounts/{account_id}/workspaces/{workspace_id}/users",
            "Add workspace user",
            {},
            "{email?: string, user_email?: string, userName?: string, user_name?: string, role?: string}",
        ),
        (
            "facebook_pages",
            "accounts_list",
            "GET",
            "facebook/v25/me/accounts",
            "List page accounts",
            {},
            "",
        ),
        (
            "freshdesk",
            "companies_get",
            "GET",
            "freshdesk/api/v2/companies/{company_id}",
            "Get company",
            {},
            "",
        ),
        ("freshdesk", "companies_list", "GET", "freshdesk/api/v2/companies", "List companies", {}, ""),
        (
            "google_ads",
            "offline_jobs_combined",
            "POST",
            "googleads/v19/customers/{customerId}/offlineUserDataJobs",
            "Create offline user data job",
            {},
            "{userListId?: string, operations?: array}",
        ),
        (
            "google_sheets",
            "values_rows_update",
            "PUT",
            "sheets/v4/spreadsheets/{spreadsheetId}/values/{worksheetId}/rows/{rowId}",
            "Update row and formatting",
            {},
            "{cells?: object, drive?: string, backgroundColor?: string, textColor?: string, textFormatBold?: boolean, textFormatItalic?: boolean, textFormatStrikethrough?: boolean}",
        ),
        (
            "google_sheets",
            "values_lookup",
            "GET",
            "sheets/v4/spreadsheets/{spreadsheetId}/values/{worksheetId}:lookup",
            "Find worksheet rows",
            {
                "lookupKey": "string",
                "lookupValue": "string",
                "lookupKeySupport": "string",
                "lookupValueSupport": "string",
                "bottomUp": "boolean",
                "rowCount": "integer",
            },
            "",
        ),
        (
            "intercom",
            "conversations_create",
            "POST",
            "intercom/conversations",
            "Create conversation",
            {},
            "{contact_id?: string, body?: string, title?: string}",
        ),
        ("linkedin", "jobs_list", "GET", "linkedin/v2/jobs", "List jobs", {}, ""),
        (
            "mailchimp",
            "tags_create",
            "POST",
            "mailchimp/3.0/lists/{list_id}/tag-search",
            "Create audience tag",
            {},
            "{name?: string}",
        ),
        (
            "salesforce",
            "case_comment_create",
            "POST",
            "salesforce/services/data/v61.0/sobjects/Case/{parent_id}/CaseComment",
            "Add case comment",
            {},
            "{CommentBody?: string}",
        ),
        (
            "salesforce",
            "contact_add_to_campaign",
            "POST",
            "salesforce/v61.0/sobjects/CampaignMember/contact",
            "Add contact to campaign",
            {},
            "{CampaignId?: string, ContactId?: string, Status?: string}",
        ),
        (
            "salesforce",
            "lead_convert",
            "POST",
            "salesforce/v61.0/sobjects/Lead/{lead}/convert",
            "Convert lead",
            {},
            "{account?: string, converted_status?: string, opportunity?: string, create_opportunity?: boolean}",
        ),
        (
            "salesforce",
            "lead_add_to_campaign",
            "POST",
            "salesforce/v61.0/sobjects/CampaignMember/lead",
            "Add lead to campaign",
            {},
            "{CampaignId?: string, LeadId?: string, Status?: string}",
        ),
        (
            "salesforce",
            "generic_find_typed",
            "GET",
            "salesforce/v61.0/sobjects/{object}/{record_type}/find",
            "Find typed records",
            {"searchField": "string", "searchValue": "string", "searchResults": "string"},
            "",
        ),
        (
            "slack",
            "channels_messages_alias",
            "GET",
            "slack/channels/{channel}/messages",
            "Read channel messages",
            {
                "limit": "integer",
                "cursor": "string",
                "latest": "string",
                "oldest": "string",
                "inclusive": "boolean",
            },
            "",
        ),
        (
            "slack",
            "channels_dot_messages_alias",
            "GET",
            "slack/channels.{channel}/messages",
            "Read channel messages by alias",
            {
                "limit": "integer",
                "cursor": "string",
                "latest": "string",
                "oldest": "string",
                "inclusive": "boolean",
            },
            "",
        ),
        (
            "zoho_desk",
            "accounts_find_by_id",
            "GET",
            "zoho/v1/accounts/{accountId}",
            "Get account",
            {},
            "",
        ),
    ]
    for obj in ("Contact", "Lead", "Account", "Opportunity", "Campaign", "Case", "Task", "Event"):
        rows.append(
            (
                "salesforce",
                obj.lower() + "_find",
                "GET",
                "salesforce/v61.0/sobjects/" + obj + "/find",
                "Find " + obj.lower() + " records",
                {"searchField": "string", "searchValue": "string", "searchResults": "string"},
                "",
            )
        )
    for service, handler, method, path, title, query, body in rows:
        params = {
            name: {"type": "string", "location": "path", "required": True}
            for name in re.findall(r"\{([^{}]+)\}", path)
        }
        params.update(
            {name: {"type": typ, "location": "query", "required": False} for name, typ in query.items()}
        )
        endpoint = {
            "id": service + ".native." + handler,
            "path": path,
            "method": method,
            "description": title + ".",
            "title": title,
            "parameters": params,
            "source": "pinned-native-router",
            "handler": handler,
        }
        if body:
            endpoint["request"] = body
        yield service, endpoint

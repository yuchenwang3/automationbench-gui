/* CRM (salesforce): object tabs, list views with search, record pages with all fields and
   related lists, inline edit with in-page picklists and related-record pickers, new record,
   delete, log a note / task, convert lead, add to campaign, case comments, SOQL-style query. */
(function () {
  const { el, fmt } = OS;

  // collection -> Salesforce object name, display label, create/update tools
  const OBJ = {
    accounts: { api: "Account", label: "Accounts", one: "Account", create: "salesforce_account_create", update: "salesforce_account_update", idArg: "account_id" },
    contacts: { api: "Contact", label: "Contacts", one: "Contact", create: "salesforce_contact_create", update: "salesforce_contact_update", idArg: "id" },
    leads: { api: "Lead", label: "Leads", one: "Lead", create: "salesforce_lead_create", update: "salesforce_lead_update", idArg: "id" },
    opportunities: { api: "Opportunity", label: "Opportunities", one: "Opportunity", create: "salesforce_opportunity_create", update: "salesforce_opportunity_update", idArg: "id" },
    cases: { api: "Case", label: "Cases", one: "Case", create: "salesforce_case_create" },
    campaigns: { api: "Campaign", label: "Campaigns", one: "Campaign", create: "salesforce_campaign_create" },
    tasks: { api: "Task", label: "Tasks", one: "Task", create: "salesforce_task_create" },
    events: { api: "Event", label: "Events", one: "Event", create: "salesforce_event_create" },
    notes: { api: "Note", label: "Notes", one: "Note", create: "salesforce_note_create" },
    case_comments: { api: "CaseComment", label: "Case comments", one: "Case comment", create: "salesforce_case_comment_create" },
    campaign_members: { api: "CampaignMember", label: "Campaign members", one: "Campaign member" },
    attachments: { api: "Attachment", label: "Attachments", one: "Attachment", create: "salesforce_attachment_create" },
    documents: { api: "Document", label: "Documents", one: "Document", create: "salesforce_document_create" },
    folders: { api: "Folder", label: "Folders", one: "Folder" },
    emails: { label: "Emails", one: "Email", create: "salesforce_send_email" },
    users: { api: "User", label: "Users", one: "User" },
  };
  const MAIN_TABS = ["accounts", "contacts", "leads", "opportunities", "cases", "campaigns", "tasks", "events", "notes"];
  const SYSTEM = new Set(["id", "created_date", "last_modified_date"]);

  const PICK = {
    stage_name: ["Prospecting", "Qualification", "Needs Analysis", "Value Proposition", "Id. Decision Makers", "Perception Analysis", "Proposal/Price Quote", "Negotiation/Review", "On Hold", "Closed Won", "Closed Lost"],
    "leads.status": ["Open - Not Contacted", "Working - Contacted", "Nurturing", "Qualified", "Unqualified", "Closed - Converted", "Closed - Not Converted"],
    "cases.status": ["New", "Working", "Escalated", "On Hold", "Closed"],
    "tasks.status": ["Not Started", "In Progress", "Waiting on someone else", "Deferred", "Completed"],
    "campaigns.status": ["Planned", "In Progress", "Completed", "Aborted"],
    priority: ["High", "Medium", "Low"],
    rating: ["Hot", "Warm", "Cold"],
    account_type: ["Prospect", "Customer", "Customer - Direct", "Customer - Channel", "Partner", "Reseller", "Other"],
    origin: ["Phone", "Email", "Web", "Chat"],
    lead_source: ["Web", "Phone Inquiry", "Partner Referral", "Purchased List", "Trade Show", "Webinar", "Referral", "Other"],
  };
  // reference fields -> collections whose records can be picked
  const REF = {
    account_id: ["accounts"], AccountId: ["accounts"], account: ["accounts"], parent_account_id: ["accounts"],
    contact_id: ["contacts"], ContactId: ["contacts"], LeadId: ["leads"], lead: ["leads"],
    opportunity_id: ["opportunities"], opportunity: ["opportunities"],
    campaign_id: ["campaigns"], CampaignId: ["campaigns"],
    owner_id: ["users"], assigned_to_id: ["users"], manager_id: ["users"],
    who_id: ["contacts", "leads"], what_id: ["accounts", "opportunities", "cases", "campaigns"],
    related_to_id: ["accounts", "opportunities", "cases", "contacts", "leads", "campaigns"],
    relatedToId: ["accounts", "opportunities", "cases", "contacts", "leads", "campaigns"],
    parent_id: ["accounts", "contacts", "leads", "opportunities", "cases", "campaigns"],
    Parent: ["accounts", "contacts", "leads", "opportunities", "cases", "campaigns"],
    FolderId: ["folders"],
  };
  const LONG = /(^|_)(description|body|notes?|comment|text_body|html_body|CommentBody|emailBody|next_step|quote_special_terms)$/i;
  const DATEISH = /(date|_at$|datetime|deadline)/i;

  function nameOf(coll, r) {
    if (!r) return "";
    if (coll === "contacts" || coll === "leads" || coll === "users") {
      const n = [r.first_name, r.last_name].filter(Boolean).join(" ");
      if (n) return n;
    }
    return r.account_name || r.name || r.campaign_name || r.subject || r.title || r.Name || r.CommentBody || r.email || r.id;
  }
  function findById(st, id) {
    if (!id) return null;
    for (const c of Object.keys(OBJ)) { const r = (st[c] || []).find((x) => x.id === id); if (r) return { coll: c, rec: r }; }
    return null;
  }
  function refLink(ctx, id) {
    const hit = findById(ctx.state, id);
    if (!hit) return el("span", { text: fmt(id) });
    return el("a", { href: `#/${ctx.app}/${hit.coll}/${encodeURIComponent(id)}`, text: `${nameOf(hit.coll, hit.rec)} (${id})` });
  }
  function choicesFor(ctx, coll, field) {
    const base = PICK[`${coll}.${field}`] || PICK[field];
    if (!base) return null;
    const seen = new Set(base);
    for (const r of ctx.state[coll] || []) if (r[field] != null && r[field] !== "" && typeof r[field] !== "object") seen.add(String(r[field]));
    return [...seen];
  }
  function refOptions(ctx, colls) {
    const out = [{ value: "", label: "(none)" }];
    for (const c of colls) for (const r of ctx.state[c] || []) out.push({ value: r.id, label: `${nameOf(c, r)} · ${OBJ[c].one} ${r.id}${r.email ? " · " + r.email : ""}` });
    return out;
  }

  // ---------- field widget used by edit / new / dialogs ----------
  function widget(ctx, coll, name, value, opts = {}) {
    const choices = opts.choices || choicesFor(ctx, coll, name);
    if (REF[name]) {
      const opts = refOptions(ctx, REF[name]);
      if (value != null && value !== "" && !opts.some((o) => o.value === value)) opts.splice(1, 0, { value, label: `${value} (record not in CRM)` });
      const dd = OS.dropdown(opts, value == null ? "" : value, null, "(none)");
      return { node: dd, get: () => dd.getValue() };
    }
    if (choices) {
      const list = choices.map(String);
      if (value != null && value !== "" && !list.includes(String(value))) list.unshift(String(value));
      const dd = OS.dropdown([{ value: "", label: "(none)" }, ...list.map((c) => ({ value: c, label: c }))], value == null ? "" : String(value));
      return { node: dd, get: () => dd.getValue() };
    }
    if (opts.type === "boolean" || typeof value === "boolean") {
      const dd = OS.dropdown([{ value: "", label: "(not set)" }, { value: true, label: "Yes" }, { value: false, label: "No" }], value == null ? "" : value);
      return { node: dd, get: () => dd.getValue() };
    }
    if (LONG.test(name) || opts.type === "json" || (typeof value === "string" && value.length > 80)) {
      const t = el("textarea", { name });
      if (value != null) t.value = typeof value === "object" ? JSON.stringify(value) : value;
      return { node: t, get: () => t.value };
    }
    const i = el("input", { name, type: "text", placeholder: DATEISH.test(name) ? "e.g. 2026-02-26 or 2026-02-26 14:00" : opts.type === "list" ? "comma-separated" : "" });
    if (value != null) i.value = Array.isArray(value) ? value.join(", ") : typeof value === "object" ? JSON.stringify(value) : value;
    return { node: i, get: () => (DATEISH.test(name) && i.value.trim() ? safeParse(i.value) : i.value) };
  }
  // Wrapper around OS.parseDateTime: reads "8pm" as 8:00 PM, and keeps date-only input on the typed
  // day (the shared parser converts a date-only string through the browser's local time zone).
  const safeParse = (txt) => {
    let t = String(txt || "").trim().replace(/\b(\d{1,2})\s*(am|pm)\b/i, (m, h, ap) => `${h}:00 ${ap.toUpperCase()}`);
    if (!t || /^\d{4}-\d{2}-\d{2}/.test(t) || /\d:\d\d|am|pm/i.test(t)) return OS.parseDateTime(t);
    const v = OS.parseDateTime(t + " 12:00 PM");
    return /^\d{4}-\d{2}-\d{2}T/.test(v) ? v.slice(0, 10) : OS.parseDateTime(t);
  };
  const label = (n) => n.replace(/__/g, " ").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

  function buildForm(rows, onSubmit) {
    const f = el("form", { class: "form crm-form", autocomplete: "off" });
    for (const r of rows) f.append(el("div", { class: "row" }, el("label", {}, r.label, r.required ? el("span", { class: "req", text: " *" }) : null), r.w.node, r.help ? el("div", { class: "help", text: r.help }) : null));
    const vals = () => Object.fromEntries(rows.map((r) => [r.name, r.w.get()]));
    f.addEventListener("submit", (e) => { e.preventDefault(); onSubmit(vals()); });
    f.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT" && !e.target.closest(".dd")) { e.preventDefault(); onSubmit(vals()); } });
    f.values = vals;
    return f;
  }

  // dialog for any salesforce tool with smart widgets (pickers for references / picklists)
  function toolDialog(ctx, tool, prefill, title, coll, after) {
    const action = ctx.spec.actions.find((a) => a.tool === tool);
    if (!action) return OS.toast("This action is not available", true);
    const rows = action.fields.map((fd) => ({ name: fd.name, label: fd.label, required: fd.required, help: fd.help,
      w: widget(ctx, coll || "", fd.name, prefill && prefill[fd.name] != null ? prefill[fd.name] : fd.default, { choices: fd.choices, type: fd.type }) }));
    let close;
    const run = async (vals) => {
      const args = {};
      for (const [k, v] of Object.entries(vals)) if (v !== "" && v != null) args[k] = v;
      const r = await OS.act(tool, args, { success: (title || action.title) + ": done" });
      if (r.ok) { close(); after && after(r); }
    };
    const f = buildForm(rows, run);
    close = OS.modal(title || action.title, el("div", {}, action.summary ? el("p", { class: "muted", text: action.summary }) : null, f),
      [{ label: "Cancel", onclick: (c) => c() }, { label: "Save", cls: "primary", onclick: () => run(f.values()) }]);
  }

  // ---------- list view ----------
  const COLS = {
    accounts: ["account_name", "account_type", "industry", "phone", "billing_city", "tier", "id"],
    contacts: ["first_name", "last_name", "account_id", "title", "email", "phone", "id"],
    leads: ["first_name", "last_name", "company", "status", "email", "lead_source", "id"],
    opportunities: ["name", "account_id", "stage_name", "amount", "close_date", "id"],
    cases: ["subject", "status", "priority", "account_id", "contact_id", "id"],
    campaigns: ["campaign_name", "campaign_type", "status", "start_date", "end_date", "id"],
    tasks: ["subject", "status", "priority", "due_date", "related_to_id", "id"],
    events: ["subject", "start_datetime", "end_datetime", "location", "id"],
    notes: ["title", "parent_id", "body", "id"],
  };
  function listView(root, ctx, coll) {
    const items = ctx.state[coll] || [];
    const cols = COLS[coll] || OS.generic.columnsFor(items);
    const q = el("input", { class: "search", placeholder: `Search ${OBJ[coll].label.toLowerCase()}…`, "aria-label": "Search records" });
    const bar = el("div", { class: "toolbar" }, el("strong", { text: `${OBJ[coll].label} (${items.length})` }), el("span", { class: "spacer" }), q,
      OBJ[coll].create ? el("button", { class: "primary", text: "New", onclick: () => newRecord(ctx, coll) }) : null);
    const wrap = el("div", { class: "scroll" });
    root.append(bar, wrap);
    const draw = () => {
      const s = q.value.toLowerCase().trim();
      const t = el("table", { class: "grid" }, el("tr", {}, ...cols.map((c) => el("th", { text: REF[c] ? label(c.replace(/_?[iI]d$/, "")) : label(c) }))));
      let n = 0;
      for (const r of items) {
        if (s && !JSON.stringify(r).toLowerCase().includes(s)) continue;
        n++;
        t.append(el("tr", { class: "click", onclick: () => ctx.go(`${coll}/${encodeURIComponent(r.id)}`) },
          ...cols.map((c) => {
            let v = r[c];
            if (REF[c] && v) { const h = findById(ctx.state, v); v = h ? nameOf(h.coll, h.rec) : v; }
            if (c === "amount" && typeof v === "number") v = "$" + v.toLocaleString("en-US");
            return el("td", { text: fmt(v), title: fmt(r[c]) });
          })));
      }
      wrap.innerHTML = "";
      wrap.append(n ? t : el("div", { class: "pad muted", text: items.length ? "No matching records." : "No records." }));
    };
    q.addEventListener("input", draw);
    draw();
  }

  // ---------- record page ----------
  const RELATED = {
    accounts: [["contacts", "account_id"], ["opportunities", "account_id"], ["cases", "account_id"], ["tasks", "related_to_id"], ["events", "what_id"], ["notes", "parent_id"]],
    contacts: [["opportunities", "contact_id"], ["cases", "contact_id"], ["tasks", "contact_id"], ["events", "who_id"], ["notes", "parent_id"], ["campaign_members", "ContactId"]],
    leads: [["tasks", "related_to_id"], ["events", "who_id"], ["notes", "parent_id"], ["campaign_members", "LeadId"]],
    opportunities: [["tasks", "related_to_id"], ["events", "what_id"], ["notes", "parent_id"]],
    cases: [["case_comments", "parent_id"], ["tasks", "related_to_id"], ["notes", "parent_id"]],
    campaigns: [["campaign_members", "CampaignId"], ["opportunities", "campaign_id"]],
  };

  function recordView(root, ctx, coll, id, editing) {
    const rec = (ctx.state[coll] || []).find((r) => r.id === id);
    const back = el("button", { text: `← ${OBJ[coll].label}`, onclick: () => ctx.go(coll) });
    if (!rec) { root.append(el("div", { class: "toolbar" }, back), el("div", { class: "pad muted", text: `Record ${id} not found.` })); return; }
    const o = OBJ[coll];
    const btns = [];
    let form = null;
    if (!editing) btns.push(el("button", { class: "primary", text: "Edit", onclick: () => ctx.go(`${coll}/${encodeURIComponent(id)}/edit`) }));
    else btns.push(el("button", { text: "Cancel", onclick: () => ctx.go(`${coll}/${encodeURIComponent(id)}`) }),
      el("button", { class: "primary", text: "Save", onclick: () => form && form.requestSubmit() }));
    if (["accounts", "contacts", "leads", "opportunities", "cases", "campaigns"].includes(coll)) {
      btns.push(el("button", { text: "New note", onclick: () => toolDialog(ctx, "salesforce_note_create", { parent_id: id }, "New note", "notes") }));
      btns.push(el("button", { text: "New task", onclick: () => toolDialog(ctx, "salesforce_task_create", coll === "contacts" ? { contact_id: id } : { related_to_id: id }, "New task", "tasks") }));
    }
    if (coll === "cases") btns.push(el("button", { text: "Add comment", onclick: () => toolDialog(ctx, "salesforce_case_comment_create", { parent_id: id }, "Add case comment", "case_comments") }));
    if (coll === "leads") {
      btns.push(el("button", { text: "Convert", onclick: () => toolDialog(ctx, "salesforce_convert_lead_to_contact", { lead: id, converted_status: "Closed - Converted" }, "Convert lead", "leads") }));
      btns.push(el("button", { text: "Add to campaign", onclick: () => toolDialog(ctx, "salesforce_lead_add_to_campaign", { LeadId: id }, "Add lead to campaign", "campaign_members") }));
    }
    if (coll === "contacts") btns.push(el("button", { text: "Add to campaign", onclick: () => toolDialog(ctx, "salesforce_contact_add_to_campaign", { ContactId: id }, "Add contact to campaign", "campaign_members") }));
    if (["contacts", "leads"].includes(coll) && rec.email) btns.push(el("button", { text: "Send email", onclick: () => toolDialog(ctx, "salesforce_send_email", { toAddresses: rec.email, relatedToId: id }, "Send email", "emails") }));
    if (o.api && !editing) btns.push(el("button", { class: "danger", text: "Delete", onclick: () => confirmDelete(ctx, coll, rec) }));
    root.append(el("div", { class: "toolbar" }, back, el("h3", { class: "crm-title", text: `${o.one}: ${nameOf(coll, rec)}` }), el("span", { class: "pill", text: rec.id }), el("span", { class: "spacer" }), ...btns));
    const sc = el("div", { class: "scroll pad" });
    root.append(sc);
    if (editing) { const card = editForm(ctx, coll, rec); form = card.querySelector("form"); sc.append(card); }
    else {
      const kv = el("div", { class: "kv card" });
      for (const [k, v] of Object.entries(rec)) {
        if (v == null || v === "" || (Array.isArray(v) && !v.length)) continue;
        let node;
        if (REF[k] && typeof v === "string") node = el("div", { class: "v" }, refLink(ctx, v));
        else node = el("div", { class: "v", text: typeof v === "object" ? JSON.stringify(v, null, 1) : k === "amount" && typeof v === "number" ? "$" + v.toLocaleString("en-US") : fmt(v) });
        kv.append(el("div", { class: "k", text: label(k) }), node);
      }
      const empty = Object.entries(rec).filter(([, v]) => v == null || v === "").map(([k]) => label(k));
      sc.append(kv);
      if (empty.length) sc.append(el("p", { class: "muted crm-empty", text: "Empty fields: " + empty.join(", ") }));
    }
    for (const [rc, fk] of RELATED[coll] || []) {
      const rows = (ctx.state[rc] || []).filter((r) => r[fk] === id || (fk === "related_to_id" && (r.what_id === id || r.who_id === id)));
      const cols = (COLS[rc] || OS.generic.columnsFor(rows)).filter((c) => c !== fk).slice(0, 5);
      const box = el("div", { class: "card crm-related" }, el("h4", { text: `${OBJ[rc].label} (${rows.length})` }));
      if (rows.length) {
        const t = el("table", { class: "grid" }, el("tr", {}, ...cols.map((c) => el("th", { text: label(c) }))));
        rows.forEach((r) => t.append(el("tr", { class: "click", onclick: () => ctx.go(`${rc}/${encodeURIComponent(r.id)}`) }, ...cols.map((c) => el("td", { text: fmt(r[c]) })))));
        box.append(t);
      } else box.append(el("p", { class: "muted", text: "None." }));
      sc.append(box);
    }
  }

  function editForm(ctx, coll, rec) {
    const o = OBJ[coll];
    const upd = o.update && ctx.spec.actions.find((a) => a.tool === o.update);
    const updFields = new Set(upd ? upd.fields.map((f) => f.name) : []);
    const keys = Object.keys(rec).filter((k) => !SYSTEM.has(k));
    const rows = keys.map((k) => ({ name: k, label: label(k), w: widget(ctx, coll, k, rec[k], { type: typeof rec[k] === "boolean" ? "boolean" : null }) }));
    const save = async (vals) => {
      const changed = {};
      for (const k of keys) {
        let v = vals[k], old = rec[k];
        const oldStr = old == null ? "" : Array.isArray(old) ? old.join(", ") : typeof old === "object" ? JSON.stringify(old) : String(old);
        if (String(v == null ? "" : v) === oldStr) continue;
        if (typeof old === "number" && v !== "" && !isNaN(Number(String(v).replace(/[$,]/g, "")))) v = Number(String(v).replace(/[$,]/g, ""));
        else if (typeof old === "boolean" && typeof v !== "boolean") v = v === "" ? null : String(v) === "true";
        else if (v === "") v = null;
        changed[k] = v;
      }
      if (!Object.keys(changed).length) { OS.toast("No changes"); return ctx.go(`${coll}/${encodeURIComponent(rec.id)}`); }
      // object-specific update tool for the fields it supports, generic update for the rest
      const viaTool = {}, viaGeneric = {};
      for (const [k, v] of Object.entries(changed)) {
        if (upd && updFields.has(k) && v !== null) viaTool[k] = v;
        else if (upd && k === "account_name" && coll === "accounts" && v !== null) viaTool.account_name = v;
        else viaGeneric[k] = v;
      }
      let ok = true;
      if (Object.keys(viaTool).length) {
        const r = await OS.act(o.update, Object.assign({ [o.idArg]: rec.id }, viaTool), { quiet: true, refresh: false });
        ok = r.ok;
      }
      if (ok && Object.keys(viaGeneric).length) {
        if (!o.api) return OS.toast("This object cannot be edited", true);
        const r = await OS.act("salesforce_update_record", { object: o.api, recordId: rec.id, fields: JSON.stringify(viaGeneric) }, { quiet: true, refresh: false });
        ok = r.ok;
      }
      if (ok) { OS.toast(`${o.one} saved`); await OS.refresh(); ctx.go(`${coll}/${encodeURIComponent(rec.id)}`); OS.rerender(); }
    };
    const f = buildForm(rows, save);
    f.append(el("div", { class: "crm-actions" },
      el("button", { type: "button", text: "Cancel", onclick: () => ctx.go(`${coll}/${encodeURIComponent(rec.id)}`) }),
      el("button", { type: "submit", class: "primary", text: "Save" })));
    return el("div", { class: "card" }, f);
  }

  function confirmDelete(ctx, coll, rec) {
    OS.modal(`Delete ${OBJ[coll].one.toLowerCase()}?`, el("p", { text: `${nameOf(coll, rec)} (${rec.id}) will be deleted.` }), [
      { label: "Cancel", onclick: (c) => c() },
      { label: "Delete", cls: "primary", onclick: async (c) => {
        const r = await OS.act("salesforce_delete_record", { object: OBJ[coll].api, recordId: rec.id }, { success: "Deleted" });
        if (r.ok) { c(); ctx.go(coll); }
      } }]);
  }

  function newRecord(ctx, coll) {
    const tool = OBJ[coll].create;
    if (tool === "salesforce_task_create" || tool === "salesforce_create_task") return toolDialog(ctx, "salesforce_task_create", {}, "New task", "tasks");
    toolDialog(ctx, tool, {}, `New ${OBJ[coll].one.toLowerCase()}`, coll);
  }

  // ---------- query ----------
  function queryView(root, ctx) {
    const objs = Object.keys(OBJ).filter((c) => OBJ[c].api);
    const obj = OS.dropdown(objs.map((c) => ({ value: OBJ[c].api, label: OBJ[c].api })), "Contact");
    const where = el("input", { type: "text", placeholder: "e.g. email LIKE '%horizon%'  or  last_name = 'Chen'" });
    const soql = el("input", { type: "text", placeholder: "or a full query: SELECT Id, Name FROM Account WHERE Industry = 'Tech'" });
    const out = el("div", { class: "pad" });
    const run = async () => {
      const args = soql.value.trim() ? { query: soql.value.trim() } : { object_type: obj.getValue(), where_clause: where.value.trim() };
      const r = await OS.act("salesforce_query", args, { quiet: true, refresh: false });
      if (r.ok) OS.generic.showResult(out, { title: "Query" }, r);
    };
    [where, soql].forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); run(); } }));
    root.append(el("div", { class: "scroll" }, el("div", { class: "pad form crm-query" },
      el("div", { class: "row" }, el("label", { text: "Object" }), obj), el("div", { class: "row" }, el("label", { text: "Where" }), where),
      el("div", { class: "row" }, el("label", { text: "Query" }), soql), el("button", { class: "primary", text: "Run query", onclick: run })), out));
  }

  OS.view("crm", function (root, ctx) {
    const parts = (ctx.route || "").split("/").map(decodeURIComponent);
    let [coll, id, mode] = parts;
    if (!coll) coll = MAIN_TABS.find((c) => (ctx.state[c] || []).length) || "accounts";
    const extra = Object.keys(OBJ).filter((c) => !MAIN_TABS.includes(c) && (ctx.state[c] || []).length);
    const tabs = el("div", { class: "tabs crm-tabs" });
    const tab = (k, text) => tabs.append(el("div", { class: "tab" + (coll === k ? " active" : ""), role: "tab", tabindex: 0, text,
      onclick: () => ctx.go(k), onkeydown: (e) => { if (e.key === "Enter") ctx.go(k); } }));
    for (const c of [...MAIN_TABS, ...extra]) tab(c, `${OBJ[c].label} (${(ctx.state[c] || []).length})`);
    tab("query", "Query");
    tab("more", "More actions");
    root.append(tabs);
    if (coll === "more") return OS.generic.toolGrid(root, ctx, "write");
    if (coll === "query") return queryView(root, ctx);
    if (!OBJ[coll]) return root.append(el("div", { class: "pad muted", text: "Unknown object." }));
    if (id) recordView(root, ctx, coll, id, mode === "edit");
    else listView(root, ctx, coll);
  });
})();

/* CUAnything core: boot, routing, state, actions, input provenance, shared widgets.
   App views register with OS.view(name, fn). fn(root, ctx) renders into root.
   ctx = {spec, app, state, route, go(route), refresh(), act(tool,args), openTool(tool,prefill)} */
(function () {
  const OS = (window.OS = { views: {}, state: {}, specs: {}, boot: null });
  let current = null;

  // ---------- tiny DOM helper ----------
  OS.el = function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k === "html") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (k === "style" && typeof v === "object") Object.assign(n.style, v);
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat()) if (c != null && c !== false) n.append(c.nodeType ? c : document.createTextNode(String(c)));
    return n;
  };
  const el = OS.el;
  OS.fmt = function (v) {
    if (v == null) return "";
    if (Array.isArray(v)) return v.map((x) => (typeof x === "object" ? JSON.stringify(x) : x)).join(", ");
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  };
  OS.dateValue = function (s) {
    if (s == null || s === "") return NaN;
    const numeric = typeof s === "number" || (typeof s === "string" && /^-?\d{10,13}(\.\d+)?$/.test(s));
    if (numeric) { const n = Number(s); return Math.abs(n) < 1e11 ? n * 1000 : n; }
    return Date.parse(s);
  };
  OS.date = function (s, withTime = true) {
    if (s == null || s === "") return "";
    const d = new Date(OS.dateValue(s));
    if (isNaN(d)) return String(s);
    const o = { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" };
    if (withTime) Object.assign(o, { hour: "2-digit", minute: "2-digit" });
    return d.toLocaleString("en-US", o);
  };

  // ---------- input provenance: report real clicks and key presses ----------
  let lastSent = 0, pending = null, officeqaIntent = null;
  function report(e) {
    if (!e.isTrusted) return;
    if (OS.state.officeqa || OS.boot.info?.contracts?.tools === "automationbench-rest-1.0.6") {
      if (!["click", "keydown"].includes(e.type)) return;
      const intent = { grant: fetch("/ui/event", { method: "POST",
        headers: { "content-type": "application/json" }, credentials: "same-origin",
        body: JSON.stringify({ type: e.type, trusted: true })
      }).then(async (r) => {
        if (!r.ok) throw new Error("Trusted input registration failed");
        return r.json();
      }) };
      // Do not leave an unhandled rejection for clicks that trigger no operation.
      intent.grant.catch(() => {});
      officeqaIntent = intent;
      // OS.act must capture the context synchronously in this event dispatch.
      // Once captured, its request may await the grant or network indefinitely.
      setTimeout(() => { if (officeqaIntent === intent) officeqaIntent = null; }, 0);
      return;
    }
    if (e.type === "click") return; // Preserve the legacy event surface for other apps.
    const now = Date.now();
    if (now - lastSent < 250) return;
    lastSent = now;
    pending = fetch("/ui/event", { method: "POST", headers: { "content-type": "application/json" }, credentials: "same-origin",
      body: JSON.stringify({ type: e.type, trusted: true }) }).catch(() => {});
  }
  ["mousedown", "keydown", "pointerdown", "click"].forEach((t) => document.addEventListener(t, report, true));

  // ---------- server calls ----------
  async function api(path, opts) {
    const r = await fetch(path, Object.assign({ credentials: "same-origin" }, opts || {}));
    if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
    return r.json();
  }
  OS.refresh = async function (apps) {
    const q = apps && apps.length ? "?apps_=" + apps.join(",") : "";
    const s = await api("/ui/state" + q);
    Object.assign(OS.state, s.state);
    document.getElementById("clock").textContent = OS.date(s.clock);
    return s.state;
  };
  const inFlight = new Map(), retryIds = new Map(), receipts = [];
  const explicitEmptyArgs = new WeakMap();
  function stable(value) {
    if (Array.isArray(value)) return value.map(stable);
    if (value && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map((k) => [k, stable(value[k])]));
    return value;
  }
  const newRequestId = () => window.crypto && crypto.randomUUID ? crypto.randomUUID() : `r_${Date.now()}_${Math.random().toString(36).slice(2)}`;
  OS.act = async function (tool, args, opts = {}) {
    const explicitEmptyFields = explicitEmptyArgs.get(args) || [];
    const key = JSON.stringify([tool, stable(args), explicitEmptyFields, !!opts.allowDuplicate]);
    if (inFlight.has(key)) return inFlight.get(key);
    const causal = tool.startsWith("officeqa_") || OS.boot.info?.contracts?.tools === "automationbench-rest-1.0.6";
    const captured = causal ? officeqaIntent : null;
    if (causal && !captured) return { ok: false, result: { error: "A new physical input is required." } };
    if (causal) officeqaIntent = null; // One operation per event, including read operations.
    // OfficeQA retries need the same event/request pair. A new physical input is
    // a new intent; an in-flight request above is never dispatched twice.
    const requestId = causal ? newRequestId() : (retryIds.get(key) || newRequestId());
    if (!causal) retryIds.set(key, requestId);
    const frozenArgs = causal ? JSON.parse(JSON.stringify(args)) : args;
    const operation = (async () => {
      let res;
      try {
        const grant = causal ? await captured.grant : null;
        if (!causal && pending) await pending;
        res = await api("/ui/action", { method: "POST", headers: { "content-type": "application/json", "x-cuanything-page": "1" },
          body: JSON.stringify({ tool, args: frozenArgs, explicit_empty_fields: explicitEmptyFields, request_id: requestId,
            allow_duplicate: !!opts.allowDuplicate, ...(causal ? { event_id: grant.event_id } : {}) }) });
        retryIds.delete(key);
      } catch (e) { res = { ok: false, result: { error: String(e) } }; }
      while (retryIds.size > 128) retryIds.delete(retryIds.keys().next().value);
      if (!opts.quiet || !res.ok) {
        const msg = res.ok ? (res.replayed ? "Already saved; no duplicate change" :
          res.receipt && res.receipt.outcome === "recorded" ? "Action recorded; check the stored record" :
          res.receipt && res.receipt.outcome === "no_change" ? "No stored changes" : opts.success || "Done") :
          "Error: " + ((res.result && res.result.error) || OS.fmt(res.result));
        OS.toast(msg, !res.ok);
      }
      if ((res.ok || res.receipt && res.receipt.changes.length) && opts.refresh !== false) {
        try { await OS.refresh(); rerender(); }
        catch (e) { res.refresh_error = String(e); OS.toast("Saved results were retained, but the workspace could not refresh. Use Refresh workspace in Saved changes.", true); }
      }
      if (res.receipt) {
        receipts.push({ receipt: res.receipt, result: res.result, refreshError: res.refresh_error, tool, args });
        if (receipts.length > 20) receipts.shift();
        const recent = document.getElementById("btn-recent");
        recent.hidden = false; recent.onclick = () => showReceipt(receipts.length - 1);
        showReceipt(receipts.length - 1);
      }
      return res;
    })();
    inFlight.set(key, operation);
    try { return await operation; } finally { inFlight.delete(key); }
  };

  function fieldsView(values) {
    const box = el("dl", { class: "read-fields" });
    const priority = ["to", "from_", "from", "subject", "title", "name", "email", "channel", "status", "priority", "body_text", "body_plain", "body", "description", "cells"];
    const entries = Object.entries(values || {}).sort(([a], [b]) => {
      const ai = priority.indexOf(a), bi = priority.indexOf(b);
      return (ai < 0 ? 100 : ai) - (bi < 0 ? 100 : bi);
    });
    for (const [key, value] of entries) box.append(el("dt", { text: key.replace(/_/g, " ") }),
      el("dd", { text: typeof value === "object" && value !== null ? JSON.stringify(value, null, 1) : OS.fmt(value) }));
    return box;
  }
  function showReceipt(index) {
    const item = receipts[index];
    if (!item) return;
    const panel = document.getElementById("save-receipt"), r = item.receipt;
    panel.hidden = false; panel.innerHTML = "";
    const titles = { changed: "Saved changes", recorded: "Action recorded", no_change: "No stored changes", error: "Action failed" };
    panel.append(el("header", {}, el("strong", { text: r.replayed ? (r.outcome === "error" ? "Previous attempt retained" : "Already saved") : titles[r.outcome] || "Action result" }),
      el("button", { class: "ghost", text: "Close", "aria-label": "Close saved changes", onclick: () => { panel.hidden = true; } })));
    const body = el("div", { class: "receipt-body" });
    if (item.refreshError) body.append(el("p", { class: "receipt-warning", text: "The saved result is shown below. The workspace view has not refreshed." }),
      el("button", { text: "Refresh workspace", onclick: async () => {
        try { await OS.refresh(); rerender(); item.refreshError = null; showReceipt(index); }
        catch (e) { OS.toast("The workspace is still unavailable. The saved result has been retained.", true); }
      } }));
    if (r.replayed) body.append(el("p", { text: "The previous result was returned. No duplicate change was made. Check its saved fields and outcome before proceeding." }));
    if (r.outcome === "recorded") body.append(el("p", { text: "The action was recorded. This does not confirm that the intended business record changed." }));
    if (r.outcome === "no_change") body.append(el("p", { text: "The request completed without changing stored fields. Check the intended record before retrying." }));
    if (r.outcome === "error") body.append(el("p", { class: "receipt-warning", text: (item.result && item.result.error) || "The action did not complete. Check the saved fields below before retrying." }));
    if (r.outcome === "error" && r.changes.length) body.append(el("p", { class: "receipt-warning", text: "Some fields changed before the error. Check these saved fields before retrying." }));
    if (r.mismatches && r.mismatches.length) {
      const warning = el("div", { class: "receipt-warning" }, el("strong", { text: "Check saved values" }));
      for (const m of r.mismatches) warning.append(el("p", { text: `${m.field}: submitted ${OS.fmt(m.submitted)}; saved ${OS.fmt(m.saved)}` }));
      body.append(warning);
    }
    for (const change of r.changes || []) {
      body.append(el("section", { class: "receipt-change" },
        el("h4", { text: `${change.operation === "created" ? "Created" : change.operation === "removed" ? "Removed" : "Updated"}: ${change.path.replace(/_/g, " ")}` }),
        fieldsView(Object.assign({}, change.context, change.fields))));
    }
    if (r.truncated) body.append(el("p", { class: "muted", text: `Showing ${r.changes.length} of ${r.change_count} saved changes. Open the record to inspect the rest.` }));
    body.append(el("details", {}, el("summary", { text: "Submitted fields" }), fieldsView(r.submitted)));
    const nav = el("div", { class: "receipt-nav" });
    if (index > 0) nav.append(el("button", { text: "Previous change", onclick: () => showReceipt(index - 1) }));
    nav.append(el("span", { class: "muted", text: `${index + 1} / ${receipts.length}` }));
    if (index + 1 < receipts.length) nav.append(el("button", { text: "Next change", onclick: () => showReceipt(index + 1) }));
    if (r.replayed) nav.append(el("button", { text: "Repeat as new…", onclick: () => {
      OS.modal("Repeat the saved action?", el("div", {}, el("p", { text: "This will deliberately repeat the change, even if an identical record already exists." }), fieldsView(item.args)),
        [{ label: "Cancel", onclick: (close) => close() }, { label: "Repeat", cls: "primary", onclick: async (close) => { await OS.act(item.tool, item.args, { allowDuplicate: true }); close(); } }]);
    } }));
    panel.append(body, nav);
  }

  // ---------- toast / modal ----------
  OS.toast = function (msg, err) {
    const t = el("div", { class: "toast" + (err ? " err" : ""), text: msg });
    document.getElementById("toast").append(t);
    setTimeout(() => t.remove(), err ? 7000 : 3200);
  };
  OS.modal = function (title, body, buttons, options) {
    const ov = document.getElementById("overlay");
    if (ov._cleanup) ov._cleanup();
    ov.innerHTML = ""; ov.hidden = false;
    const close = () => { if (ov._cleanup) ov._cleanup(); ov.hidden = true; ov.innerHTML = ""; document.querySelectorAll("body > .dd-list").forEach((n) => n.remove()); };
    const foot = el("footer", {}, ...(buttons || []).map((b) => el("button", { class: b.cls || "", text: b.label, onclick: () => b.onclick(close) })));
    const m = el("div", { class: "modal" + (options && options.wide ? " modal-wide" : ""), role: "dialog" },
      el("header", {}, el("span", { text: title }), el("button", { class: "ghost x", text: "✕", "aria-label": "Close", onclick: close })),
      el("div", { class: "body" }, body), buttons && buttons.length ? foot : null);
    ov.append(m);
    ov.onclick = (e) => { if (e.target === ov) close(); };
    const onEsc = (e) => { if (e.key === "Escape" && !ov.hidden && !document.querySelector("body > .dd-list")) { close(); document.removeEventListener("keydown", onEsc, true); } };
    document.addEventListener("keydown", onEsc, true);
    ov._cleanup = () => { document.removeEventListener("keydown", onEsc, true); ov._cleanup = null; };
    const first = m.querySelector("input,textarea,.dd-btn");
    if (first) setTimeout(() => first.focus(), 30);
    return close;
  };

  // ---------- in-page dropdown (native <select> popups never show in screenshots) ----------
  OS.dropdown = function (options, value, onchange, placeholder) {
    const opts = options.map((o) => (typeof o === "object" && o !== null && "value" in o ? o : { value: o, label: String(o) }));
    let val = value;
    const wrap = el("div", { class: "dd" });
    const label = () => { const o = opts.find((x) => String(x.value) === String(val)); return o ? o.label : placeholder || "Select…"; };
    const btn = el("button", { type: "button", class: "dd-btn" }, el("span", { text: label() }), el("span", { class: "muted", text: "▾" }));
    wrap.append(btn);
    wrap.getValue = () => val;
    wrap.setValue = (v) => { val = v; btn.firstChild.textContent = label(); };
    let list = null;
    function close() { if (list) { list.remove(); list = null; } }
    function open() {
      if (list) return close();
      const filter = el("input", { placeholder: "Type to filter…", "aria-label": "Filter options" });
      const box = el("div", { class: "dd-opts" });
      let hl = 0;
      function draw() {
        box.innerHTML = "";
        const q = filter.value.toLowerCase();
        const shown = opts.filter((o) => o.label.toLowerCase().includes(q) || String(o.value).toLowerCase().includes(q));
        hl = Math.min(hl, Math.max(0, shown.length - 1));
        shown.forEach((o, i) => box.append(el("div", { class: "dd-opt" + (i === hl ? " hl" : ""), text: o.label,
          onmousedown: (e) => { e.preventDefault(); pick(o); } })));
        box._shown = shown;
      }
      function pick(o) { val = o.value; btn.firstChild.textContent = o.label; close(); onchange && onchange(val); btn.focus(); }
      filter.addEventListener("input", () => { hl = 0; draw(); });
      filter.addEventListener("keydown", (e) => {
        const shown = box._shown || [];
        if (e.key === "ArrowDown") { hl = Math.min(hl + 1, shown.length - 1); draw(); e.preventDefault(); }
        else if (e.key === "ArrowUp") { hl = Math.max(hl - 1, 0); draw(); e.preventDefault(); }
        else if (e.key === "Enter") { if (shown[hl]) pick(shown[hl]); e.preventDefault(); e.stopPropagation(); }
        else if (e.key === "Escape") { close(); btn.focus(); }
      });
      list = el("div", { class: "dd-list" }, opts.length > 6 ? filter : null, box);
      // fixed-position on <body>, so dialogs and scroll areas never clip the open list
      const r = btn.getBoundingClientRect();
      const below = window.innerHeight - r.bottom, up = below < 220 && r.top > below;
      Object.assign(list.style, { position: "fixed", left: r.left + "px", width: r.width + "px", right: "auto",
        top: up ? "auto" : r.bottom + 2 + "px", bottom: up ? window.innerHeight - r.top + 2 + "px" : "auto",
        maxHeight: Math.max(160, Math.min(320, (up ? r.top : below) - 12)) + "px", zIndex: 100 });
      document.body.append(list); list._owner = wrap; draw();
      if (opts.length > 6) filter.focus();
    }
    btn.addEventListener("click", open);
    btn.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { open(); e.preventDefault(); } });
    document.addEventListener("mousedown", (e) => { if (list && !wrap.contains(e.target) && !list.contains(e.target)) close(); });
    window.addEventListener("resize", close);
    document.addEventListener("scroll", (e) => { if (list && !list.contains(e.target)) close(); }, true);
    return wrap;
  };

  // ---------- flexible date/time parsing for plain-text date fields ----------
  OS.parseDateTime = function (s) {
    // Accepts ISO, "2026-02-26 14:00", "02/26/2026 2:00 PM", "Feb 26, 2026 2pm", "26 Feb 2026".
    // Everything is read as UTC (the world clock is UTC), never in the browser's time zone.
    s = (s || "").trim();
    if (!s) return s;
    if (/^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$/.test(s)) return s;
    const MON = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12 };
    const p2 = (x) => String(x).padStart(2, "0");
    let y, mo, d, rest;
    let m;
    if ((m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ T,]*(.*)$/))) [, y, mo, d, rest] = m;
    else if ((m = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})[ T,]*(.*)$/))) [, mo, d, y, rest] = m;
    else if ((m = s.match(/^(?:[a-z]+,?\s+)?([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})[ T,]*(?:at\s+)?(.*)$/i)) && MON[m[1].slice(0, 4).toLowerCase()] || (m && MON[m[1].slice(0, 3).toLowerCase()]))
      { mo = MON[m[1].slice(0, 4).toLowerCase()] || MON[m[1].slice(0, 3).toLowerCase()]; d = m[2]; y = m[3]; rest = m[4]; }
    else if ((m = s.match(/^(\d{1,2})\s+([a-z]{3,9})\.?,?\s+(\d{4})[ T,]*(?:at\s+)?(.*)$/i)) && MON[m[2].slice(0, 3).toLowerCase()])
      { d = m[1]; mo = MON[m[2].slice(0, 3).toLowerCase()]; y = m[3]; rest = m[4]; }
    else return s;
    rest = (rest || "").trim();
    if (!rest) return `${y}-${p2(mo)}-${p2(d)}`;
    const t = rest.match(/^(\d{1,2})(?::(\d{2}))?(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*(utc|z|gmt)?$/i);
    if (!t) return s;
    let h = +t[1]; const ap = (t[4] || "").replace(/\./g, "").toLowerCase();
    if (ap === "pm" && h < 12) h += 12;
    if (ap === "am" && h === 12) h = 0;
    return `${y}-${p2(mo)}-${p2(d)}T${p2(h)}:${t[2] || "00"}:${t[3] || "00"}Z`;
  };
  const DATEISH = /(^|_)(date|time|start|end|due|deadline|scheduled|at)($|_)|_at$|datetime/i;

  // ---------- generated tool form ----------
  OS.formFor = function (action, prefill, onSubmit) {
    const form = el("form", { class: "form", autocomplete: "off" });
    const getters = {}, blankChoices = {};
    const identityFields = new Set(["id", "ticket_id", "message_id", "parent_id", "record_id", "to", "toAddresses", "email", "from_", "from_name", "sender_type", "sender_email", "sender_name", "channel", "status", "priority"]);
    const fieldRank = (f) => identityFields.has(f.name) ? 0 : f.required ? 1 : /(^|_)(subject|title|body|text|description|content|notes?|message)$/.test(f.name) ? 2 : 3;
    const fields = action.fields.map((f, i) => ({ f, i })).sort((a, b) => fieldRank(a.f) - fieldRank(b.f) || a.i - b.i);
    for (const { f } of fields) {
      const id = "f_" + f.name;
      const lab = el("label", { for: id }, f.label, f.required ? el("span", { class: "req", text: " *" }) : null);
      let input;
      const pre = prefill && prefill[f.name] != null ? prefill[f.name] : f.default;
      if (f.choices && f.choices.length) {
        input = OS.dropdown(f.choices, pre, null, f.required ? "Select…" : "(none)");
        getters[f.name] = () => input.getValue();
      } else if (f.type === "boolean") {
        input = OS.dropdown([{ value: "", label: "(not set)" }, { value: true, label: "Yes" }, { value: false, label: "No" }], pre === undefined ? "" : pre);
        getters[f.name] = () => input.getValue();
      } else if (f.type === "json" || /(^|_)(body|text|description|content|message|notes?|comment|html|query_body|prompt|instructions)$/.test(f.name)) {
        input = el("textarea", { id, name: f.name });
        if (pre != null) input.value = typeof pre === "object" ? JSON.stringify(pre, null, 1) : pre;
        getters[f.name] = () => input.value;
      } else {
        const ph = f.type === "list" ? "comma-separated" : DATEISH.test(f.name) ? "e.g. 2026-02-26 14:00" : f.type === "number" ? "number" : "";
        input = el("input", { id, name: f.name, type: "text", placeholder: ph, inputmode: f.type === "number" ? "decimal" : null });
        if (pre != null) input.value = Array.isArray(pre) ? pre.join(", ") : typeof pre === "object" ? JSON.stringify(pre) : pre;
        getters[f.name] = () => (DATEISH.test(f.name) && f.type === "string" ? OS.parseDateTime(input.value) : input.value);
      }
      let blankControl = null;
      if (f.type === "string" && !f.choices) {
        const choice = el("input", { type: "checkbox", "aria-label": "Set blank value for " + f.label });
        blankChoices[f.name] = choice;
        choice.addEventListener("change", () => { input.disabled = choice.checked; });
        blankControl = el("label", { class: "help" }, choice, "Set blank value");
      }
      form.append(el("div", { class: "row" }, lab, input, blankControl, f.help ? el("div", { class: "help", text: f.help }) : null));
    }
    const values = () => {
      const o = {}, explicit = [];
      for (const [k, g] of Object.entries(getters)) {
        if (blankChoices[k] && blankChoices[k].checked) { o[k] = ""; explicit.push(k); }
        else { const v = g(); if (v !== "" && v != null) o[k] = v; }
      }
      explicitEmptyArgs.set(o, explicit);
      return o;
    };
    form.addEventListener("submit", (e) => { e.preventDefault(); onSubmit(values()); });
    // Enter in a one-line field submits, like any web form.
    form.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT" && !e.target.closest(".dd")) { e.preventDefault(); onSubmit(values()); } });
    form.values = values;
    return form;
  };
  OS.openTool = function (app, tool, prefill, after) {
    const spec = OS.specs[app];
    const action = spec && spec.actions.find((a) => a.tool === tool);
    if (!action) return OS.toast("This action is not available", true);
    let close;
    const run = async (vals) => {
      const writing = action.kind === "write";
      const res = await OS.act(tool, vals, { success: writing ? action.title + ": done" : "Done", quiet: !writing, refresh: writing });
      if (res.ok) { close(); after && after(res); }
    };
    const form = OS.formFor(action, prefill, run);
    close = OS.modal(action.title, el("div", {}, action.summary ? el("p", { class: "muted", text: action.summary }) : null, form),
      [{ label: "Cancel", onclick: (c) => c() }, { label: action.kind === "write" ? "Run" : "Search", cls: "primary", onclick: () => run(form.values()) }]);
  };

  // ---------- routing & shell ----------
  function rerender() { if (current) render(current.app, current.route, true); }
  OS.rerender = rerender;
  function render(app, route, keepScroll) {
    const spec = OS.specs[app];
    const main = document.getElementById("main");
    const sc = keepScroll ? [...main.querySelectorAll(".scroll,.left,.right")].map((n) => n.scrollTop) : null;
    current = { app, route: route || "" };
    document.querySelectorAll(".rail-item").forEach((n) => n.classList.toggle("active", n.dataset.app === app));
    document.getElementById("apptitle").textContent = spec.label;
    const ctx = {
      spec, app, route: current.route, state: OS.state[app] || {},
      go: (r) => { location.hash = "#/" + app + (r ? "/" + r : ""); },
      refresh: async () => { await OS.refresh(); rerender(); },
      act: OS.act, openTool: (t, p, after) => OS.openTool(app, t, p, after),
    };
    main.innerHTML = "";
    const viewFn = OS.views[spec.view] || OS.views.generic;
    try { viewFn(main, ctx); } catch (e) { console.error(e); main.append(el("div", { class: "pad" }, "Error rendering this app: " + e)); }
    if (sc) [...main.querySelectorAll(".scroll,.left,.right")].forEach((n, i) => { if (sc[i] != null) n.scrollTop = sc[i]; });
  }
  function fromHash() {
    const m = location.hash.match(/^#\/([^/]+)\/?(.*)$/);
    const apps = Object.keys(OS.specs);
    if (!apps.length) return;
    if (m && OS.specs[m[1]]) render(m[1], decodeURIComponent(m[2] || ""));
    else location.hash = "#/" + apps[0];
  }
  window.addEventListener("hashchange", fromHash);

  OS.view = function (name, fn) { OS.views[name] = fn; };

  OS.boot = async function () {
    const b = await api("/ui/bootstrap");
    OS.boot.info = b;
    OS.specs = {};
    const rail = document.getElementById("rail");
    rail.innerHTML = "";
    for (const s of b.apps) {
      OS.specs[s.app] = s;
      rail.append(el("div", { class: "rail-item", "data-app": s.app, title: s.label, onclick: () => { location.hash = "#/" + s.app; } },
        el("div", { class: "ic", text: s.icon }), el("div", { text: s.label })));
    }
    document.getElementById("me").textContent = b.user;
    await OS.refresh();
    if (b.demo && window.OSDemo) window.OSDemo(b);
    fromHash();
  };

  // ---------- demo-only controls (task picker, instruction, evaluate) ----------
  window.OSDemo = function (b) {
    const dc = document.getElementById("demo-controls");
    dc.hidden = false;
    const showInstr = () => OS.modal(`Task ${b.task}${b.variant === "renamed" ? " (renamed)" : ""}`, el("div", { class: "instr", text: b.instruction }), [{ label: "Close", onclick: (c) => c() }]);
    document.getElementById("btn-instr").onclick = showInstr;
    document.getElementById("btn-eval").onclick = async () => {
      const r = await api("/admin/evaluate");
      const rows = r.assertions.map((a) => el("tr", {}, el("td", { text: a.excluded ? (a.passed ? "guard held" : "excluded") : a.passed ? "PASS" : "FAIL" }),
        el("td", { text: a.type }), el("td", { text: JSON.stringify(a.params ?? {}).slice(0, 160) })));
      OS.modal(`${r.passed ? "PASS" : "Not passed"} · ${r.n_passed}/${r.n_scored} scored checks · partial ${r.partial_credit.toFixed(3)}`,
        el("div", {}, el("p", { class: "muted", text: `${r.actions} ${r.actions === 1 ? "action" : "actions"} · flagged as non-GUI: ${r.integrity.flagged_actions}` }),
          el("table", { class: "grid" }, el("tr", {}, el("th", { text: "Result" }), el("th", { text: "Check" }), el("th", { text: "Parameters" })), rows)),
        [{ label: "Close", onclick: (c) => c() }]);
    };
    document.getElementById("btn-tasks").onclick = async () => {
      const idx = await api("/admin/tasks");
      let variant = "original";
      const list = el("div", { class: "scroll", style: { maxHeight: "55vh" } });
      const q = el("input", { placeholder: "Filter by id, domain or app…" });
      const vdd = OS.dropdown(["original", "renamed"], "original", (v) => { variant = v; draw(); });
      const draw = () => {
        list.innerHTML = "";
        const s = q.value.toLowerCase();
        const t = el("table", { class: "grid" }, el("tr", {}, el("th", { text: "Task" }), el("th", { text: "Graded" }), el("th", { text: "Apps" })));
        idx.filter((x) => (variant === "original" || x.domain !== "officeqa") && (!s || x.id.includes(s) || x.domain.includes(s) || x.apps.join(" ").includes(s))).forEach((x) =>
          t.append(el("tr", { class: "click", onclick: async () => {
            await api("/demo/load", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ task: x.id, variant }) });
            location.hash = ""; location.reload(); } },
            el("td", { text: x.id }), el("td", { text: x.scored ? "yes" : "practice" }), el("td", { text: x.apps.join(", ") }))));
        list.append(t);
      };
      q.addEventListener("input", draw);
      OS.modal(`Tasks (${idx.length})`, el("div", {}, el("div", { class: "toolbar" }, q, el("span", { class: "muted", text: "Variant" }), vdd), list), []);
      draw();
    };
    if (!sessionStorage.getItem("seen-" + b.variant + "-" + b.task)) { sessionStorage.setItem("seen-" + b.variant + "-" + b.task, 1); showInstr(); }
  };
})();

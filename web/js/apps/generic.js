/* Generic app: Records (data browser), Actions (one form per write tool), Search (read tools).
   Driven entirely by the plugin spec, so it works for any AutomationBench service. */
(function () {
  const { el, fmt } = OS;
  const ID_KEYS = ["id", "gid", "key", "ticket_id", "uuid", "Id"];
  const NAME_KEYS = ["name", "title", "subject", "summary", "full_name", "email", "display_name", "text"];

  function itemsOf(val) {
    if (Array.isArray(val)) return val.filter((x) => x && typeof x === "object");
    if (val && typeof val === "object") {
      // action-log apps keep {tool_name: [records]}; flatten with the tool as a column
      const out = [];
      for (const [k, v] of Object.entries(val)) {
        if (Array.isArray(v)) v.forEach((r) => out.push(Object.assign({ _action: k }, typeof r === "object" ? r : { value: r })));
        else if (v && typeof v === "object") out.push(Object.assign({ _key: k }, v));
      }
      return out;
    }
    return [];
  }
  function idOf(r) { for (const k of ID_KEYS) if (r[k] != null) return String(r[k]); return ""; }
  function columnsFor(items, preferred) {
    if (preferred && preferred.length) return preferred;
    const score = {};
    for (const r of items.slice(0, 50))
      for (const [k, v] of Object.entries(r)) {
        if (v == null || (typeof v === "object" && !Array.isArray(v))) continue;
        score[k] = (score[k] || 0) + 1 + (NAME_KEYS.includes(k) ? 50 : 0) + (ID_KEYS.includes(k) ? 100 : 0);
      }
    return Object.keys(score).sort((a, b) => score[b] - score[a]).slice(0, 7);
  }

  function records(root, ctx, collKey, recId) {
    const colls = ctx.spec.collections.map((c) => Object.assign({}, c, { items: itemsOf(ctx.state[c.key]) }));
    const nonEmpty = colls.filter((c) => c.items.length);
    const active = colls.find((c) => c.key === collKey) || nonEmpty[0] || colls[0];
    const bar = el("div", { class: "toolbar" });
    colls.forEach((c) => bar.append(el("button", { class: c === active ? "primary" : "", text: `${c.label} (${c.items.length})`,
      onclick: () => ctx.go("records/" + c.key) })));
    root.append(bar);
    if (!active) return root.append(el("div", { class: "pad muted", text: "No data." }));
    if (recId) {
      const rec = active.items.find((r) => idOf(r) === recId) || active.items[+recId];
      return root.append(detail(ctx, active, rec));
    }
    const q = el("input", { class: "search", placeholder: `Search ${active.label.toLowerCase()}…`, "aria-label": "Search records" });
    bar.append(el("span", { class: "spacer" }), q);
    const wrap = el("div", { class: "scroll" });
    root.append(wrap);
    const cols = columnsFor(active.items, active.columns);
    const draw = () => {
      const s = q.value.toLowerCase();
      const t = el("table", { class: "grid" }, el("tr", {}, ...cols.map((c) => el("th", { text: c.replace(/_/g, " ") }))));
      active.items.forEach((r, i) => {
        if (s && !JSON.stringify(r).toLowerCase().includes(s)) return;
        t.append(el("tr", { class: "click", onclick: () => ctx.go(`records/${active.key}/${encodeURIComponent(idOf(r) || i)}`) },
          ...cols.map((c) => el("td", { text: fmt(r[c]) }))));
      });
      wrap.innerHTML = "";
      wrap.append(active.items.length ? t : el("div", { class: "pad muted", text: "No records." }));
    };
    q.addEventListener("input", draw);
    draw();
  }

  function detail(ctx, coll, rec) {
    const box = el("div", { class: "scroll pad" });
    if (!rec) return box.append(el("p", { class: "muted", text: "Record not found." })), box;
    const rid = idOf(rec);
    const acts = (ctx.spec.record_actions || {})[coll.key] || [];
    box.append(el("div", { class: "toolbar", style: { padding: "0 0 12px", border: 0, background: "transparent" } },
      el("button", { text: "← Back", onclick: () => ctx.go("records/" + coll.key) }),
      el("h3", { style: { margin: "0 8px" }, text: rec.name || rec.title || rec.subject || rid || coll.label }),
      ...acts.map((a) => el("button", { class: "primary", text: a.label || a.tool,
        onclick: () => ctx.openTool(a.tool, Object.fromEntries(Object.entries(a.prefill || {}).map(([k, v]) => [k, String(v).replace("{id}", rid)]))) }))));
    const kv = el("div", { class: "kv card" });
    for (const [k, v] of Object.entries(rec)) {
      kv.append(el("div", { class: "k", text: k.replace(/_/g, " ") }),
        el("div", { class: "v", text: typeof v === "object" && v !== null ? JSON.stringify(v, null, 1) : fmt(v) }));
    }
    box.append(kv);
    return box;
  }

  function toolGrid(root, ctx, kind) {
    const acts = ctx.spec.actions.filter((a) => a.kind === kind);
    const q = el("input", { class: "search", placeholder: kind === "write" ? "Find an action…" : "Find a search…", "aria-label": "Filter" });
    const out = el("div", { class: "pad", id: "search-result" });
    const grid = el("div", { class: "cards" });
    const draw = () => {
      grid.innerHTML = "";
      const s = q.value.toLowerCase();
      acts.filter((a) => !s || (a.title + " " + a.summary).toLowerCase().includes(s)).forEach((a) =>
        grid.append(el("div", { class: "card tool", tabindex: 0, role: "button",
          onclick: () => ctx.openTool(a.tool, null, kind === "read" ? (res) => showResult(out, a, res) : null),
          onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } },
          el("h4", { text: a.title }), el("p", { text: a.summary }))));
      if (!acts.length) grid.append(el("p", { class: "muted", text: kind === "write" ? "This app has no actions." : "This app has no searches." }));
    };
    q.addEventListener("input", draw);
    root.append(el("div", { class: "toolbar" }, q), el("div", { class: "scroll" }, out, el("div", { class: "pad" }, grid)));
    draw();
  }

  function showResult(out, action, res) {
    out.innerHTML = "";
    const r = res.result;
    const items = Array.isArray(r) ? r : r && typeof r === "object" ? (Object.values(r).find(Array.isArray) || null) : null;
    out.append(el("h4", { style: { margin: "0 0 8px" }, text: `Results: ${action.title}` }));
    if (items && items.length && typeof items[0] === "object") {
      const cols = columnsFor(items);
      const t = el("table", { class: "grid" }, el("tr", {}, ...cols.map((c) => el("th", { text: c }))));
      items.forEach((x) => t.append(el("tr", {}, ...cols.map((c) => el("td", { text: fmt(x[c]), title: fmt(x[c]) })))));
      out.append(t, el("details", {}, el("summary", { class: "muted", text: "Full response" }), el("div", { class: "result", text: JSON.stringify(r, null, 1) })));
    } else out.append(el("div", { class: "result", text: typeof r === "string" ? r : JSON.stringify(r, null, 1) }));
  }

  OS.view("generic", function (root, ctx) {
    const [tab, a, b] = (ctx.route || "records").split("/");
    const tabs = el("div", { class: "tabs" });
    [["records", "Records"], ["actions", "Actions"], ["search", "Search"]].forEach(([k, label]) =>
      tabs.append(el("div", { class: "tab" + (tab === k ? " active" : ""), text: label, role: "tab", tabindex: 0,
        onclick: () => ctx.go(k), onkeydown: (e) => { if (e.key === "Enter") ctx.go(k); } })));
    root.append(tabs);
    if (tab === "actions") toolGrid(root, ctx, "write");
    else if (tab === "search") toolGrid(root, ctx, "read");
    else records(root, ctx, a ? decodeURIComponent(a) : null, b ? decodeURIComponent(b) : null);
  });
  OS.generic = { records, detail, toolGrid, itemsOf, idOf, columnsFor, showResult };
})();

/* Treasury Library: search and read the U.S. Treasury Bulletin archive, then submit one answer. */
(function () {
  const { el } = OS;
  const UI = { year: null, issues: [], years: [], hits: null, doc: null, q: "", from: "", to: "", find: "", mark: null, recorded: null, msg: "", answer: "", scope: null, page: 1, more: false };
  const MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const call = async (tool, args) => {
    const r = await OS.act(tool, args, { quiet: true, refresh: false });
    if (!r.ok) UI.msg = (r.result && r.result.error) || "Request failed"; else UI.msg = "";
    return r.ok ? r.result : null;
  };
  const issueName = (f) => { const m = /(\d{4})_(\d{2})/.exec(f || ""); return m ? `${MONTHS[+m[2]]} ${m[1]}` : f; };

  function cells(line) { return line.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map((c) => c.trim()); }
  function renderDoc(doc) {
    const out = el("div", { class: "oq-text" });
    let table = null;
    for (const { n, text } of doc.lines) {
      const isRow = /^\s*\|/.test(text);
      if (!isRow) table = null;
      if (isRow) {
        if (/^\s*\|(\s*-+\s*\|)+\s*$/.test(text)) continue;
        if (!table) { table = el("table", { class: "oq-table" }); out.append(table); }
        const row = el("tr", { class: n === UI.mark ? "oq-mark" : "" }, el("td", { class: "oq-n", text: String(n) }));
        for (const c of cells(text)) row.append(el("td", { text: c === "nan" ? "" : c.replace(/Unnamed: \d+_level_\d+( > )?/g, "") }));
        table.append(row);
      } else if (text.trim()) {
        out.append(el("div", { class: "oq-line" + (n === UI.mark ? " oq-mark" : "") }, el("span", { class: "oq-n", text: String(n) }), el("span", { text })));
      }
    }
    return out;
  }

  OS.view("officeqa", function (root) {
    const paint = () => {
      root.replaceChildren();
      const q = el("input", { id: "oq-query", placeholder: "Search all issues", value: UI.q, class: "oq-q" });
      const from = el("input", { id: "oq-from", placeholder: "From year", value: UI.from, class: "oq-y" });
      const to = el("input", { id: "oq-to", placeholder: "To year", value: UI.to, class: "oq-y" });
      const runSearch = async () => {
        UI.q = q.value; UI.from = from.value; UI.to = to.value; UI.scope = null; UI.page = 1;
        const r = await call("officeqa_search", { query: UI.q, year_from: UI.from, year_to: UI.to, page: 1 });
        UI.hits = r ? r.hits : []; UI.more = !!(r && r.has_more); paint();
      };
      const answer = el("input", { id: "oq-answer", placeholder: "Final answer", value: UI.answer, class: "oq-a" });
      const submit = el("button", { class: "primary", id: "oq-submit", text: "Submit answer", onclick: async () => {
        UI.answer = answer.value;
        const r = await call("officeqa_submit_answer", { answer: UI.answer });
        if (r) UI.recorded = r.recorded; paint();
      } });
      root.append(el("div", { class: "oq-top" }, q, from, to, el("button", { id: "oq-search", text: "Search", onclick: runSearch }),
        el("span", { class: "oq-sp" }), answer, submit));
      root.append(el("div", { class: "oq-status", text: (UI.recorded ? `Recorded answer: ${UI.recorded}` : "No answer recorded yet") + (UI.msg ? `  |  ${UI.msg}` : "") }));

      const left = el("div", { class: "oq-left" });
      if (UI.hits) {
        left.append(el("div", { class: "oq-h" }, el("span", { text: UI.scope ? `Found in ${issueName(UI.scope)}` : `Results, page ${UI.page}` }),
          el("button", { class: "ghost", text: "Browse issues", onclick: () => { UI.hits = null; paint(); } })));
        if (!UI.hits.length) left.append(el("div", { class: "oq-hit", text: "No matches." }));
        for (const h of UI.hits) left.append(el("button", { class: "oq-hit", onclick: () => open(h.file, Math.max(0, h.line - 10), h.line) },
          el("b", { text: `${issueName(h.file)} line ${h.line}` }), el("div", { text: h.text })));
        const turn = async (d) => {
          UI.page += d;
          const r = await call("officeqa_search", UI.scope ? { query: UI.find, file: UI.scope, page: UI.page } : { query: UI.q, year_from: UI.from, year_to: UI.to, page: UI.page });
          UI.hits = r ? r.hits : []; UI.more = !!(r && r.has_more); paint();
        };
        left.append(el("div", { class: "oq-pg" }, el("button", { text: "Previous results", disabled: UI.page <= 1, onclick: () => turn(-1) }),
          el("button", { text: "More results", disabled: !UI.more, onclick: () => turn(1) })));
      } else {
        left.append(el("div", { class: "oq-h", text: UI.year ? `Issues in ${UI.year}` : "Choose a year" }));
        if (UI.year) {
          left.append(el("button", { class: "ghost", text: "All years", onclick: () => { UI.year = null; paint(); } }));
          for (const d of UI.issues) left.append(el("button", { class: "oq-hit", text: `${MONTHS[d.month]} ${UI.year}`, onclick: () => open(d.file, 0, null) }));
        } else {
          const grid = el("div", { class: "oq-years" });
          for (const y of UI.years) grid.append(el("button", { text: String(y), onclick: async () => {
            const r = await call("officeqa_list_issues", { year: y });
            if (r) { UI.year = y; UI.issues = r.issues; } paint();
          } }));
          left.append(grid);
        }
      }

      const right = el("div", { class: "oq-right", id: "oq-doc" });
      if (UI.doc) {
        const d = UI.doc, find = el("input", { id: "oq-find", placeholder: "Find in this issue", value: UI.find, class: "oq-q" });
        const lineBox = el("input", { id: "oq-line", placeholder: "Line", class: "oq-y" });
        right.append(el("div", { class: "oq-h" }, el("b", { text: `Treasury Bulletin, ${issueName(d.file)}` }),
          el("span", { text: `lines ${d.start}-${Math.min(d.total, d.start + d.page_lines) - 1} of ${d.total}` }),
          el("button", { text: "Previous", disabled: d.start <= 0, onclick: () => open(d.file, Math.max(0, d.start - d.page_lines), null) }),
          el("button", { text: "Next", disabled: d.start + d.page_lines >= d.total, onclick: () => open(d.file, d.start + d.page_lines, null) }),
          lineBox, el("button", { text: "Go", onclick: () => open(d.file, +lineBox.value || 0, +lineBox.value || null) }),
          find, el("button", { text: "Find", onclick: async () => {
            UI.find = find.value; UI.scope = d.file; UI.page = 1;
            const r = await call("officeqa_search", { query: UI.find, file: d.file, page: 1 });
            UI.hits = r ? r.hits : []; UI.more = !!(r && r.has_more); paint();
          } })));
        right.append(renderDoc(d));
      } else right.append(el("div", { class: "empty", text: "Open an issue from the search results or the year list." }));
      root.append(el("div", { class: "oq-body" }, left, right));
    };
    const open = async (file, start, mark) => {
      const r = await call("officeqa_read", { file, start });
      if (r) { UI.doc = r; UI.mark = mark; } paint();
      const pane = document.getElementById("oq-doc"); if (pane) pane.scrollTop = 0;
    };
    UI.years = (OS.state.officeqa || {}).years || [];
    paint();
  });
})();

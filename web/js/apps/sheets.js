/* Sheets (google_sheets): spreadsheet list, worksheet tabs, editable grid.
   Click a cell to select it. Type (or press Enter / F2 / double-click) to edit.
   Enter or Tab or clicking another cell saves; Escape cancels. Every save is a real
   google_sheets_* tool call through OS.act, so it is graded and provenance-checked. */
(function () {
  const { el, fmt } = OS;
  const S = { sel: null, editing: null, filter: "", focusGrid: false };   // survives re-renders

  const colName = (i) => { let s = ""; i += 1; while (i > 0) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; };
  const rowKey = (r) => String(r.row_id);
  function sortRows(rows) {
    return rows.slice().sort((a, b) => {
      const ai = typeof a.row_id === "number", bi = typeof b.row_id === "number";
      if (ai && bi) return a.row_id - b.row_id;
      if (ai) return -1; if (bi) return 1;
      return String(a.row_id).localeCompare(String(b.row_id));
    });
  }
  function headersFor(ws, rows) {
    const h = (ws.headers || []).slice();
    for (const r of rows) for (const k of Object.keys(r.cells || {})) if (!h.includes(k)) h.push(k);
    return h;
  }
  function nextRowId(rows) {
    const ints = rows.map((r) => r.row_id).filter((x) => typeof x === "number");
    return Math.max(1, ...ints) + 1;
  }

  function listPage(root, ctx) {
    const st = ctx.state;
    const bar = el("div", { class: "toolbar" },
      el("strong", { text: "Spreadsheets" }), el("span", { class: "spacer" }),
      el("button", { class: "primary", text: "+ New spreadsheet", onclick: () => ctx.openTool("google_sheets_create_spreadsheet") }),
      el("button", { text: "Find rows…", onclick: () => findRows(ctx, {}) }),
      el("button", { text: "More actions", onclick: () => ctx.go("more") }));
    const t = el("table", { class: "grid" }, el("tr", {}, ...["Title", "Spreadsheet ID", "Worksheets", "Rows"].map((h) => el("th", { text: h }))));
    for (const ss of st.spreadsheets || []) {
      const wss = (st.worksheets || []).filter((w) => w.spreadsheet_id === ss.id);
      const nrows = (st.rows || []).filter((r) => r.spreadsheet_id === ss.id).length;
      t.append(el("tr", { class: "click", onclick: () => ctx.go(`ss/${encodeURIComponent(ss.id)}`) },
        el("td", {}, el("span", { class: "sh-icon", text: "▦" }), " ", ss.title), el("td", { class: "muted", text: ss.id }),
        el("td", { text: wss.map((w) => w.title).join(", ") }), el("td", { text: nrows })));
    }
    root.append(bar, el("div", { class: "scroll" }, (st.spreadsheets || []).length ? t : el("div", { class: "pad muted", text: "No spreadsheets yet." })));
  }

  function findRows(ctx, prefill) {
    const out = el("div");
    ctx.openTool("google_sheets_find_many_rows", prefill, (res) => {
      OS.generic.showResult(out, { title: "Find rows" }, res);
      OS.modal("Matching rows", out, [{ label: "Close", onclick: (c) => c() }]);
    });
  }

  function sheetPage(root, ctx, ssId, wsId) {
    const st = ctx.state;
    const ss = (st.spreadsheets || []).find((s) => s.id === ssId);
    if (!ss) { root.append(el("div", { class: "pad muted", text: "Spreadsheet not found." })); return; }
    const wss = (st.worksheets || []).filter((w) => w.spreadsheet_id === ss.id);
    const ws = wss.find((w) => w.id === wsId) || wss[0];

    // ----- toolbar -----
    const ssDD = OS.dropdown((st.spreadsheets || []).map((s) => ({ value: s.id, label: s.title })), ss.id, (v) => ctx.go(`ss/${encodeURIComponent(v)}`));
    ssDD.classList.add("sh-ssdd");
    const filter = el("input", { class: "search", placeholder: "Filter rows…", "aria-label": "Filter rows", value: S.filter });
    const bar = el("div", { class: "toolbar" },
      el("button", { text: "← All spreadsheets", onclick: () => ctx.go("list") }), ssDD,
      el("span", { class: "spacer" }), filter);
    root.append(bar);
    if (!ws) {
      root.append(el("div", { class: "pad" }, el("p", { class: "muted", text: "This spreadsheet has no worksheets." }),
        el("button", { class: "primary", text: "+ Add worksheet", onclick: () => addWorksheet(ctx, ss) })));
      return;
    }
    const rows = sortRows((st.rows || []).filter((r) => r.spreadsheet_id === ss.id && r.worksheet_id === ws.id));
    const headers = headersFor(ws, rows);
    if (!headers.length) headers.push("A");
    const isSel = S.sel && S.sel.ss === ss.id && S.sel.ws === ws.id;

    const withRow = (fn) => {
      const r = S.sel && S.sel.ss === ss.id && S.sel.ws === ws.id ? rows.find((x) => rowKey(x) === S.sel.row) : null;
      if (!r) return OS.toast("Select a cell in the row first", true);
      fn(r);
    };
    const actBar = el("div", { class: "toolbar sh-actions" },
      el("button", { text: "+ Add row", onclick: () => addRowForm(ctx, ss, ws, headers) }),
      el("button", { text: "Read row", title: "Read every column of the selected row without editing",
        onclick: () => withRow((r) => readRow(r)) }),
      el("button", { text: "Read sheet", title: "Read all rows and columns without editing or selecting a cell",
        onclick: () => readSheet() }),
      el("button", { class: "sh-rowbtn", text: "Clear row", title: "Clear the contents of the selected row",
        onclick: () => withRow((r) => confirmRow(ctx, ss, ws, r, "google_sheets_delete_row", "Clear")) }),
      el("button", { class: "danger sh-rowbtn", text: "Delete row", title: "Delete the selected row",
        onclick: () => withRow((r) => confirmRow(ctx, ss, ws, r, "google_sheets_delete_spreadsheet_row", "Delete")) }),
      el("button", { text: "Find rows…", onclick: () => findRows(ctx, { spreadsheet: ss.id, worksheet: ws.id }) }),
      el("button", { text: "More actions", onclick: () => ctx.go("more") }),
      el("span", { class: "spacer" }),
      el("span", { class: "muted", text: `${ss.id} · ${ws.id}` }));
    root.append(actBar);

    // ----- formula bar -----
    const ref = el("div", { class: "sh-ref", text: "" });
    const fx = el("input", { class: "sh-fx", "aria-label": "Cell value", placeholder: "Select a cell" });
    root.append(el("div", { class: "sh-fxbar" }, ref, el("span", { class: "sh-fxlabel", text: "fx" }), fx));

    // ----- grid -----
    const gridWrap = el("div", { class: "scroll sh-wrap" });
    const grid = el("table", { class: "sh-grid", tabindex: 0 });
    const head = el("tr", {}, el("th", { class: "sh-corner" }), ...headers.map((_, i) => el("th", { class: "sh-col", text: colName(i) })));
    grid.append(head);
    grid.append(el("tr", { class: "sh-hdr" }, el("th", { class: "sh-rn", text: "1" }),
      ...headers.map((h) => el("td", { class: "sh-hcell", text: h, title: "Header row" }))));

    const q = S.filter.toLowerCase();
    const shown = rows.filter((r) => !q || JSON.stringify(r.cells || {}).toLowerCase().includes(q));
    function readSheet() {
      if (S.editing) return OS.toast("Finish or cancel the cell edit before reading the sheet", true);
      const body = el("div", { class: "sh-sheet-reader" },
        el("p", { class: "muted", text: `${ss.title} / ${ws.title} · All ${rows.length} rows · ${headers.length} columns` }));
      if (!rows.length) body.append(el("p", { text: "This worksheet has no rows." }));
      else {
        const table = el("table", { class: "sh-full-table" },
          el("thead", {}, el("tr", {}, el("th", { text: "Row" }), ...headers.map((h) => el("th", { text: h })))));
        const tbody = el("tbody");
        for (const row of rows) tbody.append(el("tr", {}, el("th", { scope: "row", text: rowKey(row) }),
          ...headers.map((h) => el("td", { text: fmt((row.cells || {})[h]) || "(empty)" }))));
        table.append(tbody); body.append(table);
      }
      OS.modal(`Read sheet — ${ws.title}`, body, [{ label: "Close", onclick: (close) => close() }], { wide: true });
    }
    function readRow(row) {
      if (S.editing) return OS.toast("Finish or cancel the cell edit before reading the row", true);
      S.sel = { ss: ss.id, ws: ws.id, row: rowKey(row), col: S.sel && headers.includes(S.sel.col) ? S.sel.col : headers[0] };
      paintSel();
      const index = shown.indexOf(row);
      const body = el("div", { class: "sh-reader" },
        el("p", { class: "muted", text: `${ss.title} / ${ws.title} / Row ${rowKey(row)} · ${headers.length} columns` }));
      const fields = el("dl", { class: "read-fields" });
      for (const header of headers) fields.append(el("dt", { text: header }),
        el("dd", { text: fmt((row.cells || {})[header]) || "(empty)" }));
      body.append(fields);
      const buttons = [];
      if (index > 0) buttons.push({ label: "Previous row", onclick: () => readRow(shown[index - 1]) });
      if (index >= 0 && index + 1 < shown.length) buttons.push({ label: "Next row", onclick: () => readRow(shown[index + 1]) });
      buttons.push({ label: "Close", onclick: (close) => close() });
      OS.modal(`Read row ${rowKey(row)}`, body, buttons);
    }
    const newId = nextRowId(rows);
    const cellEls = {};
    function cellTd(rk, c, val, isNew) {
      const td = el("td", { class: "sh-cell" + (isNew ? " sh-new" : ""), "data-row": rk, "data-col": c, title: isNew ? "Type here to add a new row" : "" });
      td.textContent = fmt(val);
      cellEls[rk + "\u0001" + c] = td;
      td.addEventListener("mousedown", (e) => { e.preventDefault(); select(rk, c, isNew); });
      td.addEventListener("dblclick", () => startEdit(null));
      return td;
    }
    for (const r of shown) {
      const rk = rowKey(r);
      const tr = el("tr", { class: r.text_format_bold ? "sh-bold" : "" },
        el("th", { class: "sh-rn", text: rk, title: `Row ${rk}`, onmousedown: (e) => { e.preventDefault(); select(rk, headers[0], false); } }));
      for (const c of headers) tr.append(cellTd(rk, c, (r.cells || {})[c], false));
      grid.append(tr);
    }
    const NEW = "new:" + newId;
    const ntr = el("tr", { class: "sh-newrow" }, el("th", { class: "sh-rn muted", text: String(newId) }));
    for (const c of headers) ntr.append(cellTd(NEW, c, "", true));
    grid.append(ntr);
    gridWrap.append(grid);
    root.append(gridWrap);

    // ----- worksheet tabs -----
    const tabs = el("div", { class: "sh-tabs" });
    for (const w of wss) tabs.append(el("div", { class: "sh-tab" + (w.id === ws.id ? " active" : ""), text: w.title, role: "tab",
      onclick: () => { S.sel = null; ctx.go(`ss/${encodeURIComponent(ss.id)}/${encodeURIComponent(w.id)}`); } }));
    tabs.append(el("div", { class: "sh-tab sh-add", text: "+", title: "Add worksheet", onclick: () => addWorksheet(ctx, ss) }));
    root.append(tabs);

    // ----- selection & editing -----
    function rowOf(rk) { return rows.find((r) => rowKey(r) === rk); }
    function valueOf(rk, c) { const r = rowOf(rk); return r ? fmt((r.cells || {})[c]) : ""; }
    function paintSel() {
      grid.querySelectorAll(".sh-on").forEach((n) => n.classList.remove("sh-on"));
      grid.querySelectorAll("tr.sh-selrow").forEach((n) => n.classList.remove("sh-selrow"));
      if (!S.sel || S.sel.ss !== ss.id || S.sel.ws !== ws.id) { ref.textContent = ""; fx.value = ""; return; }
      const td = cellEls[S.sel.row + "\u0001" + S.sel.col];
      if (td) { td.classList.add("sh-on"); td.parentElement.classList.add("sh-selrow"); td.scrollIntoView({ block: "nearest", inline: "nearest" }); }
      const ci = headers.indexOf(S.sel.col);
      const rn = S.sel.row.startsWith("new:") ? S.sel.row.slice(4) : S.sel.row;
      ref.textContent = `${colName(ci)}${rn}`;
      fx.value = S.sel.row.startsWith("new:") ? "" : valueOf(S.sel.row, S.sel.col);
    }
    async function select(rk, c, isNew) {
      if (S.editing) await commit(false, { row: rk, col: c });
      S.sel = { ss: ss.id, ws: ws.id, row: rk, col: c };
      S.focusGrid = true;
      paintSel();
      grid.focus({ preventScroll: true });
    }
    function startEdit(initial) {
      if (!S.sel) return;
      const td = cellEls[S.sel.row + "\u0001" + S.sel.col];
      if (!td || S.editing) return;
      const old = S.sel.row.startsWith("new:") ? "" : valueOf(S.sel.row, S.sel.col);
      const inp = el("input", { class: "sh-edit", "aria-label": "Edit cell", size: 1 });
      td.style.width = td.offsetWidth + "px"; td.style.maxWidth = td.offsetWidth + "px";
      inp.value = initial != null ? initial : old;
      td.textContent = ""; td.append(inp); td.classList.add("sh-editing");
      S.editing = { row: S.sel.row, col: S.sel.col, old, inp, td };
      inp.focus();
      inp.setSelectionRange(inp.value.length, inp.value.length);
      inp.addEventListener("keydown", async (e) => {
        if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); await commit(false, move(1, 0)); }
        else if (e.key === "Tab") { e.preventDefault(); e.stopPropagation(); await commit(false, move(0, e.shiftKey ? -1 : 1)); }
        else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }
        else fx.value = inp.value;
      });
      inp.addEventListener("input", () => (fx.value = inp.value));
    }
    function cancel() {
      if (!S.editing) return;
      const { td, old } = S.editing;
      S.editing = null; td.classList.remove("sh-editing"); td.textContent = old;
      grid.focus({ preventScroll: true });
    }
    function move(dr, dc) {
      if (!S.sel) return null;
      const keys = shown.map(rowKey).concat([NEW]);
      let ri = keys.indexOf(S.sel.row), ci = headers.indexOf(S.sel.col);
      ri = Math.max(0, Math.min(keys.length - 1, ri + dr)); ci = Math.max(0, Math.min(headers.length - 1, ci + dc));
      return { row: keys[ri], col: headers[ci] };
    }
    async function commit(fromFx, next) {
      const ed = S.editing;
      let rk, c, value, old;
      if (fromFx) { if (!S.sel) return; rk = S.sel.row; c = S.sel.col; value = fx.value; old = rk.startsWith("new:") ? "" : valueOf(rk, c); }
      else { if (!ed) return; rk = ed.row; c = ed.col; value = ed.inp.value; old = ed.old; S.editing = null; }
      if (next) S.sel = { ss: ss.id, ws: ws.id, row: next.row, col: next.col };
      S.focusGrid = true;
      if (value === old) { if (ed) { ed.td.classList.remove("sh-editing"); ed.td.textContent = old; } paintSel(); grid.focus({ preventScroll: true }); return; }
      let res;
      if (rk.startsWith("new:")) {
        res = await OS.act("google_sheets_add_row", { spreadsheet: ss.id, worksheet: ws.id, cells: { [c]: value } }, { success: "Saved: new row added" });
        const nr = res.ok && res.result && res.result.row;
        if (nr && next && next.row === rk && next.col !== c) S.sel = { ss: ss.id, ws: ws.id, row: String(nr.row_id), col: next.col };
        else if (nr && next && next.row === rk) S.sel = { ss: ss.id, ws: ws.id, row: "new:" + (Number(nr.row_id) + 1), col: next.col };
      } else {
        const r = rowOf(rk);
        res = await OS.act("google_sheets_update_row", { spreadsheet: ss.id, worksheet: ws.id, row: rk, cells: { [c]: value },
          text_format_bold: !!(r && r.text_format_bold), text_format_italic: !!(r && r.text_format_italic),
          text_format_strikethrough: !!(r && r.text_format_strikethrough) }, { success: `Saved ${colName(headers.indexOf(c))}${rk}` });
      }
      if (!res.ok && ed) { ed.td.classList.remove("sh-editing"); ed.td.textContent = old; }
    }

    grid.addEventListener("keydown", (e) => {
      if (S.editing || !S.sel || e.target !== grid) return;
      const k = e.key;
      const nav = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[k];
      if (nav) { e.preventDefault(); const n = move(...nav); S.sel = { ss: ss.id, ws: ws.id, row: n.row, col: n.col }; paintSel(); }
      else if (k === "Tab") { e.preventDefault(); const n = move(0, e.shiftKey ? -1 : 1); S.sel = { ss: ss.id, ws: ws.id, row: n.row, col: n.col }; paintSel(); }
      else if (k === "Enter" || k === "F2") { e.preventDefault(); startEdit(null); }
      else if (k === "Delete" || k === "Backspace") { e.preventDefault(); startEdit(""); }
      else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); startEdit(k); }
    });
    fx.addEventListener("keydown", async (e) => {
      if (e.key === "Enter") { e.preventDefault(); await commit(true, move(1, 0)); }
      else if (e.key === "Escape") { e.preventDefault(); paintSel(); grid.focus(); }
    });
    filter.addEventListener("input", () => { S.filter = filter.value; clearTimeout(filter._t); filter._t = setTimeout(() => { OS.rerender(); setTimeout(() => { const f = document.querySelector(".toolbar .search"); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }, 0); }, 250); });

    paintSel();
    if (S.focusGrid && isSel) setTimeout(() => grid.focus({ preventScroll: true }), 0);
  }

  function addRowForm(ctx, ss, ws, headers) {
    const action = { tool: "google_sheets_add_row", title: "Add row", kind: "write",
      fields: headers.map((h) => ({ name: h, label: h, type: "string", required: false })) };
    let close;
    const run = async (vals) => {
      if (!Object.keys(vals).length) return OS.toast("Fill at least one cell", true);
      const r = await OS.act("google_sheets_add_row", { spreadsheet: ss.id, worksheet: ws.id, cells: vals }, { success: "Saved: row added" });
      if (r.ok) close();
    };
    const form = OS.formFor(action, null, run);
    close = OS.modal(`Add row to ${ws.title}`, form, [{ label: "Cancel", onclick: (c) => c() }, { label: "Add row", cls: "primary", onclick: () => run(form.values()) }]);
  }
  function confirmRow(ctx, ss, ws, r, tool, verb) {
    const preview = Object.entries(r.cells || {}).map(([k, v]) => `${k}: ${fmt(v)}`).join("\n");
    OS.modal(`${verb} row ${r.row_id}?`, el("div", { class: "instr", text: preview || "(empty row)" }), [
      { label: "Cancel", onclick: (c) => c() },
      { label: verb, cls: "primary", onclick: async (c) => {
        const args = tool === "google_sheets_delete_row" ? { spreadsheet: ss.id, worksheet: ws.id, row: String(r.row_id) } : { spreadsheet: ss.id, worksheet: ws.id, rows: String(r.row_id) };
        S.sel = null;
        const res = await OS.act(tool, args, { success: `Saved: row ${r.row_id} ${verb === "Delete" ? "deleted" : "cleared"}` });
        if (res.ok) c();
      } }]);
  }
  function addWorksheet(ctx, ss) {
    ctx.openTool("google_sheets_create_worksheet", { spreadsheet: ss.id });
  }

  OS.view("sheets", function (root, ctx) {
    const parts = (ctx.route || "").split("/").map(decodeURIComponent);
    if (parts[0] === "more") {
      root.append(el("div", { class: "toolbar" }, el("button", { text: "← Back to spreadsheets", onclick: () => ctx.go("list") }), el("strong", { text: "All Sheets actions" })));
      OS.generic.toolGrid(root, ctx, "write");
      return;
    }
    const sss = ctx.state.spreadsheets || [];
    if (parts[0] === "ss") return sheetPage(root, ctx, parts[1], parts[2]);
    if (parts[0] === "list") return listPage(root, ctx);
    if (!parts[0] && sss.length === 1) return sheetPage(root, ctx, sss[0].id, null);
    listPage(root, ctx);
  });
})();

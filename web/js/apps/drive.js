/* Drive (google_drive). AutomationBench keeps Drive as an action log: seeded files are
   "find_multiple_files" records, folders are "folder" records, and moves/shares are
   "move_file"/"share_file" records. This view rebuilds a normal Drive from that log:
   a folder tree, a file list, and a details pane with Move and Share. Spreadsheets in
   the Sheets app also appear as Drive files, as they do in the real product. */
(function () {
  const { el, fmt } = OS;
  const UI = { sel: null, q: "" };

  function recs(st, key) { return ((st.actions || {})[key] || []).map((r) => Object.assign({ _rid: r.id, _at: r.created_at }, r.params || {})); }

  function model(st) {
    const folders = new Map();   // id -> {id, name, parent}
    const addFolder = (id, name, parent, extra) => {
      if (!id) return;
      const f = folders.get(id) || { id, name: name || id, parent: parent || null };
      if (name) f.name = name;
      if (parent) f.parent = parent;
      folders.set(id, Object.assign(f, extra || {}));
    };
    for (const f of st.folders || []) addFolder(f.id || f.folder_id, f.name || f.title, f.parent || f.parent_id);
    for (const r of recs(st, "folder")) {
      const seeded = !String(r._rid).startsWith("google_drive_");
      if (seeded) addFolder(r.folder || r._rid, r.name || r.title, r.parent);
      else addFolder(r._rid, r.name || r.title, r.folder, { created: true, _at: r._at });
    }
    const files = new Map();
    const addFile = (f) => {
      const id = f.file || f.file_id || f.id || f._rid;
      if (!id) return;
      files.set(id, Object.assign({}, files.get(id) || {}, f, { _fid: id }));
    };
    for (const f of st.files || []) addFile(Object.assign({}, f, { file: f.id || f.file_id }));
    for (const r of recs(st, "find_multiple_files")) addFile(r);
    const sheets = (OS.state.google_sheets || {}).spreadsheets || [];
    for (const ss of sheets) if (!files.has(ss.id)) files.set(ss.id, { _fid: ss.id, title: ss.title, mimeType: "application/vnd.google-apps.spreadsheet", _sheet: true });
    // moves: last one wins
    const moves = recs(st, "move_file");
    for (const m of moves) { const f = files.get(m.file); if (f) { f._moved = m.folder; f._movedAt = m._at; } }
    const shares = recs(st, "share_file");
    for (const f of files.values()) {
      f._folder = f._moved || f.folder || f.folder_id || null;
      f._shares = shares.filter((s) => s.file_id === f._fid);
      if (f._folder && !folders.has(f._folder)) addFolder(f._folder, null, null, { virtual: true });
    }
    return { folders, files, moves, shares };
  }

  function typeOf(f) {
    const mt = f.mimeType || f.mime_type || "";
    if (f._sheet || mt.includes("spreadsheet")) return ["Spreadsheet", "▦", "dr-sheet"];
    if (mt.includes("presentation")) return ["Slides", "▭", "dr-slides"];
    if (mt.includes("pdf") || /\.pdf$/i.test(f.title || "")) return ["PDF", "▤", "dr-pdf"];
    if (mt.startsWith("image/")) return ["Image", "▣", "dr-img"];
    return ["Document", "▤", "dr-doc"];
  }
  const ownerOf = (f) => f.created_by || f.owner || (Array.isArray(f.ownerNames) ? f.ownerNames.join(", ") : f.ownerNames) || "me";
  const modOf = (f) => f.modifiedDate || f.modified || f.modified_time || f._movedAt || f.createdDate || f._at;

  function folderPath(m, id) {
    const out = [];
    let cur = id, guard = 0;
    while (cur && m.folders.get(cur) && guard++ < 20) { out.unshift(m.folders.get(cur)); cur = m.folders.get(cur).parent; }
    return out;
  }

  function moveDialog(m, f) {
    const opts = [...m.folders.values()].map((x) => ({ value: x.id, label: `${x.name}${x.name !== x.id ? "  (" + x.id + ")" : ""}` }));
    const typed = el("input", { type: "text", placeholder: "e.g. fld_archive", "aria-label": "Folder ID" });
    const dd = OS.dropdown(opts, null, (v) => { typed.value = v; }, opts.length ? "Choose a folder…" : "No folders yet");
    const body = el("div", { class: "form dr-move" },
      el("p", {}, "Move ", el("strong", { text: f.title || f._fid }), " (", el("span", { class: "muted", text: f._fid }), ")"),
      el("div", { class: "row" }, el("label", { text: "Destination folder ID" }), typed,
        el("div", { class: "help", text: "Type the folder ID, or pick a known folder below." })),
      el("div", { class: "row" }, el("label", { text: "Known folders" }), dd));
    const run = async (close) => {
      const dest = (typed.value || "").trim() || dd.getValue();
      if (!dest) return OS.toast("Enter or choose a destination folder", true);
      const res = await OS.act("google_drive_move_file", { file: f._fid, folder: dest }, { success: `Moved to ${m.folders.get(dest) ? m.folders.get(dest).name : dest}` });
      if (res.ok) close();
    };
    typed.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); run(closeFn); } });
    let closeFn = () => {};
    closeFn = OS.modal("Move file", body, [{ label: "Cancel", onclick: (c) => c() }, { label: "Move", cls: "primary", onclick: run }]);
  }

  function searchDialog(ctx) {
    const out = el("div");
    ctx.openTool("google_drive_find_multiple_files", UI.q ? { title: UI.q } : null, (res) => {
      OS.generic.showResult(out, { title: "Drive search" }, res);
      OS.modal("Search results", out, [{ label: "Close", onclick: (c) => c() }]);
    });
  }

  OS.view("drive", function (root, ctx) {
    const parts = (ctx.route || "").split("/").map(decodeURIComponent);
    if (parts[0] === "more") {
      root.append(el("div", { class: "toolbar" }, el("button", { text: "← Back to Drive", onclick: () => ctx.go("") }), el("strong", { text: "All Drive actions" })));
      OS.generic.toolGrid(root, ctx, "write");
      return;
    }
    const m = model(ctx.state);
    const cur = parts[0] === "folder" ? parts[1] : null;          // null = My Drive (everything)

    // ----- toolbar -----
    const q = el("input", { class: "search", placeholder: "Search in Drive", "aria-label": "Search in Drive", value: UI.q });
    const bar = el("div", { class: "toolbar" },
      el("button", { class: "primary", text: "+ New folder", onclick: () => ctx.openTool("google_drive_folder", cur ? { folder: cur } : null) }),
      el("button", { text: "Search…", onclick: () => searchDialog(ctx) }),
      el("button", { text: "More actions", onclick: () => ctx.go("more") }),
      el("span", { class: "spacer" }), q);
    root.append(bar);

    // ----- folder tree -----
    const tree = el("div", { class: "dr-tree" });
    const node = (label, icon, route, active, depth, title) => el("div", { class: "dr-node" + (active ? " active" : ""), style: { paddingLeft: 12 + depth * 16 + "px" }, title: title || label,
      role: "treeitem", tabindex: 0, onclick: () => { UI.sel = null; ctx.go(route); }, onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } },
      el("span", { class: "dr-ic", text: icon }), el("span", { text: label }));
    tree.append(node("My Drive", "▲", "", cur == null, 0));
    const kids = (pid) => [...m.folders.values()].filter((f) => (f.parent || null) === pid && f.id !== pid).sort((a, b) => a.name.localeCompare(b.name));
    const seen = new Set();
    const walk = (pid, depth) => { for (const f of kids(pid)) { if (seen.has(f.id)) continue; seen.add(f.id); tree.append(node(f.name, "📁", "folder/" + encodeURIComponent(f.id), cur === f.id, depth, f.id)); walk(f.id, depth + 1); } };
    walk(null, 1);
    for (const f of m.folders.values()) if (!seen.has(f.id)) { seen.add(f.id); tree.append(node(f.name, "📁", "folder/" + encodeURIComponent(f.id), cur === f.id, 1, f.id)); }
    const shareCount = m.shares.length;
    if (shareCount) tree.append(el("div", { class: "dr-note muted", text: `${shareCount} sharing change${shareCount > 1 ? "s" : ""}` }));

    // ----- file list -----
    const s = UI.q.toLowerCase();
    let list = [...m.files.values()];
    if (cur) list = list.filter((f) => f._folder === cur);
    if (s) list = list.filter((f) => JSON.stringify(f).toLowerCase().includes(s));
    list.sort((a, b) => String(a.title || a._fid).localeCompare(String(b.title || b._fid)));
    const subfolders = cur != null ? kids(cur) : [];

    const center = el("div", { class: "dr-center" });
    const crumbs = el("div", { class: "dr-crumbs" }, el("a", { href: "#/" + ctx.app, text: "My Drive" }));
    if (cur) for (const f of folderPath(m, cur)) crumbs.append(" › ", el("a", { href: "#/" + ctx.app + "/folder/" + encodeURIComponent(f.id), text: f.name }));
    center.append(crumbs);
    const t = el("table", { class: "grid dr-files" }, el("tr", {}, ...["Name", "Type", "Owner", "Last modified", "Location"].map((h) => el("th", { text: h }))));
    for (const f of subfolders) t.append(el("tr", { class: "click", ondblclick: () => ctx.go("folder/" + encodeURIComponent(f.id)), onclick: () => ctx.go("folder/" + encodeURIComponent(f.id)) },
      el("td", {}, el("span", { class: "dr-ic", text: "📁" }), " ", f.name), el("td", { text: "Folder" }), el("td", { text: "me" }), el("td", { text: OS.date(f._at) }), el("td", { class: "muted", text: f.id })));
    for (const f of list) {
      const [tname, ic, cls] = typeOf(f);
      const loc = f._folder ? (m.folders.get(f._folder) || {}).name || f._folder : "My Drive";
      t.append(el("tr", { class: "click" + (UI.sel === f._fid ? " dr-sel" : ""), "data-file": f._fid, onclick: () => { UI.sel = f._fid; OS.rerender(); } },
        el("td", {}, el("span", { class: "dr-ic " + cls, text: ic }), " ", f.title || f.name || f._fid),
        el("td", { text: tname }), el("td", { text: ownerOf(f) }), el("td", { text: OS.date(modOf(f)) }), el("td", { text: loc })));
    }
    center.append(list.length || subfolders.length ? t : el("div", { class: "pad muted", text: s ? "No files match your search." : "This folder is empty." }));

    // ----- details pane -----
    const det = el("div", { class: "dr-detail" });
    const f = UI.sel && m.files.get(UI.sel);
    if (!f) det.append(el("div", { class: "muted pad", text: "Select a file to see its details." }));
    else {
      const [tname, ic, cls] = typeOf(f);
      det.append(el("div", { class: "dr-dhead" }, el("span", { class: "dr-ic big " + cls, text: ic }), el("h3", { text: f.title || f._fid })));
      det.append(el("div", { class: "dr-dbtns" },
        el("button", { class: "primary", text: "Move…", onclick: () => moveDialog(m, f) }),
        el("button", { text: "Share…", onclick: () => ctx.openTool("google_drive_share_file", { file_id: f._fid }) }),
        f._sheet && OS.specs.google_sheets ? el("button", { text: "Open in Sheets", onclick: () => { location.hash = "#/google_sheets/ss/" + encodeURIComponent(f._fid); } }) : null));
      const kv = el("div", { class: "kv dr-kv" });
      const row = (k, v) => { if (v != null && v !== "") kv.append(el("div", { class: "k", text: k }), el("div", { class: "v", text: v })); };
      row("File ID", f._fid); row("Type", tname); row("Owner", ownerOf(f));
      row("Location", f._folder ? `${(m.folders.get(f._folder) || {}).name || f._folder} (${f._folder})` : "My Drive");
      if (f._moved) row("Moved", `${f.folder || "?"} → ${f._moved}`);
      row("Modified", OS.date(modOf(f)));
      row("Description", f.description);
      if (f.content) row("Content", f.content);
      const skip = new Set(["_rid", "_at", "_fid", "_folder", "_moved", "_movedAt", "_shares", "_sheet", "title", "file", "folder", "created_by", "description", "content", "mimeType"]);
      for (const [k, v] of Object.entries(f)) if (!skip.has(k)) row(k.replace(/_/g, " "), fmt(v));
      if (f._shares.length) row("Shared", f._shares.map((x) => [x.permission, x.domain].filter(Boolean).join(" · ")).join("\n"));
      det.append(kv);
    }

    root.append(el("div", { class: "dr-body" }, el("div", { class: "dr-left" }, tree), el("div", { class: "dr-mid scroll" }, center), el("div", { class: "dr-right scroll" }, det)));
    q.addEventListener("input", () => { UI.q = q.value; clearTimeout(q._t); q._t = setTimeout(() => { OS.rerender(); setTimeout(() => { const n = document.querySelector('input[aria-label="Search in Drive"]'); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }, 0); }, 250); });
  });
})();

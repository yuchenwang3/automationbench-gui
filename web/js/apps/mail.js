/* Mail (gmail): folders, message list, reading pane, compose / reply / forward, labels.
   Every change goes through a real gmail_* tool via OS.act. */
(function () {
  const { el } = OS;
  const SYSTEM = { INBOX: "Inbox", STARRED: "Starred", SENT: "Sent", DRAFT: "Drafts", ALL: "All mail", SPAM: "Spam", TRASH: "Trash" };
  const HIDDEN = new Set(["UNREAD", "IMPORTANT", "CHAT", "STARRED", "INBOX", "SENT", "DRAFT", "SPAM", "TRASH"]);
  let query = "";

  const me = () => ((OS.boot.info && OS.boot.info.user) || "").toLowerCase();
  const labelsOf = (m) => (m.label_ids || []).map((x) => String(x));
  const has = (m, l) => labelsOf(m).some((x) => x.toUpperCase() === l);
  const starred = (m) => m.is_starred || has(m, "STARRED");
  const list = (v) => (Array.isArray(v) ? v : v ? String(v).split(",") : []).map((s) => String(s).trim()).filter(Boolean);
  function text(m) {
    if (m.body_plain) return m.body_plain;
    if (!m.body_html) return "";
    const d = new DOMParser().parseFromString(m.body_html.replace(/<br\s*\/?>/gi, "\n").replace(/<\/(p|div|li|tr|h\d)>/gi, "\n"), "text/html");
    return (d.body.textContent || "").replace(/\n{3,}/g, "\n\n").trim();
  }
  const snippet = (m) => (m.snippet || text(m)).replace(/\s+/g, " ").slice(0, 140);
  const dkey = (m) => { const n = OS.dateValue(m.date); return Number.isFinite(n) ? n : 0; };
  const sender = (m) => m.from_name || m.from_ || "(unknown)";

  function inFolder(m, f, st) {
    const trash = has(m, "TRASH");
    if (f === "TRASH") return trash;
    if (trash) return false;
    if (f === "ALL") return !has(m, "SPAM");
    if (f === "STARRED") return starred(m);
    if (f === "DRAFT") return has(m, "DRAFT") || (st.drafts || []).some((d) => d.message_id === m.id);
    return has(m, f.toUpperCase()) || labelsOf(m).includes(f);
  }
  function matches(m, q, attachments, labelName) {
    const hay = [m.id, m.thread_id, m.from_, m.from_name, list(m.to).join(" "), list(m.cc).join(" "), m.subject, text(m),
      labelsOf(m).map(labelName).join(" "), attachments.filter((a) => a.message_id === m.id).map((a) => a.filename).join(" ")].join(" \n ").toLowerCase();
    return q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => {
      const mm = w.match(/^(from|to|subject|label):(.+)$/);
      if (!mm) return hay.includes(w);
      const v = mm[2];
      if (mm[1] === "from") return ((m.from_ || "") + " " + (m.from_name || "")).toLowerCase().includes(v);
      if (mm[1] === "to") return (list(m.to).join(" ") + " " + list(m.cc).join(" ")).toLowerCase().includes(v);
      if (mm[1] === "subject") return (m.subject || "").toLowerCase().includes(v);
      return labelsOf(m).some((l) => l.toLowerCase().includes(v) || labelName(l).toLowerCase().includes(v));
    });
  }

  function compose(ctx, init) {
    init = init || {};
    const f = {};
    const mk = (name, label, val, area) => {
      const inp = area ? el("textarea", { id: "mail-" + name, name, style: { minHeight: "220px" } }) : el("input", { id: "mail-" + name, name, type: "text" });
      inp.value = val || "";
      f[name] = inp;
      return el("div", { class: "row" }, el("label", { for: "mail-" + name, text: label }), inp);
    };
    const form = el("form", { class: "form", autocomplete: "off" },
      mk("to", "To", init.to), mk("cc", "Cc", init.cc), mk("bcc", "Bcc", init.bcc), mk("subject", "Subject", init.subject), mk("body", "Message", init.body, true),
      el("div", { class: "help", text: "Separate addresses with commas. Ctrl+Enter sends." }));
    const vals = () => Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v.value.trim()]).filter(([, v]) => v));
    const send = async (close) => {
      const v = vals();
      let res;
      if (init.mode === "reply") {
        res = await OS.act("gmail_reply_to_email", Object.assign({ message_id: init.message_id, thread_id: init.thread_id }, v), { success: "Reply sent" });
      } else {
        if (!v.to) return OS.toast("Add at least one recipient", true);
        res = await OS.act("gmail_send_email", Object.assign({ subject: "", body: "" }, v), { success: "Message sent" });
      }
      if (res.ok) { close(); ctx.go("SENT"); }
    };
    const saveDraft = async (close) => {
      const v = vals();
      let res;
      if (init.mode === "reply" && init.thread_id) res = await OS.act("gmail_create_draft_reply", Object.assign({ thread_id: init.thread_id, body: v.body || "" }, v), { success: "Draft saved" });
      else {
        if (!v.to) return OS.toast("Add a recipient before saving the draft", true);
        res = await OS.act("gmail_create_draft", v, { success: "Draft saved" });
      }
      if (res.ok) close();
    };
    let closeFn;
    form.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(closeFn); }
      else if (e.key === "Enter" && e.target.tagName === "INPUT") {
        e.preventDefault();
        const ins = [...form.querySelectorAll("input,textarea")];
        const nx = ins[ins.indexOf(e.target) + 1]; if (nx) nx.focus();
      }
    });
    form.addEventListener("submit", (e) => e.preventDefault());
    closeFn = OS.modal(init.title || "New message", form, [
      { label: "Discard", onclick: (c) => c() },
      { label: "Save draft", onclick: (c) => saveDraft(c) },
      { label: "Send", cls: "primary", onclick: (c) => send(c) },
    ]);
    setTimeout(() => (init.focus ? f[init.focus] : f.to.value ? f.body : f.to).focus(), 40);
  }

  function quote(m) {
    return `\n\nOn ${OS.date(m.date)}, ${sender(m)}${m.from_name && m.from_ ? " <" + m.from_ + ">" : ""} wrote:\n` + text(m).split("\n").map((l) => "> " + l).join("\n");
  }

  OS.view("mail", function (root, ctx) {
    const st = ctx.state || {};
    const msgs = (st.messages || []).slice().sort((a, b) => dkey(b) - dkey(a));
    const atts = st.attachments || [];
    const labelState = st.labels || [];
    const labelName = (id) => { const l = labelState.find((x) => x.id === id || x.name === id); return l ? l.name : SYSTEM[id] || id; };
    const [folderRaw, openId] = (ctx.route || "INBOX").split("/");
    const folder = folderRaw || "INBOX";

    // ----- toolbar -----
    const search = el("input", { class: "search", id: "mail-search", placeholder: "Search mail (sender, subject, text, message or thread ID)", "aria-label": "Search mail", value: query });
    const bar = el("div", { class: "toolbar" },
      el("button", { class: "primary", text: "✎ Compose", onclick: () => compose(ctx) }),
      search,
      el("button", { text: "Search", onclick: () => { query = search.value.trim(); OS.rerender(); } }),
      query ? el("button", { text: "Clear search", onclick: () => { query = ""; OS.rerender(); } }) : null,
      el("span", { class: "spacer" }),
      el("button", { text: "More actions", onclick: () => moreActions(ctx) }));
    search.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); query = search.value.trim(); OS.rerender(); } });
    root.append(bar);

    // ----- folders -----
    const userLabels = new Map();
    labelState.filter((l) => l.label_type !== "system" && !SYSTEM[l.id] && !HIDDEN.has(String(l.id).toUpperCase())).forEach((l) => userLabels.set(l.id, l.name));
    msgs.forEach((m) => labelsOf(m).forEach((l) => { if (!HIDDEN.has(l.toUpperCase()) && !SYSTEM[l] && !/^CATEGORY_/.test(l) && !userLabels.has(l)) userLabels.set(l, labelName(l)); }));
    const fcol = el("div", { class: "mail-folders" });
    const fitem = (id, label) => {
      const n = msgs.filter((m) => inFolder(m, id, st));
      const unread = n.filter((m) => !m.is_read).length;
      return el("div", { class: "mail-folder" + (!query && folder === id ? " active" : ""), role: "link", tabindex: 0,
        onclick: () => { query = ""; ctx.go(id); }, onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } },
        el("span", { text: label }), el("span", { class: "muted", text: (id === "INBOX" ? unread : n.length) || "" }));
    };
    ["INBOX", "STARRED", "SENT", "DRAFT", "ALL", "SPAM", "TRASH"].forEach((id) => fcol.append(fitem(id, SYSTEM[id])));
    fcol.append(el("div", { class: "mail-folder-h" }, el("span", { text: "Labels" }),
      el("button", { class: "ghost mini", text: "+", title: "Create label", "aria-label": "Create label", onclick: () => ctx.openTool("gmail_create_label") })));
    [...userLabels].forEach(([id, name]) => fcol.append(fitem(id, name)));

    // ----- list -----
    const shown = query ? msgs.filter((m) => !has(m, "TRASH") && matches(m, query, atts, labelName)) : msgs.filter((m) => inFolder(m, folder, st));
    const lcol = el("div", { class: "mail-list" });
    lcol.append(el("div", { class: "mail-list-h", text: query ? `Search results for “${query}” (${shown.length})` : `${labelName(folder)} (${shown.length})` }));
    if (!shown.length) lcol.append(el("div", { class: "pad muted", text: query ? "No messages match your search." : "No messages here." }));
    shown.forEach((m) => {
      const hasAtt = m.has_attachments || (m.attachment_ids || []).length || atts.some((a) => a.message_id === m.id);
      lcol.append(el("div", { class: "mail-item" + (m.id === openId ? " sel" : "") + (m.is_read ? "" : " unread"), role: "link", tabindex: 0,
        onclick: () => ctx.go((folder) + "/" + encodeURIComponent(m.id)), onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } },
        el("div", { class: "mail-item-top" }, el("span", { class: "mail-from", text: (folder === "SENT" ? "To: " + list(m.to).join(", ") : sender(m)) }),
          el("span", { class: "muted mail-date", text: (starred(m) ? "★ " : "") + (hasAtt ? "📎 " : "") + OS.date(m.date, true) })),
        el("div", { class: "mail-subj", text: m.subject || "(no subject)" }),
        el("div", { class: "mail-snip muted", text: snippet(m) })));
    });

    // ----- reader -----
    const rcol = el("div", { class: "mail-reader" });
    const m = openId && msgs.find((x) => x.id === decodeURIComponent(openId));
    if (!m) rcol.append(el("div", { class: "empty pad muted", text: "Select a message to read it." }));
    else renderReader(rcol, ctx, m, msgs, atts, labelName, userLabels, folder);

    root.append(el("div", { class: "mail-grid" }, fcol, lcol, rcol));
  });

  function renderReader(rcol, ctx, m, msgs, atts, labelName, userLabels, folder) {
    const mine = me();
    const others = (arr) => arr.filter((a) => a && a.toLowerCase() !== mine && a.toLowerCase() !== "user@gmail.com");
    const replyTo = m.reply_to || m.from_;
    const sentByMe = has(m, "SENT");
    const replyBase = { mode: "reply", message_id: m.id, thread_id: m.thread_id, subject: /^re:/i.test(m.subject || "") ? m.subject : "Re: " + (m.subject || "") };
    const act = (tool, args, msg) => OS.act(tool, args, { success: msg });
    const actions = el("div", { class: "toolbar mail-actions" },
      el("button", { class: "primary", text: "↩ Reply", onclick: () => compose(ctx, Object.assign({}, replyBase, { title: "Reply", to: sentByMe ? list(m.to).join(", ") : replyTo, body: quote(m), focus: "body" })) }),
      el("button", { text: "↩↩ Reply all", onclick: () => compose(ctx, Object.assign({}, replyBase, { title: "Reply all",
        to: sentByMe ? list(m.to).join(", ") : replyTo, cc: others(list(m.to).concat(list(m.cc))).filter((a) => a !== replyTo).join(", "), body: quote(m), focus: "body" })) }),
      el("button", { text: "↪ Forward", onclick: () => compose(ctx, { title: "Forward", subject: "Fwd: " + (m.subject || ""),
        body: `\n\n---------- Forwarded message ----------\nFrom: ${sender(m)}${m.from_ ? " <" + m.from_ + ">" : ""}\nDate: ${OS.date(m.date)}\nSubject: ${m.subject || ""}\nTo: ${list(m.to).join(", ")}\n\n${text(m)}` }) }),
      el("button", { text: "Archive", onclick: () => act("gmail_archive_email", { message_id: m.id }, "Archived") }),
      has(m, "TRASH") ? null : el("button", { class: "danger", text: "Delete", onclick: () => act("gmail_trash_email", { message_id: m.id }, "Moved to Trash") }),
      starred(m) ? el("button", { text: "★ Unstar", onclick: () => act("gmail_remove_label_from_email", { message_id: m.id, label_ids: "STARRED" }, "Unstarred") })
        : el("button", { text: "☆ Star", onclick: () => act("gmail_star_messages", { message_ids: m.id }, "Starred") }),
      m.is_read ? el("button", { text: "Mark unread", onclick: () => act("gmail_mark_as_unread", { message_id: m.id }, "Marked unread") })
        : el("button", { text: "Mark read", onclick: () => act("gmail_mark_as_read", { message_id: m.id }, "Marked read") }),
      el("button", { text: "🏷 Label", onclick: () => labelDialog(m, userLabels) }));

    const chips = el("div", { class: "mail-chips" }, ...labelsOf(m).filter((l) => !["UNREAD"].includes(l.toUpperCase())).map((l) =>
      el("span", { class: "pill" }, labelName(l), el("button", { class: "ghost mini", text: "×", title: "Remove label " + labelName(l), "aria-label": "Remove label " + labelName(l),
        onclick: () => act("gmail_remove_label_from_email", { message_id: m.id, label_ids: l }, "Label removed") }))));
    const hdr = el("div", { class: "kv mail-hdr" });
    const row = (k, v) => v && hdr.append(el("div", { class: "k", text: k }), el("div", { class: "v", text: v }));
    row("From", m.from_name ? `${m.from_name} <${m.from_ || ""}>` : m.from_);
    row("To", list(m.to).join(", "));
    row("Cc", list(m.cc).join(", "));
    row("Bcc", list(m.bcc).join(", "));
    row("Reply-To", m.reply_to);
    row("Date", OS.date(m.date) + (typeof m.date === "string" ? `  (${m.date})` : ""));
    row("Message ID", m.id);
    row("Thread ID", m.thread_id);
    if (m.in_reply_to) row("In reply to", m.in_reply_to);

    const myAtts = atts.filter((a) => a.message_id === m.id || (m.attachment_ids || []).includes(a.id));
    const attBox = myAtts.length ? el("div", { class: "mail-atts" }, el("div", { class: "muted", text: `Attachments (${myAtts.length})` }),
      ...myAtts.map((a) => el("button", { class: "mail-att", title: "Open attachment", onclick: async () => {
        const r = await OS.act("gmail_get_attachment", { message_id: m.id, attachment_filename: a.filename }, { quiet: true, refresh: false });
        if (r.ok) OS.modal(a.filename, el("div", { class: "result", text: typeof r.result === "string" ? r.result : JSON.stringify(r.result, null, 1) }), [{ label: "Close", onclick: (c) => c() }]);
      } }, `📎 ${a.filename}`, el("span", { class: "muted", text: a.size ? `  ${Math.round(a.size / 1024)} KB` : "" })))) : null;

    const thread = m.thread_id ? msgs.filter((x) => x.thread_id === m.thread_id && x.id !== m.id).sort((a, b) => dkey(a) - dkey(b)) : [];
    const threadBox = thread.length ? el("div", { class: "mail-thread" }, el("div", { class: "muted", text: `${thread.length} other message${thread.length > 1 ? "s" : ""} in this conversation` }),
      ...thread.map((x) => el("div", { class: "mail-item", role: "link", tabindex: 0, onclick: () => ctx.go(folder + "/" + encodeURIComponent(x.id)) },
        el("div", { class: "mail-item-top" }, el("span", { class: "mail-from", text: sender(x) }), el("span", { class: "muted mail-date", text: OS.date(x.date) })),
        el("div", { class: "mail-snip muted", text: snippet(x) })))) : null;

    rcol.append(actions, el("div", { class: "pad" },
      el("h2", { class: "mail-title", text: m.subject || "(no subject)" }), chips, hdr, attBox,
      el("div", { class: "mail-body", text: text(m) || "(empty message)" }), threadBox));
  }

  function labelDialog(m, userLabels) {
    let chosen = "";
    const opts = [...userLabels].map(([id, name]) => ({ value: id, label: name })).concat(
      ["IMPORTANT", "STARRED", "INBOX"].map((x) => ({ value: x, label: x.charAt(0) + x.slice(1).toLowerCase() })));
    const dd = OS.dropdown(opts, "", (v) => (chosen = v), "Choose a label…");
    const newName = el("input", { id: "mail-newlabel", placeholder: "…or type a label name (created if it doesn't exist)" });
    const apply = async (close) => {
      const name = newName.value.trim();
      const args = { message_id: m.id };
      if (name) args.label_name = name; else if (chosen) args.label_id = chosen; else return OS.toast("Choose or type a label", true);
      const r = await OS.act("gmail_add_label_to_email", args, { success: "Label added" });
      if (r.ok) close();
    };
    newName.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); apply(closeL); } });
    const closeL = OS.modal("Add label", el("div", { class: "form" }, el("div", { class: "row" }, el("label", { text: "Existing label" }), dd),
      el("div", { class: "row" }, el("label", { for: "mail-newlabel", text: "New label" }), newName)),
      [{ label: "Cancel", onclick: (c) => c() }, { label: "Apply", cls: "primary", onclick: (c) => apply(c) }]);
  }

  function moreActions(ctx) {
    const box = el("div", { style: { minHeight: "50vh", display: "flex", flexDirection: "column" } });
    OS.modal("All Mail actions", box, []);
    OS.generic.toolGrid(box, ctx, "write");
  }
})();

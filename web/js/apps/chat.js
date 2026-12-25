/* Chat (slack): channels + DMs, message pane, threads, reactions, channel admin.
   Opening a conversation focuses the message box; Enter sends, Shift+Enter adds a line. */
(function () {
  const { el } = OS;
  const EMOJI = ["thumbsup", "white_check_mark", "eyes", "heart", "tada", "raised_hands", "pray", "rocket", "fire", "100", "warning", "x", "question", "smile", "joy", "clap"];
  const GLYPH = { thumbsup: "👍", "+1": "👍", white_check_mark: "✅", eyes: "👀", heart: "❤️", tada: "🎉", raised_hands: "🙌", pray: "🙏", rocket: "🚀", fire: "🔥", "100": "💯", warning: "⚠️", x: "❌", question: "❓", smile: "😄", joy: "😂", clap: "👏" };
  const drafts = {};

  const isDM = (c) => c.channel_type === "dm" || c.channel_type === "im" || c.channel_type === "mpim" || /^dm-/.test(c.name || "");
  const tsNum = (m) => { const c = m.created_at ? Date.parse(m.created_at) / 1000 : NaN; return isNaN(c) ? parseFloat(m.ts) || 0 : c; };
  const when = (m) => {
    const d = m.created_at ? new Date(m.created_at) : new Date(tsNum(m) * 1000);
    return isNaN(d) ? "" : d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  };

  OS.view("chat", function (root, ctx) {
    const st = ctx.state || {};
    const users = st.users || [];
    const uname = (id) => { const u = users.find((x) => x.id === id || x.username === id); return u ? u.name || [u.first_name, u.last_name].filter(Boolean).join(" ") || u.username : id || "unknown"; };
    const channels = (st.channels || []).filter((c) => !c.is_archived);
    const msgs = (st.messages || []).filter((m) => !m.is_deleted);
    const [cid, threadTs] = (ctx.route || "").split("/").map((x) => (x ? decodeURIComponent(x) : x));
    const pub = channels.filter((c) => !isDM(c)).sort((a, b) => (a.name || "").localeCompare(b.name || ""));
    const dms = channels.filter(isDM);
    const cur = channels.find((c) => c.id === cid) || (st.channels || []).find((c) => c.id === cid) || pub.find((c) => c.is_general) || pub[0] || dms[0];
    const dmLabel = (c) => { const other = (c.member_ids || []).filter((x) => !/bot|^U?ME$/i.test(x)); return other.length ? other.map(uname).join(", ") : (c.name || "").replace(/^dm-/, ""); };
    const label = (c) => (isDM(c) ? dmLabel(c) : "# " + c.name);
    const render = (t) => String(t || "").replace(/<@([A-Z0-9_]+)(\|[^>]*)?>/g, (_, id) => "@" + uname(id)).replace(/<#([A-Z0-9_]+)\|?([^>]*)>/g, (_, id, n) => "#" + (n || id)).replace(/:([a-z0-9_+-]+):/g, (s, n) => GLYPH[n] || s);

    // ----- sidebar -----
    const side = el("div", { class: "chat-side" });
    side.append(el("div", { class: "chat-ws" }, el("span", { text: "Workspace" }),
      el("button", { class: "ghost mini", text: "More", title: "All chat actions", onclick: () => more(ctx) })));
    side.append(el("div", { class: "chat-sec" }, el("span", { text: "Channels" }),
      el("button", { class: "ghost mini", text: "+", title: "Create channel", "aria-label": "Create channel", onclick: () => createChannel() })));
    pub.forEach((c) => side.append(item(c, "# " + c.name + (c.is_private ? " 🔒" : ""))));
    side.append(el("div", { class: "chat-sec" }, el("span", { text: "Direct messages" }),
      el("button", { class: "ghost mini", text: "+", title: "New direct message", "aria-label": "New direct message", onclick: () => newDM() })));
    dms.forEach((c) => side.append(item(c, "● " + dmLabel(c))));
    side.append(el("div", { class: "chat-sec" }, el("span", { text: "People" })));
    users.filter((u) => !u.is_deleted && !u.is_bot).forEach((u) => side.append(el("div", { class: "chat-ch", role: "link", tabindex: 0, title: u.email || "",
      onclick: () => openDMWith(u.id), onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } }, el("span", { text: uname(u.id) }), u.title ? el("span", { class: "muted chat-small", text: " · " + u.title }) : null)));
    side.append(el("div", { class: "chat-foot" }, el("button", { text: "Set status", onclick: () => ctx.openTool("slack_set_status") })));
    function item(c, text) {
      return el("div", { class: "chat-ch" + (cur && c.id === cur.id ? " active" : ""), role: "link", tabindex: 0,
        onclick: () => ctx.go(encodeURIComponent(c.id)), onkeydown: (e) => { if (e.key === "Enter") e.target.click(); } }, text);
    }
    function openDMWith(uid) {
      const c = dms.find((d) => (d.member_ids || []).includes(uid));
      if (c) ctx.go(encodeURIComponent(c.id)); else ctx.go("dm:" + encodeURIComponent(uid));
    }

    // ----- conversation -----
    const pendingDM = cid && cid.startsWith("dm:") ? cid.slice(3) : null;
    const main = el("div", { class: "chat-main" });
    if (!cur && !pendingDM) main.append(el("div", { class: "empty muted", text: "No conversations yet." }));
    else {
      const head = pendingDM ? el("div", { class: "chat-head" }, el("strong", { text: uname(pendingDM) }), el("span", { class: "muted", text: "  New direct message" }))
        : el("div", { class: "chat-head" },
          el("div", { class: "chat-title" }, el("strong", { text: label(cur) }),
            cur.topic ? el("span", { class: "muted chat-topic", text: "  " + (cur.topic.value || cur.topic) }) : null,
            !isDM(cur) ? el("span", { class: "muted chat-small", text: `  ·  ${(cur.member_ids || []).length} members  ·  ID ${cur.id}` }) : el("span", { class: "muted chat-small", text: `  ·  ID ${cur.id}` })),
          el("span", { class: "spacer" }),
          !isDM(cur) ? el("button", { text: "Set topic", onclick: () => setTopic(cur) }) : null,
          !isDM(cur) ? el("button", { text: "Add people", onclick: () => invite(cur) }) : null,
          el("button", { text: "Members", onclick: () => members(cur) }),
          !isDM(cur) ? el("button", { class: "danger", text: "Archive", onclick: () => confirmDo(`Archive #${cur.name}?`, () => OS.act("slack_archive_conversation", { channel: cur.id }, { success: "Channel archived" })) }) : null);
      const list = el("div", { class: "chat-msgs" });
      const top = pendingDM ? [] : msgs.filter((m) => m.channel_id === cur.id && (!m.thread_ts || m.thread_ts === m.ts)).sort((a, b) => tsNum(a) - tsNum(b));
      if (!top.length) list.append(el("div", { class: "muted pad", text: pendingDM ? "Say hello 👋" : "No messages yet. Be the first to post." }));
      top.forEach((m) => list.append(message(m, cur, true)));
      const box = composer(pendingDM ? "Message " + uname(pendingDM) : "Message " + label(cur), pendingDM ? "dm:" + pendingDM : cur.id,
        async (text) => pendingDM ? OS.act("slack_send_direct_message", { user: pendingDM, text }, { success: "Sent" })
          : isDM(cur) && dmOther(cur) ? OS.act("slack_send_direct_message", { user: dmOther(cur), text }, { success: "Sent" })
          : OS.act("slack_send_channel_message", { channel: cur.id, text }, { success: "Posted to " + label(cur) }), "chat-input");
      main.append(head, list, box);
      setTimeout(() => { list.scrollTop = list.scrollHeight; }, 0);
    }

    // ----- thread pane -----
    let threadPane = null;
    if (cur && threadTs) {
      const parent = msgs.find((m) => m.channel_id === cur.id && m.ts === threadTs);
      const replies = msgs.filter((m) => m.channel_id === cur.id && m.thread_ts === threadTs && m.ts !== threadTs).sort((a, b) => tsNum(a) - tsNum(b));
      threadPane = el("div", { class: "chat-thread" },
        el("div", { class: "chat-head" }, el("strong", { text: "Thread" }), el("span", { class: "muted", text: "  " + label(cur) }), el("span", { class: "spacer" }),
          el("button", { class: "ghost", text: "✕", "aria-label": "Close thread", onclick: () => ctx.go(encodeURIComponent(cur.id)) })),
        el("div", { class: "chat-msgs" }, parent ? message(parent, cur, false) : null,
          el("div", { class: "chat-divider muted", text: `${replies.length} repl${replies.length === 1 ? "y" : "ies"}` }), ...replies.map((m) => message(m, cur, false))),
        composer("Reply…", "thread:" + threadTs, (text) => OS.act("slack_send_channel_message", { channel: cur.id, text, thread_ts: threadTs }, { success: "Reply posted" }), "chat-reply-input"));
    }
    root.append(el("div", { class: "chat-grid" + (threadPane ? " with-thread" : "") }, side, main, threadPane));

    // Real Slack puts the cursor in the message box when a conversation opens.
    setTimeout(() => {
      if (!document.getElementById("overlay").hidden) return;
      const a = document.activeElement;
      if (a && a !== document.body && root.contains(a) && /INPUT|TEXTAREA/.test(a.tagName)) return;
      const t = document.getElementById(threadTs ? "chat-reply-input" : "chat-input");
      if (t) t.focus();
    }, 0);

    function dmOther(c) { const o = (c.member_ids || []).filter((x) => users.some((u) => u.id === x && !u.is_bot)); return o.length === 1 ? o[0] : null; }

    function message(m, c, showReplies) {
      const author = m.is_bot ? (m.bot_name || "Bot") : uname(m.user_id);
      const replies = msgs.filter((x) => x.channel_id === c.id && x.thread_ts === m.ts && x.ts !== m.ts).length || m.reply_count || 0;
      const reacts = (m.reactions || []).map((r) => el("span", { class: "pill chat-react", title: (r.users || []).map(uname).join(", ") }, `${GLYPH[r.name] || ":" + r.name + ":"} ${r.count || (r.users || []).length || 1}`));
      return el("div", { class: "chat-msg" },
        el("div", { class: "chat-avatar", text: (author || "?").slice(0, 1).toUpperCase() }),
        el("div", { class: "chat-msg-body" },
          el("div", { class: "chat-msg-head" }, el("strong", { text: author }), m.is_bot ? el("span", { class: "pill", text: "APP" }) : null,
            el("span", { class: "muted chat-small", text: when(m) + (m.edited_at ? " (edited)" : "") }),
            el("span", { class: "spacer" }),
            el("span", { class: "chat-msg-acts" },
              el("button", { class: "ghost mini", text: "React", onclick: () => react(c, m) }),
              showReplies ? el("button", { class: "ghost mini", text: "Reply", onclick: () => ctx.go(encodeURIComponent(c.id) + "/" + encodeURIComponent(m.ts)) }) : null,
              el("button", { class: "ghost mini", text: "Edit", onclick: () => edit(c, m) }),
              el("button", { class: "ghost mini", text: "Delete", onclick: () => confirmDo("Delete this message?", () => OS.act("slack_delete_message", { channel: c.id, ts: m.ts }, { success: "Message deleted" })) }))),
          el("div", { class: "chat-text", text: render(m.text) }),
          (m.attachments || []).length ? el("div", { class: "muted chat-small", text: "Attachments: " + m.attachments.map((a) => a.title || a.name || a.fallback || "file").join(", ") }) : null,
          reacts.length ? el("div", { class: "chat-reacts" }, ...reacts) : null,
          showReplies && replies ? el("button", { class: "ghost chat-replies", text: `${replies} repl${replies === 1 ? "y" : "ies"} →`, onclick: () => ctx.go(encodeURIComponent(c.id) + "/" + encodeURIComponent(m.ts)) }) : null));
    }

    function composer(ph, key, send, id) {
      const ta = el("textarea", { id, class: "chat-ta", placeholder: ph, rows: 2, "aria-label": ph });
      ta.value = drafts[key] || "";
      ta.addEventListener("input", () => (drafts[key] = ta.value));
      const go = async () => {
        const text = ta.value.trim();
        if (!text) return;
        drafts[key] = "";
        const r = await send(text);
        if (!(r && r.ok)) { drafts[key] = text; const t = document.getElementById(id); if (t && !t.value) t.value = text; }
        if (r && r.ok) { const t = document.getElementById(id); if (t) t.value = ""; if (key.startsWith("dm:")) { const u = key.slice(3); const c = ((OS.state.slack || {}).channels || []).find((x) => isDM(x) && (x.member_ids || []).includes(u)); if (c) ctx.go(encodeURIComponent(c.id)); } }
      };
      ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); } });
      return el("div", { class: "chat-composer" }, ta, el("div", { class: "chat-comp-bar" }, el("span", { class: "muted chat-small", text: "Enter to send · Shift+Enter for a new line" }),
        el("button", { class: "primary", text: "Send", onclick: go })));
    }

    function react(c, m) {
      let pick = "";
      const custom = el("input", { id: "chat-emoji", placeholder: "or type an emoji name, e.g. white_check_mark" });
      const grid = el("div", { class: "chat-emoji-grid" }, ...EMOJI.map((e) => el("button", { title: e, text: GLYPH[e] + " " + e, onclick: () => { pick = e; doIt(closeR); } })));
      const doIt = async (close) => {
        const emoji = (custom.value.trim() || pick).replace(/^:|:$/g, "");
        if (!emoji) return OS.toast("Pick an emoji", true);
        const r = await OS.act("slack_add_reaction", { channel: c.id, timestamp: m.ts, emoji }, { success: "Reaction added" });
        if (r.ok) close();
      };
      custom.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doIt(closeR); } });
      const closeR = OS.modal("Add reaction", el("div", {}, grid, el("div", { class: "form", style: { marginTop: "12px" } }, custom)),
        [{ label: "Cancel", onclick: (x) => x() }, { label: "Add", cls: "primary", onclick: (x) => doIt(x) }]);
    }
    function edit(c, m) {
      const ta = el("textarea", { id: "chat-edit" }); ta.value = m.text || "";
      const save = async (close) => { const r = await OS.act("slack_edit_message", { channel: c.id, ts: m.ts, text: ta.value }, { success: "Message edited" }); if (r.ok) close(); };
      ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(closeE); } });
      const closeE = OS.modal("Edit message", ta, [{ label: "Cancel", onclick: (x) => x() }, { label: "Save", cls: "primary", onclick: (x) => save(x) }]);
    }
    function setTopic(c) {
      const inp = el("input", { id: "chat-topic", value: (c.topic && (c.topic.value || c.topic)) || "" });
      const save = async (close) => { const r = await OS.act("slack_set_channel_topic", { channel: c.id, topic: inp.value }, { success: "Topic updated" }); if (r.ok) close(); };
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(closeT); } });
      const closeT = OS.modal(`Topic for #${c.name}`, el("div", { class: "form" }, inp), [{ label: "Cancel", onclick: (x) => x() }, { label: "Save", cls: "primary", onclick: (x) => save(x) }]);
    }
    function invite(c) {
      const cand = users.filter((u) => !u.is_deleted && !(c.member_ids || []).includes(u.id)).map((u) => ({ value: u.id, label: `${uname(u.id)}${u.email ? " — " + u.email : ""}` }));
      let who = "";
      const dd = OS.dropdown(cand, "", (v) => (who = v), "Choose a person…");
      OS.modal(`Add people to #${c.name}`, el("div", { class: "form" }, dd), [{ label: "Cancel", onclick: (x) => x() },
        { label: "Add", cls: "primary", onclick: async (x) => { if (!who) return OS.toast("Choose someone", true); const r = await OS.act("slack_invite_to_channel", { channel: c.id, users: who }, { success: "Added to channel" }); if (r.ok) x(); } }]);
    }
    function members(c) {
      const t = el("table", { class: "grid" }, el("tr", {}, el("th", { text: "Name" }), el("th", { text: "Email" }), el("th", { text: "Title" }), el("th", { text: "ID" })));
      (c.member_ids || []).forEach((id) => { const u = users.find((x) => x.id === id) || {}; t.append(el("tr", {}, el("td", { text: uname(id) }), el("td", { text: u.email || "" }), el("td", { text: u.title || "" }), el("td", { text: id }))); });
      OS.modal(`Members of ${label(c)}`, t, [{ label: "Close", onclick: (x) => x() }]);
    }
    function createChannel() {
      const name = el("input", { id: "chat-newch", placeholder: "e.g. project-launch" });
      let priv = false;
      const dd = OS.dropdown([{ value: false, label: "Public — anyone can join" }, { value: true, label: "Private — invite only" }], false, (v) => (priv = v));
      const save = async (close) => { const n = name.value.trim().replace(/^#/, ""); if (!n) return OS.toast("Enter a name", true); const r = await OS.act("slack_create_channel", { name: n, is_private: priv }, { success: "Channel created" }); if (r.ok) close(); };
      name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(closeC); } });
      const closeC = OS.modal("Create a channel", el("div", { class: "form" }, el("div", { class: "row" }, el("label", { for: "chat-newch", text: "Name" }), name),
        el("div", { class: "row" }, el("label", { text: "Visibility" }), dd)), [{ label: "Cancel", onclick: (x) => x() }, { label: "Create", cls: "primary", onclick: (x) => save(x) }]);
    }
    function newDM() {
      let who = "";
      const dd = OS.dropdown(users.filter((u) => !u.is_deleted && !u.is_bot).map((u) => ({ value: u.id, label: `${uname(u.id)}${u.email ? " — " + u.email : ""}` })), "", (v) => (who = v), "Choose a person…");
      OS.modal("New direct message", el("div", { class: "form" }, dd), [{ label: "Cancel", onclick: (x) => x() }, { label: "Open", cls: "primary", onclick: (x) => { if (!who) return; x(); openDMWith(who); } }]);
    }
  });

  function confirmDo(q, fn) { OS.modal("Please confirm", OS.el("p", { text: q }), [{ label: "Cancel", onclick: (x) => x() }, { label: "Yes", cls: "primary", onclick: async (x) => { const r = await fn(); if (!r || r.ok) x(); } }]); }
  function more(ctx) {
    const box = OS.el("div", { style: { minHeight: "50vh", display: "flex", flexDirection: "column" } });
    OS.modal("All Chat actions", box, []);
    OS.generic.toolGrid(box, ctx, "write");
  }
})();

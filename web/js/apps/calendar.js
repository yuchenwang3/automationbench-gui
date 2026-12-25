/* Calendar (google_calendar): week / day / agenda views, event details, create / edit /
   delete / add attendees / quick add. All times are shown in UTC, matching the world clock. */
(function () {
  const { el } = OS;
  const HOUR_PX = 44;
  const DAY_MS = 86400000;
  const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const COLORS = ["#2f6fed", "#0f9d58", "#e37400", "#a142f4", "#d93025", "#12827b", "#c2185b"];
  let anchor = null;   // Date (UTC midnight) the current view is centred on; survives rerenders
  let lastView = "week";

  const p2 = (n) => String(n).padStart(2, "0");
  const today = () => {
    const c = (OS.boot.info && OS.boot.info.clock) || new Date().toISOString();
    const d = new Date(c);
    return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  };
  const dayStart = (d) => new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const weekStart = (d) => new Date(dayStart(d).getTime() - d.getUTCDay() * DAY_MS);
  const ymd = (d) => `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}`;
  const hm = (d) => `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`;
  const dayLabel = (d) => `${DOW[d.getUTCDay()]} ${MON[d.getUTCMonth()]} ${d.getUTCDate()}`;
  const fullDate = (d) => `${DOW[d.getUTCDay()]}, ${MON[d.getUTCMonth()]} ${d.getUTCDate()}, ${d.getUTCFullYear()}`;
  const editable = (iso) => (iso ? (() => { const d = new Date(iso); return isNaN(d) ? iso : `${ymd(d)} ${hm(d)}`; })() : "");

  function calendars(ctx) {
    const cals = (ctx.state.calendars || []).filter((c) => !c.deleted);
    return cals.length ? cals : [{ id: "primary", summary: "Primary calendar" }];
  }
  function defaultCal(ctx) {
    const cals = calendars(ctx);
    return (cals.find((c) => c.primary) || cals[0]).id;
  }
  function colorOf(ctx, calId) {
    const i = calendars(ctx).findIndex((c) => c.id === calId);
    return COLORS[(i < 0 ? 0 : i) % COLORS.length];
  }
  function events(ctx) {
    return (ctx.state.events || []).filter((e) => e.status !== "cancelled").map((e) => {
      const s = e.start__dateTime ? new Date(e.start__dateTime) : null;
      let en = e.end__dateTime ? new Date(e.end__dateTime) : null;
      if (s && (!en || en <= s)) en = new Date(s.getTime() + 30 * 60000);
      return Object.assign({}, e, { _s: s, _e: en });
    }).filter((e) => e._s && !isNaN(e._s));
  }
  // Wrapper around OS.parseDateTime: reads "8pm" as 8:00 PM, and keeps date-only input on the typed
  // day (the shared parser converts a date-only string through the browser's local time zone).
  const safeParse = (txt) => {
    let t = String(txt || "").trim().replace(/\b(\d{1,2})\s*(am|pm)\b/i, (m, h, ap) => `${h}:00 ${ap.toUpperCase()}`);
    if (!t || /^\d{4}-\d{2}-\d{2}/.test(t) || /\d:\d\d|am|pm/i.test(t)) return OS.parseDateTime(t);
    const v = OS.parseDateTime(t + " 12:00 PM");
    return /^\d{4}-\d{2}-\d{2}T/.test(v) ? v.slice(0, 10) : OS.parseDateTime(t);
  };
  const parseOrNull = (txt) => {
    const v = safeParse(txt);
    return v && !isNaN(new Date(v)) ? v : null;
  };

  // ---------- event dialogs ----------
  function eventForm(ctx, ev) {
    const f = el("form", { class: "form", autocomplete: "off" });
    const row = (label, input, help) => el("div", { class: "row" }, el("label", { text: label }), input, help ? el("div", { class: "help", text: help }) : null);
    const title = el("input", { name: "title", type: "text", placeholder: "Add title", value: ev ? ev.summary || "" : "" });
    const start = el("input", { name: "start", type: "text", placeholder: "e.g. 2026-02-26 14:00", value: ev ? editable(ev.start__dateTime) : "" });
    const end = el("input", { name: "end", type: "text", placeholder: "e.g. 2026-02-26 15:00", value: ev ? editable(ev.end__dateTime) : "" });
    const att = el("input", { name: "attendees", type: "text", placeholder: "name@example.com, other@example.com", value: ev ? (ev.attendees || []).join(", ") : "" });
    const loc = el("input", { name: "location", type: "text", placeholder: "Room or video link", value: ev ? ev.location || "" : "" });
    const desc = el("textarea", { name: "description", placeholder: "Description" });
    desc.value = ev ? ev.description || "" : "";
    const cal = OS.dropdown(calendars(ctx).map((c) => ({ value: c.id, label: `${c.summary || c.id} (${c.id})` })), ev ? ev.calendarid : defaultCal(ctx));
    f.append(row("Title", title), row("Start (UTC)", start, "Accepts 2026-02-26 14:00, 02/26/2026 2:00 PM, Feb 26, 2026 2pm"),
      row("End (UTC)", end), row("Guests", att, "Comma-separated email addresses"), row("Location", loc), row("Description", desc),
      ev ? null : row("Calendar", cal));
    f.values = () => ({ title: title.value.trim(), start: start.value, end: end.value, attendees: att.value, location: loc.value, description: desc.value, cal: cal.getValue() });
    return f;
  }

  function validateTimes(v) {
    const s = parseOrNull(v.start), e = v.end.trim() ? parseOrNull(v.end) : null;
    if (!s) { OS.toast("Start time not understood. Try 2026-02-26 14:00", true); return null; }
    if (v.end.trim() && !e) { OS.toast("End time not understood. Try 2026-02-26 15:00", true); return null; }
    const end = e || new Date(new Date(s).getTime() + 3600000).toISOString().replace(".000Z", "Z");
    if (new Date(end) <= new Date(s)) { OS.toast("End must be after start", true); return null; }
    return { s, e: end };
  }

  function createDialog(ctx, preset) {
    const f = eventForm(ctx, null);
    if (preset) { f.querySelector("[name=start]").value = preset.start; f.querySelector("[name=end]").value = preset.end; }
    let close;
    const save = async () => {
      const v = f.values();
      if (!v.title) return OS.toast("Add a title", true);
      const t = validateTimes(v); if (!t) return;
      const args = { calendarid: v.cal, summary: v.title, start__dateTime: t.s, end__dateTime: t.e };
      if (v.attendees.trim()) args.attendees = v.attendees;
      if (v.location.trim()) args.location = v.location;
      if (v.description.trim()) args.description = v.description;
      const r = await OS.act("google_calendar_create_detailed_event", args, { success: "Event created" });
      if (r.ok) { anchor = dayStart(new Date(t.s)); close(); OS.rerender(); }
    };
    f.addEventListener("submit", (e) => { e.preventDefault(); save(); });
    f.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT" && !e.target.closest(".dd")) { e.preventDefault(); save(); } });
    close = OS.modal("New event", f, [{ label: "Cancel", onclick: (c) => c() }, { label: "Create", cls: "primary", onclick: save }]);
  }

  function editDialog(ctx, ev) {
    const f = eventForm(ctx, ev);
    let close;
    const save = async () => {
      const v = f.values();
      const t = validateTimes(v); if (!t) return;
      const args = { calendarid: ev.calendarid, eventid: ev.id, summary: v.title, start__dateTime: t.s, end__dateTime: t.e,
        location: v.location, description: v.description,
        attendees: JSON.stringify(v.attendees.split(",").map((x) => x.trim()).filter(Boolean)) };
      const r = await OS.act("google_calendar_update_event", args, { success: "Event updated" });
      if (r.ok) close();
    };
    f.addEventListener("submit", (e) => { e.preventDefault(); save(); });
    f.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT" && !e.target.closest(".dd")) { e.preventDefault(); save(); } });
    close = OS.modal("Edit event", f, [{ label: "Cancel", onclick: (c) => c() }, { label: "Save", cls: "primary", onclick: save }]);
  }

  function attendeesDialog(ctx, ev) {
    const inp = el("input", { type: "text", placeholder: "name@example.com, other@example.com" });
    let close;
    const save = async () => {
      const list = inp.value.split(",").map((x) => x.trim()).filter(Boolean);
      if (!list.length) return OS.toast("Enter at least one email", true);
      const r = await OS.act("google_calendar_add_attendees", { calendarid: ev.calendarid, eventid: ev.id, attendees: JSON.stringify(list) }, { success: "Guests added" });
      if (r.ok) close();
    };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(); } });
    close = OS.modal("Add guests", el("div", { class: "form" }, el("div", { class: "row" }, el("label", { text: "Guests" }), inp,
      el("div", { class: "help", text: "Existing guests: " + ((ev.attendees || []).join(", ") || "none") }))),
      [{ label: "Cancel", onclick: (c) => c() }, { label: "Add", cls: "primary", onclick: save }]);
  }

  function quickAddDialog(ctx) {
    const txt = el("input", { type: "text", placeholder: "e.g. Lunch with Dana tomorrow at 12pm" });
    const cal = OS.dropdown(calendars(ctx).map((c) => ({ value: c.id, label: `${c.summary || c.id} (${c.id})` })), defaultCal(ctx));
    let close;
    const save = async () => {
      if (!txt.value.trim()) return OS.toast("Describe the event", true);
      const r = await OS.act("google_calendar_quick_add_event", { calendarid: cal.getValue(), text: txt.value }, { success: "Event added" });
      if (r.ok) close();
    };
    txt.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(); } });
    close = OS.modal("Quick add", el("div", { class: "form" }, el("div", { class: "row" }, el("label", { text: "Event" }), txt),
      el("div", { class: "row" }, el("label", { text: "Calendar" }), cal)),
      [{ label: "Cancel", onclick: (c) => c() }, { label: "Add", cls: "primary", onclick: save }]);
  }

  function details(ctx, ev) {
    const cal = calendars(ctx).find((c) => c.id === ev.calendarid);
    const kv = el("div", { class: "kv" });
    const add = (k, v) => { if (v != null && v !== "" && !(Array.isArray(v) && !v.length)) kv.append(el("div", { class: "k", text: k }), el("div", { class: "v", text: Array.isArray(v) ? v.join("\n") : String(v) })); };
    add("When", `${fullDate(ev._s)} ${hm(ev._s)} – ${ymd(ev._e) === ymd(ev._s) ? "" : fullDate(ev._e) + " "}${hm(ev._e)} UTC`);
    add("Calendar", cal ? `${cal.summary} (${cal.id})` : ev.calendarid);
    add("Guests", ev.attendees);
    add("Organizer", ev.organizer_email);
    add("Location", ev.location);
    add("Description", ev.description);
    add("Status", ev.status);
    add("Recurrence", ev.recurrence_frequency);
    add("Event ID", ev.id);
    let close;
    close = OS.modal(ev.summary || "(no title)", kv, [
      { label: "Delete", cls: "danger", onclick: async (c) => {
        const r = await OS.act("google_calendar_delete_event", { calendarid: ev.calendarid, eventid: ev.id }, { success: "Event deleted" });
        if (r.ok) c();
      } },
      { label: "Add guests", onclick: (c) => { c(); attendeesDialog(ctx, ev); } },
      { label: "Edit", cls: "primary", onclick: (c) => { c(); editDialog(ctx, ev); } },
    ]);
  }

  // ---------- views ----------
  function chip(ctx, ev, style) {
    return el("div", { class: "cal-ev", style: Object.assign({ background: colorOf(ctx, ev.calendarid) }, style || {}), title: `${ev.summary || "(no title)"} ${hm(ev._s)}–${hm(ev._e)}`,
      role: "button", tabindex: 0, onclick: (e) => { e.stopPropagation(); details(ctx, ev); },
      onkeydown: (e) => { if (e.key === "Enter") details(ctx, ev); } },
      el("div", { class: "cal-ev-t", text: ev.summary || "(no title)" }), el("div", { class: "cal-ev-h", text: `${hm(ev._s)} – ${hm(ev._e)}` }));
  }

  function grid(ctx, days) {
    const evs = events(ctx);
    const t0 = today().getTime();
    const head = el("div", { class: "cal-head", style: { gridTemplateColumns: `56px repeat(${days.length},1fr)` } }, el("div", { class: "cal-tz", text: "UTC" }),
      ...days.map((d) => el("div", { class: "cal-dh" + (d.getTime() === t0 ? " today" : ""), text: dayLabel(d) })));
    const allday = el("div", { class: "cal-allday", style: { gridTemplateColumns: `56px repeat(${days.length},1fr)` } }, el("div", { class: "cal-tz", text: "all day" }),
      ...days.map((d) => el("div", { class: "cal-adcell" }, ...evs.filter((e) => e.all_day && ymd(e._s) === ymd(d)).map((e) => chip(ctx, e, { position: "static" })))));
    const body = el("div", { class: "cal-body", style: { gridTemplateColumns: `56px repeat(${days.length},1fr)` } });
    const hours = el("div", { class: "cal-hours" }, ...Array.from({ length: 24 }, (_, h) => el("div", { class: "cal-hl", style: { height: HOUR_PX + "px" }, text: `${p2(h)}:00` })));
    body.append(hours);
    for (const d of days) {
      const col = el("div", { class: "cal-col" + (d.getTime() === t0 ? " today" : ""), style: { height: 24 * HOUR_PX + "px" },
        title: "Click an empty slot to create an event",
        onclick: (e) => {
          const y = e.clientY - col.getBoundingClientRect().top; const h = Math.max(0, Math.min(23, Math.floor(y / HOUR_PX)));
          createDialog(ctx, { start: `${ymd(d)} ${p2(h)}:00`, end: `${ymd(d)} ${p2(Math.min(h + 1, 23))}:${h + 1 > 23 ? "59" : "00"}` });
        } });
      for (let h = 0; h < 24; h++) col.append(el("div", { class: "cal-slot", style: { top: h * HOUR_PX + "px", height: HOUR_PX + "px" } }));
      const dayEvs = evs.filter((e) => !e.all_day && e._s < new Date(d.getTime() + DAY_MS) && e._e > d).sort((a, b) => a._s - b._s);
      // simple overlap layout: assign columns greedily
      const lanes = [];
      dayEvs.forEach((e) => { let i = lanes.findIndex((end) => end <= e._s); if (i < 0) { i = lanes.length; lanes.push(e._e); } else lanes[i] = e._e; e._lane = i; });
      dayEvs.forEach((e) => {
        const s = Math.max(e._s.getTime(), d.getTime()), en = Math.min(e._e.getTime(), d.getTime() + DAY_MS);
        const top = ((s - d.getTime()) / 3600000) * HOUR_PX, h = Math.max(20, ((en - s) / 3600000) * HOUR_PX - 2);
        const w = 100 / Math.max(1, lanes.length);
        col.append(chip(ctx, e, { top: top + "px", height: h + "px", left: `calc(${e._lane * w}% + 2px)`, width: `calc(${w}% - 4px)` }));
      });
      body.append(col);
    }
    const sc = el("div", { class: "scroll cal-scroll" }, body);
    setTimeout(() => { if (!sc.dataset.init) { sc.dataset.init = 1; const first = evs.filter((e) => days.some((d) => ymd(d) === ymd(e._s))).sort((a, b) => a._s.getUTCHours() - b._s.getUTCHours())[0]; sc.scrollTop = Math.max(0, ((first ? first._s.getUTCHours() : 8) - 1) * HOUR_PX); } }, 0);
    return el("div", { class: "cal-wrap" }, head, allday, sc);
  }

  function agenda(ctx) {
    const evs = events(ctx).sort((a, b) => a._s - b._s);
    const wrap = el("div", { class: "scroll pad" });
    if (!evs.length) return wrap.append(el("p", { class: "muted", text: "No events." })), wrap;
    let last = "";
    const t = el("table", { class: "grid" }, el("tr", {}, el("th", { text: "Date" }), el("th", { text: "Time (UTC)" }), el("th", { text: "Title" }), el("th", { text: "Guests" }), el("th", { text: "Calendar" })));
    evs.forEach((e) => {
      const day = ymd(e._s);
      t.append(el("tr", { class: "click", onclick: () => details(ctx, e) },
        el("td", { text: day === last ? "" : fullDate(e._s) }), el("td", { text: e.all_day ? "all day" : `${hm(e._s)} – ${hm(e._e)}` }),
        el("td", { text: e.summary || "(no title)" }), el("td", { text: (e.attendees || []).join(", ") }), el("td", { text: e.calendarid })));
      last = day;
    });
    wrap.append(t);
    return wrap;
  }

  OS.view("calendar", function (root, ctx) {
    const [view0, dateArg] = (ctx.route || "").split("/");
    const view = ["week", "day", "agenda", "more"].includes(view0) ? view0 : lastView;
    if (view !== "more") lastView = view;
    if (dateArg && !isNaN(new Date(dateArg))) anchor = dayStart(new Date(dateArg + "T00:00:00Z"));
    if (!anchor) anchor = today();
    const step = view === "day" ? DAY_MS : 7 * DAY_MS;
    const go = (d) => { anchor = d; ctx.go(`${view}/${ymd(d)}`); };
    const jump = el("input", { class: "search", style: { maxWidth: "190px" }, placeholder: "Go to date…", "aria-label": "Go to date" });
    jump.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      const v = safeParse(jump.value);
      const d = new Date(/T/.test(v) ? v : v + "T00:00:00Z");
      if (isNaN(d)) return OS.toast("Date not understood. Try 2026-02-26", true);
      go(dayStart(d));
    });
    const ws = view === "day" ? anchor : weekStart(anchor);
    const label = view === "day" ? fullDate(anchor) : view === "agenda" ? "All events" : `${MON[ws.getUTCMonth()]} ${ws.getUTCDate()} – ${MON[new Date(ws.getTime() + 6 * DAY_MS).getUTCMonth()]} ${new Date(ws.getTime() + 6 * DAY_MS).getUTCDate()}, ${new Date(ws.getTime() + 6 * DAY_MS).getUTCFullYear()}`;
    const vbtn = (k, t) => el("button", { class: view === k ? "primary" : "", text: t, onclick: () => ctx.go(`${k}/${ymd(anchor)}`) });
    root.append(el("div", { class: "toolbar" },
      el("button", { class: "primary", text: "+ Create event", onclick: () => createDialog(ctx) }),
      el("button", { text: "Quick add", onclick: () => quickAddDialog(ctx) }),
      el("span", { style: { width: "10px" } }),
      el("button", { text: "Today", onclick: () => go(today()) }),
      el("button", { text: "‹", title: "Previous", "aria-label": "Previous", onclick: () => go(new Date(anchor.getTime() - step)) }),
      el("button", { text: "›", title: "Next", "aria-label": "Next", onclick: () => go(new Date(anchor.getTime() + step)) }),
      el("strong", { class: "cal-label", text: label }),
      el("span", { class: "spacer" }), jump, vbtn("day", "Day"), vbtn("week", "Week"), vbtn("agenda", "Agenda"),
      el("button", { class: view === "more" ? "primary" : "", text: "More actions", onclick: () => ctx.go("more") })));
    const cals = calendars(ctx);
    root.append(el("div", { class: "cal-legend" }, ...cals.map((c) => el("span", { class: "cal-legend-i" }, el("span", { class: "cal-dot", style: { background: colorOf(ctx, c.id) } }), `${c.summary || c.id} (${c.id})`))));
    if (view === "more") return OS.generic.toolGrid(root, ctx, "write");
    if (view === "agenda") return root.append(agenda(ctx));
    const days = view === "day" ? [anchor] : Array.from({ length: 7 }, (_, i) => new Date(ws.getTime() + i * DAY_MS));
    root.append(grid(ctx, days));
  });
})();

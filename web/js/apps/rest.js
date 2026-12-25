/* Screens for the pinned REST operations. All effects go through physical submit. */
(function () {
  const { el } = OS;
  function parseValue(field, value) {
    if (field.type === 'integer' || field.type === 'number') {
      if (!value.trim() || !Number.isFinite(Number(value))) throw Error(field.label + ': enter a number');
      const n = Number(value);
      if (field.type === 'integer' && !Number.isInteger(n)) throw Error(field.label + ': enter an integer');
      return n;
    }
    if (field.type === 'boolean') {
      if (!['true', 'false'].includes(value)) throw Error(field.label + ': choose true or false');
      return value === 'true';
    }
    if (field.type === 'array' || field.type === 'object') return JSON.parse(value);
    return value;
  }
  OS.restFormFor = function (action, run) {
    const form = el('form', { class: 'form', autocomplete: 'off' }), inputs = [];
    for (const f of action.fields || []) {
      const input = f.type === 'array' || f.type === 'object' || f.name === 'text'
        ? el('textarea', { rows: 5, 'aria-label': f.label })
        : f.type === 'boolean' || f.choices
          ? el('select', { 'aria-label': f.label }, ...(f.choices || ['true', 'false']).map(v => el('option', { value: String(v), text: String(v) })))
          : el('input', { type: 'text', 'aria-label': f.label });
      if ('default' in f) input.value = typeof f.default === 'object' ? JSON.stringify(f.default) : String(f.default);
      const mode = el('select', { 'aria-label': f.label + ' inclusion' },
        ...(!f.required ? [el('option', { value: 'omit', text: 'Not set' })] : []),
        el('option', { value: 'value', text: 'Use value' }),
        ...(f.location !== 'path' ? [el('option', { value: 'null', text: 'Set null' })] : []));
      if ('default' in f || f.required) mode.value = 'value';
      const sync = () => { input.disabled = mode.value !== 'value'; };
      mode.addEventListener('change', sync); sync(); inputs.push({ f, input, mode });
      form.append(el('div', { class: 'row' }, el('label', { text: f.label + (f.required ? ' *' : '') }), mode, input,
        f.help ? el('div', { class: 'help', text: f.help }) : null));
    }
    let body, useBody, extra;
    if (!action.tool.startsWith('rest.utility.')) {
      extra = el('textarea', { rows: 3, 'aria-label': 'Additional filters', placeholder: '{"field": "value"}' });
      form.append(el('details', {}, el('summary', { text: 'Additional filters' }), extra));
    }
    if (action.supports_body) {
      useBody = el('input', { type: 'checkbox', 'aria-label': 'Include details' });
      body = el('textarea', { rows: 9, 'aria-label': 'Details', placeholder: '{"field": "value"}' });
      body.disabled = true;
      useBody.addEventListener('change', () => { body.disabled = !useBody.checked; });
      form.append(el('div', { class: 'row' }, el('label', {}, useBody, 'Include details'),
        action.body_help ? el('div', { class: 'help', text: action.body_help }) : null, body));
    }
    form.values = () => {
      const utility = action.tool.startsWith('rest.utility.'), args = utility ? {} : { path: {}, query: {} };
      for (const { f, input, mode } of inputs) {
        if (mode.value === 'omit') continue;
        const v = mode.value === 'null' ? null : parseValue(f, input.value);
        if (utility) args[f.name] = v;
        else args[f.location === 'path' ? 'path' : 'query'][f.name] = v;
      }
      if (extra && extra.value.trim()) {
        const more = JSON.parse(extra.value);
        if (!more || Array.isArray(more) || typeof more !== 'object') throw Error('Additional filters must be an object');
        Object.assign(args.query, more);
      }
      if (useBody && useBody.checked) args.body_text = body.value;
      return args;
    };
    form.addEventListener('submit', e => { e.preventDefault(); run(); });
    return form;
  };
  const oldOpen = OS.openTool;
  OS.openTool = function (app, tool, prefill, after) {
    const action = OS.specs[app]?.actions.find(a => a.tool === tool);
    if (!action?.rest_form) return oldOpen(app, tool, prefill, after);
    if (action.available === false) return OS.toast(action.availability_note, true);
    let close, busy = false;
    const run = () => {
      if (busy) return;
      let args; try { args = form.values(); } catch (e) { return OS.toast(String(e), true); }
      // Capture the causal event synchronously; awaits happen inside OS.act.
      const pending = OS.act(tool, args, { quiet: true, refresh: true }); busy = true;
      pending.then(res => {
        close();
        OS.modal(action.title + (res.ok ? ' — Result' : ' — Error'),
          el('pre', { class: 'result', style: { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' },
            text: typeof res.result === 'string' ? res.result : JSON.stringify(res.result, null, 2) }),
          [{ label: 'Close', onclick: c => c() }]);
        after && after(res);
      }).finally(() => { busy = false; });
    };
    const form = OS.restFormFor(action, run);
    close = OS.modal(action.title, el('div', {}, el('p', { text: action.summary }), form),
      [{ label: 'Cancel', onclick: c => c() }, { label: action.kind === 'read' ? 'Retrieve' : 'Save', cls: 'primary', onclick: run }]);
  };
  OS.view('rest', function (root, ctx) {
    const q = el('input', { class: 'search', placeholder: 'Find an operation…', 'aria-label': 'Find an operation' });
    const grid = el('div', { class: 'cards' }), history = el('div', { class: 'pad' });
    function draw() {
      grid.innerHTML = '';
      for (const a of ctx.spec.actions.filter(a => (a.title + ' ' + a.summary).toLowerCase().includes(q.value.toLowerCase()))) {
        grid.append(el('button', { class: 'card tool', disabled: a.available === false,
          onclick: () => ctx.openTool(a.tool) },
          el('h4', { text: a.title }),
          a.available === false ? el('p', { text: a.availability_note }) : null,
          el('p', { text: a.summary })));
      }
    }
    q.addEventListener('input', draw); draw();
    for (const row of [...(ctx.state.responses || [])].reverse()) {
      const title = ctx.spec.actions.find(a => a.tool === row.operation)?.title || 'Operation result';
      history.append(el('details', {}, el('summary', { text: title + (row.ok ? '' : ' — Error') }),
        el('pre', { class: 'result', style: { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }, text: typeof row.result === 'string' ? row.result : JSON.stringify(row.result, null, 2) })));
    }
    root.append(el('div', { class: 'toolbar' }, q), el('div', { class: 'scroll' }, history, el('div', { class: 'pad' }, grid)));
  });
})();

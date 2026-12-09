/* FinWise front-end. All user/server text is inserted with textContent (never innerHTML),
   so transaction descriptions or chat text cannot inject markup or scripts. */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const CUR = document.body.dataset.currency || '$';
  const PALETTE = ['#0f766e', '#2563eb', '#d97706', '#c026d3', '#dc2626', '#0891b2', '#65a30d', '#7c3aed',
                   '#db2777', '#475569', '#ca8a04', '#059669', '#ea580c', '#4f46e5', '#0d9488'];
  const state = { month: null, meta: null, offset: 0, total: 0, charts: {}, convId: null, data: null };
  const PAGE = 25;

  // ----------------------------------------------------------------- helpers
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [key, val] of Object.entries(attrs || {})) {
      if (val == null || val === false) continue;
      if (key === 'class') el.className = val;
      else if (key === 'text') el.textContent = val;
      else if (key.startsWith('on')) el.addEventListener(key.slice(2), val);
      else el.setAttribute(key, val === true ? '' : val);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const clear = (el) => el.replaceChildren();
  const money = (n) => (n < 0 ? '-' : '') + CUR + Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  function csrfToken() {
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  async function api(path, { method = 'GET', json, form } = {}) {
    const opts = { method, credentials: 'same-origin', headers: { 'X-CSRFToken': csrfToken() } };
    if (json !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(json); }
    if (form) opts.body = form;
    const res = await fetch(path, opts);
    if (res.status === 401) { window.location.assign('/login/'); }
    let data = null;
    try { data = await res.json(); } catch (_) { /* not JSON */ }
    if (!res.ok) {
      const err = new Error((data && data.error) || `Request failed (${res.status})`);
      err.details = data && data.details;
      throw err;
    }
    return data;
  }

  let toastTimer;
  function toast(message) {
    const t = $('#toast');
    t.textContent = message;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 4000);
  }
  const fail = (err) => toast(err.message || 'Something went wrong.');

  /** Turn "**bold**" into <strong> nodes; everything else stays plain text. */
  function rich(text) {
    const frag = document.createDocumentFragment();
    text.split(/(\*\*[^*]+\*\*)/g).forEach((part) => {
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) frag.append(h('strong', { text: part.slice(2, -2) }));
      else if (part) frag.append(document.createTextNode(part.replace(/\*(?=\S)([^*]+)\*/g, '$1')));
    });
    return frag;
  }

  // ------------------------------------------------------------------- theme
  function applyTheme(mode) {
    document.documentElement.dataset.theme = mode;
    try { localStorage.setItem('finwise.theme', mode); } catch (_) { /* private mode */ }
    if (state.data) renderCharts(state.data);
  }
  function initTheme() {
    let saved = 'auto';
    try { saved = localStorage.getItem('finwise.theme') || 'auto'; } catch (_) { /* ignore */ }
    document.documentElement.dataset.theme = ['auto', 'light', 'dark'].includes(saved) ? saved : 'auto';
    $('#themeBtn').addEventListener('click', () => {
      const dark = matchMedia('(prefers-color-scheme: dark)').matches;
      const cur = document.documentElement.dataset.theme;
      const isDark = cur === 'dark' || (cur === 'auto' && dark);
      applyTheme(isDark ? 'light' : 'dark');
    });
  }

  // --------------------------------------------------------------- dashboard
  async function loadDashboard() {
    const q = state.month ? `?month=${encodeURIComponent(state.month)}` : '';
    const data = await api(`/api/dashboard${q}`);
    state.data = data;
    state.meta = data.meta;
    state.month = data.month;
    document.body.classList.toggle('readonly', data.meta.read_only);
    $('#readOnlyBanner').hidden = !data.meta.read_only;
    renderAll(data);
  }

  function renderAll(d) {
    renderHeader(d); renderKpis(d); renderCategories(d); renderCharts(d); renderAlerts(d);
    renderTips(d); renderForecast(d); renderRecurring(d); renderBudgets(d);
  }

  function renderHeader(d) {
    const sel = $('#monthSelect');
    clear(sel);
    d.months.forEach((m) => sel.append(h('option', { value: m, text: m, selected: m === d.month })));
    const badge = $('#engineBadge');
    const ai = d.meta.engine === 'claude';
    badge.textContent = ai ? 'AI: Claude' : 'Rule-based engine';
    badge.classList.toggle('ai', ai);
    $('#chatEngine').textContent = ai ? 'Powered by Claude with your data as tools' : 'Rule-based assistant (works offline)';
    const catSel = $('#txCategory');
    if (catSel.options.length <= 1) d.meta.categories.forEach((c) => catSel.append(h('option', { value: c, text: c })));
  }

  function delta(el, pct, previous, upIsBad) {
    el.className = 'kpi-delta';
    if (pct == null || !previous) { el.textContent = ''; return; }
    const up = pct > 0;
    el.textContent = `${up ? '▲' : pct < 0 ? '▼' : '•'} ${Math.abs(pct)}% vs ${previous}`;
    if (pct !== 0) el.classList.add((up === upIsBad) ? 'up-bad' : 'down-good');
  }

  function renderKpis(d) {
    const b = d.budget, mom = d.month_over_month;
    $('#kIncome').textContent = money(b.total_income);
    $('#kExpense').textContent = money(b.total_expense);
    $('#kBalance').textContent = money(b.balance);
    $('#kRate').textContent = `${b.savings_rate}%`;
    delta($('#kIncomeD'), mom && mom.income_change_pct, mom && mom.previous_month, false);
    delta($('#kExpenseD'), mom && mom.expense_change_pct, mom && mom.previous_month, true);
    $('#kBalanceD').textContent = b.balance >= 0 ? 'Left after expenses' : 'Overspent this month';
    $('#kStatus').textContent = { healthy: '🟢 Healthy', warning: '🟡 Below target', critical: '🔴 Critical' }[b.status];
  }

  function renderCategories(d) {
    const ul = $('#catList');
    clear(ul);
    if (!d.category_rows.length) { ul.append(h('li', { class: 'empty', text: 'No expenses this month.' })); return; }
    d.category_rows.forEach((row, i) => ul.append(h('li', {},
      h('span', { class: 'dot', 'data-i': i }), h('span', { text: row.category }),
      h('span', { class: 'num', text: money(row.amount) }), h('span', { class: 'share', text: `${row.share}%` }))));
    ul.querySelectorAll('.dot').forEach((dot) => { dot.style.background = PALETTE[Number(dot.dataset.i) % PALETTE.length]; });
  }

  function chart(name, canvasId, config) {
    if (state.charts[name]) state.charts[name].destroy();
    state.charts[name] = new Chart($(canvasId), config);
  }

  function renderCharts(d) {
    if (typeof Chart === 'undefined') return;
    Chart.defaults.color = css('--muted');
    Chart.defaults.borderColor = css('--border');
    Chart.defaults.font.family = css('--font') || 'sans-serif';
    const base = { responsive: true, maintainAspectRatio: false };

    chart('cat', '#catChart', {
      type: 'doughnut',
      data: { labels: d.category_rows.map((r) => r.category),
              datasets: [{ data: d.category_rows.map((r) => r.amount), backgroundColor: PALETTE, borderColor: css('--surface'), borderWidth: 2 }] },
      options: { ...base, cutout: '62%', plugins: { legend: { display: false },
        tooltip: { callbacks: { label: (c) => ` ${c.label}: ${money(c.parsed)}` } } } },
    });

    const days = Object.keys(d.daily_spend);
    chart('daily', '#dailyChart', {
      type: 'line',
      data: { labels: days.map((x) => x.slice(8)), datasets: [{ label: 'Spent', data: Object.values(d.daily_spend), borderColor: css('--accent'),
              backgroundColor: css('--accent-soft'), fill: true, tension: 0.3, pointRadius: 3 }] },
      options: { ...base, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${money(c.parsed.y)}` } } },
                 scales: { y: { beginAtZero: true, ticks: { callback: (v) => CUR + v } } } },
    });

    const labels = d.monthly_trend.map((m) => m.month);
    const fc = d.forecast;
    const pad = fc ? [null] : [];
    if (fc) labels.push(`${fc.month} (forecast)`);
    chart('trend', '#trendChart', {
      type: 'bar',
      data: { labels, datasets: [
        { label: 'Income', data: [...d.monthly_trend.map((m) => m.total_income), ...pad], backgroundColor: css('--accent') },
        { label: 'Expenses', data: [...d.monthly_trend.map((m) => m.total_expense), ...pad], backgroundColor: css('--danger') },
        ...(fc ? [{ label: 'Forecast', data: [...d.monthly_trend.map(() => null), fc.total.predicted], backgroundColor: css('--warn') }] : []),
      ] },
      options: { ...base, plugins: { legend: { position: 'bottom' }, tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${money(c.parsed.y)}` } } },
                 scales: { y: { beginAtZero: true, ticks: { callback: (v) => CUR + v } } } },
    });
  }

  function renderAlerts(d) {
    const box = $('#alerts');
    clear(box);
    d.alerts.forEach((a) => box.append(h('div', { class: `alert ${a.type}` }, h('span', { 'aria-hidden': 'true', text: a.icon }),
      h('div', {}, h('strong', { text: a.title }), a.message))));
  }

  function renderTips(d) {
    const box = $('#tips');
    clear(box);
    d.tips.slice(0, 4).forEach((t) => box.append(h('div', { class: 'tip' }, h('strong', { text: `${t.category}: ` }), t.tip,
      t.potential_saving ? h('span', { class: 'save', text: `  Save about ${money(t.potential_saving)}/month` }) : null)));
  }

  function renderForecast(d) {
    const box = $('#forecast');
    clear(box);
    const f = d.forecast;
    if (!f) { box.append(h('p', { class: 'empty', text: 'Add at least two months of transactions to see a forecast.' })); return; }
    const dl = h('dl', { class: 'kv' });
    Object.entries(f.categories).slice(0, 4).forEach(([c, v]) => dl.append(h('dt', { text: c }), h('dd', { text: money(v) })));
    box.append(h('p', { class: 'muted', text: `Expected spending in ${f.month}` }),
      h('p', { class: 'big', text: money(f.total.predicted) }),
      h('p', { class: 'muted', text: `Likely ${money(f.total.low)} to ${money(f.total.high)} (${f.total.months_used} months of history)` }),
      h('div', { class: 'bar-gap' }), dl, h('p', { class: 'muted', text: f.disclaimer }));
  }

  function renderRecurring(d) {
    const box = $('#recurring');
    clear(box);
    if (!d.recurring.length) { box.append(h('p', { class: 'empty', text: 'Nothing repeats monthly yet.' })); return; }
    const total = d.recurring.reduce((s, r) => s + r.monthly_cost, 0);
    const dl = h('dl', { class: 'kv' });
    d.recurring.slice(0, 7).forEach((r) => dl.append(h('dt', { text: r.description }), h('dd', { text: money(r.monthly_cost) })));
    box.append(h('p', { class: 'muted', text: `${d.recurring.length} payments, about ${money(total)} per month` }), dl);
  }

  function renderBudgets(d) {
    const bars = $('#budgetBars');
    clear(bars);
    if (!d.budgets_usage.length) bars.append(h('p', { class: 'empty', text: 'No budgets yet. Set one below.' }));
    d.budgets_usage.forEach((r) => {
      const fill = h('div');
      fill.style.width = `${Math.min(r.used_pct, 100)}%`;
      bars.append(h('div', {}, h('div', { class: 'row-between' }, h('span', { text: r.category }),
        h('span', { text: `${money(r.spent)} / ${money(r.budget)}` })), h('div', { class: `bar ${r.status}` }, fill)));
    });
    const inputs = $('#budgetInputs');
    clear(inputs);
    d.meta.expense_categories.forEach((c) => inputs.append(h('label', {}, c,
      h('input', { type: 'number', min: '0', step: '1', name: c, value: d.budgets[c] || '', placeholder: 'No limit' }))));
  }

  // ------------------------------------------------------------ transactions
  async function loadTransactions(reset) {
    if (reset) { state.offset = 0; clear($('#txBody')); }
    const p = new URLSearchParams({ limit: PAGE, offset: state.offset });
    if (state.month) p.set('month', state.month);
    if ($('#txCategory').value) p.set('category', $('#txCategory').value);
    if ($('#txSearch').value.trim()) p.set('q', $('#txSearch').value.trim());
    const res = await api(`/api/transactions?${p}`);
    state.total = res.total;
    const body = $('#txBody');
    res.transactions.forEach((t) => body.append(txRow(t)));
    state.offset += res.transactions.length;
    $('#txCount').textContent = `Showing ${state.offset} of ${res.total}`;
    $('#moreBtn').hidden = state.offset >= res.total;
    if (!res.total) body.append(h('tr', {}, h('td', { colspan: '5', class: 'empty', text: 'No transactions match.' })));
  }

  function txRow(t) {
    const select = h('select', { 'aria-label': `Category for ${t.description}`, class: 'write-only' });
    state.meta.categories.forEach((c) => select.append(h('option', { value: c, text: c, selected: c === t.category })));
    const src = h('span', { class: 'src', text: t.category_source === 'manual' || t.category_source === 'rule' ? '✓ yours' : t.category_source === 'fuzzy' ? 'guess' : '' });
    select.addEventListener('change', async () => {
      try {
        await api(`/api/transactions/${t.id}`, { method: 'PATCH', json: { category: select.value } });
        toast(`Saved. “${t.description}” will be filed under ${select.value} from now on.`);
        await loadDashboard();
        await loadTransactions(true);
      } catch (e) { fail(e); }
    });
    const readOnlyCat = h('span', { class: 'read-only-cat', text: t.category });
    readOnlyCat.hidden = !state.meta.read_only;
    select.hidden = state.meta.read_only;
    const del = h('button', { class: 'icon-btn write-only', type: 'button', 'aria-label': `Delete ${t.description}`, text: '✕' });
    del.addEventListener('click', async () => {
      if (!confirm(`Delete “${t.description}” (${money(t.amount)})?`)) return;
      try { await api(`/api/transactions/${t.id}`, { method: 'DELETE' }); toast('Transaction deleted.'); await refresh(); } catch (e) { fail(e); }
    });
    return h('tr', {}, h('td', { text: t.date }), h('td', { class: 'desc', text: t.description }),
      h('td', {}, select, readOnlyCat, src), h('td', { class: `num ${t.amount < 0 ? 'neg' : 'pos'}`, text: money(t.amount) }), h('td', {}, del));
  }

  async function refresh() { await loadDashboard(); await loadTransactions(true); }

  // ------------------------------------------------------------------ dialogs
  function wireDialog(dialog) {
    dialog.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => dialog.close()));
    dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
  }

  function initDialogs() {
    const add = $('#addDialog'), imp = $('#importDialog');
    wireDialog(add); wireDialog(imp);
    $('#addBtn').addEventListener('click', () => {
      $('#aError').textContent = '';
      $('#aDate').value = new Date().toISOString().slice(0, 10);
      add.showModal();
    });
    $('#addForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const kind = $('#addForm input[name="kind"]:checked').value;
      const amount = Math.abs(parseFloat($('#aAmount').value));
      try {
        await api('/api/transactions', { method: 'POST', json: {
          date: $('#aDate').value, description: $('#aDesc').value, amount: kind === 'expense' ? -amount : amount } });
        state.month = $('#aDate').value.slice(0, 7);
        add.close(); $('#addForm').reset(); toast('Transaction added.');
        await refresh();
      } catch (err) { $('#aError').textContent = err.message; }
    });

    $('#importBtn').addEventListener('click', () => { clear($('#iErrors')); imp.showModal(); });
    $('#importForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const form = new FormData();
      form.append('file', $('#iFile').files[0]);
      form.append('mode', $('#importForm input[name="mode"]:checked').value);
      const errs = $('#iErrors');
      clear(errs);
      try {
        const res = await api('/api/transactions/import', { method: 'POST', form });
        imp.close(); $('#importForm').reset(); state.month = null;
        toast(`Imported ${res.imported} transactions.`);
        await refresh();
      } catch (err) {
        errs.append(h('li', { text: err.message }));
        (err.details || []).forEach((d) => errs.append(h('li', { text: d })));
      }
    });
  }

  // ------------------------------------------------------------------ forms
  function initForms() {
    $('#budgetForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {};
      new FormData(e.target).forEach((v, k) => { const n = parseFloat(v); if (n > 0) payload[k] = n; });
      try { await api('/api/budgets', { method: 'PUT', json: payload }); toast('Budgets saved.'); await loadDashboard(); } catch (err) { fail(err); }
    });

    $('#savingsForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const out = $('#savingsResult');
      try {
        const p = await api('/api/savings', { method: 'POST', json: {
          goal_name: $('#sName').value, goal_amount: parseFloat($('#sAmount').value), months: parseInt($('#sMonths').value, 10),
          annual_rate: parseFloat($('#sRate').value || '0'), current_savings: parseFloat($('#sCurrent').value || '0') } });
        clear(out);
        out.className = `result ${p.achievable ? 'good' : 'bad'}`;
        out.append(h('strong', { text: p.goal }), h('p', { text: p.message }),
          h('dl', { class: 'kv' }, h('dt', { text: 'Save per month' }), h('dd', { text: money(p.monthly_needed) }),
            h('dt', { text: 'Your average surplus' }), h('dd', { text: money(p.available) }),
            h('dt', { text: 'Months at your surplus' }), h('dd', { text: p.months_to_goal == null ? 'n/a' : String(p.months_to_goal) })));
      } catch (err) { clear(out); out.className = 'result bad'; out.textContent = err.message; }
    });

    $('#monthSelect').addEventListener('change', async (e) => { state.month = e.target.value; await refresh(); });
    let timer;
    $('#txSearch').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => loadTransactions(true).catch(fail), 250); });
    $('#txCategory').addEventListener('change', () => loadTransactions(true).catch(fail));
    $('#moreBtn').addEventListener('click', () => loadTransactions(false).catch(fail));
  }

  // -------------------------------------------------------------------- chat
  const DEFAULT_CHIPS = ['How much did I spend on food?', 'What is my financial status?', 'Predict my spending next month', 'Show my subscriptions'];

  function conversationId() {
    try {
      let id = localStorage.getItem('finwise.cid');
      if (!id) { id = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2)); localStorage.setItem('finwise.cid', id); }
      return id.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 64).padEnd(8, '0');
    } catch (_) { return 'anonymous-session'; }
  }

  function addMsg(kind, content) {
    const log = $('#chatLog');
    const m = h('div', { class: `msg ${kind}` });
    m.append(typeof content === 'string' ? rich(content) : content);
    log.append(m);
    log.scrollTop = log.scrollHeight;
    return m;
  }

  function setChips(list) {
    const box = $('#chatChips');
    clear(box);
    list.slice(0, 4).forEach((q) => box.append(h('button', { class: 'chip', type: 'button', text: q, onclick: () => send(q) })));
  }

  async function send(text) {
    const input = $('#chatInput');
    const q = (text || input.value).trim();
    if (!q) return;
    input.value = '';
    addMsg('user', q);
    const typing = addMsg('bot typing', 'Thinking…');
    const btn = $('#chatForm button');
    btn.disabled = true;
    try {
      const r = await api('/api/chat', { method: 'POST', json: { query: q, conversation_id: state.convId } });
      typing.remove();
      addMsg('bot', r.response);
      setChips(r.suggestions.length ? r.suggestions : DEFAULT_CHIPS);
    } catch (err) {
      typing.remove();
      addMsg('bot', err.message);
    } finally { btn.disabled = false; input.focus(); }
  }

  function initChat() {
    state.convId = conversationId();
    $('#chatForm').addEventListener('submit', (e) => { e.preventDefault(); send(); });
    addMsg('bot', 'Hi! I\'m **FinWise** 👋 Ask me about your spending, savings, forecasts or goals. You can also ask follow-ups like “and last month?”.');
    setChips(DEFAULT_CHIPS);
  }

  // -------------------------------------------------------------------- init
  async function init() {
    initTheme(); initDialogs(); initForms(); initChat();
    try { await loadDashboard(); await loadTransactions(true); } catch (e) { fail(e); }
  }
  init();
})();

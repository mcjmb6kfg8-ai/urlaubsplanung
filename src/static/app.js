'use strict';
/* Urlaubsplanung – Frontend (ohne externe Bibliotheken) */

const S = {
  me: null, settings: {}, types: [], typeById: {}, users: [], states: {}, today: '', pending: 0, ldap: false,
  view: { start: null, months: loadPref('months', 1) },
  hidden: new Set(loadPref('hiddenTypes', [])),
  cal: null,
};

/* ================================================================ Hilfen */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function loadPref(key, def) { try { const v = localStorage.getItem('up.' + key); return v ? JSON.parse(v) : def; } catch { return def; } }
function savePref(key, val) { try { localStorage.setItem('up.' + key, JSON.stringify(val)); } catch { /* egal */ } }

const MONTHS = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'];
const WD = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa'];
const toD = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); };
const isoOf = (d) => d.toISOString().slice(0, 10);
const addDays = (s, n) => { const d = toD(s); d.setUTCDate(d.getUTCDate() + n); return isoOf(d); };
const diffDays = (a, b) => Math.round((toD(b) - toD(a)) / 86400000);
const dow = (s) => toD(s).getUTCDay();
const monthStart = (s) => s.slice(0, 8) + '01';
const addMonths = (s, n) => { const d = toD(monthStart(s)); d.setUTCMonth(d.getUTCMonth() + n); return isoOf(d); };
const fmt = (s) => (s ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}` : '');
const fmtShort = (s) => (s ? `${s.slice(8, 10)}.${s.slice(5, 7)}.` : '');
const fmtTs = (ts) => (ts ? `${fmt(ts.slice(0, 10))} ${ts.slice(11, 16)}` : '–');
const span = (a, b, half) => (a === b ? fmt(a) : `${fmt(a)} – ${fmt(b)}`) + (half ? ' (½ Tag)' : '');
const num = (n) => (Math.round((n || 0) * 10) / 10).toLocaleString('de-DE');
const isMgr = () => S.me && (S.me.role === 'teamleiter' || S.me.role === 'admin');
const isAdmin = () => S.me && S.me.role === 'admin';
const initials = (n) => (n || '?').replace(/\(.*?\)/g, '').trim().split(/\s+/).map((p) => p[0]).slice(0, 2).join('').toUpperCase();
function textOn(hex) {
  const h = (hex || '#888888').replace('#', '');
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.substr(i, 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 ? 'dark' : '';
}
const avatarColor = (id) => ['#4f7df0', '#2bb3a3', '#e2603f', '#8a63c9', '#e0a100', '#c2418f', '#14908a', '#5b6b8c'][id % 8];
const COUNT_MODE = { workdays: 'Arbeitstage', calendar: 'Kalendertage', weekend: 'Wochenend-/Feiertage' };
const ROLE = { mitarbeiter: 'Mitarbeiter/in', teamleiter: 'Teamleitung', admin: 'Administration' };

/* ================================================================ API */
async function api(method, url, data, isForm = false) {
  const opt = { method, headers: { 'X-Requested-With': 'urlaubsplaner' }, credentials: 'same-origin' };
  if (data !== undefined) {
    if (isForm) opt.body = data;
    else { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(data); }
  }
  const r = await fetch(url, opt);
  if (r.status === 401) {
    // Live-Demo (demo/demo.js) kennt keine Anmeldeseite
    if (window.UP_HOOKS && window.UP_HOOKS.unauthorized) window.UP_HOOKS.unauthorized();
    else location.href = '/login';
    throw new Error('Nicht angemeldet.');
  }
  let j = null;
  try { j = await r.json(); } catch { /* kein JSON */ }
  if (!r.ok) {
    if (j && j.must_change_pw) passwordDialog(true);
    throw new Error((j && j.error) || `Fehler ${r.status}`);
  }
  return j;
}
const GET = (url) => api('GET', url);

function toast(msg, kind = '', ms = 4200) {
  const t = document.createElement('div');
  t.className = `toast ${kind}`;
  t.textContent = msg;
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), ms);
}

/* ================================================================ Dialoge */
function modal({ title, body, buttons = [], wide = false, closable = true, onOpen, onClose }) {
  const root = document.createElement('div');
  root.className = 'modal-backdrop';
  root.innerHTML = `<div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true">
      <header><h2>${esc(title)}</h2>${closable ? '<button class="close" title="Schließen">×</button>' : ''}</header>
      <div class="body">${body}</div>
      ${buttons.length ? '<footer></footer>' : ''}</div>`;
  const m = { el: root, $: (s) => root.querySelector(s), $$: (s) => [...root.querySelectorAll(s)] };
  let closed = false;
  m.close = () => { if (closed) return; closed = true; root.remove(); document.removeEventListener('keydown', onKey); if (onClose) onClose(); };
  const onKey = (e) => { if (e.key === 'Escape' && closable && $('#modalRoot').lastElementChild === root) m.close(); };
  document.addEventListener('keydown', onKey);
  if (closable) {
    root.querySelector('.close').onclick = m.close;
    root.addEventListener('mousedown', (e) => { if (e.target === root) m.close(); });
  }
  const footer = root.querySelector('footer');
  buttons.forEach((b) => {
    if (b.spacer) { footer.appendChild(Object.assign(document.createElement('span'), { className: 'spacer' })); return; }
    const btn = document.createElement('button');
    btn.className = `btn ${b.cls || ''}`;
    btn.textContent = b.label;
    btn.onclick = async () => {
      if (!b.action) { m.close(); return; }
      btn.disabled = true;
      try { const keep = await b.action(m); if (keep !== false) m.close(); } catch (err) { toast(err.message, 'err'); } finally { btn.disabled = false; }
    };
    footer.appendChild(btn);
  });
  $('#modalRoot').appendChild(root);
  const first = root.querySelector('input:not([type=hidden]):not([disabled]), select:not([disabled]), textarea');
  if (first) setTimeout(() => first.focus(), 30);
  if (onOpen) onOpen(m);
  return m;
}

function confirmDialog(title, text, okLabel = 'OK', cls = 'primary') {
  return new Promise((resolve) => {
    modal({
      title, body: `<p>${text}</p>`, onClose: () => resolve(false),
      buttons: [{ spacer: true }, { label: 'Abbrechen' }, { label: okLabel, cls, action: () => resolve(true) }],
    });
  });
}

function showPassword(name, pw) {
  modal({
    title: 'Startpasswort',
    body: `<p>Startpasswort für <b>${esc(name)}</b> – bitte sicher weitergeben. Es muss bei der ersten Anmeldung geändert werden.</p>
           <p style="font-size:22px;font-family:Consolas,monospace;letter-spacing:.05em;background:#f3f5f9;padding:12px;border-radius:8px;text-align:center">${esc(pw)}</p>
           <p class="hint">Das Passwort wird nur jetzt angezeigt.</p>`,
    buttons: [{ spacer: true }, { label: 'Verstanden', cls: 'primary' }],
  });
}

function passwordDialog(forced = false) {
  if (forced && $('#pwForced')) return;
  modal({
    title: forced ? 'Bitte neues Passwort festlegen' : 'Passwort ändern',
    closable: !forced,
    body: `<div id="${forced ? 'pwForced' : 'pwDlg'}" style="display:grid;gap:12px">
      ${forced ? '<div class="alert info">Für dieses Konto muss vor der ersten Nutzung ein eigenes Passwort gesetzt werden.</div>' : ''}
      <label>Bisheriges Passwort<input type="password" id="pwOld" autocomplete="current-password"></label>
      <label>Neues Passwort<input type="password" id="pwNew" autocomplete="new-password"><span class="hint">Mind. 10 Zeichen, drei von: Klein-, Großbuchstaben, Ziffern, Sonderzeichen.</span></label>
      <label>Neues Passwort wiederholen<input type="password" id="pwNew2" autocomplete="new-password"></label></div>`,
    buttons: [{ spacer: true }, ...(forced ? [{ label: 'Abmelden', action: logout }] : [{ label: 'Abbrechen' }]),
      { label: 'Passwort speichern', cls: 'primary', action: async (m) => {
        if (m.$('#pwNew').value !== m.$('#pwNew2').value) throw new Error('Die neuen Passwörter stimmen nicht überein.');
        await api('POST', '/api/me/password', { old: m.$('#pwOld').value, new: m.$('#pwNew').value });
        toast('Passwort geändert.', 'ok');
        if (forced) { await boot(); }
      } }],
  });
}

async function logout() {
  if (window.UP_HOOKS && window.UP_HOOKS.logout) { window.UP_HOOKS.logout(); return; }
  try { await api('POST', '/api/logout', {}); } catch { /* egal */ }
  location.href = '/login';
}

/* ================================================================ Start & Navigation */
const ROUTES = [
  { id: 'kalender', label: 'Kalender', render: renderCalendar },
  { id: 'antraege', label: 'Anträge', render: renderRequests, show: isMgr },
  { id: 'uebersicht', label: 'Übersicht', render: renderStats },
  { id: 'protokoll', label: 'Protokoll', render: renderAudit },
  { id: 'verwaltung', label: 'Verwaltung', render: renderAdmin, show: isMgr },
];

async function boot() {
  const b = await GET('/api/bootstrap');
  Object.assign(S, { me: b.me, settings: b.settings, types: b.types, users: b.users, states: b.states, today: b.today, pending: b.pending, ldap: b.ldap, version: b.version });
  S.typeById = Object.fromEntries(S.types.map((t) => [t.id, t]));
  document.title = S.settings.app_title;
  $('#appTitle').textContent = S.settings.app_title;
  renderUserMenu();
  if (S.me.must_change_pw) { renderNav(); $('#view').innerHTML = ''; passwordDialog(true); return; }
  route();
}

async function refreshMeta() {
  const b = await GET('/api/bootstrap');
  Object.assign(S, { settings: b.settings, types: b.types, users: b.users, pending: b.pending, me: b.me });
  S.typeById = Object.fromEntries(S.types.map((t) => [t.id, t]));
  renderNav();
}

function renderNav() {
  const cur = (location.hash.slice(1).split('/')[0]) || 'kalender';
  $('#nav').innerHTML = ROUTES.filter((r) => !r.show || r.show()).map((r) =>
    `<a href="#${r.id}" class="${r.id === cur ? 'active' : ''}">${r.label}${r.id === 'antraege' && S.pending ? `<span class="badge">${S.pending}</span>` : ''}</a>`).join('');
}

function renderUserMenu() {
  const me = S.me;
  $('#userMenu').innerHTML = `<button id="umBtn"><span class="avatar" style="background:${avatarColor(me.id)}">${esc(initials(me.display_name))}</span>
     <span><span>${esc(me.display_name)}</span><span class="role">${esc(ROLE[me.role])}${me.auth_type === 'ad' ? ' · AD' : ''}</span></span></button>
     <div class="dropdown" id="umDrop">
       ${me.auth_type === 'local' ? '<button data-a="pw">Passwort ändern</button>' : ''}
       <button data-a="out">Abmelden</button>
       <div class="dd-version">Version ${esc(S.version)}</div></div>`;
  $('#umBtn').onclick = (e) => { e.stopPropagation(); $('#umDrop').classList.toggle('open'); };
  document.addEventListener('click', () => $('#umDrop') && $('#umDrop').classList.remove('open'));
  $('#umDrop').onclick = (e) => {
    const a = e.target.dataset.a;
    if (a === 'pw') passwordDialog(false);
    if (a === 'out') logout();
  };
}

async function route() {
  renderNav();
  const [id, sub] = location.hash.slice(1).split('/');
  const r = ROUTES.find((x) => x.id === (id || 'kalender') && (!x.show || x.show())) || ROUTES[0];
  const view = $('#view');
  try { await r.render(view, sub); } catch (err) { view.innerHTML = `<div class="alert">${esc(err.message)}</div>`; }
}
window.addEventListener('hashchange', route);
let resizeTimer;
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { if (S.cal && $('#planner')) { drawPlanner(); } }, 150);
});

/* ================================================================ Kalender */
async function renderCalendar(view) {
  if (!S.view.start) S.view.start = monthStart(S.today);
  const from = S.view.start;
  const to = addDays(addMonths(from, S.view.months), -1);
  const label = S.view.months === 1 ? `${MONTHS[+from.slice(5, 7) - 1]} ${from.slice(0, 4)}`
    : `${MONTHS[+from.slice(5, 7) - 1].slice(0, 3)} – ${MONTHS[+to.slice(5, 7) - 1].slice(0, 3)} ${to.slice(0, 4)}`;
  const keepScroll = $('.planner-wrap') ? { l: $('.planner-wrap').scrollLeft, t: $('.planner-wrap').scrollTop } : null;
  if (!$('#calPage')) {
    view.innerHTML = `<div id="calPage">
      <div class="cal-toolbar">
        <div class="btn-group"><button class="btn" id="prev" title="Zurück">‹</button><button class="btn" id="todayBtn">Heute</button><button class="btn" id="next" title="Weiter">›</button></div>
        <div class="period" id="period"></div>
        <div class="btn-group" id="monthsSel">${[1, 2, 3].map((n) => `<button class="btn" data-m="${n}">${n} Monat${n > 1 ? 'e' : ''}</button>`).join('')}</div>
        <span style="flex:1"></span>
        <div class="card my-summary" id="mySum" style="display:none"></div>
        <button class="btn primary" id="newEntry">+ Eintrag</button>
      </div>
      <div class="legend" id="legend"></div>
      <div class="planner-wrap"><div id="planner"><div class="loading">Lade …</div></div></div>
      <p class="hint" style="margin-top:10px">Tipp: Mit gedrückter Maustaste über mehrere Tage in einer Zeile ziehen, um einen Zeitraum einzutragen${isMgr() ? ' – in den Kalenderzeilen oben (z. B. Projekttermine) entsteht so ein Termin' : ''}. Schraffierte Balken sind noch nicht genehmigt.</p>
    </div>`;
    $('#prev').onclick = () => { S.view.start = addMonths(S.view.start, -1); renderCalendar(view); };
    $('#next').onclick = () => { S.view.start = addMonths(S.view.start, 1); renderCalendar(view); };
    $('#todayBtn').onclick = () => { S.view.start = monthStart(S.today); renderCalendar(view); };
    $('#monthsSel').onclick = (e) => {
      const n = +e.target.dataset.m; if (!n) return;
      S.view.months = n; savePref('months', n); renderCalendar(view);
    };
    $('#newEntry').onclick = () => openEntryDialog({ user_id: S.me.id, start_date: S.today, end_date: S.today });
  }
  $('#period').textContent = label;
  $$('#monthsSel .btn').forEach((b) => b.classList.toggle('active', +b.dataset.m === S.view.months));

  const [data, sum] = await Promise.all([
    GET(`/api/calendar?from=${from}&to=${to}`),
    S.users.some((u) => u.id === S.me.id) ? GET(`/api/mysummary?year=${from.slice(0, 4)}`) : Promise.resolve(null),
  ]);
  S.cal = { from, to, ...data };
  drawMySummary(sum, from.slice(0, 4));
  drawLegend();
  drawPlanner();
  if (keepScroll) { $('.planner-wrap').scrollLeft = keepScroll.l; $('.planner-wrap').scrollTop = keepScroll.t; }
}

function drawMySummary(sum, year) {
  const box = $('#mySum');
  if (!sum) { box.style.display = 'none'; return; }
  const total = sum.allowance + sum.carryover;
  const pct = (v) => (total > 0 ? Math.max(0, Math.min(100, (v / total) * 100)) : 0);
  box.style.display = 'flex';
  box.innerHTML = `<div class="seg"><div class="hbar-label"><b>Mein Urlaub ${year}</b><span class="muted">${num(total)} Tage</span></div>
      <div class="hbar" style="height:10px"><span style="width:${pct(sum.vac_approved)}%;background:#1f63c6" title="genehmigt"></span><span style="width:${pct(sum.vac_planned)}%;background:#8fbcef" title="geplant"></span></div></div>
    <div class="stat"><b>${num(sum.vac_approved)}</b><span>genehmigt</span></div>
    <div class="stat"><b>${num(sum.vac_planned)}</b><span>geplant</span></div>
    <div class="stat"><b style="color:${sum.vac_rest < 0 ? 'var(--danger)' : 'var(--ok)'}">${num(sum.vac_rest)}</b><span>Rest</span></div>`;
}

function drawLegend() {
  const used = new Set(S.cal.entries.map((e) => e.type_id));
  const types = S.types.filter((t) => t.active || used.has(t.id));
  const cals = S.cal.calendars;
  $('#legend').innerHTML = types.map((t) => `<span class="chip ${S.hidden.has(t.id) ? 'off' : ''}" data-t="${t.id}" title="Ein-/ausblenden">
      <span class="dot ${textOn(t.color)}" style="background:${t.color};${t.approve_to ? 'background-image:repeating-linear-gradient(-45deg,rgba(255,255,255,.4) 0 3px,transparent 3px 6px)' : ''}"></span>${esc(t.name)}</span>`).join('')
    + cals.map((c) => `<span class="chip cal" style="cursor:default"><span class="dot" style="background:${c.color}"></span>${esc(c.name)}</span>`).join('');
  $('#legend').onclick = (e) => {
    const chip = e.target.closest('.chip[data-t]'); if (!chip) return;
    const id = +chip.dataset.t;
    if (S.hidden.has(id)) S.hidden.delete(id); else S.hidden.add(id);
    savePref('hiddenTypes', [...S.hidden]);
    drawLegend(); drawPlanner();
  };
}

function assignLanes(items, idxOf) {
  const laneEnds = [];
  const sorted = [...items].sort((a, b) => a.start_date.localeCompare(b.start_date) || b.end_date.localeCompare(a.end_date));
  for (const it of sorted) {
    const [a, b] = idxOf(it);
    let lane = laneEnds.findIndex((end) => end < a);
    if (lane === -1) { lane = laneEnds.length; laneEnds.push(b); } else laneEnds[lane] = b;
    it._lane = lane; it._a = a; it._b = b;
  }
  return Math.max(1, laneEnds.length);
}

function drawPlanner() {
  const { from, to, entries, events, calendars, users } = S.cal;
  const days = [];
  for (let d = from; d <= to; d = addDays(d, 1)) days.push(d);
  const N = days.length;
  const idx = (s) => Math.max(0, Math.min(N - 1, diffDays(from, s)));
  const idxOf = (it) => [idx(it.start_date < from ? from : it.start_date), idx(it.end_date > to ? to : it.end_date)];
  const calById = Object.fromEntries(calendars.map((c) => [c.id, c]));

  const holidays = {};
  events.filter((e) => calById[e.calendar_id] && calById[e.calendar_id].kind === 'feiertag').forEach((e) => {
    for (let d = e.start_date; d <= e.end_date; d = addDays(d, 1)) holidays[d] = e.title;
  });
  const dayCls = days.map((d) => {
    const c = [];
    if (dow(d) === 0 || dow(d) === 6) c.push('we');
    if (holidays[d]) c.push('hol');
    if (d === S.today) c.push('today');
    if (d.endsWith('-01') && d !== from) c.push('mstart');
    return c.join(' ');
  });
  const free = days.map((d) => dow(d) === 0 || dow(d) === 6 || !!holidays[d]);
  const cells = (can) => days.map((d, i) => `<div class="cell ${dayCls[i]} ${can ? 'can' : ''}" style="grid-column:${i + 2}" data-i="${i}" ${holidays[d] ? `title="${esc(holidays[d])}"` : ''}></div>`).join('');

  // Spaltenbreite an die verfügbare Breite anpassen, damit 2 bzw. 3 Monate auch wirklich sichtbar sind
  const wrap = $('.planner-wrap');
  const nameCol = window.innerWidth <= 760 ? 140 : 190;
  const avail = (wrap ? wrap.clientWidth : 1200) - nameCol - 2;
  const dayW = Math.max(14, Math.min(48, Math.floor(avail / N)));
  const density = dayW < 20 ? 'tiny' : dayW < 27 ? 'compact' : '';
  const labelFor = (len, t) => (len * dayW >= 90 ? t.name : len * dayW >= 22 ? t.short : '');
  S.cal.dayW = dayW;
  let h = `<div class="planner ${density}" style="--cols:${N};--day-col:${dayW}px;--name-col:${nameCol}px">`;
  // Monatszeile
  h += '<div class="prow phead months"><div class="name"></div>';
  let i = 0;
  while (i < N) {
    const m = days[i].slice(0, 7);
    let j = i;
    while (j < N && days[j].slice(0, 7) === m) j++;
    h += `<div class="month" style="grid-column:${i + 2} / span ${j - i}">${MONTHS[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}</div>`;
    i = j;
  }
  h += '</div>';
  // Tageszeile
  h += `<div class="prow phead days"><div class="name">Team · ${users.length}</div>${days.map((d, k) =>
    `<div class="dh ${dayCls[k]}" style="grid-column:${k + 2}" title="${esc(WD[dow(d)] + ', ' + fmt(d) + (holidays[d] ? ' – ' + holidays[d] : ''))}"><b>${+d.slice(8)}</b><small>${WD[dow(d)]}</small></div>`).join('')}</div>`;

  // Kalenderbänder (Ferien, Projekte …)
  for (const c of calendars.filter((x) => x.kind !== 'feiertag')) {
    const evs = events.filter((e) => e.calendar_id === c.id).map((e) => ({ ...e }));
    if (!evs.length && !isMgr()) continue;
    const lanes = assignLanes(evs, idxOf);
    h += `<div class="prow band" data-cal="${c.id}" style="grid-template-rows:repeat(${lanes},20px)"><div class="name" title="${esc(c.name)}${isMgr() ? ' – Zeitraum ziehen für neuen Termin' : ''}">${c.kind === 'ferien' ? '🏖 ' : '📌 '}<span class="nm">${esc(c.name)}</span></div>${cells(isMgr())}`;
    for (const e of evs) {
      h += `<div class="ev calev ${textOn(c.color)} ${isMgr() ? 'editable' : ''} ${e.start_date < from ? 'cl' : ''} ${e.end_date > to ? 'cr' : ''}" ${isMgr() ? `data-evid="${e.id}"` : ''} style="grid-row:${e._lane + 1};grid-column:${e._a + 2} / ${e._b + 3};background:${c.color}"
        title="${esc(e.title + ' · ' + span(e.start_date, e.end_date))}">${esc(e.title)}</div>`;
    }
    h += '</div>';
  }

  // Personen
  const absentDays = days.map(() => ({}));
  for (const e of entries) {
    const t = S.typeById[e.type_id];
    if (!t || !t.absent) continue;
    for (let d = e.start_date < from ? from : e.start_date; d <= e.end_date && d <= to; d = addDays(d, 1)) {
      const k = diffDays(from, d);
      absentDays[k][e.user_id] = Math.max(absentDays[k][e.user_id] || 0, e.half_day ? 0.5 : 1);
    }
  }
  for (const u of users) {
    const evs = entries.filter((e) => e.user_id === u.id && !S.hidden.has(e.type_id)).map((e) => ({ ...e }));
    const lanes = assignLanes(evs, idxOf);
    const can = isMgr() || u.id === S.me.id;
    h += `<div class="prow user ${u.id === S.me.id ? 'me' : ''}" data-uid="${u.id}" style="grid-template-rows:repeat(${lanes},var(--lane))">
      <div class="name" title="${esc(u.display_name)}"><span class="avatar" style="background:${avatarColor(u.id)}">${esc(initials(u.display_name))}</span><span class="nm">${esc(u.display_name)}</span></div>${cells(can)}`;
    for (const e of evs) {
      const t = S.typeById[e.type_id] || { color: '#999', short: '?', name: '?' };
      const len = e._b - e._a + 1;
      const label = labelFor(len, t);
      const tip = `${t.name} · ${span(e.start_date, e.end_date, e.half_day)}${e.note ? '\n' + e.note : ''}`;
      h += `<div class="ev ${textOn(t.color)} ${t.approve_to ? 'pending' : ''} ${e.half_day ? 'half' : ''} ${e.start_date < from ? 'cl' : ''} ${e.end_date > to ? 'cr' : ''}"
        data-eid="${e.id}" style="grid-row:${e._lane + 1};grid-column:${e._a + 2} / ${e._b + 3};background-color:${t.color}" title="${esc(tip)}">${esc(label)}${e.note && len * dayW >= 160 ? ` <span style="opacity:.75;font-weight:400">· ${esc(e.note)}</span>` : ''}</div>`;
    }
    h += '</div>';
  }
  if (!users.length) h += '<div class="empty-state">Noch keine Personen im Planer. Unter Verwaltung → Benutzer anlegen.</div>';

  // Besetzung
  const min = +S.settings.min_staff || 0;
  h += `<div class="prow staff"><div class="name" title="Anwesende Personen an Arbeitstagen${min ? ` (Mindestbesetzung ${min})` : ''}">Anwesend${min ? ` (min. ${min})` : ''}</div>`;
  days.forEach((d, k) => {
    if (free[k]) { h += `<div class="sc off" style="grid-column:${k + 2}">·</div>`; return; }
    const away = absentDays[k];
    const present = users.length - Object.values(away).reduce((a, b) => a + b, 0);
    const names = users.filter((u) => away[u.id]).map((u) => u.display_name + (away[u.id] < 1 ? ' (½)' : ''));
    const cls = min && present < min ? 'bad' : min && present === min ? 'warn' : 'ok';
    h += `<div class="sc ${cls}" style="grid-column:${k + 2}" title="${esc(`${fmt(d)}: ${num(present)} von ${users.length} anwesend${names.length ? '\nAbwesend: ' + names.join(', ') : ''}`)}">${num(present)}</div>`;
  });
  h += '</div></div>';
  const planner = $('#planner');
  planner.innerHTML = h;
  wirePlanner(planner, days);
}

function wirePlanner(planner, days) {
  let drag = null;
  const mark = () => {
    $$('.cell.sel', planner).forEach((c) => c.classList.remove('sel'));
    if (!drag) return;
    const [a, b] = [Math.min(drag.i0, drag.i1), Math.max(drag.i0, drag.i1)];
    $$('.cell', drag.row).forEach((c) => { const k = +c.dataset.i; if (k >= a && k <= b) c.classList.add('sel'); });
  };
  planner.onmousedown = (e) => {
    const cell = e.target.closest('.prow.user .cell.can, .prow.band .cell.can');
    if (!cell || e.button !== 0) return;
    const row = cell.closest('.prow');
    drag = { row, uid: +row.dataset.uid, cal: +row.dataset.cal, i0: +cell.dataset.i, i1: +cell.dataset.i };
    mark();
    e.preventDefault();
  };
  planner.onmouseover = (e) => {
    if (!drag) return;
    const cell = e.target.closest('.cell');
    if (cell && cell.closest('.prow') === drag.row) { drag.i1 = +cell.dataset.i; mark(); }
  };
  document.onmouseup = () => {
    if (!drag) return;
    const [a, b] = [Math.min(drag.i0, drag.i1), Math.max(drag.i0, drag.i1)];
    const { uid, cal } = drag;
    drag = null;
    if (cal) openEventDialog({ calendar_id: cal, start_date: days[a], end_date: days[b] }, afterChange, () => mark());
    else openEntryDialog({ user_id: uid, start_date: days[a], end_date: days[b] }, () => mark());
  };
  planner.onclick = (e) => {
    const cev = e.target.closest('.ev[data-evid]');
    if (cev) {
      const ev = S.cal.events.find((x) => x.id === +cev.dataset.evid);
      if (ev) openEventDialog(ev, afterChange);
      return;
    }
    const ev = e.target.closest('.ev[data-eid]');
    if (!ev) return;
    const entry = S.cal.entries.find((x) => x.id === +ev.dataset.eid);
    if (entry) openEntryDialog(entry);
  };
}

/* ================================================================ Kalendertermin-Dialog */
async function openEventDialog(ev, onSaved, onClose) {
  const isNew = !ev.id;
  const cals = await GET('/api/calendar-list');
  const KIND = { feiertag: 'Feiertage', ferien: 'Ferien', sonstig: 'Sonstiges' };
  const buttons = [];
  if (!isNew) {
    buttons.push({ label: 'Löschen', cls: 'danger', action: async () => {
      if (!(await confirmDialog('Termin löschen?', `„${esc(ev.title)}“ wird gelöscht. Die Löschung wird protokolliert.`, 'Löschen', 'danger'))) return false;
      await api('DELETE', `/api/events/${ev.id}`);
      toast('Termin gelöscht.', 'ok');
      if (onSaved) await onSaved();
    } });
  }
  buttons.push({ spacer: true }, { label: 'Abbrechen' }, { label: isNew ? 'Eintragen' : 'Speichern', cls: 'primary', action: async (m) => {
    const payload = { calendar_id: +m.$('#evCal').value, title: m.$('#evTitle').value, start_date: m.$('#evStart').value, end_date: m.$('#evEnd').value };
    if (isNew) await api('POST', `/api/calendars/${payload.calendar_id}/events`, payload);
    else await api('PUT', `/api/events/${ev.id}`, payload);
    toast(isNew ? 'Termin eingetragen.' : 'Termin gespeichert.', 'ok');
    if (onSaved) await onSaved();
  } });
  modal({
    title: isNew ? 'Neuer Termin' : 'Termin bearbeiten',
    onClose,
    body: `<div class="form-grid">
        <label class="full">Kalender<span class="inline"><span class="swatch" id="evSwatch" style="width:22px;height:22px;margin:0"></span>
          <select id="evCal" style="flex:1">${cals.map((c) => `<option value="${c.id}" ${c.id === ev.calendar_id ? 'selected' : ''}>${esc(c.name)} (${KIND[c.kind]}${c.visible ? '' : ', ausgeblendet'})</option>`).join('')}</select></span></label>
        <label class="full">Bezeichnung<input type="text" id="evTitle" maxlength="200" value="${esc(ev.title || '')}" placeholder="z. B. Go-Live, Change-Freeze, Abteilungsmeeting"></label>
        <label>Von<input type="date" id="evStart" value="${ev.start_date}"></label>
        <label>Bis<input type="date" id="evEnd" value="${ev.end_date}"></label>
      </div>`,
    buttons,
    onOpen: (m) => {
      const upd = () => { const c = cals.find((x) => x.id === +m.$('#evCal').value); m.$('#evSwatch').style.background = c ? c.color : '#ccc'; };
      m.$('#evCal').addEventListener('change', upd);
      m.$('#evStart').addEventListener('change', () => { if (m.$('#evEnd').value < m.$('#evStart').value) m.$('#evEnd').value = m.$('#evStart').value; });
      upd();
      setTimeout(() => m.$('#evTitle').focus(), 40);
    },
  });
}

function calendarDialog(onSaved) {
  modal({
    title: 'Neuer Kalender',
    body: `<div class="form-grid">
        <label class="full">Name<input type="text" id="ncName" maxlength="80" placeholder="z. B. Projekttermine, Change-Freeze, Abteilungstermine"></label>
        <label>Art<select id="ncKind"><option value="sonstig">Sonstiges (Band über dem Team)</option><option value="ferien">Ferien (Band über dem Team)</option><option value="feiertag">Feiertage (freie Tage)</option></select></label>
        <label>Farbe<input type="color" id="ncColor" value="#7aa6c2"></label>
        <div class="full hint">Termine trägst du danach direkt im Kalender ein: in der Zeile des Kalenders einen Zeitraum ziehen. Alternativ hier unter „Termine“.</div>
      </div>`,
    buttons: [{ spacer: true }, { label: 'Abbrechen' }, { label: 'Anlegen', cls: 'primary', action: async (m) => {
      await api('POST', '/api/calendars', { name: m.$('#ncName').value, kind: m.$('#ncKind').value, color: m.$('#ncColor').value });
      toast('Kalender angelegt.', 'ok');
      if (onSaved) await onSaved();
    } }],
    onOpen: (m) => {
      m.$('#ncKind').addEventListener('change', () => { m.$('#ncColor').value = { ferien: '#f4a261', feiertag: '#e5484d', sonstig: '#7aa6c2' }[m.$('#ncKind').value]; });
    },
  });
}

/* ================================================================ Eintrag-Dialog */
function canEditEntry(e) {
  if (isMgr()) return true;
  const t = S.typeById[e.type_id];
  return e.user_id === S.me.id && t && !t.restricted;
}

function openEntryDialog(entry, onClose) {
  const isNew = !entry.id;
  const editable = isNew || canEditEntry(entry);
  const curType = S.typeById[entry.type_id];
  const users = isMgr() ? [...S.users] : S.users.filter((u) => u.id === S.me.id);
  if (!users.some((u) => u.id === entry.user_id)) {
    const u = (S.cal && S.cal.users.find((x) => x.id === entry.user_id)) || (entry.user_id === S.me.id ? S.me : null);
    if (u) users.push(u);
  }
  const types = S.types.filter((t) => (t.active || t.id === entry.type_id) && (isMgr() || !t.restricted || t.id === entry.type_id));
  const defType = entry.type_id || (S.types.find((t) => t.vacation === 'geplant' && t.active) || types[0] || {}).id;
  const dis = editable ? '' : 'disabled';

  const meta = isNew ? '' : `<div class="meta">
      Angelegt von <b>${esc(entry.created_by_name || '–')}</b> am ${fmtTs(entry.created_at)}
      ${entry.updated_at ? `<br>Zuletzt geändert von <b>${esc(entry.updated_by_name || '–')}</b> am ${fmtTs(entry.updated_at)}` : ''}
      ${entry.approved_at ? `<br>Genehmigt von <b>${esc(entry.approved_by_name || '–')}</b> am ${fmtTs(entry.approved_at)}` : ''}</div>`;
  const buttons = [];
  if (!isNew && editable) {
    buttons.push({ label: 'Löschen', cls: 'danger', action: async () => {
      if (!(await confirmDialog('Eintrag löschen?', 'Der Eintrag wird entfernt. Die Löschung wird protokolliert.', 'Löschen', 'danger'))) return false;
      await api('DELETE', `/api/entries/${entry.id}`);
      toast('Eintrag gelöscht.', 'ok');
      await afterChange();
    } });
  }
  buttons.push({ spacer: true });
  if (!isNew && isMgr() && curType && curType.approve_to) {
    buttons.push({ label: 'Genehmigen', cls: 'ok', action: async () => {
      await api('POST', `/api/entries/${entry.id}/approve`, {});
      toast('Genehmigt.', 'ok');
      await afterChange();
    } });
  }
  buttons.push({ label: editable ? 'Abbrechen' : 'Schließen' });
  if (editable) {
    buttons.push({ label: isNew ? 'Eintragen' : 'Speichern', cls: 'primary', action: async (m) => {
      const payload = {
        user_id: +m.$('#fUser').value, type_id: +m.$('#fType').value, start_date: m.$('#fStart').value,
        end_date: m.$('#fEnd').value, half_day: m.$('#fHalf').checked, note: m.$('#fNote').value,
      };
      const res = isNew ? await api('POST', '/api/entries', payload) : await api('PUT', `/api/entries/${entry.id}`, payload);
      toast(isNew ? 'Eintrag gespeichert.' : res.unchanged ? 'Keine Änderung.' : 'Änderung gespeichert.', 'ok');
      (res.warnings || []).forEach((w) => toast('Hinweis: ' + w, 'warn', 8000));
      await afterChange();
    } });
  }

  modal({
    onClose,
    title: isNew ? 'Neuer Eintrag' : editable ? 'Eintrag bearbeiten' : 'Eintrag',
    body: `<div class="form-grid">
        <label class="full">Person<select id="fUser" ${dis} ${isMgr() ? '' : 'disabled'}>${users.map((u) => `<option value="${u.id}" ${u.id === entry.user_id ? 'selected' : ''}>${esc(u.display_name)}</option>`).join('')}</select></label>
        <label class="full">Art<span class="inline"><span class="swatch" id="fSwatch" style="width:22px;height:22px;margin:0"></span>
          <select id="fType" ${dis} style="flex:1">${types.map((t) => `<option value="${t.id}" ${t.id === defType ? 'selected' : ''}>${esc(t.name)}${t.approve_to ? ' (Antrag)' : ''}</option>`).join('')}</select></span></label>
        <label>Von<input type="date" id="fStart" value="${entry.start_date}" ${dis}></label>
        <label>Bis<input type="date" id="fEnd" value="${entry.end_date}" ${dis}></label>
        <label class="check"><input type="checkbox" id="fHalf" ${entry.half_day ? 'checked' : ''} ${dis}> Halber Tag</label>
        <div class="right"><span class="daycount" id="fCount">…</span></div>
        <label class="full">Notiz<textarea id="fNote" maxlength="500" ${dis} placeholder="z. B. Migration Cluster XY, Ticketnummer …">${esc(entry.note || '')}</textarea></label>
        <div class="full hint" id="fHint"></div>
      </div>${meta}`,
    buttons,
    onOpen: (m) => {
      let timer;
      const upd = () => {
        const t = S.typeById[+m.$('#fType').value];
        m.$('#fSwatch').style.background = t ? t.color : '#ccc';
        const single = m.$('#fStart').value && m.$('#fStart').value === m.$('#fEnd').value;
        m.$('#fHalf').disabled = !editable || !single;
        if (!single) m.$('#fHalf').checked = false;
        const hints = [];
        if (t && t.approve_to) hints.push(`Wird als Antrag eingetragen und muss von der Teamleitung genehmigt werden (→ „${(S.typeById[t.approve_to] || {}).name || ''}“).`);
        if (t && t.restricted && !isMgr()) hints.push('Nur Teamleitung/Administration kann diesen Eintrag ändern.');
        m.$('#fHint').textContent = hints.join(' ');
        clearTimeout(timer);
        timer = setTimeout(async () => {
          const s = m.$('#fStart').value; const e = m.$('#fEnd').value;
          if (!s || !e || !t) return;
          if (e < s) { m.$('#fCount').textContent = 'Ende vor Beginn'; return; }
          try {
            const r = await GET(`/api/count?type_id=${t.id}&start=${s}&end=${e}&half=${m.$('#fHalf').checked ? 1 : 0}`);
            m.$('#fCount').textContent = `${num(r.days)} ${COUNT_MODE[r.mode]}`;
          } catch { /* egal */ }
        }, 150);
      };
      m.$('#fStart').addEventListener('change', () => { if (m.$('#fEnd').value < m.$('#fStart').value) m.$('#fEnd').value = m.$('#fStart').value; upd(); });
      ['#fEnd', '#fType', '#fHalf'].forEach((s) => m.$(s).addEventListener('change', upd));
      upd();
    },
  });
}

async function afterChange() {
  await refreshMeta();
  await route();
}

/* ================================================================ Anträge */
async function renderRequests(view) {
  view.innerHTML = '<div class="loading">Lade …</div>';
  const data = await GET('/api/requests');
  view.innerHTML = `<div class="page-head"><h1>Offene Anträge</h1><span class="pill">${data.items.length}</span><span class="spacer"></span>
      ${data.min_staff ? `<span class="hint">Mindestbesetzung: ${data.min_staff} Personen</span>` : '<span class="hint">Keine Mindestbesetzung festgelegt (Verwaltung → Einstellungen)</span>'}</div>
    <div class="card" style="padding:0">${data.items.length ? `<div class="table-wrap"><table class="tbl">
      <thead><tr><th>Person</th><th>Art</th><th>Zeitraum</th><th class="num">Tage</th><th>Ebenfalls abwesend</th><th>Besetzung</th><th>Notiz</th><th>Beantragt</th><th></th></tr></thead>
      <tbody>${data.items.map((r) => `<tr>
        <td><b>${esc(r.display_name)}</b></td>
        <td><span class="swatch" style="background:${(S.typeById[r.type_id] || {}).color}"></span>${esc(r.type_name)}</td>
        <td class="nowrap">${span(r.start_date, r.end_date, r.half_day)}</td>
        <td class="num">${num(r.days)}</td>
        <td class="small">${r.also_absent.length ? esc(r.also_absent.join(', ')) : '<span class="muted">–</span>'}</td>
        <td>${r.min_present == null ? '<span class="muted">–</span>' : `<span class="pill ${r.below_min ? 'bad' : 'ok'}">min. ${num(r.min_present)} anwesend</span>`}</td>
        <td class="small">${esc(r.note || '')}</td>
        <td class="small nowrap">${esc(r.created_by_name || '')}<br><span class="muted">${fmtTs(r.created_at)}</span></td>
        <td class="nowrap right"><button class="btn sm ok" data-ok="${r.id}">Genehmigen</button> <button class="btn sm danger" data-no="${r.id}">Ablehnen</button></td>
      </tr>`).join('')}</tbody></table></div>` : '<div class="empty-state">🎉 Keine offenen Anträge.</div>'}</div>`;
  view.onclick = async (e) => {
    const ok = e.target.dataset.ok; const no = e.target.dataset.no;
    if (ok) {
      try { await api('POST', `/api/entries/${ok}/approve`, {}); toast('Genehmigt.', 'ok'); await afterChange(); } catch (err) { toast(err.message, 'err'); }
    }
    if (no) {
      modal({
        title: 'Antrag ablehnen',
        body: '<label>Begründung (optional, wird protokolliert)<textarea id="rReason" maxlength="300"></textarea></label>',
        buttons: [{ spacer: true }, { label: 'Abbrechen' }, { label: 'Ablehnen', cls: 'danger', action: async (m) => {
          await api('POST', `/api/entries/${no}/reject`, { reason: m.$('#rReason').value });
          toast('Antrag abgelehnt.', 'ok'); await afterChange();
        } }],
      });
    }
  };
}

/* ================================================================ Übersicht / Statistik */
async function renderStats(view) {
  const year = S.statsYear || +S.today.slice(0, 4);
  const data = await GET(`/api/stats?year=${year}`);
  const vac = !!data.show_vacation;
  const rows = data.rows.filter((r) => r.in_planner || r.vac_approved || r.vac_planned || Object.values(r.per_type).some((v) => v));
  const vacTypes = new Set(S.types.filter((t) => t.vacation).map((t) => t.id));
  const cols = data.types.filter((t) => !vacTypes.has(t.id) && rows.some((r) => r.per_type[t.id]));
  const dutyTypes = S.types.filter((t) => t.duty).map((t) => t.name);
  const sum = (f) => rows.reduce((a, r) => a + f(r), 0);
  const maxDuty = Math.max(1, ...rows.map((r) => r.duty_weekends));
  const limit = data.weekend_limit || 0;
  const warnings = rows.flatMap((r) => r.duty_weekend_warn.map((q) => ({ name: r.display_name, q, n: r.duty_weekends_q[q - 1] })));
  const curQ = +S.today.slice(0, 4) === year ? Math.floor((+S.today.slice(5, 7) - 1) / 3) + 1 : 0;
  const maxCol = Object.fromEntries(cols.map((t) => [t.id, Math.max(0, ...rows.map((r) => r.per_type[t.id] || 0))]));
  const years = [];
  for (let y = +S.today.slice(0, 4) - 3; y <= +S.today.slice(0, 4) + 1; y++) years.push(y);

  view.innerHTML = `<div class="page-head"><h1>Übersicht ${year}</h1>
      <select id="yearSel">${years.map((y) => `<option ${y === year ? 'selected' : ''}>${y}</option>`).join('')}</select>
      <span class="spacer"></span><a class="btn" href="/api/stats.csv?year=${year}">⬇ CSV-Export</a></div>
    ${isMgr() ? `<div class="grid-cards">
      <div class="kpi"><div class="label">Urlaub genehmigt</div><div class="value">${num(sum((r) => r.vac_approved))} <small>Tage</small></div></div>
      <div class="kpi"><div class="label">Urlaub beantragt</div><div class="value">${num(sum((r) => r.vac_planned))} <small>Tage</small></div></div>
      <div class="kpi"><div class="label">Resturlaub Team</div><div class="value">${num(sum((r) => r.vac_rest))} <small>Tage</small></div></div>
      <div class="kpi"><div class="label">Wochenenddienste</div><div class="value">${num(sum((r) => r.duty_weekends))} <small>WE</small></div></div>
    </div>` : ''}
    ${warnings.length ? `<div class="alert warn" style="margin:0 0 14px"><b>⚠ Mehr als ${limit} Wochenenddienste im Quartal:</b>
      ${warnings.map((w) => `${esc(w.name)} – Q${w.q}: ${w.n} WE`).join(' · ')}</div>` : ''}
    <div class="card" style="padding:0"><div class="table-wrap"><table class="tbl">
      <thead><tr><th>Name</th>${vac ? '<th class="bar-cell">Urlaub</th><th class="num">Anspruch</th><th class="num">Genehmigt</th><th class="num">Geplant</th><th class="num">Rest</th>' : ''}
        <th class="bar-cell" title="Wochenenden mit: ${esc(dutyTypes.join(', '))} – ein Wochenende zählt einmal">WE-Dienste</th>
        ${[1, 2, 3, 4].map((q) => `<th class="num qcol ${q === curQ ? 'cur' : ''}" title="Wochenenddienste im ${q}. Quartal (Grenze ${limit || '–'})">Q${q}</th>`).join('')}
        <th class="num" title="Feiertage Mo–Fr mit Dienst">FT-Dienste</th>
        ${cols.map((t) => `<th class="num" title="${esc(COUNT_MODE[t.count_mode])}"><span class="swatch" style="background:${t.color}"></span>${esc(t.name)}</th>`).join('')}</tr></thead>
      <tbody>${rows.map((r) => {
        const total = r.allowance + r.carryover;
        const p = (v) => (total > 0 ? Math.max(0, Math.min(100, (v / total) * 100)) : 0);
        return `<tr class="${r.active ? '' : 'inactive'}">
          <td class="nowrap"><b>${esc(r.display_name)}</b></td>
          ${vac ? `<td class="bar-cell"><div class="hbar"><span style="width:${p(r.vac_approved)}%;background:#1f63c6"></span><span style="width:${p(r.vac_planned)}%;background:#8fbcef"></span></div></td>
          <td class="num">${num(r.allowance)}${r.carryover ? `<span class="muted small"> +${num(r.carryover)}</span>` : ''}</td>
          <td class="num">${num(r.vac_approved)}</td><td class="num">${num(r.vac_planned)}</td>
          <td class="num"><b style="color:${r.vac_rest < 0 ? 'var(--danger)' : 'inherit'}">${num(r.vac_rest)}</b></td>` : ''}
          <td class="bar-cell"><div class="hbar-label"><span></span><span>${r.duty_weekends}</span></div><div class="hbar"><span style="width:${(r.duty_weekends / maxDuty) * 100}%;background:#b3261e"></span></div></td>
          ${r.duty_weekends_q.map((n, i) => {
            const over = r.duty_weekend_warn.includes(i + 1);
            const atLimit = limit && n === limit;
            return `<td class="num qcol ${i + 1 === curQ ? 'cur' : ''}">${over ? `<span class="pill bad" title="Mehr als ${limit} Wochenenddienste">⚠ ${n}</span>`
              : atLimit ? `<span class="pill warn" title="Grenze erreicht">${n}</span>` : n ? n : '<span class="muted">–</span>'}</td>`;
          }).join('')}
          <td class="num">${r.duty_holidays || '<span class="muted">–</span>'}</td>
          ${cols.map((t) => { const v = r.per_type[t.id] || 0; return `<td class="num" style="${v && v === maxCol[t.id] && rows.length > 1 ? 'font-weight:700' : ''}">${v ? num(v) : '<span class="muted">–</span>'}</td>`; }).join('')}
        </tr>`;
      }).join('') || `<tr><td colspan="${(vac ? 12 : 7) + cols.length}" class="empty-state">Keine Daten.</td></tr>`}</tbody></table></div></div>
    <p class="hint" style="margin-top:10px">${vac ? 'Urlaub zählt in Arbeitstagen (ohne Wochenenden und aktive Feiertage). ' : ''}Spaltenköpfe zeigen beim Überfahren die Zählweise.
      WE-Dienste = Wochenenden mit ${esc(dutyTypes.join(', ') || '–')}; ein Wochenende zählt einmal, auch wenn Samstag und Sonntag belegt sind (Zuordnung zum Quartal über den Samstag).
      ${limit ? `Ab ${limit + 1} Wochenenden im Quartal wird gewarnt (Verwaltung → Einstellungen).` : ''} FT-Dienste = Feiertage Mo–Fr mit Dienst.${vac ? '' : ' Angezeigt werden nur die eigenen Einsätze; Urlaubszahlen sieht die Teamleitung.'}</p>`;
  $('#yearSel').onchange = (e) => { S.statsYear = +e.target.value; renderStats(view); };
}

/* ================================================================ Protokoll */
const ACTIONS = {
  entry_create: 'Eintrag angelegt', entry_update: 'Eintrag geändert', entry_delete: 'Eintrag gelöscht', entry_approve: 'Genehmigt',
  entry_reject: 'Abgelehnt', login: 'Anmeldung', logout: 'Abmeldung', login_failed: 'Anmeldung fehlgeschlagen', password_change: 'Passwort geändert',
  user_create: 'Benutzer angelegt', user_update: 'Benutzer geändert', user_password_reset: 'Passwort zurückgesetzt', allowance_update: 'Urlaubsanspruch',
  type_create: 'Art angelegt', type_update: 'Art geändert', type_delete: 'Art gelöscht', calendar_import: 'Kalenderimport',
  calendar_generate: 'Feiertage erzeugt', calendar_create: 'Kalender angelegt',
  event_create: 'Termin angelegt', event_update: 'Termin geändert', event_delete: 'Termin gelöscht', calendar_update: 'Kalender geändert', calendar_delete: 'Kalender gelöscht',
  settings_update: 'Einstellungen', stats_export: 'Export', demo: 'Demo',
};
const ACTION_FILTERS = [['', 'Alle Aktionen'], ['entry_', 'Einträge'], ['entry_approve', 'Genehmigungen'], ['entry_reject', 'Ablehnungen'], ['log', 'An-/Abmeldungen'],
  ['user_', 'Benutzer'], ['allowance', 'Urlaubsanspruch'], ['type_', 'Eintragsarten'], ['calendar_', 'Kalender'], ['event_', 'Kalendertermine'], ['settings', 'Einstellungen']];

async function renderAudit(view) {
  const f = S.auditFilter || (S.auditFilter = { q: '', action: '', user: '', from: '', to: '', page: 1 });
  const peopleList = isMgr() ? await GET('/api/users') : [];
  view.innerHTML = `<div class="page-head"><h1>Protokoll</h1><span class="hint">${isMgr() ? 'Alle Änderungen und Anmeldungen – unveränderlich gespeichert.' : 'Änderungen an den eigenen Einträgen und eigene Aktionen.'}</span></div>
    <div class="card" style="margin-bottom:14px"><div class="inline">
      <input type="text" id="aQ" placeholder="Suchen …" value="${esc(f.q)}" style="min-width:220px">
      <select id="aAct">${ACTION_FILTERS.map(([v, l]) => `<option value="${v}" ${v === f.action ? 'selected' : ''}>${l}</option>`).join('')}</select>
      ${isMgr() ? `<select id="aUser"><option value="">Alle Personen</option>${peopleList.map((u) => `<option value="${u.id}" ${String(u.id) === String(f.user) ? 'selected' : ''}>${esc(u.display_name)}</option>`).join('')}</select>` : ''}
      <label class="check">von <input type="date" id="aFrom" value="${f.from}"></label>
      <label class="check">bis <input type="date" id="aTo" value="${f.to}"></label>
      <button class="btn primary" id="aGo">Filtern</button></div></div>
    <div class="card" style="padding:0" id="aList"><div class="loading">Lade …</div></div>`;
  const load = async () => {
    const p = new URLSearchParams({ q: f.q, action: f.action, user: f.user, from: f.from, to: f.to, page: f.page });
    const d = await GET('/api/audit?' + p);
    $('#aList').innerHTML = `<div class="table-wrap"><table class="tbl"><thead><tr><th style="width:140px">Zeitpunkt</th><th>Benutzer</th><th>Aktion</th><th>Beschreibung</th><th></th></tr></thead><tbody>
      ${d.items.map((r) => `<tr><td class="nowrap small">${fmtTs(r.ts)}</td><td class="nowrap">${esc(r.actor_name || 'System')}</td>
        <td><span class="act ${r.action}">${esc(ACTIONS[r.action] || r.action)}</span></td><td>${esc(r.summary)}</td>
        <td class="right nowrap">${r.details ? `<button class="btn sm ghost" data-det="${r.id}">Details</button>` : ''}</td></tr>
        <tr id="det${r.id}" style="display:none"><td></td><td colspan="4">${renderDetails(r)}</td></tr>`).join('') || '<tr><td colspan="5" class="empty-state">Keine Einträge.</td></tr>'}
      </tbody></table></div>
      <div class="pager" style="padding:0 14px 14px"><span class="muted small">${d.total} Einträge · Seite ${d.page} von ${d.pages}</span>
        <button class="btn sm" id="pPrev" ${d.page <= 1 ? 'disabled' : ''}>‹</button><button class="btn sm" id="pNext" ${d.page >= d.pages ? 'disabled' : ''}>›</button></div>`;
    $('#pPrev').onclick = () => { f.page--; load(); };
    $('#pNext').onclick = () => { f.page++; load(); };
  };
  const apply = () => {
    Object.assign(f, { q: $('#aQ').value, action: $('#aAct').value, user: $('#aUser') ? $('#aUser').value : '', from: $('#aFrom').value, to: $('#aTo').value, page: 1 });
    load();
  };
  $('#aGo').onclick = apply;
  $('#aQ').onkeydown = (e) => { if (e.key === 'Enter') apply(); };
  $('#aList').onclick = (e) => { const id = e.target.dataset.det; if (id) { const row = $('#det' + id); row.style.display = row.style.display === 'none' ? '' : 'none'; } };
  await load();
}

function renderDetails(r) {
  const d = r.details;
  if (!d) return '';
  const val = (v) => (v === null || v === undefined || v === '' ? '<span class="muted">–</span>' : esc(typeof v === 'object' ? JSON.stringify(v) : v));
  let h = '';
  if (d.vorher && d.nachher) {
    const keys = [...new Set([...Object.keys(d.vorher), ...Object.keys(d.nachher)])];
    h += `<table class="diff"><tr><th>Feld</th><th>Vorher</th><th>Nachher</th></tr>${keys.map((k) =>
      `<tr class="${JSON.stringify(d.vorher[k]) !== JSON.stringify(d.nachher[k]) ? 'chg' : ''}"><td>${esc(k)}</td><td>${val(d.vorher[k])}</td><td>${val(d.nachher[k])}</td></tr>`).join('')}</table>`;
  } else {
    const obj = d.neu || d.vorher || d;
    h += `<table class="diff">${Object.entries(obj).map(([k, v]) => `<tr><th>${esc(k)}</th><td>${val(v)}</td></tr>`).join('')}</table>`;
  }
  const rest = Object.entries(d).filter(([k]) => !['vorher', 'nachher', 'neu'].includes(k));
  if ((d.vorher || d.neu) && rest.length) h += `<table class="diff">${rest.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${val(v)}</td></tr>`).join('')}</table>`;
  if (r.ip) h += `<div class="hint" style="margin-top:4px">IP: ${esc(r.ip)}</div>`;
  return h;
}

/* ================================================================ Verwaltung */
async function renderAdmin(view, sub) {
  const tabs = [
    ['benutzer', 'Benutzer', isAdmin], ['anspruch', 'Urlaubsanspruch', isMgr], ['arten', 'Eintragsarten', isAdmin],
    ['kalender', 'Kalender & Import', isAdmin], ['einstellungen', 'Einstellungen', isAdmin],
  ].filter((t) => t[2]());
  const cur = tabs.find((t) => t[0] === sub) ? sub : tabs[0][0];
  view.innerHTML = `<div class="page-head"><h1>Verwaltung</h1></div>
    <div class="subtabs">${tabs.map(([id, l]) => `<a href="#verwaltung/${id}" class="${id === cur ? 'active' : ''}">${l}</a>`).join('')}</div><div id="adm"></div>`;
  const box = $('#adm');
  if (cur === 'benutzer') await admUsers(box);
  if (cur === 'anspruch') await admAllowances(box);
  if (cur === 'arten') await admTypes(box);
  if (cur === 'kalender') await admCalendars(box);
  if (cur === 'einstellungen') await admSettings(box);
}

/* ---------- Benutzer */
async function admUsers(box) {
  const users = await GET('/api/users');
  box.innerHTML = `<div class="inline" style="margin-bottom:12px"><button class="btn primary" id="uNew">+ Benutzer</button>
      <span class="hint">Benutzer werden nicht gelöscht, sondern deaktiviert – so bleiben Einträge und Protokoll vollständig.</span></div>
    <div class="card" style="padding:0"><div class="table-wrap"><table class="tbl"><thead><tr><th>Name</th><th>Benutzername</th><th>Anmeldung</th><th>Rolle</th><th>Im Planer</th><th class="num">Jahresurlaub</th><th>Letzte Anmeldung</th><th>Status</th><th></th></tr></thead>
    <tbody>${users.map((u) => `<tr class="${u.active ? '' : 'inactive'}">
      <td><span class="inline"><span class="avatar" style="width:26px;height:26px;font-size:10px;background:${avatarColor(u.id)}">${esc(initials(u.display_name))}</span><b>${esc(u.display_name)}</b></span></td>
      <td>${esc(u.username)}</td><td><span class="pill ${u.auth_type === 'ad' ? 'ad' : ''}">${u.auth_type === 'ad' ? 'AD' : 'Lokal'}</span>${u.must_change_pw ? ' <span class="pill warn">PW-Wechsel</span>' : ''}</td>
      <td><span class="pill ${u.role}">${esc(u.role_label)}</span></td><td>${u.in_planner ? '✓' : '–'}</td><td class="num">${num(u.default_allowance)}</td>
      <td class="small">${fmtTs(u.last_login)}</td><td>${u.active ? '<span class="pill ok">aktiv</span>' : '<span class="pill">deaktiviert</span>'}</td>
      <td class="right nowrap"><button class="btn sm" data-edit="${u.id}">Bearbeiten</button>${u.auth_type === 'local' ? ` <button class="btn sm ghost" data-reset="${u.id}">Passwort zurücksetzen</button>` : ''}</td></tr>`).join('')}</tbody></table></div></div>`;
  $('#uNew').onclick = () => userDialog(null, box);
  box.onclick = async (e) => {
    const id = +e.target.dataset.edit || +e.target.dataset.reset;
    if (!id) return;
    const u = users.find((x) => x.id === id);
    if (e.target.dataset.edit) userDialog(u, box);
    if (e.target.dataset.reset) {
      if (!(await confirmDialog('Passwort zurücksetzen?', `Für <b>${esc(u.display_name)}</b> wird ein neues Startpasswort erzeugt.`, 'Zurücksetzen'))) return;
      try { const r = await api('POST', `/api/users/${id}/reset_password`, {}); showPassword(u.display_name, r.temp_password); } catch (err) { toast(err.message, 'err'); }
    }
  };
}

function userDialog(u, box) {
  const isNew = !u;
  u = u || { username: '', display_name: '', email: '', auth_type: S.ldap ? 'ad' : 'local', role: 'mitarbeiter', active: 1, in_planner: 1, sort_order: 0, default_allowance: 30 };
  modal({
    title: isNew ? 'Neuer Benutzer' : `Benutzer: ${u.display_name}`,
    body: `<div class="form-grid">
      <label>Anzeigename<input type="text" id="uName" value="${esc(u.display_name)}" placeholder="Max Mustermann"></label>
      <label>Benutzername<input type="text" id="uUser" value="${esc(u.username)}" placeholder="${S.ldap ? 'Windows-Anmeldename (sAMAccountName)' : 'max.mustermann'}"></label>
      <label>E-Mail<input type="email" id="uMail" value="${esc(u.email || '')}"></label>
      <label>Anmeldung<select id="uAuth"><option value="local" ${u.auth_type === 'local' ? 'selected' : ''}>Lokales Passwort</option><option value="ad" ${u.auth_type === 'ad' ? 'selected' : ''}>Active Directory${S.ldap ? '' : ' (in config.ini noch aus)'}</option></select></label>
      <label>Rolle<select id="uRole">${Object.entries(ROLE).map(([k, l]) => `<option value="${k}" ${u.role === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
      <label>Jahresurlaub (Standard)<input type="number" id="uAllow" step="0.5" min="0" max="100" value="${u.default_allowance}"></label>
      <label>Reihenfolge im Planer<input type="number" id="uSort" value="${u.sort_order}"></label>
      <div></div>
      <label class="check"><input type="checkbox" id="uPlanner" ${u.in_planner ? 'checked' : ''}> Im Kalender als Zeile anzeigen</label>
      <label class="check"><input type="checkbox" id="uActive" ${u.active ? 'checked' : ''}> Aktiv (darf sich anmelden)</label>
      <div class="full hint">Rollen: <b>Mitarbeiter/in</b> trägt eigene Einträge ein und beantragt Urlaub · <b>Teamleitung</b> genehmigt, plant Dienste für alle und pflegt den Urlaubsanspruch · <b>Administration</b> zusätzlich Benutzer, Arten, Kalender, Einstellungen.</div>
    </div>`,
    buttons: [{ spacer: true }, { label: 'Abbrechen' }, { label: 'Speichern', cls: 'primary', action: async (m) => {
      const payload = {
        display_name: m.$('#uName').value, username: m.$('#uUser').value, email: m.$('#uMail').value, auth_type: m.$('#uAuth').value,
        role: m.$('#uRole').value, default_allowance: m.$('#uAllow').value, sort_order: m.$('#uSort').value,
        in_planner: m.$('#uPlanner').checked, active: m.$('#uActive').checked,
      };
      const r = isNew ? await api('POST', '/api/users', payload) : await api('PUT', `/api/users/${u.id}`, payload);
      toast('Gespeichert.', 'ok');
      await refreshMeta();
      await admUsers(box);
      if (r.temp_password) showPassword(payload.display_name, r.temp_password);
    } }],
  });
}

/* ---------- Urlaubsanspruch */
async function admAllowances(box) {
  const year = S.allowYear || +S.today.slice(0, 4);
  const d = await GET(`/api/allowances?year=${year}`);
  const years = [];
  for (let y = +S.today.slice(0, 4) - 2; y <= +S.today.slice(0, 4) + 2; y++) years.push(y);
  box.innerHTML = `<div class="inline" style="margin-bottom:12px"><b>Jahr</b><select id="alYear">${years.map((y) => `<option ${y === year ? 'selected' : ''}>${y}</option>`).join('')}</select>
      <span class="hint">Leere Jahre verwenden den Standard-Jahresurlaub des Benutzers. Übertrag = Resturlaub aus dem Vorjahr.</span></div>
    <div class="card" style="padding:0;max-width:760px"><table class="tbl"><thead><tr><th>Name</th><th class="num">Anspruch ${year}</th><th class="num">Übertrag</th><th></th></tr></thead>
    <tbody>${d.items.map((r) => `<tr data-u="${r.user_id}"><td><b>${esc(r.display_name)}</b></td>
      <td class="num"><input type="number" step="0.5" class="alDays" value="${r.days}" style="width:90px;text-align:right"></td>
      <td class="num"><input type="number" step="0.5" class="alCarry" value="${r.carryover}" style="width:90px;text-align:right"></td>
      <td class="small muted">${r.explicit ? 'individuell' : `Standard (${num(r.default)})`}</td></tr>`).join('')}</tbody></table>
    <div style="padding:14px"><button class="btn primary" id="alSave">Speichern</button></div></div>`;
  $('#alYear').onchange = (e) => { S.allowYear = +e.target.value; admAllowances(box); };
  $('#alSave').onclick = async () => {
    const items = $$('tr[data-u]', box).map((tr) => ({ user_id: +tr.dataset.u, days: $('.alDays', tr).value, carryover: $('.alCarry', tr).value }));
    try { const r = await api('PUT', '/api/allowances', { year, items }); toast(`${r.changed} Änderung(en) gespeichert.`, 'ok'); admAllowances(box); } catch (err) { toast(err.message, 'err'); }
  };
}

/* ---------- Eintragsarten */
async function admTypes(box) {
  const types = await GET('/api/types');
  const byId = Object.fromEntries(types.map((t) => [t.id, t]));
  const yes = (v) => (v ? '✓' : '<span class="muted">–</span>');
  box.innerHTML = `<div class="inline" style="margin-bottom:12px"><button class="btn primary" id="tNew">+ Eintragsart</button>
      <span class="hint">Neue Arten (z. B. „Krank“, „Homeoffice“, „Messe“) können jederzeit ergänzt werden.</span></div>
    <div class="card" style="padding:0"><div class="table-wrap"><table class="tbl"><thead><tr><th>Art</th><th>Kürzel</th><th>Zählweise</th><th>Urlaubskonto</th><th>Abwesend</th><th>Nur Teamleitung</th><th>Genehmigung</th><th>Dienst</th><th>Statistik</th><th class="num">Einträge</th><th></th></tr></thead>
    <tbody>${types.map((t) => `<tr class="${t.active ? '' : 'inactive'}"><td><span class="swatch" style="background:${t.color}"></span><b>${esc(t.name)}</b>${t.active ? '' : ' <span class="pill">inaktiv</span>'}</td>
      <td>${esc(t.short)}</td><td>${COUNT_MODE[t.count_mode]}</td><td>${t.vacation === 'geplant' ? 'geplant' : t.vacation === 'genehmigt' ? 'genommen' : '<span class="muted">–</span>'}</td>
      <td>${yes(t.absent)}</td><td>${yes(t.restricted)}</td><td>${t.approve_to ? '→ ' + esc((byId[t.approve_to] || {}).name) : '<span class="muted">–</span>'}</td>
      <td>${yes(t.duty)}</td><td>${yes(t.show_in_stats)}</td><td class="num">${t.usage}</td><td class="right"><button class="btn sm" data-edit="${t.id}">Bearbeiten</button></td></tr>`).join('')}</tbody></table></div></div>`;
  $('#tNew').onclick = () => typeDialog(null, types, box);
  box.onclick = (e) => { const id = +e.target.dataset.edit; if (id) typeDialog(byId[id], types, box); };
}

function typeDialog(t, types, box) {
  const isNew = !t;
  t = t || { name: '', short: '', color: '#5b8def', count_mode: 'workdays', vacation: '', absent: 1, restricted: 0, approve_to: null, duty: 0, show_in_stats: 1, sort_order: (types.length + 1) * 10, active: 1, usage: 0 };
  const buttons = [];
  if (!isNew && !t.usage) {
    buttons.push({ label: 'Löschen', cls: 'danger', action: async () => {
      if (!(await confirmDialog('Eintragsart löschen?', `„${esc(t.name)}“ wird gelöscht.`, 'Löschen', 'danger'))) return false;
      await api('DELETE', `/api/types/${t.id}`); toast('Gelöscht.', 'ok'); await refreshMeta(); await admTypes(box);
    } });
  }
  buttons.push({ spacer: true }, { label: 'Abbrechen' }, { label: 'Speichern', cls: 'primary', action: async (m) => {
    const payload = {
      name: m.$('#tName').value, short: m.$('#tShort').value, color: m.$('#tColor').value, count_mode: m.$('#tMode').value,
      vacation: m.$('#tVac').value, approve_to: m.$('#tAppr').value || null, sort_order: m.$('#tSort').value,
      absent: m.$('#tAbsent').checked, restricted: m.$('#tRestr').checked, duty: m.$('#tDuty').checked,
      show_in_stats: m.$('#tStats').checked, active: m.$('#tActive').checked,
    };
    if (isNew) await api('POST', '/api/types', payload); else await api('PUT', `/api/types/${t.id}`, payload);
    toast('Gespeichert.', 'ok'); await refreshMeta(); await admTypes(box);
  } });
  modal({
    title: isNew ? 'Neue Eintragsart' : `Eintragsart: ${t.name}`,
    body: `<div class="form-grid">
      <label>Name<input type="text" id="tName" value="${esc(t.name)}"></label>
      <label>Kürzel (max. 4)<input type="text" id="tShort" maxlength="4" value="${esc(t.short)}"></label>
      <label>Farbe<input type="color" id="tColor" value="${t.color}"></label>
      <label>Reihenfolge<input type="number" id="tSort" value="${t.sort_order}"></label>
      <label>Zählweise<select id="tMode">
        <option value="workdays" ${t.count_mode === 'workdays' ? 'selected' : ''}>Arbeitstage (Mo–Fr ohne Feiertage)</option>
        <option value="calendar" ${t.count_mode === 'calendar' ? 'selected' : ''}>Kalendertage (alle Tage)</option>
        <option value="weekend" ${t.count_mode === 'weekend' ? 'selected' : ''}>Nur Wochenend- und Feiertage</option></select></label>
      <label>Urlaubskonto<select id="tVac">
        <option value="" ${!t.vacation ? 'selected' : ''}>zählt nicht als Urlaub</option>
        <option value="geplant" ${t.vacation === 'geplant' ? 'selected' : ''}>zählt als geplanter Urlaub</option>
        <option value="genehmigt" ${t.vacation === 'genehmigt' ? 'selected' : ''}>zählt als genommener Urlaub</option></select></label>
      <label class="full">Genehmigung<select id="tAppr"><option value="">keine – Eintrag gilt sofort</option>
        ${types.filter((x) => x.id !== t.id).map((x) => `<option value="${x.id}" ${x.id === t.approve_to ? 'selected' : ''}>ist ein Antrag, wird bei Genehmigung zu „${esc(x.name)}“</option>`).join('')}</select></label>
      <label class="check"><input type="checkbox" id="tAbsent" ${t.absent ? 'checked' : ''}> Person ist abwesend (zählt für Besetzung)</label>
      <label class="check"><input type="checkbox" id="tRestr" ${t.restricted ? 'checked' : ''}> Nur Teamleitung/Admin darf eintragen</label>
      <label class="check"><input type="checkbox" id="tDuty" ${t.duty ? 'checked' : ''}> Dienst (für WE-/Feiertagsdienste zählen)</label>
      <label class="check"><input type="checkbox" id="tStats" ${t.show_in_stats ? 'checked' : ''}> In der Übersicht als Spalte</label>
      <label class="check"><input type="checkbox" id="tActive" ${t.active ? 'checked' : ''}> Aktiv (auswählbar)</label>
    </div>`,
    buttons,
  });
}

/* ---------- Kalender & Import */
async function admCalendars(box) {
  const cals = await GET('/api/calendars');
  const KIND = { feiertag: 'Feiertage', ferien: 'Ferien', sonstig: 'Sonstiges' };
  const year = +S.today.slice(0, 4);
  box.innerHTML = `<div class="inline" style="margin-bottom:12px"><button class="btn primary" id="cNew">+ Kalender</button>
      <span class="hint">Eigene Kalender (z. B. Projekttermine) ohne Importdatei anlegen und Termine von Hand pflegen.</span></div>
    <div class="card" style="padding:0;margin-bottom:16px"><div class="table-wrap"><table class="tbl"><thead><tr><th>Kalender</th><th>Art</th><th class="num">Termine</th><th>Zeitraum</th><th>Quelle</th><th>Aktiv</th><th></th></tr></thead>
    <tbody>${cals.map((c) => `<tr class="${c.visible ? '' : 'inactive'}"><td><span class="swatch" style="background:${c.color}"></span><b>${esc(c.name)}</b></td><td>${KIND[c.kind]}</td>
      <td class="num">${c.events}</td><td class="small">${c.first ? `${fmt(c.first)} – ${fmt(c.last)}` : '–'}</td><td class="small muted">${esc(c.source || '')}</td>
      <td><label class="check"><input type="checkbox" data-vis="${c.id}" ${c.visible ? 'checked' : ''}></label></td>
      <td class="right nowrap"><button class="btn sm ghost" data-show="${c.id}">Termine</button> <button class="btn sm" data-edit="${c.id}">Bearbeiten</button> <button class="btn sm danger" data-del="${c.id}">Löschen</button></td></tr>`).join('')
      || '<tr><td colspan="7" class="empty-state">Noch keine Kalender.</td></tr>'}</tbody></table></div></div>
    <p class="hint" style="margin:-6px 0 16px">Aktive <b>Feiertags</b>kalender werden im Planer markiert und bei Arbeitstagen nicht mitgezählt. <b>Ferien</b> und <b>Sonstiges</b> erscheinen als Band über dem Team.</p>
    <div class="grid-cards" style="grid-template-columns:repeat(auto-fit,minmax(340px,1fr))">
      <div class="card"><h2>Kalender importieren</h2><p class="hint">ICS-Dateien (z. B. Schulferien vom Kultusministerium oder schulferien.org, Outlook-/Teams-Export) oder CSV mit <code>Beginn;Ende;Bezeichnung</code>.</p>
        <div style="display:grid;gap:10px">
          <label>Datei<input type="file" id="iFile" accept=".ics,.ical,.csv,.txt"></label>
          <label>Ziel<select id="iTarget"><option value="new">Neuer Kalender …</option>${cals.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join('')}</select></label>
          <div id="iNewBox" class="form-grid">
            <label class="full">Name<input type="text" id="iName" placeholder="z. B. Schulferien Hessen"></label>
            <label>Art<select id="iKind"><option value="ferien">Ferien</option><option value="feiertag">Feiertage</option><option value="sonstig">Sonstiges</option></select></label>
            <label>Farbe<input type="color" id="iColor" value="#f4a261"></label></div>
          <label class="check" id="iReplBox" style="display:none"><input type="checkbox" id="iRepl"> Vorhandene Termine dieses Kalenders vorher löschen</label>
          <div><button class="btn primary" id="iGo">Importieren</button></div><div id="iResult"></div></div></div>
      <div class="card"><h2>Gesetzliche Feiertage erzeugen</h2><p class="hint">Berechnet die landesweiten Feiertage (inkl. Ostern/Pfingsten). Bereits vorhandene Tage werden übersprungen.</p>
        <div class="form-grid">
          <label class="full">Bundesland<select id="hState">${Object.entries(S.states).map(([k, v]) => `<option value="${k}" ${k === S.settings.state ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
          <label>Von Jahr<input type="number" id="hFrom" value="${year}"></label><label>Bis Jahr<input type="number" id="hTo" value="${year + 2}"></label>
          <div class="full"><button class="btn primary" id="hGo">Feiertage erzeugen</button></div></div></div>
    </div>`;
  const toggleNew = () => {
    const isNewCal = $('#iTarget').value === 'new';
    $('#iNewBox').style.display = isNewCal ? '' : 'none';
    $('#iReplBox').style.display = isNewCal ? 'none' : '';
  };
  $('#cNew').onclick = () => calendarDialog(() => admCalendars(box));
  $('#iTarget').onchange = toggleNew;
  $('#iKind').onchange = () => { $('#iColor').value = { ferien: '#f4a261', feiertag: '#e5484d', sonstig: '#7aa6c2' }[$('#iKind').value]; };
  $('#iGo').onclick = async () => {
    const file = $('#iFile').files[0];
    if (!file) { toast('Bitte eine Datei auswählen.', 'err'); return; }
    const fd = new FormData();
    fd.append('file', file); fd.append('target', $('#iTarget').value); fd.append('name', $('#iName').value || file.name.replace(/\.\w+$/, ''));
    fd.append('kind', $('#iKind').value); fd.append('color', $('#iColor').value); fd.append('replace', $('#iRepl').checked ? '1' : '0');
    try {
      const r = await api('POST', '/api/calendars/import', fd, true);
      toast(`${r.added} Termine importiert${r.skipped ? `, ${r.skipped} doppelte übersprungen` : ''}.`, 'ok');
      await admCalendars(box);
      if (r.warnings.length) $('#iResult').innerHTML = `<div class="alert warn">${r.warnings.map(esc).join('<br>')}</div>`;
    } catch (err) { toast(err.message, 'err'); }
  };
  $('#hGo').onclick = async () => {
    try {
      const r = await api('POST', '/api/calendars/holidays', { state: $('#hState').value, year_from: +$('#hFrom').value, year_to: +$('#hTo').value });
      toast(`${r.added} Feiertage ergänzt.`, 'ok'); await admCalendars(box);
    } catch (err) { toast(err.message, 'err'); }
  };
  box.onclick = async (e) => {
    const d = e.target.dataset;
    const c = cals.find((x) => x.id === +(d.edit || d.del || d.show));
    try {
      if (d.del && c) {
        if (!(await confirmDialog('Kalender löschen?', `„${esc(c.name)}“ mit ${c.events} Terminen wird gelöscht.`, 'Löschen', 'danger'))) return;
        await api('DELETE', `/api/calendars/${c.id}`); toast('Gelöscht.', 'ok'); await admCalendars(box);
      }
      if (d.show && c) eventsListDialog(c, () => admCalendars(box));
      if (d.edit && c) {
        modal({ title: 'Kalender bearbeiten', body: `<div class="form-grid"><label class="full">Name<input type="text" id="cName" value="${esc(c.name)}"></label>
            <label>Art<select id="cKind">${Object.entries(KIND).map(([k, l]) => `<option value="${k}" ${k === c.kind ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
            <label>Farbe<input type="color" id="cColor" value="${c.color}"></label></div>`,
        buttons: [{ spacer: true }, { label: 'Abbrechen' }, { label: 'Speichern', cls: 'primary', action: async (m) => {
          await api('PUT', `/api/calendars/${c.id}`, { name: m.$('#cName').value, kind: m.$('#cKind').value, color: m.$('#cColor').value });
          toast('Gespeichert.', 'ok'); await admCalendars(box);
        } }] });
      }
    } catch (err) { toast(err.message, 'err'); }
  };
  box.onchange = async (e) => {
    const id = e.target.dataset.vis;
    if (!id) return;
    try { await api('PUT', `/api/calendars/${id}`, { visible: e.target.checked }); toast(e.target.checked ? 'Kalender aktiviert.' : 'Kalender ausgeblendet.', 'ok'); await admCalendars(box); } catch (err) { toast(err.message, 'err'); }
  };
}

function eventsListDialog(c, onDone) {
  let changed = false;
  const m = modal({
    title: c.name, wide: true,
    body: `<div class="inline" style="margin-bottom:10px"><button class="btn primary sm" id="elNew">+ Termin</button><span class="hint" id="elCount"></span></div>
      <div class="table-wrap" style="max-height:60vh" id="elList"><div class="loading">Lade …</div></div>`,
    buttons: [{ spacer: true }, { label: 'Schließen' }],
    onClose: () => { if (changed) onDone(); },
  });
  const load = async () => {
    const evs = await GET(`/api/calendars/${c.id}/events`);
    m.$('#elCount').textContent = `${evs.length} Termin(e)`;
    m.$('#elList').innerHTML = evs.length ? `<table class="tbl"><thead><tr><th>Von</th><th>Bis</th><th>Bezeichnung</th><th></th></tr></thead><tbody>
      ${evs.map((x) => `<tr><td class="nowrap">${WD[dow(x.start_date)]}, ${fmt(x.start_date)}</td><td class="nowrap">${x.end_date !== x.start_date ? `${WD[dow(x.end_date)]}, ${fmt(x.end_date)}` : ''}</td>
        <td>${esc(x.title)}</td><td class="right"><button class="btn sm" data-ev="${x.id}">Bearbeiten</button></td></tr>`).join('')}</tbody></table>`
      : '<div class="empty-state">Noch keine Termine.</div>';
    m.$('#elList').onclick = (e) => {
      const id = +e.target.dataset.ev;
      const ev = evs.find((x) => x.id === id);
      if (ev) openEventDialog(ev, async () => { changed = true; await load(); });
    };
  };
  m.$('#elNew').onclick = () => openEventDialog({ calendar_id: c.id, start_date: S.today, end_date: S.today }, async () => { changed = true; await load(); });
  load();
}

/* ---------- Einstellungen */
async function admSettings(box) {
  const s = await GET('/api/settings');
  box.innerHTML = `<div class="card" style="max-width:640px"><div class="form-grid">
      <label class="full">Titel der Anwendung<input type="text" id="sTitle" value="${esc(s.app_title)}"></label>
      <label>Mindestbesetzung (Personen)<input type="number" id="sMin" min="0" value="${esc(s.min_staff)}"><span class="hint">0 = keine Prüfung. Unterschreitungen werden im Planer rot markiert und beim Eintragen gemeldet.</span></label>
      <label>Max. Wochenenddienste pro Quartal<input type="number" id="sWe" min="0" value="${esc(s.max_weekends_quarter)}"><span class="hint">Mehr pro Person und Quartal löst eine Warnung aus. 0 = keine Prüfung.</span></label>
      <label>Bundesland (Vorgabe)<select id="sState">${Object.entries(S.states).map(([k, v]) => `<option value="${k}" ${k === s.state ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <div class="full"><button class="btn primary" id="sSave">Speichern</button></div></div></div>
    <div class="card" style="max-width:640px"><h2>Anmeldung</h2><p class="hint" style="margin-bottom:0">Active-Directory-Anmeldung ist <b>${S.ldap ? 'aktiv' : 'nicht aktiv'}</b>. Sie wird in der Datei <code>config.ini</code> eingerichtet (Abschnitt <code>[ldap]</code>) – siehe README.</p></div>`;
  $('#sSave').onclick = async () => {
    try {
      await api('PUT', '/api/settings', { app_title: $('#sTitle').value, min_staff: $('#sMin').value, max_weekends_quarter: $('#sWe').value, state: $('#sState').value });
      toast('Einstellungen gespeichert.', 'ok'); await refreshMeta();
      $('#appTitle').textContent = S.settings.app_title; document.title = S.settings.app_title;
    } catch (err) { toast(err.message, 'err'); }
  };
}

boot().catch((err) => { $('#view').innerHTML = `<div class="alert">${esc(err.message)}</div>`; });

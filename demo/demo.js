/* Live-Demo: startet das Python-Backend der Urlaubsplanung per Pyodide im Browser und leitet
   alle API-Aufrufe der unveränderten Oberfläche (static/app.js) dorthin um. Keine Daten
   verlassen den Browser; Neuladen setzt die Demo zurück. */
(function () {
  'use strict';

  const ROOT = new URL('..', document.currentScript.src);
  const realFetch = window.fetch.bind(window);
  const ROLES = [
    { id: 'teamleitung', label: 'Teamleitung', who: 'Anna Becker' },
    { id: 'mitarbeiter', label: 'Mitarbeiter', who: 'Jonas Weber' },
    { id: 'admin', label: 'Administration', who: 'Admin' },
  ];
  let backend = null;

  /* ---------------------------------------------------------------- Oberfläche */
  const overlay = document.createElement('div');
  overlay.className = 'demo-loader';
  overlay.innerHTML = `<div class="demo-loader-card">
      <div class="demo-logo">▦</div>
      <h1>Urlaubsplanung – Live-Demo</h1>
      <p class="demo-sub">Die komplette Anwendung startet jetzt in deinem Browser.<br>Es werden keine Daten an einen Server gesendet.</p>
      <div class="demo-progress"><span id="demoBar"></span></div>
      <p class="demo-step" id="demoStep">Wird vorbereitet …</p></div>`;

  const bar = document.createElement('div');
  bar.className = 'demo-bar';
  bar.innerHTML = `<span class="demo-badge">DEMO</span>
      <span class="demo-text">Läuft komplett im Browser · Neuladen setzt alles zurück</span>
      <span class="demo-roles">Ansicht als:
        ${ROLES.map((r) => `<button type="button" data-role="${r.id}" title="${r.who}">${r.label}</button>`).join('')}</span>
      <a class="demo-link" href="https://github.com/mcjmb6kfg8-ai/urlaubsplanung" target="_blank" rel="noopener">Projekt auf GitHub ↗</a>`;

  document.addEventListener('DOMContentLoaded', () => {
    document.body.prepend(bar);
    document.body.appendChild(overlay);
    markRole('teamleitung');
  });

  function step(text, pct) {
    const s = document.getElementById('demoStep');
    const b = document.getElementById('demoBar');
    if (s) s.textContent = text;
    if (b) b.style.width = pct + '%';
  }

  function markRole(role) {
    bar.querySelectorAll('[data-role]').forEach((b) => b.classList.toggle('active', b.dataset.role === role));
  }

  bar.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-role]');
    if (!btn || !backend) return;
    backend.set_role(btn.dataset.role);
    markRole(btn.dataset.role);
    if (location.hash.startsWith('#verwaltung') && btn.dataset.role === 'mitarbeiter') location.hash = '#kalender';
    if (typeof window.boot === 'function') await window.boot();
  });

  /* ---------------------------------------------------------------- Python starten */
  async function start() {
    step('Python-Laufzeit wird geladen …', 8);
    const { loadPyodide } = await import(new URL('pyodide/pyodide.mjs', ROOT).href);
    const py = await loadPyodide({ indexURL: new URL('pyodide/', ROOT).href });
    step('Anwendung wird entpackt …', 60);
    const zip = await (await realFetch(new URL('demo/bundle.zip', ROOT))).arrayBuffer();
    py.unpackArchive(zip, 'zip', { extractDir: '/home/pyodide/bundle' });
    step('Demo-Team und Beispieldaten werden angelegt …', 80);
    await new Promise((r) => setTimeout(r, 30));
    py.runPython("import sys; sys.path[:0] = ['/home/pyodide/bundle/site-packages', '/home/pyodide/bundle/app']");
    backend = py.pyimport('demo_boot');
    step('Fertig', 100);
    overlay.classList.add('done');
    setTimeout(() => overlay.remove(), 400);
  }

  const ready = start().catch((err) => {
    console.error(err);
    step('Die Demo konnte nicht gestartet werden: ' + (err && err.message ? err.message.split('\n').slice(-2).join(' ') : err), 100);
    overlay.classList.add('error');
    throw err;
  });

  /* ---------------------------------------------------------------- API umleiten */
  function apiPath(input) {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (url.origin !== location.origin) return null;
    const i = url.pathname.indexOf('/api/');
    return i >= 0 ? url.pathname.slice(i) + url.search : null;
  }

  window.fetch = async function (input, init) {
    const path = apiPath(input);
    if (!path) return realFetch(input, init);
    await ready;
    const req = new Request(location.origin + path, init);
    const body = req.method === 'GET' || req.method === 'HEAD' ? new Uint8Array(0) : new Uint8Array(await req.arrayBuffer());
    const headers = {};
    req.headers.forEach((v, k) => { headers[k] = v; });
    const result = backend.handle(req.method, path, JSON.stringify(headers), body);
    const [status, hdrs, data] = result.toJs();
    result.destroy();
    const noBody = status === 204 || status === 304;
    return new Response(noBody ? null : data, { status, headers: JSON.parse(hdrs) });
  };

  /* Downloads (CSV-Export) laufen über normale Links – hier abfangen */
  document.addEventListener('click', async (e) => {
    const a = e.target.closest('a[href]');
    if (!a || !apiPath(a.href)) return;
    e.preventDefault();
    const resp = await window.fetch(a.href);
    const blob = await resp.blob();
    const m = /filename=([^;]+)/.exec(resp.headers.get('Content-Disposition') || '');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = m ? m[1].trim() : 'export.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  }, true);

  /* Hooks für app.js: Abmelden bzw. "nicht angemeldet" gibt es in der Demo nicht */
  window.UP_HOOKS = {
    logout() {
      const t = document.createElement('div');
      t.className = 'toast';
      t.textContent = 'In der Demo wechselst du die Rolle über die Leiste ganz oben.';
      (document.getElementById('toasts') || document.body).appendChild(t);
      setTimeout(() => t.remove(), 4500);
    },
    unauthorized() { location.reload(); },
  };
}());

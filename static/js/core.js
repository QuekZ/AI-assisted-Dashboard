/* ==========================================================================
   core.js – API, UI-Helfer, Formatierung, Datenengine (Filter/Aggregation)
   ========================================================================== */
window.DS = window.DS || {};

/* ---------------- API ---------------- */
DS.api = {
  async request(method, url, body) {
    const opts = { method, headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    let res;
    try { res = await fetch(url, opts); }
    catch { throw new Error('Server nicht erreichbar. Läuft "python server.py"?'); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Fehler ${res.status}`);
    return data;
  },
  get: (u) => DS.api.request('GET', u),
  post: (u, b) => DS.api.request('POST', u, b),
  put: (u, b) => DS.api.request('PUT', u, b),
  del: (u) => DS.api.request('DELETE', u),

  reports: () => DS.api.get('/api/reports'),
  report: (id) => DS.api.get(`/api/reports/${encodeURIComponent(id)}`),
  createReport: (r) => DS.api.post('/api/reports', r),
  saveReport: (r) => DS.api.put(`/api/reports/${encodeURIComponent(r.id)}`, r),
  deleteReport: (id) => DS.api.del(`/api/reports/${encodeURIComponent(id)}`),
  exportReport: (id) => DS.api.get(`/api/reports/${encodeURIComponent(id)}/export`),
  importReport: (bundle) => DS.api.post('/api/reports/import', bundle),

  sources: () => DS.api.get('/api/sources'),
  createSource: (s) => DS.api.post('/api/sources', s),
  previewSource: (s) => DS.api.post('/api/sources/preview', s),
  deleteSource: (id) => DS.api.del(`/api/sources/${encodeURIComponent(id)}`),
  sourceData: (id, refresh) => DS.api.get(`/api/sources/${encodeURIComponent(id)}/data${refresh ? '?refresh=1' : ''}`),
};

/* ---------------- Utilities ---------------- */
DS.util = {
  esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  },
  /** Nur echte Hex-Farben durchlassen (Reports können aus fremden Dateien stammen), sonst ''. */
  color(c) { return /^#[0-9a-f]{6}$/i.test(String(c ?? '')) ? String(c) : ''; },
  uid(prefix = 'w') { return prefix + '_' + Math.random().toString(36).slice(2, 9); },
  clone(o) { return JSON.parse(JSON.stringify(o)); },
  debounce(fn, ms = 250) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; },
  h(html) { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; },
  download(filename, content, type = 'application/json') {
    const blob = content instanceof Blob ? content : new Blob([content], { type });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },
  pickFile(accept) {
    return new Promise((resolve) => {
      const inp = document.createElement('input');
      inp.type = 'file'; inp.accept = accept;
      inp.onchange = () => resolve(inp.files[0] || null);
      inp.click();
    });
  },
  readText(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result); r.onerror = () => reject(r.error);
      r.readAsText(file, 'utf-8');
    });
  },
  /** Datei als Base64 (ohne „data:…;base64,“-Präfix) – für Excel- und Datenbankdateien. */
  readBase64(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result).split(',')[1] || ''); r.onerror = () => reject(r.error);
      r.readAsDataURL(file);
    });
  },
  fileSafe(s) { return String(s || 'report').replace(/[^\wäöüÄÖÜß -]+/g, '').trim().replace(/\s+/g, '_') || 'report'; },
};

/* ---------------- Formatierung ---------------- */
DS.fmt = {
  number(v, opts = {}) {
    if (v === null || v === undefined || v === '' || Number.isNaN(v)) return '–';
    if (typeof v !== 'number') return String(v);
    const d = opts.decimals ?? (Math.abs(v) < 10 && !Number.isInteger(v) ? 2 : 0);
    switch (opts.format) {
      case 'currency':
        return new Intl.NumberFormat('de-DE', { style: 'currency', currency: opts.currency || 'EUR', maximumFractionDigits: d, minimumFractionDigits: d }).format(v);
      case 'percent':
        return new Intl.NumberFormat('de-DE', { maximumFractionDigits: d, minimumFractionDigits: d }).format(v) + ' %';
      case 'compact':
        return new Intl.NumberFormat('de-DE', { notation: 'compact', maximumFractionDigits: Math.abs(v) >= 1e6 ? 1 : 0 }).format(v);
      default:
        return new Intl.NumberFormat('de-DE', { maximumFractionDigits: d, minimumFractionDigits: opts.decimals ?? 0 }).format(v);
    }
  },
  value(v, opts) { return typeof v === 'number' ? DS.fmt.number(v, opts) : (v ?? '–'); },
  time(d = new Date()) { return d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', second: '2-digit' }); },
  date(iso) { return iso ? new Date(iso).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' }) : '–'; },
};

/* ---------------- UI: Toast / Modal / Dialoge ---------------- */
DS.ui = {
  toast(msg, type = 'info', ms = 3800) {
    let host = document.querySelector('.toasts');
    if (!host) { host = DS.util.h('<div class="toasts"></div>'); document.body.appendChild(host); }
    const icon = { info: 'info', error: 'error', success: 'pass' }[type] || 'info';
    const el = DS.util.h(`<div class="toast ${type}"><i class="codicon codicon-${icon}"></i><div>${DS.util.esc(msg)}</div></div>`);
    host.appendChild(el);
    setTimeout(() => el.remove(), ms);
  },
  loading(on) {
    let bar = document.querySelector('.loading-bar');
    if (on && !bar) document.body.appendChild(DS.util.h('<div class="loading-bar"></div>'));
    if (!on && bar) bar.remove();
  },
  /** Öffnet ein Modal. content: HTML-String oder Element. Gibt {el, close} zurück. */
  modal({ title, icon = 'window', content = '', footer = '', width, onClose }) {
    const back = DS.util.h(`
      <div class="modal-backdrop">
        <div class="modal" role="dialog" aria-modal="true" aria-label="${DS.util.esc(title)}">
          <div class="modal-head"><i class="codicon codicon-${icon}"></i><h2>${DS.util.esc(title)}</h2>
            <button class="btn icon" data-close title="Schließen"><i class="codicon codicon-close"></i></button></div>
          <div class="modal-body"></div>
          ${footer ? `<div class="modal-foot">${footer}</div>` : ''}
        </div>
      </div>`);
    if (width) back.querySelector('.modal').style.width = width;
    const body = back.querySelector('.modal-body');
    if (typeof content === 'string') body.innerHTML = content; else body.appendChild(content);
    const close = () => { back.remove(); document.removeEventListener('keydown', onKey); onClose && onClose(); };
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
    back.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', close));
    document.addEventListener('keydown', onKey);
    document.body.appendChild(back);
    setTimeout(() => back.querySelector('input, select, textarea')?.focus(), 30);
    return { el: back, body, close };
  },
  confirm(message, { title = 'Bestätigen', ok = 'OK', danger = false } = {}) {
    return new Promise((resolve) => {
      const m = DS.ui.modal({
        title, icon: danger ? 'warning' : 'question', width: '440px',
        content: `<p style="margin:0">${DS.util.esc(message)}</p>`,
        footer: `<button class="btn outline" data-close>Abbrechen</button><button class="btn ${danger ? 'primary' : 'blue'}" data-ok>${ok}</button>`,
        onClose: () => resolve(false),
      });
      m.el.querySelector('[data-ok]').onclick = () => { resolve(true); m.close(); };
    });
  },
  prompt(message, value = '', { title = 'Eingabe', ok = 'OK' } = {}) {
    return new Promise((resolve) => {
      let done = false;
      const m = DS.ui.modal({
        title, icon: 'edit', width: '440px',
        content: `<label class="field"><span>${DS.util.esc(message)}</span><input data-val value="${DS.util.esc(value)}"></label>`,
        footer: `<button class="btn outline" data-close>Abbrechen</button><button class="btn blue" data-ok>${ok}</button>`,
        onClose: () => { if (!done) resolve(null); },
      });
      const inp = m.el.querySelector('[data-val]');
      const submit = () => { done = true; resolve(inp.value.trim()); m.close(); };
      m.el.querySelector('[data-ok]').onclick = submit;
      inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') submit(); });
      setTimeout(() => inp.select(), 40);
    });
  },
  section(el) {
    el.querySelectorAll('.section-head').forEach((h) => h.addEventListener('click', (e) => {
      if (e.target.closest('.actions')) return;
      h.parentElement.classList.toggle('collapsed');
    }));
  },
};

/* ---------------- Datenengine ---------------- */
DS.data = {
  cache: new Map(),       // sourceId -> Promise<{columns, rows, fetchedAt}>
  sources: [],            // Metadaten aller Quellen

  async loadSources() {
    DS.data.sources = await DS.api.sources();
    return DS.data.sources;
  },
  sourceMeta(id) { return DS.data.sources.find((s) => s.id === id); },

  load(sourceId, force = false) {
    if (!sourceId) return Promise.resolve(null);
    if (force || !DS.data.cache.has(sourceId)) {
      const p = DS.api.sourceData(sourceId, force).catch((e) => { DS.data.cache.delete(sourceId); throw e; });
      DS.data.cache.set(sourceId, p);
    }
    return DS.data.cache.get(sourceId);
  },
  invalidate() { DS.data.cache.clear(); },

  OPS: {
    '=': (a, b) => String(a) === String(b),
    '!=': (a, b) => String(a) !== String(b),
    '>': (a, b) => DS.data.cmp(a, b) > 0,
    '<': (a, b) => DS.data.cmp(a, b) < 0,
    '>=': (a, b) => DS.data.cmp(a, b) >= 0,
    '<=': (a, b) => DS.data.cmp(a, b) <= 0,
    'enthält': (a, b) => String(a ?? '').toLowerCase().includes(String(b).toLowerCase()),
    'in': (a, b) => (Array.isArray(b) ? b : String(b).split(',').map((s) => s.trim())).map(String).includes(String(a)),
  },

  /** Vergleich: numerisch, wenn beide Werte Zahlen sind – sonst als Text (ISO-Datum sortiert korrekt). */
  cmp(a, b) {
    if (a === null || a === undefined) return NaN;
    const na = Number(a), nb = Number(String(b).replace(',', '.'));
    if (typeof a === 'number' && !Number.isNaN(nb)) return na - nb;
    return String(a).localeCompare(String(b), 'de', { numeric: true });
  },

  /** rules: [{column, op, value}] – Werte werden passend zum Spaltentyp verglichen. */
  filter(rows, rules = []) {
    const active = rules.filter((r) => r && r.column && r.value !== '' && r.value !== undefined && r.value !== null);
    if (!active.length) return rows;
    return rows.filter((row) => active.every((r) => (DS.data.OPS[r.op || '='] || DS.data.OPS['='])(row[r.column], r.value)));
  },

  distinct(rows, column) {
    const set = new Set();
    rows.forEach((r) => { if (r[column] !== null && r[column] !== undefined) set.add(r[column]); });
    return [...set].sort((a, b) => (typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'de')));
  },

  dateKey(v, group) {
    if (!group || group === 'none' || typeof v !== 'string') return v;
    const m = v.match(/^(\d{4})-(\d{2})(?:-(\d{2}))?/);
    if (!m) return v;
    if (group === 'year') return m[1];
    if (group === 'quarter') return `${m[1]}-Q${Math.ceil(Number(m[2]) / 3)}`;
    if (group === 'month') return `${m[1]}-${m[2]}`;
    return `${m[1]}-${m[2]}-${m[3] || '01'}`;
  },

  reduce(values, agg) {
    const nums = values.filter((v) => typeof v === 'number');
    switch (agg) {
      case 'count': return values.length;
      case 'distinct': return new Set(values.map(String)).size;
      case 'avg': return nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : null;
      case 'min': return nums.length ? Math.min(...nums) : null;
      case 'max': return nums.length ? Math.max(...nums) : null;
      default: return nums.reduce((a, b) => a + b, 0);
    }
  },

  /**
   * Gruppiert rows nach dimension (optional seriesBy) und aggregiert Kennzahlen.
   * o.others: Einträge jenseits von o.limit als „Sonstige (n)“ zusammenfassen (nur Summe/Anzahl).
   * -> { labels: [...], series: [{name, values:[...]}], others? }
   */
  aggregate(rows, o) {
    const dim = o.dimension;
    const measures = (o.measures && o.measures.length ? o.measures : [null]);
    const agg = o.agg || 'sum';
    const keyOf = (r) => DS.data.dateKey(r[dim], o.dateGroup);
    const groups = new Map();
    rows.forEach((r) => {
      const k = dim ? keyOf(r) : 'Gesamt';
      if (k === null || k === undefined) return;
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    });
    let labels = [...groups.keys()];
    let series;
    if (o.seriesBy && o.seriesBy !== dim) {
      const m = measures[0];
      const names = DS.data.distinct(rows, o.seriesBy).slice(0, 12);
      series = names.map((name) => ({
        name: String(name),
        values: labels.map((l) => {
          const sub = groups.get(l).filter((r) => r[o.seriesBy] === name);
          return sub.length ? DS.data.reduce(sub.map((r) => (m ? r[m] : 1)), agg) : 0;
        }),
      }));
    } else {
      series = measures.map((m) => ({
        name: m ? (agg === 'count' ? 'Anzahl' : m) : 'Anzahl',
        values: labels.map((l) => DS.data.reduce(groups.get(l).map((r) => (m ? r[m] : 1)), m ? agg : 'count')),
      }));
    }
    // Sortierung
    const total = labels.map((_, i) => series.reduce((s, se) => s + (se.values[i] || 0), 0));
    let idx = labels.map((_, i) => i);
    const timeAxis = o.dateGroup && o.dateGroup !== 'none';
    const sort = (!o.sort || o.sort === 'none') && timeAxis ? 'label' : (o.sort || 'none');
    if (sort === 'value-desc') idx.sort((a, b) => total[b] - total[a]);
    else if (sort === 'value-asc') idx.sort((a, b) => total[a] - total[b]);
    else if (sort === 'label') idx.sort((a, b) => String(labels[a]).localeCompare(String(labels[b]), 'de', { numeric: true }));
    let rest = o.limit > 0 ? idx.slice(o.limit) : [];
    if (o.limit > 0) idx = idx.slice(0, o.limit);
    const additive = !measures[0] || agg === 'sum' || agg === 'count';
    if (!o.others || !additive) rest = [];
    if (rest.length === 1) { idx.push(rest[0]); rest = []; }      // „Sonstige (1)“ wäre nur ein versteckter Name
    labels = idx.map((i) => String(labels[i]));
    series = series.map((s) => ({ ...s, values: idx.map((i) => s.values[i]).concat(rest.length ? [rest.reduce((sum, i) => sum + (s.values[i] || 0), 0)] : []) }));
    if (rest.length) labels.push(`Sonstige (${rest.length})`);
    return { labels, series, ...(rest.length ? { others: true } : {}) };
  },

  /** Vergleichszeitraum für den KPI-Trend: gleicher Abschnitt des Vormonats/-quartals/-jahres, sonst gleich viele Tage davor. */
  previousRange({ preset, from, to } = {}) {
    if (!from || !to) return null;
    const parse = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); };
    const iso = (d) => d.toISOString().slice(0, 10);
    const [months, label] = { month: [1, 'Vormonat'], quarter: [3, 'Vorquartal'], year: [12, 'Vorjahr'], '12m': [12, 'Vorjahr'], lastyear: [12, 'Vorjahr'] }[preset] || [0, 'Vorzeitraum'];
    if (months) {
      const back = (s) => {
        const d = parse(s), day = d.getUTCDate();
        d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() - months);
        const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
        d.setUTCDate(Math.min(day, last));                        // 31.03. -> 28.02.
        return iso(d);
      };
      return { from: back(from), to: back(to), label };
    }
    const DAY = 86400000, a = parse(from).getTime(), len = parse(to).getTime() - a + DAY;
    return { from: iso(new Date(a - len)), to: iso(new Date(a - DAY)), label };
  },
};

/* ---------------- Version ---------------- */
DS.version = '';
DS.api.get('/api/health').then((h) => {
  DS.version = h.version || '';
  document.querySelectorAll('[data-version]').forEach((el) => (el.textContent = DS.version ? 'v' + DS.version : ''));
}).catch(() => {});

/* ---------------- Theme-Farben ---------------- */
DS.theme = {
  /** 'dark' oder 'light' (gesetzt per data-theme am <html>, gespeichert in localStorage) */
  current() {
    return document.documentElement?.dataset?.theme === 'light' ? 'light' : 'dark';
  },
  set(mode) {
    document.documentElement.dataset.theme = mode === 'light' ? 'light' : 'dark';
    try { localStorage.setItem('ds.theme', DS.theme.current()); } catch { /* privater Modus */ }
    DS.theme.applyChart?.();
    document.dispatchEvent(new CustomEvent('ds:theme', { detail: DS.theme.current() }));
  },
  toggle() { DS.theme.set(DS.theme.current() === 'light' ? 'dark' : 'light'); },
  /** Farben für Diagramme & Exporte passend zum Design */
  chart() {
    return DS.theme.current() === 'light'
      ? { text: '#5c6370', grid: '#e6e9ee', tooltipBg: '#ffffff', tooltipBorder: '#cdd3da', title: '#111419', body: '#2c313a',
          panel: '#ffffff', page: '#f4f5f7', track: '#e3e7ec', pointLabels: '#4a515c', bright: '#111419', dim: '#6a717d', red: '#7a121b' }
      : { text: '#9d9d9d', grid: '#232323', tooltipBg: '#1a1a1b', tooltipBorder: '#383838', title: '#e7e7e7', body: '#cccccc',
          panel: '#1a1a1b', page: '#141414', track: '#2c2c30', pointLabels: '#bbbbbb', bright: '#e7e7e7', dim: '#8b8b8b', red: '#6b0f16' };
  },
  /** Im hellen Design kräftigere Varianten der Paletten (bessere Lesbarkeit auf Weiß) */
  palettesLight: {
    studio: ['#1c8ad6', '#a8242f', '#3b6fc4', '#14937a', '#c0632e', '#8e4aa8', '#a88a00', '#6b0f16', '#5f8f2f', '#1f6feb'],
    blau: ['#1c8ad6', '#1f6feb', '#3b6fc4', '#14507f', '#5aa9e6', '#2b5d8a', '#0a6fb8', '#0e4a7a'],
    rot: ['#a8242f', '#6b0f16', '#d4573f', '#861620', '#c0632e', '#4f0a10', '#c94452', '#a1260d'],
    kontrast: ['#1c8ad6', '#a8242f', '#a88a00', '#14937a', '#8e4aa8', '#c0632e', '#2c313a', '#1f6feb'],
  },
  palettes: {
    studio: ['#4fc1ff', '#b02a35', '#569cd6', '#4ec9b0', '#ce9178', '#c586c0', '#dcdcaa', '#6b0f16', '#b5cea8', '#3794ff'],
    blau: ['#4fc1ff', '#3794ff', '#569cd6', '#1b6fb5', '#9cdcfe', '#2b5d8a', '#75beff', '#0e4a7a'],
    rot: ['#b02a35', '#6b0f16', '#f48771', '#861620', '#ce9178', '#6e1218', '#e06c75', '#a1260d'],
    kontrast: ['#4fc1ff', '#b02a35', '#dcdcaa', '#4ec9b0', '#c586c0', '#ce9178', '#ffffff', '#3794ff'],
  },
  colors(widget, n) {
    const set = DS.theme.current() === 'light' ? DS.theme.palettesLight : DS.theme.palettes;
    const p = set[widget.style?.palette] || set.studio;
    const out = Array.from({ length: n }, (_, i) => p[i % p.length]);
    const own = DS.util.color(widget.style?.color);
    if (own) out[0] = own;
    return out;
  },
  alpha(hex, a) {
    const n = parseInt(hex.slice(1), 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  },
};

/* Umschalter in der Titelleiste (alle Seiten) */
if (typeof document.addEventListener === 'function') {
  document.addEventListener('click', (e) => {
    if (e.target.closest?.('[data-theme-toggle]')) DS.theme.toggle();
  });
}

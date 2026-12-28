/* ==========================================================================
   viewer.js – Startseite: Report laden, Report-Filter, Live-Aktualisierung,
               Import/Export (JSON, PDF, PowerPoint)
   ========================================================================== */
(() => {
  const { esc } = DS.util;
  const $ = (id) => document.getElementById(id);
  const state = { reports: [], report: null, filterValues: {}, period: { preset: 'all', from: '', to: '' }, timer: null, auto: true };

  DS.showAbout = () => DS.ui.modal({
    title: 'Über Dashboard Studio', icon: 'info', width: '520px',
    content: `<p><b>Dashboard Studio</b> ${DS.version ? 'v' + DS.util.esc(DS.version) : ''} – modulares, lokales Reporting-Dashboard.</p>
      <ul><li>Frontend: HTML, CSS, JavaScript (Chart.js, jsPDF, html2canvas, PptxGenJS)</li>
      <li>Backend: Python-Standardbibliothek (lokaler HTTP-Server, JSON-Speicher)</li>
      <li>Datenquellen: CSV-Upload, CSV-Link, Google Sheets, JSON-APIs</li>
      <li>Reports: JSON – import- & exportierbar inkl. Datenquellen</li>
      <li>Export: PDF und PowerPoint (native, editierbare Diagramme)</li>
      <li>KI-Agenten: E-Commerce-Analyse, UX-Analyse und Report-Builder – lokal über Ollama</li></ul>`,
  });

  /* ---------- Report-Liste ---------- */
  async function loadReportList(selectId) {
    state.reports = await DS.api.reports();
    const sel = $('reportSelect');
    sel.innerHTML = state.reports.map((r) => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join('');
    const params = new URLSearchParams(location.search);
    const wanted = selectId || params.get('report') || localStorage.getItem('ds.lastReport');
    const id = state.reports.some((r) => r.id === wanted) ? wanted : state.reports[0]?.id;
    if (id) { sel.value = id; await openReport(id); }
    else showEmpty(true);
  }

  function showEmpty(on) {
    $('emptyState').classList.toggle('hidden', !on);
    $('reportArea').classList.toggle('hidden', on);
    $('filterbar').classList.add('hidden');
    ['btnExportJson', 'btnPdf', 'btnPptx', 'btnRefresh'].forEach((b) => ($(b).disabled = on));
    if (on) { $('stReport').innerHTML = '<i class="codicon codicon-graph"></i>Kein Report'; $('stWidgets').textContent = ''; }
  }

  async function openReport(id) {
    DS.ui.loading(true);
    try {
      state.report = await DS.api.report(id);
      state.filterValues = JSON.parse(sessionStorage.getItem('ds.filters.' + id) || '{}');
      state.period = JSON.parse(sessionStorage.getItem('ds.period.' + id) || 'null') || { preset: 'all', from: '', to: '' };
      if (state.period.preset !== 'custom' && state.period.preset !== 'all') setPeriod(state.period.preset);  // relativ zu heute neu berechnen
      localStorage.setItem('ds.lastReport', id);
      history.replaceState(null, '', `?report=${encodeURIComponent(id)}`);
      $('btnEdit').href = `admin.html?report=${encodeURIComponent(id)}`;
      $('navAdmin').href = $('btnEdit').href;
      showEmpty(false);
      await renderReport();
      setupAutoRefresh();
    } catch (e) {
      DS.ui.toast(e.message, 'error');
    } finally { DS.ui.loading(false); }
  }

  /* ---------- Report-Filter ---------- */
  function reportRules() {
    const rules = Object.entries(state.filterValues).filter(([, v]) => v !== '' && v != null).map(([column, value]) => ({ column, op: '=', value }));
    const p = state.period;
    if (p.from) rules.push({ column: '@date', op: '>=', value: p.from });
    if (p.to) rules.push({ column: '@date', op: '<=', value: p.to + 'T23:59:59' });
    return rules;
  }

  /* ---------- Zeitraum ---------- */
  const PRESETS = [
    ['all', 'Alle'], ['7d', '7 Tage'], ['30d', '30 Tage'], ['month', 'Monat'], ['quarter', 'Quartal'],
    ['year', 'Jahr'], ['12m', '12 Monate'], ['lastyear', 'Vorjahr'],
  ];
  const isoDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  function presetRange(key) {
    const t = new Date(); t.setHours(0, 0, 0, 0);
    const days = (n) => { const d = new Date(t); d.setDate(d.getDate() - n); return d; };
    switch (key) {
      case '7d': return [days(6), t];
      case '30d': return [days(29), t];
      case 'month': return [new Date(t.getFullYear(), t.getMonth(), 1), t];
      case 'quarter': return [new Date(t.getFullYear(), Math.floor(t.getMonth() / 3) * 3, 1), t];
      case 'year': return [new Date(t.getFullYear(), 0, 1), t];
      case '12m': { const d = new Date(t); d.setFullYear(d.getFullYear() - 1); d.setDate(d.getDate() + 1); return [d, t]; }
      case 'lastyear': return [new Date(t.getFullYear() - 1, 0, 1), new Date(t.getFullYear() - 1, 11, 31)];
      default: return null;
    }
  }
  function setPeriod(preset, from = '', to = '') {
    if (preset !== 'custom') {
      const r = presetRange(preset);
      [from, to] = r ? r.map(isoDate) : ['', ''];
    }
    state.period = { preset, from, to };
    sessionStorage.setItem('ds.period.' + state.report.id, JSON.stringify(state.period));
  }
  function periodText() {
    const p = state.period;
    if (!p.from && !p.to) return '';
    const f = (s) => (s ? new Date(s + 'T00:00:00').toLocaleDateString('de-DE') : '…');
    const name = PRESETS.find(([k]) => k === p.preset)?.[1];
    return `${name && p.preset !== 'all' ? name + ': ' : ''}${f(p.from)} – ${f(p.to)}`;
  }

  function periodHtml() {
    const p = state.period;
    return `<div class="period">
      <span class="label"><i class="codicon codicon-calendar"></i>Zeitraum</span>
      <div class="seg">${PRESETS.map(([k, l]) => `<button data-preset="${k}" class="${p.preset === k ? 'on' : ''}">${l}</button>`).join('')}</div>
      <div class="date-range ${p.preset === 'custom' ? 'custom' : ''}" title="Eigenen Zeitraum im Kalender wählen">
        <input type="date" id="dateFrom" value="${p.from}" aria-label="Von">
        <span>–</span>
        <input type="date" id="dateTo" value="${p.to}" aria-label="Bis">
      </div>
    </div>`;
  }

  async function renderFilterbar() {
    const bar = $('filterbar');
    const filters = state.report.filters || [];
    const showPeriod = state.report.settings?.showPeriod !== false;
    if (!filters.length && !showPeriod) { bar.classList.add('hidden'); return; }
    // Werte aus allen Quellen des Reports sammeln, die die Spalte enthalten
    const sourceIds = [...new Set(state.report.widgets.map((w) => w.source).filter(Boolean))];
    const datasets = (await Promise.allSettled(sourceIds.map((s) => DS.data.load(s)))).filter((r) => r.status === 'fulfilled').map((r) => r.value);
    bar.innerHTML = (showPeriod ? periodHtml() : '') + (filters.length ? `<span class="label"><i class="codicon codicon-filter"></i>Filter</span>` : '') + filters.map((f) => {
      const values = new Set();
      datasets.forEach((d) => { if (d.columns.some((c) => c.name === f.column)) DS.data.distinct(d.rows, f.column).forEach((v) => values.add(v)); });
      const cur = state.filterValues[f.column] ?? '';
      const opts = [...values].sort((a, b) => String(a).localeCompare(String(b), 'de', { numeric: true }));
      return `<label class="flt"><span>${esc(f.label || f.column)}</span>
        <select data-col="${esc(f.column)}" class="${cur !== '' ? 'active' : ''}"><option value="">Alle</option>
        ${opts.map((v) => `<option value="${esc(v)}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>`;
    }).join('') + `<button class="btn" id="btnResetFilters" title="Alle Filter zurücksetzen"><i class="codicon codicon-clear-all"></i>Zurücksetzen</button>`;
    bar.classList.remove('hidden');
    bar.querySelectorAll('select').forEach((s) => (s.onchange = () => {
      state.filterValues[s.dataset.col] = s.value;
      s.classList.toggle('active', s.value !== '');
      sessionStorage.setItem('ds.filters.' + state.report.id, JSON.stringify(state.filterValues));
      renderWidgets();
    }));
    $('btnResetFilters').onclick = () => {
      state.filterValues = {};
      sessionStorage.removeItem('ds.filters.' + state.report.id);
      setPeriod('all');
      renderFilterbar(); renderWidgets();
    };
    // Zeitraum: Schnellauswahl + Kalender
    bar.querySelectorAll('[data-preset]').forEach((b) => (b.onclick = () => {
      setPeriod(b.dataset.preset);
      renderFilterbar(); renderWidgets();
    }));
    ['dateFrom', 'dateTo'].forEach((id) => { if ($(id)) $(id).onchange = () => {
      let from = $('dateFrom').value, to = $('dateTo').value;
      if (from && to && from > to) [from, to] = [to, from];
      setPeriod(from || to ? 'custom' : 'all', from, to);
      renderFilterbar(); renderWidgets();
    }; });
  }

  function filterText() {
    const parts = reportRules().filter((r) => r.column !== '@date')
      .map((r) => `${(state.report.filters.find((f) => f.column === r.column)?.label) || r.column} = ${r.value}`);
    if (periodText()) parts.unshift(`Zeitraum ${periodText()}`);
    return parts.join(', ');
  }
  const renderCtx = () => ({ reportFilters: reportRules(), dateColumn: state.report.settings?.dateColumn || '', period: state.period });

  /* ---------- Widgets ---------- */
  const ASK = `<button class="btn icon ai-ask" data-act="ask" title="KI fragen: Fragen zu diesem Widget stellen"><i class="codicon codicon-sparkle"></i></button>`;
  const TOOLS = `
    <button class="btn icon" data-act="csv" title="Daten als CSV herunterladen"><i class="codicon codicon-desktop-download"></i></button>
    <button class="btn icon" data-act="png" title="Als Bild speichern"><i class="codicon codicon-file-media"></i></button>
    <button class="btn icon" data-act="max" title="Vergrößern"><i class="codicon codicon-screen-full"></i></button>`;

  async function renderReport() {
    const r = state.report;
    $('reportTitle').textContent = r.name;
    $('reportDesc').textContent = r.description || '';
    document.title = `${r.name} – Dashboard Studio`;
    $('stReport').innerHTML = `<i class="codicon codicon-graph"></i>${esc(r.name)}`;
    $('stWidgets').innerHTML = `<i class="codicon codicon-layout"></i>${r.widgets.length} Widgets`;
    const grid = $('grid');
    grid.innerHTML = '';
    r.widgets.forEach((w) => {
      const el = DS.widgets.create(w, { tools: (w.type !== 'text' && w.source ? ASK : '') + TOOLS });
      el.querySelector('.widget-tools').addEventListener('click', (e) => onTool(e, el));
      grid.appendChild(el);
    });
    await renderFilterbar();
    await renderWidgets();
  }

  async function renderWidgets() {
    const n = reportRules().filter((r) => r.column !== '@date').length;
    const pt = periodText();
    $('stFilters').innerHTML = [pt ? `<i class="codicon codicon-calendar"></i>${esc(pt)}` : '', n ? `<i class="codicon codicon-filter-filled"></i>${n} Filter aktiv` : ''].filter(Boolean).join('&nbsp;&nbsp;&nbsp;');
    const els = [...$('grid').querySelectorAll('.widget')];
    await Promise.all(els.map((el) => DS.widgets.render(el, el._widget, renderCtx())));
    $('stUpdated').innerHTML = `<i class="codicon codicon-clock"></i>Stand ${DS.fmt.time()}`;
    DS.ai?.contextChanged();
  }

  async function refresh(force = true) {
    if (!state.report) return;
    const icon = $('btnRefresh').querySelector('.codicon');
    icon.classList.add('codicon-modifier-spin');
    if (force) DS.data.invalidate();
    await renderFilterbar();
    await renderWidgets();
    icon.classList.remove('codicon-modifier-spin');
  }

  function onTool(e, el) {
    const btn = e.target.closest('[data-act]');
    if (!btn) return;
    const w = el._widget;
    if (btn.dataset.act === 'ask') return DS.ai?.askWidget(w, el);
    if (btn.dataset.act === 'csv') {
      const csv = DS.widgets.resultToCsv(el);
      if (!csv) return DS.ui.toast('Keine Daten vorhanden.', 'error');
      DS.util.download(`${DS.util.fileSafe(w.title)}.csv`, '\ufeff' + csv, 'text/csv;charset=utf-8');
    }
    if (btn.dataset.act === 'png') {
      html2canvas(el, { backgroundColor: DS.theme.chart().panel, scale: 2, logging: false }).then((c) => c.toBlob((b) => DS.util.download(`${DS.util.fileSafe(w.title)}.png`, b)));
    }
    if (btn.dataset.act === 'max') {
      const big = DS.widgets.create({ ...w }, {});
      big.style.cssText = 'height:68vh;border:0';
      const m = DS.ui.modal({ title: w.title || 'Widget', icon: 'screen-full', content: big, width: '92vw' });
      m.body.style.padding = '0';
      DS.widgets.render(big, w, renderCtx());
    }
  }

  document.addEventListener('ds:theme', () => { if (state.report) renderWidgets(); });

  /* ---------- Auto-Refresh ---------- */
  function setupAutoRefresh() {
    clearInterval(state.timer);
    const secs = Number(state.report?.settings?.refreshSeconds) || 0;
    state.auto = localStorage.getItem('ds.auto') !== '0';
    const label = $('stAuto').querySelector('span');
    if (!secs) { label.textContent = 'Auto-Refresh aus'; $('stAuto').style.opacity = .7; return; }
    $('stAuto').style.opacity = state.auto ? 1 : .6;
    label.textContent = state.auto ? `Live · alle ${secs}s` : 'Live pausiert';
    if (state.auto) state.timer = setInterval(() => { if (!document.hidden) refresh(true); }, secs * 1000);
  }
  $('stAuto').onclick = () => {
    if (!Number(state.report?.settings?.refreshSeconds)) return DS.ui.toast('Für diesen Report ist im Admin kein Aktualisierungsintervall eingestellt.');
    localStorage.setItem('ds.auto', state.auto ? '0' : '1');
    setupAutoRefresh();
  };

  /* ---------- Buttons ---------- */
  $('reportSelect').onchange = (e) => openReport(e.target.value);
  $('btnRefresh').onclick = () => refresh(true);
  $('btnAddData').onclick = () => DS.sourcesUI.openAdd({
    onAdded: (src) => DS.ui.toast(`„${src.name}“ steht jetzt im Admin-Bereich als Datenquelle für Widgets zur Verfügung.`),
  });
  $('navSources').onclick = () => DS.sourcesUI.openManager({ onChange: () => refresh(true) });

  $('btnImport').onclick = async () => {
    const file = await DS.util.pickFile('.json,application/json');
    if (!file) return;
    try {
      const bundle = JSON.parse(await DS.util.readText(file));
      const res = await DS.api.importReport(bundle);
      res.warnings.forEach((w) => DS.ui.toast(w, 'error', 7000));
      DS.ui.toast(`Report „${res.report.name}“ importiert.`, 'success');
      await DS.data.loadSources();
      DS.data.invalidate();
      await loadReportList(res.report.id);
    } catch (e) { DS.ui.toast('Import fehlgeschlagen: ' + e.message, 'error'); }
  };

  $('btnExportJson').onclick = async () => {
    try {
      const bundle = await DS.api.exportReport(state.report.id);
      DS.util.download(`${DS.util.fileSafe(state.report.name)}.report.json`, JSON.stringify(bundle, null, 2));
      DS.ui.toast('Report inkl. Datenquellen exportiert.', 'success');
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  };

  const runExport = async (btn, fn, label) => {
    btn.disabled = true; DS.ui.loading(true);
    try { await fn({ report: state.report, gridEl: $('grid'), filterText: filterText() }); DS.ui.toast(`${label} erstellt.`, 'success'); }
    catch (e) { console.error(e); DS.ui.toast(`${label}-Export fehlgeschlagen: ${e.message}`, 'error'); }
    finally { btn.disabled = false; DS.ui.loading(false); }
  };
  $('btnPdf').onclick = (e) => runExport(e.currentTarget, DS.exporter.toPdf, 'PDF');
  $('btnPptx').onclick = (e) => runExport(e.currentTarget, DS.exporter.toPptx, 'PowerPoint');

  document.addEventListener('keydown', (e) => {
    if (e.key === 'F5' && !e.ctrlKey) { e.preventDefault(); refresh(true); }
  });

  /* ---------- Schnittstelle für die KI-Agenten (ai.js) ---------- */
  DS.host = {
    page: 'viewer',
    context: () => ({
      reportId: state.report?.id || '', reportName: state.report?.name || '',
      rules: state.report ? reportRules() : [], filterText: state.report ? filterText() : '',
    }),
    async addWidgets(widgets) {
      const r = await DS.api.report(state.report.id);
      r.widgets.push(...widgets);
      await DS.api.saveReport(r);
      await openReport(r.id);
    },
    openReport: (id) => loadReportList(id),
  };

  /* ---------- Start ---------- */
  (async () => {
    try {
      await DS.data.loadSources();
      await loadReportList();
    } catch (e) {
      showEmpty(true);
      DS.ui.toast(e.message, 'error', 10000);
    }
  })();
})();

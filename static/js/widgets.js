/* ==========================================================================
   widgets.js – Widget-Registry, Feld-Schemas (für das Admin-Panel) & Rendering
   ========================================================================== */
(() => {
  const { esc } = DS.util;

  /* ---------- Chart.js Grundeinstellungen passend zum Design (hell/dunkel) ---------- */
  DS.theme.applyChart = () => {
    if (!window.Chart) return;
    const c = DS.theme.chart();
    Chart.defaults.color = c.text;
    Chart.defaults.borderColor = c.grid;
    Chart.defaults.font.family = getComputedStyle(document.documentElement).getPropertyValue('--font') || 'Segoe UI';
    Chart.defaults.font.size = 11;
    Chart.defaults.plugins.tooltip.backgroundColor = c.tooltipBg;
    Chart.defaults.plugins.tooltip.borderColor = c.tooltipBorder;
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.titleColor = c.title;
    Chart.defaults.plugins.tooltip.bodyColor = c.body;
    Chart.defaults.plugins.legend.labels.boxWidth = 10;
    Chart.defaults.plugins.legend.labels.boxHeight = 10;
  };
  DS.theme.applyChart();

  /* ---------- Wiederverwendbare Felddefinitionen ---------- */
  const AGG = { key: 'agg', label: 'Aggregation', type: 'select', options: [
    ['sum', 'Summe'], ['avg', 'Durchschnitt'], ['count', 'Anzahl'], ['distinct', 'Anzahl eindeutig'], ['min', 'Minimum'], ['max', 'Maximum']] };
  const FORMAT = { key: 'format', label: 'Zahlenformat', type: 'select', options: [
    ['number', 'Zahl'], ['currency', 'Währung (€)'], ['percent', 'Prozent'], ['compact', 'Kompakt (1,2 Mio.)']] };
  const DECIMALS = { key: 'decimals', label: 'Nachkommastellen', type: 'number', min: 0, max: 4, placeholder: 'auto' };
  const DIM = { key: 'dimension', label: 'Dimension / Kategorie', type: 'column' };
  const MEASURES = { key: 'measures', label: 'Kennzahlen (Werte)', type: 'columns', colType: 'number' };
  const MEASURE = { key: 'measure', label: 'Kennzahl', type: 'column', colType: 'number', empty: '– Anzahl Zeilen –' };
  const SERIES = { key: 'seriesBy', label: 'Aufteilen nach (Serien)', type: 'column', empty: '– keine –' };
  const DATEGROUP = { key: 'dateGroup', label: 'Datum gruppieren', type: 'select', options: [
    ['none', 'nicht gruppieren'], ['day', 'Tag'], ['month', 'Monat'], ['quarter', 'Quartal'], ['year', 'Jahr']] };
  const SORT = { key: 'sort', label: 'Sortierung', type: 'select', options: [
    ['none', 'Original'], ['label', 'Nach Bezeichnung'], ['value-desc', 'Wert absteigend'], ['value-asc', 'Wert aufsteigend']] };
  const LIMIT = { key: 'limit', label: 'Max. Einträge (0 = alle)', type: 'number', min: 0 };

  const CHART_FIELDS = [DIM, MEASURES, AGG, SERIES, DATEGROUP, SORT, LIMIT, FORMAT, DECIMALS];

  /* ---------- Registry ---------- */
  const TYPES = {
    kpi: { label: 'KPI', icon: 'symbol-number', w: 3, h: 2, needsSource: true,
      fields: [MEASURE, AGG, FORMAT, DECIMALS,
        { key: 'prefix', label: 'Präfix', type: 'text' }, { key: 'suffix', label: 'Suffix', type: 'text' },
        { key: 'subtitle', label: 'Untertitel', type: 'text' },
        { key: 'target', label: 'Zielwert (Fortschrittsbalken)', type: 'number' },
        { key: 'trendColumn', label: 'Trend ggü. Vorperiode (Datumsspalte)', type: 'column', colType: 'date', empty: '– kein Trend –' },
        { key: 'trendGroup', label: 'Trend-Periode', type: 'select', options: [['month', 'Monat'], ['quarter', 'Quartal'], ['year', 'Jahr']] }],
      defaults: { agg: 'sum', format: 'number', trendGroup: 'month' } },
    gauge: { label: 'Tacho', icon: 'dashboard', w: 3, h: 3, needsSource: true,
      fields: [MEASURE, AGG, { key: 'min', label: 'Minimum', type: 'number' }, { key: 'max', label: 'Maximum', type: 'number' }, FORMAT, DECIMALS],
      defaults: { agg: 'avg', min: 0, max: 100, format: 'number' } },
    bar: { label: 'Balken', icon: 'graph', w: 6, h: 4, needsSource: true, chart: true,
      fields: [...CHART_FIELDS, { key: 'stacked', label: 'Gestapelt', type: 'checkbox' }], defaults: { agg: 'sum', sort: 'none' } },
    hbar: { label: 'Balken horiz.', icon: 'list-flat', w: 6, h: 4, needsSource: true, chart: true,
      fields: [...CHART_FIELDS, { key: 'stacked', label: 'Gestapelt', type: 'checkbox' }], defaults: { agg: 'sum', sort: 'value-desc', limit: 10 } },
    line: { label: 'Linie', icon: 'graph-line', w: 6, h: 4, needsSource: true, chart: true,
      fields: [...CHART_FIELDS, { key: 'smooth', label: 'Geglättet', type: 'checkbox' }, { key: 'points', label: 'Punkte anzeigen', type: 'checkbox' }],
      defaults: { agg: 'sum', smooth: true, points: true } },
    area: { label: 'Fläche', icon: 'pulse', w: 6, h: 4, needsSource: true, chart: true,
      fields: [...CHART_FIELDS, { key: 'stacked', label: 'Gestapelt', type: 'checkbox' }, { key: 'smooth', label: 'Geglättet', type: 'checkbox' }],
      defaults: { agg: 'sum', smooth: true } },
    pie: { label: 'Kreis', icon: 'pie-chart', w: 4, h: 4, needsSource: true, chart: true,
      fields: [DIM, MEASURE, AGG, SORT, LIMIT, FORMAT, DECIMALS], defaults: { agg: 'sum', sort: 'value-desc', limit: 8 } },
    doughnut: { label: 'Ring', icon: 'circle-large-outline', w: 4, h: 4, needsSource: true, chart: true,
      fields: [DIM, MEASURE, AGG, SORT, LIMIT, FORMAT, DECIMALS], defaults: { agg: 'sum', sort: 'value-desc', limit: 8 } },
    polar: { label: 'Polar', icon: 'target', w: 4, h: 4, needsSource: true, chart: true,
      fields: [DIM, MEASURE, AGG, SORT, LIMIT, FORMAT, DECIMALS], defaults: { agg: 'sum', sort: 'value-desc', limit: 8 } },
    radar: { label: 'Radar', icon: 'compass', w: 4, h: 4, needsSource: true, chart: true,
      fields: [DIM, MEASURES, AGG, SERIES, SORT, LIMIT, FORMAT, DECIMALS], defaults: { agg: 'avg' } },
    scatter: { label: 'Streuung', icon: 'circle-small-filled', w: 6, h: 4, needsSource: true, chart: true,
      fields: [{ key: 'xColumn', label: 'X-Achse', type: 'column', colType: 'number' }, { key: 'yColumn', label: 'Y-Achse', type: 'column', colType: 'number' },
        { key: 'seriesBy', label: 'Gruppieren nach (Farbe)', type: 'column', empty: '– keine –' }, LIMIT, FORMAT],
      defaults: { limit: 500 } },
    table: { label: 'Tabelle', icon: 'table', w: 6, h: 4, needsSource: true,
      fields: [{ key: 'mode', label: 'Modus', type: 'select', options: [['raw', 'Rohdaten'], ['grouped', 'Gruppiert (Pivot)']] },
        { key: 'columns', label: 'Spalten (Rohdaten, leer = alle)', type: 'columns', showIf: (o) => o.mode !== 'grouped' },
        { ...DIM, showIf: (o) => o.mode === 'grouped' }, { ...MEASURES, showIf: (o) => o.mode === 'grouped' },
        { ...AGG, showIf: (o) => o.mode === 'grouped' }, { ...DATEGROUP, showIf: (o) => o.mode === 'grouped' },
        SORT, LIMIT, FORMAT, DECIMALS, { key: 'dataBars', label: 'Datenbalken in Zahlenspalten', type: 'checkbox' }],
      defaults: { mode: 'raw', limit: 100, sort: 'none' } },
    text: { label: 'Text', icon: 'markdown', w: 4, h: 2, needsSource: false,
      fields: [{ key: 'content', label: 'Inhalt (Markdown: # Überschrift, **fett**, - Liste, `code`)', type: 'textarea' }],
      defaults: { content: '## Überschrift\nFreitext mit **Hervorhebung**.' } },
  };

  /* ---------- Hilfen ---------- */
  function measuresOf(o) {
    if (o.measures && o.measures.length) return o.measures;
    return o.measure ? [o.measure] : [];
  }
  const OTHERS_COLOR = '#808080';
  const isAdditive = (o) => !measuresOf(o).length || o.agg === 'sum' || o.agg === 'count';
  function numOpts(o) { return { format: o.format, decimals: o.decimals === '' || o.decimals === undefined || o.decimals === null ? undefined : Number(o.decimals) }; }

  /** Kleiner Markdown-Renderer: Überschriften, Listen (- / 1.), Tabellen, **fett**, *kursiv*, `code`, Links, ---. */
  function markdown(src) {
    const lines = esc(src || '').split('\n');
    let html = '', list = null, table = null;
    const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\*(.+?)\*/g, '<em>$1</em>')
      .replace(/`(.+?)`/g, '<code>$1</code>').replace(/\[(.+?)\]\((https?:[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    const cells = (l) => l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    const closeTable = () => {
      if (!table) return;
      html += `<table class="md-table"><thead><tr>${table.head.map((c) => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${
        table.rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
      table = null;
    };
    for (const l of lines) {
      if (/^\s*\|.*\|\s*$/.test(l)) {
        closeList();
        if (!table) table = { head: cells(l), rows: [] };
        else if (!/^\s*\|?[\s:|-]+\|?\s*$/.test(l)) table.rows.push(cells(l));
        continue;
      }
      closeTable();
      const ul = l.match(/^\s*[-*•]\s+(.*)/), ol = l.match(/^\s*\d+[.)]\s+(.*)/);
      if (ul || ol) {
        const tag = ul ? 'ul' : 'ol';
        if (list !== tag) { closeList(); html += `<${tag}>`; list = tag; }
        html += `<li>${inline((ul || ol)[1])}</li>`;
        continue;
      }
      closeList();
      const h = l.match(/^(#{1,4})\s+(.*)/);
      if (h) { const n = Math.min(h[1].length, 3); html += `<h${n}>${inline(h[2])}</h${n}>`; }
      else if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) html += '<hr>';
      else if (l.trim()) html += `<p>${inline(l)}</p>`;
    }
    closeList(); closeTable();
    return html;
  }

  /** Spalte, auf die die Zeitraum-Auswahl wirkt: konfigurierte oder erste Datumsspalte der Quelle. */
  const periodColumn = (data, ctx) => (data.columns.some((c) => c.name === ctx.dateColumn) ? ctx.dateColumn : data.columns.find((c) => c.type === 'date')?.name);

  /** Report-Filter nur auf Spalten anwenden, die es in dieser Quelle gibt. */
  function effectiveRules(widget, data, ctx) {
    const cols = new Set(data.columns.map((c) => c.name));
    const rules = [...(widget.filters || [])];
    (ctx.reportFilters || []).forEach((r) => {
      if (r.column === '@date') {
        if (widget.options?.ignorePeriod) return;
        const col = periodColumn(data, ctx);
        if (col) rules.push({ ...r, column: col });
      } else if (cols.has(r.column)) rules.push(r);
    });
    return rules;
  }

  /**
   * Vergleichsbasis für den KPI-Trend. Ohne Zeitraum: letzte vollständige Periode gegen die davor (calendar).
   * Mit Zeitraum: gleich langer Abschnitt davor – aber nur, wenn die Daten so weit zurückreichen. Sonst null.
   */
  function trendBase(widget, data, ctx) {
    const p = ctx.period, col = periodColumn(data, ctx);
    if (!col || widget.options?.ignorePeriod || !(p?.from || p?.to)) return { calendar: true };
    const prev = DS.data.previousRange(p);
    if (!prev || (widget.filters || []).some((f) => f.column === col && f.value !== '')) return null;
    let first = '';
    data.rows.forEach((r) => { const d = r[col]; if (typeof d === 'string' && (!first || d < first)) first = d; });
    if (!first || first.slice(0, 10) > prev.from) return null;
    const rules = effectiveRules(widget, data, { ...ctx, reportFilters: (ctx.reportFilters || []).filter((r) => r.column !== '@date') });
    rules.push({ column: col, op: '>=', value: prev.from }, { column: col, op: '<=', value: prev.to + 'T23:59:59' });
    return { rows: DS.data.filter(data.rows, rules), prev, current: p };
  }

  /* ---------- Chart-Konfiguration ---------- */
  function buildChart(widget, rows) {
    const o = { ...TYPES[widget.type].defaults, ...widget.options };
    const st = widget.style || {};
    const nf = numOpts(o);
    const legend = st.showLegend !== false;
    const grid = st.showGrid !== false;
    const tooltipLabel = (c) => `${c.dataset.label ? c.dataset.label + ': ' : ''}${DS.fmt.number(c.parsed?.y ?? c.parsed?.x ?? c.parsed?.r ?? c.parsed, nf)}`;
    const base = {
      responsive: true, maintainAspectRatio: false, animation: { duration: 350 },
      plugins: { legend: { display: legend, position: 'bottom' }, tooltip: { callbacks: { label: tooltipLabel } } },
    };
    const t = widget.type;

    if (t === 'scatter') {
      const limited = o.limit > 0 ? rows.slice(0, o.limit) : rows;
      const groups = o.seriesBy ? DS.data.distinct(limited, o.seriesBy).slice(0, 10) : [null];
      const colors = DS.theme.colors(widget, groups.length);
      return { result: { rows: limited }, config: {
        type: 'scatter',
        data: { datasets: groups.map((g, i) => ({
          label: g === null ? `${o.yColumn} / ${o.xColumn}` : String(g),
          data: limited.filter((r) => g === null || r[o.seriesBy] === g).map((r) => ({ x: r[o.xColumn], y: r[o.yColumn] })),
          backgroundColor: DS.theme.alpha(colors[i], .7), borderColor: colors[i], pointRadius: 4, pointHoverRadius: 6 })) },
        options: { ...base, plugins: { ...base.plugins, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${DS.fmt.number(c.parsed.x)} / ${DS.fmt.number(c.parsed.y, nf)}` } } },
          scales: { x: { title: { display: true, text: o.xColumn }, grid: { display: grid } }, y: { title: { display: true, text: o.yColumn }, grid: { display: grid } } } },
      } };
    }

    const circular = ['pie', 'doughnut', 'polar'].includes(t);
    const agg = DS.data.aggregate(rows, { ...o, measures: measuresOf(o), others: circular });
    const n = circular ? agg.labels.length : agg.series.length;
    const colors = DS.theme.colors(widget, Math.max(n, 1));

    if (circular) {
      if (agg.others) colors[n - 1] = OTHERS_COLOR;
      const shares = isAdditive(o);          // Anteile ergeben nur bei Summe/Anzahl Sinn, nicht bei Durchschnitten
      return { result: agg, config: {
        type: t === 'polar' ? 'polarArea' : t,
        data: { labels: agg.labels, datasets: [{ label: agg.series[0]?.name, data: agg.series[0]?.values || [],
          backgroundColor: t === 'polar' ? colors.map((c) => DS.theme.alpha(c, .65)) : colors, borderColor: DS.theme.chart().panel, borderWidth: 2 }] },
        options: { ...base, cutout: t === 'doughnut' ? '62%' : undefined,
          plugins: { ...base.plugins, legend: { display: legend, position: 'right' },
            tooltip: { callbacks: { label: (c) => {
              const sum = c.dataset.data.reduce((a, b) => a + b, 0);
              return `${c.label}: ${DS.fmt.number(c.raw, nf)}` + (shares ? ` (${DS.fmt.number(sum ? (c.raw / sum) * 100 : 0, { decimals: 1 })} %)` : '');
            } } } },
          scales: t === 'polar' ? { r: { grid: { color: DS.theme.chart().grid }, ticks: { backdropColor: 'transparent', callback: (v) => DS.fmt.number(v, { format: 'compact' }) } } } : undefined },
      } };
    }

    if (t === 'radar') {
      return { result: agg, config: {
        type: 'radar',
        data: { labels: agg.labels, datasets: agg.series.map((s, i) => ({ label: s.name, data: s.values, borderColor: colors[i],
          backgroundColor: DS.theme.alpha(colors[i], .18), pointBackgroundColor: colors[i], borderWidth: 2 })) },
        options: { ...base, scales: { r: { grid: { color: DS.theme.chart().grid }, angleLines: { color: DS.theme.chart().grid }, pointLabels: { color: DS.theme.chart().pointLabels },
          ticks: { backdropColor: 'transparent', callback: (v) => DS.fmt.number(v, { format: 'compact' }) } } } },
      } };
    }

    // bar / hbar / line / area
    const horizontal = t === 'hbar';
    const isLine = t === 'line' || t === 'area';
    const valueAxis = { stacked: !!o.stacked, grid: { display: grid }, ticks: { callback: (v) => DS.fmt.number(v, { ...nf, format: nf.format === 'currency' ? 'compact' : nf.format, decimals: undefined }) } };
    const catAxis = { stacked: !!o.stacked, grid: { display: false }, ticks: { autoSkip: true, maxRotation: 0 } };
    return { result: agg, config: {
      type: isLine ? 'line' : 'bar',
      data: { labels: agg.labels, datasets: agg.series.map((s, i) => ({
        label: s.name, data: s.values, borderColor: colors[i],
        backgroundColor: isLine ? DS.theme.alpha(colors[i], t === 'area' ? .25 : .1) : DS.theme.alpha(colors[i], .85),
        hoverBackgroundColor: colors[i], borderWidth: isLine ? 2 : 0, borderRadius: isLine ? 0 : 3,
        fill: t === 'area' ? (o.stacked ? (i === 0 ? 'origin' : '-1') : 'origin') : false,
        tension: o.smooth ? 0.35 : 0, pointRadius: t === 'line' && o.points !== false ? 3 : 0, pointHoverRadius: 5,
        maxBarThickness: 48 })) },
      options: { ...base, indexAxis: horizontal ? 'y' : 'x', interaction: { mode: 'index', intersect: false },
        plugins: { ...base.plugins, legend: { display: legend && agg.series.length > 1, position: 'bottom' } },
        scales: horizontal ? { x: valueAxis, y: catAxis } : { x: catAxis, y: { ...valueAxis, stacked: t === 'area' ? !!o.stacked : valueAxis.stacked } } },
    } };
  }

  /* ---------- Renderer für Nicht-Charts ---------- */
  function renderKpi(body, widget, rows, base) {
    const o = { ...TYPES.kpi.defaults, ...widget.options };
    const nf = numOpts(o);
    const val = DS.data.reduce(rows.map((r) => (o.measure ? r[o.measure] : 1)), o.measure ? o.agg : 'count');
    const color = DS.util.color(widget.style?.color);
    const value = (rs) => DS.data.reduce(rs.map((r) => (o.measure ? r[o.measure] : 1)), o.measure ? o.agg : 'count');
    const day = (s) => new Date(s + 'T00:00:00').toLocaleDateString('de-DE');
    let cmp = null;                          // { cur, prev, curName, prevName, label }
    if (o.trendColumn && base?.rows) {
      const range = (p) => `${day(p.from)} – ${day(p.to)}`;
      cmp = { cur: val, prev: base.rows.length ? value(base.rows) : null, curName: range(base.current), prevName: range(base.prev), label: base.prev.label };
    } else if (o.trendColumn && base?.calendar) {
      const per = DS.data.aggregate(rows, { dimension: o.trendColumn, dateGroup: o.trendGroup || 'month', measures: o.measure ? [o.measure] : [], agg: o.agg, sort: 'label' });
      const v = per.series[0]?.values || [];
      // Laufende (unvollständige) Periode nicht mit einer vollen vergleichen
      const today = new Date();
      const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
      let n = v.length;
      if (n && per.labels[n - 1] === DS.data.dateKey(iso, o.trendGroup || 'month')) n -= 1;
      if (n >= 2) cmp = { cur: v[n - 1], prev: v[n - 2], curName: per.labels[n - 1], prevName: per.labels[n - 2], label: per.labels[n - 2] };
    }
    let delta = '', trend = null;
    if (cmp && cmp.prev && typeof cmp.cur === 'number') {
      const pct = ((cmp.cur - cmp.prev) / Math.abs(cmp.prev)) * 100;
      const up = pct >= 0;
      trend = { periode: cmp.curName, wert: cmp.cur, vorperiode: cmp.prevName, vorperiodeWert: cmp.prev, aenderungProzent: Math.round(pct * 10) / 10 };
      delta = `<span class="kpi-delta ${up ? 'up' : 'down'}" title="${esc(`${cmp.curName} gegenüber ${cmp.prevName}`)}"><i class="codicon codicon-arrow-${up ? 'up' : 'down'}" style="font-size:12px"></i> ${DS.fmt.number(Math.abs(pct), { decimals: 1 })} % ggü. ${esc(cmp.label)}</span>`;
    }
    const target = Number(o.target);
    const bar = target > 0 ? `<div class="kpi-bar" title="${DS.fmt.number((val / target) * 100, { decimals: 1 })} % vom Ziel"><div style="width:${Math.min(100, (val / target) * 100)}%;background:${color}"></div></div>
      <div class="kpi-sub">${DS.fmt.number((val / target) * 100, { decimals: 0 })} % von ${DS.fmt.number(target, nf)}</div>` : '';
    body.innerHTML = `<div class="kpi">
      <div class="kpi-value" style="${color ? `color:${color}` : ''}">${esc(o.prefix || '')}${DS.fmt.number(val, nf)}${esc(o.suffix || '')}</div>
      ${o.subtitle ? `<div class="kpi-sub">${esc(o.subtitle)}</div>` : ''}${delta}${bar}</div>`;
    return { value: val, ...(trend ? { trend } : {}), ...(target > 0 ? { ziel: target } : {}) };
  }

  function renderGauge(body, widget, rows, el) {
    const o = { ...TYPES.gauge.defaults, ...widget.options };
    const nf = numOpts(o);
    const val = DS.data.reduce(rows.map((r) => (o.measure ? r[o.measure] : 1)), o.measure ? o.agg : 'count') ?? 0;
    const min = Number(o.min) || 0, max = Number(o.max) || 100;
    const clamped = Math.max(min, Math.min(max, val));
    const ratio = (clamped - min) / ((max - min) || 1);
    const color = DS.util.color(widget.style?.color) || (ratio > 0.66 ? '#4ec9b0' : ratio > 0.33 ? '#4fc1ff' : '#b02a35');
    body.innerHTML = `<canvas></canvas><div style="position:absolute;left:0;right:0;bottom:14%;text-align:center;pointer-events:none">
      <div class="kpi-value">${DS.fmt.number(val, nf)}</div><div class="kpi-sub">${DS.fmt.number(min, nf)} – ${DS.fmt.number(max, nf)}</div></div>`;
    el._chart = new Chart(body.querySelector('canvas'), {
      type: 'doughnut',
      data: { datasets: [{ data: [clamped - min, max - clamped], backgroundColor: [color, DS.theme.chart().track], borderWidth: 0 }] },
      options: { responsive: true, maintainAspectRatio: false, rotation: -90, circumference: 180, cutout: '76%',
        layout: { padding: { bottom: 10 } }, plugins: { legend: { display: false }, tooltip: { enabled: false } }, animation: { duration: 500 } },
    });
    return { value: val, labels: ['Wert'], series: [{ name: o.measure || 'Wert', values: [val] }] };
  }

  function renderTable(body, widget, rows, columnsMeta, el) {
    const o = { ...TYPES.table.defaults, ...widget.options };
    const nf = numOpts(o);
    let header, data;
    if (o.mode === 'grouped' && o.dimension) {
      const agg = DS.data.aggregate(rows, { ...o, measures: measuresOf(o) });
      header = [o.dimension, ...agg.series.map((s) => s.name)];
      data = agg.labels.map((l, i) => [l, ...agg.series.map((s) => s.values[i])]);
    } else {
      header = o.columns && o.columns.length ? o.columns : columnsMeta.map((c) => c.name);
      data = rows.map((r) => header.map((h) => r[h]));
      if (o.sort === 'label') data.sort((a, b) => String(a[0]).localeCompare(String(b[0]), 'de', { numeric: true }));
      if (o.limit > 0) data = data.slice(0, o.limit);
    }
    // Interaktive Sortierung (Klick auf Spaltenkopf)
    const s = el._tableSort;
    if (s && s.col < header.length) {
      data.sort((a, b) => {
        const x = a[s.col], y = b[s.col];
        const r = typeof x === 'number' && typeof y === 'number' ? x - y : String(x ?? '').localeCompare(String(y ?? ''), 'de', { numeric: true });
        return s.dir * r;
      });
    }
    const maxes = header.map((_, i) => Math.max(0, ...data.map((r) => (typeof r[i] === 'number' ? Math.abs(r[i]) : 0))));
    const isNum = header.map((_, i) => data.some((r) => typeof r[i] === 'number'));
    const ownColor = DS.util.color(widget.style?.color);
    const barColor = ownColor ? DS.theme.alpha(ownColor, .35) : '';
    body.innerHTML = `<div class="table-wrap"><table class="data"><thead><tr>${header.map((h, i) =>
      `<th data-col="${i}" class="${isNum[i] ? 'num' : ''}">${esc(h)}${s && s.col === i ? (s.dir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('')}</tr></thead>
      <tbody>${data.map((r) => `<tr>${r.map((v, i) => {
        if (typeof v !== 'number') return `<td>${esc(v ?? '')}</td>`;
        const bar = o.dataBars && maxes[i] ? `<span class="cell-bar" style="width:${Math.round((Math.abs(v) / maxes[i]) * 50)}px;${barColor ? `background:${barColor}` : ''}"></span>` : '';
        return `<td class="num">${bar}${DS.fmt.number(v, nf)}</td>`;
      }).join('')}</tr>`).join('')}</tbody></table>
      ${data.length ? '' : '<div class="widget-empty">Keine Zeilen</div>'}</div>`;
    body.querySelectorAll('th').forEach((th) => th.addEventListener('click', (e) => {
      e.stopPropagation();
      const col = Number(th.dataset.col);
      el._tableSort = { col, dir: el._tableSort?.col === col ? -el._tableSort.dir : -1 };
      renderTable(body, widget, rows, columnsMeta, el);
    }));
    return { header, data };
  }

  /* ---------- Öffentliche API ---------- */
  function sizeStyle(widget) {
    return `grid-column: span ${Math.max(1, Math.min(12, widget.w || 4))}; grid-row: span ${Math.max(1, Math.min(12, widget.h || 3))};`;
  }

  /** Erzeugt das Widget-Element (Rahmen + Kopf). Inhalt kommt über render(). */
  function create(widget, ctx = {}) {
    const el = DS.util.h(`<div class="widget" data-id="${esc(widget.id)}"></div>`);
    el._widget = widget;
    applyFrame(el, widget, ctx);
    return el;
  }

  function applyFrame(el, widget, ctx = {}) {
    el.style.cssText = sizeStyle(widget);
    const st = widget.style || {};
    el.className = `widget style-${st.variant || 'default'}${el.classList.contains('selected') ? ' selected' : ''}`;
    if (st.accentBar) el.style.setProperty('--w-accent', DS.util.color(st.color) || 'var(--red)');
    const hasFilter = (widget.filters || []).some((f) => f.column && f.value !== '');
    el.innerHTML = `
      <div class="widget-head">
        <div class="widget-title" title="${esc(widget.title)}">${esc(widget.title || '')}</div>
        ${hasFilter ? '<i class="codicon codicon-filter flt-indicator" title="Widget-Filter aktiv"></i>' : ''}
        <div class="widget-tools">${ctx.tools || ''}</div>
      </div>
      <div class="widget-body"></div>
      ${ctx.editing ? '<div class="resize-handle" title="Größe ziehen"></div>' : ''}`;
    if (!widget.title && widget.type === 'text' && !ctx.editing) el.querySelector('.widget-head').style.minHeight = '8px';
  }

  async function render(el, widget, ctx = {}) {
    const body = el.querySelector('.widget-body');
    if (el._chart) { el._chart.destroy(); el._chart = null; }
    el._result = null;
    const def = TYPES[widget.type];
    if (!def) { body.innerHTML = `<div class="widget-error"><i class="codicon codicon-error"></i>Unbekannter Typ „${esc(widget.type)}“</div>`; return; }

    if (widget.type === 'text') {
      body.innerHTML = `<div class="text-widget">${markdown(widget.options?.content)}</div>`;
      return;
    }
    if (!widget.source) {
      body.innerHTML = `<div class="widget-empty"><i class="codicon codicon-database"></i>Keine Datenquelle gewählt</div>`;
      return;
    }
    body.innerHTML = `<div class="widget-empty"><i class="codicon codicon-loading codicon-modifier-spin"></i></div>`;
    let data;
    try {
      data = await DS.data.load(widget.source);
    } catch (e) {
      body.innerHTML = `<div class="widget-error"><i class="codicon codicon-error"></i>${esc(e.message)}</div>`;
      return;
    }
    if (!el.isConnected && !ctx.offscreen) return;
    const rows = DS.data.filter(data.rows, effectiveRules(widget, data, ctx));
    try {
      if (widget.type === 'kpi') el._result = renderKpi(body, widget, rows, trendBase(widget, data, ctx));
      else if (widget.type === 'gauge') el._result = renderGauge(body, widget, rows, el);
      else if (widget.type === 'table') el._result = renderTable(body, widget, rows, data.columns, el);
      else {
        const o = { ...def.defaults, ...widget.options };
        const needs = widget.type === 'scatter' ? (o.xColumn && o.yColumn) : o.dimension;
        if (!needs) { body.innerHTML = `<div class="widget-empty"><i class="codicon codicon-settings-gear"></i>${widget.type === 'scatter' ? 'X- und Y-Achse wählen' : 'Dimension wählen'}</div>`; return; }
        const { config, result } = buildChart(widget, rows);
        body.innerHTML = '<canvas></canvas>';
        el._chart = new Chart(body.querySelector('canvas'), config);
        el._result = result;
      }
      if (!rows.length && widget.type !== 'table') body.insertAdjacentHTML('beforeend', '<div class="widget-empty" style="position:absolute;inset:0">Keine Daten für die aktuellen Filter</div>');
    } catch (e) {
      console.error(e);
      body.innerHTML = `<div class="widget-error"><i class="codicon codicon-error"></i>${esc(e.message)}</div>`;
    }
  }

  /** Ergebnisdaten eines Widgets als CSV (für „Daten herunterladen“). */
  function resultToCsv(el) {
    const r = el._result;
    if (!r) return null;
    const q = (v) => { const s = String(v ?? ''); return /[;"\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    let rows = [];
    if (r.header) rows = [r.header, ...r.data];
    else if (r.labels) rows = [['Kategorie', ...r.series.map((s) => s.name)], ...r.labels.map((l, i) => [l, ...r.series.map((s) => s.values[i])])];
    else if (r.rows) { const k = Object.keys(r.rows[0] || {}); rows = [k, ...r.rows.map((x) => k.map((c) => x[c]))]; }
    else if (r.value !== undefined) rows = [['Wert'], [r.value]];
    return rows.map((row) => row.map((v) => q(typeof v === 'number' ? String(v).replace('.', ',') : v)).join(';')).join('\n');
  }

  function newWidget(type) {
    const def = TYPES[type];
    return { id: DS.util.uid('w'), type, title: def.label, w: def.w, h: def.h, source: '', options: DS.util.clone(def.defaults), filters: [], style: { variant: 'default', palette: 'studio', showLegend: true, showGrid: true } };
  }

  DS.widgets = { TYPES, create, applyFrame, render, resultToCsv, newWidget, measuresOf, isAdditive, OTHERS_COLOR, sizeStyle, markdown };
})();

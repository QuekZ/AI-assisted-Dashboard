/* ==========================================================================
   admin.js – Report-Editor: Reports verwalten, Widgets per Drag & Drop
              anordnen, Größe ziehen, Eigenschaften-Panel, Undo, Speichern
   ========================================================================== */
(() => {
  const { esc, clone, debounce } = DS.util;
  const T = DS.widgets.TYPES;
  const $ = (id) => document.getElementById(id);

  const state = {
    reports: [], report: null, selected: null, dirty: false,
    undo: [], lastUndoAt: 0, lastSource: localStorage.getItem('ds.lastSource') || '',
    columnsCache: {},   // sourceId -> columns
  };

  /* ====================== Reports ====================== */
  async function loadReportList() {
    state.reports = await DS.api.reports();
    renderReportList();
  }

  function renderReportList() {
    const box = $('reportList');
    box.innerHTML = state.reports.length ? state.reports.map((r) => `
      <div class="list-item ${state.report?.id === r.id ? 'active' : ''}" data-id="${esc(r.id)}" title="${esc(r.description || r.name)}">
        <i class="codicon codicon-graph" style="color:var(--blue)"></i><span class="name">${esc(r.name)}</span>
        <span class="meta">${r.widgetCount}</span>
        <span class="actions">
          <button class="btn icon" data-act="rename" title="Umbenennen"><i class="codicon codicon-edit"></i></button>
          <button class="btn icon" data-act="dup" title="Duplizieren"><i class="codicon codicon-copy"></i></button>
          <button class="btn icon" data-act="export" title="Exportieren"><i class="codicon codicon-cloud-upload"></i></button>
          <button class="btn icon danger" data-act="delete" title="Löschen"><i class="codicon codicon-trash"></i></button>
        </span>
      </div>`).join('') : '<p class="hint" style="padding:0 22px">Keine Reports.</p>';
    box.querySelectorAll('.list-item').forEach((it) => it.addEventListener('click', async (e) => {
      const id = it.dataset.id;
      const act = e.target.closest('[data-act]')?.dataset.act;
      if (act === 'delete') return deleteReport(id);
      if (act === 'dup') return duplicateReport(id);
      if (act === 'export') return exportReport(id);
      if (act === 'rename') return renameReport(id);
      if (id !== state.report?.id) openReport(id);
    }));
  }

  async function confirmDiscard() {
    return !state.dirty || DS.ui.confirm('Es gibt ungespeicherte Änderungen. Verwerfen?', { title: 'Ungespeicherte Änderungen', ok: 'Verwerfen', danger: true });
  }

  async function openReport(id, { force = false } = {}) {
    if (!force && !(await confirmDiscard())) return;
    try {
      state.report = await DS.api.report(id);
      state.report.widgets ||= []; state.report.filters ||= []; state.report.settings ||= {};
      state.undo = []; state.selected = null;
      setDirty(false);
      localStorage.setItem('ds.lastReport', id);
      history.replaceState(null, '', `?report=${encodeURIComponent(id)}`);
      $('btnView').href = $('navView').href = `index.html?report=${encodeURIComponent(id)}`;
      showEmpty(false);
      renderReportList();
      renderSettings();
      renderCanvas();
      closeProps();
      DS.ai?.contextChanged();
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  }

  function showEmpty(on) {
    $('emptyState').classList.toggle('hidden', !on);
    $('reportArea').classList.toggle('hidden', on);
    ['btnSave', 'btnExport', 'btnUndo'].forEach((b) => ($(b).disabled = on));
    if (on) { state.report = null; $('tabName').textContent = '–'; $('reportSettings').innerHTML = '<p class="hint">Kein Report geöffnet.</p>'; updateStatus(); }
  }

  async function newReport() {
    if (!(await confirmDiscard())) return;
    const name = await DS.ui.prompt('Name des neuen Reports', 'Neuer Report', { title: 'Neuer Report', ok: 'Erstellen' });
    if (!name) return;
    try {
      const r = await DS.api.createReport({ name, description: '', settings: { refreshSeconds: 60 }, filters: [], widgets: [] });
      await loadReportList();
      await openReport(r.id, { force: true });
      DS.ui.toast('Report erstellt – ziehe Widgets aus dem Explorer auf die Arbeitsfläche.', 'success');
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  }

  async function renameReport(id) {
    const r = id === state.report?.id ? state.report : await DS.api.report(id);
    const name = await DS.ui.prompt('Neuer Name', r.name, { title: 'Report umbenennen' });
    if (!name) return;
    if (id === state.report?.id) { mutate(() => (state.report.name = name)); renderSettings(); await save(); }
    else { r.name = name; await DS.api.saveReport(r); await loadReportList(); }
  }

  async function duplicateReport(id) {
    try {
      const src = id === state.report?.id ? clone(state.report) : await DS.api.report(id);
      delete src.id; delete src.created;
      src.name += ' (Kopie)';
      const r = await DS.api.createReport(src);
      await loadReportList();
      DS.ui.toast(`„${r.name}“ erstellt.`, 'success');
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  }

  async function deleteReport(id) {
    const r = state.reports.find((x) => x.id === id);
    if (!(await DS.ui.confirm(`Report „${r?.name}“ endgültig löschen?`, { title: 'Report löschen', ok: 'Löschen', danger: true }))) return;
    try {
      await DS.api.deleteReport(id);
      DS.ui.toast('Report gelöscht.', 'success');
      await loadReportList();
      if (state.report?.id === id) {
        setDirty(false);
        if (state.reports[0]) openReport(state.reports[0].id, { force: true }); else showEmpty(true);
      }
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  }

  async function exportReport(id) {
    if (id === state.report?.id && state.dirty) await save();
    try {
      const bundle = await DS.api.exportReport(id);
      DS.util.download(`${DS.util.fileSafe(bundle.report.name)}.report.json`, JSON.stringify(bundle, null, 2));
      DS.ui.toast('Report inkl. Datenquellen exportiert.', 'success');
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  }

  async function importReport() {
    const file = await DS.util.pickFile('.json,application/json');
    if (!file) return;
    try {
      const res = await DS.api.importReport(JSON.parse(await DS.util.readText(file)));
      res.warnings.forEach((w) => DS.ui.toast(w, 'error', 7000));
      await DS.data.loadSources(); renderSources();
      await loadReportList();
      await openReport(res.report.id);
      DS.ui.toast(`Report „${res.report.name}“ importiert.`, 'success');
    } catch (e) { DS.ui.toast('Import fehlgeschlagen: ' + e.message, 'error'); }
  }

  async function save() {
    if (!state.report) return;
    try {
      state.report = Object.assign(state.report, await DS.api.saveReport(state.report));
      setDirty(false);
      await loadReportList();
      DS.ui.toast('Gespeichert.', 'success', 1800);
    } catch (e) { DS.ui.toast('Speichern fehlgeschlagen: ' + e.message, 'error'); }
  }

  /* ====================== Zustand / Undo ====================== */
  function setDirty(on) {
    state.dirty = on;
    $('tab').classList.toggle('dirty', on);
    $('btnSave').classList.toggle('dirty', on);
    $('stSaved').innerHTML = on ? '<i class="codicon codicon-circle-filled"></i>Ungespeichert' : '<i class="codicon codicon-check"></i>Gespeichert';
    updateStatus();
  }

  function pushUndo(coalesce = false) {
    const now = Date.now();
    if (coalesce && now - state.lastUndoAt < 1200) return;
    state.lastUndoAt = now;
    state.undo.push(JSON.stringify(state.report));
    if (state.undo.length > 60) state.undo.shift();
  }

  function undo() {
    const snap = state.undo.pop();
    if (!snap) return DS.ui.toast('Nichts zum Rückgängigmachen.');
    state.report = JSON.parse(snap);
    setDirty(true);
    renderSettings(); renderCanvas();
    if (state.selected && !findWidget(state.selected)) closeProps(); else if (state.selected) renderProps();
  }

  /** Zentrale Änderungsfunktion. */
  function mutate(fn, { coalesce = false } = {}) {
    pushUndo(coalesce);
    fn();
    setDirty(true);
  }

  const findWidget = (id) => state.report?.widgets.find((w) => w.id === id);

  function updateStatus() {
    const r = state.report;
    $('stReport').innerHTML = r ? `<i class="codicon codicon-graph"></i>${esc(r.name)}` : '';
    $('stWidgets').innerHTML = r ? `<i class="codicon codicon-layout"></i>${r.widgets.length} Widgets` : '';
    const w = state.selected && findWidget(state.selected);
    $('stSel').innerHTML = w ? `<i class="codicon codicon-symbol-field"></i>${esc(T[w.type]?.label)} · ${esc(w.w)}×${esc(w.h)}` : '';
    if (r) $('tabName').textContent = r.name;
  }

  /* ====================== Arbeitsfläche ====================== */
  const EDIT_TOOLS = `
    <button class="btn icon" data-act="dup" title="Duplizieren"><i class="codicon codicon-copy"></i></button>
    <button class="btn icon danger" data-act="del" title="Löschen"><i class="codicon codicon-trash"></i></button>`;

  function renderCanvas() {
    const r = state.report;
    $('reportTitle').textContent = r.name;
    $('reportDesc').textContent = r.description || '';
    const grid = $('grid');
    grid.innerHTML = '';
    r.widgets.forEach((w) => grid.appendChild(buildWidgetEl(w)));
    grid.appendChild(DS.util.h(`<div class="grid-drop-end" id="dropEnd"><i class="codicon codicon-add"></i>Widget hierher ziehen</div>`));
    bindDropEnd();
    r.widgets.forEach((w) => DS.widgets.render(grid.querySelector(`[data-id="${w.id}"]`), w, { editing: true }));
    updateStatus();
  }

  function buildWidgetEl(w) {
    const el = DS.widgets.create(w, { editing: true, tools: EDIT_TOOLS });
    if (state.selected === w.id) el.classList.add('selected');
    bindWidgetEl(el);
    return el;
  }

  /** Einzelnes Widget neu aufbauen (Rahmen + Inhalt). */
  function refreshWidget(id) {
    const w = findWidget(id);
    const old = $('grid').querySelector(`.widget[data-id="${id}"]`);
    if (!w || !old) return;
    if (old._chart) old._chart.destroy();
    const el = buildWidgetEl(w);
    old.replaceWith(el);
    DS.widgets.render(el, w, { editing: true });
    updateStatus();
  }
  const refreshWidgetDebounced = debounce(refreshWidget, 220);

  function bindWidgetEl(el) {
    const id = el.dataset.id;
    el.draggable = true;

    el.addEventListener('click', (e) => {
      const act = e.target.closest('[data-act]')?.dataset.act;
      if (act === 'del') { e.stopPropagation(); return deleteWidget(id); }
      if (act === 'dup') { e.stopPropagation(); return duplicateWidget(id); }
      if (e.target.closest('th')) return;   // Tabellen-Sortierung
      select(id);
    });

    // ---- Verschieben (HTML5 Drag & Drop) ----
    el.addEventListener('dragstart', (e) => {
      if (e.target.closest('.resize-handle')) { e.preventDefault(); return; }
      e.dataTransfer.setData('text/ds-move', id);
      e.dataTransfer.effectAllowed = 'move';
      setTimeout(() => el.classList.add('dragging'), 0);
    });
    el.addEventListener('dragend', () => { el.classList.remove('dragging'); clearDropMarks(); });
    el.addEventListener('dragover', (e) => {
      if (!isOurDrag(e)) return;
      e.preventDefault();
      clearDropMarks();
      const r = el.getBoundingClientRect();
      el.classList.add(e.clientX < r.left + r.width / 2 ? 'drop-before' : 'drop-after');
    });
    el.addEventListener('dragleave', () => el.classList.remove('drop-before', 'drop-after'));
    el.addEventListener('drop', (e) => {
      e.preventDefault();
      const after = el.classList.contains('drop-after');
      clearDropMarks();
      const targetIdx = state.report.widgets.findIndex((w) => w.id === id) + (after ? 1 : 0);
      handleDrop(e, targetIdx);
    });

    // ---- Größe ändern (Ecke ziehen, rastet im 12er-Raster ein) ----
    const handle = el.querySelector('.resize-handle');
    handle.addEventListener('pointerdown', (e) => {
      e.preventDefault(); e.stopPropagation();
      const w = findWidget(id);
      const grid = $('grid');
      const gap = 12;
      const colW = (grid.clientWidth - gap * 11) / 12;
      const rowH = 80;
      const start = { x: e.clientX, y: e.clientY, w: el.offsetWidth, h: el.offsetHeight, cw: w.w, ch: w.h };
      const badge = DS.util.h(`<div class="size-badge">${esc(w.w)}×${esc(w.h)}</div>`);
      el.appendChild(badge);
      handle.setPointerCapture(e.pointerId);
      const move = (ev) => {
        const nw = Math.max(1, Math.min(12, Math.round((start.w + ev.clientX - start.x + gap) / (colW + gap))));
        const nh = Math.max(1, Math.min(12, Math.round((start.h + ev.clientY - start.y + gap) / (rowH + gap))));
        el.style.gridColumn = `span ${nw}`; el.style.gridRow = `span ${nh}`;
        badge.textContent = `${nw}×${nh}`;
        el._pending = { nw, nh };
      };
      const up = () => {
        handle.removeEventListener('pointermove', move);
        handle.removeEventListener('pointerup', up);
        badge.remove();
        const p = el._pending; el._pending = null;
        if (p && (p.nw !== start.cw || p.nh !== start.ch)) {
          mutate(() => { w.w = p.nw; w.h = p.nh; });
          if (state.selected === id) renderProps();
          updateStatus();
        }
      };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', up);
    });
  }

  const isOurDrag = (e) => [...e.dataTransfer.types].some((t) => t === 'text/ds-move' || t === 'text/ds-new');
  function clearDropMarks() {
    document.querySelectorAll('.drop-before, .drop-after, .grid-drop-end.over').forEach((x) => x.classList.remove('drop-before', 'drop-after', 'over'));
  }

  function bindDropEnd() {
    const end = $('dropEnd');
    end.addEventListener('dragover', (e) => { if (isOurDrag(e)) { e.preventDefault(); end.classList.add('over'); } });
    end.addEventListener('dragleave', () => end.classList.remove('over'));
    end.addEventListener('drop', (e) => { e.preventDefault(); end.classList.remove('over'); handleDrop(e, state.report.widgets.length); });
  }

  function handleDrop(e, targetIdx) {
    const moveId = e.dataTransfer.getData('text/ds-move');
    const newType = e.dataTransfer.getData('text/ds-new');
    if (moveId) {
      const list = state.report.widgets;
      const from = list.findIndex((w) => w.id === moveId);
      if (from < 0) return;
      let to = targetIdx > from ? targetIdx - 1 : targetIdx;
      if (to === from) return;
      mutate(() => { const [w] = list.splice(from, 1); list.splice(to, 0, w); });
      renderCanvas();
    } else if (newType) {
      addWidget(newType, targetIdx);
    }
  }

  /* ====================== Widget-Aktionen ====================== */
  function autoConfigure(w) {
    const cols = state.columnsCache[w.source] || DS.data.sourceMeta(w.source)?.columns || [];
    const str = cols.find((c) => c.type === 'string')?.name;
    const date = cols.find((c) => c.type === 'date')?.name;
    const num = cols.find((c) => c.type === 'number')?.name;
    const o = w.options;
    if (T[w.type].chart && w.type !== 'scatter' && !o.dimension) {
      if ((w.type === 'line' || w.type === 'area') && date) { o.dimension = date; o.dateGroup = 'month'; }
      else o.dimension = str || date;
      if (num && !o.measures?.length && !o.measure) { if (['pie', 'doughnut', 'polar'].includes(w.type)) o.measure = num; else o.measures = [num]; }
    }
    if (w.type === 'scatter' && !o.xColumn) { const nums = cols.filter((c) => c.type === 'number'); o.xColumn = nums[0]?.name; o.yColumn = nums[1]?.name || nums[0]?.name; }
    if ((w.type === 'kpi' || w.type === 'gauge') && !o.measure && num) o.measure = num;
  }

  function addWidget(type, index) {
    if (!state.report) return DS.ui.toast('Bitte zuerst einen Report öffnen oder anlegen.', 'error');
    const w = DS.widgets.newWidget(type);
    if (T[type].needsSource) {
      const src = DS.data.sourceMeta(state.lastSource) ? state.lastSource : DS.data.sources[0]?.id;
      if (src) { w.source = src; autoConfigure(w); }
    }
    mutate(() => state.report.widgets.splice(index ?? state.report.widgets.length, 0, w));
    renderCanvas();
    select(w.id);
    $('grid').querySelector(`[data-id="${w.id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function duplicateWidget(id) {
    const i = state.report.widgets.findIndex((w) => w.id === id);
    const copy = { ...clone(state.report.widgets[i]), id: DS.util.uid('w') };
    copy.title = (copy.title || '') + ' (Kopie)';
    mutate(() => state.report.widgets.splice(i + 1, 0, copy));
    renderCanvas(); select(copy.id);
  }

  function deleteWidget(id) {
    mutate(() => (state.report.widgets = state.report.widgets.filter((w) => w.id !== id)));
    if (state.selected === id) closeProps();
    renderCanvas();
    DS.ui.toast('Widget gelöscht – Strg+Z macht es rückgängig.');
  }

  function select(id) {
    state.selected = id;
    document.querySelectorAll('#grid .widget').forEach((x) => x.classList.toggle('selected', x.dataset.id === id));
    $('props').classList.remove('closed');
    renderProps();
    updateStatus();
  }

  function closeProps() {
    state.selected = null;
    $('props').classList.add('closed');
    document.querySelectorAll('#grid .widget.selected').forEach((x) => x.classList.remove('selected'));
    updateStatus();
  }

  /* ====================== Eigenschaften-Panel ====================== */
  async function columnsFor(sourceId) {
    if (!sourceId) return [];
    if (state.columnsCache[sourceId]) return state.columnsCache[sourceId];
    const meta = DS.data.sourceMeta(sourceId);
    try {
      const d = await DS.data.load(sourceId);
      state.columnsCache[sourceId] = d.columns;
    } catch { state.columnsCache[sourceId] = meta?.columns || []; }
    return state.columnsCache[sourceId];
  }

  function fieldHtml(f, o, cols) {
    const v = o[f.key];
    const id = `f_${f.key}`;
    const filtered = f.colType ? cols.filter((c) => c.type === f.colType || (f.colType === 'date' && c.type === 'string')) : cols;
    switch (f.type) {
      case 'column':
        return `<label class="field"><span>${esc(f.label)}</span><select id="${id}" data-key="${f.key}">
          <option value="">${esc(f.empty || '– wählen –')}</option>
          ${filtered.map((c) => `<option value="${esc(c.name)}" ${v === c.name ? 'selected' : ''}>${esc(c.name)}  (${c.type})</option>`).join('')}</select></label>`;
      case 'columns': {
        const sel = Array.isArray(v) ? v : [];
        return `<div class="field" style="margin-bottom:9px"><span style="display:block;font-size:11px;color:var(--text-dim);margin-bottom:3px">${esc(f.label)}</span>
          <div class="col-list" data-key="${f.key}" data-multi>${filtered.map((c) => `<label class="check"><input type="checkbox" value="${esc(c.name)}" ${sel.includes(c.name) ? 'checked' : ''}>${esc(c.name)}<span class="col-type">${c.type}</span></label>`).join('') || '<span class="hint">Keine passenden Spalten</span>'}</div></div>`;
      }
      case 'select':
        return `<label class="field"><span>${esc(f.label)}</span><select data-key="${f.key}">${f.options.map(([val, lab]) => `<option value="${val}" ${String(v ?? f.options[0][0]) === val ? 'selected' : ''}>${esc(lab)}</option>`).join('')}</select></label>`;
      case 'number':
        return `<label class="field"><span>${esc(f.label)}</span><input type="number" data-key="${f.key}" value="${esc(v ?? '')}" ${f.min !== undefined ? `min="${f.min}"` : ''} ${f.max !== undefined ? `max="${f.max}"` : ''} placeholder="${esc(f.placeholder || '')}"></label>`;
      case 'textarea':
        return `<label class="field"><span>${esc(f.label)}</span><textarea data-key="${f.key}" rows="9">${esc(v ?? '')}</textarea></label>`;
      case 'checkbox':
        return `<label class="check"><input type="checkbox" data-key="${f.key}" ${v ? 'checked' : ''}>${esc(f.label)}</label>`;
      default:
        return `<label class="field"><span>${esc(f.label)}</span><input data-key="${f.key}" value="${esc(v ?? '')}"></label>`;
    }
  }

  const SIZES = [['S', 3, 2], ['M', 4, 3], ['L', 6, 4], ['Breit', 12, 4]];

  async function renderProps() {
    const w = findWidget(state.selected);
    if (!w) return closeProps();
    const def = T[w.type];
    const cols = await columnsFor(w.source);
    if (state.selected !== w.id) return;                       // inzwischen anderes Widget gewählt
    const o = { ...def.defaults, ...w.options };
    const st = w.style || (w.style = {});
    $('propsTitle').textContent = `Eigenschaften · ${def.label}`;
    const sources = DS.data.sources;
    const sec = (title, icon, body, collapsed) => `<div class="section ${collapsed ? 'collapsed' : ''}"><div class="section-head"><i class="codicon codicon-chevron-down chev"></i><i class="codicon codicon-${icon}" style="font-size:13px"></i>${title}</div><div class="section-body">${body}</div></div>`;

    $('propsBody').innerHTML =
      sec('Allgemein', 'settings', `
        <div class="type-switch">${Object.entries(T).map(([k, d]) => `<button class="btn ${k === w.type ? 'on' : ''}" data-type="${k}" title="${esc(d.label)}"><i class="codicon codicon-${d.icon}"></i></button>`).join('')}</div>
        <label class="field"><span>Titel</span><input data-w="title" value="${esc(w.title || '')}"></label>
        ${def.needsSource ? `<label class="field"><span>Datenquelle</span><select data-w="source">
          <option value="">– Datenquelle wählen –</option>
          ${sources.map((s) => `<option value="${esc(s.id)}" ${w.source === s.id ? 'selected' : ''}>${esc(s.name)} (${DS.sourcesUI.TYPE_LABEL[s.type]})</option>`).join('')}
          <option value="__new">＋ Neue Datenquelle…</option></select></label>` : ''}`) +
      sec('Größe & Position', 'screen-full', `
        <div class="size-grid">${SIZES.map(([lab, sw, sh]) => `<button class="btn ${w.w === sw && w.h === sh ? 'on' : ''}" data-size="${sw},${sh}">${lab}</button>`).join('')}</div>
        <div class="row">
          <label class="field"><span>Breite (1–12 Spalten)</span><input type="number" min="1" max="12" data-w="w" value="${esc(w.w)}"></label>
          <label class="field"><span>Höhe (Zeilen à 80px)</span><input type="number" min="1" max="12" data-w="h" value="${esc(w.h)}"></label>
        </div>
        <div class="row"><button class="btn outline" data-move="-1"><i class="codicon codicon-arrow-left"></i>Nach vorne</button><button class="btn outline" data-move="1">Nach hinten<i class="codicon codicon-arrow-right"></i></button></div>`) +
      (def.needsSource && !w.source ? sec('Daten', 'database', '<p class="hint">Bitte zuerst eine Datenquelle wählen.</p>') :
        sec(w.type === 'text' ? 'Inhalt' : 'Daten & Spalten', w.type === 'text' ? 'markdown' : 'database',
          def.fields.filter((f) => !f.showIf || f.showIf(o)).map((f) => fieldHtml(f, o, cols)).join(''))) +
      (def.needsSource ? sec('Widget-Filter', 'filter', `
        <label class="check"><input type="checkbox" data-key="ignorePeriod" ${o.ignorePeriod ? 'checked' : ''}>Zeitraum-Auswahl ignorieren</label>
        <p class="hint">Gelten nur für dieses Widget – zusätzlich zu den Report-Filtern.</p>
        <div id="ruleList">${(w.filters || []).map((r, i) => `
          <div class="filter-rule" data-i="${i}">
            <select data-r="column"><option value="">Spalte</option>${cols.map((c) => `<option ${r.column === c.name ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select>
            <select data-r="op">${Object.keys(DS.data.OPS).map((op) => `<option ${r.op === op ? 'selected' : ''}>${op}</option>`).join('')}</select>
            <input data-r="value" value="${esc(r.value ?? '')}" list="dl_${i}" placeholder="Wert"><datalist id="dl_${i}"></datalist>
            <button class="btn danger" data-r-del title="Entfernen"><i class="codicon codicon-close"></i></button>
          </div>`).join('')}</div>
        <button class="btn outline" id="addRule"><i class="codicon codicon-add"></i>Filterregel</button>`, !(w.filters || []).length && !o.ignorePeriod) : '') +
      sec('Design', 'symbol-color', `
        <label class="field"><span>Kachel-Stil</span><select data-s="variant">
          ${[['default', 'Standard'], ['accent', 'Akzent (rot)'], ['outline', 'Kontur'], ['flat', 'Transparent']].map(([v, l]) => `<option value="${v}" ${(st.variant || 'default') === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
        <label class="field"><span>Farbpalette</span><select data-s="palette">
          ${Object.keys(DS.theme.palettes).map((p) => `<option value="${p}" ${(st.palette || 'studio') === p ? 'selected' : ''}>${p[0].toUpperCase() + p.slice(1)}</option>`).join('')}</select></label>
        <div class="row" style="margin-bottom:9px">
          <label class="check" style="margin:0"><input type="checkbox" data-s="useColor" ${st.color ? 'checked' : ''}>Eigene Hauptfarbe</label>
          <input type="color" data-s="color" value="${DS.util.color(st.color) || '#4fc1ff'}" ${st.color ? '' : 'disabled'} style="flex:0 0 44px">
        </div>
        <label class="check"><input type="checkbox" data-s="accentBar" ${st.accentBar ? 'checked' : ''}>Farbiger Rand links</label>
        ${def.chart ? `<label class="check"><input type="checkbox" data-s="showLegend" ${st.showLegend !== false ? 'checked' : ''}>Legende anzeigen</label>
        <label class="check"><input type="checkbox" data-s="showGrid" ${st.showGrid !== false ? 'checked' : ''}>Gitterlinien</label>` : ''}`, true);

    DS.ui.section($('propsBody'));
    bindProps(w, cols);
  }

  function bindProps(w, cols) {
    const body = $('propsBody');
    const id = w.id;

    body.querySelectorAll('[data-type]').forEach((b) => (b.onclick = () => {
      if (b.dataset.type === w.type) return;
      mutate(() => {
        const old = w.type;
        w.type = b.dataset.type;
        w.options = { ...clone(T[w.type].defaults), ...w.options };
        if (w.title === T[old].label) w.title = T[w.type].label;
        if (['pie', 'doughnut', 'polar', 'kpi', 'gauge'].includes(w.type) && !w.options.measure && w.options.measures?.length) w.options.measure = w.options.measures[0];
        if (['bar', 'hbar', 'line', 'area', 'radar', 'table'].includes(w.type) && !w.options.measures?.length && w.options.measure) w.options.measures = [w.options.measure];
        autoConfigure(w);
      });
      refreshWidget(id); renderProps();
    }));

    body.querySelectorAll('[data-w]').forEach((inp) => {
      const key = inp.dataset.w;
      inp.addEventListener(inp.tagName === 'SELECT' ? 'change' : 'input', async () => {
        if (key === 'source' && inp.value === '__new') {
          inp.value = w.source || '';
          return DS.sourcesUI.openAdd({ onAdded: (src) => { renderSources(); mutate(() => { w.source = src.id; autoConfigure(w); }); state.lastSource = src.id; refreshWidget(id); renderProps(); } });
        }
        mutate(() => {
          if (key === 'w' || key === 'h') w[key] = Math.max(1, Math.min(12, Number(inp.value) || 1));
          else w[key] = inp.value;
          if (key === 'source') { state.lastSource = inp.value; localStorage.setItem('ds.lastSource', inp.value); w.filters = []; autoConfigure(w); }
        }, { coalesce: key === 'title' });
        if (key === 'source') { refreshWidget(id); renderProps(); } else refreshWidgetDebounced(id);
      });
    });

    body.querySelectorAll('[data-size]').forEach((b) => (b.onclick = () => {
      const [sw, sh] = b.dataset.size.split(',').map(Number);
      mutate(() => { w.w = sw; w.h = sh; });
      refreshWidget(id); renderProps();
    }));
    body.querySelectorAll('[data-move]').forEach((b) => (b.onclick = () => {
      const list = state.report.widgets;
      const i = list.findIndex((x) => x.id === id), j = i + Number(b.dataset.move);
      if (j < 0 || j >= list.length) return;
      mutate(() => ([list[i], list[j]] = [list[j], list[i]]));
      renderCanvas();
    }));

    // Optionen (Schema-Felder)
    body.querySelectorAll('[data-key]').forEach((inp) => {
      const key = inp.dataset.key;
      if (inp.hasAttribute('data-multi')) {
        inp.addEventListener('change', () => {
          mutate(() => (w.options[key] = [...inp.querySelectorAll('input:checked')].map((c) => c.value)));
          refreshWidgetDebounced(id);
        });
        return;
      }
      const evt = inp.tagName === 'SELECT' || inp.type === 'checkbox' ? 'change' : 'input';
      inp.addEventListener(evt, () => {
        mutate(() => {
          if (inp.type === 'checkbox') w.options[key] = inp.checked;
          else if (inp.type === 'number') w.options[key] = inp.value === '' ? '' : Number(inp.value);
          else w.options[key] = inp.value;
        }, { coalesce: evt === 'input' });
        if (key === 'mode') renderProps();
        refreshWidgetDebounced(id);
      });
    });

    // Widget-Filter
    const addRule = body.querySelector('#addRule');
    if (addRule) addRule.onclick = () => {
      mutate(() => (w.filters ||= []).push({ column: '', op: '=', value: '' }));
      renderProps();
    };
    body.querySelectorAll('.filter-rule').forEach((row) => {
      const i = Number(row.dataset.i);
      const fillDatalist = async () => {
        const col = w.filters[i]?.column;
        if (!col) return;
        try {
          const d = await DS.data.load(w.source);
          row.querySelector('datalist').innerHTML = DS.data.distinct(d.rows, col).slice(0, 200).map((v) => `<option value="${esc(v)}">`).join('');
        } catch { /* egal */ }
      };
      fillDatalist();
      row.querySelectorAll('[data-r]').forEach((inp) => inp.addEventListener(inp.tagName === 'SELECT' ? 'change' : 'input', () => {
        mutate(() => (w.filters[i][inp.dataset.r] = inp.value), { coalesce: inp.tagName !== 'SELECT' });
        if (inp.dataset.r === 'column') fillDatalist();
        refreshWidgetDebounced(id);
      }));
      row.querySelector('[data-r-del]').onclick = () => {
        mutate(() => w.filters.splice(i, 1));
        refreshWidget(id); renderProps();
      };
    });

    // Design
    body.querySelectorAll('[data-s]').forEach((inp) => {
      const key = inp.dataset.s;
      inp.addEventListener(inp.type === 'color' ? 'input' : 'change', () => {
        mutate(() => {
          if (key === 'useColor') { w.style.color = inp.checked ? body.querySelector('[data-s=color]').value : ''; body.querySelector('[data-s=color]').disabled = !inp.checked; }
          else if (inp.type === 'checkbox') w.style[key] = inp.checked;
          else w.style[key] = inp.value;
        }, { coalesce: inp.type === 'color' });
        refreshWidgetDebounced(id);
      });
    });
  }

  /* ====================== Report-Einstellungen ====================== */
  async function reportColumns() {
    const ids = [...new Set(state.report.widgets.map((w) => w.source).filter(Boolean))];
    const all = new Map();
    for (const id of ids) (await columnsFor(id)).forEach((c) => { if (!all.has(c.name)) all.set(c.name, c); });
    return [...all.values()];
  }

  async function renderSettings() {
    const r = state.report;
    if (!r) return;
    const s = r.settings;
    const cols = await reportColumns();
    $('reportSettings').innerHTML = `
      <label class="field"><span>Name</span><input data-rs="name" value="${esc(r.name)}"></label>
      <label class="field"><span>Beschreibung</span><input data-rs="description" value="${esc(r.description || '')}"></label>
      <label class="field"><span>Live-Aktualisierung</span><select data-rs="refreshSeconds">
        ${[[0, 'aus'], [15, 'alle 15 Sekunden'], [30, 'alle 30 Sekunden'], [60, 'jede Minute'], [300, 'alle 5 Minuten'], [900, 'alle 15 Minuten']]
          .map(([v, l]) => `<option value="${v}" ${Number(s.refreshSeconds || 0) === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
      <label class="check"><input type="checkbox" data-rs="showPeriod" ${s.showPeriod !== false ? 'checked' : ''}>Zeitraum-Auswahl anzeigen</label>
      <label class="field"><span>Datumsspalte für Zeitraum</span><select data-rs="dateColumn">
        <option value="">automatisch (erste Datumsspalte)</option>
        ${cols.filter((c) => c.type === 'date').map((c) => `<option ${s.dateColumn === c.name ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>
      <div class="field"><span style="display:block;font-size:12px;color:var(--text-dim);margin-bottom:5px">Report-Filter (gelten für alle Widgets)</span>
        ${(r.filters || []).map((f, i) => `
          <div class="row" style="margin-bottom:4px" data-fi="${i}">
            <input data-fl="label" value="${esc(f.label || '')}" placeholder="Bezeichnung" title="Bezeichnung">
            <select data-fl="column" title="Spalte">${cols.map((c) => `<option ${c.name === f.column ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}${cols.some((c) => c.name === f.column) ? '' : `<option selected>${esc(f.column)}</option>`}</select>
            <button class="btn icon danger" data-fl-del title="Entfernen" style="flex:none"><i class="codicon codicon-close"></i></button>
          </div>`).join('') || '<p class="hint" style="margin-top:0">Noch keine – z. B. nach Produkt oder Region filtern.</p>'}
        <button class="btn outline" id="addReportFilter" ${cols.length ? '' : 'disabled title="Erst Widgets mit Datenquelle anlegen"'}><i class="codicon codicon-filter"></i>Report-Filter hinzufügen</button>
      </div>`;
    const box = $('reportSettings');
    box.querySelectorAll('[data-rs]').forEach((inp) => inp.addEventListener(inp.tagName === 'SELECT' || inp.type === 'checkbox' ? 'change' : 'input', () => {
      mutate(() => {
        if (inp.dataset.rs === 'refreshSeconds') r.settings.refreshSeconds = Number(inp.value);
        else if (inp.dataset.rs === 'showPeriod') r.settings.showPeriod = inp.checked;
        else if (inp.dataset.rs === 'dateColumn') r.settings.dateColumn = inp.value;
        else r[inp.dataset.rs] = inp.value;
      }, { coalesce: inp.tagName !== 'SELECT' });
      $('reportTitle').textContent = r.name; $('reportDesc').textContent = r.description || '';
      updateStatus();
    }));
    box.querySelectorAll('[data-fi]').forEach((row) => {
      const i = Number(row.dataset.fi);
      row.querySelectorAll('[data-fl]').forEach((inp) => inp.addEventListener(inp.tagName === 'SELECT' ? 'change' : 'input', () => {
        mutate(() => (r.filters[i][inp.dataset.fl] = inp.value), { coalesce: true });
      }));
      row.querySelector('[data-fl-del]').onclick = () => { mutate(() => r.filters.splice(i, 1)); renderSettings(); };
    });
    box.querySelector('#addReportFilter').onclick = () => {
      const used = new Set(r.filters.map((f) => f.column));
      const col = cols.find((c) => c.type === 'string' && !used.has(c.name)) || cols[0];
      mutate(() => r.filters.push({ id: DS.util.uid('f'), column: col.name, label: col.name }));
      renderSettings();
    };
  }

  /* ====================== Explorer: Palette & Quellen ====================== */
  function renderPalette() {
    $('palette').innerHTML = Object.entries(T).map(([k, d]) => `<div class="palette-item" draggable="true" data-type="${k}" title="${esc(d.label)} hinzufügen"><i class="codicon codicon-${d.icon}"></i>${esc(d.label)}</div>`).join('');
    $('palette').querySelectorAll('.palette-item').forEach((p) => {
      p.addEventListener('dragstart', (e) => { e.dataTransfer.setData('text/ds-new', p.dataset.type); e.dataTransfer.effectAllowed = 'copy'; $('grid').classList.add('drop-target'); });
      p.addEventListener('dragend', () => { $('grid').classList.remove('drop-target'); clearDropMarks(); });
      p.addEventListener('click', () => addWidget(p.dataset.type));
    });
  }

  function renderSources() {
    const list = DS.data.sources;
    $('sourceList').innerHTML = list.length ? list.map((s) => `
      <div class="list-item" title="${esc(s.url || s.originalName || '')}"><i class="codicon codicon-${DS.sourcesUI.ICON[s.type]}" style="color:var(--blue)"></i>
        <span class="name">${esc(s.name)}</span><span class="meta">${s.rowCount ?? ''}</span></div>`).join('')
      : '<p class="hint" style="padding:0 22px">Noch keine Datenquellen.</p>';
    $('sourceList').querySelectorAll('.list-item').forEach((it) => (it.onclick = () => DS.sourcesUI.openManager({ onChange: onSourcesChanged })));
  }

  function onSourcesChanged() {
    state.columnsCache = {};
    renderSources();
    if (state.report) { renderCanvas(); renderSettings(); if (state.selected) renderProps(); }
  }

  /* ====================== Events ====================== */
  $('btnNew').onclick = newReport;
  $('btnImport').onclick = importReport;
  $('btnExport').onclick = () => state.report && exportReport(state.report.id);
  $('btnSave').onclick = save;
  $('btnUndo').onclick = undo;
  $('btnAddData').onclick = () => DS.sourcesUI.openAdd({ onAdded: onSourcesChanged });
  $('navSources').onclick = () => DS.sourcesUI.openManager({ onChange: onSourcesChanged });
  $('propsClose').onclick = closeProps;
  $('propsDel').onclick = () => state.selected && deleteWidget(state.selected);
  $('propsDup').onclick = () => state.selected && duplicateWidget(state.selected);
  document.querySelector('#secReports [data-act=new]').onclick = (e) => { e.stopPropagation(); newReport(); };
  document.querySelector('#secReports [data-act=import]').onclick = (e) => { e.stopPropagation(); importReport(); };
  document.querySelector('[data-act=add-source]').onclick = (e) => { e.stopPropagation(); DS.sourcesUI.openAdd({ onAdded: onSourcesChanged }); };
  $('btnView').addEventListener('click', async (e) => {
    if (state.dirty) { e.preventDefault(); if (await DS.ui.confirm('Vor dem Ansehen speichern?', { ok: 'Speichern & ansehen' })) { await save(); location.href = $('btnView').href; } }
  });

  $('canvasWrap').addEventListener('click', (e) => { if (!e.target.closest('.widget')) closeProps(); });

  document.addEventListener('keydown', (e) => {
    const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !typing) { e.preventDefault(); undo(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'd' && state.selected && !typing) { e.preventDefault(); duplicateWidget(state.selected); }
    else if (e.key === 'Delete' && state.selected && !typing) deleteWidget(state.selected);
    else if (e.key === 'Escape' && state.selected && !document.querySelector('.modal-backdrop')) closeProps();
  });
  window.addEventListener('beforeunload', (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ''; } });

  /* ====================== Schnittstelle für die KI-Agenten (ai.js) ====================== */
  DS.host = {
    page: 'editor',
    context: () => ({ reportId: state.report?.id || '', reportName: state.report?.name || '', rules: [], filterText: '' }),
    async addWidgets(widgets) {
      if (!state.report) throw new Error('Bitte zuerst einen Report öffnen.');
      mutate(() => state.report.widgets.push(...widgets));
      renderCanvas();
      DS.ui.toast(`${widgets.length} Widget(s) eingefügt – mit Strg+S speichern, Strg+Z macht es rückgängig.`, 'success', 5000);
    },
    async openReport(id) { await loadReportList(); await openReport(id); },
  };

  document.addEventListener('ds:theme', () => { if (state.report) renderCanvas(); });

  /* ====================== Start ====================== */
  (async () => {
    DS.ui.section($('explorer'));
    renderPalette();
    setDirty(false);
    try {
      await DS.data.loadSources();
      renderSources();
      await loadReportList();
      const wanted = new URLSearchParams(location.search).get('report') || localStorage.getItem('ds.lastReport');
      const id = state.reports.some((r) => r.id === wanted) ? wanted : state.reports[0]?.id;
      if (id) await openReport(id, { force: true }); else showEmpty(true);
    } catch (e) {
      showEmpty(true);
      DS.ui.toast(e.message, 'error', 10000);
    }
  })();
})();

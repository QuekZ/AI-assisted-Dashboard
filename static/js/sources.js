/* ==========================================================================
   sources.js – Dialoge: Datenquelle hinzufügen (Google Sheets / CSV / Excel / SQLite / API)
                und Datenquellen verwalten
   ========================================================================== */
(() => {
  const { esc, h } = DS.util;
  const ICON = { upload: 'file', csv_url: 'link', gsheet: 'table', api: 'globe', xlsx: 'file', sqlite: 'database' };
  const TYPE_LABEL = { upload: 'CSV-Datei', csv_url: 'CSV-Link', gsheet: 'Google Sheets', api: 'JSON-API', xlsx: 'Excel', sqlite: 'SQLite' };

  function previewTable(p) {
    const cols = p.columns || [];
    return `<div class="preview"><table class="data"><thead><tr>${cols.map((c) => `<th>${esc(c.name)} <span class="col-type">${c.type}</span></th>`).join('')}</tr></thead>
      <tbody>${(p.rows || []).map((r) => `<tr>${cols.map((c) => `<td class="${c.type === 'number' ? 'num' : ''}">${esc(typeof r[c.name] === 'number' ? DS.fmt.number(r[c.name], { decimals: Number.isInteger(r[c.name]) ? 0 : 2 }) : r[c.name] ?? '')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      <div class="preview-meta"><i class="codicon codicon-pass" style="color:var(--green);font-size:13px"></i> ${p.rowCount} Zeilen · ${cols.length} Spalten erkannt</div>`;
  }

  function openAdd({ onAdded, initial = 'gsheet' } = {}) {
    const form = h(`<div>
      <div class="modal-tabs">
        <button data-tab="gsheet"><i class="codicon codicon-table"></i>Google Sheets</button>
        <button data-tab="csv_url"><i class="codicon codicon-link"></i>CSV-Link</button>
        <button data-tab="upload"><i class="codicon codicon-cloud-upload"></i>CSV-Datei</button>
        <button data-tab="xlsx"><i class="codicon codicon-file"></i>Excel</button>
        <button data-tab="sqlite"><i class="codicon codicon-database"></i>Datenbank</button>
        <button data-tab="api"><i class="codicon codicon-globe"></i>API (JSON)</button>
      </div>
      <label class="field"><span>Name der Datenquelle</span><input data-f="name" placeholder="z. B. Umsätze 2026"></label>
      <div data-pane="gsheet">
        <label class="field"><span>Google-Sheets-Link</span><input data-f="url-gsheet" placeholder="https://docs.google.com/spreadsheets/d/…/edit#gid=0"></label>
        <p class="hint"><i class="codicon codicon-info" style="font-size:12px"></i> Das Sheet muss für „Jeder mit dem Link“ lesbar oder „Im Web veröffentlicht“ sein. Das Tabellenblatt wird über <code>gid</code> im Link gewählt.</p>
      </div>
      <div data-pane="csv_url">
        <label class="field"><span>Link zur CSV-Datei</span><input data-f="url-csv" placeholder="https://example.com/daten.csv"></label>
        <p class="hint">Trennzeichen (; , Tab) und deutsches Zahlenformat werden automatisch erkannt.</p>
      </div>
      <div data-pane="upload">
        <div class="dropzone" data-drop="upload" tabindex="0"><i class="codicon codicon-cloud-upload"></i>CSV-Datei hierher ziehen oder <a href="#">auswählen</a><div class="hint" data-file></div></div>
      </div>
      <div data-pane="xlsx">
        <div class="dropzone" data-drop="xlsx" tabindex="0"><i class="codicon codicon-cloud-upload"></i>Excel-Datei (.xlsx) hierher ziehen oder <a href="#">auswählen</a><div class="hint" data-file></div></div>
        <label class="field hidden" data-sheet-field><span>Tabellenblatt</span><select data-f="sheet"></select></label>
        <p class="hint">Die erste Zeile des Blatts enthält die Spaltennamen. Datumszellen werden automatisch erkannt. Ältere <code>.xls</code>-Dateien bitte in Excel als <code>.xlsx</code> speichern.</p>
      </div>
      <div data-pane="sqlite">
        <div class="seg" data-dbmode>
          <button data-mode="path" class="on">Datei auf diesem Rechner (live)</button>
          <button data-mode="upload">Kopie hochladen</button>
        </div>
        <label class="field" data-db="path"><span>Pfad zur SQLite-Datei</span><input data-f="path" placeholder="/home/name/daten/shop.sqlite"></label>
        <div class="dropzone hidden" data-drop="sqlite" data-db="upload" tabindex="0"><i class="codicon codicon-cloud-upload"></i>Datenbankdatei (.sqlite, .db) hierher ziehen oder <a href="#">auswählen</a><div class="hint" data-file></div></div>
        <div class="row">
          <label class="field"><span>Tabelle / View</span><select data-f="table"><option value="">– erst Vorschau laden –</option></select></label>
        </div>
        <label class="field"><span>Oder eigene SQL-Abfrage (optional, nur SELECT)</span>
          <textarea data-f="query" rows="3" placeholder="SELECT datum, produkt, SUM(betrag) AS umsatz FROM bestellungen GROUP BY 1, 2"></textarea></label>
        <p class="hint"><i class="codicon codicon-info" style="font-size:12px"></i> Die Datenbank wird nur lesend geöffnet. Mit einem Pfad sieht das Dashboard immer den aktuellen Stand der Datei, eine hochgeladene Kopie bleibt unverändert.</p>
      </div>
      <div data-pane="api">
        <label class="field"><span>API-Endpunkt (liefert JSON)</span><input data-f="url-api" placeholder="https://api.example.com/v1/orders"></label>
        <div class="row">
          <label class="field"><span>Pfad zur Liste (optional)</span><input data-f="recordsPath" placeholder="data.items"></label>
          <label class="field"><span>Authorization-Header (optional)</span><input data-f="authHeader" placeholder="Bearer …" type="password"></label>
        </div>
      </div>
      <div data-preview></div>
    </div>`);

    const m = DS.ui.modal({
      title: 'Datenquelle hinzufügen', icon: 'database', content: form, width: '760px',
      footer: `<button class="btn outline" data-preview-btn><i class="codicon codicon-eye"></i>Vorschau</button>
               <span style="flex:1"></span>
               <button class="btn outline" data-close>Abbrechen</button>
               <button class="btn primary" data-save><i class="codicon codicon-add"></i>Hinzufügen</button>`,
    });
    const $ = (s) => form.querySelector(s);
    let tab = initial, dbMode = 'path';
    const files = {};   // tab -> { file, text | base64 }

    const setTab = (t) => {
      tab = t;
      form.querySelectorAll('[data-tab]').forEach((b) => b.classList.toggle('on', b.dataset.tab === t));
      form.querySelectorAll('[data-pane]').forEach((p) => p.classList.toggle('hidden', p.dataset.pane !== t));
      $('[data-preview]').innerHTML = '';
    };
    form.querySelectorAll('[data-tab]').forEach((b) => (b.onclick = () => setTab(b.dataset.tab)));
    setTab(tab);

    form.querySelectorAll('[data-dbmode] button').forEach((b) => (b.onclick = () => {
      dbMode = b.dataset.mode;
      form.querySelectorAll('[data-dbmode] button').forEach((x) => x.classList.toggle('on', x === b));
      form.querySelectorAll('[data-db]').forEach((el) => el.classList.toggle('hidden', el.dataset.db !== dbMode));
      $('[data-preview]').innerHTML = '';
    }));

    const ACCEPT = { upload: '.csv,.txt,text/csv', xlsx: '.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', sqlite: '.sqlite,.sqlite3,.db,.db3' };
    form.querySelectorAll('[data-drop]').forEach((dz) => {
      const kind = dz.dataset.drop;
      const take = async (f) => {
        if (!f) return;
        files[kind] = kind === 'upload' ? { file: f, text: await DS.util.readText(f) } : { file: f, base64: await DS.util.readBase64(f) };
        dz.querySelector('[data-file]').textContent = `${f.name} · ${(f.size / 1024).toFixed(1)} KB`;
        if (!$('[data-f=name]').value) $('[data-f=name]').value = f.name.replace(/\.(csv|txt|xlsx|sqlite3?|db3?)$/i, '');
        if (kind === 'xlsx') $('[data-f=sheet]').innerHTML = '';
        if (kind === 'sqlite') $('[data-f=table]').innerHTML = '';
        doPreview();
      };
      dz.onclick = async (e) => { e.preventDefault(); take(await DS.util.pickFile(ACCEPT[kind])); };
      dz.ondragover = (e) => { e.preventDefault(); dz.classList.add('over'); };
      dz.ondragleave = () => dz.classList.remove('over');
      dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove('over'); take(e.dataTransfer.files[0]); };
    });
    $('[data-f=sheet]').onchange = () => doPreview();
    $('[data-f=table]').onchange = () => { $('[data-f=query]').value = ''; doPreview(); };
    let lastPath = '';
    $('[data-f=path]').onchange = () => {
      const p = $('[data-f=path]').value.trim();
      if (p === lastPath) return;          // nur bei wirklich geändertem Pfad neu laden
      lastPath = p; $('[data-f=table]').innerHTML = ''; doPreview();
    };

    const payload = () => {
      const p = { type: tab, name: $('[data-f=name]').value.trim() };
      if (tab === 'gsheet') p.url = $('[data-f=url-gsheet]').value.trim();
      if (tab === 'csv_url') p.url = $('[data-f=url-csv]').value.trim();
      if (tab === 'api') { p.url = $('[data-f=url-api]').value.trim(); p.recordsPath = $('[data-f=recordsPath]').value.trim(); p.authHeader = $('[data-f=authHeader]').value.trim(); }
      if (tab === 'upload') { p.content = files.upload?.text || ''; p.filename = files.upload?.file.name; }
      if (tab === 'xlsx') { p.contentBase64 = files.xlsx?.base64 || ''; p.filename = files.xlsx?.file.name; p.sheet = $('[data-f=sheet]').value; }
      if (tab === 'sqlite') {
        if (dbMode === 'upload') { p.contentBase64 = files.sqlite?.base64 || ''; p.filename = files.sqlite?.file.name; }
        else p.path = $('[data-f=path]').value.trim();
        p.table = $('[data-f=table]').value; p.query = $('[data-f=query]').value.trim();
      }
      return p;
    };
    const validate = (p) => {
      if (tab === 'upload' && !p.content) throw new Error('Bitte zuerst eine CSV-Datei auswählen.');
      if (tab === 'xlsx' && !p.contentBase64) throw new Error('Bitte zuerst eine Excel-Datei auswählen.');
      if (tab === 'sqlite' && dbMode === 'upload' && !p.contentBase64) throw new Error('Bitte zuerst eine Datenbankdatei auswählen.');
      if (tab === 'sqlite' && dbMode === 'path' && !p.path) throw new Error('Bitte den Pfad zur Datenbankdatei angeben.');
      if (['gsheet', 'csv_url', 'api'].includes(tab) && !p.url) throw new Error('Bitte einen Link eingeben.');
    };
    const fillSelect = (sel, items, current) => {
      sel.innerHTML = items.map((x) => `<option value="${esc(x)}" ${x === current ? 'selected' : ''}>${esc(x)}</option>`).join('');
    };

    let previewSeq = 0;
    async function doPreview() {
      const p = payload();
      const seq = ++previewSeq;
      try {
        validate(p);
        $('[data-preview]').innerHTML = '<p class="hint"><i class="codicon codicon-loading codicon-modifier-spin"></i> Lade Vorschau…</p>';
        const res = await DS.api.previewSource(p);
        if (seq !== previewSeq) return;     // veraltete Antwort (inzwischen neue Auswahl) verwerfen
        if (res.sheets) {
          fillSelect($('[data-f=sheet]'), res.sheets, res.sheet);
          $('[data-sheet-field]').classList.toggle('hidden', res.sheets.length < 2);
        }
        if (res.tables) fillSelect($('[data-f=table]'), res.tables, res.table || p.table);
        $('[data-preview]').innerHTML = previewTable(res);
      } catch (e) {
        if (seq !== previewSeq) return;
        $('[data-preview]').innerHTML = `<p class="hint" style="color:var(--red-3)"><i class="codicon codicon-error" style="font-size:13px"></i> ${esc(e.message)}</p>`;
      }
    }
    m.el.querySelector('[data-preview-btn]').onclick = doPreview;
    m.el.querySelector('[data-save]').onclick = async (ev) => {
      const btn = ev.currentTarget;
      const p = payload();
      try {
        validate(p);
        if (!p.name) p.name = TYPE_LABEL[tab] + ' ' + new Date().toLocaleDateString('de-DE');
        btn.disabled = true;
        const src = await DS.api.createSource(p);
        await DS.data.loadSources();
        DS.ui.toast(`Datenquelle „${src.name}“ hinzugefügt (${src.rowCount} Zeilen).`, 'success');
        m.close();
        onAdded && onAdded(src);
      } catch (e) {
        DS.ui.toast(e.message, 'error');
      } finally { btn.disabled = false; }
    };
  }

  async function openManager({ onChange } = {}) {
    const box = h('<div></div>');
    const m = DS.ui.modal({
      title: 'Datenquellen', icon: 'database', content: box, width: '640px',
      footer: `<button class="btn outline" data-close>Schließen</button><button class="btn primary" data-add><i class="codicon codicon-add"></i>Neue Datenquelle</button>`,
    });
    const draw = async () => {
      const list = await DS.data.loadSources();
      box.innerHTML = list.length ? list.map((s) => `
        <div class="source-row">
          <i class="codicon codicon-${ICON[s.type] || 'database'}"></i>
          <div class="name">${esc(s.name)}<small>${TYPE_LABEL[s.type]} · ${s.rowCount ?? '?'} Zeilen · ${(s.columns || []).length} Spalten${s.url ? ' · ' + esc(s.url) : ''}${s.sheet ? ' · Blatt ' + esc(s.sheet) : ''}${s.query ? ' · SQL-Abfrage' : s.table ? ' · Tabelle ' + esc(s.table) : ''}${s.path ? ' · ' + esc(s.path) : ''}</small></div>
          <button class="btn icon" data-view="${esc(s.id)}" title="Vorschau"><i class="codicon codicon-eye"></i></button>
          <button class="btn icon danger" data-del="${esc(s.id)}" title="Löschen"><i class="codicon codicon-trash"></i></button>
        </div>
        <div data-pv="${esc(s.id)}"></div>`).join('')
        : '<div class="empty-state" style="padding:30px"><i class="codicon codicon-database"></i>Noch keine Datenquellen.</div>';
      box.querySelectorAll('[data-del]').forEach((b) => (b.onclick = async () => {
        const s = list.find((x) => x.id === b.dataset.del);
        if (!(await DS.ui.confirm(`Datenquelle „${s.name}“ löschen? Widgets, die sie verwenden, zeigen danach keine Daten mehr.`, { danger: true, ok: 'Löschen' }))) return;
        try { await DS.api.deleteSource(s.id); DS.data.invalidate(); DS.ui.toast('Datenquelle gelöscht.', 'success'); draw(); onChange && onChange(); }
        catch (e) { DS.ui.toast(e.message, 'error'); }
      }));
      box.querySelectorAll('[data-view]').forEach((b) => (b.onclick = async () => {
        const pv = box.querySelector(`[data-pv="${b.dataset.view}"]`);
        if (pv.innerHTML) { pv.innerHTML = ''; return; }
        try {
          const d = await DS.data.load(b.dataset.view, true);
          pv.innerHTML = previewTable({ columns: d.columns, rows: d.rows.slice(0, 8), rowCount: d.rows.length });
        } catch (e) { pv.innerHTML = `<p class="hint" style="color:var(--red-3)">${esc(e.message)}</p>`; }
      }));
    };
    m.el.querySelector('[data-add]').onclick = () => openAdd({ onAdded: () => { draw(); onChange && onChange(); } });
    draw();
  }

  DS.sourcesUI = { openAdd, openManager, ICON, TYPE_LABEL };
})();

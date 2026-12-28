/* ==========================================================================
   ai.js – KI-Panel: drei lokale Agenten (E-Commerce, UX, Report-Builder),
           Gedächtnis der Analyse-Agenten und „KI fragen“ pro Widget.
           Spricht /api/ai/* an und zeigt die gestreamten Agenten-Schritte live.
           Seitenspezifisches kommt über DS.host (viewer.js bzw. admin.js).
   ========================================================================== */
(() => {
  const { esc } = DS.util;
  const host = () => DS.host || { page: 'viewer', context: () => ({ reportId: '', rules: [], filterText: '' }) };

  const state = {
    status: null,
    agent: localStorage.getItem('ds.ai.agent') || 'ecommerce',
    open: false,
    runs: {},          // agentId -> { controller, answer, final, report, ... }
    widgetChats: {},   // widgetId -> [{ q, a }] (Verlauf der Widget-Fragen, solange die Seite offen ist)
  };
  const useMemory = (id) => localStorage.getItem(`ds.ai.mem.${id}`) !== '0';

  const AGENT_FALLBACK = [
    { id: 'ecommerce', name: 'E-Commerce-Analyse', icon: 'graph', description: '', suggestions: [] },
    { id: 'ux', name: 'UX-Analyse', icon: 'person', description: '', suggestions: [] },
    { id: 'builder', name: 'Report-Builder', icon: 'wand', description: '', suggestions: [] },
  ];
  const agents = () => state.status?.agents || AGENT_FALLBACK;
  const agentDef = (id) => agents().find((a) => a.id === id) || AGENT_FALLBACK[0];

  /* ---------------- Panel ---------------- */
  const panel = DS.util.h(`
    <aside class="ai-panel closed" id="aiPanel" aria-label="KI-Agenten">
      <div class="sidebar-title">
        <span class="ai-title"><i class="codicon codicon-hubot"></i>KI-Agenten</span>
        <span class="ai-head-tools">
          <button class="ai-model" id="aiModel" title="Modell & Verbindung (Einstellungen)"><span class="dot"></span><span class="name">…</span></button>
          <button class="btn icon" id="aiSettings" title="KI-Einstellungen"><i class="codicon codicon-settings-gear"></i></button>
          <button class="btn icon" id="aiClose" title="Schließen (Strg+I)"><i class="codicon codicon-close"></i></button>
        </span>
      </div>
      <div class="ai-tabs" id="aiTabs"></div>
      <div class="ai-scroll" id="aiScroll"></div>
    </aside>`);
  document.querySelector('.workbench').appendChild(panel);
  const $ = (sel, root = panel) => root.querySelector(sel);

  function toggle(open = !state.open) {
    state.open = open;
    panel.classList.toggle('closed', !open);
    document.getElementById('navAI')?.classList.toggle('active', open);
    localStorage.setItem('ds.ai.open', open ? '1' : '0');
    if (open) contextChanged();
    // Diagramme an die neue Breite anpassen
    setTimeout(() => window.dispatchEvent(new Event('resize')), 220);
  }

  /* ---------------- Status / Einstellungen ---------------- */
  async function loadStatus() {
    try {
      state.status = await DS.api.get('/api/ai/status');
    } catch (e) {
      state.status = { ok: false, error: e.message, models: [], settings: {}, agents: AGENT_FALLBACK };
    }
    renderModelBadge();
    renderTabs();
    renderBodies();
    Object.keys(state.status.memory || {}).forEach(renderMemInfo);
  }

  function renderModelBadge() {
    const st = state.status;
    const badge = $('#aiModel');
    badge.classList.toggle('ok', !!st?.ok);
    badge.classList.toggle('err', !st?.ok);
    $('.name', badge).textContent = st?.ok ? (st.settings.model || 'kein Modell') : 'Ollama offline';
    badge.title = st?.ok ? `Lokales Modell: ${st.settings.model} · ${st.settings.url}` : (st?.error || 'Keine Verbindung');
  }

  function openSettings() {
    const st = state.status || { models: [], settings: {} };
    const s = st.settings || {};
    const local = st.models.filter((m) => !m.remote && !m.embedding);
    const group = (label, list) => list.length ? `<optgroup label="${esc(label)}">${list.map((m) =>
      `<option value="${esc(m.name)}" ${m.name === s.model ? 'selected' : ''}>${esc(m.name)}${m.size ? ' · ' + esc(m.size) : ''}</option>`).join('')}</optgroup>` : '';
    const m = DS.ui.modal({
      title: 'KI-Einstellungen', icon: 'settings-gear', width: '540px',
      content: `
        <div class="ai-conn ${st.ok ? 'ok' : 'err'}"><i class="codicon codicon-${st.ok ? 'pass' : 'error'}"></i>
          ${st.ok ? `Verbunden mit Ollama · ${local.length} lokale Modelle` : esc(st.error || 'Keine Verbindung zu Ollama')}</div>
        <label class="field"><span>Ollama-Adresse</span><input data-k="url" value="${esc(s.url || 'http://127.0.0.1:11434')}"></label>
        <label class="field"><span>Modell</span><select data-k="model">
          ${group('Mit Tool-Unterstützung (empfohlen für Agenten)', local.filter((x) => x.tools))}
          ${group('Ohne Tools (nur Briefing, kein eigenes Abfragen)', local.filter((x) => !x.tools))}
          ${group('Cloud – Daten verlassen den Rechner', st.models.filter((x) => x.remote))}
          ${!st.models.length ? `<option value="${esc(s.model || '')}">${esc(s.model || '– keine Modelle gefunden –')}</option>` : ''}
        </select></label>
        <p class="hint">Empfohlen: <b>qwen3:8b</b> – zuverlässige Tool-Aufrufe und gutes Deutsch. Neue Modelle: <code>ollama pull qwen3:8b</code></p>
        <label class="field"><span>Kreativität (Temperatur): <b data-tv>${s.temperature ?? 0.2}</b></span>
          <input type="range" data-k="temperature" min="0" max="1" step="0.05" value="${s.temperature ?? 0.2}"></label>
        <label class="check"><input type="checkbox" data-k="think" ${s.think ? 'checked' : ''}>
          Denkmodus (gründlicher, aber deutlich langsamer – nur Modelle mit „Thinking“, z. B. qwen3)</label>`,
      footer: `<button class="btn outline" data-test><i class="codicon codicon-refresh"></i>Verbindung prüfen</button><span style="flex:1"></span>
        <button class="btn outline" data-close>Abbrechen</button><button class="btn blue" data-ok>Speichern</button>`,
    });
    const val = (k) => m.el.querySelector(`[data-k="${k}"]`);
    val('temperature').oninput = () => (m.el.querySelector('[data-tv]').textContent = val('temperature').value);
    const save = async () => {
      await DS.api.put('/api/ai/settings', { url: val('url').value, model: val('model').value,
        temperature: Number(val('temperature').value), think: val('think').checked });
      await loadStatus();
    };
    m.el.querySelector('[data-ok]').onclick = async () => {
      try { await save(); m.close(); DS.ui.toast('KI-Einstellungen gespeichert.', 'success'); }
      catch (e) { DS.ui.toast(e.message, 'error'); }
    };
    m.el.querySelector('[data-test]').onclick = async () => {
      try { await save(); m.close(); openSettings(); } catch (e) { DS.ui.toast(e.message, 'error'); }
    };
  }

  /* ---------------- Tabs & Inhalte ---------------- */
  function renderTabs() {
    $('#aiTabs').innerHTML = agents().map((a) => `<button data-agent="${a.id}" class="${a.id === state.agent ? 'on' : ''}" title="${esc(a.description)}">
      <i class="codicon codicon-${a.icon}"></i>${esc(a.name.replace('-Analyse', ''))}</button>`).join('');
    panel.querySelectorAll('#aiTabs button').forEach((b) => (b.onclick = () => {
      state.agent = b.dataset.agent;
      localStorage.setItem('ds.ai.agent', state.agent);
      renderTabs();
      panel.querySelectorAll('.ai-agent').forEach((el) => el.classList.toggle('hidden', el.dataset.agent !== state.agent));
      contextChanged();
    }));
  }

  function renderBodies() {
    const scroll = $('#aiScroll');
    agents().forEach((a) => {
      if (scroll.querySelector(`.ai-agent[data-agent="${a.id}"]`)) return;   // Inhalte (und laufende Ergebnisse) behalten
      const el = DS.util.h(`<section class="ai-agent ${a.id === state.agent ? '' : 'hidden'}" data-agent="${a.id}"></section>`);
      el.innerHTML = a.id === 'builder' ? builderHtml(a) : analysisHtml(a);
      scroll.appendChild(el);
      bindAgent(el, a);
    });
    contextChanged();
  }

  const suggestHtml = (a) => `<div class="ai-suggest">${(a.suggestions || []).map((s) => `<button title="${esc(s)}">${esc(s)}</button>`).join('')}</div>`;

  function analysisHtml(a) {
    return `
      <p class="ai-desc">${esc(a.description)}</p>
      <div class="ai-context" data-ctx></div>
      ${suggestHtml(a)}
      <textarea data-prompt rows="3" placeholder="Frage stellen – oder leer lassen für eine Gesamtanalyse (Strg+Enter)"></textarea>
      <div class="ai-memory">
        <label class="check" title="Frühere Analysen und eigene Notizen mitgeben und das Ergebnis danach im Gedächtnis speichern">
          <input type="checkbox" data-usemem ${useMemory(a.id) ? 'checked' : ''}><i class="codicon codicon-history"></i>Gedächtnis <span class="hint" data-meminfo></span></label>
        <button class="btn link" data-memview title="Gedächtnis-Datei ansehen und eigene Notizen ergänzen">ansehen / bearbeiten</button>
      </div>
      <div class="ai-run-row">
        <button class="btn primary" data-run><i class="codicon codicon-sparkle"></i>Analysieren</button>
        <button class="btn outline hidden" data-stop><i class="codicon codicon-debug-stop"></i>Stopp</button>
        <span class="ai-timer" data-timer></span>
      </div>
      <div class="ai-output hidden" data-output>
        <div class="ai-steps" data-steps></div>
        <div class="ai-answer text-widget" data-answer></div>
        <div class="ai-factcheck hidden" data-factcheck></div>
        <div class="ai-actions hidden" data-actions>
          <button class="btn outline" data-copy><i class="codicon codicon-copy"></i>Kopieren</button>
          <button class="btn outline" data-md><i class="codicon codicon-markdown"></i>.md</button>
          <button class="btn outline" data-widget title="Analyse als Text-Widget in den geöffneten Report einfügen"><i class="codicon codicon-add"></i>Als Widget</button>
        </div>
      </div>`;
  }

  function builderHtml(a) {
    return `
      <p class="ai-desc">${esc(a.description)}</p>
      ${suggestHtml(a)}
      <textarea data-prompt rows="4" placeholder="Beschreibe den Report, z. B. „Vertriebs-Cockpit mit Umsatz-KPIs, Monatsverlauf und Top-Produkten“ (Strg+Enter)"></textarea>
      <label class="check ai-extend"><input type="checkbox" data-extend><span data-extend-label>Zum aktuellen Report hinzufügen</span></label>
      <div class="ai-run-row">
        <button class="btn primary" data-run><i class="codicon codicon-wand"></i>Report entwerfen</button>
        <button class="btn outline hidden" data-stop><i class="codicon codicon-debug-stop"></i>Stopp</button>
        <span class="ai-timer" data-timer></span>
      </div>
      <div class="ai-output hidden" data-output>
        <div class="ai-steps" data-steps></div>
        <div class="ai-report hidden" data-report></div>
      </div>`;
  }

  function bindAgent(el, a) {
    const prompt = el.querySelector('[data-prompt]');
    el.querySelectorAll('.ai-suggest button').forEach((b) => (b.onclick = () => { prompt.value = b.title; prompt.focus(); }));
    el.querySelector('[data-run]').onclick = () => run(a.id);
    el.querySelector('[data-stop]').onclick = () => state.runs[a.id]?.controller?.abort();
    prompt.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(a.id); } });
    if (a.id !== 'builder') {
      el.querySelector('[data-copy]').onclick = () => navigator.clipboard.writeText(state.runs[a.id]?.final || '').then(() => DS.ui.toast('Kopiert.', 'success', 1500));
      el.querySelector('[data-md]').onclick = () => DS.util.download(`${DS.util.fileSafe(a.name)}_${new Date().toISOString().slice(0, 10)}.md`, state.runs[a.id]?.final || '', 'text/markdown');
      el.querySelector('[data-widget]').onclick = () => insertAsWidget(a);
      el.querySelector('[data-usemem]').onchange = (e) => localStorage.setItem(`ds.ai.mem.${a.id}`, e.target.checked ? '1' : '0');
      el.querySelector('[data-memview]').onclick = () => openMemory(a);
    }
  }

  /* ---------------- Gedächtnis ---------------- */
  function renderMemInfo(agentId) {
    const box = panel.querySelector(`.ai-agent[data-agent="${agentId}"] [data-meminfo]`);
    const mi = state.status?.memory?.[agentId];
    if (!box || !mi) return;
    box.textContent = mi.entries ? `· ${mi.entries} frühere Analyse${mi.entries === 1 ? '' : 'n'}, zuletzt ${mi.last}${mi.hasNotes ? ' · mit Notizen' : ''}`
      : mi.hasNotes ? '· nur Notizen' : '· noch leer';
  }

  async function openMemory(a) {
    let info;
    try { info = await DS.api.get(`/api/ai/memory/${a.id}`); } catch (e) { return DS.ui.toast(e.message, 'error'); }
    const template = `# Gedächtnis: ${a.name}\n\n<!-- Eigene Notizen hier eintragen. Sie werden bei jeder Analyse mitgegeben. -->\n\n`;
    const m = DS.ui.modal({
      title: `Gedächtnis: ${a.name}`, icon: 'history', width: '760px',
      content: `<p class="hint">Nach jeder Analyse wird ein Eintrag mit Kurzfazit und Erkenntnissen angehängt. Der Agent bekommt bei der nächsten Analyse
          deine Notizen (oberhalb des ersten Eintrags) und die jüngsten Einträge und vergleicht damit. Du kannst Einträge löschen oder Hintergründe ergänzen,
          z. B. „Im März lief eine Rabattaktion im Webshop“.<br>Datei: <code>${esc(info.file)}</code></p>
        <textarea class="ai-memory-text" data-text spellcheck="false">${esc(info.markdown || template)}</textarea>`,
      footer: `<button class="btn outline danger" data-clear><i class="codicon codicon-trash"></i>Leeren</button><span style="flex:1"></span>
        <button class="btn outline" data-close>Abbrechen</button><button class="btn blue" data-ok>Speichern</button>`,
    });
    const done = (res) => { state.status.memory = { ...state.status.memory, [a.id]: res }; renderMemInfo(a.id); m.close(); };
    m.el.querySelector('[data-ok]').onclick = async () => {
      try { done(await DS.api.put(`/api/ai/memory/${a.id}`, { markdown: m.el.querySelector('[data-text]').value })); DS.ui.toast('Gedächtnis gespeichert.', 'success'); }
      catch (e) { DS.ui.toast(e.message, 'error'); }
    };
    m.el.querySelector('[data-clear]').onclick = async () => {
      if (!(await DS.ui.confirm(`Das gesamte Gedächtnis von „${a.name}“ inkl. Notizen löschen?`, { danger: true, ok: 'Leeren' }))) return;
      try { done(await DS.api.del(`/api/ai/memory/${a.id}`)); DS.ui.toast('Gedächtnis geleert.', 'success'); }
      catch (e) { DS.ui.toast(e.message, 'error'); }
    };
  }

  /** Kontextzeile (Report, Filter, Quellen) aktualisieren – wird von viewer/admin bei Änderungen aufgerufen. */
  function contextChanged() {
    if (!state.open) return;
    const ctx = host().context();
    panel.querySelectorAll('[data-ctx]').forEach((box) => {
      const id = box.closest('.ai-agent').dataset.agent;
      const prev = state.runs[id]?.opts || { useFilters: true, reportOnly: true };
      box.innerHTML = `
        ${ctx.reportId ? `<label class="check"><input type="checkbox" data-opt="reportOnly" ${prev.reportOnly ? 'checked' : ''}>
          Nur Datenquellen von <b>${esc(ctx.reportName)}</b></label>` : '<span class="hint">Kein Report geöffnet – alle Datenquellen werden genutzt.</span>'}
        ${ctx.filterText ? `<label class="check"><input type="checkbox" data-opt="useFilters" ${prev.useFilters ? 'checked' : ''}>
          Aktive Filter berücksichtigen: <span class="ai-filter">${esc(ctx.filterText)}</span></label>` : ''}`;
      box.querySelectorAll('[data-opt]').forEach((cb) => (cb.onchange = () => {
        state.runs[id] = state.runs[id] || {};
        state.runs[id].opts = { ...prev, ...state.runs[id].opts, [cb.dataset.opt]: cb.checked };
      }));
    });
    const ext = panel.querySelector('[data-extend]');
    if (ext) {
      ext.closest('label').classList.toggle('hidden', !ctx.reportId);
      if (!ctx.reportId) ext.checked = false;
      panel.querySelector('[data-extend-label]').innerHTML = `Zum aktuellen Report <b>${esc(ctx.reportName)}</b> hinzufügen`;
    }
  }

  /* ---------------- Ausführen & Streaming ---------------- */
  async function streamNdjson(url, body, onEvent, signal) {
    const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || `Fehler ${res.status}`);
    }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (line.trim()) onEvent(JSON.parse(line));
      }
    }
    if (buf.trim()) onEvent(JSON.parse(buf));
  }

  const TOOL_LABEL = {
    query_data: (a) => `Abfrage: ${(a.measures && a.measures.length ? [].concat(a.measures).join(', ') : 'Anzahl')}${a.dimension ? ' nach ' + a.dimension : ''}${a.agg && a.agg !== 'sum' ? ` (${a.agg})` : ''}`,
    compare_periods: (a) => `Periodenvergleich: ${a.measure || 'Anzahl'} je ${({ month: 'Monat', quarter: 'Quartal', year: 'Jahr' })[a.period] || 'Monat'}${a.breakdown ? ' nach ' + a.breakdown : ''}`,
    correlate: (a) => `Korrelation: ${a.x} ↔ ${a.y}${a.group_by ? ' (je ' + a.group_by + ')' : ''}`,
    describe_source: (a) => `Profil der Quelle ${a.source}`,
  };

  function resultHtml(r) {
    if (!r) return '';
    if (r.error) return `<div class="ai-tool-err">${esc(r.error)}</div>`;
    const rows = r.result || r.aufschluesselung;
    let html = '';
    if (Array.isArray(rows) && rows.length) {
      const cols = Object.keys(rows[0]);
      html += `<table class="md-table"><thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${
        rows.slice(0, 12).map((row) => `<tr>${cols.map((c) => `<td>${esc(typeof row[c] === 'number' ? DS.fmt.number(row[c]) : row[c] ?? '–')}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    }
    const rest = Object.fromEntries(Object.entries(r).filter(([k]) => !['result', 'aufschluesselung', 'columns'].includes(k)));
    html += `<pre>${esc(JSON.stringify(rest, null, 1))}</pre>`;
    return html;
  }

  function addStep(box, icon, html, cls = '') {
    const el = DS.util.h(`<div class="ai-step ${cls}"><i class="codicon codicon-${icon}"></i><div class="ai-step-body">${html}</div></div>`);
    box.appendChild(el);
    return el;
  }

  async function run(agentId) {
    const el = panel.querySelector(`.ai-agent[data-agent="${agentId}"]`);
    const prev = state.runs[agentId];
    if (prev?.controller) return;
    if (!state.status?.ok) { await loadStatus(); if (!state.status?.ok) return openSettings(); }
    const ctx = host().context();
    const opts = prev?.opts || { useFilters: true, reportOnly: true };
    const prompt = el.querySelector('[data-prompt]').value.trim();
    const isBuilder = agentId === 'builder';
    const extend = isBuilder && el.querySelector('[data-extend]').checked && !!ctx.reportId;
    if (isBuilder && !prompt) { DS.ui.toast('Bitte beschreibe kurz, welchen Report du brauchst.', 'error'); return; }

    const r = state.runs[agentId] = { opts, controller: new AbortController(), answer: '', final: '', started: Date.now() };
    const out = el.querySelector('[data-output]'), steps = el.querySelector('[data-steps]');
    const answer = el.querySelector('[data-answer]');
    out.classList.remove('hidden');
    steps.innerHTML = '';
    if (answer) { answer.innerHTML = ''; el.querySelector('[data-actions]').classList.add('hidden'); el.querySelector('[data-factcheck]').classList.add('hidden'); }
    if (isBuilder) el.querySelector('[data-report]').classList.add('hidden');
    el.querySelector('[data-run]').disabled = true;
    el.querySelector('[data-stop]').classList.remove('hidden');
    const timer = el.querySelector('[data-timer]');
    const tick = setInterval(() => (timer.textContent = `${Math.round((Date.now() - r.started) / 1000)} s`), 500);
    let statusEl = null, lastTool = null, raf = 0;
    const setStatus = (text) => {
      if (!statusEl) statusEl = addStep(steps, 'loading codicon-modifier-spin', '', 'status');
      statusEl.querySelector('.ai-step-body').textContent = text;
      steps.appendChild(statusEl);
    };
    const renderAnswer = () => { raf = 0; if (answer) answer.innerHTML = DS.widgets.markdown(r.answer); };

    const body = isBuilder
      ? { prompt, scope: extend ? 'report' : 'all', reportId: ctx.reportId, extend }
      : { prompt, reportId: ctx.reportId, scope: opts.reportOnly && ctx.reportId ? 'report' : 'all', rules: opts.useFilters ? ctx.rules : [],
          useMemory: useMemory(agentId), saveMemory: useMemory(agentId) };

    try {
      await streamNdjson(`/api/ai/run/${agentId}`, body, (e) => {
        switch (e.type) {
          case 'start':
            addStep(steps, 'hubot', `<b>${esc(e.model)}</b> · Quellen: ${esc(e.sources.join(', '))}${e.filters ? ` · Filter: ${esc(e.filters)}` : ''}${e.tools === false ? ' · <span class="warn">ohne Tools</span>' : ''}`, 'meta');
            break;
          case 'status': setStatus(e.text); break;
          case 'briefing':
            addStep(steps, 'symbol-numeric', `<details><summary>${esc(e.label || 'Kennzahlen-Briefing berechnet')}</summary><div class="text-widget ai-brief">${DS.widgets.markdown(e.text)}</div></details>`);
            break;
          case 'tool': {
            const label = (TOOL_LABEL[e.name] || ((a) => e.name))(e.args || {});
            const f = (e.args?.filters || []).map((x) => `${x.column} ${x.op || '='} ${x.value}`).join(', ');
            lastTool = addStep(steps, 'tools', `<details><summary>${esc(label)}${f ? ` <span class="ai-filter">${esc(f)}</span>` : ''}</summary><div data-res><span class="hint">läuft …</span></div></details>`, 'tool');
            break;
          }
          case 'tool_result':
            if (lastTool) {
              lastTool.querySelector('[data-res]').innerHTML = resultHtml(e.result);
              if (e.result?.error) { lastTool.classList.add('failed'); lastTool.querySelector('summary').insertAdjacentHTML('beforeend', ' <span class="warn">Fehler – Modell korrigiert sich</span>'); }
            }
            break;
          case 'token':
            r.answer += e.text;
            if (answer && !raf) raf = requestAnimationFrame(renderAnswer);
            break;
          case 'reset': r.answer = ''; if (answer) answer.innerHTML = ''; break;
          case 'progress': setStatus(`Entwerfe Report-Struktur … (${e.chars} Zeichen)`); break;
          case 'validate':
            addStep(steps, e.issues.length ? 'warning' : 'pass', `Geprüft: ${e.widgets} Widgets${e.issues.length ? `, ${e.issues.length} Korrektur(en)` : ' – alles gültig'}`);
            break;
          case 'final':
            r.final = e.markdown; r.answer = e.markdown; cancelAnimationFrame(raf); renderAnswer();   // sonst löscht ein ausstehendes Neuzeichnen die Markierungen
            showFactcheck(el, e.factcheck, answer);
            el.querySelector('[data-actions]').classList.remove('hidden');
            break;
          case 'report': r.report = e.report; showReport(el, e.report, e.issues, extend); break;
          case 'memory_used':
            addStep(steps, 'history', `<details><summary>Gedächtnis geladen (Notizen &amp; frühere Analysen)</summary><div class="text-widget ai-brief">${DS.widgets.markdown(e.text)}</div></details>`);
            break;
          case 'memory':
            state.status.memory = { ...state.status.memory, [agentId]: { ...(state.status.memory?.[agentId] || {}), entries: e.entries, last: e.last } };
            renderMemInfo(agentId);
            addStep(steps, 'save', `Im Gedächtnis gespeichert (${e.entries} Einträge)`, 'meta');
            break;
          case 'error': throw new Error(e.message);
          case 'done':
            if (statusEl) statusEl.remove();
            statusEl = null;
            addStep(steps, 'check', `Fertig in ${e.seconds} s`, 'meta');
            break;
          default: break;
        }
      }, r.controller.signal);
    } catch (err) {
      if (statusEl) statusEl.remove();
      statusEl = null;
      if (err.name === 'AbortError') addStep(steps, 'debug-stop', 'Abgebrochen.', 'meta');
      else addStep(steps, 'error', esc(err.message), 'failed');
    } finally {
      clearInterval(tick);
      r.controller = null;
      el.querySelector('[data-run]').disabled = false;
      el.querySelector('[data-stop]').classList.add('hidden');
    }
  }

  function showFactcheck(el, fc, answer) {
    const box = el.querySelector('[data-factcheck]');
    if (!fc || !fc.checked) return;
    box.classList.remove('hidden');
    const wrong = fc.direction || [], old = fc.remembered || [];
    const suspicious = [...fc.unverified, ...wrong];
    const ok = !suspicious.length;
    box.className = `ai-factcheck ${ok ? 'ok' : 'warn'}`;
    const parts = [fc.verified === fc.checked ? `alle ${fc.checked} Zahlen sind in den abgefragten Daten belegt.` : `${fc.verified} von ${fc.checked} Zahlen belegt.`];
    if (fc.unverified.length) parts.push(`Nicht gefunden (markiert): ${fc.unverified.map(esc).join(', ')}.`);
    if (wrong.length) parts.push(`Laut Daten umgekehrte Richtung (markiert): ${wrong.map(esc).join(', ')}.`);
    if (old.length) parts.push(`Aus früheren Analysen, nicht neu geprüft: ${old.map(esc).join(', ')}.`);
    box.innerHTML = `<i class="codicon codicon-${ok ? 'verified' : 'warning'}"></i>Faktencheck: ${parts.join(' ')}`;
    if (!ok) {
      let html = answer.innerHTML;
      [...new Set(suspicious)].forEach((u) => {
        const num = esc(u).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        html = html.replace(new RegExp(`(?<![\\d.,])${num}(?![\\d])`, 'g'), (m) => `<mark class="ai-unverified" title="Nicht durch die abgefragten Daten belegt – bitte prüfen">${m}</mark>`);
      });
      answer.innerHTML = html;
    }
  }

  async function insertAsWidget(a) {
    const ctx = host().context();
    const md = state.runs[a.id]?.final;
    if (!md) return;
    if (!ctx.reportId) return DS.ui.toast('Kein Report geöffnet.', 'error');
    const lines = md.split('\n').length;
    const w = DS.widgets.newWidget('text');
    Object.assign(w, { title: `KI: ${a.name} · ${new Date().toLocaleDateString('de-DE')}`, w: 12, h: Math.max(4, Math.min(10, Math.ceil(lines / 3))) });
    w.options = { content: md };
    try {
      await host().addWidgets([w]);
      if (host().page === 'viewer') DS.ui.toast(`Analyse als Text-Widget in „${ctx.reportName}“ gespeichert.`, 'success');
    } catch (e) { DS.ui.toast(e.message, 'error'); }
  }

  /* ---------------- Report-Builder: Ergebnis ---------------- */
  function showReport(el, report, issues, extend) {
    const box = el.querySelector('[data-report]');
    box.classList.remove('hidden');
    const T = DS.widgets.TYPES;
    const srcName = (id) => DS.data.sourceMeta(id)?.name || id;
    box.innerHTML = `
      <div class="ai-report-head">
        <input data-name value="${esc(report.name)}" title="Name des Reports" ${extend ? 'disabled' : ''}>
        ${report.description ? `<p class="hint">${esc(report.description)}</p>` : ''}
      </div>
      <div class="ai-widget-list">${report.widgets.map((w, i) => `
        <label class="ai-widget-item"><input type="checkbox" data-i="${i}" checked>
          <i class="codicon codicon-${T[w.type]?.icon || 'symbol-misc'}"></i>
          <span class="t">${esc(w.title)}</span>
          <span class="m">${esc(T[w.type]?.label || w.type)}${w.source ? ' · ' + esc(srcName(w.source)) : ''} · ${w.w}×${w.h}</span></label>`).join('')}</div>
      ${report.filters.length && !extend ? `<p class="hint">Report-Filter: ${report.filters.map((f) => esc(f.label)).join(', ')}</p>` : ''}
      ${issues.length ? `<details class="ai-issues"><summary><i class="codicon codicon-info"></i>${issues.length} automatische Korrektur(en)</summary><ul>${issues.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></details>` : ''}
      <div class="ai-actions">
        <button class="btn outline" data-preview><i class="codicon codicon-open-preview"></i>Vorschau</button>
        <span style="flex:1"></span>
        <button class="btn blue" data-save><i class="codicon codicon-${extend ? 'add' : 'save'}"></i>${extend ? 'Zum Report hinzufügen' : 'Als Report speichern'}</button>
      </div>`;
    const selected = () => {
      const keep = [...box.querySelectorAll('[data-i]')].filter((c) => c.checked).map((c) => report.widgets[Number(c.dataset.i)]);
      return { ...report, name: box.querySelector('[data-name]').value.trim() || report.name, widgets: DS.util.clone(keep) };
    };
    box.querySelector('[data-preview]').onclick = () => preview(selected());
    box.querySelector('[data-save]').onclick = async (e) => {
      const btn = e.currentTarget;
      const r = selected();
      if (!r.widgets.length) return DS.ui.toast('Keine Widgets ausgewählt.', 'error');
      btn.disabled = true;
      try {
        if (extend) {
          await host().addWidgets(r.widgets);
          if (host().page === 'viewer') DS.ui.toast(`${r.widgets.length} Widgets zum Report hinzugefügt.`, 'success');
        } else {
          const saved = await DS.api.createReport(r);
          DS.ui.toast(`Report „${saved.name}“ erstellt.`, 'success');
          await host().openReport(saved.id);
        }
      } catch (err) { DS.ui.toast(err.message, 'error'); }
      finally { btn.disabled = false; }
    };
  }

  function preview(report) {
    const content = DS.util.h(`<div class="ai-preview"><div class="report-header"><h1>${esc(report.name)}</h1><p>${esc(report.description || '')}</p></div><div class="grid"></div></div>`);
    const m = DS.ui.modal({ title: `Vorschau: ${report.name}`, icon: 'open-preview', content, width: '94vw' });
    m.body.style.background = 'var(--bg-1)';
    const grid = content.querySelector('.grid');
    report.widgets.forEach((w) => {
      const el = DS.widgets.create(w, {});
      grid.appendChild(el);
      DS.widgets.render(el, w, {});
    });
  }

  /* ---------------- „KI fragen“ zu einem einzelnen Widget ---------------- */
  /** Angezeigte Werte des Widgets kompakt (das Modell sieht dasselbe wie der Nutzer). */
  function shownData(el) {
    const r = el?._result;
    if (!r) return null;
    const out = { ...r };
    if (Array.isArray(out.rows)) out.rows = out.rows.slice(0, 300);
    if (Array.isArray(out.data)) out.data = out.data.slice(0, 200);
    return JSON.parse(JSON.stringify(out));
  }

  function askWidget(widget, el) {
    const chat = state.widgetChats[widget.id] = state.widgetChats[widget.id] || [];
    const T = DS.widgets.TYPES[widget.type];
    const suggestions = state.status?.widgetSuggestions || ['Was zeigt dieses Widget und was fällt auf?'];
    const content = DS.util.h(`<div class="ai-wchat">
      <p class="hint"><i class="codicon codicon-info" style="font-size:12px"></i> Das lokale Modell sieht die Einstellungen dieses Widgets, die gerade angezeigten Werte
        und die aktiven Filter. Für „Warum“-Fragen kann es die Daten selbst weiter abfragen.</p>
      <div class="ai-wchat-log" data-log></div>
      <div class="ai-suggest">${suggestions.map((x) => `<button title="${esc(x)}">${esc(x)}</button>`).join('')}</div>
      <textarea data-prompt rows="2" placeholder="Frage zu diesem Widget (Enter = senden, Umschalt+Enter = neue Zeile)"></textarea>
      <div class="ai-run-row">
        <button class="btn primary" data-run><i class="codicon codicon-send"></i>Fragen</button>
        <button class="btn outline hidden" data-stop><i class="codicon codicon-debug-stop"></i>Stopp</button>
        <span class="ai-timer" data-timer></span><span style="flex:1"></span>
        <button class="btn link ${chat.length ? '' : 'hidden'}" data-reset title="Verlauf zu diesem Widget löschen">Neues Gespräch</button>
      </div>
    </div>`);
    let controller = null;
    const m = DS.ui.modal({ title: `KI fragen · ${widget.title || T?.label || 'Widget'}`, icon: 'sparkle', content, width: '720px',
      onClose: () => controller?.abort() });
    const log = content.querySelector('[data-log]'), prompt = content.querySelector('[data-prompt]');

    const turnEl = (q) => {
      const t = DS.util.h(`<div class="ai-turn">
        <div class="ai-q"><i class="codicon codicon-account"></i><div></div></div>
        <div class="ai-steps compact" data-steps></div>
        <div class="ai-answer text-widget" data-answer></div>
        <div class="ai-factcheck hidden" data-factcheck></div>
      </div>`);
      t.querySelector('.ai-q div').textContent = q;
      log.appendChild(t);
      return t;
    };
    chat.forEach((x) => { const t = turnEl(x.q); t.querySelector('[data-answer]').innerHTML = DS.widgets.markdown(x.a); });
    log.scrollTop = log.scrollHeight;

    async function ask(q) {
      q = (q || prompt.value).trim() || suggestions[0];
      if (controller) return;
      if (!state.status?.ok) { await loadStatus(); if (!state.status?.ok) { m.close(); return openSettings(); } }
      prompt.value = '';
      const t = turnEl(q);
      const steps = t.querySelector('[data-steps]'), answer = t.querySelector('[data-answer]');
      t.scrollIntoView({ block: 'start', behavior: 'smooth' });
      controller = new AbortController();
      const run = content.querySelector('[data-run]'), stop = content.querySelector('[data-stop]'), timer = content.querySelector('[data-timer]');
      run.disabled = true; stop.classList.remove('hidden');
      const started = Date.now();
      const tick = setInterval(() => (timer.textContent = `${Math.round((Date.now() - started) / 1000)} s`), 500);
      let text = '', statusEl = null, lastTool = null, raf = 0, final = '', check = null;
      const setStatus = (s) => {
        if (!statusEl) statusEl = addStep(steps, 'loading codicon-modifier-spin', '', 'status');
        statusEl.querySelector('.ai-step-body').textContent = s;
        steps.appendChild(statusEl);
      };
      const draw = () => { raf = 0; answer.innerHTML = DS.widgets.markdown(text); log.scrollTop = log.scrollHeight; };
      const ctx = host().context();
      try {
        await streamNdjson('/api/ai/run/widget', { widget, shown: shownData(el), prompt: q, history: chat, reportId: ctx.reportId, rules: ctx.rules },
          (e) => {
            switch (e.type) {
              case 'status': setStatus(e.text); break;
              case 'briefing':
                addStep(steps, 'symbol-numeric', `<details><summary>${esc(e.label || 'Daten übergeben')}</summary><div class="text-widget ai-brief">${DS.widgets.markdown(e.text)}</div></details>`);
                break;
              case 'tool': {
                const label = (TOOL_LABEL[e.name] || (() => e.name))(e.args || {});
                lastTool = addStep(steps, 'tools', `<details><summary>${esc(label)}</summary><div data-res><span class="hint">läuft …</span></div></details>`, 'tool');
                break;
              }
              case 'tool_result':
                if (lastTool) { lastTool.querySelector('[data-res]').innerHTML = resultHtml(e.result); if (e.result?.error) lastTool.classList.add('failed'); }
                break;
              case 'token': text += e.text; if (!raf) raf = requestAnimationFrame(draw); break;
              case 'reset': text = ''; answer.innerHTML = ''; break;
              case 'final': final = text = e.markdown; check = e.factcheck; cancelAnimationFrame(raf); draw(); showFactcheck(t, e.factcheck, answer); break;
              case 'error': throw new Error(e.message);
              case 'done': if (statusEl) statusEl.remove(); statusEl = null; addStep(steps, 'check', `${e.seconds} s`, 'meta'); break;
              default: break;
            }
          }, controller.signal);
        if (final) { chat.push({ q, a: final, unverified: [...(check?.unverified || []), ...(check?.direction || [])] }); content.querySelector('[data-reset]').classList.remove('hidden'); }
      } catch (err) {
        if (statusEl) statusEl.remove();
        statusEl = null;
        if (err.name === 'AbortError') addStep(steps, 'debug-stop', 'Abgebrochen.', 'meta');
        else addStep(steps, 'error', esc(err.message), 'failed');
      } finally {
        clearInterval(tick);
        controller = null;
        run.disabled = false; stop.classList.add('hidden');
        if (m.el.isConnected) prompt.focus();
      }
    }

    content.querySelectorAll('.ai-suggest button').forEach((b) => (b.onclick = () => ask(b.title)));
    content.querySelector('[data-run]').onclick = () => ask();
    content.querySelector('[data-stop]').onclick = () => controller?.abort();
    content.querySelector('[data-reset]').onclick = (e) => { chat.length = 0; log.innerHTML = ''; e.currentTarget.classList.add('hidden'); prompt.focus(); };
    prompt.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); } });
  }

  /* ---------------- Start ---------------- */
  document.getElementById('navAI')?.addEventListener('click', () => toggle());
  $('#aiClose').onclick = () => toggle(false);
  $('#aiSettings').onclick = () => (state.status ? openSettings() : loadStatus().then(openSettings));
  $('#aiModel').onclick = () => (state.status ? openSettings() : loadStatus().then(openSettings));
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'i') { e.preventDefault(); toggle(); }
  });
  loadStatus();   // füllt Tabs, Beschreibungen und Vorschläge
  if (localStorage.getItem('ds.ai.open') === '1') toggle(true);

  DS.ai = { toggle, contextChanged, reload: loadStatus, askWidget };
})();

/* ==========================================================================
   export.js – Report als PDF (jsPDF + html2canvas) und PowerPoint (PptxGenJS)
   PowerPoint: Diagramme werden als native, editierbare Office-Charts erzeugt.
   ========================================================================== */
(() => {
  // Exporte übernehmen das aktuelle Design (hell oder dunkel)
  let BG, PANEL, RED, BLUE, TEXT, DIM, BRIGHT, GRID, LINE;
  function usePalette() {
    const light = DS.theme.current() === 'light';
    [BG, PANEL, RED, BLUE, TEXT, DIM, BRIGHT, GRID, LINE] = light
      ? ['F4F5F7', 'FFFFFF', '7A121B', '0A6FB8', '2C313A', '6A717D', '111419', 'E1E4E9', 'CDD3DA']
      : ['141414', '1A1A1B', '6B0F16', '4FC1FF', 'CCCCCC', '8B8B8B', 'E7E7E7', '282828', '2E2E2E'];
  }
  const hex = (c) => String(c || '').replace('#', '').toUpperCase();

  async function captureGrid(gridEl) {
    usePalette();
    document.body.classList.add('exporting');
    try {
      return await html2canvas(gridEl, { backgroundColor: '#' + BG, scale: 2, logging: false, useCORS: true });
    } finally {
      document.body.classList.remove('exporting');
    }
  }

  /* ------------------------------ PDF ------------------------------ */
  async function toPdf({ report, gridEl, filterText }) {
    usePalette();
    const { jsPDF } = window.jspdf;
    const canvas = await captureGrid(gridEl);
    const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
    const W = pdf.internal.pageSize.getWidth(), H = pdf.internal.pageSize.getHeight();
    const M = 10, headerH = 20, footerH = 8;
    const availW = W - 2 * M, availH = H - headerH - footerH - M;
    const scale = availW / canvas.width;                       // mm pro Canvas-Pixel
    const pageHpx = availH / scale;

    // Seitenumbrüche nur zwischen Widget-Zeilen setzen
    const gridTop = gridEl.getBoundingClientRect().top;
    const ratio = canvas.width / gridEl.getBoundingClientRect().width;
    const boxes = [...gridEl.querySelectorAll('.widget')].map((w) => {
      const r = w.getBoundingClientRect();
      return { top: (r.top - gridTop) * ratio, bottom: (r.bottom - gridTop) * ratio };
    });
    const breaks = [0];
    let start = 0;
    while (start + pageHpx < canvas.height) {
      let end = start + pageHpx;
      const cut = boxes.filter((b) => b.top < end && b.bottom > end);   // Widgets, die geschnitten würden
      if (cut.length) {
        const safe = Math.min(...cut.map((b) => b.top)) - 6 * ratio;
        if (safe > start + 50) end = safe;
      }
      breaks.push(end); start = end;
    }
    breaks.push(canvas.height);

    const pages = breaks.length - 1;
    for (let p = 0; p < pages; p++) {
      if (p) pdf.addPage();
      pdf.setFillColor('#' + BG); pdf.rect(0, 0, W, H, 'F');
      pdf.setFillColor('#' + RED); pdf.rect(0, 0, W, 1.6, 'F');
      pdf.setTextColor('#' + BRIGHT); pdf.setFontSize(15); pdf.text(report.name || 'Report', M, 11);
      pdf.setFontSize(8.5); pdf.setTextColor('#' + DIM);
      pdf.text([report.description, filterText ? `Filter: ${filterText}` : ''].filter(Boolean).join('   ·   ').slice(0, 180), M, 16);
      pdf.text(`Stand: ${new Date().toLocaleString('de-DE')}`, W - M, 11, { align: 'right' });

      const sy = breaks[p], sh = breaks[p + 1] - sy;
      const slice = document.createElement('canvas');
      slice.width = canvas.width; slice.height = Math.ceil(sh);
      slice.getContext('2d').drawImage(canvas, 0, sy, canvas.width, sh, 0, 0, canvas.width, sh);
      pdf.addImage(slice.toDataURL('image/jpeg', 0.92), 'JPEG', M, headerH, availW, sh * scale);

      pdf.setFontSize(8); pdf.setTextColor('#' + DIM);
      pdf.text('Dashboard Studio', M, H - 4);
      pdf.text(`Seite ${p + 1} / ${pages}`, W - M, H - 4, { align: 'right' });
    }
    pdf.save(`${DS.util.fileSafe(report.name)}.pdf`);
  }

  /* --------------------------- PowerPoint --------------------------- */
  const NATIVE = { bar: 'bar', hbar: 'bar', line: 'line', area: 'area', pie: 'pie', doughnut: 'doughnut', radar: 'radar' };

  function plainText(md) {
    return String(md || '').replace(/^#{1,3}\s+/gm, '').replace(/\*\*(.+?)\*\*/g, '$1').replace(/`(.+?)`/g, '$1').replace(/^\s*[-*]\s+/gm, '• ');
  }

  async function toPptx({ report, gridEl, filterText }) {
    usePalette();
    const pptx = new PptxGenJS();
    pptx.layout = 'LAYOUT_WIDE';            // 13,33 x 7,5 Zoll
    pptx.title = report.name;
    pptx.company = 'Dashboard Studio';

    pptx.defineSlideMaster({
      title: 'STUDIO', background: { color: BG },
      objects: [
        { rect: { x: 0, y: 0, w: 13.33, h: 0.07, fill: { color: RED } } },
        { text: { text: report.name, options: { x: 0.4, y: 7.05, w: 8, h: 0.3, fontSize: 9, color: DIM } } },
      ],
      slideNumber: { x: 12.4, y: 7.05, w: 0.6, h: 0.3, fontSize: 9, color: DIM, align: 'right' },
    });

    // Titelfolie
    const t = pptx.addSlide({ masterName: 'STUDIO' });
    t.addShape(pptx.ShapeType.rect, { x: 0.6, y: 2.45, w: 0.09, h: 1.6, fill: { color: RED } });
    t.addText(report.name, { x: 0.9, y: 2.3, w: 11.5, h: 1, fontSize: 40, bold: true, color: BRIGHT, fontFace: 'Segoe UI' });
    t.addText(report.description || '', { x: 0.9, y: 3.25, w: 11.5, h: 0.5, fontSize: 16, color: TEXT, fontFace: 'Segoe UI' });
    t.addText(`Stand: ${new Date().toLocaleString('de-DE')}${filterText ? '   ·   Filter: ' + filterText : ''}`,
      { x: 0.9, y: 3.75, w: 11.5, h: 0.4, fontSize: 11, color: BLUE, fontFace: 'Segoe UI' });

    // Übersichtsfolie mit Screenshot des Dashboards
    const canvas = await captureGrid(gridEl);
    const ov = pptx.addSlide({ masterName: 'STUDIO' });
    ov.addText('Übersicht', { x: 0.4, y: 0.25, w: 12, h: 0.5, fontSize: 20, bold: true, color: BRIGHT });
    const maxW = 12.5, maxH = 6.2;
    const ar = canvas.width / canvas.height;
    let w = maxW, h = w / ar;
    if (h > maxH) { h = maxH; w = h * ar; }
    ov.addImage({ data: canvas.toDataURL('image/png'), x: (13.33 - w) / 2, y: 0.85, w, h });

    // Eine Folie pro Widget
    const els = [...gridEl.querySelectorAll('.widget')];
    for (const el of els) {
      const wdg = el._widget; const r = el._result;
      if (!wdg) continue;
      const s = pptx.addSlide({ masterName: 'STUDIO' });
      s.addText(wdg.title || DS.widgets.TYPES[wdg.type]?.label || '', { x: 0.4, y: 0.25, w: 12.5, h: 0.5, fontSize: 20, bold: true, color: BRIGHT });
      const box = { x: 0.5, y: 0.95, w: 12.3, h: 5.9 };
      const o = { ...DS.widgets.TYPES[wdg.type]?.defaults, ...wdg.options };
      const colors = DS.theme.colors(wdg, Math.max(r?.labels?.length || 0, r?.series?.length || 0, 1)).map(hex);
      if (r?.others) colors[r.labels.length - 1] = hex(DS.widgets.OTHERS_COLOR);

      if (NATIVE[wdg.type] && r?.labels) {
        const type = NATIVE[wdg.type];
        const circular = type === 'pie' || type === 'doughnut';
        const data = circular ? [{ name: r.series[0]?.name, labels: r.labels, values: r.series[0]?.values || [] }]
          : r.series.map((se) => ({ name: se.name, labels: r.labels, values: se.values.map((v) => v ?? 0) }));
        s.addChart(pptx.ChartType[type], data, {
          ...box, chartColors: colors, barDir: wdg.type === 'hbar' ? 'bar' : 'col',
          barGrouping: o.stacked ? 'stacked' : 'clustered', barGapWidthPct: 60,
          lineSmooth: !!o.smooth, lineDataSymbol: wdg.type === 'line' && o.points !== false ? 'circle' : 'none', lineSize: 2,
          showLegend: circular || r.series.length > 1, legendPos: circular ? 'r' : 'b', legendColor: TEXT, legendFontSize: 11,
          catAxisLabelColor: TEXT, valAxisLabelColor: TEXT, catAxisLabelFontSize: 10, valAxisLabelFontSize: 10,
          valGridLine: { color: GRID, size: 0.5 }, catGridLine: { style: 'none' },
          catAxisLineShow: false, valAxisLineShow: false, valAxisLabelFormatCode: '#,##0',
          showPercent: circular && DS.widgets.isAdditive(o), showValue: circular && !DS.widgets.isAdditive(o), dataLabelColor: 'FFFFFF', dataLabelFontSize: 10,
          holeSize: 60, dataBorder: { pt: 1, color: BG },
          radarStyle: 'standard',
          plotArea: { fill: { color: BG } },
        });
      } else if (wdg.type === 'table' && r?.header) {
        const nf = { format: o.format, decimals: o.decimals === '' ? undefined : o.decimals };
        const rows = r.data.slice(0, 14).map((row) => row.map((v) => ({
          text: typeof v === 'number' ? DS.fmt.number(v, nf) : String(v ?? ''),
          options: { align: typeof v === 'number' ? 'right' : 'left', color: TEXT, fill: { color: PANEL } } })));
        s.addTable([r.header.map((hd) => ({ text: String(hd), options: { bold: true, color: 'FFFFFF', fill: { color: RED } } })), ...rows],
          { x: 0.5, y: 0.95, w: 12.3, fontSize: 11, fontFace: 'Segoe UI', border: { type: 'solid', pt: 0.5, color: LINE }, autoPage: false, rowH: 0.34 });
        if (r.data.length > 14) s.addText(`… ${r.data.length - 14} weitere Zeilen`, { x: 0.5, y: 6.6, w: 6, h: 0.3, fontSize: 10, color: DIM });
      } else if (wdg.type === 'kpi') {
        const val = el.querySelector('.kpi-value')?.textContent || '';
        const subs = [...el.querySelectorAll('.kpi-sub, .kpi-delta')].map((x) => x.textContent.trim()).join('\n');
        s.addShape(pptx.ShapeType.rect, { x: 3.4, y: 2.0, w: 6.5, h: 3.2, fill: { color: PANEL }, line: { color: LINE } });
        s.addShape(pptx.ShapeType.rect, { x: 3.4, y: 2.0, w: 0.08, h: 3.2, fill: { color: RED } });
        s.addText(val, { x: 3.6, y: 2.3, w: 6.1, h: 1.6, fontSize: 60, bold: true, color: hex(DS.util.color(wdg.style?.color)) || BRIGHT, align: 'center' });
        s.addText(subs, { x: 3.6, y: 3.9, w: 6.1, h: 1.1, fontSize: 14, color: DIM, align: 'center' });
      } else if (wdg.type === 'text') {
        s.addText(plainText(wdg.options?.content), { ...box, fontSize: 16, color: TEXT, valign: 'top' });
      } else if (el._chart) {
        // Polar, Streuung, Tacho -> als Bild (Chart.js-Canvas)
        const img = el._chart.toBase64Image('image/png', 1);
        const c = el._chart.canvas;
        const a = c.width / c.height;
        let iw = box.w, ih = iw / a;
        if (ih > box.h) { ih = box.h; iw = ih * a; }
        s.addImage({ data: img, x: box.x + (box.w - iw) / 2, y: box.y + (box.h - ih) / 2, w: iw, h: ih });
        if (wdg.type === 'gauge') s.addText(el.querySelector('.kpi-value')?.textContent || '', { x: 0.5, y: 5.3, w: 12.3, h: 0.8, fontSize: 36, bold: true, color: BRIGHT, align: 'center' });
      } else {
        s.addText('Keine Daten', { ...box, fontSize: 14, color: DIM, align: 'center' });
      }
    }
    await pptx.writeFile({ fileName: `${DS.util.fileSafe(report.name)}.pptx` });
  }

  DS.exporter = { toPdf, toPptx };
})();

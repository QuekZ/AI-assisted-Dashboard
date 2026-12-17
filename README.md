# AI-assisted Dashboard · Dashboard Studio

A modular, self-hosted reporting dashboard: live widgets, reports you build with drag & drop, data from CSV, Google Sheets and JSON APIs, and export to **PDF** and **PowerPoint**.

The demo data comes from **NordByte Software**, a fictional software shop.

![Stack](https://img.shields.io/badge/Frontend-HTML%20%7C%20CSS%20%7C%20JavaScript-4fc1ff) ![Backend](https://img.shields.io/badge/Backend-Python%203%20(stdlib)-6b0f16) ![Status](https://img.shields.io/badge/AI%20agents-in%20development-orange)

> 🚧 **In development: AI agents.** The next step is connecting AI agents (local models) for automatic report summaries, natural-language questions about the data and widget suggestions. The dashboard itself is fully functional.

> **Note:** The user interface is currently in German.

### Dashboard
![Dashboard with live widgets, date range picker and report filters](docs/screenshots/Screenshot1.png)

### Editor
![Editor with widget palette, report settings and drag & drop canvas](docs/screenshots/Screenshot2.png)

---

## Quick start

**1. Get the code** (cloning with Git is recommended, so you get automatic updates):

```bash
git clone https://github.com/QuekZ/AI-assisted-Dashboard.git
cd AI-assisted-Dashboard
git config core.hooksPath .githooks    # optional, only if you want to commit: enables auto-versioning
```

**2. Start it — recommended (Windows):** double-click **`start.bat`**.

`start.bat` shows the installed version, checks GitHub for a newer one, offers to update (`git pull`), then starts the server and opens the dashboard in your browser. The update check is skipped automatically when Git is missing, the folder is not a Git clone (e.g. a ZIP download) or you are offline. See [Versioning](#versioning) for how versions are counted.

**Alternative (any OS):**

```bash
python server.py          # opens http://127.0.0.1:8000 in your browser
```

All you need is **Python 3.9+**; there are no other dependencies. All frontend libraries are included in `static/vendor`, so the app also works offline.

| Page | URL |
|---|---|
| Dashboard (start page) | `http://127.0.0.1:8000/` |
| Admin panel (editor) | `http://127.0.0.1:8000/admin.html` |

To regenerate the demo data: `python tools/generate_demo.py`

---

## Features

### Dashboard (viewer)
- **Report picker** in the title bar; widgets show live data
- **Date range picker**: presets (7 days, 30 days, month, quarter, year, 12 months, previous year) or a custom range from a calendar
- **Report filters**: one filter for the whole report, e.g. a single product. It applies to every widget whose data source has that column
- **Auto-refresh** at an interval set per report (can be paused from the status bar)
- **Add data**: a dialog for a Google Sheets link, a CSV link or a CSV upload (drag & drop), with a preview
- **Export**: JSON (including data sources), PDF and PowerPoint
- Per widget: download the data as CSV, save as PNG, full-screen view

### Admin panel (editor)
- **Create, rename, duplicate, delete, import and export** reports
- **Drag & drop** widgets from the palette onto the canvas, rearrange them and **resize** them from the corner (12-column grid)
- Clicking a widget opens the **properties panel** on the left:
  - type, title and data source
  - size, with presets
  - dimension, measures, aggregation, series split, date grouping, sorting and limit
  - column selection, widget filters, number format
  - design: tile style, color palette, custom color, legend
- Report settings: name, description, refresh interval, date range picker on/off, date column, report filters
- **Undo** (Ctrl+Z), **save** (Ctrl+S), duplicate (Ctrl+D), Delete key to remove a widget

### Widget types
KPI (with trend vs. previous period and target) · Gauge · Bar · Horizontal bar · Line · Area · Pie · Doughnut · Polar area · Radar · Scatter · Table (raw data or pivot with data bars) · Text (Markdown)

### Data sources
| Type | Description |
|---|---|
| CSV upload | the file is stored locally in `data/uploads` |
| CSV link | any publicly reachable CSV file |
| Google Sheets | a regular share link ("Anyone with the link") or a "Publish to the web" link; the sheet is chosen by its `gid` |
| JSON API | a REST endpoint, optionally with a path to the list (`data.items`) and an Authorization header |

Delimiters (`;` `,` tab), German and English number formats, and date formats (`DD.MM.YYYY`, ISO) are detected automatically. The Python server fetches external data, so there are no CORS issues, and caches it for 30 seconds.

### Sharing reports
Reports are stored as JSON (`data/reports/*.json`). An **export** bundles the report with its data sources: uploaded CSV files are embedded, links stay links. Someone else can **import** the file into their own local installation. An example is in `beispiele/Beispiel_Alle_Widgets.report.json`.

---

## Architecture

```
server.py                 Python HTTP server (stdlib): static files + REST API
├─ /api/reports           GET, POST, PUT, DELETE · /export · /import
└─ /api/sources           GET, POST, DELETE · /{id}/data · /preview
static/
├─ index.html             Dashboard (viewer)
├─ admin.html             Admin panel (editor)
├─ css/style.css          Dark theme
└─ js/
   ├─ core.js             API client, UI helpers, data engine (filtering, aggregation, grouping)
   ├─ widgets.js          Widget registry + field schemas → the properties panel is generated from them
   ├─ sources.js          Data source dialogs
   ├─ export.js           PDF (jsPDF + html2canvas), PowerPoint (PptxGenJS, native charts)
   ├─ viewer.js           Dashboard logic
   └─ admin.js            Editor: drag & drop, resizing, properties, undo
data/                     Reports, data source metadata, uploads
tools/generate_demo.py    Demo data generator (NordByte Software)
```

**Modularity:** a new widget type is one entry in `DS.widgets.TYPES` with a field schema and defaults. The admin properties panel is generated from that schema automatically.

### Report format (shortened)
```json
{
  "id": "vertrieb-management",
  "name": "Vertrieb – Management-Übersicht",
  "settings": { "refreshSeconds": 60 },
  "filters": [{ "column": "Produkt", "label": "Produkt" }],
  "widgets": [{
    "id": "w001", "type": "bar", "title": "Umsatz nach Produkt", "w": 6, "h": 4,
    "source": "src_demo_sales",
    "options": { "dimension": "Produkt", "measures": ["Umsatz"], "agg": "sum", "sort": "value-desc" },
    "filters": [{ "column": "Region", "op": "=", "value": "Süd" }],
    "style": { "variant": "default", "palette": "studio" }
  }]
}
```

---

## Versioning

The current version is in the [`VERSION`](VERSION) file (starting at `1.0`) and is shown in the app's title bar.

- A Git pre-commit hook (`.githooks/pre-commit`) raises the minor version on every commit: `1.0 → 1.1 → 1.2 …`. If you edit `VERSION` yourself in a commit, the hook leaves it alone.
- To enable the hook after cloning, run once: `git config core.hooksPath .githooks`
- For a major release: `python tools/bump_version.py major` (`1.7 → 2.0`), or set a version directly: `python tools/bump_version.py set 1.5`

---

## Roadmap
- AI agents (local models), e.g. for automatic report summaries and natural-language questions
- More connectors (databases, Excel)
- Users and permissions

## Third-party libraries
Chart.js (MIT) · jsPDF (MIT) · html2canvas (MIT) · PptxGenJS (MIT) · VS Code Codicons (CC BY 4.0 / MIT)

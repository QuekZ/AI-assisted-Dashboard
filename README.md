# AI-assisted Dashboard · Dashboard Studio

A modular, self-hosted reporting dashboard: live widgets, reports you build with drag & drop, data from CSV, Excel, SQLite, Google Sheets and JSON APIs, and export to **PDF** and **PowerPoint**.

The demo data comes from **NordByte Software**, a fictional software shop.

[![Tests](https://github.com/QuekZ/AI-assisted-Dashboard/actions/workflows/tests.yml/badge.svg)](https://github.com/QuekZ/AI-assisted-Dashboard/actions/workflows/tests.yml) ![Stack](https://img.shields.io/badge/Frontend-HTML%20%7C%20CSS%20%7C%20JavaScript-4fc1ff) ![Backend](https://img.shields.io/badge/Backend-Python%203%20(stdlib)-6b0f16) ![AI](https://img.shields.io/badge/AI%20agents-local%20via%20Ollama-4ec9b0)

> 🤖 **AI agents (local models).** Three agents run on your own machine through [Ollama](https://ollama.com): an **e-commerce analyst**, a **UX analyst** and a **report builder** that creates new reports with widgets from a plain-language description. The analysts keep a **memory** of earlier analyses, and every widget has an **"ask the AI"** button. No data leaves your computer. See [AI agents](#ai-agents).

> **Note:** The user interface is currently in German.

### Dashboard
![Dashboard with live widgets, date range picker and report filters](docs/screenshots/Screenshot1.png)

### Editor
![Editor with widget palette, report settings and drag & drop canvas](docs/screenshots/Screenshot2.png)

### AI agents
![AI panel next to the dashboard: the e-commerce agent answers "How do discounts affect revenue and profit?" with qwen3:8b, showing its live steps (briefing, period comparison, correlation) and the structured answer](docs/screenshots/Screenshot3.png)

The AI panel opens next to the running dashboard. Here the **e-commerce agent** (local model `qwen3:8b`) answers *"Wie wirken sich Rabatte auf Umsatz und Gewinn aus?"* ("How do discounts affect revenue and profit?"). Before writing, it computes a briefing and queries the data itself: a period comparison of profit by channel and a correlation between discount and profit. Each step can be expanded to see the exact query and result. The answer follows a fixed structure (summary, key findings, risks, recommendations) and only uses numbers that a fact check finds in the data. The whole run took about 19 seconds.

---

## Quick start

**1. Get the code** (cloning with Git is recommended, so you get automatic updates):

```bash
git clone https://github.com/QuekZ/AI-assisted-Dashboard.git
cd AI-assisted-Dashboard
git config core.hooksPath .githooks    # optional, only if you want to commit: enables auto-versioning
```

**2. Start it — recommended (Windows):** double-click **`start.bat`**.

`start.bat` shows the installed version, checks GitHub for a newer one, offers to update (`git pull`), checks that Ollama is running for the AI agents (and starts it if it is installed but not running), then starts the server and opens the dashboard in your browser. The server also reports at startup whether Ollama is reachable and which model is used. The update check is skipped automatically when Git is missing, the folder is not a Git clone (e.g. a ZIP download) or you are offline. See [Versioning](#versioning) for how versions are counted.

**Linux:** run `./start.sh` (same update check). For a double-click launcher run `./start.sh --install` once: it creates `Dashboard Studio.desktop` in the project folder and a "Dashboard Studio" entry in the app menu. Double-clicking `start.sh` itself also works; it opens in a terminal window.

**Alternative (any OS):**

```bash
python server.py          # opens http://127.0.0.1:8000 in your browser
```

All you need is **Python 3.9+**; there are no other dependencies. The AI agents additionally need [Ollama](https://ollama.com) with a local model (see [AI agents](#ai-agents)); the dashboard works without it. All frontend libraries are included in `static/vendor`, so the app also works offline.

| Page | URL |
|---|---|
| Dashboard (start page) | `http://127.0.0.1:8000/` |
| Admin panel (editor) | `http://127.0.0.1:8000/admin.html` |

The demo data is moved forward automatically so that it always ends yesterday. To regenerate it: `python tools/generate_demo.py`

---

## Features

### Dashboard (viewer)
- **Report picker** in the title bar; widgets show live data
- **Date range picker**: presets (7 days, 30 days, month, quarter, year, 12 months, previous year) or a custom range from a calendar
- **Report filters**: one filter for the whole report, e.g. a single product. It applies to every widget whose data source has that column
- **Auto-refresh** at an interval set per report (can be paused from the status bar)
- **Add data**: a dialog for a Google Sheets link, a CSV link, a CSV or Excel upload (drag & drop), a SQLite database or a JSON API, with a preview
- **Export**: JSON (including data sources), PDF and PowerPoint
- **Light and dark theme**: switch with the button in the title bar; the choice is saved in the browser, and PDF/PowerPoint exports use the active theme
- Per widget: **ask the AI** about it (✨ button), download the data as CSV, save as PNG, full-screen view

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
| Excel (.xlsx) | the file is stored locally in `data/uploads`; choose the sheet; the first row holds the column names, date cells are detected. Read without extra libraries |
| SQLite | either a **path** to a database file on this computer (always shows the current state) or an uploaded copy; choose a table/view or write your own `SELECT`. The database is opened read-only |

Delimiters (`;` `,` tab), German and English number formats (decided per column, so `1.234` is read correctly in both), postal codes with leading zeros, and date formats (`DD.MM.YYYY`, ISO) are detected automatically. The Python server fetches external data, so there are no CORS issues, and caches it for 30 seconds.

Your own data sources are stored in `data/sources.local.json`. The file is git-ignored because it can contain API keys, and the keys are never sent to the browser. The server only accepts changes from the dashboard itself. If you run it behind a reverse proxy with its own domain, set `DASHBOARD_ALLOWED_HOSTS=dashboard.example.com`.

### Sharing reports
Reports are stored as JSON (`data/reports/*.json`). An **export** bundles the report with its data sources: uploaded CSV, Excel and SQLite files are embedded, links and database paths stay as they are. Someone else can **import** the file into their own local installation. An example is in `beispiele/Beispiel_Alle_Widgets.report.json`.

### AI agents
Open the **KI** button in the activity bar (or press **Ctrl+I**) on the dashboard or in the editor.

| Agent | What it does |
|---|---|
| **E-Commerce analysis** | Revenue, profit and margin, products and categories, channels, regions, customer types, discounts; period comparisons; prioritised recommendations |
| **UX analysis** | Customer experience along the journey: traffic and channels, bounce rate, conversion, support topics, response and resolution times, satisfaction; hypotheses and A/B test ideas with success metrics |
| **Report builder** | Turns a description ("sales cockpit with revenue KPIs, monthly trend and top products") into a report with KPIs, charts, tables and filters – as a new report, or added to the open one |

**How the analysis agents work:** the server first computes a compact *briefing* (totals, breakdowns, margins, month vs. previous month and previous year). The model then queries the data itself through tools (`query_data`, `compare_periods`, `correlate`, `describe_source`) before it writes its answer. Every step is streamed live into the panel. The agents respect the dashboard's active filters and date range.

**Guard rails for small local models**
- Column names are resolved tolerantly (`region` → `Region`, `sum(Umsatz)` → `Umsatz`); invalid ones return an error listing the valid columns, so the model corrects itself.
- If the model answers without checking anything, it is sent back once to query the data first.
- **Fact check:** every number in the answer is matched against the briefing and the tool results, as precisely as it is written. Percentages only count as confirmed by percentages, and "rose by 5 %" fails if the value fell by 5 %. Failed numbers are highlighted; numbers that only come from the agent's memory are listed separately.
- The report builder uses Ollama's JSON-schema output. The draft is validated against the real columns and widget types and repaired (aliases, missing measures, formats, widget filters derived from titles such as "open tickets", time axes, 12-column layout); if widgets had to be removed, the model gets one correction round. You see a preview and can untick widgets before saving.

**Setup**
```bash
ollama pull qwen3:8b      # recommended: reliable tool calls, good German
python server.py
```
The start scripts (`start.bat`, `start.sh`) check that Ollama is reachable and start it if it is installed but not running; the dashboard also works without it. The model and the Ollama address can be changed in the panel's settings (gear icon) and are stored in `data/ai_settings.json`. Without a setting, the first available model from `qwen3:8b`, `qwen2.5:7b`, `llama3.1:8b`, … is used. Models without tool support still work, but only on the briefing. The environment variable `OLLAMA_URL` overrides the saved address (default `http://127.0.0.1:11434`). Ollama can also run on another computer in your network: start it there with `OLLAMA_HOST=0.0.0.0 ollama serve` and enter its address (e.g. `http://192.168.1.50:11434`) in the settings. All agents, including the widget questions, use the model chosen in the settings.

Analyses can be copied, downloaded as Markdown, or inserted into the open report as a text widget (and so end up in PDF and PowerPoint exports).

**Agent memory.** The e-commerce and UX agents each keep a Markdown file, `data/ai_memory/ecommerce.md` and `data/ai_memory/ux.md`. After every analysis an entry is appended: date, report, filters, question, summary and key findings. Before the next analysis the agent receives your own notes (everything above the first entry) and its most recent entries, and adds a short section "Veränderung seit der letzten Analyse". Numbers from earlier runs are labelled as earlier values. In the panel you can switch the memory off per agent, and open the file to add background notes ("a discount campaign ran in the web shop in March") or delete entries.

**Ask about a widget.** Every widget with a data source has a ✨ button on the dashboard. It opens a chat about that one widget: the model gets the widget's settings, the values currently shown (including KPI trend and target) and the active filters. For "why" questions it can query the data with the same tools as the analysis agents. Follow-up questions keep the context of the conversation.

---

## Architecture

```
server.py                 Python HTTP server (stdlib): static files + REST API
├─ /api/reports           GET, POST, PUT, DELETE · /export · /import
├─ /api/sources           GET, POST, DELETE · /{id}/data · /preview
└─ /api/ai                GET status · GET/PUT settings · POST run/{ecommerce|ux|builder|widget} (NDJSON stream)
                          · GET/PUT/DELETE memory/{ecommerce|ux}
connectors.py             Excel (.xlsx) and SQLite readers (stdlib)
ai/
├─ llm.py                 Ollama client (stdlib, streaming, tool calls, JSON schema)
├─ datatools.py           Python data engine, agent tools, briefing, fact check
├─ memory.py              Agent memory: one Markdown file per agent in data/ai_memory
└─ agents.py              Analysis agents (tool loop + memory), widget Q&A, report builder + validation/repair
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
   ├─ admin.js            Editor: drag & drop, resizing, properties, undo
   └─ ai.js               AI panel: agents, live steps, fact check, report preview, memory, widget chat
data/                     Reports, data source metadata, uploads
tools/generate_demo.py    Demo data generator (NordByte Software)
tools/check_ollama.py     Ollama check used by start.bat / start.sh
start.bat · start.sh      Launchers (Windows / Linux): update check, Ollama check, start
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

## Tests

The tests run automatically on GitHub Actions on every push and pull request (Ubuntu and Windows, Python 3.9 and 3.13, Node 22). They need no extra packages.

```bash
# Python: parsing, connectors (Excel, SQLite), REST API, AI tools, demo reports
python -m unittest discover -s tests -t tests -v

# JavaScript: filters, aggregation, formatting and theme helpers in core.js
node --test "tests/js/*.test.mjs"
```

The AI tests do not need Ollama. They check the data tools, the memory and the fact check, and what happens when no model server is reachable.

---

## Versioning

The current version is in the [`VERSION`](VERSION) file (starting at `1.0`) and is shown in the app's title bar.

- A Git pre-commit hook (`.githooks/pre-commit`) raises the minor version on every commit: `1.0 → 1.1 → 1.2 …`. If you edit `VERSION` yourself in a commit, the hook leaves it alone.
- To enable the hook after cloning, run once: `git config core.hooksPath .githooks`
- For a major release: `python tools/bump_version.py major` (`1.7 → 2.0`), or set a version directly: `python tools/bump_version.py set 1.5`

---

## Roadmap
- Database servers (PostgreSQL, MySQL); these need an extra driver package

## Third-party libraries
Chart.js (MIT) · jsPDF (MIT) · html2canvas (MIT) · PptxGenJS (MIT) · VS Code Codicons (CC BY 4.0 / MIT)

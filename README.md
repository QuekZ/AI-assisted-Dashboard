# AI-assisted Dashboard · Dashboard Studio

Modulares, lokales Reporting-Dashboard: Live-Kacheln (Widgets), frei konfigurierbare Reports per Drag & Drop, Datenanbindung über CSV, Google Sheets und JSON-APIs sowie Export als **PDF** und **PowerPoint**.

Die Demodaten stammen vom fiktiven Software-Shop **NordByte Software**.

![Stack](https://img.shields.io/badge/Frontend-HTML%20%7C%20CSS%20%7C%20JavaScript-4fc1ff) ![Backend](https://img.shields.io/badge/Backend-Python%203%20(stdlib)-6b0f16) ![Status](https://img.shields.io/badge/KI--Agenten-in%20Entwicklung-orange)

> 🚧 **In Entwicklung: KI-Agenten.** Geplant ist die Anbindung von KI-Agenten (lokale Modelle), z. B. für automatische Report-Zusammenfassungen, Fragen an die Daten in natürlicher Sprache und Vorschläge für Widgets. Das Dashboard selbst ist voll funktionsfähig.

---

## Schnellstart

```bash
python server.py          # öffnet http://127.0.0.1:8000 im Browser
```

Windows: Doppelklick auf `start.bat`. Benötigt wird nur **Python 3.9+**, es gibt keine weiteren Abhängigkeiten. Alle Frontend-Bibliotheken liegen lokal unter `static/vendor`, deshalb läuft die App auch offline.

| Seite | URL |
|---|---|
| Dashboard (Startseite) | `http://127.0.0.1:8000/` |
| Admin-Panel | `http://127.0.0.1:8000/admin.html` |

Demodaten neu erzeugen: `python tools/generate_demo.py`

---

## Funktionen

### Startseite (Viewer)
- **Report-Auswahl** in der Titelleiste, Widgets zeigen die Daten live
- **Zeitraum-Auswahl**: Schnellauswahl (7 Tage, 30 Tage, Monat, Quartal, Jahr, 12 Monate, Vorjahr) oder ein eigener Zeitraum per Kalender
- **Report-Filter**: ein Filter für den ganzen Report, z. B. nur ein Produkt. Er wirkt auf alle Widgets, deren Datenquelle die Spalte enthält
- **Live-Aktualisierung** im pro Report einstellbaren Intervall (pausierbar in der Statusleiste)
- **Daten hinzufügen**: Popup für einen Google-Sheets-Link, einen CSV-Link oder einen CSV-Upload (Drag & Drop) mit Vorschau
- **Export**: JSON (inkl. Datenquellen), PDF und PowerPoint
- Pro Widget: Daten als CSV, als PNG speichern, Vollbild

### Admin-Panel
- Reports **erstellen, umbenennen, duplizieren, löschen, importieren und exportieren**
- Widgets aus der Palette **per Drag & Drop** auf die Arbeitsfläche ziehen, verschieben und über die Ecke **in der Größe ziehen** (12-Spalten-Raster)
- Klick auf ein Widget öffnet links das **Eigenschaften-Panel**:
  - Typ, Titel und Datenquelle
  - Größe mit Presets
  - Dimension, Kennzahlen, Aggregation, Serien-Aufteilung, Datumsgruppierung, Sortierung und Limit
  - Spaltenauswahl, Widget-Filter, Zahlenformat
  - Design: Kachelstil, Palette, eigene Farbe, Legende
- Report-Einstellungen: Name, Beschreibung, Aktualisierungsintervall, Report-Filter
- **Rückgängig** (Strg+Z), **Speichern** (Strg+S), Duplizieren (Strg+D), Entf zum Löschen

### Widget-Typen
KPI (mit Trend ggü. Vorperiode und Zielwert) · Tacho · Balken · Balken horizontal · Linie · Fläche · Kreis · Ring · Polar · Radar · Streuung · Tabelle (Rohdaten oder Pivot mit Datenbalken) · Text (Markdown)

### Datenquellen
| Typ | Beschreibung |
|---|---|
| CSV-Upload | Datei wird lokal unter `data/uploads` gespeichert |
| CSV-Link | beliebige öffentlich erreichbare CSV-Datei |
| Google Sheets | normaler Freigabe-Link („Jeder mit dem Link“) oder „Im Web veröffentlichen“; das Blatt wird über `gid` gewählt |
| JSON-API | REST-Endpunkt, optional mit Pfad zur Liste (`data.items`) und Authorization-Header |

Trennzeichen (`;` `,` Tab), deutsches und englisches Zahlenformat sowie Datumsformate (`TT.MM.JJJJ`, ISO) werden automatisch erkannt. Externe Daten lädt der Python-Server, so gibt es keine CORS-Probleme. Er hält sie 30 Sekunden im Cache.

### Reports teilen
Reports werden als JSON gespeichert (`data/reports/*.json`). Der **Export** bündelt den Report mit seinen Datenquellen: Hochgeladene CSV-Dateien werden eingebettet, Links bleiben Links. So kann eine andere Person die Datei in ihre eigene lokale Installation **importieren**. Ein Beispiel liegt unter `beispiele/Beispiel_Alle_Widgets.report.json`.

---

## Architektur

```
server.py                 Python-HTTP-Server (stdlib): statische Dateien + REST-API
├─ /api/reports           GET, POST, PUT, DELETE · /export · /import
└─ /api/sources           GET, POST, DELETE · /{id}/data · /preview
static/
├─ index.html             Startseite (Viewer)
├─ admin.html             Admin-Panel (Editor)
├─ css/style.css          VS-Code-inspiriertes Dark Theme
└─ js/
   ├─ core.js             API-Client, UI-Helfer, Datenengine (Filter, Aggregation, Gruppierung)
   ├─ widgets.js          Widget-Registry + Feld-Schemas → Panel wird automatisch erzeugt
   ├─ sources.js          Dialoge für Datenquellen
   ├─ export.js           PDF (jsPDF + html2canvas), PowerPoint (PptxGenJS, native Charts)
   ├─ viewer.js           Logik der Startseite
   └─ admin.js            Editor: Drag & Drop, Resize, Eigenschaften, Undo
data/                     Reports, Quellen-Metadaten, Uploads
tools/generate_demo.py    Demodaten-Generator (NordByte Software)
```

**Modularität:** Ein neuer Widget-Typ ist ein Eintrag in `DS.widgets.TYPES` mit Feld-Schema und Defaults. Das Eigenschaften-Panel im Admin entsteht automatisch aus dem Schema.

### Report-Format (gekürzt)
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

## Roadmap
- Anbindung an KI-Agenten (lokale Modelle), z. B. für automatische Report-Zusammenfassungen und Fragen in natürlicher Sprache
- Weitere Konnektoren (Datenbanken, Excel)
- Benutzer und Rechte

## Lizenzen der Bibliotheken
Chart.js (MIT) · jsPDF (MIT) · html2canvas (MIT) · PptxGenJS (MIT) · VS Code Codicons (CC BY 4.0 / MIT)

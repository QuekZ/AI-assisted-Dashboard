"""
Erzeugt Demodaten für den fiktiven Software-Shop "NordByte Software"
sowie vier Beispiel-Reports.

    python tools/generate_demo.py          # Daten + Reports (überschreibt Demo-Dateien)

Erzeugt:
  data/uploads/demo_verkaeufe.csv        (Semikolon, deutsches Zahlen-/Datumsformat)
  data/uploads/demo_support.csv          (Komma, ISO-Datum – zeigt die Formaterkennung)
  data/uploads/demo_traffic.csv          (Semikolon)
  data/sources.json                      (Demo-Quellen werden ergänzt/aktualisiert)
  data/reports/*.json                    (4 Reports)
  beispiele/Beispiel_Alle_Widgets.report.json   (Export-Datei zum Importieren)
"""
from __future__ import annotations

import json
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import server  # noqa: E402

random.seed(42)
START, END = date(2025, 1, 1), date(2026, 12, 16)
DAYS = (END - START).days + 1

# --------------------------------------------------------------------------- #
# Stammdaten des fiktiven Shops
# --------------------------------------------------------------------------- #
PRODUCTS = {
    # Name: (Kategorie, Basispreis Einzelplatz €, Kostenquote, Gewicht, Ø Bewertung)
    "CodeNest IDE":          ("Entwicklung",   149.0, 0.18, 14, 4.6),
    "PixelForge Studio":     ("Kreativ",       239.0, 0.22, 11, 4.4),
    "SoundWave DAW":         ("Kreativ",       189.0, 0.24, 6, 4.1),
    "CloudVault Backup":     ("Sicherheit",     59.0, 0.30, 13, 4.3),
    "ShieldGuard Antivirus": ("Sicherheit",     39.0, 0.20, 16, 3.9),
    "TaskPilot Pro":         ("Produktivität",  79.0, 0.16, 12, 4.5),
    "OfficeFlow Suite":      ("Produktivität", 129.0, 0.21, 15, 4.0),
    "DataLens Analytics":    ("Business",      349.0, 0.26, 8, 4.2),
}
LICENSES = {  # Lizenztyp: (Preisfaktor pro Lizenz, Gewicht)
    "Einzelplatz": (1.00, 30), "Abo monatlich": (0.11, 22), "Abo jährlich": (0.85, 26),
    "Team": (0.90, 14), "Enterprise": (0.75, 8),
}
CHANNELS = {"Webshop": (0.03, 46), "App Store": (0.30, 18), "Partner": (0.20, 22), "Direktvertrieb": (0.08, 14)}
REGIONS = {"Nord": 20, "Süd": 24, "West": 22, "Ost": 13, "Österreich": 11, "Schweiz": 10}
CUSTOMERS = {"Privat": 46, "KMU": 30, "Enterprise": 10, "Bildung": 14}


def pick(d: dict):
    keys = list(d)
    weights = [v[-1] if isinstance(v, tuple) else v for v in d.values()]
    return random.choices(keys, weights)[0]


def season(day: date) -> float:
    m = day.month
    f = {1: 0.85, 2: 0.9, 3: 1.0, 4: 0.95, 5: 0.95, 6: 0.85, 7: 0.75, 8: 0.8, 9: 1.05, 10: 1.1, 11: 1.45, 12: 1.3}[m]
    if m == 11 and 24 <= day.day <= 30:   # Black Week
        f *= 1.8
    if day.weekday() >= 5:
        f *= 0.8
    return f


def de(x: float, decimals: int = 2) -> str:
    return f"{x:.{decimals}f}".replace(".", ",")


def write_csv(path: Path, header: list[str], rows: list[list], sep: str):
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(sep.join(header) + "\n")
        for r in rows:
            fh.write(sep.join(str(v) for v in r) + "\n")


# --------------------------------------------------------------------------- #
# 1) Verkäufe
# --------------------------------------------------------------------------- #
def gen_sales() -> list[list]:
    rows, oid = [], 10000
    for i in range(DAYS):
        day = START + timedelta(days=i)
        growth = 1 + 0.55 * (i / DAYS)
        n = max(0, round(random.gauss(5.2 * growth * season(day), 1.6)))
        for _ in range(n):
            oid += 1
            prod = pick(PRODUCTS)
            cat, base, cost_q, _, rating = PRODUCTS[prod]
            cust = pick(CUSTOMERS)
            lic = pick(LICENSES)
            if cust == "Privat":
                lic = random.choice(["Einzelplatz", "Abo monatlich", "Abo jährlich"])
                qty = 1 if random.random() < 0.9 else 2
            elif cust == "KMU":
                qty = random.randint(2, 25)
                lic = lic if lic != "Einzelplatz" else "Team"
            elif cust == "Enterprise":
                qty = random.randint(25, 400)
                lic = "Enterprise"
            else:  # Bildung
                qty = random.randint(10, 150)
                lic = random.choice(["Team", "Abo jährlich"])
            channel = pick(CHANNELS)
            if cust == "Enterprise":
                channel = random.choice(["Direktvertrieb", "Partner"])
            price = round(base * LICENSES[lic][0], 2)
            discount = 0
            if qty >= 10: discount = 10
            if qty >= 50: discount = 20
            if qty >= 200: discount = 30
            if cust == "Bildung": discount = max(discount, 40)
            if day.month == 11 and 24 <= day.day <= 30 and cust == "Privat": discount = 25
            revenue = round(qty * price * (1 - discount / 100), 2)
            cost = round(revenue * (cost_q + CHANNELS[channel][0]), 2)
            stars = max(1, min(5, round(random.gauss(rating, 0.8))))
            rows.append([f"NB-{oid}", day.strftime("%d.%m.%Y"), prod, cat, lic, channel, pick(REGIONS), cust,
                         qty, de(price), discount, de(revenue), de(cost), de(revenue - cost), stars])
    rows.reverse()                    # neueste Bestellungen zuerst
    return rows


# --------------------------------------------------------------------------- #
# 2) Support-Tickets
# --------------------------------------------------------------------------- #
def gen_support() -> list[list]:
    rows, tid = [], 5000
    topics = {"Installation": 22, "Lizenz & Aktivierung": 26, "Fehler / Bug": 24, "Abrechnung": 12, "Feature-Wunsch": 9, "Datenwiederherstellung": 7}
    prio = {"Niedrig": 35, "Mittel": 40, "Hoch": 19, "Kritisch": 6}
    channels = {"E-Mail": 45, "Chat": 33, "Telefon": 22}
    bug_bias = {"SoundWave DAW": 1.6, "ShieldGuard Antivirus": 1.3, "OfficeFlow Suite": 1.2}
    for i in range(DAYS):
        day = START + timedelta(days=i)
        n = max(0, round(random.gauss(2.6 * (1 + 0.3 * i / DAYS) * (0.6 if day.weekday() >= 5 else 1), 1.1)))
        for _ in range(n):
            tid += 1
            prod = pick(PRODUCTS)
            topic = pick(topics)
            if topic == "Fehler / Bug" and random.random() > 1 / bug_bias.get(prod, 1):
                topic = "Fehler / Bug"
            p = pick(prio)
            ch = pick(channels)
            hours = {"Niedrig": 30, "Mittel": 16, "Hoch": 6, "Kritisch": 2.5}[p] * random.uniform(0.3, 2.2)
            hours *= 0.75 if ch == "Telefon" else 1.0
            hours *= max(0.55, 1 - 0.35 * i / DAYS)          # Support wird über die Zeit schneller
            sat = max(1, min(5, round(random.gauss(4.6 - hours / 25 - (0.5 if topic == "Fehler / Bug" else 0), 0.7))))
            age = (END - day).days
            status = "Gelöst" if age > 6 else random.choice(["Offen", "In Bearbeitung", "Gelöst", "Gelöst"])
            first = round(min(hours, random.uniform(0.1, 4) * (0.5 if ch == "Chat" else 1)), 2)
            rows.append([f"T-{tid}", day.isoformat(), prod, PRODUCTS[prod][0], topic, p, ch, status, pick(REGIONS),
                         f"{first:.2f}", f"{hours:.1f}" if status == "Gelöst" else "", sat if status == "Gelöst" else ""])
    rows.reverse()
    return rows


# --------------------------------------------------------------------------- #
# 3) Website & Marketing
# --------------------------------------------------------------------------- #
def gen_traffic() -> list[list]:
    rows = []
    src = {  # Kanal: (Basis-Besucher/Tag, Conversion %, Kosten pro Besuch €)
        "Organisch": (1400, 1.6, 0.0), "Google Ads": (650, 2.9, 0.85), "Social Media": (520, 1.1, 0.45),
        "Newsletter": (210, 4.2, 0.06), "Affiliate": (300, 2.4, 0.55),
    }
    for i in range(DAYS):
        day = START + timedelta(days=i)
        growth = 1 + 0.7 * (i / DAYS)
        weekly = 1 + 0.12 * math.sin(i / 7 * 2 * math.pi)
        for ch, (base, conv, cpc) in src.items():
            boost = 2.2 if ch in ("Google Ads", "Social Media") and day.month == 11 and day.day >= 20 else 1
            visitors = max(10, round(random.gauss(base * growth * season(day) * weekly * boost, base * 0.12)))
            sessions = round(visitors * random.uniform(1.15, 1.45))
            c = max(0.2, random.gauss(conv, conv * 0.18))
            orders = round(visitors * c / 100)
            spend = round(visitors * cpc * random.uniform(0.85, 1.15), 2)
            bounce = max(15, min(85, random.gauss({"Organisch": 42, "Google Ads": 48, "Social Media": 63, "Newsletter": 30, "Affiliate": 51}[ch], 5)))
            rows.append([day.isoformat(), ch, visitors, sessions, orders, de(orders / visitors * 100, 2), de(spend), de(bounce, 1)])
    return rows


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #
_wid = 0


def W(type_, title, w, h, source="", style=None, filters=None, **options):
    global _wid
    _wid += 1
    st = {"variant": "default", "palette": "studio", "showLegend": True, "showGrid": True}
    st.update(style or {})
    return {"id": f"w{_wid:03d}", "type": type_, "title": title, "w": w, "h": h, "source": source,
            "options": options, "filters": filters or [], "style": st}


S, T, M = "src_demo_sales", "src_demo_support", "src_demo_traffic"
RED_ACCENT = {"variant": "accent", "accentBar": True, "color": "#b02a35"}
BLUE_BAR = {"accentBar": True, "color": "#4fc1ff"}


def report_all_widgets() -> dict:
    return {
        "id": "beispiel-alle-widgets", "name": "Beispiel – Alle Widget-Typen",
        "description": "NordByte Software · zeigt jeden verfügbaren Widget- und Diagrammtyp",
        "settings": {"refreshSeconds": 60},
        "filters": [{"id": "f1", "column": "Produkt", "label": "Produkt"}, {"id": "f2", "column": "Region", "label": "Region"},
                    {"id": "f3", "column": "Kanal", "label": "Kanal"}],
        "widgets": [
            W("text", "", 6, 2, content="## NordByte Software – Beispiel-Report\nDieser Report enthält **jeden Widget-Typ** einmal: KPI, Tacho, Balken, Linie, Fläche, Kreis, Ring, Polar, Radar, Streuung, Tabellen und Text.\n- Oben über die **Report-Filter** z. B. nur ein Produkt anzeigen\n- Export als `JSON`, `PDF` und `PowerPoint` über die Titelleiste", style={"variant": "flat"}),
            W("kpi", "Umsatz gesamt", 3, 2, S, style=RED_ACCENT, measure="Umsatz", agg="sum", format="currency", decimals=0, trendColumn="Datum", trendGroup="month"),
            W("kpi", "Gewinn", 3, 2, S, style=BLUE_BAR, measure="Gewinn", agg="sum", format="currency", decimals=0, trendColumn="Datum", trendGroup="month"),
            W("kpi", "Bestellungen", 3, 2, S, measure="", agg="count", format="number", subtitle="Anzahl Aufträge", trendColumn="Datum", trendGroup="month"),
            W("kpi", "Ø Warenkorb", 3, 2, S, measure="Umsatz", agg="avg", format="currency", decimals=2),
            W("kpi", "Verkaufte Lizenzen", 3, 2, S, style={"color": "#4ec9b0"}, measure="Lizenzen", agg="sum", format="number", target=200000, subtitle="Ziel: 200.000 Lizenzen"),
            W("kpi", "Ø Rabatt", 3, 2, S, measure="Rabatt %", agg="avg", format="percent", decimals=1),
            W("line", "Umsatz pro Monat", 8, 4, S, dimension="Datum", dateGroup="month", measures=["Umsatz", "Gewinn"], agg="sum", format="currency", smooth=True, points=True),
            W("gauge", "Ø Kundenbewertung", 4, 4, S, measure="Bewertung", agg="avg", min=1, max=5, format="number", decimals=2),
            W("bar", "Umsatz nach Produkt", 6, 4, S, dimension="Produkt", measures=["Umsatz"], agg="sum", sort="value-desc", format="currency"),
            W("hbar", "Top 5 Produkte nach Gewinn", 6, 4, S, style={"palette": "rot"}, dimension="Produkt", measures=["Gewinn"], agg="sum", sort="value-desc", limit=5, format="currency"),
            W("area", "Umsatz pro Quartal nach Kategorie", 8, 4, S, dimension="Datum", dateGroup="quarter", measures=["Umsatz"], seriesBy="Kategorie", agg="sum", stacked=True, smooth=True, format="currency"),
            W("pie", "Umsatz nach Vertriebskanal", 4, 4, S, dimension="Kanal", measure="Umsatz", agg="sum", sort="value-desc", format="currency"),
            W("doughnut", "Bestellungen nach Kundentyp", 4, 4, S, dimension="Kundentyp", measure="", agg="count", sort="value-desc"),
            W("polar", "Lizenzen nach Lizenztyp", 4, 4, S, style={"palette": "kontrast"}, dimension="Lizenztyp", measure="Lizenzen", agg="sum", sort="value-desc", format="number"),
            W("radar", "Umsatz je Region & Kundentyp", 4, 4, S, dimension="Region", measures=["Umsatz"], seriesBy="Kundentyp", agg="sum", format="currency"),
            W("scatter", "Marketingkosten vs. Bestellungen (pro Tag)", 6, 4, M, xColumn="Marketingkosten", yColumn="Bestellungen", seriesBy="Kanal", limit=1500),
            W("table", "Kennzahlen je Produkt (Pivot)", 6, 4, S, mode="grouped", dimension="Produkt", measures=["Umsatz", "Gewinn", "Lizenzen"], agg="sum", sort="value-desc", format="number", decimals=0, dataBars=True),
            W("table", "Letzte Bestellungen", 12, 4, S, mode="raw", columns=["Bestell-ID", "Datum", "Produkt", "Lizenztyp", "Kanal", "Region", "Kundentyp", "Lizenzen", "Umsatz", "Gewinn"], limit=50, decimals=2),
        ],
    }


def report_sales() -> dict:
    return {
        "id": "vertrieb-management", "name": "Vertrieb – Management-Übersicht",
        "description": "Umsatz, Gewinn und Lizenzen von NordByte Software",
        "settings": {"refreshSeconds": 60},
        "filters": [{"id": "f1", "column": "Produkt", "label": "Produkt"}, {"id": "f2", "column": "Kategorie", "label": "Kategorie"},
                    {"id": "f3", "column": "Region", "label": "Region"}, {"id": "f4", "column": "Kundentyp", "label": "Kundentyp"}],
        "widgets": [
            W("kpi", "Umsatz 2026", 3, 2, S, style=RED_ACCENT, filters=[{"column": "Datum", "op": ">=", "value": "2026-01-01"}], measure="Umsatz", agg="sum", format="currency", decimals=0, trendColumn="Datum", trendGroup="month", target=9000000),
            W("kpi", "Gewinn 2026", 3, 2, S, style=BLUE_BAR, filters=[{"column": "Datum", "op": ">=", "value": "2026-01-01"}], measure="Gewinn", agg="sum", format="currency", decimals=0, trendColumn="Datum", trendGroup="month"),
            W("kpi", "Aufträge 2026", 3, 2, S, filters=[{"column": "Datum", "op": ">=", "value": "2026-01-01"}], measure="", agg="count", trendColumn="Datum", trendGroup="month"),
            W("kpi", "Enterprise-Umsatz (gesamt)", 3, 2, S, style={"color": "#4ec9b0"}, filters=[{"column": "Kundentyp", "op": "=", "value": "Enterprise"}], measure="Umsatz", agg="sum", format="compact", prefix="€ "),
            W("bar", "Monatsumsatz nach Kategorie", 8, 4, S, dimension="Datum", dateGroup="month", measures=["Umsatz"], seriesBy="Kategorie", agg="sum", stacked=True, format="currency"),
            W("doughnut", "Umsatzanteil Kategorie", 4, 4, S, dimension="Kategorie", measure="Umsatz", agg="sum", sort="value-desc", format="currency"),
            W("hbar", "Umsatz nach Region", 4, 4, S, dimension="Region", measures=["Umsatz"], agg="sum", sort="value-desc", format="currency"),
            W("bar", "Jahresvergleich Umsatz", 4, 4, S, dimension="Datum", dateGroup="year", measures=["Umsatz", "Gewinn"], agg="sum", format="currency", ignorePeriod=True),
            W("pie", "Lizenzmodell", 4, 4, S, dimension="Lizenztyp", measure="Umsatz", agg="sum", sort="value-desc", format="currency"),
            W("table", "Produkt-Performance", 12, 5, S, mode="grouped", dimension="Produkt", measures=["Umsatz", "Gewinn", "Lizenzen", "Bewertung"], agg="sum", sort="value-desc", format="number", decimals=0, dataBars=True),
        ],
    }


def report_support() -> dict:
    return {
        "id": "support-kundenzufriedenheit", "name": "Support & Kundenzufriedenheit",
        "description": "Ticketaufkommen, Lösungszeiten und Zufriedenheit im NordByte-Support",
        "settings": {"refreshSeconds": 30},
        "filters": [{"id": "f1", "column": "Produkt", "label": "Produkt"}, {"id": "f2", "column": "Priorität", "label": "Priorität"},
                    {"id": "f3", "column": "Kanal", "label": "Kanal"}],
        "widgets": [
            W("kpi", "Tickets gesamt", 3, 2, T, style=RED_ACCENT, measure="", agg="count", trendColumn="Datum", trendGroup="month"),
            W("kpi", "Offene Tickets", 3, 2, T, style={"color": "#b02a35"}, filters=[{"column": "Status", "op": "!=", "value": "Gelöst"}], measure="", agg="count", subtitle="Offen + In Bearbeitung"),
            W("kpi", "Ø Lösungszeit", 3, 2, T, style=BLUE_BAR, measure="Lösungszeit Std", agg="avg", decimals=1, suffix=" h", trendColumn="Datum", trendGroup="quarter"),
            W("gauge", "Ø Zufriedenheit", 3, 4, T, measure="Zufriedenheit", agg="avg", min=1, max=5, decimals=2),
            W("kpi", "Ø Erstreaktion", 3, 2, T, measure="Erstreaktion Std", agg="avg", decimals=2, suffix=" h"),
            W("kpi", "Kritische Tickets", 3, 2, T, filters=[{"column": "Priorität", "op": "=", "value": "Kritisch"}], measure="", agg="count"),
            W("kpi", "Anteil Chat", 3, 2, T, filters=[{"column": "Kanal", "op": "=", "value": "Chat"}], measure="", agg="count", suffix=" Tickets"),
            W("area", "Tickets pro Monat nach Priorität", 8, 4, T, dimension="Datum", dateGroup="month", measures=[], seriesBy="Priorität", agg="count", stacked=True, smooth=True),
            W("hbar", "Tickets nach Thema", 4, 4, T, dimension="Thema", measures=[], agg="count", sort="value-desc"),
            W("bar", "Ø Lösungszeit je Produkt (h)", 6, 4, T, style={"palette": "rot"}, dimension="Produkt", measures=["Lösungszeit Std"], agg="avg", sort="value-desc", decimals=1),
            W("radar", "Zufriedenheit je Kanal", 3, 4, T, dimension="Thema", measures=["Zufriedenheit"], seriesBy="Kanal", agg="avg", decimals=2),
            W("polar", "Status", 3, 4, T, dimension="Status", measure="", agg="count"),
            W("table", "Neueste Tickets", 12, 4, T, mode="raw", columns=["Ticket-ID", "Datum", "Produkt", "Thema", "Priorität", "Kanal", "Status", "Lösungszeit Std", "Zufriedenheit"], limit=40),
        ],
    }


def report_marketing() -> dict:
    return {
        "id": "marketing-website", "name": "Marketing & Website",
        "description": "Besucher, Conversion und Kampagnenkosten je Kanal",
        "settings": {"refreshSeconds": 300},
        "filters": [{"id": "f1", "column": "Kanal", "label": "Kanal"}],
        "widgets": [
            W("kpi", "Besucher", 3, 2, M, style=RED_ACCENT, measure="Besucher", agg="sum", format="compact", trendColumn="Datum", trendGroup="month"),
            W("kpi", "Bestellungen über Website", 3, 2, M, style=BLUE_BAR, measure="Bestellungen", agg="sum", trendColumn="Datum", trendGroup="month"),
            W("kpi", "Ø Conversion-Rate", 3, 2, M, measure="Conversion %", agg="avg", format="percent", decimals=2),
            W("kpi", "Marketingkosten", 3, 2, M, measure="Marketingkosten", agg="sum", format="currency", decimals=0, trendColumn="Datum", trendGroup="month"),
            W("line", "Besucher pro Monat je Kanal", 8, 4, M, dimension="Datum", dateGroup="month", measures=["Besucher"], seriesBy="Kanal", agg="sum", smooth=True, points=False, format="compact"),
            W("doughnut", "Traffic-Mix", 4, 4, M, dimension="Kanal", measure="Besucher", agg="sum", sort="value-desc"),
            W("scatter", "Kosten vs. Bestellungen", 6, 4, M, xColumn="Marketingkosten", yColumn="Bestellungen", seriesBy="Kanal", limit=2000),
            W("bar", "Ø Absprungrate je Kanal (%)", 6, 4, M, style={"palette": "blau"}, dimension="Kanal", measures=["Absprungrate %"], agg="avg", sort="value-asc", decimals=1, format="percent"),
            W("table", "Kanal-Effizienz", 12, 4, M, mode="grouped", dimension="Kanal", measures=["Besucher", "Bestellungen", "Marketingkosten"], agg="sum", sort="value-desc", decimals=0, dataBars=True),
        ],
    }


# --------------------------------------------------------------------------- #
def main():
    server.ensure_dirs()
    up = server.UPLOADS_DIR

    write_csv(up / "demo_verkaeufe.csv",
              ["Bestell-ID", "Datum", "Produkt", "Kategorie", "Lizenztyp", "Kanal", "Region", "Kundentyp",
               "Lizenzen", "Listenpreis", "Rabatt %", "Umsatz", "Kosten", "Gewinn", "Bewertung"], gen_sales(), ";")
    write_csv(up / "demo_support.csv",
              ["Ticket-ID", "Datum", "Produkt", "Kategorie", "Thema", "Priorität", "Kanal", "Status", "Region",
               "Erstreaktion Std", "Lösungszeit Std", "Zufriedenheit"], gen_support(), ",")
    write_csv(up / "demo_traffic.csv",
              ["Datum", "Kanal", "Besucher", "Sitzungen", "Bestellungen", "Conversion %", "Marketingkosten", "Absprungrate %"],
              gen_traffic(), ";")

    demo = [
        (S, "NordByte – Verkäufe", "demo_verkaeufe.csv"),
        (T, "NordByte – Support-Tickets", "demo_support.csv"),
        (M, "NordByte – Website & Marketing", "demo_traffic.csv"),
    ]
    sources = [s for s in server.load_sources() if s["id"] not in {d[0] for d in demo}]
    for sid, name, fn in demo:
        parsed = server.parse_csv_text((up / fn).read_text(encoding="utf-8"))
        sources.append({"id": sid, "name": name, "type": "upload", "file": fn, "originalName": fn,
                        "created": server.now_iso(), "columns": parsed["columns"], "rowCount": len(parsed["rows"])})
        print(f"  {name}: {len(parsed['rows'])} Zeilen, Spalten: " + ", ".join(f"{c['name']}({c['type']})" for c in parsed["columns"]))
    server.save_sources(sources)

    for rep in (report_all_widgets(), report_sales(), report_support(), report_marketing()):
        server.save_report(rep, rep["id"])
        print(f"  Report: {rep['name']} ({len(rep['widgets'])} Widgets)")

    out = ROOT / "beispiele"
    out.mkdir(exist_ok=True)
    bundle = server.export_bundle("beispiel-alle-widgets")
    (out / "Beispiel_Alle_Widgets.report.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    print("  Export-Beispiel: beispiele/Beispiel_Alle_Widgets.report.json")


if __name__ == "__main__":
    main()

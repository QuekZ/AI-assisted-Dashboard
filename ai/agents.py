"""
Die drei KI-Agenten
===================

* ecommerce – E-Commerce-Analyse (Umsatz, Marge, Produkte, Kanäle, Kunden)
* ux        – UX-/Customer-Experience-Analyse (Traffic, Conversion, Absprung, Support, Zufriedenheit)
* builder   – baut aus einer Beschreibung in natürlicher Sprache einen neuen Report mit Widgets

Die Analyse-Agenten arbeiten als Tool-Loop: Das Modell bekommt ein vorab
berechnetes Briefing und darf die Daten über Tools (siehe datatools.py) selbst
weiter abfragen, bevor es antwortet. Der Report-Builder erzeugt strukturiertes
JSON (JSON-Schema über Ollamas "format"), das gegen die echten Spalten und
Widget-Typen geprüft, repariert und bei Bedarf vom Modell selbst korrigiert wird.

Alle Agenten melden ihren Fortschritt über emit(event: dict) – der Server
streamt diese Ereignisse als NDJSON an den Browser.
"""

from __future__ import annotations

import json
import re
import secrets

from . import datatools as dt
from . import memory
from .llm import LLMError, chat, model_info, parse_json_loose


class Cancelled(Exception):
    """Der Browser hat die Verbindung getrennt (Stopp-Knopf)."""


# --------------------------------------------------------------------------- #
# Agenten-Definitionen
# --------------------------------------------------------------------------- #
WORKFLOW = """
Arbeitsweise:
1. Lies das vorab berechnete Briefing.
2. Prüfe gezielt 2–5 Hypothesen mit den Tools (z. B. Aufschlüsselungen, Periodenvergleiche, Korrelationen).
3. Schreibe danach deine Antwort. Rufe dann keine Tools mehr auf.
""".strip()

RULES = """
Regeln:
- Nenne ausschließlich Zahlen, die im Briefing oder in Tool-Ergebnissen stehen. Erfinde nichts.
- Verwende exakt die Spaltennamen und Quellen-IDs aus dem Datenkatalog.
- Formatiere Geldbeträge als z. B. 1,23 Mio. € bzw. 45.300 €, Prozentwerte mit einer Nachkommastelle.
- Kennzeichne Vermutungen ausdrücklich als Hypothese.
- Antworte auf Deutsch in Markdown (## Überschriften, - Aufzählungen, **fett**). Keine Tabellen mit mehr als 6 Zeilen.
""".strip()

AGENTS = {
    "ecommerce": {
        "name": "E-Commerce-Analyse",
        "icon": "graph",
        "description": "Analysiert Umsatz, Gewinn und Marge, Produkte, Kanäle, Regionen, Kundentypen und Rabatte.",
        "keywords": ["umsatz", "revenue", "sales", "gewinn", "profit", "bestell", "order", "rabatt", "discount",
                     "lizenz", "kosten", "preis", "marge", "produkt", "kanal", "region", "kunde"],
        "system": """Du bist ein erfahrener E-Commerce- und Vertriebsanalyst.
Du analysierst Umsatz, Gewinn und Marge, Bestellungen, Warenkorb/Lizenzen, Rabatte, Produkte und Kategorien,
Vertriebskanäle, Regionen und Kundentypen. Du findest Wachstumstreiber, Verlustbringer und Ausreißer
und leitest konkrete, priorisierte Maßnahmen ab.

Gliedere deine Antwort so:
## Kurzfazit
(2–3 Sätze)
## Wichtigste Erkenntnisse
(3–6 Punkte, jeder mit konkreten Zahlen)
## Auffälligkeiten & Risiken
## Empfehlungen
(3–5 priorisierte Maßnahmen mit erwarteter Wirkung)""",
        "suggestions": [
            "Gesamtanalyse: Wie entwickeln sich Umsatz und Gewinn, was sind die Treiber?",
            "Welche Produkte und Kanäle haben die beste und schlechteste Marge?",
            "Wie wirken sich Rabatte auf Umsatz und Gewinn aus?",
            "Vergleiche den letzten Monat mit Vormonat und Vorjahr – was hat sich verändert?",
        ],
        "default": "Erstelle eine Gesamtanalyse der E-Commerce-Performance mit den wichtigsten Erkenntnissen und Empfehlungen.",
    },
    "ux": {
        "name": "UX-Analyse",
        "icon": "person",
        "description": "Bewertet das Kundenerlebnis: Traffic, Conversion, Absprungrate, Support-Themen, Lösungszeiten und Zufriedenheit.",
        "keywords": ["conversion", "absprung", "bounce", "zufriedenheit", "satisfaction", "sitzung", "session",
                     "besucher", "visitor", "loesungszeit", "erstreaktion", "ticket", "thema", "prioritaet",
                     "bewertung", "rating", "status", "kanal"],
        "system": """Du bist ein UX- und Customer-Experience-Analyst.
Du bewertest das Nutzererlebnis entlang der Customer Journey: Akquise (Traffic, Kanäle) → Website-Erlebnis
(Sitzungen, Absprungrate) → Kauf (Conversion, Bestellungen) → Nutzung & Support (Tickets, Themen, Erstreaktion,
Lösungszeit, Zufriedenheit, Produktbewertungen). Du findest Reibungspunkte und schlägst testbare Verbesserungen vor.

Gliedere deine Antwort so:
## Kurzfazit
(2–3 Sätze)
## UX-Kennzahlen im Überblick
(die wichtigsten Werte mit Einordnung)
## Reibungspunkte entlang der Customer Journey
## Hypothesen
(klar als Hypothesen formuliert)
## Empfehlungen & Experimente
(3–5 Maßnahmen bzw. A/B-Tests, jeweils mit Messgröße für den Erfolg)""",
        "suggestions": [
            "Gesamtanalyse des Kundenerlebnisses: Wo verlieren wir Nutzer?",
            "Welche Kanäle bringen Besucher mit hoher Absprungrate und schwacher Conversion?",
            "Welche Support-Themen drücken die Zufriedenheit am stärksten?",
            "Hängen Absprungrate und Conversion zusammen?",
        ],
        "default": "Erstelle eine UX-Gesamtanalyse entlang der Customer Journey mit Reibungspunkten und Empfehlungen.",
    },
    "builder": {
        "name": "Report-Builder",
        "icon": "wand",
        "description": "Baut aus deiner Beschreibung einen neuen Report mit passenden Widgets – oder erweitert den aktuellen.",
        "suggestions": [
            "Management-Übersicht Vertrieb: KPIs für Umsatz, Gewinn und Lizenzen, Umsatzverlauf pro Monat, Umsatz nach Produkt und Region",
            "Marketing-Report: Besucher und Conversion je Kanal, Absprungrate im Zeitverlauf, Marketingkosten pro Kanal",
            "Support-Qualität: offene Tickets, Ø Lösungszeit, Zufriedenheit nach Thema und Produkt",
            "Rabatt-Analyse: Ø Rabatt nach Kanal und Kundentyp, Zusammenhang Rabatt und Gewinn",
        ],
    },
}

MEMORY_AGENTS = ("ecommerce", "ux")     # Agenten mit Gedächtnis-Datei
MAX_STEPS = 6
MAX_TOOL_CALLS = 10


def public_agents() -> list[dict]:
    return [{"id": k, **{f: v[f] for f in ("name", "icon", "description", "suggestions")}} for k, v in AGENTS.items()]


def _clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return text.strip()


def _model(settings: dict) -> tuple[str, dict | None]:
    model = settings.get("model") or ""
    if not model:
        raise LLMError("Kein Modell gewählt. Bitte in den KI-Einstellungen ein lokales Modell auswählen.")
    return model, model_info(settings["url"], model)


# --------------------------------------------------------------------------- #
# Gemeinsamer Tool-Loop
# --------------------------------------------------------------------------- #
def _tool_loop(messages: list[dict], ctx: dt.DataContext, settings: dict, model: str, use_tools: bool,
               evidence: list, emit, require_tools: bool = True) -> tuple[str, int]:
    """Modell darf Tools aufrufen, bis es antwortet. Liefert (Antwort, Anzahl Tool-Aufrufe)."""
    schemas = dt.tool_schemas(list(dt.TOOLS)) if use_tools else None
    seen: dict[str, dict] = {}
    calls = 0
    nudged = not require_tools
    final = ""

    for step in range(MAX_STEPS):
        last = step == MAX_STEPS - 1 or calls >= MAX_TOOL_CALLS
        if last and use_tools:
            messages.append({"role": "user", "content": "Genug recherchiert. Schreibe jetzt deine vollständige Antwort ohne weitere Tool-Aufrufe."})
        emit({"type": "status", "text": "Modell schreibt die Antwort …" if last else f"Modell plant den nächsten Schritt ({step + 1}/{MAX_STEPS}) …"})
        res = chat(settings["url"], model, messages, tools=None if last else schemas, think=settings.get("think", False),
                   temperature=settings.get("temperature", 0.2), on_token=lambda t: emit({"type": "token", "text": t}))
        if res["tool_calls"] and not last:
            emit({"type": "reset"})
            messages.append({"role": "assistant", "content": res["content"], "tool_calls": res["tool_calls"]})
            for call in res["tool_calls"]:
                fn = call.get("function", {})
                name, args = fn.get("name", ""), fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
                calls += 1
                emit({"type": "tool", "name": name, "args": args})
                if key in seen:
                    result = {**seen[key], "hinweis": "Diese Abfrage wurde bereits ausgeführt – nutze das Ergebnis oder frage etwas anderes."}
                else:
                    result = dt.run_tool(ctx, name, args)
                    seen[key] = result
                emit({"type": "tool_result", "name": name, "result": result})
                evidence.append(result)
                messages.append({"role": "tool", "tool_name": name,
                                 "content": json.dumps(result, ensure_ascii=False, default=str)[:6000]})
            continue
        final = _clean(res["content"])
        if final and use_tools and calls == 0 and not nudged and not last:
            # Kleine Modelle antworten gern sofort – einmal zur Prüfung mit Tools zurückschicken
            nudged, final = True, ""
            emit({"type": "reset"})
            emit({"type": "status", "text": "Antwort ohne Prüfung – Modell wird gebeten, erst Daten abzufragen …"})
            messages.append({"role": "user", "content": (
                "Antworte noch nicht. Prüfe zuerst mindestens zwei konkrete Punkte mit den Tools "
                "(z. B. compare_periods mit breakdown, query_data für eine Dimension aus dem Katalog, die im Briefing fehlt, "
                "oder correlate). Danach schreibst du die Antwort.")})
            continue
        if final:
            break
        messages.append({"role": "user", "content": "Bitte schreibe jetzt deine Antwort im verlangten Format."})

    if not final:
        raise LLMError("Das Modell hat keine Antwort geliefert. Ein anderes Modell in den Einstellungen probieren?")
    return final, calls


# --------------------------------------------------------------------------- #
# Analyse-Agenten (mit Gedächtnis)
# --------------------------------------------------------------------------- #
MEMORY_RULES = """
Gedächtnis:
- Du bekommst Notizen des Nutzers und deine früheren Analysen. Nutze sie als Hintergrund.
- Füge vor den Empfehlungen einen kurzen Abschnitt „## Veränderung seit der letzten Analyse“ ein, wenn eine frühere
  Analyse zum selben Report vorliegt: Was hat sich verändert, welche frühere Empfehlung oder Auffälligkeit gilt noch?
- Aktuelle Zahlen nur aus Briefing und Tools. Zahlen aus früheren Analysen ausdrücklich als früheren Stand kennzeichnen.
""".strip()


def run_analysis(agent_id: str, question: str, ctx: dt.DataContext, settings: dict, emit, *,
                 use_memory: bool = True, save_memory: bool = True) -> str:
    spec = AGENTS[agent_id]
    model, info = _model(settings)
    use_tools = info is None or info["tools"]
    mem = memory.for_prompt(agent_id) if use_memory else ""
    emit({"type": "start", "agent": agent_id, "model": model, "tools": use_tools,
          "sources": [s["name"] for s in ctx.sources], "filters": ctx.filter_text()})
    if not use_tools:
        emit({"type": "status", "text": f"{model} unterstützt keine Tools – Analyse nur auf Basis des Briefings."})
    if mem:
        emit({"type": "memory_used", "text": mem})

    emit({"type": "status", "text": "Berechne Kennzahlen-Briefing …"})
    brief = dt.briefing(ctx, spec["keywords"])
    emit({"type": "briefing", "text": brief})

    system = (f"{spec['system']}\n\n{WORKFLOW + chr(10) * 2 if use_tools else ''}{RULES}"
              f"{chr(10) * 2 + MEMORY_RULES if mem else ''}\n\n"
              f"Heute ist der {dt.today_iso()}.\n\nDatenkatalog (Quellen-ID, Spalten [Typ] und Werte):\n{ctx.catalog()}")
    report_name = (ctx.report or {}).get("name", "")
    user = (f"Auftrag: {question.strip() or spec['default']}\n\n"
            + (f"Report: {report_name}\n\n" if report_name else "")
            + (f"Aktive Dashboard-Filter (bereits auf alle Daten angewendet): {ctx.filter_text()}\n\n" if ctx.filter_text() else "")
            + (f"Gedächtnis:\n{mem}\n\n" if mem else "")
            + f"Briefing (bereits berechnet):\n{brief}")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    evidence: list = [brief]
    final, calls = _tool_loop(messages, ctx, settings, model, use_tools, evidence, emit)

    check = dt.fact_check(final, evidence, remembered=mem)
    emit({"type": "final", "markdown": final, "toolCalls": calls, "factcheck": check})
    if save_memory:
        mi = memory.remember(agent_id, spec["name"], final, question=question, report=report_name,
                             filters=ctx.filter_text(), model=model)
        emit({"type": "memory", "entries": mi["entries"], "last": mi["last"]})
    return final


# --------------------------------------------------------------------------- #
# Widget-Erklärer: Fragen zu einem einzelnen Widget
# --------------------------------------------------------------------------- #
WIDGET_SYSTEM = """Du bist ein Datenanalyst und erklärst einem Nutzer ein einzelnes Widget (Diagramm, KPI oder Tabelle)
aus seinem Dashboard. Du bekommst die Definition des Widgets und genau die Werte, die der Nutzer gerade sieht.

So antwortest du:
- Beantworte die Frage direkt und konkret, mit den Zahlen aus dem Widget. Kurz: meist 3–8 Sätze oder Aufzählungspunkte.
- Wenn nach dem „Warum“ gefragt wird oder die Werte allein nicht reichen, frage die Daten mit den Tools ab
  (z. B. Aufschlüsselung nach einer weiteren Dimension, Periodenvergleich). Übernimm dabei die Widget-Filter.
- Bei „Was zeigt das?“: erkläre, was gemessen wird, wie man es liest, die auffälligsten Werte und eine Einordnung.
- Vermutungen ausdrücklich als Hypothese kennzeichnen.
""".strip()

WIDGET_SUGGESTIONS = [
    "Was zeigt dieses Widget und was fällt auf?",
    "Warum ist der höchste Wert so hoch?",
    "Wie hat sich das im Vergleich zum Vormonat entwickelt?",
    "Welche Maßnahmen leitest du daraus ab?",
]


WIDGET_LABELS = {"kpi": "KPI-Kachel", "gauge": "Tacho", "bar": "Balkendiagramm", "hbar": "horizontales Balkendiagramm",
                 "line": "Liniendiagramm", "area": "Flächendiagramm", "pie": "Kreisdiagramm", "doughnut": "Ringdiagramm",
                 "polar": "Polardiagramm", "radar": "Netzdiagramm", "scatter": "Streudiagramm", "table": "Tabelle",
                 "text": "Textfeld"}


def _shown_data(shown) -> tuple[str, list]:
    """Die angezeigten Widget-Werte kompakt als Text + Zahlen für den Faktencheck."""
    if not isinstance(shown, dict) or not shown:
        return "(keine Werte übermittelt)", []
    lines, evidence = [], []
    if "labels" in shown and "series" in shown and shown["labels"] != ["Wert"]:
        labels = [str(x) for x in shown["labels"]][:60]
        series = [s for s in shown["series"] if isinstance(s, dict)][:6]
        lines.append("| " + " | ".join(["Kategorie"] + [str(s.get("name")) for s in series]) + " |")
        lines.append("|" + "---|" * (len(series) + 1))
        for i, lab in enumerate(labels):
            vals = []
            for s in series:
                sv = s.get("values") or []
                vals.append(dt.round_value(sv[i]) if i < len(sv) else None)
            lines.append("| " + " | ".join([lab] + ["–" if v is None else str(v) for v in vals]) + " |")
        if len(shown["labels"]) > 60:
            lines.append(f"(… {len(shown['labels']) - 60} weitere Kategorien)")
        for s in series:
            vals = [(lab, v) for lab, v in zip(labels, s.get("values") or []) if isinstance(v, (int, float))]
            if not vals:
                continue
            total = sum(v for _, v in vals)
            hi, lo = max(vals, key=lambda x: x[1]), min(vals, key=lambda x: x[1])
            stats = {"summe": dt.round_value(total), "max": f"{hi[0]} = {dt.round_value(hi[1])}",
                     "min": f"{lo[0]} = {dt.round_value(lo[1])}", "durchschnitt": dt.round_value(total / len(vals))}
            if total and hi[1] > 0:
                stats["anteil_max_%"] = round(100 * hi[1] / total, 1)
            lines.append(f"- {s.get('name')}: " + ", ".join(f"{k} {v}" for k, v in stats.items()))
            evidence.append(stats)
        evidence.append(shown)
    elif "header" in shown and "data" in shown:
        header = [str(h) for h in shown["header"]]
        rows = shown["data"][:40]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("|" + "---|" * len(header))
        for r in rows:
            lines.append("| " + " | ".join("–" if v is None else str(dt.round_value(v)) for v in r) + " |")
        if len(shown["data"]) > 40:
            lines.append(f"(… {len(shown['data']) - 40} weitere Zeilen)")
        evidence.append({"rows": rows})
    elif "rows" in shown:
        lines.append(f"Streudiagramm mit {len(shown['rows'])} Punkten (Rohdaten, Ausschnitt):")
        lines.append(json.dumps(shown["rows"][:15], ensure_ascii=False, default=str))
        evidence.append({"rows": shown["rows"][:200]})
    if "value" in shown:
        lines.append(f"- Angezeigter Wert: {dt.round_value(shown['value'])}")
        if shown.get("ziel"):
            lines.append(f"- Zielwert: {shown['ziel']} (erreicht: {round(100 * (shown['value'] or 0) / shown['ziel'], 1)} %)")
        if isinstance(shown.get("trend"), dict):
            t = shown["trend"]
            lines.append(f"- Trend: {t.get('periode')} = {dt.round_value(t.get('wert'))}, "
                         f"{t.get('vorperiode')} = {dt.round_value(t.get('vorperiodeWert'))}, Änderung {t.get('aenderungProzent')} %")
        evidence.append(shown)
    return "\n".join(lines) or json.dumps(shown, ensure_ascii=False, default=str)[:3000], evidence


def _widget_text(widget: dict, type_label: str) -> str:
    o = widget.get("options") or {}
    keep = {k: v for k, v in o.items() if v not in (None, "", [], {}) and k not in ("content", "colors")}
    parts = [f"Titel: {widget.get('title') or '(ohne Titel)'}", f"Typ: {type_label}",
             f"Datenquelle: {widget.get('source')}",
             "Einstellungen: " + ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in keep.items())]
    flt = [f for f in widget.get("filters") or [] if f.get("column") and f.get("value") not in (None, "")]
    if flt:
        parts.append("Widget-Filter: " + ", ".join(f"{f['column']} {f.get('op', '=')} {f['value']}" for f in flt))
    return "\n".join(f"- {p}" for p in parts)


def run_widget(widget: dict, shown, question: str, history: list, ctx: dt.DataContext, settings: dict, emit) -> str:
    model, info = _model(settings)
    use_tools = info is None or info["tools"]
    type_label = WIDGET_LABELS.get(widget.get("type"), widget.get("type", ""))
    emit({"type": "start", "agent": "widget", "model": model, "tools": use_tools,
          "sources": [s["name"] for s in ctx.sources], "filters": ctx.filter_text()})
    shown_text, shown_facts = _shown_data(shown)
    evidence: list = [dt.facts(shown_facts, None)]          # Einheit der angezeigten Werte ist nicht immer bekannt
    context = (f"Widget:\n{_widget_text(widget, type_label)}\n\n"
               + (f"Aktive Filter (Dashboard + Widget, bereits auf die Daten angewendet): {ctx.filter_text()}\n\n" if ctx.filter_text() else "")
               + f"Angezeigte Werte:\n{shown_text}")
    emit({"type": "briefing", "text": context, "label": "Widget-Daten übergeben"})
    system = (f"{WIDGET_SYSTEM}\n\n{RULES}\n\nHeute ist der {dt.today_iso()}.\n\n"
              f"Datenkatalog (Quellen-ID, Spalten [Typ] und Werte):\n{ctx.catalog()}")
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": context + "\n\nIch stelle dir gleich Fragen zu diesem Widget."},
                {"role": "assistant", "content": "Verstanden. Ich habe die Definition und die angezeigten Werte des Widgets vor mir."}]
    for turn in (history or [])[-4:]:
        if isinstance(turn, dict) and turn.get("q") and turn.get("a"):
            messages.append({"role": "user", "content": str(turn["q"])[:2000]})
            messages.append({"role": "assistant", "content": str(turn["a"])[:4000]})
            if isinstance(turn.get("unverified"), list):      # nur Zahlen, die damals belegt waren
                evidence.append(dt.answer_facts(str(turn["a"]), turn["unverified"]))
    messages.append({"role": "user", "content": question.strip() or WIDGET_SUGGESTIONS[0]})
    evidence.append(dt.facts(context, None))
    final, calls = _tool_loop(messages, ctx, settings, model, use_tools, evidence, emit, require_tools=False)
    emit({"type": "final", "markdown": final, "toolCalls": calls, "factcheck": dt.fact_check(final, evidence)})
    return final


# --------------------------------------------------------------------------- #
# Report-Builder
# --------------------------------------------------------------------------- #
WIDGET_TYPES = {
    "kpi": (3, 2), "gauge": (3, 3), "bar": (6, 4), "hbar": (6, 4), "line": (6, 4), "area": (6, 4),
    "pie": (4, 4), "doughnut": (4, 4), "polar": (4, 4), "radar": (4, 4), "scatter": (6, 4),
    "table": (6, 4), "text": (4, 2),
}
TYPE_ALIASES = {
    "card": "kpi", "metric": "kpi", "kennzahl": "kpi", "number": "kpi", "tacho": "gauge",
    "barchart": "bar", "bar_chart": "bar", "column": "bar", "columns": "bar", "balken": "bar",
    "horizontalbar": "hbar", "horizontal_bar": "hbar", "bar_horizontal": "hbar",
    "linechart": "line", "line_chart": "line", "timeseries": "line", "linie": "line",
    "areachart": "area", "flaeche": "area", "piechart": "pie", "pie_chart": "pie", "kreis": "pie",
    "donut": "doughnut", "ring": "doughnut", "polararea": "polar", "scatterplot": "scatter",
    "streuung": "scatter", "tabelle": "table", "pivot": "table", "markdown": "text", "note": "text",
}
TIME_WORDS = re.compile(r"\b(pro|je)\s+(monat|woche|tag|quartal|jahr)|verlauf|entwicklung|zeitreihe|über die zeit", re.I)
CHART_DIM = {"bar", "hbar", "line", "area", "pie", "doughnut", "polar", "radar"}
MULTI_MEASURE = {"bar", "hbar", "line", "area", "radar"}
SINGLE_MEASURE = {"kpi", "gauge", "pie", "doughnut", "polar"}
FORMATS = ("number", "currency", "percent", "compact")
PALETTES = ("studio", "blau", "rot", "kontrast")

WIDGET_GUIDE = """
Widget-Typen und ihre options:
- kpi: eine Kennzahl. options: measure (Zahlenspalte, leer = Anzahl Zeilen), agg, format, trendColumn (Datumsspalte für Trend ggü. Vormonat), optional target. Größe w=3,h=2.
- gauge: Tacho für Prozent-/Zielwerte. options: measure, agg (meist avg), min, max, format. w=3,h=3.
- bar / hbar: Vergleich von Kategorien. options: dimension (Textspalte), measures (Liste von Zahlenspalten), agg, optional seriesBy (Textspalte), sort, limit. w=6,h=4. hbar für lange Namen / Ranglisten.
- line / area: Zeitverlauf. options: dimension = Datumsspalte, dateGroup (month/quarter/year/day), measures, agg, optional seriesBy. w=6,h=4 (oder w=12).
- pie / doughnut / polar: Anteile, max. 8 Kategorien. options: dimension, measure, agg, limit. w=4,h=4.
- radar: mehrere Kennzahlen je Kategorie. options: dimension, measures, agg. w=4,h=4.
- scatter: Zusammenhang zweier Zahlenspalten. options: xColumn, yColumn, optional seriesBy. w=6,h=4.
- table: options: mode "grouped" (dimension + measures + agg, Pivot) oder "raw" (columns = Liste von Spalten), limit. w=6,h=4.
- text: Erklärung/Überschrift in Markdown. options: content. w=12,h=1 oder w=4,h=2.

Allgemein:
- agg: sum | avg | count | distinct | min | max. Prozentwerte, Bewertungen, Zeiten und Preise → avg; Beträge und Mengen → sum.
- format: currency für Geldbeträge, percent für Prozentspalten, number sonst, compact für große Zahlen.
- Das Raster hat 12 Spalten. Ordne KPIs oben in einer Reihe an (4 × w=3), darunter Diagramme (2 × w=6 oder 3 × w=4).
- Ein guter Report hat 5–10 Widgets und beginnt mit KPIs.
- "X nach Y" (z. B. "Umsatz nach Region") ist immer ein Diagramm mit dimension = Y, nie ein KPI.
- Jedes Diagramm braucht eine Kennzahl in measures (bzw. measure), außer es soll Zeilen zählen (agg = count).
- filters (pro Widget, optional): schränkt nur dieses Widget ein, z. B. "offene Tickets" →
  [{"column": "Status", "op": "=", "value": "Offen"}]. Verwende nur Werte, die im Katalog stehen.
- report_filters: 1–4 Textspalten, nach denen Nutzer den ganzen Report filtern können (z. B. Produkt, Region).
""".strip()

REPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "description": {"type": "string"},
        "report_filters": {"type": "array", "items": {"type": "string"}},
        "widgets": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": list(WIDGET_TYPES)},
                "title": {"type": "string"},
                "source": {"type": "string"},
                "w": {"type": "integer"}, "h": {"type": "integer"},
                "filters": {"type": "array", "items": {"type": "object", "properties": {
                    "column": {"type": "string"}, "op": {"type": "string", "enum": list(dt.OPS)},
                    "value": {"type": "string"}}, "required": ["column", "value"]}},
                "options": {"type": "object", "properties": {
                    "dimension": {"type": "string"}, "measures": {"type": "array", "items": {"type": "string"}},
                    "measure": {"type": "string"}, "agg": {"type": "string", "enum": list(dt.AGGS)},
                    "dateGroup": {"type": "string", "enum": list(dt.DATE_GROUPS)}, "seriesBy": {"type": "string"},
                    "sort": {"type": "string", "enum": ["none", "label", "value-desc", "value-asc"]},
                    "limit": {"type": "integer"}, "format": {"type": "string", "enum": list(FORMATS)},
                    "trendColumn": {"type": "string"}, "target": {"type": "number"},
                    "min": {"type": "number"}, "max": {"type": "number"},
                    "xColumn": {"type": "string"}, "yColumn": {"type": "string"},
                    "mode": {"type": "string", "enum": ["raw", "grouped"]},
                    "columns": {"type": "array", "items": {"type": "string"}}, "content": {"type": "string"},
                }},
            },
            "required": ["type", "title", "source", "options"],
        }},
    },
    "required": ["name", "description", "widgets"],
}


def _guess_format(col: str | None) -> str:
    n = dt._norm(col or "")
    if any(k in n for k in ("umsatz", "gewinn", "kosten", "preis", "revenue", "profit", "cost", "price", "betrag", "euro")):
        return "currency"
    if any(k in n for k in ("prozent", "rate", "quote", "conversion", "percent")):
        return "percent"
    return "number"


def _looks_percent(col: str | None) -> bool:
    n = (col or "").lower()
    return "%" in n or any(k in dt._norm(n) for k in ("prozent", "rate", "quote", "conversion", "percent"))


def _guess_agg(col: str | None) -> str:
    n = dt._norm(col or "")
    if any(k in n for k in ("prozent", "rate", "conversion", "zufriedenheit", "bewertung", "rating", "std", "zeit", "preis", "dauer")):
        return "avg"
    return "sum"


def _layout(widgets: list[dict]) -> None:
    """KPIs nach oben, KPI-Reihen gleichmäßig auf 12 Spalten verteilen, ein einzelnes halbes Diagramm am Ende verbreitern."""
    widgets.sort(key=lambda w: 0 if w["type"] in ("kpi", "gauge") else 1)   # stabil: Reihenfolge sonst unverändert
    i = 0
    while i < len(widgets):
        if widgets[i]["type"] in ("kpi", "gauge"):
            j = i
            while j < len(widgets) and widgets[j]["type"] in ("kpi", "gauge"):
                j += 1
            run = widgets[i:j]
            if 2 <= len(run) <= 4 and sum(w["w"] for w in run) != 12:
                for w in run:
                    w["w"] = 12 // len(run)
            i = j
        else:
            i += 1
    row, start = 0, 0
    for k, w in enumerate(widgets):
        if row + w["w"] > 12:
            row, start = 0, k
        row += w["w"]
    tail = widgets[start:]
    if tail and row < 12 and all(w["type"] not in ("kpi", "gauge") for w in tail):
        extra = 12 - row
        tail[-1]["w"] += extra


def _title_filter(title: str, cols: list[dict], rows: list[dict], opt: dict) -> dict | None:
    """'Offene Tickets' -> Status = Offen: eindeutiger Kategorie-Wert im Titel wird zum Widget-Filter."""
    title = TIME_WORDS.sub(" ", title)          # "Entwicklung", "Verlauf" … sind Zeitwörter, keine Filterwerte
    words = [dt._norm(x) for x in re.findall(r"[\wäöüÄÖÜß]+", title)]
    used = {opt.get("dimension"), opt.get("seriesBy")}
    hits = []
    for c in cols:
        if c["type"] != "string" or c["name"] in used:
            continue
        values = dt.distinct_values(rows, c["name"])
        if not 1 < len(values) <= 12:
            continue
        for v in values:
            nv = dt._norm(v)
            if len(nv) >= 4 and any(wd == nv or (wd.startswith(nv) and len(wd) - len(nv) <= 2) for wd in words):
                hits.append({"column": c["name"], "op": "=", "value": v})
    return hits[0] if len(hits) == 1 else None


def repair_report(draft: dict, ctx: dt.DataContext) -> tuple[dict, list[str]]:
    """Prüft einen Report-Entwurf gegen echte Spalten/Typen, repariert, was geht, und sammelt Hinweise."""
    issues: list[str] = []
    widgets = []
    raw_widgets = draft.get("widgets") if isinstance(draft.get("widgets"), list) else []
    for i, rw in enumerate(raw_widgets):
        if not isinstance(rw, dict):
            continue
        label = f"Widget {i + 1} „{rw.get('title') or rw.get('type')}“"
        wtype = str(rw.get("type") or "").lower().replace(" ", "").replace("-", "_")
        wtype = TYPE_ALIASES.get(wtype, wtype)
        if wtype not in WIDGET_TYPES:
            issues.append(f"{label}: unbekannter Typ '{rw.get('type')}' – entfernt.")
            continue
        o = dict(rw.get("options") or {})
        if wtype in ("kpi", "gauge") and TIME_WORDS.search(str(rw.get("title") or "")):
            wtype = "line"
            rw = {**rw, "w": None, "h": None}      # Größe des neuen Typs verwenden
            issues.append(f"{label}: Zeitverlauf als KPI geplant – als Liniendiagramm umgesetzt.")
        for k in ("dimension", "measure", "measures", "agg", "dateGroup", "seriesBy", "xColumn", "yColumn", "content", "columns"):
            if k in rw and k not in o:          # Modelle legen Optionen gern auf die oberste Ebene
                o[k] = rw[k]
        dw, dh = WIDGET_TYPES[wtype]
        w = {"id": f"w_{secrets.token_hex(3)}", "type": wtype, "title": str(rw.get("title") or wtype.upper())[:80],
             "w": dw, "h": dh, "source": "", "options": {}, "filters": [],
             "style": {"variant": "default", "palette": "studio", "showLegend": True, "showGrid": True}}
        try:
            w["w"] = max(1, min(12, int(rw.get("w") or dw)))
            w["h"] = max(1, min(8, int(rw.get("h") or dh)))
        except (TypeError, ValueError):
            pass

        if wtype == "text":
            w["source"] = ""
            w["options"] = {"content": str(o.get("content") or f"## {w['title']}")}
            widgets.append(w)
            continue

        try:
            src = ctx.source(rw.get("source"))
        except dt.ToolError:
            if len(ctx.sources) == 1:
                src = ctx.sources[0]
            else:
                issues.append(f"{label}: Datenquelle '{rw.get('source')}' unbekannt – entfernt.")
                continue
        w["source"] = src["id"]
        cols = ctx.table(src)["columns"]
        date_cols = [c["name"] for c in cols if c["type"] == "date"]
        rows = ctx.table(src)["rows"]
        cat_cols = [c["name"] for c in cols if c["type"] == "string" and 1 < len(dt.distinct_values(rows, c["name"])) <= 25]
        res = lambda name, t=None: dt.resolve_column(name, cols, t)  # noqa: E731
        opt: dict = {}

        agg = str(o.get("agg") or "").lower()
        agg = {"mean": "avg", "average": "avg", "durchschnitt": "avg", "summe": "sum", "anzahl": "count"}.get(agg, agg)

        if wtype in SINGLE_MEASURE or wtype in MULTI_MEASURE or wtype == "table":
            raw_m = o.get("measures") if isinstance(o.get("measures"), list) else []
            if o.get("measure"):
                raw_m = [o["measure"], *raw_m]
            measures = []
            for m in raw_m:
                col = res(m, "number")
                if col and col not in measures:
                    measures.append(col)
                elif not col and m:
                    issues.append(f"{label}: Kennzahl '{m}' gibt es nicht als Zahlenspalte in {src['id']}.")
            if not measures and agg not in ("count", "distinct"):
                title_n = dt._norm(w["title"])

                def in_title(col_name):   # "Lösungszeit Std" passt zu "Entwicklung der Lösungszeit"
                    tokens = [dt._norm(t) for t in re.findall(r"[\wäöüÄÖÜß]+", col_name) if len(t) >= 4]
                    return bool(tokens) and any(t in title_n for t in tokens)
                guess = [c["name"] for c in cols if c["type"] == "number" and in_title(c["name"])]
                if guess:
                    measures = guess[:1]
                    issues.append(f"{label}: Kennzahl fehlte – „{guess[0]}“ aus dem Titel übernommen.")
            if not measures and agg not in ("count", "distinct"):
                agg = "count"
                issues.append(f"{label}: keine gültige Kennzahl – zählt jetzt Zeilen.")
            if wtype in SINGLE_MEASURE:
                opt["measure"] = measures[0] if measures else ""
            elif measures or wtype != "table":
                opt["measures"] = measures
            first = measures[0] if measures else None
            opt["agg"] = agg if agg in dt.AGGS else _guess_agg(first)
            fmt = o.get("format")
            opt["format"] = fmt if fmt in FORMATS else _guess_format(first)
            if opt["format"] == "percent" and not _looks_percent(first):
                opt["format"] = _guess_format(first)
            if opt["agg"] in ("count", "distinct") and opt["format"] in ("currency", "percent"):
                opt["format"] = "number"

        if wtype in CHART_DIM or (wtype == "table" and o.get("mode") == "grouped"):
            dim = res(o.get("dimension"))
            if not dim:
                if o.get("dimension"):
                    issues.append(f"{label}: Dimension '{o.get('dimension')}' unbekannt – ersetzt.")
                dim = (date_cols[0] if wtype in ("line", "area") and date_cols else None) or (cat_cols[0] if cat_cols else None)
            if not dim:
                issues.append(f"{label}: keine passende Dimension gefunden – entfernt.")
                continue
            opt["dimension"] = dim
            if dim in date_cols:
                dg = o.get("dateGroup")
                opt["dateGroup"] = dg if dg in dt.DATE_GROUPS and dg != "none" else "month"
                opt["sort"] = "label"
            elif wtype in ("line", "area"):
                issues.append(f"{label}: Zeitverlauf ohne Datumsspalte – als Balken dargestellt.")
                w["type"] = "bar"
            if wtype in MULTI_MEASURE and o.get("seriesBy"):
                sb = res(o.get("seriesBy"))
                if sb and sb != dim:
                    opt["seriesBy"] = sb
                    opt["measures"] = opt.get("measures", [])[:1]

        if wtype == "kpi":
            tc = res(o.get("trendColumn"), "date") or (date_cols[0] if date_cols else None)
            if tc:
                opt["trendColumn"], opt["trendGroup"] = tc, "month"
            if isinstance(o.get("target"), (int, float)) and o["target"] > 0:
                opt["target"] = o["target"]
            w["style"].update(variant="accent", accentBar=True)
        if wtype == "gauge":
            opt["min"] = o.get("min") if isinstance(o.get("min"), (int, float)) else 0
            mx = o.get("max")
            opt["max"] = mx if isinstance(mx, (int, float)) and mx > opt["min"] else (5 if "zufriedenheit" in dt._norm(opt["measure"]) or "bewertung" in dt._norm(opt["measure"]) else 100)
        if wtype == "scatter":
            x, y = res(o.get("xColumn"), "number"), res(o.get("yColumn"), "number")
            if not x or not y or x == y:
                issues.append(f"{label}: X-/Y-Achse ungültig – entfernt.")
                continue
            opt.update(xColumn=x, yColumn=y, limit=500)
            sb = res(o.get("seriesBy"))
            if sb:
                opt["seriesBy"] = sb
        if wtype == "table":
            opt["mode"] = "grouped" if o.get("mode") == "grouped" and opt.get("dimension") else "raw"
            if opt["mode"] == "raw":
                opt["columns"] = [c for c in (res(x) for x in (o.get("columns") or [])) if c]
                opt.pop("measures", None)
            opt["dataBars"] = True
        if wtype in CHART_DIM or wtype == "table":
            sort = o.get("sort")
            if "sort" not in opt:
                opt["sort"] = sort if sort in ("none", "label", "value-desc", "value-asc") else ("value-desc" if wtype != "table" else "none")
            try:
                limit = int(o.get("limit") or 0)
            except (TypeError, ValueError):
                limit = 0
            if wtype in ("pie", "doughnut", "polar"):
                limit = min(limit or 8, 10)
            if wtype == "table":
                limit = limit or 50
            if opt.get("dateGroup"):
                limit = 0          # Zeitachse nie abschneiden (Limit würde die ältesten Perioden behalten)
            if limit:
                opt["limit"] = limit
        for f in rw.get("filters") or []:
            if not isinstance(f, dict):
                continue
            col = res(f.get("column"))
            if not col:
                issues.append(f"{label}: Filterspalte '{f.get('column')}' unbekannt – Filter ignoriert.")
                continue
            op = f.get("op") if f.get("op") in dt.OPS else "="
            value = f.get("value")
            ctype = next(c["type"] for c in cols if c["name"] == col)
            if ctype == "string" and op in ("=", "!="):
                vals = {str(v).lower(): v for v in dt.distinct_values(rows, col)}
                hit = vals.get(str(value).lower())
                if hit is None:
                    issues.append(f"{label}: Wert '{value}' kommt in {col} nicht vor – Filter ignoriert.")
                    continue
                value = hit
            w["filters"].append({"column": col, "op": op, "value": value})
        if not w["filters"]:
            hint = _title_filter(w["title"], cols, rows, opt)
            if hint:
                w["filters"].append(hint)
                issues.append(f"{label}: Filter {hint['column']} = {hint['value']} aus dem Titel ergänzt.")
        if wtype == "kpi" and opt.get("measure", "").endswith(" Std"):
            opt["suffix"] = " Std"
        w["options"] = opt
        widgets.append(w)

    names = {c["name"] for s in ctx.sources for c in ctx.table(s)["columns"] if c["type"] == "string"}
    filters = []
    for f in draft.get("report_filters") or draft.get("filters") or []:
        fname = f.get("column") if isinstance(f, dict) else f
        col = next((c for c in (dt.resolve_column(fname, [{"name": n, "type": "string"} for n in names]),) if c), None)
        if col and all(x["column"] != col for x in filters):
            filters.append({"id": f"f{len(filters) + 1}", "column": col, "label": col})
        elif fname:
            issues.append(f"Report-Filter '{fname}' ist keine Textspalte – ignoriert.")
    _layout(widgets)
    report = {"name": str(draft.get("name") or "KI-Report")[:80], "description": str(draft.get("description") or "")[:240],
              "settings": {"refreshSeconds": 60, "showPeriod": True}, "filters": filters[:4], "widgets": widgets}
    return report, issues


def run_builder(prompt: str, ctx: dt.DataContext, settings: dict, emit, existing: dict | None = None) -> dict:
    model, _ = _model(settings)
    emit({"type": "start", "agent": "builder", "model": model, "sources": [s["name"] for s in ctx.sources]})
    if not prompt.strip():
        raise LLMError("Bitte beschreibe, welchen Report du brauchst.")
    extend = ""
    if existing:
        titles = ", ".join(f"{w.get('title')} ({w.get('type')})" for w in existing.get("widgets", []))
        extend = (f"\n\nDer Report „{existing.get('name')}“ existiert bereits mit diesen Widgets: {titles}.\n"
                  "Liefere NUR zusätzliche, neue Widgets, die nicht doppelt sind. name = bisheriger Name.")
    system = (f"Du bist ein Experte für Dashboard-Design und Datenvisualisierung. Du entwirfst Reports für "
              f"Dashboard Studio als JSON.\n\n{WIDGET_GUIDE}\n\nVerfügbare Datenquellen:\n{ctx.catalog()}\n\n"
              "Regeln: Verwende als source exakt eine Quellen-ID aus der Liste und nur Spaltennamen, die in dieser "
              "Quelle stehen (exakte Schreibweise). Titel und Beschreibung auf Deutsch. Antworte nur mit JSON.")
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": f"Erstelle diesen Report: {prompt.strip()}{extend}"}]

    report, issues = None, []
    for attempt in range(2):
        emit({"type": "status", "text": "Entwerfe Report-Struktur …" if attempt == 0 else "Korrigiere den Entwurf …"})
        chars = {"n": 0}

        def on_token(t, chars=chars):
            chars["n"] += len(t)
            if chars["n"] // 400 != (chars["n"] - len(t)) // 400:
                emit({"type": "progress", "chars": chars["n"]})

        res = chat(settings["url"], model, messages, fmt=REPORT_SCHEMA, think=settings.get("think", False),
                   temperature=min(settings.get("temperature", 0.2), 0.3), on_token=on_token, max_tokens=8192)
        try:
            draft = parse_json_loose(_clean(res["content"]))
        except (json.JSONDecodeError, ValueError):
            issues = ["Antwort war kein gültiges JSON."]
            messages += [{"role": "assistant", "content": res["content"][:4000]},
                         {"role": "user", "content": "Das war kein gültiges JSON. Antworte ausschließlich mit dem Report-JSON."}]
            continue
        emit({"type": "status", "text": "Prüfe Widgets gegen die Datenquellen …"})
        report, issues = repair_report(draft, ctx)
        data_widgets = [w for w in report["widgets"] if w["type"] != "text"]
        emit({"type": "validate", "widgets": len(report["widgets"]), "issues": issues})
        severe = [i for i in issues if "entfernt" in i or "kein gültiges JSON" in i]
        if len(data_widgets) >= (1 if existing else 2) and len(severe) <= max(1, len(report["widgets"]) // 4):
            break
        if attempt == 0:
            messages += [{"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)[:6000]},
                         {"role": "user", "content": "Der Entwurf hat Fehler:\n- " + "\n- ".join(severe or issues or ["zu wenige Widgets"])
                          + "\nKorrigiere sie und liefere den vollständigen Report erneut als JSON."}]
    if not report or not report["widgets"]:
        raise LLMError("Es konnte kein gültiger Report erzeugt werden. " + " ".join(issues[:3]))
    emit({"type": "report", "report": report, "issues": issues})
    return report

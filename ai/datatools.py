"""
Datenengine für die Agenten
===========================

Python-Gegenstück zu DS.data in static/js/core.js: Filtern, Gruppieren und
Aggregieren auf dem einheitlichen Tabellenformat {columns, rows}. Dazu die
Werkzeuge (Tools), die ein Sprachmodell aufrufen darf, und ein kompaktes
"Briefing" mit vorab berechneten Kennzahlen.

Kleine lokale Modelle raten Spaltennamen gern falsch ("region" statt
"Region", "sum(sales_amount)" statt "Umsatz"). Deshalb löst resolve_column()
Namen tolerant auf und Fehlermeldungen nennen die gültigen Spalten, damit das
Modell sich im nächsten Schritt selbst korrigieren kann.
"""

from __future__ import annotations

import calendar
import difflib
import math
import re
from datetime import date

AGGS = ("sum", "avg", "count", "distinct", "min", "max")
DATE_GROUPS = ("none", "day", "month", "quarter", "year")
OPS = ("=", "!=", ">", "<", ">=", "<=", "enthält", "in")
MAX_RESULT_ROWS = 40


class ToolError(ValueError):
    """Fehler, den das Modell lesen und korrigieren kann."""


# --------------------------------------------------------------------------- #
# Spaltennamen
# --------------------------------------------------------------------------- #
def _norm(s: str) -> str:
    s = str(s).lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", s)


def resolve_column(name, columns: list[dict], col_type: str | None = None) -> str | None:
    """Findet eine Spalte tolerant: exakt, Groß/Klein, ohne Sonderzeichen, Teilwort, ähnlich."""
    if name is None or name == "":
        return None
    names = [c["name"] for c in columns if col_type is None or c["type"] == col_type]
    if name in names:
        return name
    raw = str(name)
    # "sum(Umsatz)" -> "Umsatz"
    m = re.fullmatch(r"\s*\w+\s*\(\s*([^)]+?)\s*\)\s*", raw)
    if m:
        raw = m.group(1)
    n = _norm(raw)
    if not n:
        return None
    by_norm = {_norm(x): x for x in names}
    if n in by_norm:
        return by_norm[n]
    partial = [x for k, x in by_norm.items() if k and (n in k or k in n)]
    if len(partial) == 1:
        return partial[0]
    close = difflib.get_close_matches(n, list(by_norm), n=1, cutoff=0.72)
    return by_norm[close[0]] if close else None


def require_column(name, columns: list[dict], what: str, col_type: str | None = None) -> str:
    col = resolve_column(name, columns, col_type)
    if col:
        return col
    valid = [f"{c['name']} ({c['type']})" for c in columns if col_type is None or c["type"] == col_type]
    kind = {"number": "Zahlen-", "date": "Datums-"}.get(col_type or "", "")
    raise ToolError(f"{what} '{name}' ist keine gültige {kind}Spalte. Gültig: {', '.join(valid) or 'keine'}.")


# --------------------------------------------------------------------------- #
# Filtern / Aggregieren (wie DS.data)
# --------------------------------------------------------------------------- #
def _cmp(a, b) -> float:
    if a is None:
        return math.nan
    if isinstance(a, (int, float)):
        try:
            return a - float(str(b).replace(",", "."))
        except ValueError:
            pass
    sa, sb = str(a), str(b)
    return (sa > sb) - (sa < sb)


_PARTIAL_DATE = re.compile(r"^\d{4}(-\d{2})?$")


def _match(value, op: str, target) -> bool:
    if op == "=":
        # Modelle filtern gern „Datum = 2026-11“ – bei Datumswerten als ganzen Monat/ganzes Jahr verstehen
        if isinstance(value, str) and _PARTIAL_DATE.match(str(target)) and value.startswith(str(target) + "-"):
            return True
        return str(value) == str(target)
    if op == "!=":
        return str(value) != str(target)
    if op == "enthält":
        return str(target).lower() in str(value if value is not None else "").lower()
    if op == "in":
        items = target if isinstance(target, list) else [s.strip() for s in str(target).split(",")]
        return str(value) in [str(i) for i in items]
    c = _cmp(value, target)
    if math.isnan(c):
        return False
    return {">": c > 0, "<": c < 0, ">=": c >= 0, "<=": c <= 0}.get(op, False)


def apply_filters(rows: list[dict], rules: list[dict]) -> list[dict]:
    active = [r for r in rules or [] if r and r.get("column") and r.get("value") not in (None, "")]
    if not active:
        return rows
    return [row for row in rows if all(_match(row.get(r["column"]), r.get("op") or "=", r["value"]) for r in active)]


def date_key(v, group: str | None):
    if not group or group == "none" or not isinstance(v, str):
        return v
    m = re.match(r"^(\d{4})-(\d{2})(?:-(\d{2}))?", v)
    if not m:
        return v
    if group == "year":
        return m.group(1)
    if group == "quarter":
        return f"{m.group(1)}-Q{(int(m.group(2)) + 2) // 3}"
    if group == "month":
        return f"{m.group(1)}-{m.group(2)}"
    return f"{m.group(1)}-{m.group(2)}-{m.group(3) or '01'}"


def reduce(values: list, agg: str):
    nums = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if agg == "count":
        return len(values)
    if agg == "distinct":
        return len({str(v) for v in values})
    if agg == "avg":
        return sum(nums) / len(nums) if nums else None
    if agg == "min":
        return min(nums) if nums else None
    if agg == "max":
        return max(nums) if nums else None
    return sum(nums)


def aggregate(rows: list[dict], dimension: str | None, measures: list[str], agg: str = "sum",
              date_group: str | None = None, sort: str = "value-desc", limit: int = 0) -> dict:
    groups: dict = {}
    for r in rows:
        k = date_key(r.get(dimension), date_group) if dimension else "Gesamt"
        if k is None:
            continue
        groups.setdefault(k, []).append(r)
    measures = measures or [None]
    series = []
    for m in measures:
        a = agg if m else "count"
        name = m if m and a != "count" else "Anzahl"
        series.append({"name": name, "values": [reduce([g.get(m) if m else 1 for g in groups[k]], a) for k in groups]})
    labels = list(groups)
    idx = list(range(len(labels)))
    if date_group and date_group != "none" and sort in ("", "none", None):
        sort = "label"
    total = [sum((s["values"][i] or 0) for s in series) for i in idx]
    if sort == "value-desc":
        idx.sort(key=lambda i: total[i], reverse=True)
    elif sort == "value-asc":
        idx.sort(key=lambda i: total[i])
    elif sort == "label":
        idx.sort(key=lambda i: str(labels[i]))
    if limit and limit > 0:
        idx = idx[:limit]
    return {"labels": [str(labels[i]) for i in idx],
            "series": [{"name": s["name"], "values": [s["values"][i] for i in idx]} for s in series],
            "groups": len(labels)}


def round_value(v):
    if isinstance(v, float):
        if v != v:  # NaN
            return None
        a = abs(v)
        return int(round(v)) if a >= 1000 else round(v, 2 if a >= 1 else 4)
    return v


# --------------------------------------------------------------------------- #
# Datenkontext: Quellen + aktive Report-Filter
# --------------------------------------------------------------------------- #
class DataContext:
    """Bündelt Quellen-Metadaten, einen Loader und die Filter des geöffneten Reports.

    report_rules entsprechen reportRules() im Viewer: [{column, op, value}],
    wobei column '@date' den Zeitraum meint (konfigurierte bzw. erste Datumsspalte).
    """

    def __init__(self, sources: list[dict], loader, report: dict | None = None,
                 report_rules: list[dict] | None = None):
        self.loader = loader
        self.report = report
        self.report_rules = report_rules or []
        used = {w.get("source") for w in (report or {}).get("widgets", []) if w.get("source")}
        self.sources = [s for s in sources if not used or s["id"] in used] or sources
        self._cache: dict[tuple, dict] = {}
        self._raw: dict[str, dict] = {}

    # -- Quellen --
    def source(self, ref) -> dict:
        ref = str(ref or "").strip()
        if not ref and len(self.sources) == 1:
            return self.sources[0]
        for s in self.sources:
            if ref in (s["id"], s["name"]):
                return s
        n = _norm(ref)
        for s in self.sources:
            if n and (n == _norm(s["id"]) or n in _norm(s["name"]) or _norm(s["id"]) in n):
                return s
        valid = ", ".join(f"{s['id']} ({s['name']})" for s in self.sources)
        raise ToolError(f"Datenquelle '{ref}' unbekannt. Verfügbar: {valid}.")

    def table(self, src: dict, history: bool = False) -> dict:
        """Gefilterte Tabelle. history=True lässt den Beginn des Zeitraums weg – für Vergleiche mit früheren Perioden."""
        key = (src["id"], history)
        if key not in self._cache:
            data = self._raw.get(src["id"]) or self._raw.setdefault(src["id"], self.loader(src))
            rules = [r for r in self.report_rules if not (history and r.get("column") == "@date" and r.get("op") in (">=", ">"))]
            rows = apply_filters(data["rows"], self._effective_rules(data["columns"], rules))
            self._cache[key] = {"columns": data["columns"], "rows": rows, "total": len(data["rows"])}
        return self._cache[key]

    def _effective_rules(self, columns: list[dict], report_rules: list[dict]) -> list[dict]:
        names = {c["name"] for c in columns}
        date_col = (self.report or {}).get("settings", {}).get("dateColumn") or ""
        rules = []
        for r in report_rules:
            if r.get("column") == "@date":
                col = date_col if date_col in names else next((c["name"] for c in columns if c["type"] == "date"), None)
                if col:
                    rules.append({**r, "column": col})
            elif r.get("column") in names:
                rules.append(r)
        return rules

    def filter_text(self) -> str:
        parts = []
        for r in self.report_rules:
            is_date = r.get("column") == "@date"
            value = str(r.get("value"))
            parts.append(f"{'Zeitraum' if is_date else r.get('column')} {r.get('op', '=')} {value[:10] if is_date else value}")
        return ", ".join(parts)

    # -- Katalog für Prompts --
    def catalog(self, sample_values: bool = True) -> str:
        lines = []
        for s in self.sources:
            t = self.table(s)
            cols = []
            for c in t["columns"]:
                desc = f"{c['name']} [{c['type']}]"
                if sample_values and c["type"] == "string":
                    vals = distinct_values(t["rows"], c["name"])
                    if 1 < len(vals) <= 12:
                        desc += " = " + " | ".join(map(str, vals[:12]))
                    elif len(vals) > 12:
                        desc += f" ({len(vals)} versch. Werte, z. B. {', '.join(map(str, vals[:3]))})"
                cols.append(desc)
            lines.append(f"- Quelle `{s['id']}` „{s['name']}“, {len(t['rows'])} Zeilen\n  Spalten: " + "; ".join(cols))
        return "\n".join(lines)


def distinct_values(rows: list[dict], column: str) -> list:
    seen = {}
    for r in rows:
        v = r.get(column)
        if v is not None and v not in seen:
            seen[v] = True
    return sorted(seen, key=lambda x: (isinstance(x, str), x if not isinstance(x, str) else x.lower()))


# --------------------------------------------------------------------------- #
# Tools für das Sprachmodell
# --------------------------------------------------------------------------- #
FILTER_SCHEMA = {
    "type": "array", "description": "Optionale Filter, z. B. [{\"column\":\"Region\",\"op\":\"=\",\"value\":\"Süd\"}]",
    "items": {"type": "object", "properties": {
        "column": {"type": "string"}, "op": {"type": "string", "enum": list(OPS)}, "value": {"type": "string"}},
        "required": ["column", "value"]},
}

TOOL_SPECS = {
    "describe_source": {
        "description": "Profil einer Datenquelle: Zeilen, Zeitraum, Summen/Mittelwerte der Zahlenspalten, häufigste Werte der Textspalten.",
        "parameters": {"type": "object", "properties": {"source": {"type": "string", "description": "ID der Datenquelle"}},
                       "required": ["source"]},
    },
    "query_data": {
        "description": ("Gruppiert eine Datenquelle nach einer Spalte und aggregiert Kennzahlen. "
                        "Ohne dimension: Gesamtwert. Mit Datumsspalte als dimension und date_group: Zeitreihe."),
        "parameters": {"type": "object", "properties": {
            "source": {"type": "string", "description": "ID der Datenquelle"},
            "dimension": {"type": "string", "description": "Spalte zum Gruppieren (optional)"},
            "measures": {"type": "array", "items": {"type": "string"}, "description": "Zahlenspalten; leer = Anzahl Zeilen"},
            "agg": {"type": "string", "enum": list(AGGS)},
            "date_group": {"type": "string", "enum": list(DATE_GROUPS)},
            "filters": FILTER_SCHEMA,
            "sort": {"type": "string", "enum": ["value-desc", "value-asc", "label"]},
            "limit": {"type": "integer", "description": "Max. Zeilen (Standard 15)"},
        }, "required": ["source"]},
    },
    "compare_periods": {
        "description": "Vergleicht eine Kennzahl der letzten vollständigen Periode mit der Vorperiode und dem Vorjahreszeitraum (Wachstum in %). Nutzt immer ganze Perioden, auch wenn das Dashboard nur einen kürzeren Zeitraum zeigt.",
        "parameters": {"type": "object", "properties": {
            "source": {"type": "string"}, "measure": {"type": "string", "description": "Zahlenspalte; leer = Anzahl Zeilen"},
            "agg": {"type": "string", "enum": list(AGGS)},
            "period": {"type": "string", "enum": ["month", "quarter", "year"]},
            "breakdown": {"type": "string", "description": "Optional: Spalte, nach der das Wachstum aufgeschlüsselt wird"},
            "filters": FILTER_SCHEMA,
        }, "required": ["source"]},
    },
    "correlate": {
        "description": "Pearson-Korrelation zweier Zahlenspalten, optional auf Ebene einer Gruppierung (z. B. pro Tag oder Kanal).",
        "parameters": {"type": "object", "properties": {
            "source": {"type": "string"}, "x": {"type": "string"}, "y": {"type": "string"},
            "group_by": {"type": "string", "description": "Optional: erst nach dieser Spalte mitteln"},
        }, "required": ["source", "x", "y"]},
    },
}


def tool_schemas(names: list[str]) -> list[dict]:
    return [{"type": "function", "function": {"name": n, **TOOL_SPECS[n]}} for n in names]


def _filters(args, columns) -> list[dict]:
    out = []
    for f in args.get("filters") or []:
        if not isinstance(f, dict):
            continue
        col = require_column(f.get("column"), columns, "Filterspalte")
        op = f.get("op") if f.get("op") in OPS else "="
        out.append({"column": col, "op": op, "value": f.get("value")})
    return out


def _measures(raw, columns) -> list[str]:
    if isinstance(raw, str):
        raw = [raw] if raw else []
    return [require_column(m, columns, "Kennzahl", "number") for m in (raw or []) if m]


def _agg(raw, default="sum") -> str:
    raw = str(raw or default).lower()
    return {"mean": "avg", "average": "avg", "durchschnitt": "avg", "summe": "sum", "anzahl": "count"}.get(raw, raw) \
        if raw not in AGGS else raw


def tool_describe_source(ctx: DataContext, args: dict) -> dict:
    src = ctx.source(args.get("source"))
    t = ctx.table(src)
    return {"source": src["id"], "name": src["name"], **profile(t)}


def profile(t: dict, max_cats: int = 6) -> dict:
    rows, out = t["rows"], {"rows": len(t["rows"]), "columns": []}
    for c in t["columns"]:
        name, vals = c["name"], [r.get(c["name"]) for r in rows if r.get(c["name"]) is not None]
        info = {"name": name, "type": c["type"]}
        if c["type"] == "number" and vals:
            nums = [v for v in vals if isinstance(v, (int, float))]
            info.update(sum=round_value(float(sum(nums))), avg=round_value(sum(nums) / len(nums)),
                        min=round_value(min(nums)), max=round_value(max(nums)), filled=len(nums))
        elif c["type"] == "date" and vals:
            info.update(first=min(vals), last=max(vals))
        elif vals:
            counts: dict = {}
            for v in vals:
                counts[v] = counts.get(v, 0) + 1
            top = sorted(counts.items(), key=lambda kv: -kv[1])[:max_cats]
            info.update(distinct=len(counts), top={str(k): n for k, n in top})
        out["columns"].append(info)
    return out


def tool_query_data(ctx: DataContext, args: dict) -> dict:
    src = ctx.source(args.get("source"))
    t = ctx.table(src)
    cols = t["columns"]
    dim = require_column(args["dimension"], cols, "Dimension") if args.get("dimension") else None
    measures = _measures(args.get("measures") or args.get("measure"), cols)
    agg = _agg(args.get("agg"))
    if agg not in AGGS:
        raise ToolError(f"agg '{agg}' ungültig. Erlaubt: {', '.join(AGGS)}.")
    dg = args.get("date_group") or "none"
    if dim and dg == "none" and next((c for c in cols if c["name"] == dim), {}).get("type") == "date":
        dg = "month"
    rows = apply_filters(t["rows"], _filters(args, cols))
    try:
        limit = max(1, min(int(args.get("limit") or 15), MAX_RESULT_ROWS))
    except (TypeError, ValueError):
        limit = 15
    res = aggregate(rows, dim, measures, agg, dg, args.get("sort") or ("label" if dg != "none" else "value-desc"), limit)
    table = [{(dim or "Gruppe"): lab, **{s["name"]: round_value(s["values"][i]) for s in res["series"]}}
             for i, lab in enumerate(res["labels"])]
    out = {"source": src["id"], "rows_used": len(rows), "agg": agg, "result": table}
    if res["groups"] > len(table):
        out["note"] = f"{res['groups']} Gruppen insgesamt, {len(table)} gezeigt"
    if measures and agg == "sum" and dim and len(measures) == 1:
        grand = reduce([r.get(measures[0]) for r in rows], "sum")
        if grand:
            out["total"] = round_value(float(grand))
            for row in table:
                v = row.get(measures[0])
                if isinstance(v, (int, float)):
                    row["Anteil %"] = round(100 * v / grand, 1)
    return out


def _period_bounds(last_date: str, period: str):
    """Liefert (Schlüssel der letzten vollständigen Periode) relativ zum letzten Datum in den Daten."""
    y, m, d = (int(x) for x in last_date[:10].split("-"))
    if period == "year":
        complete = (m, d) == (12, 31)
        return str(y if complete else y - 1)
    if period == "quarter":
        q = (m + 2) // 3
        end_m = q * 3
        complete = m == end_m and d == calendar.monthrange(y, end_m)[1]
        if not complete:
            q -= 1
            if q == 0:
                y, q = y - 1, 4
        return f"{y}-Q{q}"
    complete = d == calendar.monthrange(y, m)[1]
    if not complete:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return f"{y}-{m:02d}"


def _shift(key: str, period: str, n: int) -> str:
    if period == "year":
        return str(int(key) - n)
    if period == "quarter":
        y, q = int(key[:4]), int(key[-1])
        idx = y * 4 + (q - 1) - n
        return f"{idx // 4}-Q{idx % 4 + 1}"
    y, m = int(key[:4]), int(key[5:7])
    idx = y * 12 + (m - 1) - n
    return f"{idx // 12}-{idx % 12 + 1:02d}"


def _growth(cur, prev):
    if not isinstance(cur, (int, float)) or not isinstance(prev, (int, float)) or not prev:
        return None
    return round(100 * (cur - prev) / abs(prev), 1)


def tool_compare_periods(ctx: DataContext, args: dict) -> dict:
    src = ctx.source(args.get("source"))
    t = ctx.table(src)
    cols = t["columns"]
    date_col = next((c["name"] for c in cols if c["type"] == "date"), None)
    if not date_col:
        raise ToolError("Diese Quelle hat keine Datumsspalte.")
    measure = _measures(args.get("measure"), cols)
    agg = _agg(args.get("agg"))
    period = args.get("period") if args.get("period") in ("month", "quarter", "year") else "month"
    rows = apply_filters(ctx.table(src, history=True)["rows"], _filters(args, cols))   # ganze Perioden, nicht nur der Ausschnitt
    dates = [r[date_col] for r in rows if isinstance(r.get(date_col), str)]
    if not dates:
        raise ToolError("Keine Zeilen mit Datum für diese Filter.")
    cur_key = _period_bounds(max(dates), period)
    keys = {"aktuell": cur_key, "vorperiode": _shift(cur_key, period, 1),
            "vorjahr": _shift(cur_key, period, {"month": 12, "quarter": 4, "year": 1}[period])}

    def value(sub, key):
        vals = [r.get(measure[0]) if measure else 1 for r in sub if date_key(r.get(date_col), period) == key]
        return round_value(reduce(vals, agg if measure else "count")) if vals else None

    out = {"source": src["id"], "measure": measure[0] if measure else "Anzahl", "agg": agg, "period": period,
           "perioden": keys, "aktuell": value(rows, keys["aktuell"]), "vorperiode": value(rows, keys["vorperiode"]),
           "vorjahr": value(rows, keys["vorjahr"])}
    out["wachstum_vs_vorperiode_%"] = _growth(out["aktuell"], out["vorperiode"])
    out["wachstum_vs_vorjahr_%"] = _growth(out["aktuell"], out["vorjahr"])
    if args.get("breakdown"):
        bcol = require_column(args["breakdown"], cols, "breakdown")
        detail = []
        for v in distinct_values(rows, bcol)[:15]:
            sub = [r for r in rows if r.get(bcol) == v]
            cur, prev = value(sub, keys["aktuell"]), value(sub, keys["vorperiode"])
            detail.append({bcol: v, "aktuell": cur, "vorperiode": prev, "wachstum_%": _growth(cur, prev)})
        detail.sort(key=lambda d: (d["wachstum_%"] is None, -(d["wachstum_%"] or 0)))
        out["aufschluesselung"] = detail
    return out


def tool_correlate(ctx: DataContext, args: dict) -> dict:
    src = ctx.source(args.get("source"))
    t = ctx.table(src)
    cols = t["columns"]
    x = require_column(args.get("x"), cols, "x", "number")
    y = require_column(args.get("y"), cols, "y", "number")
    rows = t["rows"]
    if args.get("group_by"):
        g = require_column(args["group_by"], cols, "group_by")
        agg_x = aggregate(rows, g, [x], "avg", "day" if any(c["name"] == g and c["type"] == "date" for c in cols) else None, "label")
        agg_y = aggregate(rows, g, [y], "avg", "day" if any(c["name"] == g and c["type"] == "date" for c in cols) else None, "label")
        pairs = list(zip(agg_x["series"][0]["values"], agg_y["series"][0]["values"]))
    else:
        pairs = [(r.get(x), r.get(y)) for r in rows]
    pairs = [(a, b) for a, b in pairs if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    n = len(pairs)
    if n < 3:
        raise ToolError("Zu wenige gemeinsame Werte für eine Korrelation.")
    mx, my = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    sxy = sum((a - mx) * (b - my) for a, b in pairs)
    sx = math.sqrt(sum((a - mx) ** 2 for a, _ in pairs))
    sy = math.sqrt(sum((b - my) ** 2 for _, b in pairs))
    r = sxy / (sx * sy) if sx and sy else 0.0
    strength = "stark" if abs(r) >= 0.6 else "mittel" if abs(r) >= 0.3 else "schwach/keine"
    return {"source": src["id"], "x": x, "y": y, "n": n, "pearson_r": round(r, 3),
            "einordnung": f"{strength} {'positiv' if r > 0 else 'negativ'}"}


TOOLS = {
    "describe_source": tool_describe_source,
    "query_data": tool_query_data,
    "compare_periods": tool_compare_periods,
    "correlate": tool_correlate,
}


def run_tool(ctx: DataContext, name: str, args) -> dict:
    fn = TOOLS.get(name)
    if not fn:
        return {"error": f"Unbekanntes Tool '{name}'. Verfügbar: {', '.join(TOOLS)}."}
    if not isinstance(args, dict):
        args = {}
    try:
        return fn(ctx, args)
    except ToolError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 – Fehler gehen als Text an das Modell zurück
        return {"error": f"{type(exc).__name__}: {exc}"}


# --------------------------------------------------------------------------- #
# Briefing: vorab berechnete Fakten, damit kleine Modelle geerdet bleiben
# --------------------------------------------------------------------------- #
def _score(name: str, keywords: list[str]) -> int:
    n = _norm(name)
    for i, k in enumerate(keywords):
        if k in n:
            return len(keywords) - i
    return 0


def _is_avg_measure(col: str) -> bool:
    n = _norm(col)
    return any(k in n for k in ("prozent", "rate", "conversion", "zufriedenheit", "bewertung", "rating",
                                "std", "zeit", "preis", "dauer", "quote"))


def briefing(ctx: DataContext, keywords: list[str], max_sources: int = 3) -> str:
    """Kompakte Faktenbasis zu den Quellen, die am besten zum Thema passen."""
    ranked = []
    for s in ctx.sources:
        cols = s.get("columns") or ctx.table(s)["columns"]
        score = sum(_score(c["name"], keywords) for c in cols) + _score(s["name"], keywords)
        ranked.append((score, s))
    ranked.sort(key=lambda x: -x[0])
    chosen = [s for sc, s in ranked if sc > 0][:max_sources] or [s for _, s in ranked[:max_sources]]

    parts = []
    for s in chosen:
        t = ctx.table(s)
        cols, rows = t["columns"], t["rows"]
        if not rows:
            parts.append(f"### {s['name']} (`{s['id']}`)\nKeine Zeilen für die aktuellen Filter.")
            continue
        nums = [c["name"] for c in cols if c["type"] == "number"]
        cats = [c["name"] for c in cols if c["type"] == "string" and 1 < len(distinct_values(rows, c["name"])) <= 15]
        date_col = next((c["name"] for c in cols if c["type"] == "date"), None)
        key_measures = sorted(nums, key=lambda c: -_score(c, keywords))[:3]
        lines = [f"### {s['name']} (`{s['id']}`) – {len(rows)} Zeilen"
                 + (f" (von {t['total']} vor Filter)" if t["total"] != len(rows) else "")]
        if date_col:
            ds = [r[date_col] for r in rows if isinstance(r.get(date_col), str)]
            if ds:
                lines.append(f"Zeitraum: {min(ds)[:10]} bis {max(ds)[:10]}")
        for m in nums:
            vals = [r[m] for r in rows if isinstance(r.get(m), (int, float))]
            if vals:
                total = "" if _is_avg_measure(m) else f"Summe {round_value(float(sum(vals)))}, "
                lines.append(f"- {m}: {total}Ø {round_value(sum(vals) / len(vals))}, "
                             f"Min {round_value(min(vals))}, Max {round_value(max(vals))}")
        rev = next((c for c in nums if any(k in _norm(c) for k in ("umsatz", "revenue", "sales"))), None)
        prof = next((c for c in nums if any(k in _norm(c) for k in ("gewinn", "profit", "marge"))), None)
        if rev and prof and "umsatz" in keywords:
            for c in sorted(cats, key=lambda c: -_score(c, keywords))[:5]:
                r_ = aggregate(rows, c, [rev, prof], "sum", None, "none", 0)
                items = sorted(((lab, 100 * p / r) for lab, r, p in zip(r_["labels"], *(s_["values"] for s_ in r_["series"])) if r),
                               key=lambda x: -x[1])
                lines.append(f"- Marge % ({prof}/{rev}) nach {c}: " + ", ".join(f"{lab}: {v:.1f}" for lab, v in items[:8]))
        for m in key_measures[:2]:
            agg = "avg" if _is_avg_measure(m) else "sum"
            for c in sorted(cats, key=lambda c: -_score(c, keywords))[:6]:
                res = aggregate(rows, c, [m], agg, None, "value-desc", 6)
                items = ", ".join(f"{lab}: {round_value(v)}" for lab, v in zip(res["labels"], res["series"][0]["values"]))
                lines.append(f"- {m} ({'Ø' if agg == 'avg' else 'Summe'}) nach {c}: {items}")
            if date_col:
                try:
                    cmp_ = tool_compare_periods(ctx, {"source": s["id"], "measure": m, "agg": agg, "period": "month"})
                    lines.append(f"- {m} letzter voller Monat {cmp_['perioden']['aktuell']}: {cmp_['aktuell']} "
                                 f"(Vormonat {cmp_['vorperiode']}, {cmp_['wachstum_vs_vorperiode_%']} %; "
                                 f"Vorjahresmonat {cmp_['vorjahr']}, {cmp_['wachstum_vs_vorjahr_%']} %)")
                except ToolError:
                    pass
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def today_iso() -> str:
    return date.today().isoformat()


# --------------------------------------------------------------------------- #
# Faktencheck: Stehen die Zahlen der Antwort in Briefing oder Tool-Ergebnissen?
# --------------------------------------------------------------------------- #
class Facts(list):
    """Belegte Zahlen als (Wert, ist_prozent). ist_prozent = None, wenn die Einheit nicht bekannt ist."""


_UNITS = {"mio": 1e6, "millionen": 1e6, "mrd": 1e9, "tsd": 1e3, "k": 1e3}
_CLAIM = re.compile(r"(?<![\w.,])(-?\d{1,3}(?:\.\d{3})+(?:,\d+)?(?!\d|\.\d)|-?\d+\.\d+|-?\d+(?:,\d+)?)"
                    r"(\s*(?:Mio\b\.?|Millionen|Mrd\b\.?|Tsd\b\.?|[kK]\b))?(\s*(?:%|Prozent\b))?")
_PERIOD = re.compile(r"\b\d{4}-(?:\d{2}(?:-\d{2})?|Q\d)\b|\b\d{1,2}\.\d{1,2}\.\d{4}\b")
_NUM_IN_EVIDENCE = re.compile(r"(?<![\w.,])(-?\d+(?:\.\d+)*)(\s*%)?")

_APPROX = r"(?:(?:rund|etwa|ca\.|circa|knapp|fast|über|gut|mehr als)\s+)?"
_UP = (r"stieg(?:en)?|gestiegen|steig\w+|gesteigert|Anstieg\w*|Wachstum\w*|wuchs(?:en)?|gewachsen|wächst|wachsen|Zuwachs\w*|Zunahme|Plus|"
       r"erhöht\w*|erhöhen|zugenommen|zugelegt|höher|mehr")
_DOWN = (r"sank(?:en)?|gesunken|sink\w+|gesenkt|senken|fiel(?:en)?|gefallen|fällt|fallen|Rückgang\w*|zurückgegangen|zurückging\w*|Abnahme|"
         r"Minus|verringert\w*|verringern|reduziert\w*|reduzieren|abgenommen|Einbruch\w*|eingebrochen|verloren|verlor|niedriger|weniger")
_DIRECTION = re.compile(rf"\b(?:(?P<up>{_UP})|(?P<down>{_DOWN}))\b", re.I)
_NOUN_BEFORE = re.compile(r"\b(?:(?P<up>Anstieg|Wachstum|Zuwachs|Zunahme|Plus|Steigerung)|(?P<down>Rückgang|Abnahme|Minus|Einbruch))"
                          rf"(?:\s+(?:von|um))?\s*[:(]?\s*[*_]*\s*{_APPROX}[*_]*$", re.I)
_UM_BEFORE = re.compile(rf"\bum\s+{_APPROX}[*_]*$", re.I)
_APPROX_BEFORE = re.compile(r"\b(?:rund|etwa|ca\.|circa|knapp|fast|über|gut|mehr als)\s+[*_]*$", re.I)


def _percent_kind(name) -> bool | None:
    """Enthält eine Spalte/ein Schlüssel Prozentwerte? True/False, None = beides denkbar (z. B. „Marge“)."""
    n = _norm(name)
    if "%" in str(name) or n.endswith("rate") or any(k in n for k in ("prozent", "percent", "quote", "conversion", "anteil", "wachstum")):
        return True
    return None if any(k in n for k in ("marge", "margin", "rabatt", "discount")) else False


def facts(obj, kind: bool | None = False) -> Facts:
    """Sammelt alle Zahlen aus Tool-Ergebnissen (dict/list) und Briefing-Texten."""
    out = Facts()
    if isinstance(obj, Facts):
        out.extend(obj)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        out.append((float(obj), kind))
    elif isinstance(obj, dict):
        label = obj.get("measure") or obj.get("name")      # {"measure": "Conversion %", "aktuell": 2.3}
        base = _percent_kind(label) if kind is False and isinstance(label, str) else kind
        for k, v in obj.items():
            own = _percent_kind(k)
            out.extend(facts(v, base if own is False else own))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out.extend(facts(v, kind))
    elif isinstance(obj, str):
        for line in _PERIOD.sub(" ", obj).splitlines():    # Monatsangaben wie 2026-11 sind keine Belege
            label = _percent_kind(line.split(":", 1)[0]) if ":" in line else False
            for m in _NUM_IN_EVIDENCE.finditer(line):
                raw, k = m.group(1), True if m.group(2) else (kind if label is False else label)
                if raw.count(".") <= 1:
                    out.append((float(raw), k))
                if _THOUSANDS.fullmatch(raw):              # „200.000“ in einem Titel oder Untertitel
                    out.append((float(raw.replace(".", "")), k))
    return out


_THOUSANDS = re.compile(r"-?[1-9]\d{0,2}(?:\.\d{3})+")


def _direction(text: str, start: int, end: int, raw: str) -> int:
    """+1/-1, wenn die Zahl eine Zu- oder Abnahme beschreibt („sank um 5 %“, „+5 %“, „5 % weniger“), sonst 0."""
    if raw.startswith("-"):
        return -1
    if text[max(0, start - 1):start] == "+":
        return 1
    sign = lambda m: 1 if m.group("up") else -1  # noqa: E731
    before = re.split(r"[;:!?|\n]|\.\s", text[max(0, start - 90):start])
    noun = _NOUN_BEFORE.search(text[max(0, start - 50):start])
    if noun:
        return sign(noun)
    after = re.split(r"[;:!?|\n,(]|\.\s", text[end:end + 40])[0]
    adjacent = _DIRECTION.match(after.lstrip(" *_"))
    if adjacent:
        return sign(adjacent)
    if _UM_BEFORE.search(before[-1]):
        found = list(_DIRECTION.finditer(before[-1]))
        if found:
            return sign(found[-1])
        later = _DIRECTION.search(after)
        if later:
            return sign(later)
    return 0


def _claims(answer: str) -> list[dict]:
    """Prüfbare Zahlen einer Antwort. Jahreszahlen, Aufzählungsnummern und kleine Anzahlen („3 Kanäle“) zählen nicht."""
    text = _PERIOD.sub(lambda m: " " * len(m.group()), answer.replace("\u2212", "-").replace("\u00a0", " "))
    out = []
    for m in _CLAIM.finditer(text):
        raw, unit, pct = m.group(1), (m.group(2) or "").strip(), bool(m.group(3))
        digits = raw.lstrip("-")
        if _THOUSANDS.fullmatch(digits.split(",")[0]):
            num, decimals = digits.replace(".", "").replace(",", "."), len(digits.partition(",")[2])
        else:                                              # 12,5 (deutsch) oder 3.14 (englisch)
            num = digits.replace(",", ".")
            decimals = len(num.partition(".")[2])
        mult = _UNITS.get(unit.lower().rstrip("."), 1)
        value = float(num) * mult
        if not unit and not pct and not decimals and (value <= 12 or 1990 <= value <= 2100):
            continue
        tol = 0.5 * 10 ** -decimals * mult                 # so genau, wie die Zahl geschrieben ist
        if unit:
            tol = min(tol, 0.05 * value)
        elif not decimals and value >= 1000:               # „45.300 €“ steht für einen gerundeten Betrag
            zeros = len(num) - len(num.rstrip("0"))
            tol = max(0.5, min(0.5 * 10 ** zeros, 0.01 * value))
        elif value >= 1000:
            tol = 0.5                                      # Tools runden große Beträge auf ganze Zahlen
        if _APPROX_BEFORE.search(text[max(0, m.start() - 20):m.start()]):
            tol *= 2
        out.append({"text": (raw + (m.group(2) or "")).strip(), "value": value, "tol": tol + 1e-6, "pct": pct,
                    "sign": _direction(text, m.start(), m.end(), raw) if pct else 0})
    return out


def answer_facts(answer: str, unverified=()) -> Facts:
    """Zahlen einer früheren Antwort als Belege – ohne die, die schon damals nicht belegt waren."""
    skip = {str(u) for u in unverified}
    return Facts((c["value"] * (c["sign"] or 1), c["pct"]) for c in _claims(answer) if c["text"] not in skip)


def _supported(claim: dict, known: Facts) -> bool | None:
    """True = belegt, None = Zahl vorhanden, aber mit umgekehrtem Vorzeichen, False = nicht gefunden."""
    hits = [v for v, pct in known if abs(abs(v) - claim["value"]) <= claim["tol"] and (not claim["pct"] or pct is not False)]
    if not hits:
        return False
    return True if not claim["sign"] or any(v * claim["sign"] >= 0 for v in hits) else None


def fact_check(answer: str, evidence: list, remembered: str = "") -> dict:
    """Prüft jede Zahl der Antwort gegen die Belege.

    Prozentwerte brauchen einen Prozentwert als Beleg, die Toleranz folgt der geschriebenen Genauigkeit und
    „stieg um 5 %“ gilt nicht als belegt, wenn der Wert um 5 % fiel (direction). Zahlen, die nur im
    Gedächtnis stehen, werden getrennt gemeldet (remembered), weil sie nicht neu geprüft wurden.
    """
    known, old = facts(evidence), answer_facts(remembered)
    res: dict = {"unverified": [], "direction": [], "remembered": []}
    claims = _claims(answer)
    for claim in claims:
        ok = _supported(claim, known)
        if ok:
            continue
        kind = "remembered" if _supported(claim, old) else "direction" if ok is None else "unverified"
        res[kind].append(claim["text"])
    failed = sum(len(v) for v in res.values())
    return {"checked": len(claims), "verified": len(claims) - failed, **{k: v[:20] for k, v in res.items()}}

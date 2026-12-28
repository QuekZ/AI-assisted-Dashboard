"""Tests für die KI-Bausteine, die ohne Sprachmodell laufen:
Datenwerkzeuge der Agenten, Faktencheck, Gedächtnis, JSON-Parser und Report-Reparatur."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _env import server  # noqa: F401  (setzt sys.path)
from ai import agents, datatools as dt, llm, memory

COLUMNS = [{"name": "Datum", "type": "date"}, {"name": "Produkt", "type": "string"},
           {"name": "Region", "type": "string"}, {"name": "Umsatz", "type": "number"}]
ROWS = [
    {"Datum": "2026-10-05", "Produkt": "CodeNest IDE", "Region": "Süd", "Umsatz": 100.0},
    {"Datum": "2026-11-10", "Produkt": "CodeNest IDE", "Region": "Nord", "Umsatz": 300.0},
    {"Datum": "2026-11-20", "Produkt": "TaskPilot Pro", "Region": "Süd", "Umsatz": 50.0},
    {"Datum": "2026-12-01", "Produkt": "TaskPilot Pro", "Region": "Nord", "Umsatz": 150.0},
]
SOURCE = {"id": "src_shop", "name": "Shop-Verkäufe", "type": "upload"}


def make_ctx(rules=None, report=None):
    return dt.DataContext([SOURCE], lambda src: {"columns": COLUMNS, "rows": ROWS}, report, rules)


class FilterAndAggregateTest(unittest.TestCase):
    def test_filter_operators(self):
        f = lambda *rules: len(dt.apply_filters(ROWS, [dict(zip(("column", "op", "value"), r)) for r in rules]))  # noqa: E731
        self.assertEqual(f(("Region", "=", "Süd")), 2)
        self.assertEqual(f(("Region", "!=", "Süd")), 2)
        self.assertEqual(f(("Umsatz", ">", "100")), 2)
        self.assertEqual(f(("Umsatz", ">=", "100,0")), 3)          # deutsches Komma im Filterwert
        self.assertEqual(f(("Produkt", "enthält", "pilot")), 2)
        self.assertEqual(f(("Produkt", "in", "CodeNest IDE, Gibtsnicht")), 2)
        self.assertEqual(f(("Datum", ">=", "2026-11-01"), ("Datum", "<=", "2026-11-30")), 2)
        self.assertEqual(f(("Region", "=", "")), 4)                 # leere Filter werden ignoriert

    def test_partial_date_equals_whole_month_or_year(self):
        self.assertEqual(len(dt.apply_filters(ROWS, [{"column": "Datum", "op": "=", "value": "2026-11"}])), 2)
        self.assertEqual(len(dt.apply_filters(ROWS, [{"column": "Datum", "op": "=", "value": "2026"}])), 4)

    def test_date_key(self):
        self.assertEqual(dt.date_key("2026-11-20", "month"), "2026-11")
        self.assertEqual(dt.date_key("2026-11-20", "quarter"), "2026-Q4")
        self.assertEqual(dt.date_key("2026-02-03", "quarter"), "2026-Q1")
        self.assertEqual(dt.date_key("2026-11-20", "year"), "2026")
        self.assertEqual(dt.date_key("keindatum", "month"), "keindatum")

    def test_reduce(self):
        vals = [1, 2, 3, None, "x"]
        self.assertEqual(dt.reduce(vals, "sum"), 6)
        self.assertEqual(dt.reduce(vals, "avg"), 2)
        self.assertEqual(dt.reduce(vals, "count"), 5)
        self.assertEqual(dt.reduce(vals, "min"), 1)
        self.assertEqual(dt.reduce(vals, "max"), 3)
        self.assertIsNone(dt.reduce([None], "avg"))

    def test_aggregate_by_month_is_sorted_chronologically(self):
        res = dt.aggregate(ROWS, "Datum", ["Umsatz"], "sum", "month", sort="none")
        self.assertEqual(res["labels"], ["2026-10", "2026-11", "2026-12"])
        self.assertEqual(res["series"][0]["values"], [100.0, 350.0, 150.0])

    def test_aggregate_sort_limit_and_count(self):
        res = dt.aggregate(ROWS, "Produkt", ["Umsatz"], "sum", sort="value-desc", limit=1)
        self.assertEqual(res["labels"], ["CodeNest IDE"])
        self.assertEqual(res["groups"], 2)
        count = dt.aggregate(ROWS, "Region", [], "sum")
        self.assertEqual(count["series"][0]["name"], "Anzahl")
        self.assertEqual(sorted(count["series"][0]["values"]), [2, 2])

    def test_resolve_column_is_tolerant(self):
        self.assertEqual(dt.resolve_column("umsatz", COLUMNS), "Umsatz")
        self.assertEqual(dt.resolve_column("sum(Umsatz)", COLUMNS), "Umsatz")
        self.assertEqual(dt.resolve_column("Prodkt", COLUMNS), "Produkt")
        self.assertIsNone(dt.resolve_column("Umsatz", COLUMNS, "date"))
        with self.assertRaises(dt.ToolError):
            dt.require_column("Gewinn", COLUMNS, "Kennzahl", "number")


class DataContextAndToolsTest(unittest.TestCase):
    def test_period_rule_uses_first_date_column(self):
        ctx = make_ctx([{"column": "@date", "op": ">=", "value": "2026-11-01"}, {"column": "Fehlt", "op": "=", "value": "x"}])
        t = ctx.table(ctx.source("src_shop"))
        self.assertEqual(len(t["rows"]), 3)
        self.assertEqual(t["total"], 4)
        self.assertIn("Zeitraum", ctx.filter_text())

    def test_source_lookup_by_name(self):
        ctx = make_ctx()
        self.assertEqual(ctx.source("Shop-Verkäufe")["id"], "src_shop")
        self.assertEqual(ctx.source("")["id"], "src_shop")          # nur eine Quelle -> eindeutig
        with self.assertRaises(dt.ToolError):
            ctx.source("unbekannt")

    def test_query_tool_returns_shares_and_total(self):
        out = dt.run_tool(make_ctx(), "query_data", {"source": "src_shop", "dimension": "Region", "measures": ["Umsatz"]})
        self.assertEqual(out["total"], 600)
        by_region = {r["Region"]: r for r in out["result"]}
        self.assertEqual(by_region["Nord"]["Umsatz"], 450)
        self.assertEqual(by_region["Nord"]["Anteil %"], 75.0)

    def test_tool_errors_are_returned_not_raised(self):
        ctx = make_ctx()
        self.assertIn("error", dt.run_tool(ctx, "gibtsnicht", {}))
        self.assertIn("error", dt.run_tool(ctx, "query_data", {"source": "src_shop", "dimension": "Farbe"}))
        # Kaputte Argumente eines Modells werden wie "keine Argumente" behandelt -> Gesamtzahl der Zeilen
        self.assertEqual(dt.run_tool(ctx, "query_data", "kein dict")["result"], [{"Gruppe": "Gesamt", "Anzahl": 4}])

    def test_fact_check(self):
        evidence = [{"result": [{"Umsatz": 1234567.0}, {"Anteil %": 75.0}]}]
        ok = dt.fact_check("Der Umsatz lag bei 1.234.567 € (75 % Anteil) im Jahr 2026.", evidence)
        self.assertEqual(ok["unverified"], [])
        self.assertEqual(ok["checked"], 2)                          # Jahreszahl wird nicht geprüft
        bad = dt.fact_check("Der Umsatz lag bei 9.999.999 €.", evidence)
        self.assertEqual(len(bad["unverified"]), 1)
        self.assertTrue(dt.fact_check("Rund 1,2 Mio. Umsatz.", evidence)["unverified"] == [])


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ds_mem_"))
        memory.init(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_remember_and_prompt(self):
        answer = "## Kurzfazit\nUmsatz wächst.\n\n## Erkenntnisse\n- Süd vorne\n\n## Details\nsehr lang"
        info = memory.remember("ecommerce", "E-Commerce", answer, question="Wie läuft es?", report="Vertrieb",
                               filters="Region = Süd", model="qwen3:8b")
        self.assertEqual(info["entries"], 1)
        prompt = memory.for_prompt("ecommerce")
        self.assertIn("Kurzfazit", prompt)
        self.assertIn("Region = Süd", prompt)
        self.assertNotIn("sehr lang", prompt)                       # nur die ersten Abschnitte werden gespeichert

    def test_notes_and_clearing(self):
        memory.write("ux", "# Gedächtnis\n\nZielgruppe: KMU")
        self.assertTrue(memory.info("ux")["hasNotes"])
        self.assertIn("Zielgruppe: KMU", memory.for_prompt("ux"))
        memory.write("ux", "")
        self.assertEqual(memory.for_prompt("ux"), "")
        self.assertFalse(Path(memory.info("ux")["file"]).exists())

    def test_agent_ids_are_validated(self):
        with self.assertRaises(ValueError):
            memory.path("../geheim")


class LlmHelpersTest(unittest.TestCase):
    def test_parse_json_loose(self):
        self.assertEqual(llm.parse_json_loose('{"a": 1}'), {"a": 1})
        self.assertEqual(llm.parse_json_loose('```json\n{"a": 2}\n```'), {"a": 2})
        self.assertEqual(llm.parse_json_loose('Hier der Report: {"a": 3} – fertig.'), {"a": 3})
        with self.assertRaises(ValueError):
            llm.parse_json_loose("gar kein json")

    def test_unreachable_ollama_raises_llm_error(self):
        with self.assertRaises(llm.LLMError):
            llm.list_models("http://127.0.0.1:9")


class RepairReportTest(unittest.TestCase):
    def test_model_draft_is_repaired_against_real_columns(self):
        draft = {
            "name": "KI-Report",
            "widgets": [
                {"type": "Balken", "title": "Umsatz je Produkt", "dimension": "produkt", "measures": ["umsatz"]},
                {"type": "kpi", "title": "Umsatz pro Monat", "options": {"measure": "Umsatz"}},
                {"type": "hologramm", "title": "Gibt es nicht"},
            ],
            "report_filters": ["region", "Umsatz"],
        }
        report, issues = agents.repair_report(draft, make_ctx())
        types = [w["type"] for w in report["widgets"]]
        self.assertNotIn("hologramm", types)
        self.assertIn("line", types)                                # Zeitverlauf-KPI -> Liniendiagramm
        for w in report["widgets"]:
            self.assertEqual(w["source"], "src_shop")
            self.assertTrue(1 <= w["w"] <= 12 and 1 <= w["h"] <= 12)
        bar = next(w for w in report["widgets"] if w["title"] == "Umsatz je Produkt")
        self.assertEqual(bar["options"].get("dimension"), "Produkt")
        self.assertEqual([f["column"] for f in report["filters"]], ["Region"])
        self.assertTrue(any("hologramm" in i for i in issues))


class FactCheckTest(unittest.TestCase):
    def check(self, answer, *evidence, **kw):
        r = dt.fact_check(answer, list(evidence), **kw)
        return r["unverified"], r["direction"], r["remembered"]

    def test_percentages_need_a_percentage_as_evidence(self):
        self.assertEqual(self.check("Der Anteil liegt bei 45,0 %.", {"Umsatz": 45.0})[0], ["45,0"])
        self.assertEqual(self.check("Der Anteil liegt bei 45,0 %.", {"Anteil %": 45.0}), ([], [], []))
        self.assertEqual(self.check("Conversion: 2,3 %.", {"measure": "Conversion %", "aktuell": 2.3}), ([], [], []))
        self.assertEqual(self.check("Ein Plus von 7 %.", {"Anteil %": 45.0})[0], ["7"], "kleine Prozentwerte werden geprüft")

    def test_precision_follows_the_written_number(self):
        ev = {"Umsatz": 712817}
        for text in ("712.817 €", "713.000 €.", "0,71 Mio. €", "rund 710.000 €"):
            with self.subTest(text=text):
                self.assertEqual(self.check(text, ev), ([], [], []))
        self.assertEqual(self.check("715.000 €", ev)[0], ["715.000"])
        self.assertEqual(self.check("Umsatz 1.234.567.", {"Umsatz": 1234567}), ([], [], []), "Punkt am Satzende")

    def test_direction_must_match(self):
        down = {"wachstum_%": -23.4}
        for text in ("Der Umsatz stieg um 23,4 %.", "Ein Plus von 23,4 %", "Der Umsatz ist um **23,4 %** gestiegen", "+23,4 %", "23,4 % mehr Umsatz"):
            with self.subTest(text=text):
                self.assertEqual(self.check(text, down)[1], ["23,4"])
        for text in ("Der Umsatz sank um 23,4 %.", "Rückgang von 23,4 %", "um 23,4 % gesunken", "\u221223,4 %", "23,4 % weniger Umsatz"):
            with self.subTest(text=text):
                self.assertEqual(self.check(text, down), ([], [], []))

    def test_months_are_no_evidence(self):
        self.assertEqual(self.check("Es waren 16 % Rabatt.", "- Rabatt %: Zeitraum 2026-11-16 bis 2026-12-16")[0], ["16"])

    def test_numbers_from_memory_are_reported_separately(self):
        mem = "## Analyse vom 2026-11-01\nDer Umsatz lag bei 45.300 €."
        self.assertEqual(self.check("Früher 45.300 €, heute 50.100 €.", {"Umsatz": 50100}, remembered=mem), ([], [], ["45.300"]))

    def test_invented_number_is_not_confirmed_by_repeating_it(self):
        history = [{"q": "?", "a": "Es sind 98.765 € bei 150 € Umsatz.", "unverified": ["98.765"]}]
        events = []
        answer = {"content": "Wie gesagt 98.765 €, davon 150 €.", "tool_calls": [], "thinking": "", "stats": {}}
        widget = {"type": "kpi", "title": "x", "source": "src_shop", "options": {}}
        with mock.patch.object(agents, "chat", return_value=answer), mock.patch.object(agents, "model_info", return_value=None):
            agents.run_widget(widget, None, "?", history, make_ctx(), {"model": "m", "url": ""}, events.append)
        check = next(e for e in events if e["type"] == "final")["factcheck"]
        self.assertEqual((check["unverified"], check["verified"]), (["98.765"], 1))


class PeriodContextTest(unittest.TestCase):
    RULES = [{"column": "@date", "op": ">=", "value": "2026-11-15"}, {"column": "@date", "op": "<=", "value": "2026-12-02T23:59:59"}]

    def test_compare_periods_uses_full_months_outside_the_selected_range(self):
        res = dt.run_tool(make_ctx(self.RULES), "compare_periods", {"source": "src_shop", "measure": "Umsatz"})
        self.assertEqual((res["perioden"]["aktuell"], res["aktuell"], res["vorperiode"]), ("2026-11", 350, 100))
        self.assertEqual(len(make_ctx(self.RULES).table(SOURCE)["rows"]), 2)      # sonst gilt weiter der Zeitraum

    def test_filter_text_keeps_full_values(self):
        rules = [{"column": "Produkt", "op": "=", "value": "DataLens Analytics"}, *self.RULES]
        self.assertEqual(make_ctx(rules).filter_text(), "Produkt = DataLens Analytics, Zeitraum >= 2026-11-15, Zeitraum <= 2026-12-02")


if __name__ == "__main__":
    unittest.main()

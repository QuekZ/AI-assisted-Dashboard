"""Prüft die mitgelieferten Reports: Jede Datenquelle und jede verwendete Spalte muss es wirklich geben."""
import json
import re
import unittest

from _env import ROOT

DATA = ROOT / "data"
COLUMN_OPTIONS = ("dimension", "measure", "seriesBy", "xColumn", "yColumn", "trendColumn")
LIST_OPTIONS = ("measures", "columns")


def widget_types_from_js() -> set[str]:
    """Liest die Widget-Typen aus static/js/widgets.js (Registry `const TYPES = { kpi: {...}, ... }`)."""
    src = (ROOT / "static" / "js" / "widgets.js").read_text(encoding="utf-8")
    block = src[src.index("const TYPES = {"):]
    return set(re.findall(r"^    (\w+): \{ label:", block, re.M))


class DemoReportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {s["id"]: s for s in json.loads((DATA / "sources.json").read_text(encoding="utf-8"))}
        cls.reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((DATA / "reports").glob("*.json"))]
        cls.types = widget_types_from_js()

    def test_there_are_demo_reports_and_widget_types(self):
        self.assertGreaterEqual(len(self.reports), 1)
        self.assertGreaterEqual(len(self.types), 10)

    def test_uploaded_source_files_exist(self):
        for s in self.sources.values():
            if s.get("file"):
                with self.subTest(source=s["id"]):
                    self.assertTrue((DATA / "uploads" / s["file"]).is_file())

    def test_widgets_reference_existing_sources_and_columns(self):
        for rep in self.reports:
            for w in rep["widgets"]:
                with self.subTest(report=rep["id"], widget=w.get("title")):
                    self.assertIn(w["type"], self.types)
                    self.assertTrue(1 <= w["w"] <= 12 and 1 <= w["h"] <= 12)
                    if w["type"] == "text":
                        continue
                    self.assertIn(w["source"], self.sources)
                    cols = {c["name"] for c in self.sources[w["source"]]["columns"]}
                    o = w.get("options", {})
                    used = [o[k] for k in COLUMN_OPTIONS if o.get(k)]
                    used += [c for k in LIST_OPTIONS for c in o.get(k) or []]
                    used += [f["column"] for f in w.get("filters", []) if f.get("column")]
                    for col in used:
                        self.assertIn(col, cols, f"Spalte '{col}' fehlt in Quelle {w['source']}")

    def test_report_filters_exist_in_a_used_source(self):
        for rep in self.reports:
            used = {w["source"] for w in rep["widgets"] if w.get("source")}
            cols = {c["name"] for sid in used for c in self.sources[sid]["columns"]}
            for f in rep.get("filters", []):
                with self.subTest(report=rep["id"], filter=f["column"]):
                    self.assertIn(f["column"], cols)

    def test_example_bundle_is_importable(self):
        bundle = json.loads((ROOT / "beispiele" / "Beispiel_Alle_Widgets.report.json").read_text(encoding="utf-8"))
        self.assertEqual(bundle["format"], "dashboard-studio-report")
        self.assertTrue(bundle["sources"])
        self.assertTrue(all(s.get("content") or s.get("url") or s.get("contentBase64") for s in bundle["sources"]))
        used_types = {w["type"] for w in bundle["report"]["widgets"]}
        self.assertEqual(used_types, self.types, "Der Beispiel-Report soll jeden Widget-Typ einmal zeigen")


if __name__ == "__main__":
    unittest.main()

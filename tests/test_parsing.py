"""Tests für die Daten-Parser des Servers (CSV, JSON, Typerkennung, Google-Sheets-Links)."""
import unittest
from datetime import date

from _env import server


class ParseValueTest(unittest.TestCase):
    def test_integers_and_floats(self):
        self.assertEqual(server.parse_value("42"), 42)
        self.assertEqual(server.parse_value("-7"), -7)
        self.assertEqual(server.parse_value("3.5"), 3.5)

    def test_german_number_format(self):
        self.assertEqual(server.parse_value("1.234,56"), 1234.56)
        self.assertEqual(server.parse_value("12,5"), 12.5)
        self.assertEqual(server.parse_value("1.000.000"), 1000000.0)

    def test_english_thousands_separator(self):
        self.assertEqual(server.parse_value("1,234.5"), 1234.5)

    def test_currency_and_percent_signs_are_ignored(self):
        self.assertEqual(server.parse_value("99,90 €"), 99.9)
        self.assertEqual(server.parse_value("15 %"), 15)

    def test_text_and_empty_values(self):
        self.assertEqual(server.parse_value("NB-10023"), "NB-10023")
        self.assertIsNone(server.parse_value("   "))
        self.assertIsNone(server.parse_value(None))

    def test_german_date_is_normalized_to_iso(self):
        self.assertEqual(server.normalize_date("05.03.2026"), "2026-03-05")
        self.assertEqual(server.normalize_date("2026-03-05"), "2026-03-05")
        self.assertEqual(server.normalize_date(12), 12)


class ParseCsvTest(unittest.TestCase):
    def test_semicolon_csv_with_german_formats(self):
        text = "\ufeffDatum;Produkt;Umsatz\n01.02.2026;CodeNest IDE;1.234,50\n02.02.2026;TaskPilot Pro;99,00\n"
        data = server.parse_csv_text(text)
        self.assertEqual([c["name"] for c in data["columns"]], ["Datum", "Produkt", "Umsatz"])
        self.assertEqual({c["name"]: c["type"] for c in data["columns"]},
                         {"Datum": "date", "Produkt": "string", "Umsatz": "number"})
        self.assertEqual(data["rows"][0], {"Datum": "2026-02-01", "Produkt": "CodeNest IDE", "Umsatz": 1234.5})

    def test_comma_csv_with_iso_dates(self):
        data = server.parse_csv_text("date,value\n2026-01-01,1.5\n2026-01-02,2\n")
        self.assertEqual(data["rows"][1], {"date": "2026-01-02", "value": 2})
        self.assertEqual(data["columns"][0]["type"], "date")

    def test_tab_separated(self):
        data = server.parse_csv_text("a\tb\nx\t1\n")
        self.assertEqual(data["rows"], [{"a": "x", "b": 1}])

    def test_duplicate_and_empty_headers_get_unique_names(self):
        data = server.parse_csv_text("Wert;Wert;\n1;2;3\n")
        self.assertEqual([c["name"] for c in data["columns"]], ["Wert", "Wert_", "Spalte 3"])

    def test_short_rows_and_blank_lines(self):
        data = server.parse_csv_text("a;b;c\n1;2\n\n4;5;6\n")
        self.assertEqual(len(data["rows"]), 2)
        self.assertIsNone(data["rows"][0]["c"])

    def test_empty_text(self):
        self.assertEqual(server.parse_csv_text(""), {"columns": [], "rows": []})


class AmbiguousNumbersTest(unittest.TestCase):
    """„1.234“ ist deutsch 1234 und englisch 1,234 – entscheidend sind Spalte, Datei und Trennzeichen."""

    def column(self, text, name):
        return [r[name] for r in server.parse_csv_text(text)["rows"]]

    def test_german_thousands_in_semicolon_file(self):
        self.assertEqual(self.column("Produkt;Umsatz\nA;1.234\nB;12.500\nC;900\n", "Umsatz"), [1234, 12500, 900])

    def test_decimal_comma_in_same_column_decides(self):
        self.assertEqual(self.column("a\tb\n1.234\tx\n0,5\ty\n", "a"), [1234, 0.5])

    def test_other_column_decides_when_column_is_ambiguous(self):
        self.assertEqual(self.column("a\tb\n1.234\t7,5\n2.000\t8,5\n", "a"), [1234, 2000])

    def test_english_file_keeps_decimal_point(self):
        text = 'name,ratio,total\nx,1.234,"1,234"\ny,2.5,"12,500"\n'
        self.assertEqual(self.column(text, "ratio"), [1.234, 2.5])
        self.assertEqual(self.column(text, "total"), [1234, 12500])

    def test_english_decimals_in_semicolon_file(self):
        self.assertEqual(self.column("a;b\n1.234;x\n2.5;y\n", "a"), [1.234, 2.5])

    def test_postal_codes_keep_leading_zeros(self):
        data = server.parse_csv_text("PLZ;Umsatz\n01067;1,5\n80331;2\n")
        self.assertEqual([r["PLZ"] for r in data["rows"]], ["01067", "80331"])
        self.assertEqual(data["columns"][0]["type"], "string")

    def test_long_ids_stay_exact(self):
        self.assertEqual(self.column("id;x\n12345678901234567890;1\n", "id"), ["12345678901234567890"])

    def test_json_strings(self):
        rows = server.parse_json_records([{"plz": "01067", "x": "1.234"}, {"plz": "80331", "x": 2}])["rows"]
        self.assertEqual(rows, [{"plz": "01067", "x": 1.234}, {"plz": "80331", "x": 2}])


class DemoDatesTest(unittest.TestCase):
    def test_dates_move_up_to_yesterday_in_both_formats(self):
        text = "Datum;Bis\n2026-12-16;15.12.2026\n2026-11-30;01.12.2026\n"
        self.assertEqual(server.shift_demo_dates(text, date(2027, 1, 7)),
                         "Datum;Bis\n2027-01-06;05.01.2027\n2026-12-21;22.12.2026\n")

    def test_current_data_and_text_without_dates_stay_unchanged(self):
        self.assertEqual(server.shift_demo_dates("2026-12-16", date(2026, 12, 17)), "2026-12-16")
        self.assertEqual(server.shift_demo_dates("a;b\n1;2"), "a;b\n1;2")


class ParseJsonTest(unittest.TestCase):
    def test_records_path_and_nested_values(self):
        payload = {"data": {"items": [{"id": 1, "tags": ["a"], "datum": "01.01.2026"}, {"id": 2, "tags": []}]}}
        data = server.parse_json_records(payload, "data.items")
        self.assertEqual(len(data["rows"]), 2)
        self.assertEqual(data["rows"][0]["tags"], '["a"]')            # Listen werden zu JSON-Text
        self.assertEqual(data["rows"][0]["datum"], "2026-01-01")
        self.assertIn("id", [c["name"] for c in data["columns"]])

    def test_first_list_in_object_is_used_without_path(self):
        data = server.parse_json_records({"meta": 1, "results": [{"x": 1}]})
        self.assertEqual(data["rows"], [{"x": 1}])

    def test_list_of_scalars(self):
        self.assertEqual(server.parse_json_records([1, 2])["rows"], [{"value": 1}, {"value": 2}])

    def test_invalid_path_raises(self):
        with self.assertRaises(ValueError):
            server.parse_json_records({"a": 5}, "a")


class GoogleSheetsUrlTest(unittest.TestCase):
    def test_edit_link_with_gid(self):
        url = "https://docs.google.com/spreadsheets/d/ABC_123/edit#gid=456"
        self.assertEqual(server.google_sheet_csv_url(url),
                         "https://docs.google.com/spreadsheets/d/ABC_123/export?format=csv&gid=456")

    def test_link_without_gid_uses_first_sheet(self):
        self.assertTrue(server.google_sheet_csv_url("https://docs.google.com/spreadsheets/d/XYZ/edit").endswith("gid=0"))

    def test_published_link(self):
        url = "https://docs.google.com/spreadsheets/d/e/2PACX-1/pubhtml"
        self.assertIn("/d/e/2PACX-1/pub?output=csv", server.google_sheet_csv_url(url))

    def test_csv_link_is_kept(self):
        url = "https://docs.google.com/spreadsheets/d/e/X/pub?output=csv"
        self.assertEqual(server.google_sheet_csv_url(url), url)

    def test_invalid_link(self):
        with self.assertRaises(ValueError):
            server.google_sheet_csv_url("https://example.com/sheet")


class HelpersTest(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(server.slugify("Vertrieb – Übersicht 2026"), "vertrieb-uebersicht-2026")
        self.assertEqual(server.slugify("!!!"), "report")

    def test_only_http_urls_are_fetched(self):
        with self.assertRaises(ValueError):
            server.http_get("file:///etc/passwd")

    def test_decode_falls_back_to_cp1252(self):
        self.assertEqual(server.decode("Größe".encode("cp1252")), "Größe")


if __name__ == "__main__":
    unittest.main()

"""Tests für die Excel- und SQLite-Anbindung (connectors.py)."""
import io
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from _env import server  # noqa: F401  (setzt sys.path)
import connectors


def make_xlsx(rows_xml: str, shared: list[str], sheet_name: str = "Daten") -> bytes:
    """Baut eine minimale, gültige .xlsx-Datei im Speicher (Stil 1 = Datumsformat 14)."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel_ns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    files = {
        "xl/workbook.xml": f'<workbook {ns} {rel_ns}><sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/>'
                           f'<sheet name="Leer" sheetId="2" r:id="rId2"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                      '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                                      '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst {ns}>' + "".join(f"<si><t>{s}</t></si>" for s in shared) + "</sst>",
        "xl/styles.xml": f'<styleSheet {ns}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": f"<worksheet {ns}><sheetData>{rows_xml}</sheetData></worksheet>",
        "xl/worksheets/sheet2.xml": f"<worksheet {ns}><sheetData/></worksheet>",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, xml in files.items():
            z.writestr(name, xml)
    return buf.getvalue()


SHARED = ["Produkt", "Datum", "Umsatz", "Aktiv", "CodeNest IDE"]
ROWS = (
    '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c></row>'
    '<row r="2"><c r="A2" t="s"><v>4</v></c><c r="B2" s="1"><v>46023</v></c><c r="C2"><v>1234.5</v></c><c r="D2" t="b"><v>1</v></c></row>'
    '<row r="3"><c r="A3" t="inlineStr"><is><t>TaskPilot Pro</t></is></c><c r="C3"><v>99</v></c></row>'
)


class ExcelTest(unittest.TestCase):
    def test_reads_header_values_dates_and_booleans(self):
        data = connectors.read_xlsx(make_xlsx(ROWS, SHARED))
        self.assertEqual(data["header"], ["Produkt", "Datum", "Umsatz", "Aktiv"])
        self.assertEqual(data["sheet"], "Daten")
        self.assertEqual(data["sheets"], ["Daten", "Leer"])
        first, second = data["rows"]
        self.assertEqual(first, {"Produkt": "CodeNest IDE", "Datum": "2026-01-01", "Umsatz": 1234.5, "Aktiv": "Ja"})
        self.assertEqual(second["Produkt"], "TaskPilot Pro")     # Inline-Text
        self.assertEqual(second["Umsatz"], 99)                   # ganze Zahl bleibt int
        self.assertIsNone(second["Datum"])                       # fehlende Zelle

    def test_server_infers_column_types(self):
        data = server.read_excel(make_xlsx(ROWS, SHARED))
        types = {c["name"]: c["type"] for c in data["columns"]}
        self.assertEqual(types["Umsatz"], "number")
        self.assertEqual(types["Datum"], "date")

    def test_selecting_an_empty_sheet(self):
        data = connectors.read_xlsx(make_xlsx(ROWS, SHARED), "Leer")
        self.assertEqual(data["rows"], [])

    def test_invalid_file(self):
        with self.assertRaises(ValueError):
            connectors.read_xlsx(b"kein zip")


class SqliteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ds_sqlite_"))
        self.db = self.tmp / "shop.sqlite"
        con = sqlite3.connect(self.db)
        con.executescript("""
            CREATE TABLE bestellungen (id INTEGER, datum TEXT, produkt TEXT, umsatz REAL);
            INSERT INTO bestellungen VALUES (1, '01.02.2026', 'CodeNest IDE', 149.0),
                                            (2, '2026-02-02', 'TaskPilot Pro', 79.0);
            CREATE VIEW umsatz_je_produkt AS SELECT produkt, SUM(umsatz) AS summe FROM bestellungen GROUP BY produkt;
        """)
        con.commit()
        con.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_lists_tables_and_views(self):
        self.assertEqual(connectors.sqlite_tables(self.db), ["bestellungen", "umsatz_je_produkt"])

    def test_reads_first_table_by_default(self):
        data = connectors.read_sqlite(self.db, normalize_date=server.normalize_date)
        self.assertEqual(data["table"], "bestellungen")
        self.assertEqual(data["header"], ["id", "datum", "produkt", "umsatz"])
        self.assertEqual(data["rows"][0]["datum"], "2026-02-01")

    def test_custom_select_query(self):
        data = connectors.read_sqlite(self.db, query="SELECT produkt, umsatz FROM bestellungen WHERE umsatz > 100;")
        self.assertEqual(data["rows"], [{"produkt": "CodeNest IDE", "umsatz": 149.0}])
        self.assertEqual(data["table"], "")

    def test_only_single_select_statements_are_allowed(self):
        for q in ("DELETE FROM bestellungen", "SELECT 1; DROP TABLE bestellungen", "UPDATE bestellungen SET umsatz = 0"):
            with self.subTest(query=q), self.assertRaises(ValueError):
                connectors.read_sqlite(self.db, query=q)
        self.assertEqual(len(connectors.read_sqlite(self.db)["rows"]), 2)   # nichts wurde verändert

    def test_database_is_opened_read_only(self):
        con = connectors._connect(self.db)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("DELETE FROM bestellungen")
        finally:
            con.close()

    def test_missing_or_invalid_file(self):
        with self.assertRaises(ValueError):
            connectors.read_sqlite(self.tmp / "fehlt.sqlite")
        bad = self.tmp / "kaputt.sqlite"
        bad.write_bytes(b"das ist keine datenbank" * 50)
        with self.assertRaises(ValueError):
            connectors.read_sqlite(bad)


if __name__ == "__main__":
    unittest.main()

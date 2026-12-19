"""
Zusätzliche Datenquellen (nur Standardbibliothek)
=================================================

* Excel (.xlsx) – wird direkt aus dem ZIP/XML gelesen, ohne openpyxl.
* SQLite        – Datenbankdatei, wahlweise eine Tabelle/View oder eine eigene SELECT-Abfrage.

Beide liefern dasselbe Format wie der CSV-Parser: {"columns": [...], "rows": [...]}.
Die Typerkennung (Zahl/Datum/Text) übernimmt der Aufrufer über infer_columns().
"""

from __future__ import annotations

import io
import re
import sqlite3
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_ROWS = 200_000

# --------------------------------------------------------------------------- #
# Excel (.xlsx)
# --------------------------------------------------------------------------- #
# Eingebaute Excel-Zahlenformate, die ein Datum/eine Uhrzeit darstellen
_BUILTIN_DATE_FORMATS = set(range(14, 23)) | {45, 46, 47}
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col_index(ref: str) -> int:
    """'B12' -> 1"""
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def _is_date_format(code: str) -> bool:
    code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", code or "").lower()   # Texte, Farben, Escapes entfernen
    return bool(re.search(r"[dmyhs]", code)) and "general" not in code


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iterfind(".//{*}t"))


class Workbook:
    def __init__(self, raw: bytes):
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile as exc:
            raise ValueError("Keine gültige Excel-Datei (.xlsx). Ältere .xls-Dateien bitte als .xlsx speichern.") from exc
        names = set(self.zip.namelist())
        if "xl/workbook.xml" not in names:
            raise ValueError("Keine gültige Excel-Datei (.xlsx).")
        wb = ET.fromstring(self.zip.read("xl/workbook.xml"))
        pr = wb.find("{*}workbookPr")
        self.epoch = datetime(1904, 1, 1) if pr is not None and pr.get("date1904") in ("1", "true") else datetime(1899, 12, 30)

        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for r in ET.fromstring(self.zip.read("xl/_rels/workbook.xml.rels")):
                target = r.get("Target", "").lstrip("/")
                rels[r.get("Id")] = target if target.startswith("xl/") else "xl/" + target
        self.sheets = []
        for i, s in enumerate(wb.iterfind(".//{*}sheet")):
            path = rels.get(s.get(_REL_NS)) or f"xl/worksheets/sheet{i + 1}.xml"
            if path in names:
                self.sheets.append({"name": s.get("name"), "path": path})
        if not self.sheets:
            raise ValueError("Die Excel-Datei enthält keine Tabellenblätter.")

        self.strings = []
        if "xl/sharedStrings.xml" in names:
            self.strings = [_text(si) for si in ET.fromstring(self.zip.read("xl/sharedStrings.xml")).iterfind("{*}si")]

        self.date_styles = set()
        if "xl/styles.xml" in names:
            st = ET.fromstring(self.zip.read("xl/styles.xml"))
            custom = {int(f.get("numFmtId")): f.get("formatCode", "") for f in st.iterfind(".//{*}numFmt")}
            xfs = st.find("{*}cellXfs")
            for idx, xf in enumerate(xfs if xfs is not None else []):
                fid = int(xf.get("numFmtId", 0))
                if fid in _BUILTIN_DATE_FORMATS or (fid in custom and _is_date_format(custom[fid])):
                    self.date_styles.add(idx)

    def _date(self, serial: float) -> str:
        d = self.epoch + timedelta(seconds=round(serial * 86400))   # auf Sekunden runden (Float-Ungenauigkeit)
        if abs(serial - round(serial)) < 1e-9:
            return d.strftime("%Y-%m-%d")
        if serial < 1:   # reine Uhrzeit
            return d.strftime("%H:%M")
        return d.strftime("%Y-%m-%d %H:%M")

    def _cell(self, c):
        t = c.get("t", "n")
        if t == "inlineStr":
            el = c.find("{*}is")
            return _text(el) if el is not None else None
        v = c.find("{*}v")
        if v is None or v.text is None:
            return None
        raw = v.text
        if t == "s":
            i = int(raw)
            return self.strings[i] if i < len(self.strings) else None
        if t in ("str", "e"):
            return None if t == "e" else raw
        if t == "b":
            return "Ja" if raw == "1" else "Nein"
        try:
            num = float(raw)
        except ValueError:
            return raw
        if int(c.get("s", 0)) in self.date_styles:
            return self._date(num)
        return int(num) if num.is_integer() and abs(num) < 2**53 else num

    def read(self, sheet: str = "") -> tuple[str, list[list]]:
        info = next((s for s in self.sheets if s["name"] == sheet), self.sheets[0])
        grid = []
        with self.zip.open(info["path"]) as fh:
            for _, el in ET.iterparse(fh, events=("end",)):
                if el.tag.endswith("}row"):
                    row = {}
                    for c in el.iterfind("{*}c"):
                        val = self._cell(c)
                        if val is not None and val != "":
                            row[_col_index(c.get("r", "A"))] = val
                    if row:
                        width = max(row) + 1
                        grid.append([row.get(i) for i in range(width)])
                    el.clear()
                    if len(grid) > MAX_ROWS:
                        break
        return info["name"], grid


def read_xlsx(raw: bytes, sheet: str = "", parse_value=None, normalize_date=None) -> dict:
    """Liest ein Tabellenblatt. Erste nicht-leere Zeile = Spaltenüberschriften."""
    wb = Workbook(raw)
    name, grid = wb.read(sheet)
    sheets = [s["name"] for s in wb.sheets]
    if not grid:
        return {"columns": [], "rows": [], "header": [], "sheet": name, "sheets": sheets}
    width = max(len(r) for r in grid)
    header = []
    for i in range(width):
        h = grid[0][i] if i < len(grid[0]) else None
        h = str(h).strip() if h is not None else ""
        h = h or f"Spalte {i + 1}"
        while h in header:
            h += "_"
        header.append(h)
    rows = []
    for raw_row in grid[1:]:
        row = {}
        for i, h in enumerate(header):
            v = raw_row[i] if i < len(raw_row) else None
            if isinstance(v, str):
                v = parse_value(v) if parse_value else v.strip() or None
                v = normalize_date(v) if normalize_date else v
            row[h] = v
        rows.append(row)
    return {"rows": rows, "header": header, "sheet": name, "sheets": sheets}


# --------------------------------------------------------------------------- #
# SQLite
# --------------------------------------------------------------------------- #
_SELECT = re.compile(r"^\s*(select|with)\b", re.I)


def _connect(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise ValueError(f"Datenbankdatei nicht gefunden: {path}")
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1")
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Keine gültige SQLite-Datenbank: {exc}") from exc
    return con


def sqlite_tables(path: Path) -> list[str]:
    con = _connect(path)
    try:
        return [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name")]
    finally:
        con.close()


def read_sqlite(path: Path, table: str = "", query: str = "", normalize_date=None) -> dict:
    tables = sqlite_tables(path)
    query = (query or "").strip().rstrip(";")
    if query:
        if not _SELECT.match(query) or ";" in query:
            raise ValueError("Nur eine einzelne SELECT-Abfrage ist erlaubt.")
        sql = query
    else:
        if not tables:
            raise ValueError("Die Datenbank enthält keine Tabellen.")
        table = table if table in tables else tables[0]
        sql = 'SELECT * FROM "{}"'.format(table.replace('"', '""'))
    con = _connect(path)
    try:
        cur = con.execute(sql)
        header = []
        for d in cur.description or []:
            h = str(d[0]) or f"Spalte {len(header) + 1}"
            while h in header:
                h += "_"
            header.append(h)
        rows = []
        for rec in cur.fetchmany(MAX_ROWS):
            row = {}
            for h, v in zip(header, rec):
                if isinstance(v, bytes):
                    v = f"<{len(v)} Bytes>"
                elif isinstance(v, str):
                    v = v.strip() or None
                    v = normalize_date(v) if normalize_date else v
                row[h] = v
            rows.append(row)
    except sqlite3.Error as exc:
        raise ValueError(f"SQL-Fehler: {exc}") from exc
    finally:
        con.close()
    return {"rows": rows, "header": header, "table": "" if query else table, "tables": tables}

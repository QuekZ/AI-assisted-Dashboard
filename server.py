"""
Dashboard Studio – lokaler Server
=================================

Reiner Python-Standardbibliotheks-Server (keine Abhängigkeiten).

Aufgaben:
  * liefert das Frontend (static/) aus
  * speichert Reports als JSON-Dateien (data/reports/)
  * verwaltet Datenquellen (CSV-Upload, CSV-Link, Google Sheets, JSON-API)
  * lädt externe Daten serverseitig (umgeht CORS) und normalisiert sie
    in ein einheitliches Tabellenformat {columns, rows}

Start:  python server.py   ->  http://127.0.0.1:8000
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import connectors
from ai import agents as ai_agents
from ai import datatools as ai_data
from ai import llm as ai_llm
from ai import memory as ai_memory

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
REPORTS_DIR = DATA_DIR / "reports"
UPLOADS_DIR = DATA_DIR / "uploads"
SOURCES_FILE = DATA_DIR / "sources.json"
VERSION_FILE = ROOT / "VERSION"
AI_SETTINGS_FILE = DATA_DIR / "ai_settings.json"
AI_MEMORY_DIR = DATA_DIR / "ai_memory"

HOST = os.environ.get("DASHBOARD_HOST", "127.0.0.1")
PORT = int(os.environ.get("DASHBOARD_PORT", "8000"))
MAX_BODY = 25 * 1024 * 1024          # 25 MB
REMOTE_CACHE_SECONDS = 30            # Cache für externe Quellen
REMOTE_TIMEOUT = 20

ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
_lock = threading.Lock()
_remote_cache: dict[str, tuple[float, dict]] = {}


# --------------------------------------------------------------------------- #
# Hilfsfunktionen
# --------------------------------------------------------------------------- #
def app_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "?"
    except FileNotFoundError:
        return "?"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str = "") -> str:
    return f"{prefix}{secrets.token_hex(4)}"


def slugify(text: str) -> str:
    text = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:40] or "report"


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def ensure_dirs() -> None:
    for d in (DATA_DIR, REPORTS_DIR, UPLOADS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    if not SOURCES_FILE.exists():
        write_json(SOURCES_FILE, [])
    ai_memory.init(AI_MEMORY_DIR)


# --------------------------------------------------------------------------- #
# Datenparser
# --------------------------------------------------------------------------- #
_DE_NUMBER = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+,\d+$")
_EN_NUMBER = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T].*)?$|^\d{1,2}\.\d{1,2}\.\d{2,4}$")


def parse_value(raw):
    """Wandelt einen CSV-Zellwert in int/float/str um (dt. & engl. Zahlenformat)."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        return raw
    v = raw.strip()
    if v == "":
        return None
    s = v.replace("€", "").replace("%", "").replace("\u00a0", "").strip()
    try:
        if re.fullmatch(r"-?\d+", s):
            return int(s)
        if re.fullmatch(r"-?\d*\.\d+", s):
            return float(s)
        if _DE_NUMBER.match(s):
            return float(s.replace(".", "").replace(",", "."))
        if _EN_NUMBER.match(s):
            return float(s.replace(",", ""))
    except ValueError:
        pass
    return v


def normalize_date(v):
    """dd.mm.yyyy -> yyyy-mm-dd, damit Sortierung & Zeitachsen funktionieren."""
    if isinstance(v, str):
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", v)
        if m:
            return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return v


def infer_columns(rows: list[dict], names: list[str]) -> list[dict]:
    cols = []
    for name in names:
        values = [r.get(name) for r in rows if r.get(name) is not None][:200]
        if values and all(isinstance(x, (int, float)) for x in values):
            ctype = "number"
        elif values and all(isinstance(x, str) and _DATE.match(x) for x in values):
            ctype = "date"
        else:
            ctype = "string"
        cols.append({"name": name, "type": ctype})
    return cols


def parse_csv_text(text: str) -> dict:
    text = text.lstrip("\ufeff")
    sample = text[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    all_rows = [r for r in reader if any(c.strip() for c in r)]
    if not all_rows:
        return {"columns": [], "rows": []}
    header = []
    for i, h in enumerate(all_rows[0]):
        name = h.strip() or f"Spalte {i + 1}"
        while name in header:
            name += "_"
        header.append(name)
    rows = []
    for raw in all_rows[1:]:
        row = {}
        for i, name in enumerate(header):
            row[name] = normalize_date(parse_value(raw[i] if i < len(raw) else None))
        rows.append(row)
    return {"columns": infer_columns(rows, header), "rows": rows}


def parse_json_records(payload, records_path: str = "") -> dict:
    data = payload
    for part in [p for p in (records_path or "").split(".") if p]:
        if isinstance(data, dict):
            data = data.get(part)
        elif isinstance(data, list) and part.isdigit():
            data = data[int(part)]
        else:
            data = None
    if isinstance(data, dict):
        # erstes Array im Objekt verwenden
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    if not isinstance(data, list):
        raise ValueError("Unter dem angegebenen Pfad wurde keine Liste gefunden.")
    rows, names = [], []
    for item in data:
        if not isinstance(item, dict):
            item = {"value": item}
        flat = {}
        for k, v in item.items():
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            flat[k] = normalize_date(parse_value(v) if isinstance(v, str) else v)
            if k not in names:
                names.append(k)
        rows.append(flat)
    return {"columns": infer_columns(rows, names), "rows": rows}


def google_sheet_csv_url(url: str) -> str:
    """Macht aus jedem gängigen Google-Sheets-Link einen CSV-Export-Link."""
    if "output=csv" in url or "format=csv" in url:
        return url
    m = re.search(r"/spreadsheets/d/(e/)?([a-zA-Z0-9-_]+)", url)
    if not m:
        raise ValueError("Kein gültiger Google-Sheets-Link.")
    gid_match = re.search(r"[#&?]gid=(\d+)", url)
    gid = gid_match.group(1) if gid_match else "0"
    if m.group(1):  # "Im Web veröffentlichen"-Link
        return f"https://docs.google.com/spreadsheets/d/e/{m.group(2)}/pub?output=csv&gid={gid}"
    return f"https://docs.google.com/spreadsheets/d/{m.group(2)}/export?format=csv&gid={gid}"


def http_get(url: str, headers: dict | None = None) -> tuple[bytes, str]:
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("Nur http(s)-Links sind erlaubt.")
    req = urllib.request.Request(url, headers={"User-Agent": "DashboardStudio/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=REMOTE_TIMEOUT) as resp:
        return resp.read(MAX_BODY), resp.headers.get("Content-Type", "")


def decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Datenquellen
# --------------------------------------------------------------------------- #
SOURCE_TYPES = {"upload", "csv_url", "gsheet", "api", "xlsx", "sqlite"}
FILE_TYPES = {"upload", "xlsx", "sqlite"}     # Typen, die eine Datei in data/uploads haben können


def load_sources() -> list[dict]:
    return read_json(SOURCES_FILE, [])


def save_sources(sources: list[dict]) -> None:
    write_json(SOURCES_FILE, sources)


def get_source(source_id: str) -> dict | None:
    return next((s for s in load_sources() if s["id"] == source_id), None)


def decode_b64(body: dict) -> bytes:
    data = body.get("contentBase64")
    if not isinstance(data, str) or not data.strip():
        raise ValueError("Bitte zuerst eine Datei auswählen.")
    if data.startswith("data:") and "," in data[:200]:
        data = data.split(",", 1)[1]
    try:
        return base64.b64decode(data, validate=False)
    except ValueError as exc:
        raise ValueError("Die Datei konnte nicht gelesen werden.") from exc


def read_excel(raw: bytes, sheet: str = "") -> dict:
    p = connectors.read_xlsx(raw, sheet, parse_value, normalize_date)
    return {"columns": infer_columns(p["rows"], p["header"]), "rows": p["rows"],
            "sheet": p["sheet"], "sheets": p["sheets"]}


def read_database(path: Path, src: dict) -> dict:
    p = connectors.read_sqlite(path, str(src.get("table") or ""), str(src.get("query") or ""), normalize_date)
    return {"columns": infer_columns(p["rows"], p["header"]), "rows": p["rows"],
            "table": p["table"], "tables": p["tables"]}


def sqlite_file(src: dict) -> Path:
    """Hochgeladene Kopie (data/uploads) oder Pfad zu einer Datenbank auf diesem Rechner (live)."""
    if src.get("file"):
        return UPLOADS_DIR / src["file"]
    path = str(src.get("path") or "").strip()
    if not path:
        raise ValueError("Bitte eine Datenbankdatei hochladen oder ihren Pfad angeben.")
    return Path(path).expanduser()


def fetch_source_data(src: dict, force: bool = False) -> dict:
    stype = src["type"]
    if stype == "upload":
        path = UPLOADS_DIR / src["file"]
        result = parse_csv_text(decode(path.read_bytes()))
    else:
        local = UPLOADS_DIR / src["file"] if stype == "xlsx" else sqlite_file(src) if stype == "sqlite" else None
        cache_key = json.dumps(src, sort_keys=True)
        if local is not None and local.exists():
            cache_key += f"|{local.stat().st_mtime_ns}"   # geänderte Datei -> neu lesen
        cached = _remote_cache.get(cache_key)
        if cached and not force and time.time() - cached[0] < REMOTE_CACHE_SECONDS:
            return cached[1]
        if stype == "gsheet":
            raw, _ = http_get(google_sheet_csv_url(src["url"]))
            text = decode(raw)
            if text.lstrip().lower().startswith("<!doctype html") or "<html" in text[:500].lower():
                raise ValueError("Google Sheet ist nicht öffentlich. Bitte 'Jeder mit dem Link' freigeben.")
            result = parse_csv_text(text)
        elif stype == "csv_url":
            raw, _ = http_get(src["url"])
            result = parse_csv_text(decode(raw))
        elif stype == "api":
            headers = {}
            if src.get("authHeader"):
                headers["Authorization"] = src["authHeader"]
            raw, _ = http_get(src["url"], headers)
            result = parse_json_records(json.loads(decode(raw)), src.get("recordsPath", ""))
        elif stype == "xlsx":
            result = read_excel(local.read_bytes(), src.get("sheet", ""))
        elif stype == "sqlite":
            result = read_database(local, src)
        else:
            raise ValueError(f"Unbekannter Quelltyp: {stype}")
        _remote_cache[cache_key] = (time.time(), result)
    result = {**result, "fetchedAt": now_iso()}
    return result


def preview_source(body: dict) -> dict:
    """Vorschau ohne zu speichern (erste 8 Zeilen + Blätter/Tabellen zur Auswahl)."""
    stype = body.get("type")
    if stype == "upload":
        data = parse_csv_text(body.get("content", ""))
    elif stype == "xlsx":
        data = read_excel(decode_b64(body), str(body.get("sheet") or ""))
    elif stype == "sqlite" and body.get("contentBase64"):
        tmp = UPLOADS_DIR / f"preview_{secrets.token_hex(4)}.sqlite"
        tmp.write_bytes(decode_b64(body))
        try:
            data = read_database(tmp, body)
        finally:
            tmp.unlink(missing_ok=True)
    elif stype == "sqlite":
        data = read_database(sqlite_file(body), body)
    else:
        src = {"type": stype, "url": body.get("url", ""),
               "recordsPath": body.get("recordsPath", ""), "authHeader": body.get("authHeader")}
        data = fetch_source_data(src, force=True)
    out = {"columns": data["columns"], "rows": data["rows"][:8], "rowCount": len(data["rows"])}
    for k in ("sheet", "sheets", "table", "tables"):
        if k in data:
            out[k] = data[k]
    return out


def create_source(body: dict) -> dict:
    stype = body.get("type")
    if stype not in SOURCE_TYPES:
        raise ValueError("Ungültiger Quelltyp.")
    name = (body.get("name") or "").strip() or "Neue Datenquelle"
    src = {"id": body.get("id") if ID_RE.match(str(body.get("id", ""))) else new_id("src_"),
           "name": name, "type": stype, "created": now_iso()}
    if stype == "upload":
        content = body.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Die CSV-Datei ist leer.")
        filename = f"{src['id']}.csv"
        (UPLOADS_DIR / filename).write_text(content, encoding="utf-8")
        src["file"] = filename
        src["originalName"] = body.get("filename", "upload.csv")
    elif stype == "xlsx":
        raw = decode_b64(body)
        src["file"] = f"{src['id']}.xlsx"
        (UPLOADS_DIR / src["file"]).write_bytes(raw)
        src["originalName"] = body.get("filename", "daten.xlsx")
        src["sheet"] = str(body.get("sheet") or "")
    elif stype == "sqlite":
        if body.get("contentBase64"):
            raw = decode_b64(body)
            src["file"] = f"{src['id']}.sqlite"
            (UPLOADS_DIR / src["file"]).write_bytes(raw)
            src["originalName"] = body.get("filename", "daten.sqlite")
        else:
            src["path"] = str(sqlite_file(body))
        src["table"] = str(body.get("table") or "")
        src["query"] = str(body.get("query") or "").strip()
    else:
        url = (body.get("url") or "").strip()
        if not url:
            raise ValueError("Bitte einen Link angeben.")
        src["url"] = url
        if stype == "api":
            src["recordsPath"] = body.get("recordsPath", "")
            if body.get("authHeader"):
                src["authHeader"] = body["authHeader"]
    # Validieren, bevor gespeichert wird
    try:
        data = fetch_source_data(src, force=True)
    except Exception:
        if src.get("file"):
            (UPLOADS_DIR / src["file"]).unlink(missing_ok=True)
        raise
    if stype == "xlsx":
        src["sheet"] = data.get("sheet", "")
    if stype == "sqlite" and not src["query"]:
        src["table"] = data.get("table", "")
    src["columns"] = data["columns"]
    src["rowCount"] = len(data["rows"])
    with _lock:
        sources = [s for s in load_sources() if s["id"] != src["id"]]
        sources.append(src)
        save_sources(sources)
    return src


def delete_source(source_id: str) -> bool:
    with _lock:
        sources = load_sources()
        src = next((s for s in sources if s["id"] == source_id), None)
        if not src:
            return False
        if src["type"] in FILE_TYPES and src.get("file"):
            (UPLOADS_DIR / src["file"]).unlink(missing_ok=True)
        save_sources([s for s in sources if s["id"] != source_id])
    return True


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #
def report_path(report_id: str) -> Path:
    if not ID_RE.match(report_id):
        raise ValueError("Ungültige Report-ID.")
    return REPORTS_DIR / f"{report_id}.json"


def list_reports() -> list[dict]:
    out = []
    for p in sorted(REPORTS_DIR.glob("*.json")):
        r = read_json(p, None)
        if not isinstance(r, dict):
            continue
        out.append({"id": r.get("id", p.stem), "name": r.get("name", p.stem),
                    "description": r.get("description", ""), "updated": r.get("updated"),
                    "widgetCount": len(r.get("widgets", []))})
    out.sort(key=lambda r: r["name"].lower())
    return out


def save_report(report: dict, report_id: str | None = None) -> dict:
    if not isinstance(report, dict):
        raise ValueError("Report muss ein JSON-Objekt sein.")
    if report_id is None:
        base = slugify(report.get("name", "report"))
        report_id = base
        while report_path(report_id).exists():
            report_id = f"{base}-{secrets.token_hex(2)}"
    report["id"] = report_id
    report.setdefault("name", "Unbenannter Report")
    report.setdefault("widgets", [])
    report.setdefault("filters", [])
    report.setdefault("settings", {})
    report["schemaVersion"] = 1
    report.setdefault("created", now_iso())
    report["updated"] = now_iso()
    write_json(report_path(report_id), report)
    return report


def export_bundle(report_id: str) -> dict:
    report = read_json(report_path(report_id), None)
    if report is None:
        raise FileNotFoundError
    used = {w.get("source") for w in report.get("widgets", []) if w.get("source")}
    sources = []
    for sid in used:
        src = get_source(sid)
        if not src:
            continue
        entry = {k: v for k, v in src.items() if k not in ("columns", "rowCount", "file", "authHeader")}
        if src["type"] == "upload":
            entry["content"] = decode((UPLOADS_DIR / src["file"]).read_bytes())
            entry["filename"] = src.get("originalName", "daten.csv")
        elif src["type"] in FILE_TYPES and src.get("file"):
            entry["contentBase64"] = base64.b64encode((UPLOADS_DIR / src["file"]).read_bytes()).decode("ascii")
            entry["filename"] = src.get("originalName", src["file"])
        sources.append(entry)
    return {"format": "dashboard-studio-report", "formatVersion": 1, "exportedAt": now_iso(),
            "report": report, "sources": sources}


def import_bundle(bundle: dict) -> dict:
    if isinstance(bundle, dict) and "report" in bundle:
        report, sources = bundle["report"], bundle.get("sources", [])
    elif isinstance(bundle, dict) and "widgets" in bundle:
        report, sources = bundle, []          # reiner Report ohne Quellen
    else:
        raise ValueError("Datei ist kein gültiger Report-Export.")
    existing = {s["id"] for s in load_sources()}
    warnings = []
    for src in sources:
        if src.get("id") in existing:
            continue
        try:
            create_source(src)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Quelle '{src.get('name')}' konnte nicht angelegt werden: {exc}")
    report = dict(report)
    rid = report.get("id")
    if not rid or not ID_RE.match(rid) or report_path(rid).exists():
        rid = None
    saved = save_report(report, rid)
    return {"report": saved, "warnings": warnings}


# --------------------------------------------------------------------------- #
# KI-Agenten (lokale Modelle über Ollama)
# --------------------------------------------------------------------------- #
PREFERRED_MODELS = ("qwen3:8b", "qwen2.5:7b", "llama3.1:8b", "granite3.3:8b", "mistral:7b")


def load_ai_settings() -> dict:
    s = {"url": ai_llm.DEFAULT_URL, "model": "", "temperature": 0.2, "think": False,
         **read_json(AI_SETTINGS_FILE, {})}
    if os.environ.get("OLLAMA_URL"):      # Umgebungsvariable hat Vorrang vor der gespeicherten Adresse
        s["url"] = os.environ["OLLAMA_URL"].rstrip("/")
    if not s["model"]:
        try:   # bestes lokales Modell mit Tool-Unterstützung automatisch wählen
            models = [m for m in ai_llm.list_models(s["url"]) if not m["remote"] and not m["embedding"]]
            names = [m["name"] for m in models]
            s["model"] = next((p for p in PREFERRED_MODELS if p in names), None) \
                or next((m["name"] for m in models if m["tools"]), names[0] if names else "")
        except ai_llm.LLMError:
            pass
    return s


def save_ai_settings(body: dict) -> dict:
    current = read_json(AI_SETTINGS_FILE, {})
    if "url" in body:
        url = str(body["url"]).strip().rstrip("/")
        if url and not url.lower().startswith(("http://", "https://")):
            raise ValueError("Die Ollama-Adresse muss mit http:// oder https:// beginnen.")
        current["url"] = url or ai_llm.DEFAULT_URL
    if "model" in body:
        current["model"] = str(body["model"])[:120]
    if "temperature" in body:
        current["temperature"] = max(0.0, min(1.5, float(body["temperature"])))
    if "think" in body:
        current["think"] = bool(body["think"])
    write_json(AI_SETTINGS_FILE, current)
    return load_ai_settings()


def ai_status() -> dict:
    settings = load_ai_settings()
    base = {"settings": settings, "agents": ai_agents.public_agents(),
            "widgetSuggestions": ai_agents.WIDGET_SUGGESTIONS,
            "memory": {a: {k: v for k, v in ai_memory.info(a).items() if k != "markdown"} for a in ai_agents.MEMORY_AGENTS}}
    try:
        return {"ok": True, "models": ai_llm.list_models(settings["url"]), **base}
    except ai_llm.LLMError as exc:
        return {"ok": False, "error": str(exc), "models": [], **base}


def build_widget_context(body: dict) -> ai_data.DataContext:
    """Nur die Quelle des Widgets; Dashboard-Filter plus die eigenen Filter des Widgets."""
    widget = body.get("widget")
    if not isinstance(widget, dict) or not widget.get("source"):
        raise ValueError("Dieses Widget hat keine Datenquelle.")
    src = get_source(str(widget["source"]))
    if src is None:
        raise ValueError("Die Datenquelle des Widgets gibt es nicht mehr.")
    report = read_json(report_path(str(body["reportId"])), None) if body.get("reportId") else None
    rules = [r for r in body.get("rules") or [] if isinstance(r, dict) and r.get("column")]
    rules += [f for f in widget.get("filters") or []
              if isinstance(f, dict) and f.get("column") and f.get("value") not in (None, "")]
    return ai_data.DataContext([src], fetch_source_data, report, rules)


def build_ai_context(body: dict) -> ai_data.DataContext:
    """Datenkontext: Quellen des gewählten Reports (oder alle) plus die aktiven Dashboard-Filter."""
    report = None
    if body.get("reportId") and body.get("scope", "report") == "report":
        report = read_json(report_path(str(body["reportId"])), None)
    rules = [r for r in body.get("rules") or [] if isinstance(r, dict) and r.get("column")]
    if body.get("sourceIds"):
        wanted = set(body["sourceIds"])
        sources = [s for s in load_sources() if s["id"] in wanted] or load_sources()
    else:
        sources = load_sources()
    if not sources:
        raise ValueError("Es gibt noch keine Datenquellen. Bitte zuerst Daten hinzufügen.")
    return ai_data.DataContext(sources, fetch_source_data, report, rules)


# --------------------------------------------------------------------------- #
# HTTP-Handler
# --------------------------------------------------------------------------- #
class Handler(SimpleHTTPRequestHandler):
    server_version = "DashboardStudio/1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, fmt, *args):  # ruhigeres Log
        if "/api/" in (args[0] if args else ""):
            sys.stderr.write(f"[{datetime.now():%H:%M:%S}] {fmt % args}\n")

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    # ---- Antworten ----------------------------------------------------------
    def send_json(self, data, status=HTTPStatus.OK, filename: str | None = None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, message: str, status=HTTPStatus.BAD_REQUEST):
        self.send_json({"error": message}, status)

    def stream_agent(self, run):
        """Führt einen Agenten aus und streamt seine Ereignisse als NDJSON (eine JSON-Zeile je Ereignis)."""
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        started = time.time()

        def emit(event: dict):
            line = json.dumps(event, ensure_ascii=False, default=str) + "\n"
            try:
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError) as exc:
                raise ai_agents.Cancelled() from exc

        try:
            run(emit)
            emit({"type": "done", "seconds": round(time.time() - started, 1)})
        except ai_agents.Cancelled:
            sys.stderr.write(f"[{datetime.now():%H:%M:%S}] KI-Agent abgebrochen\n")
        except Exception as exc:  # noqa: BLE001
            try:
                emit({"type": "error", "message": str(exc)})
            except ai_agents.Cancelled:
                pass

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("Anfrage zu groß (max. 25 MB).")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    # ---- Routing ------------------------------------------------------------
    def route(self, method: str):
        parsed = urllib.parse.urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        query = urllib.parse.parse_qs(parsed.query)
        if not parts or parts[0] != "api":
            if method == "GET":
                if parsed.path in ("/", ""):
                    self.path = "/index.html"
                return super().do_GET()
            return self.send_error_json("Nicht gefunden", HTTPStatus.NOT_FOUND)
        try:
            self.handle_api(method, parts[1:], query)
        except FileNotFoundError:
            self.send_error_json("Nicht gefunden", HTTPStatus.NOT_FOUND)
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_error_json(str(exc))
        except urllib.error.HTTPError as exc:
            self.send_error_json(f"Externe Quelle antwortet mit {exc.code} {exc.reason}", HTTPStatus.BAD_GATEWAY)
        except urllib.error.URLError as exc:
            self.send_error_json(f"Externe Quelle nicht erreichbar: {exc.reason}", HTTPStatus.BAD_GATEWAY)
        except Exception as exc:  # noqa: BLE001
            self.send_error_json(f"Interner Fehler: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def handle_api(self, method: str, parts: list[str], query: dict):
        res = parts[0] if parts else ""
        rid = parts[1] if len(parts) > 1 else None
        sub = parts[2] if len(parts) > 2 else None

        if res == "health":
            return self.send_json({"status": "ok", "version": app_version(), "time": now_iso()})

        # ---------------- Reports ----------------
        if res == "reports":
            if method == "GET" and rid is None:
                return self.send_json(list_reports())
            if method == "POST" and rid == "import":
                return self.send_json(import_bundle(self.read_body()), HTTPStatus.CREATED)
            if method == "POST" and rid is None:
                return self.send_json(save_report(self.read_body()), HTTPStatus.CREATED)
            if rid is None:
                raise ValueError("Report-ID fehlt.")
            path = report_path(rid)
            if method == "GET" and sub == "export":
                return self.send_json(export_bundle(rid), filename=f"{rid}.report.json")
            if method == "GET":
                data = read_json(path, None)
                if data is None:
                    raise FileNotFoundError
                return self.send_json(data)
            if method == "PUT":
                if not path.exists():
                    raise FileNotFoundError
                return self.send_json(save_report(self.read_body(), rid))
            if method == "DELETE":
                if not path.exists():
                    raise FileNotFoundError
                path.unlink()
                return self.send_json({"deleted": rid})

        # ---------------- KI-Agenten ----------------
        if res == "ai":
            if method == "GET" and rid == "status":
                return self.send_json(ai_status())
            if rid == "settings":
                if method == "GET":
                    return self.send_json(load_ai_settings())
                if method == "PUT":
                    return self.send_json(save_ai_settings(self.read_body()))
            if rid == "memory" and sub in ai_agents.MEMORY_AGENTS:
                if method == "GET":
                    return self.send_json(ai_memory.info(sub))
                if method == "PUT":
                    ai_memory.write(sub, str(self.read_body().get("markdown", "")))
                    return self.send_json(ai_memory.info(sub))
                if method == "DELETE":
                    ai_memory.write(sub, "")
                    return self.send_json(ai_memory.info(sub))
            if method == "POST" and rid == "run" and sub == "widget":
                body = self.read_body()
                settings = load_ai_settings()
                ctx = build_widget_context(body)
                return self.stream_agent(lambda emit: ai_agents.run_widget(
                    body["widget"], body.get("shown"), str(body.get("prompt", "")), body.get("history") or [],
                    ctx, settings, emit))
            if method == "POST" and rid == "run" and sub in ai_agents.AGENTS:
                body = self.read_body()
                settings = load_ai_settings()
                if body.get("model"):
                    settings["model"] = str(body["model"])
                ctx = build_ai_context(body)
                if sub == "builder":
                    existing = None
                    if body.get("extend") and body.get("reportId"):
                        existing = read_json(report_path(str(body["reportId"])), None)
                    return self.stream_agent(lambda emit: ai_agents.run_builder(
                        str(body.get("prompt", "")), ctx, settings, emit, existing))
                return self.stream_agent(lambda emit: ai_agents.run_analysis(
                    sub, str(body.get("prompt", "")), ctx, settings, emit,
                    use_memory=body.get("useMemory", True) is not False,
                    save_memory=body.get("saveMemory", True) is not False))
            raise FileNotFoundError

        # ---------------- Datenquellen ----------------
        if res == "sources":
            if method == "GET" and rid is None:
                return self.send_json(load_sources())
            if method == "POST" and rid is None:
                return self.send_json(create_source(self.read_body()), HTTPStatus.CREATED)
            if method == "POST" and rid == "preview":
                return self.send_json(preview_source(self.read_body()))
            src = get_source(rid) if rid else None
            if src is None:
                raise FileNotFoundError
            if method == "GET" and sub == "data":
                data = fetch_source_data(src, force="refresh" in query)
                with _lock:  # Spalten-Metadaten aktuell halten
                    sources = load_sources()
                    for s in sources:
                        if s["id"] == rid:
                            s["columns"], s["rowCount"] = data["columns"], len(data["rows"])
                    save_sources(sources)
                return self.send_json(data)
            if method == "GET":
                return self.send_json(src)
            if method == "DELETE":
                delete_source(rid)
                return self.send_json({"deleted": rid})

        self.send_error_json("Unbekannter Endpunkt", HTTPStatus.NOT_FOUND)

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")


def print_ai_status() -> None:
    """Beim Start kurz melden, ob die KI-Agenten nutzbar sind (Ollama erreichbar, Modell vorhanden)."""
    settings = load_ai_settings()
    try:
        models = [m for m in ai_llm.list_models(settings["url"]) if not m["embedding"]]
    except ai_llm.LLMError:
        print(f"KI: Ollama nicht erreichbar unter {settings['url']} – das Dashboard läuft ohne KI-Agenten. "
              "Installation: https://ollama.com/download, danach: ollama pull qwen3:8b", flush=True)
        return
    names = {m["name"] for m in models}
    if not models:
        print("KI: Ollama läuft, aber es ist kein Modell installiert. Empfohlen: ollama pull qwen3:8b", flush=True)
    elif settings["model"] not in names:
        print(f"KI: Das eingestellte Modell „{settings['model']}“ ist nicht installiert – "
              "bitte in den KI-Einstellungen ein anderes wählen oder: ollama pull " + settings["model"], flush=True)
    else:
        tools = next(m["tools"] for m in models if m["name"] == settings["model"])
        print(f"KI: Ollama verbunden · Modell {settings['model']}"
              + ("" if tools else " (ohne Tool-Unterstützung – Agenten nutzen nur das Briefing)"), flush=True)


def main():
    ensure_dirs()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"Dashboard Studio v{app_version()} läuft auf {url}  (Admin: {url}/admin.html)  –  Beenden mit Strg+C")
    threading.Thread(target=print_ai_status, daemon=True).start()
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer beendet.")


if __name__ == "__main__":
    main()

"""Gemeinsame Test-Hilfen: Projektpfad, temporäres Datenverzeichnis, Test-Server."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402

_PATHS = ("DATA_DIR", "REPORTS_DIR", "UPLOADS_DIR", "SOURCES_FILE", "AI_SETTINGS_FILE", "AI_MEMORY_DIR")


class TempDataDir:
    """Leitet alle Datenpfade des Servers in ein leeres temporäres Verzeichnis um.

    So arbeiten die Tests nie mit den echten Dateien unter data/.
    """

    def __enter__(self) -> Path:
        self.tmp = Path(tempfile.mkdtemp(prefix="ds_test_"))
        self.saved = {k: getattr(server, k) for k in _PATHS}
        server.DATA_DIR = self.tmp
        server.REPORTS_DIR = self.tmp / "reports"
        server.UPLOADS_DIR = self.tmp / "uploads"
        server.SOURCES_FILE = self.tmp / "sources.json"
        server.AI_SETTINGS_FILE = self.tmp / "ai_settings.json"
        server.AI_MEMORY_DIR = self.tmp / "ai_memory"
        server._remote_cache.clear()
        server.ensure_dirs()
        return self.tmp

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            setattr(server, k, v)
        server._remote_cache.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)


class ApiTestCase(unittest.TestCase):
    """Startet pro Testklasse einen echten Server auf einem freien Port mit leerem Datenverzeichnis."""

    @classmethod
    def setUpClass(cls):
        cls._data = TempDataDir()
        cls.data_dir = cls._data.__enter__()
        cls._log = server.Handler.log_message
        server.Handler.log_message = lambda *a, **k: None          # Testausgabe ruhig halten
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.Handler.log_message = cls._log
        cls._data.__exit__(None, None, None)

    def call(self, method: str, path: str, body=None):
        """-> (HTTP-Status, JSON-Antwort, Header)"""
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else None), resp.headers
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = raw.decode("utf-8", "replace")
            return exc.code, payload, exc.headers

"""End-to-End-Tests der REST-API gegen einen echten, lokal gestarteten Server."""
import base64
import json
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from _env import ApiTestCase, server
from test_connectors import ROWS, SHARED, make_xlsx

CSV = "Datum;Produkt;Region;Umsatz\n01.01.2026;CodeNest IDE;Süd;100,50\n02.01.2026;TaskPilot Pro;Nord;50\n"


class HealthAndStaticTest(ApiTestCase):
    def test_health_reports_version(self):
        status, body, _ = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["version"], server.app_version())

    def test_static_pages_are_served(self):
        for page in ("/", "/admin.html", "/js/core.js", "/css/style.css"):
            with self.subTest(page=page), urllib.request.urlopen(self.base + page, timeout=10) as resp:
                self.assertEqual(resp.status, 200)

    def test_unknown_endpoint(self):
        status, body, _ = self.call("GET", "/api/gibtesnicht")
        self.assertEqual(status, 404)
        self.assertIn("error", body)


class ReportsTest(ApiTestCase):
    def test_full_report_lifecycle(self):
        status, created, _ = self.call("POST", "/api/reports", {"name": "Mein Täst-Report", "widgets": []})
        self.assertEqual(status, 201)
        rid = created["id"]
        self.assertEqual(rid, "mein-taest-report")
        self.assertIn("created", created)

        status, listed, _ = self.call("GET", "/api/reports")
        self.assertEqual([r["id"] for r in listed], [rid])

        created["description"] = "geändert"
        created["widgets"] = [{"id": "w1", "type": "text", "options": {"content": "Hallo"}}]
        status, saved, _ = self.call("PUT", f"/api/reports/{rid}", created)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", f"/api/reports/{rid}")[1]["description"], "geändert")
        self.assertEqual(self.call("GET", "/api/reports")[1][0]["widgetCount"], 1)

        status, _, _ = self.call("DELETE", f"/api/reports/{rid}")
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", f"/api/reports/{rid}")[0], 404)

    def test_same_name_gets_unique_id(self):
        a = self.call("POST", "/api/reports", {"name": "Doppelt"})[1]["id"]
        b = self.call("POST", "/api/reports", {"name": "Doppelt"})[1]["id"]
        self.assertNotEqual(a, b)

    def test_invalid_ids_are_rejected(self):
        for rid in ("..%2F..%2Fserver", "a%20b", "x" * 100):
            with self.subTest(rid=rid):
                self.assertIn(self.call("GET", f"/api/reports/{rid}")[0], (400, 404))

    def test_updating_a_missing_report(self):
        self.assertEqual(self.call("PUT", "/api/reports/fehlt", {"name": "x"})[0], 404)


class SourcesTest(ApiTestCase):
    def test_csv_upload_data_and_delete(self):
        status, src, _ = self.call("POST", "/api/sources", {"type": "upload", "name": "Test", "content": CSV, "filename": "t.csv"})
        self.assertEqual(status, 201)
        self.assertEqual(src["rowCount"], 2)
        self.assertTrue((server.UPLOADS_DIR / src["file"]).exists())

        status, data, _ = self.call("GET", f"/api/sources/{src['id']}/data")
        self.assertEqual(status, 200)
        self.assertEqual(data["rows"][0]["Umsatz"], 100.5)
        self.assertEqual(data["rows"][0]["Datum"], "2026-01-01")

        self.call("DELETE", f"/api/sources/{src['id']}")
        self.assertFalse((server.UPLOADS_DIR / src["file"]).exists())
        self.assertEqual(self.call("GET", f"/api/sources/{src['id']}/data")[0], 404)

    def test_preview_does_not_store_anything(self):
        status, prev, _ = self.call("POST", "/api/sources/preview", {"type": "upload", "content": CSV})
        self.assertEqual(status, 200)
        self.assertEqual(prev["rowCount"], 2)
        self.assertEqual(self.call("GET", "/api/sources")[1], [])

    def test_excel_upload(self):
        b64 = base64.b64encode(make_xlsx(ROWS, SHARED)).decode()
        status, src, _ = self.call("POST", "/api/sources", {"type": "xlsx", "name": "Excel", "contentBase64": b64, "filename": "x.xlsx"})
        self.assertEqual(status, 201, src)
        self.assertEqual(src["sheet"], "Daten")
        self.assertEqual(src["rowCount"], 2)
        self.call("DELETE", f"/api/sources/{src['id']}")

    def test_validation_errors(self):
        cases = [
            {"type": "ftp", "url": "x"},                      # unbekannter Typ
            {"type": "upload", "content": "   "},              # leere Datei
            {"type": "csv_url", "url": ""},                    # fehlender Link
            {"type": "csv_url", "url": "file:///etc/passwd"},  # kein http(s)
            {"type": "xlsx"},                                  # keine Datei
        ]
        for body in cases:
            with self.subTest(body=body):
                status, resp, _ = self.call("POST", "/api/sources", body)
                self.assertEqual(status, 400)
                self.assertIn("error", resp)
        self.assertEqual(self.call("GET", "/api/sources")[1], [])


class ExportImportTest(ApiTestCase):
    def test_export_embeds_uploads_and_import_restores_them(self):
        src = self.call("POST", "/api/sources", {"type": "upload", "name": "Shop", "content": CSV})[1]
        report = {"name": "Teilen", "widgets": [{"id": "w1", "type": "kpi", "source": src["id"], "options": {"measure": "Umsatz"}}]}
        rid = self.call("POST", "/api/reports", report)[1]["id"]

        status, bundle, headers = self.call("GET", f"/api/reports/{rid}/export")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        self.assertEqual(bundle["format"], "dashboard-studio-report")
        self.assertEqual(bundle["sources"][0]["content"].replace("\r\n", "\n"), CSV)
        self.assertNotIn("file", bundle["sources"][0])         # lokale Dateinamen werden nicht exportiert

        # Auf einem "anderen Rechner": Quelle und Report sind weg
        self.call("DELETE", f"/api/sources/{src['id']}")
        self.call("DELETE", f"/api/reports/{rid}")

        status, result, _ = self.call("POST", "/api/reports/import", bundle)
        self.assertEqual(status, 201)
        self.assertEqual(result["warnings"], [])
        new = result["report"]
        self.assertEqual(new["name"], "Teilen")
        data = self.call("GET", f"/api/sources/{new['widgets'][0]['source']}/data")[1]
        self.assertEqual(len(data["rows"]), 2)

    def test_import_keeps_existing_report(self):
        rid = self.call("POST", "/api/reports", {"name": "Original"})[1]["id"]
        bundle = self.call("GET", f"/api/reports/{rid}/export")[1]
        imported = self.call("POST", "/api/reports/import", bundle)[1]["report"]
        self.assertNotEqual(imported["id"], rid)              # nichts wird überschrieben

    def test_import_rejects_garbage(self):
        self.assertEqual(self.call("POST", "/api/reports/import", {"foo": 1})[0], 400)


class AiSettingsTest(ApiTestCase):
    def test_settings_are_validated_and_stored(self):
        status, s, _ = self.call("PUT", "/api/ai/settings", {"url": "http://127.0.0.1:9", "model": "test-model", "temperature": 5})
        self.assertEqual(status, 200)
        self.assertEqual(s["model"], "test-model")
        self.assertEqual(s["temperature"], 1.5)                 # auf erlaubten Bereich begrenzt
        self.assertEqual(self.call("PUT", "/api/ai/settings", {"url": "ftp://x"})[0], 400)

    def test_status_without_ollama(self):
        self.call("PUT", "/api/ai/settings", {"url": "http://127.0.0.1:9", "model": "test-model"})
        status, body, _ = self.call("GET", "/api/ai/status")
        self.assertEqual(status, 200)
        self.assertFalse(body["ok"])                            # kein Ollama erreichbar -> sauberer Fehler
        self.assertTrue(body["agents"])

    def test_memory_endpoints(self):
        agent = server.ai_agents.MEMORY_AGENTS[0]
        status, info, _ = self.call("PUT", f"/api/ai/memory/{agent}", {"markdown": "# Notizen\nWichtig: B2B zuerst."})
        self.assertEqual(status, 200)
        self.assertTrue(info["hasNotes"])
        self.assertFalse(self.call("DELETE", f"/api/ai/memory/{agent}")[1]["hasNotes"])
        self.assertEqual(self.call("GET", "/api/ai/memory/unbekannt")[0], 404)


class SourceStorageTest(ApiTestCase):
    def add_api_source(self):
        src = {"id": "src_geheim", "name": "API", "type": "api", "url": "http://127.0.0.1:9/x", "authHeader": "Bearer GEHEIM"}
        server.save_sources([s for s in server.load_sources() if s["id"] != src["id"]] + [src])

    def test_credentials_stay_out_of_the_tracked_file_and_the_browser(self):
        self.add_api_source()
        self.assertNotIn("GEHEIM", server.SOURCES_FILE.read_text(encoding="utf-8"))
        self.assertIn("GEHEIM", server.local_sources_file().read_text(encoding="utf-8"))
        for path in ("/api/sources", "/api/sources/src_geheim"):
            _, data, _ = self.call("GET", path)
            self.assertNotIn("GEHEIM", json.dumps(data))
            self.assertIn("hasAuth", json.dumps(data))

    def test_old_installation_is_migrated(self):
        server.write_json(server.SOURCES_FILE, [{"id": "src_alt", "type": "api", "authHeader": "Bearer ALT"}])
        server.ensure_dirs()
        self.assertEqual(server.read_json(server.SOURCES_FILE, None), [])
        self.assertEqual(server.get_source("src_alt")["authHeader"], "Bearer ALT")

    def test_parallel_reads_and_writes_do_not_fail(self):
        ids = [self.call("POST", "/api/sources", {"type": "upload", "name": f"P{i}", "content": "a;b\n1;2\n"})[1]["id"] for i in range(3)]

        def work(i):
            if i % 5 == 0:      # Schreiben, während andere lesen
                return self.call("POST", "/api/sources", {"type": "upload", "name": "neu", "content": "a;b\n1;2\n"})[0]
            return self.call("GET", f"/api/sources/{ids[i % 3]}/data")[0]

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual({s for s in pool.map(work, range(80))}, {200, 201})

    def test_loading_data_does_not_rewrite_the_file(self):
        sid = self.call("POST", "/api/sources", {"type": "upload", "name": "x", "content": "a;b\n1;2\n"})[1]["id"]
        before = server.local_sources_file().stat().st_mtime_ns
        self.call("GET", f"/api/sources/{sid}/data")
        self.assertEqual(server.local_sources_file().stat().st_mtime_ns, before)


class RequestProtectionTest(ApiTestCase):
    def send(self, method, path, **headers):
        req = urllib.request.Request(self.base + path, data=b'{"name":"x"}' if method == "POST" else None, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            return exc.code

    def test_foreign_websites_cannot_change_data(self):
        before = self.call("GET", "/api/reports")[1]
        self.assertEqual(self.send("POST", "/api/reports", Origin="https://evil.example"), 403)
        self.assertEqual(self.send("POST", "/api/reports", Origin="null"), 403)
        self.assertEqual(self.call("GET", "/api/reports")[1], before)

    def test_unknown_hostname_is_rejected(self):
        self.assertEqual(self.send("GET", "/api/sources", Host="evil.example"), 403)

    def test_dashboard_and_local_network_are_allowed(self):
        self.assertEqual(self.send("POST", "/api/reports", Origin=self.base), 201)
        self.assertEqual(self.send("GET", "/api/sources", Host="localhost:8000"), 200)
        self.assertEqual(self.send("GET", "/api/sources", Host="192.168.1.20:8000"), 200)

    def test_imported_widgets_are_cleaned(self):
        widget = {"id": 'x"><b>', "type": "kpi", "w": '"><b>', "h": 99, "style": {"color": 'red"><img src=x>'}}
        status, res, _ = self.call("POST", "/api/reports/import", {"report": {"name": "R", "widgets": [widget, "kaputt"]}})
        self.assertEqual(status, 201)
        self.assertEqual(len(res["report"]["widgets"]), 1)
        w = res["report"]["widgets"][0]
        self.assertEqual((w["w"], w["h"], w["style"]["color"]), (4, 12, ""))
        self.assertRegex(w["id"], r"^[\w-]+$")


class StreamAbortTest(unittest.TestCase):
    def test_closed_browser_connection_cancels_the_agent(self):
        """Stopp-Knopf: Jede Art von Verbindungsabbruch beendet den Agenten ohne weitere Ausgabe."""
        for error in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            with self.subTest(error=error.__name__):
                handler = mock.MagicMock()
                handler.wfile.write.side_effect = error()
                steps = []

                def run(emit):
                    emit({"type": "token"})
                    steps.append("weitergelaufen")

                with mock.patch.object(server.sys, "stderr"):
                    server.Handler.stream_agent(handler, run)
                self.assertEqual(steps, [])
                self.assertEqual(handler.wfile.write.call_count, 1)


if __name__ == "__main__":
    unittest.main()

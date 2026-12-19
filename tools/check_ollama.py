"""
Prüft, ob Ollama erreichbar ist (für start.sh / start.bat).

    python tools/check_ollama.py          # Exit-Code 0 = erreichbar, 1 = nicht erreichbar
    python tools/check_ollama.py --url    # gibt nur die verwendete Adresse aus

Die Adresse wird wie im Server bestimmt: Umgebungsvariable OLLAMA_URL, sonst die
in den KI-Einstellungen gespeicherte (data/ai_settings.json), sonst der Standard.
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

DEFAULT = "http://127.0.0.1:11434"


def ollama_url() -> str:
    if os.environ.get("OLLAMA_URL"):
        return os.environ["OLLAMA_URL"].rstrip("/")
    try:
        saved = json.loads((Path(__file__).resolve().parent.parent / "data" / "ai_settings.json").read_text(encoding="utf-8"))
        return (saved.get("url") or DEFAULT).rstrip("/")
    except (OSError, ValueError, AttributeError):
        return DEFAULT


if __name__ == "__main__":
    url = ollama_url()
    if "--url" in sys.argv:
        print(url)
        sys.exit(0)
    try:
        urllib.request.urlopen(url + "/api/version", timeout=2).close()
    except Exception:  # noqa: BLE001
        sys.exit(1)
    sys.exit(0)

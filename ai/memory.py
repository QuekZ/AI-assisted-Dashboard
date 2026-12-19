"""
Agenten-Gedächtnis
==================

Jeder Analyse-Agent hat eine eigene Markdown-Datei in data/ai_memory/<agent>.md.

* Nach jeder Analyse wird ein kompakter Eintrag angehängt (Datum, Report, Filter,
  Frage, Kurzfazit und wichtigste Erkenntnisse).
* Vor jeder Analyse bekommt der Agent den Anfang der Datei (eigene Notizen) und
  die jüngsten Einträge, damit er Veränderungen zu früheren Analysen erkennt.

Die Datei ist bewusst normales Markdown: Man kann sie im Editor lesen, eigene
Notizen über dem ersten Eintrag ergänzen (z. B. „Kampagne X lief im März“) oder
alte Einträge löschen.
"""

from __future__ import annotations

import re
import threading
from datetime import datetime
from pathlib import Path

ENTRY_PREFIX = "## Analyse vom "
NOTES_HINT = ("<!-- Eigene Notizen für den Agenten hier oberhalb des ersten Eintrags eintragen, "
              "z. B. Hintergründe, Ziele oder Sondereffekte. Sie werden bei jeder Analyse mitgegeben. -->")
MAX_ENTRY_CHARS = 1800      # pro gespeichertem Eintrag
MAX_PROMPT_CHARS = 7000     # insgesamt an das Modell
MAX_PROMPT_ENTRIES = 6

_lock = threading.Lock()
_dir: Path | None = None


def init(directory: Path) -> None:
    global _dir
    _dir = directory
    _dir.mkdir(parents=True, exist_ok=True)


def path(agent_id: str) -> Path:
    if _dir is None:
        raise RuntimeError("memory.init() wurde nicht aufgerufen.")
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", agent_id):
        raise ValueError("Ungültiger Agent.")
    return _dir / f"{agent_id}.md"


def read(agent_id: str) -> str:
    try:
        return path(agent_id).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def write(agent_id: str, text: str) -> None:
    with _lock:
        p = path(agent_id)
        if text.strip():
            p.write_text(text.rstrip() + "\n", encoding="utf-8")
        else:
            p.unlink(missing_ok=True)


def split(text: str) -> tuple[str, list[str]]:
    """-> (Notizen-Kopf, [Einträge])"""
    parts = re.split(rf"(?m)^(?={re.escape(ENTRY_PREFIX)})", text)
    head = parts[0] if parts and not parts[0].startswith(ENTRY_PREFIX) else ""
    entries = [p.strip() for p in parts if p.startswith(ENTRY_PREFIX)]
    return head, entries


def info(agent_id: str) -> dict:
    text = read(agent_id)
    head, entries = split(text)
    notes = re.sub(r"<!--.*?-->", "", head, flags=re.S)
    notes = re.sub(r"(?m)^# .*$", "", notes).strip()
    last = entries[-1].split("\n", 1)[0][len(ENTRY_PREFIX):] if entries else ""
    return {"agent": agent_id, "entries": len(entries), "hasNotes": bool(notes), "last": last,
            "markdown": text, "file": str(path(agent_id))}


def _sections(markdown: str, wanted: int = 2) -> str:
    """Die ersten Abschnitte der Antwort (Kurzfazit + Erkenntnisse) – das Wesentliche für später."""
    blocks = re.split(r"(?m)^(?=##\s)", markdown.strip())
    blocks = [b.strip() for b in blocks if b.strip()]
    if blocks and not blocks[0].startswith("##"):
        blocks = blocks[1:] if len(blocks) > 1 else blocks
    keep = "\n\n".join(blocks[:wanted]) or markdown.strip()
    # Überschriften eine Ebene tiefer, damit "## Analyse vom" die Einträge trennt
    keep = re.sub(r"(?m)^(#{2,5})\s", lambda m: "#" + m.group(1) + " ", keep)
    if len(keep) > MAX_ENTRY_CHARS:
        keep = keep[:MAX_ENTRY_CHARS].rsplit("\n", 1)[0] + "\n…"
    return keep


def remember(agent_id: str, agent_name: str, answer: str, *, question: str, report: str,
             filters: str, model: str) -> dict:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    meta = [f"- **Report:** {report or 'alle Datenquellen'}"]
    if filters:
        meta.append(f"- **Filter:** {filters}")
    meta.append(f"- **Frage:** {question.strip() or 'Gesamtanalyse'}")
    meta.append(f"- **Modell:** {model}")
    entry = f"{ENTRY_PREFIX}{stamp}\n" + "\n".join(meta) + "\n\n" + _sections(answer)
    with _lock:
        p = path(agent_id)
        text = p.read_text(encoding="utf-8") if p.exists() else f"# Gedächtnis: {agent_name}\n\n{NOTES_HINT}\n\n"
        p.write_text(text.rstrip() + "\n\n" + entry + "\n", encoding="utf-8")
    return info(agent_id)


def for_prompt(agent_id: str) -> str:
    """Notizen + jüngste Einträge (neueste zuerst gekürzt), passend für den Prompt."""
    head, entries = split(read(agent_id))
    notes = re.sub(r"<!--.*?-->", "", head, flags=re.S)
    notes = re.sub(r"(?m)^# .*$", "", notes).strip()
    out, used = [], len(notes)
    for e in reversed(entries[-MAX_PROMPT_ENTRIES:]):
        if used + len(e) > MAX_PROMPT_CHARS:
            break
        out.insert(0, e)
        used += len(e)
    if not notes and not out:
        return ""
    parts = []
    if notes:
        parts.append("Notizen des Nutzers:\n" + notes)
    if out:
        parts.append("Frühere Analysen (älteste zuerst):\n\n" + "\n\n".join(out))
    return "\n\n".join(parts)

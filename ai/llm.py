"""
Ollama-Client (nur Standardbibliothek)
=====================================

Spricht die lokale Ollama-API an (Standard: http://127.0.0.1:11434,
änderbar über die Umgebungsvariable OLLAMA_URL oder in den KI-Einstellungen).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

DEFAULT_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
TIMEOUT = 600
MAX_TOKENS = 4096   # Obergrenze je Antwort – verhindert endlose Wiederholschleifen kleiner Modelle


class LLMError(RuntimeError):
    pass


def _post(base: str, path: str, body: dict, stream: bool = False):
    req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("error", detail)
        except json.JSONDecodeError:
            pass
        raise LLMError(f"Ollama-Fehler {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"Ollama nicht erreichbar unter {base} ({exc.reason}). Läuft 'ollama serve'?") from exc


def list_models(base: str = DEFAULT_URL) -> list[dict]:
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/api/tags", timeout=5) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"Ollama nicht erreichbar unter {base}: {getattr(exc, 'reason', exc)}") from exc
    out = []
    for m in data.get("models", []):
        caps = m.get("capabilities") or []
        name = m.get("name", "")
        out.append({
            "name": name,
            "size": m.get("details", {}).get("parameter_size", ""),
            "family": m.get("details", {}).get("family", ""),
            "tools": "tools" in caps,
            "thinking": "thinking" in caps,
            "remote": name.endswith(":cloud") or m.get("remote_host") is not None,
            "embedding": "embedding" in caps and "completion" not in caps,
        })
    out.sort(key=lambda m: (m["remote"], not m["tools"], m["name"]))
    return out


def model_info(base: str, name: str) -> dict | None:
    try:
        return next((m for m in list_models(base) if m["name"] == name), None)
    except LLMError:
        return None


def chat(base: str, model: str, messages: list[dict], *, tools: list | None = None, fmt=None,
         think: bool | None = None, temperature: float = 0.2, num_ctx: int = 16384, on_token=None,
         max_tokens: int = MAX_TOKENS) -> dict:
    """Ein Chat-Aufruf mit Streaming. Liefert {content, tool_calls, thinking, stats}.

    on_token(text) wird für jedes Inhalts-Fragment aufgerufen (für Live-Ausgabe).
    """
    body = {"model": model, "messages": messages, "stream": True,
            "options": {"temperature": temperature, "num_ctx": num_ctx, "num_predict": max_tokens}}
    if tools:
        body["tools"] = tools
    if fmt is not None:
        body["format"] = fmt
    if think is not None:
        body["think"] = think
    content, thinking, tool_calls, stats = [], [], [], {}
    try:
        resp = _post(base, "/api/chat", body, stream=True)
    except LLMError as exc:
        # Modelle ohne "think"-Unterstützung lehnen den Parameter ab -> ohne erneut versuchen
        if think is not None and "think" in str(exc).lower():
            return chat(base, model, messages, tools=tools, fmt=fmt, think=None,
                        temperature=temperature, num_ctx=num_ctx, on_token=on_token, max_tokens=max_tokens)
        raise
    with resp:
        for line in resp:
            if not line.strip():
                continue
            chunk = json.loads(line)
            if chunk.get("error"):
                raise LLMError(f"Ollama: {chunk['error']}")
            msg = chunk.get("message") or {}
            if msg.get("thinking"):
                thinking.append(msg["thinking"])
            if msg.get("content"):
                content.append(msg["content"])
                if on_token:
                    on_token(msg["content"])
            if msg.get("tool_calls"):
                tool_calls.extend(msg["tool_calls"])
            if chunk.get("done"):
                stats = {k: chunk.get(k) for k in ("eval_count", "eval_duration", "prompt_eval_count", "total_duration")}
    return {"content": "".join(content), "thinking": "".join(thinking), "tool_calls": tool_calls, "stats": stats}


def parse_json_loose(text: str):
    """JSON aus einer Modellantwort lesen – auch wenn es in ```json … ``` steckt oder Text drumherum steht."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        text = text.rsplit("```", 1)[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise

#!/usr/bin/env bash
# Dashboard Studio – Linux-Starter (Gegenstück zu start.bat)
#
#   ./start.sh            Update-Check, Ollama prüfen/starten, Server starten
#   ./start.sh --install  Doppelklick-Starter anlegen (Projektordner + App-Menü)

cd "$(dirname "$(readlink -f "$0")")" || exit 1
APP_DIR="$PWD"

# ---- Ohne Terminal gestartet (Doppelklick im Dateimanager)? -> in einem Terminal neu öffnen ----
if [ ! -t 0 ] && [ -z "$DASHBOARD_NO_TERM" ]; then
  export DASHBOARD_NO_TERM=1
  for t in x-terminal-emulator cosmic-term gnome-terminal konsole xfce4-terminal kitty alacritty xterm; do
    command -v "$t" >/dev/null 2>&1 || continue
    case "$t" in
      gnome-terminal) exec "$t" -- "$APP_DIR/start.sh" "$@" ;;
      *)              exec "$t" -e "$APP_DIR/start.sh" "$@" ;;
    esac
  done
  # Kein Terminal gefunden -> einfach ohne Fenster weiterlaufen
fi

# ---- Starter für Doppelklick / App-Menü anlegen ----
if [ "$1" = "--install" ]; then
  entry="[Desktop Entry]
Type=Application
Name=Dashboard Studio
Comment=Reporting-Dashboard mit lokalen KI-Agenten
Exec=\"$APP_DIR/start.sh\"
Path=$APP_DIR
Icon=$APP_DIR/static/favicon.svg
Terminal=true
Categories=Office;"
  mkdir -p "$HOME/.local/share/applications"
  printf '%s\n' "$entry" > "$HOME/.local/share/applications/dashboard-studio.desktop"
  printf '%s\n' "$entry" > "$APP_DIR/Dashboard Studio.desktop"
  chmod +x "$APP_DIR/start.sh" "$APP_DIR/Dashboard Studio.desktop" "$HOME/.local/share/applications/dashboard-studio.desktop"
  command -v gio >/dev/null 2>&1 && gio set "$APP_DIR/Dashboard Studio.desktop" metadata::trusted true 2>/dev/null
  echo "  [OK] Starter angelegt:"
  echo "       - $APP_DIR/Dashboard Studio.desktop  (Doppelklick)"
  echo "       - App-Menü: \"Dashboard Studio\""
  exit 0
fi

pause_exit() { echo; read -rp "  Enter drücken zum Schließen ... " _; exit "${1:-1}"; }

LOCAL_VERSION="?"
[ -f VERSION ] && LOCAL_VERSION="$(tr -d '[:space:]' < VERSION)"
printf '\033]0;Dashboard Studio\007'
echo
echo "  Dashboard Studio  v$LOCAL_VERSION"
echo "  ------------------------------------------"
echo

# ---- Update-Check über Git (wird übersprungen, wenn Git fehlt oder offline) ----
update_check() {
  command -v git >/dev/null 2>&1 || { echo "  [i] Git nicht gefunden - Update-Check übersprungen."; return; }
  [ -d .git ] || { echo "  [i] Kein Git-Repository - Update-Check übersprungen."; return; }

  echo "  Suche nach Updates ..."
  timeout 20 git fetch --quiet >/dev/null 2>&1 || { echo "  [i] Update-Check nicht möglich (offline?)."; return; }

  local behind remote_version answer
  behind="$(git rev-list --count 'HEAD..@{u}' 2>/dev/null)" \
    || { echo "  [i] Kein Remote-Branch hinterlegt - Update-Check übersprungen."; return; }
  [ "$behind" = "0" ] && { echo "  [OK] Neueste Version ist geladen."; return; }

  remote_version="$(git show '@{u}:VERSION' 2>/dev/null | tr -d '[:space:]')"
  echo
  echo "  [>] Neue Version verfügbar: v${remote_version:-?}  (installiert: v$LOCAL_VERSION, $behind Änderung(en))"
  read -rp "      Jetzt aktualisieren? [J/N] " answer
  case "$answer" in [JjYy]*) ;; *) echo "  Update übersprungen."; return ;; esac

  if ! git pull --ff-only; then
    echo
    echo "  [x] Update fehlgeschlagen - vermutlich gibt es lokale Änderungen."
    echo "      Die bisherige Version wird gestartet."
    return
  fi
  [ -f VERSION ] && LOCAL_VERSION="$(tr -d '[:space:]' < VERSION)"
  echo "  [OK] Aktualisiert auf v$LOCAL_VERSION."
}
update_check
echo

# ---- Python ----
PY=""
for p in python3 python; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    PY="$p"; break
  fi
done
if [ -z "$PY" ]; then
  echo "  [x] Python 3.9+ wurde nicht gefunden. Installieren z. B. mit:  sudo apt install python3"
  pause_exit 1
fi

# ---- Ollama (lokale KI-Modelle für die Agenten) ----
# Adresse: OLLAMA_URL, sonst KI-Einstellungen (data/ai_settings.json), sonst Standard
OLLAMA_PID=""
ollama_up() { "$PY" tools/check_ollama.py; }
if ollama_up; then
  echo "  [OK] Ollama läuft ($("$PY" tools/check_ollama.py --url)) - KI-Agenten verfügbar."
elif command -v ollama >/dev/null 2>&1; then
  echo "  Starte Ollama ..."
  ollama serve >/dev/null 2>&1 &
  OLLAMA_PID=$!
  for _ in $(seq 1 20); do ollama_up && break; sleep 0.5; done
  if ollama_up; then
    echo "  [OK] Ollama gestartet - KI-Agenten verfügbar."
  else
    echo "  [!] Ollama konnte nicht gestartet werden - das Dashboard läuft ohne KI-Agenten."
  fi
else
  echo "  [i] Ollama nicht gefunden - das Dashboard läuft ohne KI-Agenten."
  echo "      Installation: curl -fsSL https://ollama.com/install.sh | sh   und dann:  ollama pull qwen3:8b"
fi
# Selbst gestartetes Ollama beim Beenden wieder stoppen
trap '[ -n "$OLLAMA_PID" ] && kill "$OLLAMA_PID" 2>/dev/null' EXIT

echo
"$PY" server.py
status=$?
# 130 = mit Strg+C beendet
[ "$status" -ne 0 ] && [ "$status" -ne 130 ] && pause_exit "$status"
exit 0

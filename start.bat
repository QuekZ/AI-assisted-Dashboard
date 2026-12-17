@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Dashboard Studio

set "LOCAL_VERSION=?"
if exist VERSION set /p LOCAL_VERSION=<VERSION
echo.
echo   Dashboard Studio  v%LOCAL_VERSION%
echo   ------------------------------------------
echo.

rem ---- Update-Check ueber Git (wird uebersprungen, wenn Git fehlt oder offline) ----
where git >nul 2>nul || (echo   [i] Git nicht gefunden - Update-Check uebersprungen. & goto start)
if not exist ".git" (echo   [i] Kein Git-Repository - Update-Check uebersprungen. & goto start)

echo   Suche nach Updates ...
git fetch --quiet >nul 2>nul || (echo   [i] Update-Check nicht moeglich ^(offline?^). & goto start)

set "BEHIND="
for /f %%i in ('git rev-list --count HEAD..@{u} 2^>nul') do set "BEHIND=%%i"
if not defined BEHIND (echo   [i] Kein Remote-Branch hinterlegt - Update-Check uebersprungen. & goto start)
if "%BEHIND%"=="0" (echo   [OK] Neueste Version ist geladen. & goto start)

set "REMOTE_VERSION=?"
for /f "delims=" %%v in ('git show @{u}:VERSION 2^>nul') do set "REMOTE_VERSION=%%v"
echo.
echo   [^>] Neue Version verfuegbar: v!REMOTE_VERSION!  (installiert: v%LOCAL_VERSION%, %BEHIND% Aenderung^(en^))
choice /c JN /n /m "      Jetzt aktualisieren? [J/N] "
if errorlevel 2 (echo   Update uebersprungen. & goto start)

git pull --ff-only
if errorlevel 1 (
  echo.
  echo   [x] Update fehlgeschlagen - vermutlich gibt es lokale Aenderungen.
  echo       Die bisherige Version wird gestartet.
  goto start
)
if exist VERSION set /p LOCAL_VERSION=<VERSION
echo   [OK] Aktualisiert auf v!LOCAL_VERSION!.

:start
echo.
where python >nul 2>nul || (
  echo   [x] Python wurde nicht gefunden. Bitte Python 3.9+ installieren: https://www.python.org/downloads/
  pause
  exit /b 1
)
python server.py
pause

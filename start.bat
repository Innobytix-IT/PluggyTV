@echo off
rem ZuseRemote starten (Windows)
rem
rem Legt beim ersten Aufruf die virtuelle Umgebung an und installiert die
rem Abhaengigkeiten. Danach startet nur noch der Server.

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Richte die virtuelle Umgebung ein, das dauert einen Moment...
    python -m venv .venv
    if errorlevel 1 (
        echo.
        echo Python wurde nicht gefunden. Bitte Python 3.11 oder neuer
        echo installieren und beim Setup "Add to PATH" ankreuzen.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

".venv\Scripts\python.exe" -m zuse_remote %*

rem Fenster offen lassen, damit eine Fehlermeldung lesbar bleibt.
if errorlevel 1 pause

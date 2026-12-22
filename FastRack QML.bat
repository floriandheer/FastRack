@echo off
rem The Qt Quick version of the hub (branch qml-hub). Add --copy to try it on a throwaway copy of your settings.
cd /d "%~dp0"
if not exist ".venv-qml\Scripts\pythonw.exe" (
    echo Setting up PySide6, once...
    python -m venv --system-site-packages .venv-qml
    ".venv-qml\Scripts\python" -m pip install -q -r requirements-qml.txt
)
start "" ".venv-qml\Scripts\pythonw.exe" fastrack_hub_qml.py %*

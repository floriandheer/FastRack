# FastRack hub in Qt Quick (prototype)

The hub's sidebar, Overview board, project grid and list, and Selected Project panel in PySide6/QML,
to compare with the Tk hub. It works on a temporary copy of the settings and project store, so stars
are forgotten when it closes. Project folders are only read.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
.venv\Scripts\python bench.py
```

Not included: Business, Sandbox, Data, settings, project creation, running tools, workflow actions,
folder sync. The invoice registry isn't read either, so an Invoice step can show as open when the
project has been invoiced, and the Overview uses the folder dates the Tk hub last recorded.

- `snapshot.py` copies the profile files it needs; imported before any FastRack module
- `backend.py` turns FastRack's existing project logic into models for QML
- `Main.qml`, `FlatButton.qml` are the window
- `bench.py` times switching, refreshing and resizing

# Tests Directory

The standalone synthetic preview and context lab were archived together.
Restore the launcher, tests/phase0.py, tests/windows_preview.py and tests/lab/
from the same revision to run those rehearsals.

## Your profile is off limits

`conftest.py` points `FASTRACK_APPDATA` at a temporary folder before anything is imported, so every
profile path (settings, project database, activity, logs) lands there and no test reads or writes
`%LOCALAPPDATA%\PipelineManager`. `test_profile_isolation.py` checks this. A new module that stores
something in the profile should get its path from `shared_appdata.get_appdata_path()` so it is
covered too.

The home folder is a temporary one too: on a Mac your projects are in it (`~/_work`), and FastRack goes
there when a test gives it a work folder that isn't a path on a Mac.

## Running Tests

### Run all tests
```bash
python -m pytest tests/
```

### Run specific test file
```bash
python -m pytest tests/test_project_paths_platform.py
```

### The tests of the hub's own windows

`test_qml_*.py` need PySide6, so run them with the Python of `.venv-qml`, one file at a time:

```bash
cd tests
../.venv-qml/Scripts/python -X utf8 -m pytest test_qml_tools.py
```

With `QT_QPA_PLATFORM=offscreen` and `QT_QPA_FONTDIR=C:/Windows/Fonts` nothing shows on screen, and several can run at the same
time. `FASTRACK_QT=1` runs any other test file on these windows instead of Tk's. More about them: "Notes" in
[QML_PORT.md](../docs/QML_PORT.md).

### Run with coverage

Needs `pip install pytest-cov`.

```bash
python -m pytest --cov=modules tests/
```

## Test Structure

- `test_*.py`: the tests, one file per module or feature, named after it.
- `conftest.py`: the temporary profile described above, and shared fixtures such as `tk_window` (a
  hidden window for tests that need Tk).
- `qml_*_driver.py`: what `test_qml_tools.py`, `test_qml_work.py` and `test_qml_live.py` start, walled in: no writing outside the
  temporary folder, no programs, no network.
- `ftp_stand_in.py`: a small FTP server on this computer, so that `test_qml_jobs_tools.py` can publish a made-up site with the real
  WinSCP. Those tests skip themselves without WinSCP or Node.js.
- `rehearse_*.py` and `benchmark_*.py`: scripts to run by hand; pytest doesn't collect them.

## Writing Tests

Use pytest. The modules import each other by bare name, so put `modules/` on the path first:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_json_store as js  # noqa: E402


def test_write_then_read(tmp_path):
    path = tmp_path / "settings.json"
    js.write_json(path, {"name": "FastRack"})
    assert js.read_json(path) == {"name": "FastRack"}
```

## Test Coverage

Aim for:
- Core functionality: 80%+ coverage
- Pipeline scripts: 60%+ coverage
- UI components: Manual testing + basic unit tests

## Notes

- Tests should be independent and repeatable
- Use fixtures for test data
- Mock external dependencies (file system, network, etc.)
- Test both success and failure cases

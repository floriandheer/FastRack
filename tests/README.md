# Tests Directory

To try the workflows interactively, open [FastRack Preview on Windows](lab/WINDOWS.md).

See the [offline context lab](lab/README.md) for the full synthetic Hub rehearsal across phases 0-5.

## Phase 0 — isolated synthetic baseline

Run this standalone command from the repository root with CPython 3.13.

```powershell
python -I -S -B tests/phase0.py
```

No dependencies, profile, credentials, source snapshot or additional arguments
are needed. A successful run prints two PASS lines and exits with status 0.
Each process starts with empty databases and discards both on exit. The
general pytest suite and UI rehearsal below have different isolation rules.

The runner preloads four reviewed source files (project SQLite store, session
state, invoice models and registry) and their standard-library dependencies.
It clears the process environment, substitutes console-free logging and creates
two private in-memory SQLite connections. Before executing any FastRack code,
it installs a process-wide audit hook. Unexpected audited events fail the run
even if application code catches the exception. SQLite authorization rejects
attachments, export via VACUUM INTO and changes to temporary storage.

The baseline checks category and scope changes, four synthetic projects
including an archive, one client, order metadata, a site lookup, a contact
and a draft with a fresh sequence. Project paths are memory labels. Order
and publishing data are fixtures only. There are no disk folders, PDFs,
workers, UI, printers, publishers, real backup destinations or live services.
The registry backup probe must stop at directory creation. Other destructive
and process events are simulated directly through the Python audit API.

**Boundary:** This covers the reviewed Python code paths only. CPython audit
hooks do not sandbox arbitrary native code or cover every metadata lookup.
Keep this runner separate from pytest and application startup. Before running
the full Hub, external tools or unreviewed code, use a disposable OS sandbox
with networking, host data mounts, shared folders and device access disabled.
Never supply a production profile to this baseline.

This directory contains test files for FastRack.

## Running Tests

### Run all tests
```bash
python -m pytest tests/
```

### Run specific test file
```bash
python -m pytest tests/test_specific.py
```

### Run with coverage
```bash
python -m pytest --cov=modules tests/
```

## Test Structure

```
tests/
├── README.md              # This file
├── test_pipeline.py       # Tests for main pipeline
├── test_audio_scripts.py  # Tests for audio scripts
├── test_visual_scripts.py # Tests for visual scripts
└── fixtures/              # Test fixtures and sample data
```

## Writing Tests

Use the unittest or pytest framework:

```python
import unittest
from modules.PipelineScript_Example import some_function

class TestExample(unittest.TestCase):
    def test_basic_functionality(self):
        result = some_function("test")
        self.assertEqual(result, expected_value)

if __name__ == '__main__':
    unittest.main()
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

"""The Qt Quick hub stands on its own: nothing it uses, directly or through another module, is a part of the Tk hub.

So the Tk hub can go without taking anything along. Reads the source only: no Qt and no screen needed.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "modules"
# These stay: windows both hubs open (the Qt one through tkqt.py), and what they share without drawing anything.
STAY = {"ui_category_settings", "ui_config_manager", "ui_contact_roles", "ui_pipeline_categories", "ui_project_record", "ui_receipt_preview",
        "ui_script_runner", "ui_session_state", "ui_settings_dialog", "ui_settings_drives", "ui_settings_environment", "ui_settings_general",
        "ui_settings_paths", "ui_settings_pipeline", "ui_settings_startup", "ui_settings_workstation", "ui_theme"}


def file_of(name):
    for base in (ROOT, MODULES):
        path = base.joinpath(*name.split("."))
        for file in (path.with_suffix(".py"), path / "__init__.py"):
            if file.is_file():
                return file


def imported(path):
    """(name, line) of whatever a file imports, also inside a function or by load("...") or import_module("...")."""
    package = path.parent.relative_to(MODULES).parts if MODULES in path.parents else ()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            above = package[:len(package) - node.level + 1] if node.level else ()
            base = ".".join([*above, *([node.module] if node.module else [])])
            names = [base, *(f"{base}.{a.name}" for a in node.names)]
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("load", "import_module"):
            names = [a.value for a in node.args[:1] if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        for name in filter(None, names):
            yield name, node.lineno


def reached(start):
    """Every file these use, with the file and line that asks for it."""
    asked_by, todo = dict.fromkeys(start), list(start)
    while todo:
        path = todo.pop(0)
        for name, line in imported(path):
            found = file_of(name)
            if found and found not in asked_by:
                asked_by[found] = (path, line)
                todo.append(found)
    return asked_by


def way(path, asked_by):
    steps = [path.name]
    while asked_by[path]:
        path, line = asked_by[path]
        steps.append(f"{path.name}:{line}")
    return " <- ".join(steps)


def test_the_qt_hub_and_the_tools_do_without_the_tk_hub():
    start = [ROOT / "fastrack_hub.py", *sorted((MODULES / "qml_hub").glob("*.py")), *sorted(MODULES.glob("PipelineScript_*.py"))]
    asked_by = reached(start)
    used = {p.stem for p in asked_by}
    assert {"project_commands", "hub_commands", "ui_settings_dialog"} <= used, "it doesn't find what is used"
    old = [p for p in asked_by if p not in start and (p.parent == ROOT or p.stem.startswith("ui_")) and p.stem not in STAY]
    assert not old, "\n".join(way(p, asked_by) for p in old)

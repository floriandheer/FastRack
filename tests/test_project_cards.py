"""What the QML hub's project cards and timeline show (qml_hub/cards.py). Needs no Qt."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

from pipeline_categories import CATEGORIES, kind_style  # noqa: E402
from qml_hub import cards  # noqa: E402


def project(name="Lamp", client="Saam", date="2026-11-19", kind="Physical", **more):
    return {"id": name, "project_name": name, "client_name": client, "date_created": date, "project_type": kind,
            "status": "active", "path": f"D:/w/{name}", "metadata": {}, **more}


@pytest.mark.parametrize("date, short, full", [
    ("2026-11-19", "19 Nov", "19 Nov 2026"), ("2021-00-00", "", "2021"), ("2021-03-00", "Mar", "Mar 2021"),
    ("2021-00-05", "", "2021"), ("", "", "")])
def test_dates_of_old_folders_can_be_incomplete(date, short, full):
    assert (cards.day(date, False), cards.day(date, True)) == (short, full)


def test_the_kinds_of_a_category_can_be_told_apart():
    for name, category in CATEGORIES.items():
        icons = [s["emoji"] for s in category.get("subtypes", {}).values() if s.get("project_type")]
        icons += [kind_style(name, k)["icon"] for k in category.get("kinds", {})] if category.get("kinds") else []
        if category.get("kinds"):
            icons = icons[1:]       # the subtype itself shows as one of its kinds
        assert len(set(icons)) == len(icons), name


def test_a_physical_project_shows_its_kind():
    row = cards.card(project(path="D:/w/2018-02-15_CNC_Saam_Uiltje"))
    assert (row["about"], row["icon"]) == ("CNC", kind_style("Physical", "CNC")["icon"])
    assert row["note"] == "Saam \u00b7 CNC"
    assert cards.card(project())["about"] == "3D Print"


def test_a_card_does_not_repeat_its_heading():
    by_client = cards.card(project(), "client")
    assert by_client["group"] == "Saam" and by_client["note"] == "3D Print" and by_client["day"] == "19 Nov 2026"
    by_date = cards.card(project())
    assert by_date["group"] == "2026" and by_date["day"] == "19 Nov"
    assert cards.card(project(), "project")["group"] == ""


def test_state_place_and_what_the_folder_told():
    row = cards.card(project(kind="Photo", status="archived", metadata={"location": "Gent"}), found={"picture": "a.jpg"})
    assert row["note"] == "Saam \u00b7 Archived \u00b7 Gent" and row["archived"] and row["picture"] == "a.jpg"
    assert cards.card(project(kind="Web"), found={"about": "WordPress"})["note"] == "Saam \u00b7 WordPress"


def test_lines_start_anew_under_each_heading():
    rows = [cards.card(project(f"P{i}", date=d)) for i, d in enumerate(["2026-05-01"] * 5 + ["2025-02-01"])]
    lines = cards.lines(rows, 3)
    assert [(line["heading"], line["count"], len(line["cells"])) for line in lines] == [("2026", 5, 3), ("", 5, 2), ("2025", 1, 1)]
    assert [len(line["cells"]) for line in cards.lines(rows, 1)] == [1] * 6
    assert cards.lines([], 3) == []


def test_one_client_written_two_ways_is_one_group():
    rows = [cards.card(project("A", client="alles3d"), "client"), cards.card(project("B", client="Alles3D"), "client")]
    assert [line["heading"] for line in cards.lines(rows, 1)] == ["alles3d", ""]

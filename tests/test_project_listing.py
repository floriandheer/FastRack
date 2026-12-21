"""Explorer query rules independent of the Tk widgets."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
from project_listing import visible_projects


def query(rows, **changes):
    options = dict(statuses={"active"}, scopes={"client", "personal"}, selected=set(),
                   subtype="all", column="project", reverse=False, keep_id=None)
    return visible_projects(rows, **{**options, **changes})


def test_archived_sandbox_visible_under_either_toggle_and_scoped():
    row = dict(id="1", project_type="Photo", status="archived",
               metadata=dict(is_sandbox=True, is_personal=True))
    assert query([row])[0] == []
    for toggle in ("sandbox", "archived"):
        assert query([row], statuses={toggle})[0] == [row]
        assert query([row], statuses={toggle}, scopes={"client"})[0] == []
    assert query([row], keep_id="1")[0] == [row]
    assert query([row], keep_id="1", statuses=set())[0] == []


def test_counts_precede_category_and_physical_filters_and_sort_is_stable():
    a = dict(project_type="Physical", status="active", project_name="z", metadata={"physical_subtype": "Product"})
    b = dict(a, project_name="A")
    c = dict(a, metadata={})
    d = dict(a, project_type="Photo")
    rows, counts = query([a, b, c, d], selected={"Physical"}, subtype="Product")
    assert rows == [b, a] and rows[0] is b
    assert counts["Physical"] == 3 and counts["Photo"] == 1
    assert query([a, b, c], reverse=True)[0] == [a, c, b]

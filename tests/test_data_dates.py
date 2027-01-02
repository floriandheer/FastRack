"""When data was last copied (data_dates.py): what the tools write down, and what a row of the Data Manager says about it."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import data_dates as dates  # noqa: E402
import shared_data_map as dm  # noqa: E402

NOW, DAY = 1_800_000_000, 86400
LOCATIONS = {"workstation": "Workstation", "nas": "NAS"}


@pytest.fixture
def file(tmp_path, monkeypatch):
    monkeypatch.setattr(dates, "runs_path", lambda: tmp_path / "data_runs.json")
    return tmp_path / "data_runs.json"


def says(facts, tools=(), kind="data", by_syncthing=False, **dataset):
    state = dates.state({"name": "It", "places": [], **dataset}, kind, {"runs": {}, **facts}, tools, LOCATIONS, by_syncthing, NOW)
    return state["tone"], state["does"], state["text"]


def test_a_tool_writes_down_when_it_went_well(file):
    assert dates.runs() == {}
    dates.note(dates.CLOUD, when=5)
    dates.note(dates.DRIVE, "software_sync/blender", when=7)
    assert dates.runs() == {dates.CLOUD: 5, dates.DRIVE: 7, "software_sync/blender": 7}


def test_a_broken_file_stops_no_tool(file):
    file.write_text("{not json")
    assert dates.runs() == {}
    dates.note(dates.CLOUD, when=5)
    file.write_text('["a list"]')
    assert dates.runs() == {}


def test_a_backup_is_late_after_a_week_or_what_you_chose():
    at = lambda days, **more: says({"runs": {dates.CLOUD: NOW - days * DAY}}, (dates.CLOUD, dates.PHONE), **more)
    assert at(6)[:2] == ("ok", dates.CLOUD) and at(8)[:2] == ("due", dates.CLOUD)
    assert at(8, due="14")[0] == "ok" and at(15, due="14")[0] == "due"
    assert at(400, due="never")[0] != "due"
    tone, does, text = says({}, (dates.CLOUD,))
    assert (tone, does) == ("due", dates.CLOUD) and "Not known" in text, "never seen is not the same as never made"


def test_an_export_is_no_backup():
    at = lambda days, **more: says({"runs": {dates.DRIVE: NOW - days * DAY}}, (dates.DRIVE,), **more)
    assert at(300)[:2] == ("ok", "") and at(300, due="30")[:2] == ("due", ""), "only late when you ask for it, and no click does it: the drive has to be in"


def test_resolume_has_its_own_date():
    assert says({"resolume": NOW - DAY}, (dates.RESOLUME,), "software")[:2] == ("ok", dates.RESOLUME)
    assert says({"resolume": None}, (dates.RESOLUME,), "software")[0] == "due"


def test_fastrack_itself_and_the_websites():
    profile = lambda when, off="": says({"profile": {"when": when, "off": off}}, watch="profile", due="3")
    assert profile(NOW - DAY)[:2] == ("ok", "profile") and profile(NOW - 4 * DAY)[:2] == ("due", "profile")
    assert profile(None) == ("due", "profile", "Never") and profile(None, "No folder")[1] == "", "one click can't help when there is no place for it"
    sites = lambda *whens: says({"websites": [{"pid": str(i), "name": f"Site {i}", "when": w} for i, w in enumerate(whens)]}, watch="websites", due="30")
    assert sites(NOW - 40 * DAY, NOW)[:2] == ("due", "") and sites(NOW - DAY)[0] == "ok" and sites(None) == ("due", "", "Never") and sites()[2] == "No websites"


def test_settings_of_a_program():
    about = lambda copies, kept=None, **more: says({"software": {"blender": {"label": "Blender", "copies": copies, "kept": kept}}, **more}, kind="software", name="Blender")
    assert about([]) == ("ok", "", "Same as the copy")
    assert about([{}]) == ("due", dates.SOFTWARE, "No copy yet")
    assert about([{}], NOW - DAY)[0] == "ok" and about([{}], NOW - 20 * DAY) == ("due", dates.SOFTWARE, "Newer settings here")
    assert about([{}], NOW - 20 * DAY, runs={"software_sync/blender": NOW - DAY})[0] == "ok"
    assert says({}, kind="software", name="PureRef") == ("none", "", ""), "nothing is known, so nothing is said"


@pytest.mark.parametrize("known, tone, text", [
    ({"now": "off"}, "due", "Syncthing is off"), ({"now": "alone"}, "due", "No other device"), ({"now": "same"}, "ok", "In sync now"),
    ({"now": "busy", "part": 40}, "ok", "Syncing, 40%"), ({"now": "on"}, "ok", "Syncthing is on"), ({"now": "away", "when": None}, "due", "No device seen")])
def test_syncthing_says(known, tone, text):
    assert says({"syncthing": known}, by_syncthing=True) == (tone, "", text)


def test_without_a_tool_the_map_says_whether_there_is_a_second_copy():
    place = lambda where, role="master": {"location": where, "role": role}
    assert says({}) == ("none", "", "Not set up")
    assert says({}, places=[place("workstation")]) == ("due", "", "Only on Workstation")
    assert says({}, places=[place("workstation"), place("nas", "backup")]) == ("none", "", "Not known")
    assert dates.state({"name": "It"}, "data", {}, (), LOCATIONS)["text"] == "Looking\u2026"


def test_what_cannot_be_read_is_left_out(file, monkeypatch):
    def broken(*_a):
        raise OSError("the NAS is asleep")
    monkeypatch.setattr(dates, "_resolume", lambda: 5)
    monkeypatch.setattr(dates, "_websites", lambda _p: [])
    monkeypatch.setattr(dates, "_profile", broken)
    monkeypatch.setattr(dates, "_software", broken)
    assert dates.gather(None, [], syncthing=False) == {"runs": {}, "resolume": 5, "websites": []}


def test_syncthing_is_asked_with_its_own_key(tmp_path, monkeypatch):
    import PipelineScript_Data_OpenSyncthing as syncthing
    answers = {"system/status": {"myID": "me"}, "system/connections": {"connections": {"me": {}, "laptop": {"connected": True}}}, "db/completion": {"completion": 42.6},
               "stats/device": {"me": {"lastSeen": "2027-01-02T10:00:00Z"}, "laptop": {"lastSeen": "2027-01-01T10:00:00+01:00"}}}
    keys = set()

    class Asked(BaseHTTPRequestHandler):
        def do_GET(self):
            keys.add(self.headers["X-API-Key"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answers[self.path.removeprefix("/rest/").split("?")[0]]).encode())

        def log_message(self, *_a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Asked)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "config.xml").write_text("<configuration><gui><apikey>made-up</apikey></gui></configuration>")
    monkeypatch.setattr(syncthing, "gui_url", lambda: f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(syncthing, "is_running", lambda _url: True)
    monkeypatch.setattr(syncthing, "config_path", lambda: tmp_path / "config.xml")
    try:
        assert dates._syncthing() == {"now": "busy", "part": 42} and keys == {"made-up"}
        answers["db/completion"] = {"completion": 100}
        assert dates._syncthing()["now"] == "same"
        answers["system/connections"]["connections"]["laptop"]["connected"] = False
        assert dates._syncthing() == {"now": "away", "when": 1798794000.0}
        del answers["system/connections"]["connections"]["laptop"]
        assert dates._syncthing() == {"now": "alone"}
    finally:
        server.shutdown()
        server.server_close()


def test_an_older_map_gets_the_two_new_rows_once(tmp_path):
    path = tmp_path / "data_map.json"
    path.write_text(json.dumps({"version": 3, "groups": [{"key": "collections", "name": "Collections", "kind": "data"}],
                                "datasets": [{"key": "websites", "name": "My own", "notes": "keep me"}]}), encoding="utf-8")
    data = dm.load(path)
    assert [(d["name"], d["watch"]) for d in data["datasets"]] == [("My own", ""), ("FastRack itself", "profile"), ("Websites", "websites")]
    assert data["datasets"][0]["notes"] == "keep me" and len({d["key"] for d in data["datasets"]}) == 3
    data["datasets"] = data["datasets"][:1]
    dm.save(data, path)
    assert [d["name"] for d in dm.load(path)["datasets"]] == ["My own"], "deleted stays deleted"

"""Import Recording: a set in Audio/_REC is moved (never copied) into a DJ
project - web-ready audio into _publish, masters and session folders into
02_Recordings/<date> - and can be published to HYPHEN-V in the same step.

Every folder lives in tmp_path; the real _REC, projects and sites are never touched.
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import project_workflow as pw  # noqa: E402
import shared_channels as ch  # noqa: E402
import shared_recordings as sr  # noqa: E402


def touch(folder: Path, *names, data=b"x"):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(data)


@pytest.fixture
def audio(tmp_path):
    root = tmp_path / "Audio"
    touch(root / "_REC", "DJSet__2025-12-23_21h59m25s.mp3", "DJ_Opnames.mp3", "DJ_Opnames.mp3.asd",
          "Master 2024-03-01.wav", "desktop.ini")
    touch(root / "_REC" / "2025-05-02 Project", "2025-05-02.als")
    return root


def recordings(audio):
    return {r.name: r for r in sr.list_recordings(sr.rec_folder(audio))}


# --- What's waiting in _REC ---------------------------------------------------------

def test_recordings_are_audio_files_and_session_folders(audio):
    found = recordings(audio)
    assert set(found) == {"DJSet__2025-12-23_21h59m25s.mp3", "DJ_Opnames.mp3",
                          "Master 2024-03-01.wav", "2025-05-02 Project"}
    assert [found[n].kind for n in ("DJSet__2025-12-23_21h59m25s.mp3", "Master 2024-03-01.wav",
                                    "2025-05-02 Project")] == ["web", "master", "session"]


def test_date_and_name_come_from_the_file_name(audio):
    found = recordings(audio)
    rec = found["DJSet__2025-12-23_21h59m25s.mp3"]
    assert (rec.date, rec.suggested_name()) == ("2025-12-23", "DJSet")
    assert found["2025-05-02 Project"].date == "2025-05-02"
    assert found["DJ_Opnames.mp3"].suggested_name() == "DJOpnames"
    assert sr.is_date("2025-12-23") and not sr.is_date("2025-13-40") and not sr.is_date("23-12-2025")


def test_where_each_kind_goes(audio, tmp_path):
    found, project = recordings(audio), tmp_path / "proj"
    assert sr.destination(found["DJ_Opnames.mp3"], project) == project / "_publish" / "DJ_Opnames.mp3"
    assert sr.destination(found["Master 2024-03-01.wav"], project) == \
        project / "02_Recordings" / "2024-03-01" / "Master 2024-03-01.wav"
    assert sr.destination(found["2025-05-02 Project"], project) == \
        project / "02_Recordings" / "2025-05-02" / "2025-05-02 Project"


# --- Making the project and moving the set ------------------------------------------

def test_a_new_project_gets_the_dj_template_and_a_publish_folder(audio):
    folder = sr.create_project(audio, "2025-12-23", "dj set hofen")
    assert folder == audio / "2025-12-23_DJ_DjSetHofen"
    for sub in ("_Library/Playlists", "01_Prep", "02_Recordings/2025-12-23", "_publish"):
        assert (folder / sub).is_dir(), sub
    with pytest.raises(sr.RecordingImportError):
        sr.create_project(audio, "2025-12-23", "dj set hofen")


def test_importing_moves_the_set_and_its_asd_file(audio):
    rec = recordings(audio)["DJ_Opnames.mp3"]
    folder = sr.create_project(audio, rec.date, rec.suggested_name())
    dest = sr.import_recording(rec, folder)
    assert dest == folder / "_publish" / "DJ_Opnames.mp3" and dest.is_file()
    assert (folder / "_publish" / "DJ_Opnames.mp3.asd").is_file()
    assert not (audio / "_REC" / "DJ_Opnames.mp3").exists()          # moved, not copied
    assert not (audio / "_REC" / "DJ_Opnames.mp3.asd").exists()


def test_a_session_folder_moves_whole(audio):
    rec = recordings(audio)["2025-05-02 Project"]
    folder = sr.create_project(audio, rec.date, "Session")
    dest = sr.import_recording(rec, folder)
    assert (dest / "2025-05-02.als").is_file() and not rec.path.exists()


def test_nothing_moves_when_a_name_is_taken(audio):
    rec = recordings(audio)["DJ_Opnames.mp3"]
    folder = sr.create_project(audio, rec.date, "Taken")
    touch(folder / "_publish", "DJ_Opnames.mp3.asd")                  # the .asd's spot is taken
    with pytest.raises(sr.RecordingImportError):
        sr.import_recording(rec, folder)
    assert (audio / "_REC" / "DJ_Opnames.mp3").exists()
    assert not (folder / "_publish" / "DJ_Opnames.mp3").exists()


def test_the_project_reads_like_fastrack_would_list_it(audio):
    project = sr.project_dict(audio / "2025-12-23_DJ_DJSet")
    assert (project["project_type"], project["project_name"], project["date_created"]) == \
        ("Audio-DJ", "DJSet", "2025-12-23")
    assert ch.feeds("hyphenv", project)


# --- The DJ steps in the Progress panel -------------------------------------------------

def test_a_dj_project_waits_for_its_recording_then_for_hyphen_v(audio, tmp_path, monkeypatch):
    site = tmp_path / "hyphen-v"
    (site / "wp-content").mkdir(parents=True)
    monkeypatch.setattr(ch, "site_root", lambda name: site)
    folder = sr.create_project(audio, "2025-12-23", "DJSet")
    project = sr.project_dict(folder)
    touch(folder / "01_Prep" / "Samples" / "Imported", "track.wav")    # samples aren't the recording
    state = pw.assess(project, str(folder))
    assert [s.key for s in state.steps] == ["record", "web_audio", "publish"]
    assert state.next_step.key == "record"

    sr.import_recording(recordings(audio)["DJSet__2025-12-23_21h59m25s.mp3"], folder)
    assert pw.assess(project, str(folder)).next_step.key == "publish"

    ch.publish(ch.item_for("hyphenv", project, folder=folder))
    state = pw.assess(project, str(folder))
    assert state.complete and state.next_step is None
    assert state.steps[-1].note == "Linked to local site"


def test_dj_master_completes_required_work_and_web_audio_blocks_linking(tmp_path):
    touch(tmp_path / "02_Recordings", "master.wav")
    touch(tmp_path / "_publish", "cover.jpg")
    state = pw.assess(sr.project_dict(tmp_path), str(tmp_path))
    assert state.complete and state.next_step.key == "web_audio"
    assert state.steps[-1].state == pw.BLOCKED


def test_older_dj_projects_with_the_set_in_their_folder_count(tmp_path):
    folder = tmp_path / "2022-11-21_DJ_Samson"
    touch(folder, "Samson.wav")
    state = pw.assess(sr.project_dict(folder), str(folder))
    assert state.steps[0].state == pw.DONE


def test_what_ableton_recorded_counts_but_the_tracks_it_played_do_not(tmp_path):
    played = tmp_path / "2022-10-31_DJ_Halloween"
    touch(played / "Samples" / "Imported", "Funk Dat.wav")
    assert pw.assess(sr.project_dict(played), str(played)).steps[0].state != pw.DONE

    recorded = tmp_path / "2023-09-29_DJ_Klusterrock"
    touch(recorded / "Klusterrock_recording Project" / "Samples" / "Recorded", "Deck 3 0007.wav")
    step = pw.assess(sr.project_dict(recorded), str(recorded)).steps[0]
    assert step.state == pw.DONE and step.note == "Deck 3 0007.wav"


# --- The window -------------------------------------------------------------------

def test_the_window_imports_into_a_new_project_and_publishes(tk_window, audio, tmp_path, monkeypatch):
    import PipelineScript_Audio_ImportRecording as app_mod
    site = tmp_path / "hyphen-v"
    (site / "wp-content").mkdir(parents=True)
    monkeypatch.setattr(ch, "site_root", lambda name: site)
    app = app_mod.ImportRecordingApp(tk_window, audio=audio, projects=[])
    iid = next(i for i, r in app.recordings.items() if r.name.startswith("DJSet__"))
    app.tree.selection_set(iid)
    app._on_select()
    assert (app.date_var.get(), app.name_var.get()) == ("2025-12-23", "DJSet")
    assert "_publish" in app.plan_label.cget("text")

    app.do_import()
    folder = audio / "2025-12-23_DJ_DJSet"
    assert (folder / "_publish" / "DJSet__2025-12-23_21h59m25s.mp3").is_file()
    link = site / "wp-content" / "uploads" / "fastrack" / "hyphenv" / "2025-12-23_DJ_DJSet"
    assert os.path.isjunction(link) or os.path.islink(link)
    assert "Linked to local HYPHEN-V" in app.status_var.get()
    assert "DJSet__2025-12-23_21h59m25s.mp3" not in [r.name for r in app.recordings.values()]


def test_the_window_opened_from_a_project_imports_into_it(tk_window, audio):
    import PipelineScript_Audio_ImportRecording as app_mod
    folder = sr.create_project(audio, "2024-03-01", "Master")
    app = app_mod.ImportRecordingApp(tk_window, project_folder=str(folder), audio=audio, projects=[])
    assert app.target_mode.get() == app_mod.EXISTING and app.existing_var.get() == folder.name
    iid = next(i for i, r in app.recordings.items() if r.kind == "master")
    app.tree.selection_set(iid)
    app._on_select()
    assert str(app.publish_check.cget("state")) == "disabled"     # a master isn't published as is
    app.do_import()
    assert (folder / "02_Recordings" / "2024-03-01" / "Master 2024-03-01.wav").is_file()

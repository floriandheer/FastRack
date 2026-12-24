"""Tests for the display calibration profile backend (shared_display_profiles.py)."""

from __future__ import annotations

import datetime as dt
import struct
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_display_profiles as dp  # noqa: E402


# ---------------------------------------------------------------- ICC builder
def _desc(text: str) -> bytes:
    raw = text.encode("latin-1") + b"\0"
    return b"desc\0\0\0\0" + struct.pack(">I", len(raw)) + raw + b"\0" * 79


def _text(text: str) -> bytes:
    return b"text\0\0\0\0" + text.encode("latin-1") + b"\0"


def _mluc(text: str) -> bytes:
    raw = text.encode("utf-16-be")
    return b"mluc\0\0\0\0" + struct.pack(">II", 1, 12) + b"enUS" + struct.pack(">II", len(raw), 28) + raw


def _xyz(x: float, y: float, z: float) -> bytes:
    return b"XYZ \0\0\0\0" + struct.pack(">iii", *(int(v * 65536) for v in (x, y, z)))


def _vcgt_table(curves) -> bytes:
    entries = len(curves[0])
    body = b"".join(struct.pack(">%dH" % entries, *c) for c in curves)
    return b"vcgt\0\0\0\0" + struct.pack(">IHHH", 0, len(curves), entries, 2) + body


def _vcgt_formula(gamma=1.0, vmin=0.0, vmax=1.0) -> bytes:
    one = struct.pack(">iii", int(gamma * 65536), int(vmin * 65536), int(vmax * 65536))
    return b"vcgt\0\0\0\0" + struct.pack(">I", 1) + one * 3


def make_icc(tags: dict, created=dt.datetime(2026, 12, 5, 10, 30, 0), device_class=b"mntr") -> bytes:
    header = bytearray(128)
    header[12:16] = device_class
    header[24:36] = struct.pack(">6H", created.year, created.month, created.day,
                                created.hour, created.minute, created.second)
    header[36:40] = b"acsp"
    table = struct.pack(">I", len(tags))
    data = b""
    offset = 128 + 4 + 12 * len(tags)
    for sig, payload in tags.items():
        while len(payload) % 4:
            payload += b"\0"
        table += sig.encode("latin-1") + struct.pack(">II", offset + len(data), len(payload))
        data += payload
    blob = bytes(header) + table + data
    return blob[:0] + struct.pack(">I", len(blob)) + blob[4:]


# ---------------------------------------------------------------- parsing
def test_parse_icc_reads_description_date_creator_and_luminance():
    blob = make_icc({"desc": _desc("BenQ Generic PnP-1"),
                     "cprt": _text("(c)2022 Datacolor (SpyderXElite 5.9-0)"),
                     "lumi": _xyz(110.0, 120.0, 130.0),
                     "vcgt": _vcgt_formula()})
    info = dp.parse_icc(blob, str(Path("C:/x/BenQ Generic PnP-1.icm")))
    assert info.description == "BenQ Generic PnP-1"
    assert info.created == dt.datetime(2026, 12, 5, 10, 30, 0)
    assert info.luminance == pytest.approx(120.0)
    assert info.is_display and info.is_spyder and info.has_vcgt
    assert info.filename == "BenQ Generic PnP-1.icm"


def test_parse_icc_v4_mluc_description():
    info = dp.parse_icc(make_icc({"desc": _mluc("Left monitor"), "cprt": _mluc("No copyright")}))
    assert info.description == "Left monitor"
    assert not info.is_spyder


def test_parse_icc_rejects_non_profiles():
    assert dp.parse_icc(b"not a profile" * 20) is None
    assert dp.parse_icc(b"") is None


def test_vcgt_table_16bit_resampled_to_256():
    curve = [int(65535 * (i / 1023) ** 0.9) for i in range(1024)]
    ramp = dp.parse_vcgt(make_icc({"vcgt": _vcgt_table([curve, curve, curve])}))
    assert len(ramp) == 3 and all(len(c) == 256 for c in ramp)
    assert ramp[0][0] == 0 and ramp[0][-1] == 65535
    assert ramp[1][128] == pytest.approx(65535 * (128 / 255) ** 0.9, abs=80)


def test_vcgt_single_channel_applies_to_all():
    curve = [i * 257 for i in range(256)]
    ramp = dp.parse_vcgt(make_icc({"vcgt": _vcgt_table([curve])}))
    assert ramp == [curve, curve, curve]


def test_vcgt_formula_identity_and_missing_tag():
    assert dp.parse_vcgt(make_icc({"vcgt": _vcgt_formula()})) == dp.identity_ramp()
    assert dp.parse_vcgt(make_icc({"desc": _desc("x")})) is None


# ---------------------------------------------------------------- naming / status
def test_managed_profile_name_is_dated_and_unique():
    created = dt.datetime(2026, 12, 5)
    assert dp.managed_profile_name("Left BenQ", created) == "Left-BenQ_2026-12-05.icm"
    assert dp.managed_profile_name("Left", created, 119.6) == "Left_2026-12-05_120cd.icm"
    taken = ["left_2026-12-05.icm", "Left_2026-12-05_2.icm"]
    assert dp.managed_profile_name("Left", created, existing=taken) == "Left_2026-12-05_3.icm"
    assert dp.safe_label("  /:* ") == "Display"


def test_age_in_days():
    today = dt.date(2026, 12, 5)
    assert dp.age_in_days(dt.datetime(2026, 11, 25, 18, 0), today) == 10
    assert dp.age_in_days(None, today) is None


def test_format_age():
    assert dp.format_age(None) == "-"
    assert dp.format_age(0) == "today"
    assert dp.format_age(12) == "12 days"
    assert dp.format_age(616) == "20 months"


def test_parse_edid_model_and_serial():
    edid = bytearray(128)
    edid[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    edid[54:72] = b"\0\0\0\xfc\0" + b"BenQ SW270C\n "
    edid[72:90] = b"\0\0\0\xff\0" + b"ETZ7M00531SL0"
    assert dp.parse_edid(bytes(edid)) == ("BenQ SW270C", "ETZ7M00531SL0")
    assert dp.parse_edid(b"") == ("", "")


def test_stable_id_prefers_serial():
    d = dp.Display(r"\\.\DISPLAY2", r"MONITOR\BNQ7F74\{x}\0001", "key", pnp_id="BNQ7F74", serial="ABC")
    assert d.stable_id == "BNQ7F74-ABC" and d.number == "2"
    assert dp.Display(r"\\.\DISPLAY1", "MONITOR\\X", "k").stable_id == "MONITOR\\X"


def _at(x, y, primary=False, w=2560, h=1440):
    return dp.Display(r"\\.\DISPLAY9", f"MONITOR\\X\\{x},{y}", "k", primary=primary, x=x, y=y, width=w, height=h)


def test_positions_side_by_side_ignore_windows_numbering():
    main, other = _at(0, 0, primary=True), _at(-2560, 6)        # your desk: main screen on the right
    dp.assign_positions([main, other])
    assert (other.position, main.position) == ("Left", "Right")
    assert main.place == "Right · main" and other.place == "Left"


def test_positions_three_stacked_many_and_single():
    row = [_at(2560, 0), _at(0, 0), _at(5120, 0)]
    dp.assign_positions(row)
    assert [d.position for d in row] == ["Middle", "Left", "Right"]
    stack = [_at(0, 1440), _at(0, 0)]
    dp.assign_positions(stack)
    assert [d.position for d in stack] == ["Bottom", "Top"]
    four = [_at(x * 1920, 0, w=1920) for x in range(4)]
    dp.assign_positions(four)
    assert four[3].position == "4 from left"
    solo = _at(0, 0, primary=True)
    dp.assign_positions([solo])
    assert solo.position == "" and solo.place == "main"


# ---------------------------------------------------------------- store / workflows
@pytest.fixture
def fake_windows(tmp_path, monkeypatch):
    """A temp color folder and in-memory default-profile table instead of the real WCS calls."""
    color = tmp_path / "color"
    color.mkdir()
    defaults = {}
    monkeypatch.setattr(dp, "color_directory", lambda: str(color))
    monkeypatch.setattr(dp, "get_store_dir", lambda: tmp_path / "store")

    def install(src, name=None):
        name = name or Path(src).name
        (color / name).write_bytes(Path(src).read_bytes())
        return name

    monkeypatch.setattr(dp, "install_profile", install)
    monkeypatch.setattr(dp, "set_default_profile", lambda d, n: defaults.__setitem__(d.stable_id, n))
    monkeypatch.setattr(dp, "get_default_profile", lambda d: defaults.get(d.stable_id, ""))
    monkeypatch.setattr(dp, "disassociate_profile", lambda d, n: True)
    return color, defaults


def _display(serial="S1", n=1):
    return dp.Display(rf"\\.\DISPLAY{n}", rf"MONITOR\BNQ7F74\{{x}}\000{n}", "key", model="BenQ SW270C",
                      serial=serial, pnp_id="BNQ7F74")


def test_save_calibration_archives_installs_and_records(tmp_path, fake_windows):
    color, defaults = fake_windows
    spyder = color / "BenQ Generic PnP-1.icm"
    spyder.write_bytes(make_icc({"desc": _desc("BenQ Generic PnP-1")}, created=dt.datetime(2026, 12, 5, 9)))
    store = dp.ProfileStore.load(tmp_path / "store")
    d = _display()
    store.settings_for(d).label = "Left"

    entry = dp.save_calibration(store, d, str(spyder))

    assert entry.profile == "Left_2026-12-05.icm"
    assert (color / "Left_2026-12-05.icm").is_file()
    assert Path(entry.archived).is_file() and Path(entry.archived).parent.name == "Left"
    assert defaults[d.stable_id] == "Left_2026-12-05.icm"
    assert entry.source == "BenQ Generic PnP-1.icm" and entry.created == "2026-12-05"

    reloaded = dp.ProfileStore.load(tmp_path / "store")
    assert reloaded.displays[d.stable_id].label == "Left"
    assert reloaded.owner_of("left_2026-12-05.icm") == d.stable_id
    assert [h.profile for h in reloaded.history_for(d.stable_id)] == ["Left_2026-12-05.icm"]


def test_second_calibration_same_day_gets_suffix(tmp_path, fake_windows):
    color, _ = fake_windows
    spyder = color / "spy.icm"
    spyder.write_bytes(make_icc({}))
    store = dp.ProfileStore.load(tmp_path / "store")
    d = _display()
    store.settings_for(d).label = "Left"
    first = dp.save_calibration(store, d, str(spyder))
    second = dp.save_calibration(store, d, str(spyder))
    assert first.profile != second.profile and second.profile.endswith("_2.icm")


def test_save_calibration_rejects_non_icc(tmp_path, fake_windows):
    color, _ = fake_windows
    bad = color / "bad.icm"
    bad.write_bytes(b"nope")
    with pytest.raises(dp.ProfileError):
        dp.save_calibration(dp.ProfileStore.load(tmp_path / "store"), _display(), str(bad))


def test_activate_history_entry_reinstalls_from_archive(tmp_path, fake_windows):
    color, defaults = fake_windows
    src = color / "spy.icm"
    src.write_bytes(make_icc({}, created=dt.datetime(2026, 6, 1)))
    store = dp.ProfileStore.load(tmp_path / "store")
    d = _display()
    entry = dp.save_calibration(store, d, str(src))
    (color / entry.profile).unlink()
    defaults.clear()

    dp.activate_history_entry(d, entry)

    assert (color / entry.profile).is_file()
    assert defaults[d.stable_id] == entry.profile


def test_cleanup_keeps_newest_two_and_active(tmp_path, fake_windows, monkeypatch):
    color, defaults = fake_windows
    store = dp.ProfileStore.load(tmp_path / "store")
    d = _display()
    store.settings_for(d).label = "Left"
    names = []
    for month in (1, 3, 6, 9):
        src = color / "spy.icm"
        src.write_bytes(make_icc({}, created=dt.datetime(2026, month, 1)))
        names.append(dp.save_calibration(store, d, str(src)).profile)
    monkeypatch.setattr(dp, "installed_display_profiles",
                        lambda: [dp.IccInfo(path=str(p), filename=p.name, device_class="mntr")
                                 for p in color.iterdir()])
    defaults[d.stable_id] = names[0]           # oldest one is active → must be kept

    assert dp.cleanup_candidates(store, [d]) == [names[1]]

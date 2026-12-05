"""
Display calibration profiles (ICC) — reading, assigning, archiving.

Backend for PipelineScript_Global_DisplayProfiles. Three layers:

  ICC parsing (pure, cross-platform)
      read_icc_info() pulls what a person needs to tell profiles apart: the
      description, the date the profile was made (header), the measured white
      luminance ('lumi'), the creator text ('cprt') and the calibration curves
      ('vcgt') that the video card loads.

  Windows display / profile API (ctypes, win32 only)
      list_displays() finds the attached monitors and, through their EDID,
      the model and serial number, so a label follows the physical screen even
      when cables or ports change. get/set_default_profile() use the WCS
      per-device calls in mscms.dll, always in the current-user scope ("Use my
      settings for this device"), which needs no admin rights.
      load_calibration() writes the profile's vcgt curves to the video card.

  Store (JSON in AppData)
      ProfileStore keeps a label per monitor, and a
      history of every calibration saved through the tool, each with an
      archived copy of the profile so any earlier one can be restored.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
import struct
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from shared_appdata import get_appdata_path

IS_WINDOWS = sys.platform == "win32"

PROFILE_EXTENSIONS = (".icm", ".icc")


# ============================================================================
# ICC PARSING
# ============================================================================

@dataclass
class IccInfo:
    path: str
    filename: str
    description: str = ""
    created: Optional[_dt.datetime] = None
    copyright: str = ""
    device_class: str = ""          # 'mntr' for display profiles
    luminance: Optional[float] = None   # cd/m², from the 'lumi' tag
    has_vcgt: bool = False
    size: int = 0

    @property
    def is_display(self) -> bool:
        return self.device_class == "mntr"

    @property
    def is_spyder(self) -> bool:
        text = f"{self.copyright} {self.description}".lower()
        return "datacolor" in text or "spyder" in text


def _s15f16(raw: bytes) -> float:
    return struct.unpack(">i", raw)[0] / 65536.0


def _tag_table(data: bytes) -> Dict[str, Tuple[int, int]]:
    if len(data) < 132:
        return {}
    count = struct.unpack(">I", data[128:132])[0]
    tags = {}
    for n in range(min(count, 200)):
        base = 132 + n * 12
        if base + 12 > len(data):
            break
        sig = data[base:base + 4].decode("latin-1")
        offset, size = struct.unpack(">II", data[base + 4:base + 12])
        if offset + size <= len(data):
            tags[sig] = (offset, size)
    return tags


def _read_text_tag(data: bytes, offset: int, size: int) -> str:
    """Decode a 'desc', 'text' or 'mluc' tag to a plain string."""
    block = data[offset:offset + size]
    kind = block[:4]
    try:
        if kind == b"desc":
            length = struct.unpack(">I", block[8:12])[0]
            return block[12:12 + length].split(b"\0", 1)[0].decode("latin-1").strip()
        if kind == b"text":
            return block[8:].split(b"\0", 1)[0].decode("latin-1").strip()
        if kind == b"mluc":
            records = struct.unpack(">I", block[8:12])[0]
            if records < 1:
                return ""
            length, str_offset = struct.unpack(">II", block[20:28])
            return block[str_offset:str_offset + length].decode("utf-16-be", "replace").rstrip("\0").strip()
    except (struct.error, UnicodeDecodeError):
        pass
    return ""


def _header_date(data: bytes) -> Optional[_dt.datetime]:
    try:
        y, mo, d, h, mi, s = struct.unpack(">6H", data[24:36])
        return _dt.datetime(y, mo, d, h, mi, s)
    except (struct.error, ValueError):
        return None


def parse_icc(data: bytes, path: str = "") -> Optional[IccInfo]:
    """Parse ICC bytes; None when they aren't a profile."""
    if len(data) < 132 or data[36:40] != b"acsp":
        return None
    info = IccInfo(path=path, filename=os.path.basename(path), size=len(data))
    info.device_class = data[12:16].decode("latin-1")
    info.created = _header_date(data)
    tags = _tag_table(data)
    if "desc" in tags:
        info.description = _read_text_tag(data, *tags["desc"])
    if "cprt" in tags:
        info.copyright = _read_text_tag(data, *tags["cprt"])
    if "lumi" in tags:
        offset, size = tags["lumi"]
        if size >= 20 and data[offset:offset + 4] == b"XYZ ":
            info.luminance = _s15f16(data[offset + 12:offset + 16])
    info.has_vcgt = "vcgt" in tags
    return info


def read_icc_info(path: str) -> Optional[IccInfo]:
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None
    return parse_icc(data, path)


Ramp = List[List[int]]   # 3 channels x 256 entries, 0..65535


def identity_ramp() -> Ramp:
    return [[i * 257 for i in range(256)] for _ in range(3)]


def parse_vcgt(data: bytes) -> Optional[Ramp]:
    """Video card gamma table as a 3x256 ramp; None when the profile has none."""
    tags = _tag_table(data)
    if "vcgt" not in tags:
        return None
    offset, size = tags["vcgt"]
    block = data[offset:offset + size]
    if block[:4] != b"vcgt" or len(block) < 12:
        return None
    gamma_type = struct.unpack(">I", block[8:12])[0]

    if gamma_type == 0:                      # table
        channels, entries, entry_size = struct.unpack(">HHH", block[12:18])
        if channels not in (1, 3) or entries < 2 or entry_size not in (1, 2):
            return None
        fmt = ">%d%s" % (entries, "H" if entry_size == 2 else "B")
        scale = 1 if entry_size == 2 else 257
        curves = []
        for ch in range(channels):
            start = 18 + ch * entries * entry_size
            raw = block[start:start + entries * entry_size]
            if len(raw) < entries * entry_size:
                return None
            curves.append([v * scale for v in struct.unpack(fmt, raw)])
        if channels == 1:
            curves = curves * 3
        return [_resample(c, 256) for c in curves]

    if gamma_type == 1:                      # formula: gamma, min, max per channel
        if len(block) < 48:
            return None
        ramp = []
        for ch in range(3):
            base = 12 + ch * 12
            gamma = _s15f16(block[base:base + 4])
            vmin = _s15f16(block[base + 4:base + 8])
            vmax = _s15f16(block[base + 8:base + 12])
            ramp.append([int(round(65535 * (vmin + (vmax - vmin) * (i / 255.0) ** gamma))) for i in range(256)])
        return [[min(max(v, 0), 65535) for v in c] for c in ramp]
    return None


def _resample(curve: Sequence[int], count: int) -> List[int]:
    if len(curve) == count:
        return list(curve)
    out = []
    last = len(curve) - 1
    for i in range(count):
        pos = i * last / (count - 1)
        lo = int(pos)
        hi = min(lo + 1, last)
        frac = pos - lo
        out.append(int(round(curve[lo] * (1 - frac) + curve[hi] * frac)))
    return out


# ============================================================================
# NAMING
# ============================================================================

def safe_label(label: str) -> str:
    """Display label as a filename-safe token: 'Left BenQ' -> 'Left-BenQ'."""
    token = re.sub(r"[^A-Za-z0-9_-]+", "-", label.strip()).strip("-")
    return token or "Display"


def managed_profile_name(label: str, created: Optional[_dt.datetime], luminance: Optional[float] = None,
                         existing: Sequence[str] = ()) -> str:
    """'Left-BenQ_2026-12-05_120cd.icm', with _2, _3 … when that name is taken."""
    date = (created or _dt.datetime.now()).strftime("%Y-%m-%d")
    parts = [safe_label(label), date]
    if luminance and luminance > 0:
        parts.append(f"{int(round(luminance))}cd")
    stem = "_".join(parts)
    taken = {n.lower() for n in existing}
    name, n = f"{stem}.icm", 2
    while name.lower() in taken:
        name = f"{stem}_{n}.icm"
        n += 1
    return name


# ============================================================================
# AGE
# ============================================================================

def age_in_days(created: Optional[_dt.datetime], today: Optional[_dt.date] = None) -> Optional[int]:
    if created is None:
        return None
    return ((today or _dt.date.today()) - created.date()).days


def format_age(days: Optional[int]) -> str:
    if days is None:
        return "-"
    if days < 1:
        return "today"
    if days < 60:
        return f"{days} days"
    return f"{days // 30} months"


# ============================================================================
# WINDOWS: DISPLAYS
# ============================================================================

@dataclass
class Display:
    gdi_name: str                 # \\.\DISPLAY1
    device_id: str                # MONITOR\BNQ7F74\{class}\0002 — what WCS calls take
    device_key: str
    adapter: str = ""
    model: str = ""               # from EDID, e.g. 'BenQ PD2705U'
    serial: str = ""              # from EDID
    pnp_id: str = ""              # BNQ7F74
    primary: bool = False
    x: int = 0                    # desktop position and size, in pixels
    y: int = 0
    width: int = 0
    height: int = 0
    position: str = ""            # 'Left', 'Right', … — filled in by assign_positions()

    @property
    def stable_id(self) -> str:
        """Same physical monitor → same id, whichever port it's on."""
        if self.serial:
            return f"{self.pnp_id}-{self.serial}"
        return self.device_id

    @property
    def number(self) -> str:
        m = re.search(r"DISPLAY(\d+)", self.gdi_name)
        return m.group(1) if m else "?"

    @property
    def place(self) -> str:
        """'Left · main' — where the screen is in the desktop layout. Windows' own
        DISPLAYn numbers don't match the numbers in Settings → Display, so they're not shown."""
        parts = [self.position] if self.position else []
        if self.primary:
            parts.append("main")
        return " · ".join(parts)


_HORIZONTAL = {2: ["Left", "Right"], 3: ["Left", "Middle", "Right"]}
_VERTICAL = {2: ["Top", "Bottom"], 3: ["Top", "Middle", "Bottom"]}


def assign_positions(displays: Sequence[Display]) -> None:
    """Name each display by where it sits on the desktop: Left/Right (or Top/Bottom when
    stacked), '1 from left', '2 from left' … beyond three, nothing for a single screen."""
    count = len(displays)
    if count < 2:
        for d in displays:
            d.position = ""
        return
    centres_x = [d.x + d.width / 2 for d in displays]
    centres_y = [d.y + d.height / 2 for d in displays]
    spread_x = max(centres_x) - min(centres_x)
    spread_y = max(centres_y) - min(centres_y)
    vertical = spread_y > spread_x
    names = (_VERTICAL if vertical else _HORIZONTAL).get(count)
    order = sorted(displays, key=lambda d: (d.y, d.x) if vertical else (d.x, d.y))
    for n, d in enumerate(order):
        d.position = names[n] if names else f"{n + 1} from {'top' if vertical else 'left'}"


def parse_edid(edid: bytes) -> Tuple[str, str]:
    """(model name, serial) from the EDID descriptor blocks."""
    model = serial = ""
    if len(edid) < 128:
        return model, serial
    for base in (54, 72, 90, 108):
        block = edid[base:base + 18]
        if block[:3] != b"\0\0\0":
            continue
        text = block[5:18].split(b"\n", 1)[0].decode("latin-1", "replace").strip()
        if block[3] == 0xFC:
            model = text
        elif block[3] == 0xFF:
            serial = text
    if not serial:
        number = struct.unpack("<I", edid[12:16])[0]
        if number not in (0, 0x01010101):
            serial = str(number)
    return model, serial


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as _w

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _mscms = ctypes.WinDLL("mscms", use_last_error=True)

    class _DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [("cb", _w.DWORD), ("DeviceName", _w.WCHAR * 32), ("DeviceString", _w.WCHAR * 128),
                    ("StateFlags", _w.DWORD), ("DeviceID", _w.WCHAR * 128), ("DeviceKey", _w.WCHAR * 128)]

    class _DEVMODEW(ctypes.Structure):           # display variant of the union
        _fields_ = [("dmDeviceName", _w.WCHAR * 32), ("dmSpecVersion", _w.WORD), ("dmDriverVersion", _w.WORD),
                    ("dmSize", _w.WORD), ("dmDriverExtra", _w.WORD), ("dmFields", _w.DWORD),
                    ("dmPositionX", _w.LONG), ("dmPositionY", _w.LONG), ("dmDisplayOrientation", _w.DWORD),
                    ("dmDisplayFixedOutput", _w.DWORD), ("dmColor", ctypes.c_short),
                    ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                    ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                    ("dmFormName", _w.WCHAR * 32), ("dmLogPixels", _w.WORD), ("dmBitsPerPel", _w.DWORD),
                    ("dmPelsWidth", _w.DWORD), ("dmPelsHeight", _w.DWORD), ("dmDisplayFlags", _w.DWORD),
                    ("dmDisplayFrequency", _w.DWORD), ("dmRest", _w.DWORD * 8)]

    _ENUM_CURRENT_SETTINGS = -1
    _DD_ATTACHED = 0x1
    _DD_PRIMARY = 0x4
    _CLASS_MONITOR = 0x6D6E7472            # 'mntr'
    _SCOPE_SYSTEM = 0
    _SCOPE_USER = 1
    _CPT_ICC = 0
    _CPST_NONE = 4

    _mscms.WcsGetUsePerUserProfiles.argtypes = [_w.LPCWSTR, _w.DWORD, ctypes.POINTER(_w.BOOL)]
    _mscms.WcsSetUsePerUserProfiles.argtypes = [_w.LPCWSTR, _w.DWORD, _w.BOOL]
    _mscms.WcsGetDefaultColorProfileSize.argtypes = [ctypes.c_int, _w.LPCWSTR, ctypes.c_int, ctypes.c_int,
                                                     _w.DWORD, ctypes.POINTER(_w.DWORD)]
    _mscms.WcsGetDefaultColorProfile.argtypes = [ctypes.c_int, _w.LPCWSTR, ctypes.c_int, ctypes.c_int,
                                                 _w.DWORD, _w.DWORD, _w.LPWSTR]
    _mscms.WcsSetDefaultColorProfile.argtypes = [ctypes.c_int, _w.LPCWSTR, ctypes.c_int, ctypes.c_int,
                                                 _w.DWORD, _w.LPCWSTR]
    _mscms.WcsAssociateColorProfileWithDevice.argtypes = [ctypes.c_int, _w.LPCWSTR, _w.LPCWSTR]
    _mscms.WcsDisassociateColorProfileFromDevice.argtypes = [ctypes.c_int, _w.LPCWSTR, _w.LPCWSTR]
    _mscms.InstallColorProfileW.argtypes = [_w.LPCWSTR, _w.LPCWSTR]
    _mscms.UninstallColorProfileW.argtypes = [_w.LPCWSTR, _w.LPCWSTR, _w.BOOL]
    _mscms.GetColorDirectoryW.argtypes = [_w.LPCWSTR, _w.LPWSTR, ctypes.POINTER(_w.DWORD)]
    for _fn in ("WcsGetUsePerUserProfiles", "WcsSetUsePerUserProfiles", "WcsGetDefaultColorProfileSize",
                "WcsGetDefaultColorProfile", "WcsSetDefaultColorProfile", "WcsAssociateColorProfileWithDevice",
                "WcsDisassociateColorProfileFromDevice", "InstallColorProfileW", "UninstallColorProfileW",
                "GetColorDirectoryW"):
        getattr(_mscms, _fn).restype = _w.BOOL

    _gdi32.CreateDCW.argtypes = [_w.LPCWSTR, _w.LPCWSTR, _w.LPCWSTR, ctypes.c_void_p]
    _gdi32.CreateDCW.restype = _w.HDC
    _gdi32.DeleteDC.argtypes = [_w.HDC]
    _gdi32.SetDeviceGammaRamp.argtypes = [_w.HDC, ctypes.c_void_p]
    _gdi32.SetDeviceGammaRamp.restype = _w.BOOL
    _gdi32.GetDeviceGammaRamp.argtypes = [_w.HDC, ctypes.c_void_p]
    _gdi32.GetDeviceGammaRamp.restype = _w.BOOL


class ProfileError(RuntimeError):
    pass


def _win_error(what: str) -> ProfileError:
    code = ctypes.get_last_error() if IS_WINDOWS else 0
    msg = ctypes.FormatError(code).strip() if IS_WINDOWS and code else "unknown error"
    return ProfileError(f"{what}: {msg} (code {code})")


def color_directory() -> str:
    if IS_WINDOWS:
        size = _w.DWORD(520)
        buf = ctypes.create_unicode_buffer(260)
        if _mscms.GetColorDirectoryW(None, buf, ctypes.byref(size)):
            return buf.value
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "spool", "drivers", "color")


def _edid_for_driver_key(pnp_id: str, driver_key: str) -> bytes:
    """EDID from HKLM\\...\\Enum\\DISPLAY\\<pnp>\\<instance> whose Driver value matches."""
    import winreg
    base = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{pnp_id}"
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
    except OSError:
        return b""
    with root:
        n = 0
        while True:
            try:
                instance = winreg.EnumKey(root, n)
            except OSError:
                return b""
            n += 1
            try:
                with winreg.OpenKey(root, instance) as key:
                    driver, _ = winreg.QueryValueEx(key, "Driver")
                if driver.lower() != driver_key.lower():
                    continue
                with winreg.OpenKey(root, instance + r"\Device Parameters") as params:
                    edid, _ = winreg.QueryValueEx(params, "EDID")
                return bytes(edid)
            except OSError:
                continue


def list_displays() -> List[Display]:
    """Attached monitors, primary first."""
    if not IS_WINDOWS:
        return []
    found = []
    a = 0
    while True:
        adapter = _DISPLAY_DEVICEW()
        adapter.cb = ctypes.sizeof(adapter)
        if not _user32.EnumDisplayDevicesW(None, a, ctypes.byref(adapter), 0):
            break
        a += 1
        if not adapter.StateFlags & _DD_ATTACHED:
            continue
        m = 0
        while True:
            mon = _DISPLAY_DEVICEW()
            mon.cb = ctypes.sizeof(mon)
            if not _user32.EnumDisplayDevicesW(adapter.DeviceName, m, ctypes.byref(mon), 0):
                break
            m += 1
            if not mon.StateFlags & _DD_ATTACHED:
                continue
            device_id = mon.DeviceID
            parts = device_id.split("\\")
            pnp_id = parts[1] if len(parts) > 1 else ""
            driver_key = "\\".join(parts[2:]) if len(parts) > 2 else ""
            model, serial = parse_edid(_edid_for_driver_key(pnp_id, driver_key)) if pnp_id else ("", "")
            mode = _DEVMODEW()
            mode.dmSize = ctypes.sizeof(mode)
            if not _user32.EnumDisplaySettingsW(adapter.DeviceName, _ENUM_CURRENT_SETTINGS, ctypes.byref(mode)):
                mode = _DEVMODEW()
            found.append(Display(
                gdi_name=adapter.DeviceName, device_id=device_id, device_key=mon.DeviceKey,
                adapter=adapter.DeviceString, model=model or mon.DeviceString, serial=serial,
                pnp_id=pnp_id, primary=bool(adapter.StateFlags & _DD_PRIMARY),
                x=mode.dmPositionX, y=mode.dmPositionY, width=mode.dmPelsWidth, height=mode.dmPelsHeight))
    assign_positions(found)
    found.sort(key=lambda d: (d.x, d.y))       # as they stand on the desk
    return found


# ============================================================================
# WINDOWS: PROFILE ASSIGNMENT
# ============================================================================

def uses_per_user(display: Display) -> bool:
    flag = _w.BOOL()
    if not _mscms.WcsGetUsePerUserProfiles(display.device_id, _CLASS_MONITOR, ctypes.byref(flag)):
        return False
    return bool(flag.value)


def get_default_profile(display: Display) -> str:
    """Filename of the profile Windows applies to this display ('' when none)."""
    if not IS_WINDOWS:
        return ""
    scope = _SCOPE_USER if uses_per_user(display) else _SCOPE_SYSTEM
    size = _w.DWORD()
    if not _mscms.WcsGetDefaultColorProfileSize(scope, display.device_id, _CPT_ICC, _CPST_NONE, 0,
                                                ctypes.byref(size)):
        return ""
    buf = ctypes.create_unicode_buffer(max(size.value // 2, 1) + 1)
    if not _mscms.WcsGetDefaultColorProfile(scope, display.device_id, _CPT_ICC, _CPST_NONE, 0,
                                            ctypes.sizeof(buf), buf):
        return ""
    return os.path.basename(buf.value)


def set_default_profile(display: Display, profile_name: str) -> None:
    """Make an installed profile the one Windows uses for this display (current user)."""
    if not uses_per_user(display):
        # "Use my settings for this device" — keeps the change per-user, no admin needed.
        if not _mscms.WcsSetUsePerUserProfiles(display.device_id, _CLASS_MONITOR, True):
            raise _win_error("Could not switch the display to per-user profiles")
    if not _mscms.WcsAssociateColorProfileWithDevice(_SCOPE_USER, profile_name, display.device_id):
        raise _win_error(f"Could not assign {profile_name}")
    if not _mscms.WcsSetDefaultColorProfile(_SCOPE_USER, display.device_id, _CPT_ICC, _CPST_NONE, 0,
                                            profile_name):
        raise _win_error(f"Could not make {profile_name} the default")


def disassociate_profile(display: Display, profile_name: str) -> bool:
    ok = False
    for scope in (_SCOPE_USER, _SCOPE_SYSTEM):
        ok = bool(_mscms.WcsDisassociateColorProfileFromDevice(scope, profile_name, display.device_id)) or ok
    return ok


def install_profile(src_path: str, name: Optional[str] = None) -> str:
    """Copy a profile into the Windows color folder under `name`; returns the installed filename."""
    name = name or os.path.basename(src_path)
    dest = os.path.join(color_directory(), name)
    if os.path.normcase(os.path.abspath(src_path)) == os.path.normcase(os.path.abspath(dest)):
        return name
    staged = src_path
    if os.path.basename(src_path) != name:
        staged_dir = get_store_dir() / "staging"
        staged_dir.mkdir(parents=True, exist_ok=True)
        staged = str(staged_dir / name)
        shutil.copy2(src_path, staged)
    try:
        if IS_WINDOWS and _mscms.InstallColorProfileW(None, staged):
            return name
        shutil.copy2(staged, dest)          # the color folder is often user-writable
        return name
    except OSError as exc:
        raise ProfileError(f"Could not install {name}: {exc}") from exc
    finally:
        if staged != src_path:
            try:
                os.remove(staged)
            except OSError:
                pass


def uninstall_profile(name: str) -> None:
    path = os.path.join(color_directory(), name)
    if IS_WINDOWS and _mscms.UninstallColorProfileW(None, path, True):
        return
    try:
        os.remove(path)
    except OSError as exc:
        raise ProfileError(f"Could not remove {name}: {exc}") from exc


def installed_display_profiles() -> List[IccInfo]:
    folder = color_directory()
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        if not name.lower().endswith(PROFILE_EXTENSIONS):
            continue
        info = read_icc_info(os.path.join(folder, name))
        if info and info.is_display:
            out.append(info)
    out.sort(key=lambda i: (i.created or _dt.datetime.min), reverse=True)
    return out


# ============================================================================
# WINDOWS: CALIBRATION CURVES
# ============================================================================

def _ramp_buffer(ramp: Ramp):
    buf = (_w.WORD * 768)()
    for ch in range(3):
        for i in range(256):
            buf[ch * 256 + i] = ramp[ch][i]
    return buf


def get_current_ramp(display: Display) -> Optional[Ramp]:
    if not IS_WINDOWS:
        return None
    hdc = _gdi32.CreateDCW("DISPLAY", display.gdi_name, None, None)
    if not hdc:
        return None
    try:
        buf = (_w.WORD * 768)()
        if not _gdi32.GetDeviceGammaRamp(hdc, buf):
            return None
        return [[buf[ch * 256 + i] for i in range(256)] for ch in range(3)]
    finally:
        _gdi32.DeleteDC(hdc)


def load_calibration(display: Display, profile_path: str) -> bool:
    """Load the profile's vcgt curves into the video card (linear when it has none).
    Returns False when the profile has no curves and a linear ramp was loaded."""
    with open(profile_path, "rb") as fh:
        ramp = parse_vcgt(fh.read())
    has_curves = ramp is not None
    ramp = ramp or identity_ramp()
    hdc = _gdi32.CreateDCW("DISPLAY", display.gdi_name, None, None)
    if not hdc:
        raise _win_error(f"Could not open {display.gdi_name}")
    try:
        if not _gdi32.SetDeviceGammaRamp(hdc, _ramp_buffer(ramp)):
            raise _win_error("Windows refused the calibration curves")
    finally:
        _gdi32.DeleteDC(hdc)
    return has_curves


def find_spyder_exe() -> str:
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")):
        if not base:
            continue
        root = os.path.join(base, "Datacolor")
        if not os.path.isdir(root):
            continue
        for sub in sorted(os.listdir(root), reverse=True):
            if sub.lower().startswith("spyder"):
                exe = os.path.join(root, sub, sub + ".exe")
                if os.path.isfile(exe):
                    return exe
    return ""


# ============================================================================
# STORE
# ============================================================================

def get_store_dir() -> Path:
    return get_appdata_path() / "display_profiles"


@dataclass
class HistoryEntry:
    stable_id: str
    profile: str            # installed filename
    archived: str           # absolute path of the archived copy
    created: str            # ISO date of the profile header
    saved: str              # ISO timestamp when saved through the tool
    source: str = ""        # original filename (e.g. Spyder's 'BenQ Generic PnP-1.icm')
    luminance: Optional[float] = None


@dataclass
class DisplaySettings:
    label: str = ""


@dataclass
class ProfileStore:
    root: Path
    displays: Dict[str, DisplaySettings] = field(default_factory=dict)
    history: List[HistoryEntry] = field(default_factory=list)

    @property
    def path(self) -> Path:
        return self.root / "display_profiles.json"

    @property
    def archive_dir(self) -> Path:
        return self.root / "archive"

    @classmethod
    def load(cls, root: Optional[Path] = None) -> "ProfileStore":
        store = cls(root=Path(root) if root else get_store_dir())
        try:
            data = json.loads(store.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return store
        for key, value in (data.get("displays") or {}).items():
            store.displays[key] = DisplaySettings(label=value.get("label", ""))
        for item in data.get("history") or []:
            try:
                store.history.append(HistoryEntry(**item))
            except TypeError:
                continue
        return store

    def save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        data = {"displays": {k: asdict(v) for k, v in self.displays.items()},
                "history": [asdict(h) for h in self.history]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def settings_for(self, display: Display) -> DisplaySettings:
        if display.stable_id not in self.displays:
            self.displays[display.stable_id] = DisplaySettings(
                label=display.position or display.model or "Display")
        return self.displays[display.stable_id]

    def history_for(self, stable_id: str) -> List[HistoryEntry]:
        return sorted((h for h in self.history if h.stable_id == stable_id),
                      key=lambda h: (h.created, h.saved), reverse=True)

    def owner_of(self, profile_name: str) -> Optional[str]:
        """stable_id of the monitor a managed profile was calibrated for."""
        for h in self.history:
            if h.profile.lower() == profile_name.lower():
                return h.stable_id
        return None

    def archive(self, src_path: str, label: str, name: str) -> str:
        folder = self.archive_dir / safe_label(label)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / name
        shutil.copy2(src_path, dest)
        return str(dest)


# ============================================================================
# WORKFLOWS
# ============================================================================

def save_calibration(store: ProfileStore, display: Display, src_path: str) -> HistoryEntry:
    """Archive a fresh profile under a dated name, install it and make it this display's default.

    The source (typically the file Spyder just wrote, which it will overwrite next time) is left
    in place but no longer associated with the display.
    """
    info = read_icc_info(src_path)
    if info is None:
        raise ProfileError(f"{os.path.basename(src_path)} is not an ICC profile")
    settings = store.settings_for(display)
    taken = [p.filename for p in installed_display_profiles()] + [h.profile for h in store.history]
    name = managed_profile_name(settings.label, info.created, info.luminance, taken)
    archived = store.archive(src_path, settings.label, name)
    install_profile(archived, name)
    set_default_profile(display, name)
    source = os.path.basename(src_path)
    if source.lower() != name.lower():
        disassociate_profile(display, source)
    entry = HistoryEntry(stable_id=display.stable_id, profile=name, archived=archived,
                         created=(info.created or _dt.datetime.now()).date().isoformat(),
                         saved=_dt.datetime.now().isoformat(timespec="seconds"), source=source,
                         luminance=round(info.luminance, 1) if info.luminance else None)
    store.history.append(entry)
    store.save()
    return entry


def activate_history_entry(display: Display, entry: HistoryEntry) -> str:
    """Re-install an archived profile if needed and make it the display's default."""
    installed = os.path.join(color_directory(), entry.profile)
    if not os.path.isfile(installed):
        if not os.path.isfile(entry.archived):
            raise ProfileError(f"The archived copy of {entry.profile} is missing: {entry.archived}")
        install_profile(entry.archived, entry.profile)
    set_default_profile(display, entry.profile)
    return installed


def cleanup_candidates(store: ProfileStore, displays: Sequence[Display], keep_per_display: int = 2) -> List[str]:
    """Installed profiles safe to remove: archived by this tool, not active anywhere, and older than
    the newest `keep_per_display` of their monitor."""
    active = {get_default_profile(d).lower() for d in displays}
    installed = {i.filename.lower() for i in installed_display_profiles()}
    out = []
    for stable_id in {h.stable_id for h in store.history}:
        for h in store.history_for(stable_id)[keep_per_display:]:
            name = h.profile.lower()
            if name in installed and name not in active and os.path.isfile(h.archived):
                out.append(h.profile)
    return sorted(set(out))

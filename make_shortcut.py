#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate a desktop launcher for fastrack_hub.py next to this script: a
Windows .lnk shortcut, or a minimal macOS .app bundle.

Resolves all paths relative to the script's own location, so it works on any
PC where the floriandheer repo is cloned. Run once after setup; pin the
result to the taskbar/Dock.
"""

import os
import sys
import time
import shutil
import platform


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TARGET_SCRIPT = os.path.join(SCRIPT_DIR, "fastrack_hub.py")
ICON_PATH = os.path.join(SCRIPT_DIR, "assets", "Favicon_FlorianDheer.ico")
MAC_ICON_PNG = os.path.join(SCRIPT_DIR, "assets", "Fastrack_AppIcon.png")
MAC_ICON_NAME = "Fastrack"
SHORTCUT_PATH = os.path.join(SCRIPT_DIR, "Fastrack.lnk")
APP_BUNDLE_PATH = os.path.join(SCRIPT_DIR, "Fastrack.app")
APP_USER_MODEL_ID = "floriandheer.fastrack"


def find_pythonw():
    """Locate the windowed Python launcher to use as the shortcut's target.

    Prefers the ``pyw`` Python Launcher for Windows (py.exe's windowed
    sibling): it resolves the registered default interpreter the same way
    `py`/`pyw` always do, independent of whatever `python.exe` happens to
    be first on PATH or was used to run this script. That matters on
    machines with multiple Pythons on PATH (e.g. a bundled interpreter
    from another app shadowing the real one) - trusting sys.executable or
    a bare PATH search for "pythonw.exe" can silently pick the wrong one.

    Falls back to the active interpreter's own folder, then a plain PATH
    search, for machines without the launcher installed.
    """
    on_path = shutil.which("pyw")
    if on_path:
        return on_path
    candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if os.path.exists(candidate):
        return candidate
    on_path = shutil.which("pythonw.exe") or shutil.which("pythonw")
    if on_path:
        return on_path
    raise FileNotFoundError("pythonw.exe not found — install Python or add it to PATH.")


def build_shortcut(pythonw_exe: str) -> None:
    """Write the .lnk through Windows' own shortcut object.

    FastRack's AppUserModelID is in it, the one fastrack_hub.py gives its window:
    once this shortcut is pinned, its icon and the open window are one button on
    the taskbar, and a click on it brings the window to the front.

    The file is written once, with everything in it. Synology Drive and other
    programs open a file as soon as it changes, and changing it a second time
    then fails: "Unable to remove the file to be replaced".
    """
    if not os.path.exists(TARGET_SCRIPT):
        raise FileNotFoundError(f"Missing target script: {TARGET_SCRIPT}")

    import ctypes
    import uuid
    from ctypes import POINTER, byref, c_int, c_void_p, c_wchar_p, cast, pointer

    class Key(ctypes.Structure):                # PROPERTYKEY
        _fields_ = [("group", ctypes.c_byte * 16), ("number", ctypes.c_ulong)]

    class Text(ctypes.Structure):               # a PROPVARIANT with a text in it
        _fields_ = [("kind", ctypes.c_ushort), ("_reserved", ctypes.c_ushort * 3),
                    ("text", c_wchar_p), ("_rest", c_void_p)]

    def guid(text):
        return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)

    def call(thing, index, *args):
        functions = cast(cast(thing, POINTER(c_void_p))[0], POINTER(c_void_p))
        ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *map(type, args))(functions[index])(thing, *args)

    def interface(thing, name):
        found = c_void_p()
        call(thing, 0, pointer(guid(name)), pointer(found))               # QueryInterface
        return found

    ctypes.oledll.ole32.CoInitialize(None)
    link = c_void_p()
    in_this_process = 1
    ctypes.oledll.ole32.CoCreateInstance(
        guid("00021401-0000-0000-C000-000000000046"), None, in_this_process,
        guid("000214F9-0000-0000-C000-000000000046"), byref(link))        # ShellLink, IShellLinkW
    call(link, 20, c_wchar_p(pythonw_exe))                                # SetPath
    call(link, 11, c_wchar_p(f'"{TARGET_SCRIPT}"'))                       # SetArguments
    call(link, 9, c_wchar_p(SCRIPT_DIR))                                  # SetWorkingDirectory
    call(link, 7, c_wchar_p("Fastrack Pipeline Hub"))                     # SetDescription
    if os.path.exists(ICON_PATH):
        call(link, 17, c_wchar_p(ICON_PATH), c_int(0))                    # SetIconLocation

    store = interface(link, "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")       # IPropertyStore
    app_id = Key(guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5)         # System.AppUserModel.ID
    call(store, 6, pointer(app_id), pointer(Text(31, text=APP_USER_MODEL_ID)))    # SetValue, VT_LPWSTR
    call(store, 7)                                                        # Commit

    file = interface(link, "0000010B-0000-0000-C000-000000000046")        # IPersistFile
    end = time.monotonic() + 5                  # for a program that has the file to itself
    while True:
        try:
            return call(file, 6, c_wchar_p(SHORTCUT_PATH), c_int(True))   # Save
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.2)


def build_mac_icon(resources_dir: str):
    """Write Resources/Fastrack.icns from the app-icon PNG.

    Returns the icon file name for CFBundleIconFile, or None (generic icon)
    if the PNG or Pillow is missing - the launcher still works without it.
    """
    if not os.path.exists(MAC_ICON_PNG):
        print(f"Warning: {MAC_ICON_PNG} missing, app will use the generic icon "
              "(run make_app_icon.py).", file=sys.stderr)
        return None
    try:
        from PIL import Image
    except ImportError:
        print("Warning: Pillow not installed, app will use the generic icon.",
              file=sys.stderr)
        return None

    os.makedirs(resources_dir, exist_ok=True)
    with Image.open(MAC_ICON_PNG) as image:
        image.convert("RGBA").save(
            os.path.join(resources_dir, f"{MAC_ICON_NAME}.icns"), format="ICNS"
        )
    return MAC_ICON_NAME


def build_mac_app() -> None:
    """Build a minimal .app bundle that launches fastrack_hub.py.

    No visible Terminal window - matches the Windows .lnk's "just opens
    the GUI" experience, and can be dragged to the Dock or opened from
    Finder/Spotlight like any other Mac app.
    """
    if not os.path.exists(TARGET_SCRIPT):
        raise FileNotFoundError(f"Missing target script: {TARGET_SCRIPT}")

    contents_dir = os.path.join(APP_BUNDLE_PATH, "Contents")
    macos_dir = os.path.join(contents_dir, "MacOS")
    os.makedirs(macos_dir, exist_ok=True)

    # sys.executable — the interpreter actually running this script — not a
    # fresh `which python3` lookup, so the launcher uses the exact
    # environment the user already installed requirements.txt into.
    #
    # `arch -<machine>` pins the architecture that environment was installed
    # for. The python.org interpreter is a universal binary, and when the
    # bundle's shell-script launcher is started by Finder/Dock, macOS can run
    # it under Rosetta (x86_64) - after which every arm64-only compiled
    # package (Pillow, ...) fails to import with "incompatible architecture".
    # That is what silently dropped the header logo for double-clicked
    # launches while terminal launches worked.
    machine = platform.machine()
    arch_prefix = f"arch -{machine} " if machine in ("arm64", "x86_64") else ""
    # A Mac knows a running program by the app it was started in. Through a link
    # in here that is Fastrack.app; as python3 it is "Python", with an icon of its
    # own in the Dock next to this one. Python then has to be told where it is.
    program = os.path.join(sys.base_prefix, "Resources", "Python.app", "Contents", "MacOS", "Python")
    link = os.path.join(macos_dir, "Python")
    if os.path.lexists(link):
        os.remove(link)
    if os.path.exists(program):
        os.symlink(program, link)
    in_venv = sys.prefix != sys.base_prefix
    python = sys.executable if in_venv else os.path.join(sys.base_prefix, "bin", "python3")
    launcher_path = os.path.join(macos_dir, "Fastrack")
    with open(launcher_path, "w", encoding="utf-8") as f:
        f.write(
            "#!/bin/bash\n"
            'here="$(cd "${0%/*}" && pwd)"\n'
            f'cd "{SCRIPT_DIR}"\n'
            'if [ -x "$here/Python" ]; then     # one icon in the Dock: see make_shortcut.py\n'
            f'    export __PYVENV_LAUNCHER__="{python}"\n'
            f'    exec {arch_prefix}"$here/Python" "{TARGET_SCRIPT}" "$@"\n'
            "fi\n"
            f'exec {arch_prefix}"{sys.executable}" "{TARGET_SCRIPT}" "$@"\n'
        )
    os.chmod(launcher_path, 0o755)

    icon_file = build_mac_icon(os.path.join(contents_dir, "Resources"))
    icon_plist = (
        '    <key>CFBundleIconFile</key>\n'
        f'    <string>{icon_file}</string>\n'
        if icon_file else ""
    )

    plist_path = os.path.join(contents_dir, "Info.plist")
    with open(plist_path, "w", encoding="utf-8") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n'
            '<dict>\n'
            '    <key>CFBundleName</key>\n'
            '    <string>Fastrack</string>\n'
            '    <key>CFBundleExecutable</key>\n'
            '    <string>Fastrack</string>\n'
            '    <key>CFBundleIdentifier</key>\n'
            '    <string>com.floriandheer.fastrack</string>\n'
            '    <key>CFBundlePackageType</key>\n'
            '    <string>APPL</string>\n'
            '    <key>CFBundleShortVersionString</key>\n'
            '    <string>1.0</string>\n'
            f'{icon_plist}'
            '    <key>NSHighResolutionCapable</key>\n'
            '    <true/>\n'
            '</dict>\n'
            '</plist>\n'
        )

    # Finder/Dock cache bundle icons by modification time; bump it so a
    # regenerated bundle shows the new icon without a manual cache clear.
    os.utime(APP_BUNDLE_PATH)


def main() -> int:
    try:
        if sys.platform == "win32":
            pythonw_exe = find_pythonw()
            build_shortcut(pythonw_exe)
            print(f"Created: {SHORTCUT_PATH}")
            print(f"  Target: {pythonw_exe} \"{TARGET_SCRIPT}\"")
            print(f"  Icon:   {ICON_PATH if os.path.exists(ICON_PATH) else '(default)'}")
            print("Right-click the .lnk and choose 'Pin to taskbar' or 'Pin to Start'.")
        elif sys.platform == "darwin":
            build_mac_app()
            print(f"Created: {APP_BUNDLE_PATH}")
            print("Drag Fastrack.app to the Dock, or double-click it from Finder.")
            print("First launch: right-click -> Open (it's unsigned, so Gatekeeper")
            print("needs one-time approval - after that, double-click works normally).")
        else:
            print("No desktop-shortcut generator for this platform yet.", file=sys.stderr)
            return 1
    except OSError as exc:
        print(f"Failed to create shortcut: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())

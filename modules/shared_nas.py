"""
The NAS: its shared folders in Explorer or Finder, and its web interface in the browser.

Its address is in Settings > Paths, so only on this computer: never write a real one in the code, which is public. Whether it is
there is asked with a short limit, and by the caller in the background: a folder check on a network path can hang for a minute.
FastRack keeps no password. Explorer, Finder and the browser ask for it and remember it themselves.
"""
import re
import socket
import subprocess
import sys
import webbrowser
from urllib.parse import quote, urlsplit

SMB = 445
WEB_PORTS = ((5000, "http"), (5001, "https"))       # as Synology ships it
TIMEOUT = 3                                         # seconds, per try


def split_address(text):
    """(name, folder) of what somebody fills in: \\\\Name, Name, 192.168.1.20, smb://name/folder. ("", "") for nothing."""
    parts = re.sub(r"^\s*smb:", "", text or "", flags=re.I).replace("\\", "/").strip().strip("/").split("/")
    host, folder = parts[0].strip(), "/".join(p for p in parts[1:] if p)
    if host and not re.fullmatch(r"\w[\w.-]*", host):
        raise ValueError(f"{text.strip()!r} is not an address. Fill in the name or the IP address of the NAS, like \\\\NAS or 192.168.1.20")
    return host, folder


def web_address(text):
    """With http:// in front when it was left out. "" for nothing."""
    text = (text or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = ("https://" if re.match(r"[^/]+:(5001|443)(/|$)", text) else "http://") + text
    try:
        parts = urlsplit(text)
        fine = parts.scheme in ("http", "https") and parts.hostname and not re.search(r"\s", text)
        parts.port          # a wrong one raises
    except ValueError:
        fine = False
    if not fine:
        raise ValueError(f"{text!r} is not a web address. Use one like http://192.168.1.20:5000")
    return text


def _answers(host, port):
    try:
        socket.create_connection((host, port), TIMEOUT).close()
        return True
    except (OSError, UnicodeError):
        return False


def _names(host):
    """A Mac often knows a computer at home only as name.local."""
    return [host] if "." in host else [host, f"{host}.local"]


def find_folder(address):
    """What Explorer or Finder has to open, None when the NAS doesn't answer. Takes a few seconds then."""
    host, folder = split_address(address)
    name = next((n for n in _names(host) if _answers(n, SMB)), None) if host else None
    if name is None:
        return None
    if sys.platform == "win32":
        return "\\\\" + "\\".join([name, *folder.split("/")] if folder else [name])
    return f"smb://{name}" + (f"/{quote(folder)}" if folder else "")


def find_web(address, web=""):
    """The web interface: what was filled in for it, else the usual port of the NAS. None when that doesn't answer."""
    if web:
        return web_address(web)         # may be anywhere, QuickConnect too: the browser says it when it isn't there
    host, _folder = split_address(address)
    return next((f"{scheme}://{n}:{port}/" for n in _names(host) for port, scheme in WEB_PORTS if _answers(n, port)), None) if host else None


def open_folder(target):
    """target: from find_folder(). Not open_path(): that asks first whether the path exists, and \\\\Name alone never does."""
    subprocess.Popen([{"win32": "explorer", "darwin": "open"}.get(sys.platform, "xdg-open"), target])


def open_web(target):
    webbrowser.open(target)

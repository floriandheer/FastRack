"""
Secrets (passwords, API keys) in the system's own credential store instead of
plain-text settings files.

- Windows: Credential Manager, as generic credentials named "FastRack:<name>"
  (Control Panel > Credential Manager > Windows Credentials). Called through
  the Windows API directly: no package needed, nothing added to start-up.
- macOS (and Linux): the keychain, through the keyring package.

A settings file keeps all its other values. Its secret fields are left empty
and their values live in the credential store under names such as
"woocommerce/consumer_secret", so neither the settings files nor the daily
profile backup hold a password.

A store lists its secret fields (SecretField: where the value sits in its
settings dict and its name in the credential store) and calls:

- fill(config, fields) after loading: an empty field gets its stored value. A
  value still in the file (written before this module) is moved into the
  store, and fill returns True so the caller saves the file without it.
- strip(config, fields) before saving: returns a copy with those fields
  emptied, once their values are stored. A field left empty removes its
  stored value. A value that could not be stored stays in the copy: a secret
  is never dropped.

Without a usable store (keyring missing on a Mac, no keychain on a headless
Linux) both leave the settings as they are, so the values stay in the file as
before, and a warning is logged once.

FASTRACK_SECRETS=memory keeps secrets in memory only. The test suite sets it,
so no test reads or writes the real credential store.
"""

import copy
import os
import sys
import threading
from dataclasses import dataclass
from typing import Dict, Iterable, Tuple

from shared_logging import get_logger

logger = get_logger(__name__)

SERVICE = "FastRack"
BACKEND_ENV = "FASTRACK_SECRETS"


@dataclass(frozen=True)
class SecretField:
    path: Tuple[str, ...]      # keys leading to the value in the settings dict
    name: str                  # its name in the credential store


class SecretStoreError(RuntimeError):
    """The credential store refused a read or write."""


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------

class _MemoryStore:
    label = "memory (tests)"

    def __init__(self):
        self.values: Dict[str, str] = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


class _WindowsCredentials:
    """Generic credentials in Credential Manager, for this user on this computer."""

    label = "Windows Credential Manager"
    _GENERIC = 1                  # CRED_TYPE_GENERIC
    _PERSIST_LOCAL_MACHINE = 2    # survives logoff; not roamed to other computers
    _NOT_FOUND = 1168             # ERROR_NOT_FOUND
    _MAX_BLOB = 5 * 512           # CRED_MAX_CREDENTIAL_BLOB_SIZE

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                        ("LastWritten", FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                        ("UserName", wintypes.LPWSTR)]

        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._ctypes, self._CREDENTIAL = ctypes, CREDENTIAL
        self._read = advapi.CredReadW
        self._read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                               ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
        self._read.restype = wintypes.BOOL
        self._write = advapi.CredWriteW
        self._write.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        self._write.restype = wintypes.BOOL
        self._delete = advapi.CredDeleteW
        self._delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._delete.restype = wintypes.BOOL
        self._free = advapi.CredFree
        self._free.argtypes = [ctypes.c_void_p]
        self._free.restype = None

    @staticmethod
    def _target(name):
        return f"{SERVICE}:{name}"

    def _error(self, action, name):
        code = self._ctypes.get_last_error()
        return SecretStoreError(f"Credential Manager could not {action} {name}: "
                                f"{self._ctypes.FormatError(code).strip()} ({code})")

    def get(self, name):
        ctypes = self._ctypes
        found = ctypes.POINTER(self._CREDENTIAL)()
        if not self._read(self._target(name), self._GENERIC, 0, ctypes.byref(found)):
            if ctypes.get_last_error() == self._NOT_FOUND:
                return None
            raise self._error("read", name)
        try:
            cred = found.contents
            return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
        finally:
            self._free(found)

    def set(self, name, value):
        ctypes = self._ctypes
        blob = value.encode("utf-16-le")
        if len(blob) > self._MAX_BLOB:
            raise SecretStoreError(f"{name} is too long for Credential Manager")
        buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = self._CREDENTIAL(
            Type=self._GENERIC, TargetName=self._target(name), Comment="FastRack",
            CredentialBlobSize=len(blob),
            CredentialBlob=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
            Persist=self._PERSIST_LOCAL_MACHINE, UserName=name)
        if not self._write(ctypes.byref(cred), 0):
            raise self._error("save", name)

    def delete(self, name):
        if not self._delete(self._target(name), self._GENERIC, 0):
            if self._ctypes.get_last_error() != self._NOT_FOUND:
                raise self._error("remove", name)


class _Keychain:
    """The keyring package's store: the Keychain on macOS."""

    def __init__(self):
        import keyring
        from keyring.backends import fail
        self._keyring = keyring.get_keyring()
        if isinstance(self._keyring, fail.Keyring):
            raise RuntimeError("keyring has no usable backend here")
        self._keyring.get_password(SERVICE, "__probe__")   # a store that is there but broken fails now
        self.label = "macOS Keychain" if sys.platform == "darwin" else "the system keyring"

    def get(self, name):
        return self._keyring.get_password(SERVICE, name)

    def set(self, name, value):
        self._keyring.set_password(SERVICE, name, value)

    def delete(self, name):
        from keyring.errors import PasswordDeleteError
        try:
            self._keyring.delete_password(SERVICE, name)
        except PasswordDeleteError:
            pass


_lock = threading.Lock()
_store = None
_resolved = False


def _backend():
    """The credential store for this process, or None without one."""
    global _store, _resolved
    with _lock:
        if not _resolved:
            _resolved = True
            try:
                if os.environ.get(BACKEND_ENV) == "memory":
                    _store = _MemoryStore()
                elif sys.platform == "win32":
                    _store = _WindowsCredentials()
                else:
                    _store = _Keychain()
            except Exception as exc:          # noqa: BLE001 - any failure means "no store"
                _store = None
                logger.warning(f"No credential store ({exc}); passwords stay in the "
                               f"settings files. Install the requirements to fix this.")
        return _store


def available() -> bool:
    return _backend() is not None


def store_label() -> str:
    """Where secrets are kept, for the user ("Windows Credential Manager")."""
    store = _backend()
    return store.label if store else "the settings file"


def get(name: str) -> str:
    """The stored value, or "" when there is none (or no store)."""
    store = _backend()
    if store is None:
        return ""
    try:
        return store.get(name) or ""
    except Exception as exc:                  # noqa: BLE001
        logger.error(f"Could not read {name} from {store.label}: {exc}")
        return ""


def put(name: str, value: str) -> None:
    """Store `value` under `name`; an empty value removes it. Raises
    SecretStoreError when there is no store or it refuses."""
    store = _backend()
    if store is None:
        raise SecretStoreError("No credential store on this computer")
    try:
        if value:
            store.set(name, value)
        else:
            store.delete(name)
    except SecretStoreError:
        raise
    except Exception as exc:                  # noqa: BLE001
        raise SecretStoreError(f"{store.label} could not save {name}: {exc}") from exc


# ---------------------------------------------------------------------------
# Settings dicts
# ---------------------------------------------------------------------------

def _parent(config, path):
    """The dict holding the field, or None when the path is not there."""
    node = config
    for key in path[:-1]:
        node = node.get(key) if isinstance(node, dict) else None
        if node is None:
            return None
    return node if isinstance(node, dict) else None


def fill(config: dict, fields: Iterable[SecretField]) -> bool:
    """Put stored secrets into `config` (in place). Returns True when a value
    was found in the settings themselves and moved into the store: the caller
    should then save, so the file loses it."""
    if not available():
        return False
    moved = False
    for field in fields:
        parent = _parent(config, field.path)
        if parent is None:
            continue
        key = field.path[-1]
        value = parent.get(key) or ""
        if value:
            try:
                put(field.name, value)
                moved = True
                logger.info(f"Moved {field.name} from the settings file into {store_label()}")
            except SecretStoreError as exc:
                logger.error(f"{exc}; it stays in the settings file")
        else:
            stored = get(field.name)
            if stored:
                parent[key] = stored
    return moved


def strip(config: dict, fields: Iterable[SecretField]) -> dict:
    """A copy of `config` without the secret values, once they are stored."""
    clean = copy.deepcopy(config)
    if not available():
        return clean
    for field in fields:
        parent = _parent(clean, field.path)
        if parent is None:
            continue
        key = field.path[-1]
        try:
            put(field.name, parent.get(key) or "")
        except SecretStoreError as exc:
            logger.error(f"{exc}; it stays in the settings file")
            continue
        if key in parent:
            parent[key] = ""
    return clean


def _reset_for_tests(store=None) -> None:
    """Forget the resolved store (tests switch between backends)."""
    global _store, _resolved
    with _lock:
        _store, _resolved = store, store is not None

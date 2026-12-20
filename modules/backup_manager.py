"""Shared backup storage. The catalog belongs to the profile, never to project data."""
from contextlib import closing, contextmanager
from datetime import datetime
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import tempfile
import zipfile

import project_identity

SQL_ARCNAME = "__db__.sql"


def fail_walk(error):
    raise error


def component(name):
    if (not name or name in (".", "..") or PureWindowsPath(name).name != name
            or ":" in name or name.endswith((" ", "."))):
        raise ValueError(f"Invalid collection name: {name}")
    return name


class Catalog:
    """One stable location per project per backup root. Never claim an orphan by name."""

    def __init__(self, profile, root):
        self.path = Path(profile) / "backup_collections.sqlite"
        self.root = Path(root)
        self.key = os.path.normcase(str(self.root.resolve()))

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS collections (
                root TEXT NOT NULL, project_id TEXT NOT NULL, folder TEXT NOT NULL COLLATE NOCASE,
                PRIMARY KEY(root, project_id), UNIQUE(root, folder))""")
            yield db

    def _folder(self, relative):
        folder = self.root / relative
        if not folder.resolve().is_relative_to(self.root.resolve()) or folder.resolve() == self.root.resolve():
            raise ValueError("Backup folder is outside its root")
        return folder

    def bind(self, db, pid, relative):
        project_identity.validate(pid)
        self._folder(relative)
        match = db.execute("SELECT folder FROM collections WHERE root=? AND project_id=?",
                           (self.key, pid)).fetchone()
        if match:
            return self._folder(match[0])
        db.execute("INSERT INTO collections VALUES(?,?,?)", (self.key, pid, str(relative)))
        return self._folder(relative)

    def locate(self, name, personal, pid=None):
        relative = Path("_Personal" if personal else "") / component(name)
        default = self._folder(relative)
        if self.path.is_file():
            uri = self.path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as db:
                if pid:
                    match = db.execute("SELECT folder FROM collections WHERE root=? AND project_id=?",
                                       (self.key, pid)).fetchone()
                    if match:
                        return self._folder(match[0])
                if db.execute("SELECT 1 FROM collections WHERE root=? AND folder=?",
                              (self.key, str(relative))).fetchone():
                    raise ValueError(f"Backup collection belongs to another project: {name}")
        if not pid:
            return default
        if default.exists() and any(default.iterdir()):
            raise ValueError(f"Review existing unlinked backups for {name} before connecting them")
        with self.transaction() as db:
            return self.bind(db, pid, relative)


def verify(path, kind=None):
    """Read every member, check CRCs and validate the expected restore layout."""
    with zipfile.ZipFile(path) as z:
        names = set()
        for item in z.infolist():
            member = PureWindowsPath(item.filename)
            if member.anchor or ".." in member.parts or ":" in item.filename:
                raise ValueError("Unsafe ZIP entry")
            if not item.is_dir():
                if item.filename in names:
                    raise ValueError("Duplicate ZIP entry")
                names.add(item.filename)
        if not names:
            raise ValueError("Backup has no files")
        if kind == "wordpress":
            if (SQL_ARCNAME not in names or not z.getinfo(SQL_ARCNAME).file_size
                    or not any(n.startswith("files/") for n in names)):
                raise ValueError("Incomplete WordPress backup")
        if kind == "env" and not all(n.startswith(("etc/", "usr/")) for n in names):
            raise ValueError("Invalid environment backup")
        bad = z.testzip()
        if bad:
            raise ValueError(f"Failed ZIP integrity check: {bad}")
        return len(names)


def history(folder, kind):
    folder = Path(folder)
    key = "laragon" if kind == "env" else folder.name
    pattern = re.compile(re.escape(f"{kind}_{key}_") + r"(\d{4}-\d\d-\d\d_\d{6})\.zip", re.I)
    entries = []
    if folder.is_dir():
        for path in folder.iterdir():
            match = pattern.fullmatch(path.name)
            if match and not path.is_symlink() and path.is_file():
                try:
                    date = datetime.strptime(match[1], "%Y-%m-%d_%H%M%S")
                except ValueError:
                    continue
                entries.append((date, path))
    return sorted(entries, reverse=True)


def rotate(folder, kind, keep, created, log):
    """Only invoked after our newly committed ZIP has passed verification."""
    if not isinstance(keep, int) or keep < 1:
        raise ValueError("Retention must be a positive number")
    entries = history(folder, kind)
    if not entries or entries[0][1] != created:
        return  # clock skew, concurrent writer or unexpected name
    for _, old in entries[keep:]:
        try:
            old.unlink()
            log(f"Rotated: {old.name}")
        except OSError as exc:
            log(f"Kept {old.name}: {exc}")


@contextmanager
def verified_zip(target, kind, keep=None, log=lambda message: None):
    """Stage alongside destination and publish without replacing an existing ZIP."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if keep is not None and (not isinstance(keep, int) or keep < 1):
        raise ValueError("Invalid retention")
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".creating-") as tmp:
        stage = Path(tmp) / "snapshot.tmp"
        with zipfile.ZipFile(stage, "x", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            yield z
        verify(stage, kind)
        if os.name == "nt":
            stage.rename(target)
        else:
            os.link(stage, target)
    if keep is not None:
        rotate(target.parent, "dev" if kind == "wordpress" else kind, keep, target, log)


def snapshot_tree(source, folder, kind, keep, exclude=(), log=lambda message: None):
    source, folder = Path(source), Path(folder)
    if not source.is_dir() or folder.resolve().is_relative_to(source.resolve()):
        raise ValueError("Invalid backup source or destination")
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    target = folder / f"{kind}_{folder.name}_{stamp}.zip"
    with verified_zip(target, kind, keep, log) as z:
        for directory, dirs, files in os.walk(source, onerror=fail_walk):
            dirs[:] = [d for d in dirs if d not in exclude]
            for filename in files:
                file = Path(directory) / filename
                z.write(file, file.relative_to(source))
    return target


def restore_copy(path, parent):
    """Extract to a newly allocated folder, never overlay a working project."""
    verify(path)
    with zipfile.ZipFile(path) as z:
        out = Path(tempfile.mkdtemp(prefix=Path(path).stem + "-", dir=parent))
        z.extractall(out)
    return out

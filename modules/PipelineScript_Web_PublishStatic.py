#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Web_PublishStatic.py
Author: Florian Dheer
Version: 1.0.0
Description: Upload Staatic exports to FTP via WinSCP, sync DokuWiki, and create dated archives
"""

import os
import _thread
import re
import sys
import json
import shutil
from backup_manager import snapshot_tree
import threading
import subprocess
import tempfile
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from shared_scrollbar_style import CleanScrolledText
from shared_window_icon import apply_category_icon
from pathlib import Path
from typing import Dict, Optional, List, Tuple
from urllib.parse import quote

# Setup logging using shared utility
import shared_job
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_json_store import locked, read_json, write_json
import shared_secrets as secrets
from shared_secrets import SecretField
from shared_wordpress import is_wordpress_folder
from rack_settings import get_rack_settings, join_native_path
from shared_appdata import get_appdata_path
from shared_color_button import make_button
import shared_notes
import website_family
from website_family import STALE_TOLERANCE_SECONDS, newest_export_file, newest_source_change

# Get logger reference (configured in main())
logger = get_logger("web_publish_static")


# ====================================
# CONFIGURATION
# ====================================

# What Publish keeps of each site's upload. Only note_upload() changes these: whoever saves the rest of the settings may have
# read them before another site was published.
UPLOAD_KEYS = ("published_at", "published_content", "upload_cut_off")


class WebPublishConfig:
    """Configuration manager for static site publishing."""

    def __init__(self):
        app_data = get_appdata_path()
        app_data.mkdir(parents=True, exist_ok=True)
        self.config_file = app_data / "web_publish_config.json"
        self.config = self._load_config()

    def _default_config(self) -> Dict:
        return {
            "sites": self._discover_sites(),
            "winscp_path": "",
            "backup_max_per_project": 5
        }

    @staticmethod
    def _detect_laragon_www() -> str:
        """Return Laragon www path if it exists."""
        try:
            from PipelineScript_Web_DevBackup import DevBackupConfig
            return DevBackupConfig().get_www_path()
        except Exception:
            # Fallback to default
            www = r"C:\laragon\www"
            return www if os.path.isdir(www) else ""

    def _discover_sites(self) -> Dict:
        """Scan Web folder for site directories (work at root, personal under _Personal/)."""
        work = get_rack_settings().get_work_drive()
        web_root = join_native_path(work, "Web")
        sites = {}

        if not os.path.isdir(web_root):
            logger.warning(f"Web directory not found: {web_root}")
            return sites

        laragon_www = self._detect_laragon_www()

        # Work sites at Web/ root, personal sites under Web/_Personal/
        scan_targets = [(web_root, False), (os.path.join(web_root, "_Personal"), True)]

        for parent_dir, is_personal in scan_targets:
            if not os.path.isdir(parent_dir):
                continue
            for entry in sorted(os.listdir(parent_dir)):
                site_path = os.path.join(parent_dir, entry)
                if not os.path.isdir(site_path) or entry.startswith("_"):
                    continue
                if entry in sites:
                    continue

                # Find the publish folder (case-insensitive)
                publish_dir = ""
                for name in os.listdir(site_path):
                    if name.lower() == "03_publish":
                        publish_dir = os.path.join(site_path, name)
                        break

                # A site must have a publish folder to be publishable
                if not publish_dir:
                    continue

                # Determine export_dir: look for a subfolder inside publish dir
                export_dir = publish_dir
                subdirs = [d for d in os.listdir(publish_dir)
                           if os.path.isdir(os.path.join(publish_dir, d))]
                if len(subdirs) == 1:
                    export_dir = os.path.join(publish_dir, subdirs[0])

                # Detect dev folder (e.g. VitePress source in 02_Development)
                dev_dir = ""
                for name in os.listdir(site_path):
                    if name.lower() == "02_development":
                        candidate = os.path.join(site_path, name)
                        if os.path.isdir(candidate):
                            dev_dir = candidate
                        break

                # Detect wiki support (brainii folder inside 02_Development)
                has_wiki = False
                wiki_local_dir = ""
                wiki_remote_path = ""
                if dev_dir:
                    brainii_candidate = os.path.join(dev_dir, "brainii")
                    if os.path.isdir(brainii_candidate):
                        has_wiki = True
                        wiki_local_dir = brainii_candidate
                        wiki_remote_path = "/brainii"

                # Detect WordPress via shared helper (Laragon www/<entry>).
                is_wordpress = bool(laragon_www) and is_wordpress_folder(
                    os.path.join(laragon_www, entry)
                )

                sites[entry] = {
                    "label": entry,
                    "is_personal": is_personal,
                    "export_dir": export_dir,
                    "dev_dir": dev_dir,
                    "is_wordpress": is_wordpress,
                    "has_wiki": has_wiki,
                    "wiki_local_dir": wiki_local_dir,
                    "wiki_remote_path": wiki_remote_path,
                    "ftp": {
                        # FTP over TLS: plain "ftp" sends the password unencrypted
                        "protocol": "ftpes",
                        "host": "",
                        "port": 21,
                        "username": "",
                        "password": "",
                        "remote_path": "/"
                    }
                }

        return sites

    def _load_config(self) -> Dict:
        default = self._default_config()
        if self.config_file.exists():
            try:
                loaded = read_json(self.config_file)
                self._merge(default, loaded)
                # Repair drive-relative paths saved by older versions ("I:Web\..." -> "I:\Web\...")
                for site in default.get("sites", {}).values():
                    for key in ("export_dir", "dev_dir", "wiki_local_dir"):
                        val = site.get(key, "")
                        if len(val) > 2 and val[1] == ":" and val[2] not in "\\/":
                            site[key] = val[:2] + "\\" + val[2:]
                # Remove sites that no longer exist on disk
                discovered = self._discover_sites()
                default["sites"] = {
                    k: v for k, v in default["sites"].items()
                    if k in discovered
                }
                # FTP passwords come from the credential store; one still in
                # the file (from before) moves there and leaves the file.
                if secrets.fill(default, self._secret_fields(default)):
                    self._save(default)
                return default
            except Exception as e:
                logger.error(f"Error loading config: {e}")
                secrets.fill(default, self._secret_fields(default))
                return default
        else:
            secrets.fill(default, self._secret_fields(default))
            self._save(default)
            return default

    @staticmethod
    def _secret_fields(config: Dict) -> List[SecretField]:
        """Each site's FTP password, kept in the credential store."""
        return [SecretField(("sites", key, "ftp", "password"), f"publish_static/{key}/ftp_password")
                for key in config.get("sites", {})]

    def _merge(self, default: Dict, loaded: Dict):
        for key, value in loaded.items():
            if key in default and isinstance(value, dict) and isinstance(default[key], dict):
                self._merge(default[key], value)
            else:
                default[key] = value

    def _save(self, config: Optional[Dict] = None) -> bool:
        """True when it is written."""
        if config is None:
            config = self.config
        try:
            clean = secrets.strip(config, self._secret_fields(config))
            with locked(self.config_file):
                clean["sites"] = {**self._not_here(clean.get("sites", {})), **self._with_uploads(clean.get("sites", {}))}
                write_json(self.config_file, clean, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            logger.error(f"Failed to save config: {e}")
            return False

    def _not_here(self, sites: Dict) -> Dict:
        """The saved sites whose folder isn't found now. The drive may be off: their login stays in the file."""
        if not self.config_file.exists():
            return {}
        saved = read_json(self.config_file).get("sites") or {}
        return {key: site for key, site in saved.items() if key not in sites}

    def _with_uploads(self, sites: Dict) -> Dict:
        """These sites with what the file says now about their uploads."""
        saved = (read_json(self.config_file).get("sites") or {}) if self.config_file.exists() else {}
        return {key: {**{k: v for k, v in site.items() if k not in UPLOAD_KEYS},
                      **{k: v for k, v in (saved.get(key) or {}).items() if k in UPLOAD_KEYS}} if key in saved else site
                for key, site in sites.items()}

    def save(self) -> bool:
        return self._save()

    def note_upload(self, site_key: str, **facts) -> bool:
        """Keep these UPLOAD_KEYS of one site (None: remove), and leave the rest of the file as it is now. True when written."""
        def note(site):
            site.update(facts)
            for key in [k for k in facts if facts[k] is None]:
                del site[key]

        note(self.get_site_config(site_key))
        try:
            with locked(self.config_file):
                saved = read_json(self.config_file)
                note(saved.setdefault("sites", {}).setdefault(site_key, {}))
                write_json(self.config_file, saved, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            logger.error(f"Could not keep that {site_key} was uploaded: {e}")
            return False

    def get_site_config(self, site_key: str) -> Dict:
        return self.config.get("sites", {}).get(site_key, {})

    def get_site_keys(self) -> List[str]:
        return list(self.config.get("sites", {}).keys())

    def get_winscp_path(self) -> str:
        return self.config.get("winscp_path", "")

    def set_winscp_path(self, path: str):
        self.config["winscp_path"] = path
        self._save()

    def get_site_backup_dir(self, site_key: str) -> str:
        from PipelineScript_Web_DevBackup import DevBackupConfig
        return DevBackupConfig().get_site_backup_dir(
            site_key, personal=self.get_site_config(site_key).get("is_personal"))

    def get_max_backups(self) -> int:
        return self.config.get("backup_max_per_project", 5)

    def set_max_backups(self, value: int):
        self.config["backup_max_per_project"] = value
        self._save()

    def get_last_selected_site(self) -> str:
        return self.config.get("last_selected_site", "")

    def set_last_selected_site(self, site_key: str):
        self.config["last_selected_site"] = site_key
        self._save()


# ====================================
# BUILD FRESHNESS (VitePress sites)
# ====================================

BUILD_SCRIPT = "docs:build"


def find_build_dir(site_cfg: Dict) -> Optional[str]:
    """Return the dev folder if the site is built with `npm run docs:build`
    (VitePress), else None. WordPress/Staatic sites are exported from inside
    WordPress and can't be rebuilt from here."""
    if site_cfg.get("is_wordpress", False):
        return None
    dev_dir = site_cfg.get("dev_dir", "")
    pkg = os.path.join(dev_dir, "package.json") if dev_dir else ""
    if not pkg or not os.path.isfile(pkg):
        return None
    try:
        with open(pkg, "r", encoding="utf-8") as f:
            scripts = json.load(f).get("scripts") or {}
    except Exception as e:
        logger.warning(f"Could not parse {pkg}: {e}")
        return None
    return dev_dir if BUILD_SCRIPT in scripts else None


def check_export_freshness(dev_dir: str, export_dir: str) -> Tuple[bool, str]:
    """Return (is_stale, reason). Stale means the source was edited after the
    last build finished writing the export (or there is no export at all)."""
    if not os.path.isfile(os.path.join(export_dir, "index.html")):
        return True, "there is no complete export yet"
    built = newest_export_file(export_dir)
    changed, changed_path = newest_source_change(dev_dir, exclude_dir=export_dir)
    if changed > built + STALE_TOLERANCE_SECONDS:
        rel = os.path.relpath(changed_path, dev_dir)
        mins = (changed - built) / 60
        when = f"{mins:.0f} min" if mins >= 1 else f"{changed - built:.0f} s"
        return True, f"{rel} was edited {when} after the last build"
    return False, "export is newer than every source file"


def npm_build_command() -> List[str]:
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    return [npm, "run", BUILD_SCRIPT]


# ====================================
# WINSCP MANAGER
# ====================================

# Upload protocols, as WinSCP session URL schemes: FTP over TLS, SFTP, and
# plain FTP, which sends the password (and the files) unencrypted.
PROTOCOLS = ("ftpes", "sftp", "ftp")
SCRIPT_PREFIX = "fastrack_winscp_"


def protocol_warning(protocol: str) -> str:
    """What to tell the user about a protocol; "" when it is encrypted."""
    if protocol == "ftp":
        return ("Plain FTP sends the password unencrypted. Choose ftpes (FTP over TLS) "
                "if the host supports it.")
    return ""


def _end_tree(process):
    """End it with what it started: npm and WinSCP work in a process below their own."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        process.terminate()


class WinSCPManager:
    """Manages WinSCP binary detection and script execution."""

    COMMON_PATHS = [
        r"C:\Program Files (x86)\WinSCP\winscp.com",
        r"C:\Program Files\WinSCP\winscp.com",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "WinSCP", "winscp.com"),
    ]

    def __init__(self, config: WebPublishConfig):
        self.config = config
        self.process = None         # the one that is running

    def find_winscp(self) -> Optional[str]:
        """Find winscp.com binary. Returns path or None."""
        # Check configured path first
        configured = self.config.get_winscp_path()
        if configured and os.path.isfile(configured):
            return configured

        # Check common install locations
        for path in self.COMMON_PATHS:
            if os.path.isfile(path):
                self.config.set_winscp_path(path)
                return path

        # Check PATH
        for dir_path in os.environ.get("PATH", "").split(os.pathsep):
            candidate = os.path.join(dir_path, "winscp.com")
            if os.path.isfile(candidate):
                self.config.set_winscp_path(candidate)
                return candidate

        return None

    def _build_open_command(self, ftp_cfg: Dict) -> str:
        """Build the WinSCP open command string with URL-encoded password."""
        protocol = ftp_cfg.get("protocol", "ftp")
        host = ftp_cfg["host"]
        port = ftp_cfg.get("port", 21)
        user = ftp_cfg["username"]
        password = quote(ftp_cfg["password"], safe="")
        url = f"{protocol}://{user}:{password}@{host}:{port}"
        return f'open "{url}" -passive=on -timeout=60'

    def build_upload_script(self, ftp_cfg: Dict, local_dir: str, remote_path: str,
                            exclude_wiki: bool = False, by_size_too: bool = False, keep=()) -> str:
        """Build WinSCP script for uploading (synchronize remote -delete).

        Uses synchronize with -delete to make the remote match the local,
        ensuring a completely fresh upload. Wiki folder is excluded when needed.
        by_size_too: after an upload that was cut off. The half file it left on
        the server is newer than the local one, so by time alone it would stay.
        keep: folders online that belong to other sites (website_family.folders_to_keep). Without them -delete removes those sites.
        """
        lines = [
            "option batch abort",
            "option confirm off",
            "option reconnecttime 15",
            self._build_open_command(ftp_cfg),
        ]
        # synchronize remote -delete makes the remote match the local,
        # removing any extra files on the server for a fresh upload
        masks = (["brainii/"] if exclude_wiki else []) + website_family.keep_masks(keep, local_dir, remote_path)
        if shared_notes.has_project_note(local_dir):        # the site is the project folder itself: your notes aren't for online
            masks.append(shared_notes.PROJECT_NOTES_STEM + "*.txt")
        excludes = f' -filemask="|{";".join(masks)}"' if masks else ""
        if by_size_too:
            lines.append(f'synchronize remote -delete -criteria=size "{local_dir}" "{remote_path}"{excludes}')
        lines.append(f'synchronize remote -delete "{local_dir}" "{remote_path}"{excludes}')
        lines.append("exit")
        return "\n".join(lines)

    def build_wiki_download_script(self, ftp_cfg: Dict, remote_wiki_path: str,
                                   local_wiki_dir: str) -> str:
        """Build WinSCP script for downloading wiki (synchronize local).

        Excludes bulky DokuWiki directories (attic, cache, tmp, locks, index)
        that aren't needed for a local backup.
        """
        exclude = '|*/attic/;*/cache/;*/tmp/;*/locks/;*/index/'
        lines = [
            "option batch abort",
            "option confirm off",
            "option reconnecttime 15",
            self._build_open_command(ftp_cfg),
            f'synchronize local -delete -filemask="{exclude}" "{local_wiki_dir}" "{remote_wiki_path}"',
            "exit",
        ]
        return "\n".join(lines)

    def execute_script(self, winscp_path: str, script_content: str,
                       on_output=None) -> int:
        """Execute a WinSCP script. Returns exit code."""
        # The script has the password in it. It goes when WinSCP is done; one
        # is only left when this program was ended meanwhile: remove it now.
        for left in Path(tempfile.gettempdir()).glob(f"{SCRIPT_PREFIX}*.txt"):
            try:
                if time.time() - left.stat().st_mtime > 3600:
                    left.unlink()
            except OSError:
                pass
        script_file = tempfile.NamedTemporaryFile(
            mode='w', prefix=SCRIPT_PREFIX, suffix='.txt', delete=False, encoding='utf-8'
        )
        try:
            script_file.write(script_content)
            script_file.close()

            cmd = [winscp_path, "/ini=nul", f"/script={script_file.name}"]
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",       # what WinSCP writes when it isn't a console
                errors="replace",
                bufsize=1
            )
            self.process = process

            for line in iter(process.stdout.readline, ''):
                if on_output:
                    on_output(line.rstrip('\n'))

            return process.wait()
        finally:
            self.process = None
            try:
                os.unlink(script_file.name)
            except OSError:
                pass


# ====================================
# PUBLISH WORKFLOW
# ====================================

def website_projects() -> Tuple[List[Dict], Dict[str, str]]:
    """Every website project, also an archived one: it can still be online. And their live addresses, by id."""
    from invoice_manager.order_project_linker import get_website_url
    from shared_project_db import ProjectDatabase
    projects = [p for p in ProjectDatabase().get_all_projects(status="all") if website_family.is_website(p)]
    return projects, {p["id"]: get_website_url(p) for p in projects}


class PublishWorkflow:
    """Orchestrates the publish pipeline in a background thread."""

    def __init__(self, config: WebPublishConfig, winscp_mgr: WinSCPManager,
                 site_key: str, root: tk.Tk, callbacks: Dict):
        self.config = config
        self.winscp_mgr = winscp_mgr
        self.site_key = site_key
        self.root = root
        self.site_cfg = config.get_site_config(site_key)
        self.has_wiki = self.site_cfg.get("has_wiki", False)
        self.has_dev = bool(self.site_cfg.get("dev_dir", "")
                           and os.path.isdir(self.site_cfg.get("dev_dir", "")))
        self.is_wordpress = self.site_cfg.get("is_wordpress", False)
        self.build_dir = find_build_dir(self.site_cfg)

        # Callbacks: on_step_start(idx, name), on_step_done(idx, success),
        #            on_output(msg), on_complete(success, msg),
        #            ask_rebuild(reason) -> "build" | "skip" | "cancel"
        #            (ask_rebuild runs on the Tk thread)
        self.cb = callbacks

        self._cancel = threading.Event()
        self._build = None          # npm, while it builds
        self.keep = []              # folders online that belong to other sites (_validate)

    @staticmethod
    def steps_for(site_cfg: Dict) -> List[str]:
        has_dev = bool(site_cfg.get("dev_dir", "")
                       and os.path.isdir(site_cfg.get("dev_dir", "")))
        steps = ["Check build is up to date"] if find_build_dir(site_cfg) else []
        if site_cfg.get("has_wiki", False):
            steps += [
                "Validate",
                "FTP Upload (excl. wiki)",
                "Sync wiki to local",
                "Publish Backup",
            ]
        else:
            steps += [
                "Validate",
                "FTP Upload",
                "Publish Backup",
            ]
        if has_dev:
            is_wp = site_cfg.get("is_wordpress", False)
            steps.append("Dev Backup (WP + DB)" if is_wp else "Dev Backup")
        return steps

    def get_steps(self) -> List[str]:
        return self.steps_for(self.site_cfg)

    def cancel(self):
        """Stop. An upload or build that is running ends now."""
        self._cancel.set()
        for process in (self.winscp_mgr.process, self._build):
            if process is not None and process.poll() is None:
                _end_tree(process)

    def _cancelled(self) -> bool:
        return self._cancel.is_set()

    def _output(self, msg: str):
        self.root.after(0, lambda: self.cb["on_output"](msg))

    def _step_start(self, idx: int, name: str):
        self.root.after(0, lambda: self.cb["on_step_start"](idx, name))

    def _step_done(self, idx: int, success: bool):
        self.root.after(0, lambda: self.cb["on_step_done"](idx, success))

    def _complete(self, success: bool, msg: str):
        self.root.after(0, lambda: self.cb["on_complete"](success, msg))

    def run(self):
        """Main workflow entry point. Call from a thread."""
        try:
            if self.has_wiki:
                self._run_with_wiki()
            else:
                self._run_without_wiki()
        except Exception as e:
            logger.exception("Publish workflow failed")
            self._complete(False, f"Error: {e}")

    def _run_build_check(self, steps: List[str]) -> Optional[int]:
        """Run the optional build-freshness step. Returns the index of the
        next step, or None if the publish should stop."""
        if not self.build_dir:
            return 0
        self._step_start(0, steps[0])
        ok = self._ensure_fresh_build()
        self._step_done(0, ok)
        if not ok or self._cancelled():
            return None
        return 1

    def _run_without_wiki(self):
        steps = self.get_steps()
        step = self._run_build_check(steps)
        if step is None:
            return

        # Validate
        self._step_start(step, steps[step])
        ok = self._validate()
        self._step_done(step, ok)
        if not ok or self._cancelled():
            return
        step += 1

        # Step 1: FTP Upload
        self._step_start(step, steps[step])
        ok = self._ftp_upload(exclude_wiki=False)
        self._step_done(step, ok)
        if not ok or self._cancelled():
            return
        step += 1

        # Step 2: Archive
        self._step_start(step, steps[step])
        ok = self._archive()
        self._step_done(step, ok)
        if not ok:
            return
        step += 1

        # Step 3 (optional): Dev Backup
        if self.has_dev:
            self._step_start(step, steps[step])
            ok = self._archive_dev()
            self._step_done(step, ok)
            if not ok:
                return

        self._complete(True, "Publish completed successfully!")

    def _run_with_wiki(self):
        steps = self.get_steps()
        step = self._run_build_check(steps)
        if step is None:
            return

        # Validate
        self._step_start(step, steps[step])
        ok = self._validate()
        self._step_done(step, ok)
        if not ok or self._cancelled():
            return
        step += 1

        # Step 1: FTP Upload (excl. wiki)
        self._step_start(step, steps[step])
        ok = self._ftp_upload(exclude_wiki=True)
        self._step_done(step, ok)
        if not ok or self._cancelled():
            return
        step += 1

        # Step 2: Download wiki from server to 02_Development/brainii
        self._step_start(step, steps[step])
        ok = self._download_wiki()
        self._step_done(step, ok)
        if self._cancelled():
            return
        step += 1

        # Step 3: Archive
        self._step_start(step, steps[step])
        ok = self._archive()
        self._step_done(step, ok)
        if not ok:
            return
        step += 1

        # Step 4 (optional): Dev Backup
        if self.has_dev:
            self._step_start(step, steps[step])
            ok = self._archive_dev()
            self._step_done(step, ok)
            if not ok:
                return

        self._complete(True, "Publish completed successfully!")

    # ---- Individual Steps ----

    def _ask_rebuild(self, reason: str) -> str:
        """Ask the user (on the Tk thread) whether to build first."""
        ask = self.cb.get("ask_rebuild")
        if not ask:
            return "build"
        result = {}
        done = threading.Event()

        def _show():
            try:
                result["choice"] = ask(reason)
            finally:
                done.set()

        self.root.after(0, _show)
        done.wait()
        return result.get("choice", "cancel")

    def _ensure_fresh_build(self) -> bool:
        export_dir = self.site_cfg.get("export_dir", "")
        stale, reason = check_export_freshness(self.build_dir, export_dir)
        if not stale:
            self._output(f"Build is up to date ({reason})")
            return True

        self._output(f"Build looks outdated: {reason}")
        choice = self._ask_rebuild(reason)
        if choice == "skip":
            self._output("Publishing the existing export without rebuilding")
            return True
        if choice != "build":
            self._output("Publish cancelled")
            self._complete(False, "Publish cancelled")
            return False
        return self._run_build()

    def _run_build(self) -> bool:
        # npm misbehaves on the subst work drive (symlinks in node_modules),
        # so build from the underlying real path like the Build button does.
        try:
            cwd = get_rack_settings().to_active_base_path(self.build_dir)
        except Exception:
            cwd = self.build_dir
        cmd = npm_build_command()
        self._output(f"Running: npm run {BUILD_SCRIPT}  (in {cwd})")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            process = subprocess.Popen(
                cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=flags,
            )
        except OSError as e:
            self._output(f"Could not start npm: {e}")
            self._complete(False, "Build failed: npm not found")
            return False

        self._build = process
        for line in iter(process.stdout.readline, ""):
            line = shared_job.plain(line).rstrip()
            if line:
                self._output(f"  {line}")
        code = process.wait()
        self._build = None
        if self._cancelled():
            return False
        if code != 0:
            self._output(f"Build failed (exit code {code}) - nothing was uploaded")
            self._complete(False, f"Build failed (exit code {code})")
            return False
        self._output("Build finished")
        return True

    def _validate(self) -> bool:
        export_dir = self.site_cfg.get("export_dir", "")
        ftp_cfg = self.site_cfg.get("ftp", {})

        if not os.path.isdir(export_dir):
            self._output(f"Export directory not found: {export_dir}")
            self._complete(False, "Validation failed: export directory missing")
            return False

        try:
            self.config.get_site_backup_dir(self.site_key)
        except Exception as exc:
            self._complete(False, f"Check backup location before publishing: {exc}")
            return False

        if not ftp_cfg.get("host") or not ftp_cfg.get("username"):
            self._output("FTP credentials not configured. Open Settings to configure.")
            self._complete(False, "Validation failed: FTP not configured")
            return False
        try:
            self.keep = website_family.folders_to_keep(
                self.site_key, self.config.config["sites"], *website_projects())
        except website_family.SamePlace as other:
            self._output(f"{self.site_key} and {other} have the same server, login and remote path in Settings. Publishing one "
                         "would remove the other: give each its own remote path.")
            self._complete(False, f"Nothing was uploaded: {other} is uploaded to the same folder. Change the remote path of one")
            return False
        except Exception as exc:
            logger.exception("Could not read which sites are in this one's folder")
            self._complete(False, f"Nothing was uploaded: couldn't check which other sites are in the same place ({exc})")
            return False
        warning = protocol_warning(ftp_cfg.get("protocol", "ftp"))
        if warning:
            self._output(f"Note: {warning}")

        winscp = self.winscp_mgr.find_winscp()
        if not winscp:
            self._output("WinSCP not found. Install WinSCP or set the path in Settings.")
            self._complete(False, "Validation failed: WinSCP not found")
            return False

        # The upload uses `synchronize -delete`, so a half-written export would
        # wipe the real site on the server. VitePress empties its outDir at the
        # start of a build, so wait for any running build to settle first.
        if not self._wait_for_stable_export(export_dir):
            return False

        self._output(f"Export dir: {export_dir}")
        self._output(f"WinSCP: {winscp}")
        self._output(f"FTP host: {ftp_cfg['host']}")
        self._output("Validation passed")
        return True

    @staticmethod
    def _export_snapshot(export_dir: str):
        """Return (file_count, newest_mtime) for everything under export_dir."""
        count, newest = 0, 0.0
        for dirpath, _dirs, files in os.walk(export_dir):
            for name in files:
                count += 1
                try:
                    newest = max(newest, os.path.getmtime(os.path.join(dirpath, name)))
                except OSError:
                    pass
        return count, newest

    def _wait_for_stable_export(self, export_dir: str, quiet_seconds: float = 10.0,
                                timeout: float = 180.0) -> bool:
        """Block until export_dir has an index.html and has stopped changing."""
        deadline = time.time() + timeout
        announced = False
        while True:
            count, newest = self._export_snapshot(export_dir)
            has_index = os.path.isfile(os.path.join(export_dir, "index.html"))
            settled = has_index and (time.time() - newest) >= quiet_seconds
            if settled:
                self._output(f"Export looks complete ({count} files)")
                return True
            if self._cancelled() or time.time() > deadline:
                reason = ("index.html is missing" if not has_index
                          else "files were still being written")
                self._output(f"Export dir is not ready: {reason}. "
                             "Run the Build first and wait for it to finish, then publish again.")
                self._complete(False, "Validation failed: export is incomplete (build running?)")
                return False
            if not announced:
                self._output("Export dir changed moments ago (build still running?) - waiting ...")
                announced = True
            time.sleep(2)

    def _ftp_upload(self, exclude_wiki: bool) -> bool:
        export_dir = self.site_cfg["export_dir"]
        ftp_cfg = self.site_cfg["ftp"]
        remote_path = ftp_cfg.get("remote_path", "/")
        winscp_path = self.winscp_mgr.find_winscp()

        cut_off = self.site_cfg.get("upload_cut_off", False)
        self.config.note_upload(self.site_key, upload_cut_off=True)     # until it's complete, also when FastRack or the computer stops
        self._output(f"Uploading to {ftp_cfg['host']}:{remote_path} ...")
        if cut_off:
            self._output("(the last upload was cut off: comparing every file's size too)")
        if exclude_wiki:
            self._output("(excluding /brainii/ directory)")
        if self.keep:
            self._output("(leaving the other sites in there alone: " + ", ".join(f"/{name}/" for name in self.keep) + ")")
        content = newest_export_file(export_dir)

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            if attempt > 1:
                self._output(f"Retry attempt {attempt}/{max_attempts} ...")
            script = self.winscp_mgr.build_upload_script(ftp_cfg, export_dir, remote_path, exclude_wiki,
                                                         by_size_too=cut_off or attempt > 1, keep=self.keep)
            exit_code = self.winscp_mgr.execute_script(
                winscp_path, script, on_output=self._output
            )
            if exit_code == 0:
                self._output("FTP upload completed")
                if not self.config.note_upload(self.site_key, published_at=time.time(), published_content=content,
                                               upload_cut_off=None):       # for the Overview
                    self._output("It is online, but FastRack couldn't save that: the Overview will say it isn't yet")
                return True
            if self._cancelled():
                return False
            if attempt < max_attempts:
                wait_sec = attempt * 10
                self._output(f"FTP upload failed (exit code {exit_code}), retrying in {wait_sec}s ...")
                if self._cancel.wait(wait_sec):
                    return False

        self._output(f"FTP upload failed after {max_attempts} attempts (exit code {exit_code})")
        self._complete(False, f"FTP upload failed (exit code {exit_code})")
        return False

    def _download_wiki(self) -> bool:
        """Download wiki from server into 02_Development/brainii.

        Retries on transient failures. Non-fatal: warns and continues
        if the download cannot be completed so the publish is not blocked.
        """
        wiki_local = self.site_cfg.get("wiki_local_dir", "")
        if not wiki_local:
            self._output("No wiki local path configured, skipping")
            return True

        ftp_cfg = self.site_cfg["ftp"]
        wiki_remote = self.site_cfg.get("wiki_remote_path", "/brainii")
        winscp_path = self.winscp_mgr.find_winscp()

        os.makedirs(wiki_local, exist_ok=True)

        script = self.winscp_mgr.build_wiki_download_script(
            ftp_cfg, wiki_remote, wiki_local
        )

        max_attempts = 3
        exit_code = None
        for attempt in range(1, max_attempts + 1):
            if self._cancelled():
                return False
            if attempt > 1:
                wait_sec = attempt * 10
                self._output(f"Wiki download failed (exit code {exit_code}), "
                             f"retrying in {wait_sec}s ... ({attempt}/{max_attempts})")
                if self._cancel.wait(wait_sec):
                    return False

            self._output(f"Syncing wiki from {wiki_remote} to {os.path.basename(wiki_local)}/ ...")
            exit_code = self.winscp_mgr.execute_script(
                winscp_path, script, on_output=self._output
            )
            if exit_code == 0:
                self._output("Wiki synced to 02_Development/brainii")
                return True

        self._output(f"Wiki download failed after {max_attempts} attempts "
                     f"(exit code {exit_code}) — continuing without wiki sync")
        return True  # Non-fatal: don't block the publish

    def _archive(self) -> bool:
        try:
            path = snapshot_tree(self.site_cfg["export_dir"],
                                 self.config.get_site_backup_dir(self.site_key),
                                 "pub", self.config.get_max_backups(), log=self._output)
            self._output(f"Verified published backup: {path}")
            return True
        except Exception as exc:
            self._complete(False, f"Published backup failed: {exc}")
            return False

    def _archive_dev(self) -> bool:
        return self._backup_development(self.site_cfg.get("is_wordpress", False))

    def _archive_dev_static(self) -> bool:
        return self._backup_development(False)

    def _backup_development(self, wordpress):
        from web_backups import create_development
        try:
            result = create_development(self.site_key, self.site_cfg.get("dev_dir"),
                                        self.config.get_site_backup_dir(self.site_key),
                                        wordpress, self.config.get_max_backups(), self._output)
            self._output(f"Verified development backup: {result}")
            return True
        except Exception as exc:
            self._complete(False, f"Development backup failed: {exc}")
            return False


# ====================================
# FTP SETTINGS DIALOG
# ====================================

class FTPSettingsDialog:
    """Modal dialog for configuring FTP settings."""

    def __init__(self, parent: tk.Tk, config: WebPublishConfig, winscp_mgr: WinSCPManager,
                 initial_site_key: str = ""):
        self.config = config
        self.winscp_mgr = winscp_mgr
        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Publish Settings")
        self.dialog.transient(parent)
        self.dialog.grab_set()
        self.dialog.resizable(False, False)
        self.dialog.geometry("550x590")

        self._build_ui()
        site_keys = self.config.get_site_keys()
        start_key = initial_site_key if initial_site_key in site_keys else site_keys[0]
        self._load_site(start_key)

        # Center on parent
        self.dialog.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - self.dialog.winfo_width()) // 2
        y = parent.winfo_y() + (parent.winfo_height() - self.dialog.winfo_height()) // 2
        self.dialog.geometry(f"+{x}+{y}")

    def _build_ui(self):
        pad = {"padx": 10, "pady": 4}

        # Site selector
        top = tk.Frame(self.dialog)
        top.pack(fill=tk.X, **pad)
        tk.Label(top, text="Site:").pack(side=tk.LEFT)
        self.site_var = tk.StringVar()
        site_keys = self.config.get_site_keys()
        labels = {k: self.config.get_site_config(k).get("label", k) for k in site_keys}
        self.site_combo = ttk.Combobox(
            top, textvariable=self.site_var,
            values=[labels[k] for k in site_keys],
            state="readonly", width=30
        )
        self.site_combo.pack(side=tk.LEFT, padx=5)
        self.site_combo.bind("<<ComboboxSelected>>", self._on_site_changed)
        self._site_labels = labels
        self._site_keys = site_keys

        self._clipboard = None
        tk.Button(top, text="Copy Settings", command=self._copy_settings,
                  width=12).pack(side=tk.LEFT, padx=(10, 2))
        self.paste_btn = tk.Button(top, text="Paste Settings", command=self._paste_settings,
                                   width=12, state=tk.DISABLED)
        self.paste_btn.pack(side=tk.LEFT, padx=2)

        # Site label + wiki toggle
        site_opts = tk.Frame(self.dialog)
        site_opts.pack(fill=tk.X, **pad)
        tk.Label(site_opts, text="Display Label:").pack(side=tk.LEFT)
        self.label_var = tk.StringVar()
        tk.Entry(site_opts, textvariable=self.label_var, width=25).pack(side=tk.LEFT, padx=5)
        self.wiki_check_var = tk.BooleanVar()
        tk.Checkbutton(site_opts, text="Has Wiki", variable=self.wiki_check_var,
                       command=self._toggle_wiki_fields).pack(side=tk.RIGHT)

        # FTP frame
        ftp_frame = ttk.LabelFrame(self.dialog, text="FTP Connection")
        ftp_frame.pack(fill=tk.X, **pad)
        ftp_frame.columnconfigure(1, weight=1)

        row = 0
        tk.Label(ftp_frame, text="Protocol:").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.protocol_var = tk.StringVar(value="ftpes")
        ttk.Combobox(ftp_frame, textvariable=self.protocol_var,
                      values=list(PROTOCOLS), state="readonly", width=10
                      ).grid(row=row, column=1, sticky="w", padx=5, pady=4)
        protocol_note = tk.Label(ftp_frame, fg="#b45309", anchor="w", justify="left",
                                 wraplength=330)
        protocol_note.grid(row=row, column=1, sticky="w", padx=(110, 5))
        self.protocol_var.trace_add(
            "write", lambda *_: protocol_note.config(text=protocol_warning(self.protocol_var.get())))

        row += 1
        tk.Label(ftp_frame, text="Host:").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.host_var = tk.StringVar()
        tk.Entry(ftp_frame, textvariable=self.host_var, width=35).grid(
            row=row, column=1, sticky="ew", padx=5, pady=4)

        row += 1
        tk.Label(ftp_frame, text="Port:").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.port_var = tk.StringVar(value="21")
        tk.Entry(ftp_frame, textvariable=self.port_var, width=8).grid(
            row=row, column=1, sticky="w", padx=5, pady=4)

        row += 1
        tk.Label(ftp_frame, text="Username:").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.user_var = tk.StringVar()
        tk.Entry(ftp_frame, textvariable=self.user_var, width=35).grid(
            row=row, column=1, sticky="ew", padx=5, pady=4)

        row += 1
        tk.Label(ftp_frame, text="Password:").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.pass_var = tk.StringVar()
        tk.Entry(ftp_frame, textvariable=self.pass_var, show="*", width=35).grid(
            row=row, column=1, sticky="ew", padx=5, pady=4)

        row += 1
        tk.Label(ftp_frame, text="Remote Path:").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.remote_var = tk.StringVar(value="/")
        tk.Entry(ftp_frame, textvariable=self.remote_var, width=35).grid(
            row=row, column=1, sticky="ew", padx=5, pady=4)

        # Paths frame
        paths_frame = ttk.LabelFrame(self.dialog, text="Paths")
        paths_frame.pack(fill=tk.X, **pad)
        paths_frame.columnconfigure(1, weight=1)

        tk.Label(paths_frame, text="Export Dir:").grid(row=0, column=0, sticky="w", padx=10, pady=4)
        self.export_var = tk.StringVar()
        tk.Entry(paths_frame, textvariable=self.export_var, width=45).grid(
            row=0, column=1, sticky="ew", padx=5, pady=4)
        tk.Button(paths_frame, text="...", width=3,
                  command=self._browse_export).grid(row=0, column=2, padx=5, pady=4)

        tk.Label(paths_frame, text="Wiki Local:").grid(row=1, column=0, sticky="w", padx=10, pady=4)
        self.wiki_var = tk.StringVar()
        self.wiki_entry = tk.Entry(paths_frame, textvariable=self.wiki_var, width=45)
        self.wiki_entry.grid(row=1, column=1, sticky="ew", padx=5, pady=4)
        self.wiki_browse_btn = tk.Button(paths_frame, text="...", width=3,
                                         command=self._browse_wiki)
        self.wiki_browse_btn.grid(row=1, column=2, padx=5, pady=4)

        tk.Label(paths_frame, text="Wiki Remote:").grid(row=2, column=0, sticky="w", padx=10, pady=4)
        self.wiki_remote_var = tk.StringVar()
        self.wiki_remote_entry = tk.Entry(paths_frame, textvariable=self.wiki_remote_var, width=45)
        self.wiki_remote_entry.grid(row=2, column=1, sticky="ew", padx=5, pady=4)

        # WinSCP frame
        winscp_frame = ttk.LabelFrame(self.dialog, text="WinSCP")
        winscp_frame.pack(fill=tk.X, **pad)
        winscp_frame.columnconfigure(1, weight=1)

        tk.Label(winscp_frame, text="winscp.com:").grid(row=0, column=0, sticky="w", padx=10, pady=4)
        self.winscp_var = tk.StringVar(value=self.config.get_winscp_path())
        tk.Entry(winscp_frame, textvariable=self.winscp_var, width=45).grid(
            row=0, column=1, sticky="ew", padx=5, pady=4)
        tk.Button(winscp_frame, text="...", width=3,
                  command=self._browse_winscp).grid(row=0, column=2, padx=5, pady=4)

        # Backup frame
        backup_frame = ttk.LabelFrame(self.dialog, text="Backup")
        backup_frame.pack(fill=tk.X, **pad)

        max_row = tk.Frame(backup_frame)
        max_row.pack(fill=tk.X, padx=10, pady=4)
        tk.Label(max_row, text="Max backups per project:").pack(side=tk.LEFT)
        self.max_backup_var = tk.StringVar(value=str(self.config.get_max_backups()))
        tk.Spinbox(max_row, from_=1, to=50, textvariable=self.max_backup_var,
                   width=5).pack(side=tk.LEFT, padx=5)

        # Buttons
        btn_frame = tk.Frame(self.dialog)
        btn_frame.pack(fill=tk.X, pady=10, padx=10)

        tk.Button(btn_frame, text="Test Connection", command=self._test_connection).pack(side=tk.LEFT)
        tk.Button(btn_frame, text="Cancel", command=self.dialog.destroy).pack(side=tk.RIGHT, padx=5)
        tk.Button(btn_frame, text="Save", command=self._save).pack(side=tk.RIGHT)

    def _on_site_changed(self, event=None):
        label = self.site_var.get()
        for key in self._site_keys:
            if self._site_labels[key] == label:
                self._save_current_to_memory()
                self._load_site(key)
                return

    def _load_site(self, site_key: str):
        self._current_key = site_key
        cfg = self.config.get_site_config(site_key)
        ftp = cfg.get("ftp", {})

        self.site_var.set(self._site_labels.get(site_key, site_key))
        self.label_var.set(cfg.get("label", site_key))
        self.protocol_var.set(ftp.get("protocol", "ftp"))
        self.host_var.set(ftp.get("host", ""))
        self.port_var.set(str(ftp.get("port", 21)))
        self.user_var.set(ftp.get("username", ""))
        self.pass_var.set(ftp.get("password", ""))
        self.remote_var.set(ftp.get("remote_path", "/"))
        self.export_var.set(cfg.get("export_dir", ""))
        self.wiki_var.set(cfg.get("wiki_local_dir", ""))
        self.wiki_remote_var.set(cfg.get("wiki_remote_path", "/brainii"))

        has_wiki = cfg.get("has_wiki", False)
        self.wiki_check_var.set(has_wiki)
        self._toggle_wiki_fields()

    def _save_current_to_memory(self):
        """Save current form values back to config dict (in memory)."""
        key = self._current_key
        site = self.config.config["sites"][key]
        site["label"] = self.label_var.get() or key
        site["has_wiki"] = self.wiki_check_var.get()
        site["export_dir"] = self.export_var.get()
        site["wiki_local_dir"] = self.wiki_var.get()
        site["wiki_remote_path"] = self.wiki_remote_var.get()
        ftp = site.setdefault("ftp", {})
        ftp["protocol"] = self.protocol_var.get()
        ftp["host"] = self.host_var.get()
        try:
            ftp["port"] = int(self.port_var.get())
        except ValueError:
            ftp["port"] = 21
        ftp["username"] = self.user_var.get()
        ftp["password"] = self.pass_var.get()
        ftp["remote_path"] = self.remote_var.get()

    def _save(self):
        self._save_current_to_memory()
        self.config.config["winscp_path"] = self.winscp_var.get()
        try:
            self.config.config["backup_max_per_project"] = int(self.max_backup_var.get())
        except ValueError:
            pass
        self.config.save()
        self.dialog.destroy()

    def _toggle_wiki_fields(self):
        state = tk.NORMAL if self.wiki_check_var.get() else tk.DISABLED
        self.wiki_entry.config(state=state)
        self.wiki_browse_btn.config(state=state)
        self.wiki_remote_entry.config(state=state)

    def _copy_settings(self):
        """Copy current site's FTP settings to clipboard."""
        self._clipboard = {
            "protocol": self.protocol_var.get(),
            "host": self.host_var.get(),
            "port": self.port_var.get(),
            "username": self.user_var.get(),
            "password": self.pass_var.get(),
            "remote_path": self.remote_var.get(),
        }
        self.paste_btn.config(state=tk.NORMAL)

    def _paste_settings(self):
        """Paste copied FTP settings into current site."""
        if not self._clipboard:
            return
        self.protocol_var.set(self._clipboard["protocol"])
        self.host_var.set(self._clipboard["host"])
        self.port_var.set(self._clipboard["port"])
        self.user_var.set(self._clipboard["username"])
        self.pass_var.set(self._clipboard["password"])
        self.remote_var.set(self._clipboard["remote_path"])

    def _browse_export(self):
        path = filedialog.askdirectory(title="Select Export Directory", parent=self.dialog)
        if path:
            self.export_var.set(path)

    def _browse_wiki(self):
        path = filedialog.askdirectory(title="Select Wiki Local Directory", parent=self.dialog)
        if path:
            self.wiki_var.set(path)

    def _browse_winscp(self):
        path = filedialog.askopenfilename(
            title="Select winscp.com",
            filetypes=[("WinSCP Console", "winscp.com"), ("All Files", "*.*")],
            parent=self.dialog
        )
        if path:
            self.winscp_var.set(path)

    def _test_connection(self):
        self._save_current_to_memory()
        ftp_cfg = self.config.get_site_config(self._current_key).get("ftp", {})
        winscp_path = self.winscp_var.get() or self.winscp_mgr.find_winscp()

        if not winscp_path or not os.path.isfile(winscp_path):
            messagebox.showerror("Error", "WinSCP not found", parent=self.dialog)
            return

        if not ftp_cfg.get("host") or not ftp_cfg.get("username"):
            messagebox.showerror("Error", "Host and username are required", parent=self.dialog)
            return

        # Build a simple test script
        open_cmd = self.winscp_mgr._build_open_command(ftp_cfg)
        script = f"option batch abort\noption confirm off\n{open_cmd}\nls\nexit\n"

        try:
            exit_code = self.winscp_mgr.execute_script(winscp_path, script)
            if exit_code == 0:
                messagebox.showinfo("Success", "Connection successful!", parent=self.dialog)
            else:
                messagebox.showerror("Failed",
                                     f"Connection failed (exit code {exit_code})",
                                     parent=self.dialog)
        except Exception as e:
            messagebox.showerror("Error", f"Connection test failed: {e}", parent=self.dialog)


# ====================================
# MAIN UI
# ====================================

FORM_COLORS = {
    "bg": "#1a1a2e",
    "bg_card": "#16213e",
    "fg": "#e0e0e0",
    "fg_dim": "#8888aa",
    "accent": "#0f3460",
    "highlight": "#533483",
    "success": "#2ecc71",
    "warning": "#f39c12",
    "error": "#e74c3c",
    "info": "#3498db",
    "border": "#2a2a4a",
}


class PublishStaticUI:
    """Tkinter GUI for the static site publisher."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Publish")
        self.root.geometry("800x650")
        self.root.minsize(700, 550)
        self.root.configure(bg=FORM_COLORS["bg"])

        self.config = WebPublishConfig()
        self.winscp_mgr = WinSCPManager(self.config)
        self.workflow = None
        self.publish_running = False
        self.step_labels = []

        self._build_ui()
        self._on_site_changed()

    def _build_ui(self):
        colors = FORM_COLORS

        # Header
        header = tk.Frame(self.root, bg="#2c3e50", height=55)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="Publish", font=("Arial", 15, "bold"),
                 fg="white", bg="#2c3e50").place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        # Controls frame
        ctrl = tk.Frame(self.root, bg=colors["bg"])
        ctrl.pack(fill=tk.X, padx=12, pady=(10, 5))

        tk.Label(ctrl, text="Site:", bg=colors["bg"], fg=colors["fg"],
                 font=("Arial", 10)).pack(side=tk.LEFT)

        site_keys = self.config.get_site_keys()
        self.site_labels_map = {}
        combo_values = []
        for k in site_keys:
            label = self.config.get_site_config(k).get("label", k)
            self.site_labels_map[label] = k
            combo_values.append(label)

        # Restore last selected site or default to first
        last_site = self.config.get_last_selected_site()
        last_label = self.site_labels_map and next(
            (lbl for lbl, key in self.site_labels_map.items() if key == last_site), None)
        initial = last_label if last_label and last_label in combo_values else (
            combo_values[0] if combo_values else "")
        self.site_var = tk.StringVar(value=initial)
        self.site_combo = ttk.Combobox(ctrl, textvariable=self.site_var,
                                       values=combo_values, state="readonly", width=25)
        self.site_combo.pack(side=tk.LEFT, padx=8)
        self.site_combo.bind("<<ComboboxSelected>>", lambda e: self._on_site_changed())

        self.settings_btn = make_button(ctrl, text="Settings", command=self._open_settings,
                                        bg=colors["accent"], fg=colors["fg"], relief=tk.FLAT)
        self.settings_btn.pack(side=tk.RIGHT)

        # Path info
        info_frame = tk.Frame(self.root, bg=colors["bg"])
        info_frame.pack(fill=tk.X, padx=12, pady=(0, 5))

        self.export_label = tk.Label(info_frame, text="Export: -", bg=colors["bg"],
                                     fg=colors["fg_dim"], font=("Arial", 9), anchor="w")
        self.export_label.pack(fill=tk.X)

        self.archive_label = tk.Label(info_frame, text="Backup: -", bg=colors["bg"],
                                      fg=colors["fg_dim"], font=("Arial", 9), anchor="w")
        self.archive_label.pack(fill=tk.X)

        # Steps frame
        steps_outer = tk.LabelFrame(self.root, text="Progress", bg=colors["bg"],
                                    fg=colors["fg_dim"], font=("Arial", 9))
        steps_outer.pack(fill=tk.X, padx=12, pady=(5, 5))

        self.steps_frame = tk.Frame(steps_outer, bg=colors["bg"])
        self.steps_frame.pack(fill=tk.X, padx=8, pady=6)

        # Output text
        output_frame = tk.Frame(self.root, bg=colors["bg"])
        output_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 5))

        self.output_text = CleanScrolledText(
            output_frame, wrap=tk.WORD, bg="#0d1117", fg=colors["fg"],
            font=("Consolas", 9), insertbackground=colors["fg"],
            relief=tk.FLAT, state=tk.DISABLED
        )
        self.output_text.pack(fill=tk.BOTH, expand=True)
        self.output_text.tag_configure("error", foreground=colors["error"])
        self.output_text.tag_configure("success", foreground=colors["success"])
        self.output_text.tag_configure("info", foreground=colors["info"])

        # Status bar
        self.status_var = tk.StringVar(value="Ready")
        status_bar = tk.Label(self.root, textvariable=self.status_var, bg=colors["border"],
                              fg=colors["fg_dim"], anchor=tk.W, padx=10, font=("Arial", 9))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM, before=output_frame)

        bottom = tk.Frame(self.root, bg=colors["bg"])
        bottom.pack(fill=tk.X, side=tk.BOTTOM, padx=12, pady=10, before=output_frame)
        self.start_btn = make_button(bottom, text="Publish", command=self._start_publish,
                                     bg="#27ae60", fg="white", font=("Arial", 10, "bold"),
                                     relief=tk.FLAT, padx=15)
        self.start_btn.pack(side=tk.RIGHT)

    def _get_current_site_key(self) -> str:
        return self.site_labels_map.get(self.site_var.get(), "")

    def _on_site_changed(self):
        site_key = self._get_current_site_key()
        if not site_key:
            return
        self.config.set_last_selected_site(site_key)
        cfg = self.config.get_site_config(site_key)
        self.export_label.config(text=f"Export: {cfg.get('export_dir', '-')}")
        try:
            backup_path = self.config.get_site_backup_dir(site_key)
        except Exception as exc:
            backup_path = str(exc)
        self.archive_label.config(text=f"Backup: {backup_path}")
        self._build_steps(site_key)

    def _build_steps(self, site_key: str):
        for w in self.steps_frame.winfo_children():
            w.destroy()
        self.step_labels = []

        steps = PublishWorkflow.steps_for(self.config.get_site_config(site_key))

        colors = FORM_COLORS
        for i, step in enumerate(steps):
            frame = tk.Frame(self.steps_frame, bg=colors["bg"])
            frame.pack(fill=tk.X, pady=1)

            icon = tk.Label(frame, text="  ", bg=colors["bg"], fg=colors["fg_dim"],
                            font=("Arial", 9), width=3)
            icon.pack(side=tk.LEFT)

            label = tk.Label(frame, text=f"{i + 1}. {step}", bg=colors["bg"],
                             fg=colors["fg_dim"], font=("Arial", 9), anchor="w")
            label.pack(side=tk.LEFT, fill=tk.X)

            self.step_labels.append((icon, label))

    def _append_output(self, msg: str, tag: str = None):
        self.output_text.config(state=tk.NORMAL)
        if tag:
            self.output_text.insert(tk.END, msg + "\n", tag)
        else:
            self.output_text.insert(tk.END, msg + "\n")
        self.output_text.see(tk.END)
        self.output_text.config(state=tk.DISABLED)

    def _open_settings(self):
        dialog = FTPSettingsDialog(self.root, self.config, self.winscp_mgr,
                                   initial_site_key=self._get_current_site_key())
        self.root.wait_window(dialog.dialog)
        # Reload after settings close (re-scans for new site folders)
        self.config = WebPublishConfig()
        self.winscp_mgr = WinSCPManager(self.config)
        self._refresh_site_list()

    def _refresh_site_list(self):
        """Rebuild the site combo box from current config."""
        site_keys = self.config.get_site_keys()
        self.site_labels_map = {}
        combo_values = []
        for k in site_keys:
            label = self.config.get_site_config(k).get("label", k)
            self.site_labels_map[label] = k
            combo_values.append(label)
        self.site_combo["values"] = combo_values
        if combo_values and self.site_var.get() not in combo_values:
            self.site_var.set(combo_values[0])
        self._on_site_changed()

    def _start_publish(self):
        if self.publish_running:
            return

        site_key = self._get_current_site_key()
        if not site_key:
            return

        self.publish_running = True
        self.start_btn.config(state=tk.DISABLED)
        self.settings_btn.config(state=tk.DISABLED)
        self.site_combo.config(state=tk.DISABLED)

        # Clear output
        self.output_text.config(state=tk.NORMAL)
        self.output_text.delete(1.0, tk.END)
        self.output_text.config(state=tk.DISABLED)

        # Reset step icons
        for icon, label in self.step_labels:
            icon.config(text="  ", fg=FORM_COLORS["fg_dim"])
            label.config(fg=FORM_COLORS["fg_dim"])

        callbacks = {
            "on_step_start": self._on_step_start,
            "on_step_done": self._on_step_done,
            "on_output": lambda msg: self._append_output(msg),
            "on_complete": self._on_complete,
            "ask_rebuild": self._ask_rebuild,
        }

        self.workflow = PublishWorkflow(
            self.config, self.winscp_mgr, site_key, self.root, callbacks
        )

        thread = threading.Thread(target=self.workflow.run, daemon=True)
        thread.start()

    def _ask_rebuild(self, reason: str) -> str:
        answer = messagebox.askyesnocancel(
            "Build outdated",
            f"The export looks older than your latest changes:\n{reason}.\n\n"
            "Yes - build first, then publish\n"
            "No - publish the existing export\n"
            "Cancel - stop",
            parent=self.root,
        )
        if answer is None:
            return "cancel"
        return "build" if answer else "skip"

    def _on_step_start(self, idx: int, name: str):
        if idx < len(self.step_labels):
            icon, label = self.step_labels[idx]
            icon.config(text="...", fg=FORM_COLORS["warning"])
            label.config(fg=FORM_COLORS["fg"])
        self.status_var.set(f"Step {idx + 1}: {name}")

    def _on_step_done(self, idx: int, success: bool):
        if idx < len(self.step_labels):
            icon, label = self.step_labels[idx]
            if success:
                icon.config(text=" ok", fg=FORM_COLORS["success"])
                label.config(fg=FORM_COLORS["success"])
            else:
                icon.config(text=" !", fg=FORM_COLORS["error"])
                label.config(fg=FORM_COLORS["error"])

    def _on_complete(self, success: bool, msg: str):
        self.publish_running = False
        self.start_btn.config(state=tk.NORMAL)
        self.settings_btn.config(state=tk.NORMAL)
        self.site_combo.config(state="readonly")

        if success:
            self._append_output(f"\n{msg}", "success")
            self.status_var.set(msg)
        else:
            self._append_output(f"\n{msg}", "error")
            self.status_var.set(msg)


# ====================================
# WITHOUT A WINDOW
# ====================================

class _AtOnce:
    """What the workflow asks of its window, in a job: do it now."""

    @staticmethod
    def after(_ms, fn, *args):
        fn(*args)


def find_site(config: WebPublishConfig, project_folder: str) -> str:
    """The site of this project folder: the one with the same name, "" if there is none."""
    name = os.path.basename(os.path.normpath(project_folder))
    return name if name in config.get_site_keys() else ""


def run_job(project_folder: str) -> int:
    """Publish this project's site, in the bar at the bottom of FastRack. Only what is missing opens the window."""
    config = WebPublishConfig()
    winscp_mgr = WinSCPManager(config)
    site_key = find_site(config, project_folder)
    if not site_key:
        shared_job.needs_window("no site is called like this project's folder: choose one")
        return 0
    if sys.platform != "win32":
        shared_job.problem("Uploading needs WinSCP, which only Windows has. Build makes the site here")
        return 1
    ftp = config.get_site_config(site_key).get("ftp", {})
    if not ftp.get("host") or not ftp.get("username"):
        shared_job.needs_window("where to upload it isn't filled in yet", "--settings")
        return 0
    if not winscp_mgr.find_winscp():
        shared_job.needs_window("WinSCP wasn't found: install it, or choose it in Settings", "--settings")
        return 0

    site = config.get_site_config(site_key)
    steps = PublishWorkflow.steps_for(site)
    upload = next(i for i, name in enumerate(steps) if "Upload" in name)
    ended, uploaded, removed, at = {}, [], [], [0]

    def files(which):
        return shared_job.many(len(which), "file")

    def show():
        counted = f", {files(uploaded)}" if uploaded and at[0] == upload else ""
        shared_job.progress(at[0], len(steps), f"Step {at[0] + 1} of {len(steps)}: {steps[at[0]]}{counted}")

    def said(line):
        line = line.replace(site["export_dir"] + os.sep, "")
        logger.info(line)
        if at[0] == upload:             # what WinSCP says about each file
            if re.search(r"\|\s*100%\s*$", line):
                uploaded.append(line)
                show()
            elif re.fullmatch(r"'.+' deleted", line):
                removed.append(line)

    def start_step(index, name):
        logger.info(f"--- {name}")
        at[0] = index
        show()

    workflow = PublishWorkflow(config, winscp_mgr, site_key, _AtOnce, {
        "on_step_start": start_step, "on_step_done": lambda _index, _ok: None, "on_output": said,
        "on_complete": lambda ok, message: ended.update(ok=ok, message=message)})

    def stop():
        _thread.interrupt_main()        # like Ctrl+C, once what runs below has ended: a half backup goes too
        workflow.cancel()

    shared_job.on_stop(stop, seconds=20)
    config.set_last_selected_site(site_key)
    try:
        workflow.run()
    except KeyboardInterrupt:
        pass
    if ended.get("ok"):
        shared_job.result(", ".join(["Published"] + ([f"{files(uploaded)} uploaded"] if uploaded else []) +
                                    ([f"{files(removed)} removed"] if removed else []) +
                                    ([] if uploaded or removed else ["nothing had changed"])))
        return 0
    if shared_job.stopping.is_set():
        shared_job.result("Stopped before the upload: nothing changed online" if at[0] < upload else
                          "Stopped during the upload: publish again to finish" if at[0] == upload else
                          "Stopped after the upload: its backup is not made")
    else:
        shared_job.problem(ended.get("message", "It stopped before the end"))
    return 1


# ====================================
# MAIN
# ====================================

def main():
    setup_shared_logging("web_publish_static")
    # --window: only open it, on the site of the project; --settings: and its settings.
    options = [a for a in sys.argv[1:] if a.startswith("--")]
    folders = [a for a in sys.argv[1:] if not a.startswith("--")]
    if shared_job.active and folders:
        return run_job(folders[0])

    root = tk.Tk()
    apply_category_icon(root)
    ui = PublishStaticUI(root)

    # Pre-select the site matching a project folder passed by the launcher.
    # The user can still pick a different site from the combobox.
    # When the folder name matches a configured site key exactly, kick off
    # the publish workflow automatically so the launcher acts as a one-click.
    if folders and folders[0]:
        site_key = os.path.basename(os.path.normpath(folders[0]))
        label = next(
            (lbl for lbl, key in ui.site_labels_map.items() if key == site_key),
            None,
        )
        if label:
            ui.site_var.set(label)
            ui._on_site_changed()
            if "--window" not in options:
                # Defer until the window is mapped so the UI shows progress as it runs.
                root.after(200, ui._start_publish)
                logger.info(f"Auto-starting publish for matched site '{site_key}'")
        else:
            logger.info(f"No matching site for {site_key}; keeping last selection")
    if "--settings" in options and ui.site_labels_map:
        root.after(200, ui._open_settings)

    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

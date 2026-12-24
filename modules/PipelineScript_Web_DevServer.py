#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Web_DevServer.py
Author: Florian Dheer
Description: Start the VitePress dev server (or run a production build) for a
non-WordPress web project. In the hub it is a job in the bar at the bottom
(shared_job.py), which shows npm's output, stops it, and opens the address the
server gives in the browser. Started by the old hub or from a terminal it
spawns a new console window, and opens the default VitePress URL.

Usage:
    PipelineScript_Web_DevServer.py <project_folder> [--build]

The script looks for <project_folder>/02_Development/package.json and runs
`npm run docs:dev` or `npm run docs:build` in that directory.
"""

import os
import re
import sys
import json
import time
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Optional

import shared_job
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_open_path import open_terminal
from rack_settings import get_rack_settings

logger = get_logger("web_devserver")

VITEPRESS_DEFAULT_URL = "http://localhost:5173"
BROWSER_OPEN_DELAY_SECONDS = 3.0


def _to_active_base_path(folder: str) -> str:
    """Reverse the work-drive subst mapping: if `folder` lives under the work
    drive (e.g. ``I:\\Web\\...``), rewrite it to the underlying active base
    (e.g. ``D:\\_work\\Active\\Web\\...``). npm/pnpm misbehave on subst drives
    when node_modules contains symlinks, so we always run from the real path."""
    try:
        return get_rack_settings().to_active_base_path(folder)
    except Exception:
        return folder


def _find_dev_folder(project_folder: str) -> Optional[Path]:
    """Return the 02_Development folder if it contains a package.json with a
    docs:dev script, otherwise None."""
    base = Path(project_folder)
    if not base.is_dir():
        return None
    for sub in ("02_Development", "02_development"):
        dev = base / sub
        pkg = dev / "package.json"
        if pkg.is_file():
            try:
                with open(pkg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if "docs:dev" in (data.get("scripts") or {}):
                    return dev
            except Exception as e:
                logger.warning(f"Could not parse {pkg}: {e}")
    return None


def _open_browser_later(url: str, delay: float):
    """Open `url` in the default browser after `delay` seconds. Not in a
    thread: this process ends when main() does, and would take it along."""
    time.sleep(delay)
    try:
        webbrowser.open(url)
        logger.info(f"Opened browser at {url}")
    except Exception as e:
        logger.error(f"Failed to open browser: {e}")


def _launch_console(dev_folder: Path, npm_script: str, keep_open: bool):
    """Launch `npm run <npm_script>` in a new console window rooted at
    dev_folder. The window stays open after the command exits when
    keep_open is True (so build errors / dev shutdown messages remain
    visible)."""
    title = f"{dev_folder.parent.name} — npm run {npm_script}"

    if sys.platform == "win32":
        flag = "/k" if keep_open else "/c"
        cmd = f'start "{title}" cmd {flag} "cd /d "{dev_folder}" && npm run {npm_script}"'
        logger.info(f"Launching: {cmd}")
        subprocess.Popen(cmd, shell=True)
        return

    npm = shutil.which("npm") or "npm"
    if sys.platform == "darwin":
        open_terminal([npm, "run", npm_script], dev_folder)
        return

    # Elsewhere: best-effort, without a window.
    subprocess.Popen([npm, "run", npm_script], cwd=str(dev_folder))


LOCAL_ADDRESS = re.compile(r"https?://(?:localhost|127\.0\.0\.1|\[::1\]):\d+[^\s\"']*")
TROUBLE = re.compile(r"error|failed|cannot find|not found|dead link", re.IGNORECASE)
NPM_SAYS = re.compile(r"npm (?:error|ERR!) *")


def _run_as_job(dev_folder: Path, npm_script: str) -> int:
    """`npm run` right here: what it says is the job's output. Returns its exit code."""
    npm = shutil.which("npm")
    if not npm:
        shared_job.problem("npm was not found. Install Node.js (Settings > Workstation Apps), then restart FastRack")
        return 1
    if not (dev_folder / "node_modules").is_dir():
        shared_job.problem(f"Its packages are not installed yet: run npm install in {dev_folder}")
        return 1
    started, address, trouble, npm_trouble = time.monotonic(), "", "", ""
    process = subprocess.Popen([npm, "run", npm_script], cwd=str(dev_folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1,
                               env={**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"})
    for line in process.stdout:
        line = shared_job.plain(line).rstrip()
        if not line:
            continue
        logger.info(line)
        found = LOCAL_ADDRESS.search(line)
        if found and npm_script == "docs:dev" and found.group() != address:
            address = found.group()
            shared_job.address(address)
        if NPM_SAYS.match(line):
            npm_trouble = npm_trouble or NPM_SAYS.sub("", line)
        elif not trouble and TROUBLE.search(line) and not line.endswith(":"):       # "build error:" only announces it
            trouble = line.strip()
    code = process.wait()
    if code:
        shared_job.problem(trouble or npm_trouble or f"npm ended with code {code}")
    elif npm_script == "docs:build":
        shared_job.result(f"Built in {time.monotonic() - started:.0f} s")
    return code


def main():
    setup_shared_logging("web_devserver")

    if len(sys.argv) < 2:
        logger.error("Usage: PipelineScript_Web_DevServer.py <project_folder> [--build]")
        sys.exit(1)

    project_folder = _to_active_base_path(sys.argv[1])
    build_mode = "--build" in sys.argv[2:]
    logger.info(f"Resolved project folder to: {project_folder}")

    dev_folder = _find_dev_folder(project_folder)
    if not dev_folder:
        logger.error(
            f"No 02_Development/package.json with a 'docs:dev' script under {project_folder}"
        )
        sys.exit(1)

    if shared_job.active:
        sys.exit(_run_as_job(dev_folder, "docs:build" if build_mode else "docs:dev"))
    if build_mode:
        logger.info(f"Building site in {dev_folder}")
        _launch_console(dev_folder, "docs:build", keep_open=True)
    else:
        logger.info(f"Starting dev server in {dev_folder}")
        _launch_console(dev_folder, "docs:dev", keep_open=True)
        _open_browser_later(VITEPRESS_DEFAULT_URL, BROWSER_OPEN_DELAY_SECONDS)


if __name__ == "__main__":
    main()

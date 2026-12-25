#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Audio_FormatGenres.py
Description: Normalize messy genre strings on the clipboard to a `; `-separated
             format. One-shot button or live clipboard watching while the window
             is open — designed to live next to a music player for quick tagging.
Author: Florian Dheer
Version: 1.0.0
"""
from __future__ import annotations

import re
import sys

from ui_clipboard_tool import run

# Split on comma, slash, pipe, or semicolon — with any surrounding whitespace.
SPLIT_RE = re.compile(r"\s*[,/|;]\s*")
# Collapse internal whitespace runs (e.g. "Deep   Tech" -> "Deep Tech").
WS_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for raw in SPLIT_RE.split(text):
        cleaned = WS_RE.sub(" ", raw).strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        parts.append(cleaned)
    return "; ".join(parts)


def main() -> int:
    return run("Format Genres", "House, techno/house becomes House; techno:\none kind of separator, and nothing twice.",
               normalize, lambda text: bool(SPLIT_RE.search(text)), auto=True)


if __name__ == "__main__":
    sys.exit(main())

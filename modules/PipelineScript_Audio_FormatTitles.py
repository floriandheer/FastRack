#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Audio_FormatTitles.py
Description: Fix track/album title capitalization on the clipboard to iTunes-style
             title case (e.g. "the luring of the beyond" -> "The Luring of the
             Beyond"). One-shot button or live clipboard watching while the window
             is open — designed to live next to a music player for quick tagging.
Author: Florian Dheer
Version: 1.0.0
"""
from __future__ import annotations

import re
import sys
from typing import Optional

from ui_clipboard_tool import run

# Words that stay lowercase unless they open/close the title (or a clause
# after a colon/dash/bracket). Matches the common "iTunes style" title-case
# convention used by most music libraries.
SMALL_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "en", "for", "if", "in", "nor",
    "of", "off", "on", "or", "per", "so", "the", "to", "up", "v", "v.", "via",
    "vs", "vs.", "yet",
}

# "feat." / "ft." stay lowercase wherever they land — standard tagging convention.
FEAT_WORDS = {"feat", "feat.", "ft", "ft."}

# Small set of unambiguous music-related acronyms worth forcing uppercase.
ACRONYMS = {
    "dj": "DJ", "mc": "MC", "ep": "EP", "lp": "LP", "uk": "UK", "usa": "USA",
    "vip": "VIP", "edm": "EDM", "bpm": "BPM", "nyc": "NYC", "tv": "TV",
}

ROMAN_NUMERALS = {
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
    "xi", "xii", "xiii", "xiv", "xv",
}

OPEN_PUNCT = set("([\"'¿¡")
FORCE_AFTER = set(":-–—")

# Leading/trailing run of non-alphanumeric chars vs. the "core" word between them.
WORD_RE = re.compile(r"^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9]*)$")


def _is_stylized(core: str) -> bool:
    """True for words with deliberate internal casing (iPod, McLaren, DeadMau5)
    that a plain title-case pass would otherwise mangle."""
    if len(core) < 2:
        return False
    has_upper = any(c.isupper() for c in core)
    has_lower = any(c.islower() for c in core)
    if not (has_upper and has_lower):
        return False
    if core[0].isupper() and core[1:].islower():
        return False
    return True


def _cap_segment(seg: str, force_cap: bool) -> str:
    if not seg:
        return seg
    if not force_cap and seg.lower() in SMALL_WORDS:
        return seg.lower()
    return seg[0].upper() + seg[1:].lower()


def _normal_case(core: str, force_cap: bool) -> str:
    if "-" in core:
        parts = core.split("-")
        return "-".join(
            _cap_segment(part, force_cap if idx == 0 else True)
            for idx, part in enumerate(parts)
        )
    return _cap_segment(core, force_cap)


def _smart_word(word: str, force_cap: bool) -> str:
    match = WORD_RE.match(word)
    prefix, core, suffix = match.groups() if match else ("", word, "")
    if not core:
        return word

    core_lower = core.lower()
    if core_lower in FEAT_WORDS:
        processed = core_lower
    elif core_lower in ACRONYMS:
        processed = ACRONYMS[core_lower]
    elif core.isalpha() and core_lower in ROMAN_NUMERALS:
        processed = core.upper()
    elif _is_stylized(core):
        processed = core
    else:
        processed = _normal_case(core, force_cap)
    return prefix + processed + suffix


def _process_line(line: str) -> str:
    words = [w for w in re.split(r"\s+", line.strip()) if w]
    if not words:
        return ""
    n = len(words)
    out: list[str] = []
    prev_raw: Optional[str] = None
    for idx, word in enumerate(words):
        force = idx == 0 or idx == n - 1
        if not force and word[:1] in OPEN_PUNCT:
            force = True
        if not force and prev_raw and prev_raw[-1:] in FORCE_AFTER:
            force = True
        out.append(_smart_word(word, force))
        prev_raw = word
    return " ".join(out)


def normalize(text: str) -> str:
    return "\n".join(_process_line(line) for line in text.split("\n"))


def _looks_titleish(text: str) -> bool:
    """Safety guard for the auto-watcher: only touch clipboard text that plausibly
    is a title/tracklist, so we don't rewrite URLs, paths, or code snippets copied
    for unrelated reasons while the window happens to be open."""
    if not text or len(text) > 300:
        return False
    if "://" in text or "\\" in text:
        return False
    if any(ch in text for ch in "{}<>"):
        return False
    return True


def main() -> int:
    return run("Format Titles", "The way iTunes writes titles: capitals, except in small words\n(a, of, the). Names such as iPod and DJ stay as they are.",
               normalize, _looks_titleish, auto=False)


if __name__ == "__main__":
    sys.exit(main())

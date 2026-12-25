"""
Receipt printing - turn Obsidian notes and project details into ESC/POS
receipts for the Epson TM-T70II (or any ESC/POS receipt printer).

A receipt is a list of ``Line``s: plain text plus a style (bold, tall, big
= double width and height, centered). The same lines drive two outputs:

  * ``to_escpos``  the raw bytes the printer understands
  * ``preview``    the same layout as (text, style) runs, so the GUI can show
                   exactly what will come out before any paper is used

Printing sends the bytes RAW through the Windows spooler (winspool via
ctypes, so no pywin32 dependency). The Epson APD driver passes RAW jobs
straight to the printer, which is what keeps this fast and lets us cut.

Settings (printer, paper width, cut between notes, skip done tasks, vault)
live in ``<appdata>/receipt_printer.json``.
"""

import json
import os
import re
import sys
import textwrap
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from shared_appdata import get_appdata_path
from shared_json_store import read_json, write_json

# 80 mm paper on the TM-T70II prints 42 Font A characters per line (its
# 42-column mode); measured on the real printer, 48 overflowed by 6.
DEFAULT_COLUMNS = 42

NORMAL, TALL, BIG = "normal", "tall", "big"


@dataclass
class Line:
    text: str = ""
    bold: bool = False
    size: str = NORMAL       # NORMAL, TALL (double height) or BIG (double width + height)
    center: bool = False


@dataclass
class Receipt:
    title: str
    lines: List[Line]


# ---------------------------------------------------------------- settings

_DEFAULT_SETTINGS = {
    "printer": "",
    "columns": DEFAULT_COLUMNS,
    "cut_between": True,
    "hide_done": True,
    "vault": "",
    # The TM-T70II feeds paper out towards you, so a normal print reads
    # upside down from the front. Flipped = rotate every line 180 degrees
    # and print them last-to-first, so the ticket reads right way up.
    "upside_down": True,
}


def settings_path() -> Path:
    return get_appdata_path() / "receipt_printer.json"


def load_settings() -> Dict:
    data = dict(_DEFAULT_SETTINGS)
    try:
        stored = read_json(settings_path(), default=dict, valid=lambda d: isinstance(d, dict))
        data.update({k: v for k, v in stored.items() if k in _DEFAULT_SETTINGS})
    except OSError:
        pass
    try:
        data["columns"] = max(24, min(80, int(data["columns"])))
    except (TypeError, ValueError):
        data["columns"] = DEFAULT_COLUMNS
    return data


def save_settings(data: Dict) -> None:
    clean = {k: data.get(k, v) for k, v in _DEFAULT_SETTINGS.items()}
    write_json(settings_path(), clean, indent=2)


# ---------------------------------------------------------------- text cleanup

# Obsidian Tasks plugin markers -> short words, so dates keep their meaning
# once the emoji (which the printer can't print) are gone.
_TASK_EMOJI = {
    "📅": "due", "🗓": "due", "⏳": "sched", "🛫": "start", "➕": "added",
    "✅": "done", "❌": "cancelled", "🔁": "repeat",
    "⏫": "!!", "🔺": "!!!", "🔼": "!", "🔽": "", "⏬": "",
}


# Checkboxes and list bullets the way a markdown viewer draws them. WPC1252
# has none of these, so they're sent to the printer as user-defined
# characters (ESC &): 12 x 24 dot bitmaps in the Font A cell. Each entry is
# (first row, rows from the top); '#' is a printed dot, rows not listed stay
# blank. The preview shows the Unicode character itself.
BOX_OPEN, BOX_DONE, BOX_CANCELLED = "☐", "☑", "☒"
BULLETS = ("•", "◦", "▪")   # disc, circle, square - by nesting depth

_GLYPH_ART = {
    BOX_OPEN: (8, [".##########."] + [".#........#."] * 8 + [".##########."]),
    BOX_DONE: (8, [                 # filled box with a white check, like Obsidian
        ".##########.",
        ".##########.",
        ".#######..#.",
        ".######..##.",
        ".#..##..###.",
        ".##....####.",
        ".###..#####.",
        ".##########.",
        ".##########.",
        ".##########.",
    ]),
    BOX_CANCELLED: (8, [
        ".##########.",
        ".##......##.",
        ".#.#....#.#.",
        ".#..#..#..#.",
        ".#...##...#.",
        ".#...##...#.",
        ".#..#..#..#.",
        ".#.#....#.#.",
        ".##......##.",
        ".##########.",
    ]),
    "•": (10, ["....####....", "...######...", "...######...",
               "...######...", "...######...", "....####...."]),
    "◦": (10, ["....####....", "...#....#...", "...#....#...",
               "...#....#...", "...#....#...", "....####...."]),
    "▪": (10, ["....#####..."] * 5),
}
_GLYPH_CODES = {ch: 0x41 + i for i, ch in enumerate(_GLYPH_ART)}   # 'A', 'B', ...


def _glyph_bitmap(top: int, art: Sequence[str]) -> bytes:
    """One user-defined character: width, then per column 3 bytes top to
    bottom, most significant bit on top."""
    grid = [[False] * 12 for _ in range(24)]
    for r, row in enumerate(art):
        for c, ch in enumerate(row[:12]):
            grid[top + r][c] = ch == "#"
    out = bytearray([12])
    for c in range(12):
        for band in range(3):
            byte = 0
            for bit in range(8):
                if grid[band * 8 + bit][c]:
                    byte |= 0x80 >> bit
            out.append(byte)
    return bytes(out)


def printable(text: str) -> str:
    """Reduce text to what the printer's WPC1252 code page can print:
    accents stay (é, ë, ß), emoji go, other symbols fall back to their
    plain-letter form where one exists."""
    for emoji, word in _TASK_EMOJI.items():
        text = text.replace(emoji, word)
    out = []
    for ch in text:
        if ch in _GLYPH_CODES:
            out.append(ch)
            continue
        try:
            ch.encode("cp1252")
            out.append(ch)
            continue
        except UnicodeEncodeError:
            pass
        base = unicodedata.normalize("NFKD", ch).encode("cp1252", "ignore").decode("cp1252")
        out.append(base)
    # Dropped emoji often leave double spaces behind.
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip() if out else ""


_INLINE_RULES = [
    (re.compile(r"%%.*?%%"), ""),                                    # Obsidian comments
    (re.compile(r"!\[\[[^\]]*\]\]"), ""),                            # embeds
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), ""),                       # images
    (re.compile(r"\[\[([^\]|#]*)(?:#[^\]|]*)?\|([^\]]+)\]\]"), r"\2"),  # [[note|alias]]
    (re.compile(r"\[\[([^\]|#]*)#([^\]]+)\]\]"), r"\1 > \2"),        # [[note#heading]]
    (re.compile(r"\[\[([^\]]+)\]\]"), r"\1"),                        # [[note]]
    (re.compile(r"\[([^\]]+)\]\((?:[^)]+)\)"), r"\1"),               # [text](url)
    (re.compile(r"(\*\*|__)(.+?)\1"), r"\2"),                        # bold
    (re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])"), r"\1"),  # *italic*
    (re.compile(r"~~(.+?)~~"), r"\1"),
    (re.compile(r"==(.+?)=="), r"\1"),
    (re.compile(r"`([^`]+)`"), r"\1"),
    (re.compile(r"\s\^[A-Za-z0-9-]+$"), ""),                         # block ids
]


def clean_inline(text: str) -> str:
    for pattern, repl in _INLINE_RULES:
        text = pattern.sub(repl, text)
    return printable(text)


def _wrap(text: str, width: int, first: str = "", rest: str = "") -> List[str]:
    if not text:
        return [first.rstrip()]
    return textwrap.wrap(text, width=max(8, width), initial_indent=first,
                         subsequent_indent=rest, break_long_words=True,
                         break_on_hyphens=False) or [first.rstrip()]


def line_width(columns: int, size: str) -> int:
    return columns // 2 if size == BIG else columns


def _add(lines: List[Line], text: str, columns: int, bold=False, size=NORMAL,
         center=False, first="", rest="") -> None:
    for chunk in _wrap(text, line_width(columns, size), first, rest):
        lines.append(Line(chunk, bold=bold, size=size, center=center))


def _blank(lines: List[Line]) -> None:
    if lines and lines[-1].text != "":
        lines.append(Line(""))


# ---------------------------------------------------------------- markdown

_FRONTMATTER = re.compile(r"\A---\s*\n.*?\n---\s*(\n|\Z)", re.S)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_TASK = re.compile(r"^(\s*)(?:[-*+]|\d{1,9}[.)])\s+\[(.)\](?=\s|$)")
# A list item: indent, marker (- * + or 1. / 1)), optional [ ] box, text.
_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])(?:\s+|$)(?:\[(.)\](?:\s+|$))?(.*)$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_CALLOUT = re.compile(r"^\[!(\w+)\][+-]?\s*(.*)$")
_DONE_MARKS = {"x", "X", "-"}


def _indent(raw: str) -> int:
    """Leading whitespace in columns, a tab counting as 4."""
    ws = raw[: len(raw) - len(raw.lstrip())]
    return len(ws.replace("\t", "    "))


def _box(mark: str) -> str:
    if mark == " ":
        return BOX_OPEN
    return BOX_CANCELLED if mark == "-" else BOX_DONE


@dataclass
class _ListLevel:
    indent: int        # source indent of the items at this level
    pad: int           # receipt column the markers start at
    ordered: bool
    number: int = 1    # next number, for ordered lists
    text_col: int = 0  # column the last item's text starts at (children nest there)


def count_tasks(text: str) -> Dict[str, int]:
    """{'open': n, 'done': n} for a note's checkboxes."""
    counts = {"open": 0, "done": 0}
    for raw in text.splitlines():
        m = _TASK.match(raw)
        if m:
            counts["done" if m.group(2) in _DONE_MARKS else "open"] += 1
    return counts


def render_markdown(text: str, columns: int = DEFAULT_COLUMNS, hide_done: bool = False) -> List[Line]:
    """Markdown body -> receipt lines, laid out the way a markdown viewer
    shows them: bullets become • / ◦ / ▪ by depth, numbered lists are
    renumbered (1. 1. 1. reads 1. 2. 3.), tasks lose their bullet and get a
    checkbox, and nested items hang under their parent's text.
    ``hide_done`` drops finished (and cancelled) tasks together with
    anything nested under them."""
    text = _FRONTMATTER.sub("", text.replace("\r\n", "\n"), count=1)
    lines: List[Line] = []
    in_code = False
    skip_deeper_than: Optional[int] = None
    stack: List[_ListLevel] = []     # open lists, outermost first
    stack_quoted = False             # whether those lists live inside a > quote
    after_blank = False

    for raw in text.split("\n"):
        stripped = raw.strip()

        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_code = not in_code
            stack.clear()
            continue
        if in_code:
            _add(lines, printable(raw.rstrip()), columns, first="  ", rest="  ")
            continue

        # Children of a skipped (done) task go with it.
        if skip_deeper_than is not None:
            if stripped and _indent(raw) > skip_deeper_than:
                continue
            skip_deeper_than = None

        if not stripped:
            _blank(lines)
            after_blank = True
            continue
        was_blank, after_blank = after_blank, False

        quote = False
        while stripped.startswith(">"):
            quote = True
            stripped = stripped[1:].lstrip()
        if quote != stack_quoted:
            stack.clear()
            stack_quoted = quote
        if quote:
            callout = _CALLOUT.match(stripped)
            if callout:
                title = callout.group(2) or callout.group(1).capitalize()
                _add(lines, clean_inline(title), columns, bold=True, first="| ", rest="| ")
                continue
            raw = stripped
            if not stripped:
                continue

        heading = _HEADING.match(stripped)
        if heading and not quote:
            stack.clear()
            level = len(heading.group(1))
            _blank(lines)
            text_h = clean_inline(heading.group(2))
            if level == 1:
                _add(lines, text_h, columns, bold=True, size=BIG)
            elif level == 2:
                _add(lines, text_h, columns, bold=True, size=TALL)
            else:
                _add(lines, text_h.upper() if level == 3 else text_h, columns, bold=True)
            continue

        if _RULE.match(stripped):
            stack.clear()
            lines.append(Line("-" * columns))
            continue

        prefix = "| " if quote else ""

        item = _ITEM.match(raw)
        if item:
            ws, marker, mark, body = item.groups()
            indent = _indent(ws)
            if mark is not None and mark in _DONE_MARKS and hide_done:
                skip_deeper_than = indent
                continue
            ordered = marker[0].isdigit()

            while stack and stack[-1].indent > indent:
                stack.pop()
            if stack and stack[-1].indent == indent and stack[-1].ordered != ordered:
                stack.pop()      # 1. after - at the same depth starts a new list
            if not stack or stack[-1].indent < indent:
                pad = stack[-1].text_col if stack else 0
                stack.append(_ListLevel(indent, pad, ordered,
                                        int(marker[:-1]) if ordered else 1))
            level = stack[-1]

            if ordered:
                lead = f"{level.number}{marker[-1]} "
                level.number += 1
            else:
                lead = ""
            if mark is not None:
                lead += _box(mark) + " "
            elif not ordered:
                lead = BULLETS[min(len(stack) - 1, len(BULLETS) - 1)] + " "
            level.text_col = level.pad + len(lead)
            pad = prefix + " " * level.pad
            _add(lines, clean_inline(body), columns, first=pad + lead,
                 rest=prefix + " " * level.text_col)
            continue

        # Text under a list item (indented, or straight after it) hangs
        # under that item's text; anything else closes the lists.
        if stack:
            indent = _indent(raw)
            owner = next((lv for lv in reversed(stack) if lv.indent < indent), None)
            if owner is None and not was_blank:
                owner = stack[-1]          # lazy continuation line
            if owner is not None:
                col = prefix + " " * owner.text_col
                _add(lines, clean_inline(stripped), columns, first=col, rest=col)
                continue
            stack.clear()

        if stripped.startswith("|"):
            if _TABLE_SEP.match(stripped):
                continue
            cells = [clean_inline(c.strip()) for c in stripped.strip("|").split("|")]
            _add(lines, " | ".join(cells), columns, first=prefix, rest=prefix + "  ")
            continue

        _add(lines, clean_inline(stripped), columns, first=prefix, rest=prefix)

    while lines and lines[-1].text == "":
        lines.pop()
    while lines and lines[0].text == "":
        lines.pop(0)
    return lines


def _header(title: str, subtitle: str, columns: int) -> List[Line]:
    lines: List[Line] = []
    _add(lines, printable(title), columns, bold=True, size=BIG)
    if subtitle:
        _add(lines, printable(subtitle), columns)
    lines.append(Line("=" * columns))
    return lines


def note_receipt(path: Path, vault: Optional[Path] = None, columns: int = DEFAULT_COLUMNS,
                 hide_done: bool = False, text: Optional[str] = None) -> Receipt:
    """One vault note as a receipt: title, folder + print date, body."""
    path = Path(path)
    if text is None:
        text = path.read_text(encoding="utf-8", errors="replace")
    folder = ""
    if vault:
        try:
            parent = path.parent.relative_to(vault)
            folder = "" if str(parent) == "." else str(parent).replace("\\", "/")
        except ValueError:
            pass
    stamp = datetime.now().strftime("%d-%m-%Y %H:%M")
    subtitle = f"{folder}  ·  {stamp}" if folder else stamp
    body = render_markdown(text, columns, hide_done)
    if not body:
        body = [Line("(nothing left to print)" if hide_done else "(empty note)")]
    return Receipt(path.stem, _header(path.stem, subtitle, columns) + [Line("")] + body)


# ---------------------------------------------------------------- projects

_UNDERLINE = re.compile(r"^\s*([=\-_])\1{2,}\s*$")


def render_plain_text(text: str, columns: int = DEFAULT_COLUMNS) -> List[Line]:
    """A plain .txt file (Project_Details.txt): a line underlined with
    ===/--- becomes a bold heading; everything else wraps as-is, keeping
    its leading indentation."""
    src = text.replace("\r\n", "\n").split("\n")
    lines: List[Line] = []
    i = 0
    while i < len(src):
        raw = src[i].rstrip()
        nxt = src[i + 1] if i + 1 < len(src) else ""
        if raw.strip() and _UNDERLINE.match(nxt):
            _blank(lines)
            _add(lines, printable(raw.strip()), columns, bold=True)
            i += 2
            continue
        if not raw.strip():
            _blank(lines)
        elif _UNDERLINE.match(raw):
            lines.append(Line("-" * columns))
        else:
            ws = raw[: len(raw) - len(raw.lstrip())].replace("\t", "    ")
            _add(lines, printable(raw.strip()), columns, first=ws, rest=ws)
        i += 1
    while lines and lines[0].text == "":
        lines.pop(0)
    while lines and lines[-1].text == "":
        lines.pop()
    return lines


def project_receipt(project: Dict, details_text: str = "", columns: int = DEFAULT_COLUMNS,
                    facts: Optional[Sequence] = None) -> Receipt:
    """A project as a receipt: name, key facts, Project_Details.txt and the
    tracker's notes. ``facts`` is a list of (label, value) the caller has
    already resolved (type name, paths ...); empty values are left out."""
    name = project.get("project_name") or "Project"
    client = project.get("client_name", "")
    lines = _header(name, client, columns)

    rows = [(label, str(value).strip()) for label, value in (facts or []) if str(value or "").strip()]
    if rows:
        lines.append(Line(""))
        label_w = min(12, max(len(label) for label, _ in rows) + 1)
        for label, value in rows:
            _add(lines, printable(value), columns,
                 first=f"{label + ':':<{label_w}} ", rest=" " * (label_w + 1))

    if details_text.strip():
        lines.append(Line(""))
        lines.append(Line("-" * columns))
        lines.append(Line(""))
        lines.extend(render_plain_text(details_text, columns))

    notes = (project.get("notes") or "").strip()
    if notes:
        lines.append(Line(""))
        lines.append(Line("-" * columns))
        _add(lines, "TRACKER NOTES", columns, bold=True)
        lines.extend(render_markdown(notes, columns))

    lines.append(Line(""))
    _add(lines, f"Printed {datetime.now().strftime('%d-%m-%Y %H:%M')}", columns, center=True)
    return Receipt(name, lines)


# ---------------------------------------------------------------- output

ESC, GS = b"\x1b", b"\x1d"
_INIT = ESC + b"@" + ESC + b"t\x10"          # reset, code page 16 = WPC1252
_CUT = GS + b"V" + bytes([66, 0])            # feed to the cutter, partial cut
_FLIP_ON, _FLIP_OFF = ESC + b"{\x01", ESC + b"{\x00"   # 180-degree rotated characters
# Define the checkbox/bullet glyphs (ESC & 3 = 24 dots tall), after _INIT
# since ESC @ wipes them.
_DEFINE_GLYPHS = (ESC + b"&\x03" + bytes([min(_GLYPH_CODES.values()), max(_GLYPH_CODES.values())])
                  + b"".join(_glyph_bitmap(*_GLYPH_ART[ch]) for ch in _GLYPH_CODES))


def _encode(text: str) -> bytes:
    """Line text -> printer bytes; glyph characters switch to the
    user-defined set (ESC % 1) just for themselves."""
    out = bytearray()
    for ch in text:
        code = _GLYPH_CODES.get(ch)
        if code is None:
            out += ch.encode("cp1252", "replace")
        else:
            out += ESC + b"%\x01" + bytes([code]) + ESC + b"%\x00"
    return bytes(out)


def _mode(line: Line) -> bytes:
    n = 0
    if line.bold:
        n |= 0x08
    if line.size in (TALL, BIG):
        n |= 0x10
    if line.size == BIG:
        n |= 0x20
    return ESC + b"!" + bytes([n]) + ESC + b"a" + bytes([1 if line.center else 0])


def to_escpos(receipts: Iterable[Receipt], columns: int = DEFAULT_COLUMNS,
              cut_between: bool = True, upside_down: bool = False) -> bytes:
    """All receipts as one ESC/POS job. With ``cut_between`` every receipt
    is cut off on its own; otherwise they run on with a dashed tear line
    and only the end is cut. ``upside_down`` rotates the characters 180
    degrees and sends each receipt's lines last-to-first, so the paper reads
    right way up when the printer faces you."""
    out = bytearray(_INIT + _DEFINE_GLYPHS + (_FLIP_ON if upside_down else b""))
    receipts = list(receipts)
    for i, receipt in enumerate(receipts):
        for line in (reversed(receipt.lines) if upside_down else receipt.lines):
            out += _mode(line) + _encode(line.text) + b"\n"
        out += _mode(Line())
        last = i == len(receipts) - 1
        if cut_between or last:
            out += b"\n" * 2 + _CUT
        else:
            out += b"\n" + ("- " * (columns // 2)).encode() + b"\n\n"
    if upside_down:
        out += _FLIP_OFF
    return bytes(out)


def preview(receipts: Iterable[Receipt], columns: int = DEFAULT_COLUMNS,
            cut_between: bool = True) -> List[Line]:
    """The lines as they'll come out, with the cuts/tear lines drawn in."""
    out: List[Line] = []
    receipts = list(receipts)
    for i, receipt in enumerate(receipts):
        out.extend(receipt.lines)
        if i < len(receipts) - 1:
            out.append(Line(""))
            out.append(Line("✂" + " -" * (columns // 2 - 1) if cut_between else "- " * (columns // 2)))
            out.append(Line(""))
    return out


def paper_length_m(receipts: Iterable[Receipt]) -> float:
    """How much paper these take. Line spacing is 1/6 inch; double-height lines take two."""
    rows = sum(sum(2 if line.size in (TALL, BIG) else 1 for line in r.lines) + 6 for r in receipts)    # 6: feed to the cutter
    return rows * 25.4 / 6 / 1000


def length_words(metres: float) -> str:
    return f"{metres * 100:.0f} cm" if metres < 1 else f"{metres:.1f} m"


def print_job(receipts: Sequence[Receipt], settings: Dict, printer: str) -> int:
    """Prints for the bar at the bottom of FastRack (shared_job.py). Returns the exit code."""
    import shared_job
    if not receipts:
        shared_job.problem("There is nothing to print.")
        return 1
    try:
        used = print_receipts(receipts, settings, printer or None)
    except Exception as e:      # PrintError, or a ctypes surprise
        shared_job.problem(f"It didn't print: {e}")
        return 1
    names = ", ".join(r.title for r in receipts[:3]) + (f" and {len(receipts) - 3} more" if len(receipts) > 3 else "")
    shared_job.result(f"{names} sent to {used}")
    return 0


# ---------------------------------------------------------------- spooler

class PrintError(Exception):
    pass


def list_printers() -> List[str]:
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    class PRINTER_INFO_4W(ctypes.Structure):
        _fields_ = [("pPrinterName", wintypes.LPWSTR), ("pServerName", wintypes.LPWSTR),
                    ("Attributes", wintypes.DWORD)]

    winspool = ctypes.WinDLL("winspool.drv")
    flags = 0x2 | 0x4  # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    needed, returned = wintypes.DWORD(), wintypes.DWORD()
    winspool.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(returned))
    if not needed.value:
        return []
    buf = (ctypes.c_byte * needed.value)()
    if not winspool.EnumPrintersW(flags, None, 4, buf, needed, ctypes.byref(needed),
                                  ctypes.byref(returned)):
        return []
    infos = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_4W))
    return [infos[i].pPrinterName for i in range(returned.value)]


def guess_receipt_printer(printers: Sequence[str]) -> str:
    for needle in ("TM-T70", "TM-T", "RECEIPT", "POS"):
        for name in printers:
            if needle in name.upper():
                return name
    return ""


def resolve_printer(settings: Dict) -> str:
    printers = list_printers()
    if settings.get("printer") in printers:
        return settings["printer"]
    return guess_receipt_printer(printers)


def send_raw(printer: str, data: bytes, job_name: str = "FastRack receipt") -> None:
    """Hand ``data`` to the Windows spooler as a RAW job on ``printer``."""
    if sys.platform != "win32":
        raise PrintError("Receipt printing is only supported on Windows.")
    if not printer:
        raise PrintError("No receipt printer selected.")
    import ctypes
    from ctypes import wintypes

    class DOC_INFO_1W(ctypes.Structure):
        _fields_ = [("pDocName", wintypes.LPWSTR), ("pOutputFile", wintypes.LPWSTR),
                    ("pDatatype", wintypes.LPWSTR)]

    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    winspool.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    winspool.StartDocPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(DOC_INFO_1W)]
    winspool.StartPagePrinter.argtypes = [wintypes.HANDLE]
    winspool.WritePrinter.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD)]
    for fn in ("EndPagePrinter", "EndDocPrinter", "ClosePrinter"):
        getattr(winspool, fn).argtypes = [wintypes.HANDLE]

    def fail(step):
        err = ctypes.get_last_error()
        raise PrintError(f"{step} failed for '{printer}': {ctypes.FormatError(err)} ({err})")

    handle = wintypes.HANDLE()
    if not winspool.OpenPrinterW(printer, ctypes.byref(handle), None):
        fail("OpenPrinter")
    try:
        doc = DOC_INFO_1W(job_name, None, "RAW")
        if not winspool.StartDocPrinterW(handle, 1, ctypes.byref(doc)):
            fail("StartDocPrinter")
        try:
            winspool.StartPagePrinter(handle)
            buf = ctypes.create_string_buffer(data, len(data))
            written = wintypes.DWORD()
            if not winspool.WritePrinter(handle, buf, len(data), ctypes.byref(written)):
                fail("WritePrinter")
            if written.value != len(data):
                raise PrintError(f"Only {written.value} of {len(data)} bytes reached the spooler.")
            winspool.EndPagePrinter(handle)
        finally:
            winspool.EndDocPrinter(handle)
    finally:
        winspool.ClosePrinter(handle)


def print_receipts(receipts: Sequence[Receipt], settings: Optional[Dict] = None,
                   printer: Optional[str] = None) -> str:
    """Print and return the printer name used. Raises PrintError."""
    settings = settings or load_settings()
    printer = printer or resolve_printer(settings)
    if not printer:
        raise PrintError("No receipt printer found. Pick one in the printer list.")
    data = to_escpos(receipts, settings["columns"], settings["cut_between"],
                     bool(settings.get("upside_down", True)))
    title = receipts[0].title if len(receipts) == 1 else f"{len(receipts)} notes"
    send_raw(printer, data, f"FastRack - {title}")
    return printer


# ---------------------------------------------------------------- vault

_SKIP_DIRS = {".obsidian", ".trash", ".git", ".stversions", "node_modules"}


def obsidian_vaults() -> List[Path]:
    """Vaults Obsidian knows about, open/most-recent first."""
    base = os.environ.get("APPDATA") if sys.platform == "win32" else None
    if sys.platform == "darwin":
        cfg = Path.home() / "Library" / "Application Support" / "obsidian" / "obsidian.json"
    elif base:
        cfg = Path(base) / "obsidian" / "obsidian.json"
    else:
        cfg = Path.home() / ".config" / "obsidian" / "obsidian.json"
    try:
        vaults = json.loads(cfg.read_text(encoding="utf-8")).get("vaults", {})
    except (OSError, ValueError, AttributeError):
        return []
    ordered = sorted(vaults.values(), key=lambda v: (not v.get("open"), -(v.get("ts") or 0)))
    return [Path(v["path"]) for v in ordered if v.get("path") and Path(v["path"]).is_dir()]


def default_vault(settings: Dict) -> Optional[Path]:
    if settings.get("vault") and Path(settings["vault"]).is_dir():
        return Path(settings["vault"])
    vaults = obsidian_vaults()
    return vaults[0] if vaults else None


def vault_notes(vault: Path) -> List[Path]:
    """Every .md note in the vault, skipping Obsidian/Syncthing internals."""
    notes = []
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        notes.extend(Path(root) / f for f in files if f.lower().endswith(".md"))
    return notes

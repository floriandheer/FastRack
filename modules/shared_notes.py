"""Notes: plain text files with Markdown marks, the same for a project and for a sandbox file.

A project's note is Project_Notes.txt, next to its Project_Details.txt. The text on disk is what you typed, so any program can open
it: ``**fat**``, ``*cursive*``, ``~~struck out~~``, ``# heading``, ``- list``, ``- [ ] to do``, a web address, mail address or
folder as it is, and ``[name](address)``. The functions below the files find those marks and say what a button changes. No UI: the box is NoteBox.qml, with qml_hub/notes.py.

Positions are Qt's: it counts an emoji as two. units() gives a text in which Python counts the same way.
"""
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import List, NamedTuple, Optional, Tuple

from shared_project_docs import LIBRARY_DIRNAME, project_docs_dir

PROJECT_NOTES_STEM = "Project_Notes"
PROJECT_NOTES_FILENAME = PROJECT_NOTES_STEM + ".txt"


# ---------------------------------------------------------------- files

def project_note_path(project_dir) -> Path:
    """Where the project's note is, or goes when it has none yet."""
    root = Path(project_dir)
    for folder in (root / LIBRARY_DIRNAME, root):
        if (folder / PROJECT_NOTES_FILENAME).is_file():
            return folder / PROJECT_NOTES_FILENAME
    return project_docs_dir(root) / PROJECT_NOTES_FILENAME


def is_project_note(name: str) -> bool:
    """Also the copies that save() keeps."""
    return name.startswith(PROJECT_NOTES_STEM) and name.endswith(".txt")


def has_project_note(folder) -> bool:
    return any(next(Path(place).glob(PROJECT_NOTES_STEM + "*.txt"), None) for place in (folder, Path(folder) / LIBRARY_DIRNAME))


def read(path) -> Optional[str]:
    """The text, or None without a file. OSError when it is there but can't be read."""
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def save(path, text: str, base: Optional[str] = None, *, keep_empty: bool = False) -> Optional[Path]:
    """Write the note; an emptied one loses its file, unless keep_empty.

    base: the text you started from. When the file says something else by now (the other computer, another program), that version
    is kept beside it, and its path is returned."""
    path, text, aside = Path(path), text.rstrip(), None
    now = read(path)
    if now is not None and now.rstrip() == text and (text or keep_empty):
        return None
    if base is not None and now is not None and now.strip() and now.rstrip() != base.rstrip():
        aside = path.with_name(f"{path.stem}_{datetime.now():%Y-%m-%d_%H-%M-%S}{path.suffix}")
        os.replace(path, aside)
    if not text and not keep_empty:
        path.unlink(missing_ok=True)
        return aside
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".note_", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n" if text else "")
        os.chmod(temporary, 0o644)          # mkstemp's own is for you alone
        os.replace(temporary, path)
    except OSError:
        Path(temporary).unlink(missing_ok=True)
        # Windows doesn't replace a file that another program has open, but most let you write in it.
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n" if text else "")
    return aside


# ---------------------------------------------------------------- marks

MARKS = {"bold": "**", "italic": "*", "strike": "~~"}
KIND = {"**": "bold", "__": "bold", "*": "italic", "_": "italic", "~~": "strike", "`": "code"}
# What a line can start with: a heading, a box to tick, a list, a numbered list.
PREFIX = re.compile(r"^([ \t]*)(#{1,6} |[-*+] \[[ xX]\] |[-*+] |\d{1,4}[.)] )?")
LINES = {"heading": "# ", "list": "- ", "task": "- [ ] "}
# An address ends before the full stop or the bracket of the sentence around it, but may have a pair of ( ) in it, as Wikipedia's do.
_PAIR = r"\([^\s<>()]*\)"
_WEB = rf"(?i:https?://|www\.)(?:{_PAIR}|[^\s<>()\"`])*(?:{_PAIR}|[^\s<>()\"`.,:;!?'*_~\]}}|\u2019\u201d\u2026])"
_MAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.\w{2,}"
# A folder: P:\Work, \\NAS\music, ~/Music, /Users/..., /Volumes/... A space may be in it, but as it is written only before a further
# \ or /: what comes after the last one can be the rest of the sentence, and paths() finds out. Between " " it is clear.
_ROOT = r"(?:[A-Za-z]:[\\/]|\\\\(?=\w)|~/|/(?:Users|Volumes)/)"
_NAME = r"[^\\/:*?\"<>|`]"
_LAST = r"(?:[^\s\\/:*?\"<>|`]*[^\s\\/:*?\"<>|`.,;!')\]}\u2019\u201d\u2026])?"
_FOLDER = rf"(?:(?:[A-Za-z]:\\|\\\\(?=\w))(?:{_NAME}+\\)*{_LAST}|(?:[A-Za-z]:/|~/|/(?:Users|Volumes)/)(?:{_NAME}+/)*{_LAST})"
_SPAN = re.compile(r"(?P<code>`)(?P<c>[^`]+)`"
                   r"|(?P<bold>\*\*|(?<!\w)__)(?=\S)(?P<b>.+?)(?<=\S)(?P=bold)(?!\*(?!\*)|(?<=_)\w)"
                   r"|(?P<strike>~~)(?=\S)(?P<s>.+?)(?<=\S)~~"
                   r"|(?<![\w*])(?P<star>\*)(?![\s*])(?P<i>.+?)(?<![\s*])\*(?![\w*])"
                   r"|(?<![\w_])(?P<low>_)(?![\s_])(?P<u>.+?)(?<![\s_])_(?![\w_])"
                   rf"|(?<!!)\[(?P<name>[^\[\]]+)\]\((?P<to>{_WEB}|(?:mailto:)?{_MAIL}|{_ROOT}(?:\([^()<>|\"]*\)|[^()<>|\"])*)\)"
                   rf"|\"(?P<quoted>{_ROOT}[^<>|\"]*)\"|(?<![\w@~./\\:-])(?P<folder>{_FOLDER})"
                   rf"|(?<![\w@./-])(?P<web>{_WEB})|(?<![\w.+-])(?P<mail>{_MAIL})")

Edit = Tuple[int, int, str]             # at, how many characters go, what comes in their place


class Span(NamedTuple):
    kind: str
    start: int
    inner: int
    inner_end: int
    end: int
    address: str = ""                   # of a link
    tail: str = ""                      # of a folder: the rest of the line, which may be a part of its name


def units(text: str) -> str:
    """The text with an emoji as two characters, as Qt counts."""
    if text.isascii() or max(text) < "\U00010000":
        return text
    raw = text.encode("utf-16-le", "surrogatepass")
    return "".join(chr(raw[i] | raw[i + 1] << 8) for i in range(0, len(raw), 2))


def spans(line: str, offset: int = 0) -> List[Span]:
    """What is fat, cursive, struck out, code or a link in one line, also within each other."""
    out = []
    for m in _SPAN.finditer(line):
        group = next((g for g in ("name", "web", "mail", "quoted", "folder") if m.group(g)), "")
        if group:
            start, end = m.span(group)
            first, last = m.span() if group == "name" else (start, end)
            out.append(Span("link", offset + first, offset + start, offset + end, offset + last, _address(m.group("to") or m.group(group)),
                            line[end:] if group == "folder" else ""))
            if group == "name":
                out += [s for s in spans(m.group(group), offset + start) if s.kind != "link"]
            continue
        mark = next(filter(None, m.group("code", "bold", "strike", "star", "low")))
        inner = next(g for g in ("c", "b", "s", "i", "u") if m.group(g) is not None)
        out.append(Span(KIND[mark], offset + m.start(), offset + m.start(inner), offset + m.end(inner), offset + m.end()))
        if mark != "`":
            out += spans(m.group(inner), offset + m.start(inner))
    return out


def _address(written: str) -> str:
    """What the browser or the mail program gets."""
    if re.match(r"(?i)https?://|mailto:", written) or is_folder(written):
        return written
    return ("https://" if written[:4].lower() == "www." else "mailto:") + written


def is_folder(address: str) -> bool:
    return bool(re.match(_ROOT, address))


def paths(address: str, tail: str = "") -> List[str]:
    """What a written folder can be, the longest first: with the words behind it, or without the last ones."""
    whole = address + tail
    cuts = [whole[:m.start()] for m in re.finditer(r"\s+|$", whole)][::-1] if tail else [address]
    return list(dict.fromkeys(p for cut in cuts for p in (cut.rstrip(), cut.rstrip(" .,;:!?')]}*_~")) if is_folder(p)))


def link_at(text: str, position: int) -> List[str]:
    """[address, tail] of the link that the character at this position belongs to, or []."""
    offset, line = next(iter(_lines(units(text), position, position)))
    found = next(([s.address, s.tail] for s in spans(line, offset) if s.kind == "link" and s.start <= position < s.end), [])
    return [part.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace") for part in found]


def line_kind(line: str) -> str:
    """heading, task, done, list, number or ""."""
    mark = PREFIX.match(line).group(2) or ""
    if not mark:
        return ""
    if mark[0] == "#":
        return "heading"
    if "[" in mark:
        return "task" if "[ ]" in mark else "done"
    return "number" if mark[0].isdigit() else "list"


def _lines(text: str, start: int, end: int):
    """(offset, line) of every line that start to end touches."""
    at = text.rfind("\n", 0, start) + 1
    while True:
        stop = text.find("\n", at)
        stop = len(text) if stop < 0 else stop
        yield at, text[at:stop]
        at = stop + 1
        if at >= end or at > len(text):
            return


def at(text: str, start: int, end: int) -> List[str]:
    """The kinds that hold for all of start to end, for the buttons."""
    text, found = units(text), None
    for offset, line in _lines(text, start, end):
        a, b = max(start, offset), min(end, offset + len(line))
        if start != end and not text[a:b].strip():
            continue
        kind = line_kind(line)
        here = {s.kind for s in spans(line, offset) if s.start <= a and b <= s.end and not (a == b and a in (s.start, s.end))}
        here.add("task" if kind == "done" else kind)
        found = here if found is None else found & here
    return sorted((found or set()) - {""})


def _word(line: str, i: int) -> Tuple[int, int]:
    a = b = i
    while a > 0 and re.match(r"[\w'\u2019]", line[a - 1]):
        a -= 1
    while b < len(line) and re.match(r"[\w'\u2019]", line[b]):
        b += 1
    return a, b


def toggle(text: str, start: int, end: int, kind: str) -> Tuple[List[Edit], int, int]:
    """A button: (edits, new start, new end). Without a selection fat, cursive and struck out are about the word you are in."""
    text = units(text)
    edits = _toggle_lines(text, start, end, kind) if kind in LINES else _toggle_marks(text, start, end, MARKS[kind])
    edits.sort()
    if kind not in LINES and start == end and edits == [(start, 0, MARKS[kind] * 2)]:
        return edits, start + len(MARKS[kind]), start + len(MARKS[kind])            # between the two, to type
    return edits, _moved(edits, start, True), max(_moved(edits, start, True), _moved(edits, end, start == end))


def _moved(edits: List[Edit], position: int, after: bool) -> int:
    """Where a position goes. after: past what comes in right there."""
    shift = 0
    for where, gone, new in edits:
        if where + gone <= position and (where < position or gone or after):
            shift += len(new) - gone
        elif where < position:
            shift += where + len(new) - position
    return position + shift


def _toggle_marks(text: str, start: int, end: int, mark: str) -> List[Edit]:
    pieces, kind = [], KIND[mark]
    for offset, line in _lines(text, start, end):
        a, b = max(start - offset, 0), min(end - offset, len(line))
        found = [s for s in spans(line, offset) if s.kind == kind]
        if start == end:
            a, b = next(((s.start, s.end) for s in spans(line) if s.kind == "link" and s.start <= a <= s.end), None) or _word(line, a)
            around = [s for s in found if s.start <= start <= s.end]
            if a == b and not around:
                return [(start, 0, mark * 2)]
        else:
            a = max(a, PREFIX.match(line).end())
            while a < b and line[a].isspace():
                a += 1
            while b > a and line[b - 1].isspace():
                b -= 1
            if a >= b:
                continue
        a, b = a + offset, b + offset
        pieces.append((a, b, [s for s in found if s.start <= b and a <= s.end and (s.start < b and a < s.end or start == end)]))
    if not pieces:
        return []
    off = lambda s: [(s.start, s.inner - s.start, ""), (s.inner_end, s.end - s.inner_end, "")]
    if all(any(s.start <= a and b <= s.end for s in found) for a, b, found in pieces):
        return [e for _a, _b, found in pieces for s in found for e in off(s)]
    edits = []
    for a, b, found in pieces:              # what is fat in it already becomes one with the rest
        first, last = min([a, *(s.start for s in found)]), max([b, *(s.end for s in found)])
        gone = {e[0]: e for s in found for e in off(s)}
        opening, closing = gone.pop(first, None), None
        for where in list(gone):
            if where + gone[where][1] == last:
                closing = gone.pop(where)
        edits += [(first, opening[1] if opening else 0, mark), *gone.values(),
                  (closing[0], closing[1], mark) if closing else (last, 0, mark)]
    return edits


def _toggle_lines(text: str, start: int, end: int, kind: str) -> List[Edit]:
    rows = [(offset, line) for offset, line in _lines(text, start, end) if line.strip()] or [next(iter(_lines(text, start, start)))]
    has = [line_kind(line) == kind or kind == "task" and line_kind(line) == "done" for _offset, line in rows]
    edits = []
    for (offset, line), already in zip(rows, has):
        m = PREFIX.match(line)
        if all(has) or not already:
            edits.append((offset + m.end(1), m.end() - m.end(1), "" if all(has) else LINES[kind]))
    return edits


def enter(text: str, position: int) -> Optional[List[Edit]]:
    """Enter in a list goes on with it, on an empty point it ends it. None: an ordinary Enter."""
    text = units(text)
    offset, line = next(iter(_lines(text, position, position)))
    m, kind = PREFIX.match(line), line_kind(line)
    if kind in ("", "heading") or position < offset + m.end():
        return None
    if not line[m.end():].strip():
        return [(offset, len(line), "")]
    mark = m.group(2)
    if kind == "number":
        mark = f"{int(re.match(r'[0-9]+', mark).group()) + 1}{mark.lstrip('0123456789')}"
    elif kind == "done":
        mark = mark.replace("[x]", "[ ]").replace("[X]", "[ ]")
    return [(position, 0, "\n" + m.group(1) + mark)]


def tick(text: str, position: int) -> List[Edit]:
    """A click on a box ticks it, or not any more. Nothing when there is no box there."""
    offset, line = next(iter(_lines(units(text), position, position)))
    if line_kind(line) not in ("task", "done"):
        return []
    box = offset + line.index("[")
    if not box <= position <= box + 2:          # after the box is where you type
        return []
    return [(box + 1, 1, "x" if line_kind(line) == "task" else " ")]

"""
Relink the placed photos of an Affinity (.af, Affinity by Canva 3.x) document
to another image file, without Affinity running.

Affinity has no scripting interface, so a template whose photo is a *linked*
image is prepared here by rewriting the link in a copy of the file. When the
copy is opened, Affinity's Resource Manager shows the new picture as
"Modified"; one click on Update loads it into the layout.

File layout, as far as it matters here (worked out from Affinity 3.3 files;
the format is undocumented):

    0x00  b"\\x00\\xffKA" magic ... b"#Inf"
    0x10  u64 offset of the file table (#FT)
    0x18  u64 offset of the thumbnail block (Thmb)
    ...   b"#Fil" blocks, each followed by b"\\xff\\xff\\xff\\xff". Saves are
          incremental, so most blocks are stale; only those listed in the
          file table are live.
    #FT   file table. At +20 it repeats the thumbnail offset. Then entries:
          u32 id, u8 kind, u64 offset (of b"#Fil"), u64 data size,
          u64 stored size, u32 crc32(data), u8 flags, u32 0x21,
          u32 crc32(stored), [kind 0 only: u16 name length, name].
          Stored == data size means stored raw, else one zstd frame.
    Thmb, Meta (JSON) to the end of the file.

Linked images are recorded (in the main document stream and in small raw
"c/<n>" blocks) as tagged fields with reversed four-letter tags:
b"+nliF" u32 len + path, b"+NFRI" u32 len + file name, b"zslF" u64 file
size, b"mTfM" u64 modification time. Size and time are zeroed so Affinity
sees the link as modified instead of trusting the cached pixels.

A changed block is written as a new block just before the file table (the
way an incremental save does it), its file-table entry pointed at it, and
the file table / thumbnail offsets moved up by the inserted length. Nothing
else in the file moves.
"""

import os
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

try:
    import zstandard
except ImportError:  # reported when relinking a compressed stream
    zstandard = None

MAGIC = b"\x00\xffKA"
BLOCK_TAG = b"#Fil"
BLOCK_END = b"\xff\xff\xff\xff"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

_ENTRY = struct.Struct("<IBQQQIBII")  # without the optional name
# u32 after the flags byte: 0x21 in files from Affinity 3.3.1, 0x22 from
# 3.3.3 - likely a format version, so accept any small value. An entry is
# only taken when its offset lands exactly on a b"#Fil" block anyway.
_ENTRY_MARK_MAX = 0xFF

TAG_PATH = b"+nliF"   # "Filn"  file name (full path) of a linked resource
TAG_NAME = b"+NFRI"   # "IRFN"  display name
TAG_SIZE = b"zslF"    # "Flsz"  file size
TAG_MTIME = b"mTfM"   # "MfTm"  modification time
TAG_REL_PATH = b"+htaP"  # "Path"  path relative to the document's folder


class AffinityFormatError(Exception):
    """The file is not an Affinity document this module understands."""


@dataclass
class _Entry:
    pos: int          # position of the entry in the file table
    kind: int
    offset: int       # position of the block's b"#Fil"
    data_size: int
    stored_size: int
    name: Optional[bytes]

    @property
    def compressed(self) -> bool:
        return self.data_size != self.stored_size


def _file_table(d: bytes):
    if d[:4] != MAGIC:
        raise AffinityFormatError("not an Affinity document")
    ft, thmb = struct.unpack_from("<QQ", d, 0x10)
    if not (0 < ft < thmb <= len(d)) or d[ft:ft + 3] != b"#FT":
        raise AffinityFormatError("file table not found")
    return ft, thmb


def _entries(d: bytes, ft: int, thmb: int) -> List[_Entry]:
    """Live blocks listed in the file table. Entries that only carry an id
    (blocks removed since an earlier save) are skipped by the scan."""
    out = []
    p = ft
    end = thmb - _ENTRY.size
    while p < end:
        eid, kind, off, dsize, ssize, _crc, _flags, mark, _crc2 = _ENTRY.unpack_from(d, p)
        if (kind in (0, 1) and 0 < mark <= _ENTRY_MARK_MAX and off + 4 + ssize <= len(d)
                and d[off:off + 4] == BLOCK_TAG):
            size = _ENTRY.size
            name = None
            if kind == 0:
                (n,) = struct.unpack_from("<H", d, p + size)
                name = d[p + size + 2:p + size + 2 + n]
                size += 2 + n
            out.append(_Entry(p, kind, off, dsize, ssize, name))
            p += size
        else:
            p += 1
    if not out:
        raise AffinityFormatError("file table has no entries")
    return out


def _read_block(d: bytes, e: _Entry) -> bytes:
    stored = d[e.offset + 4:e.offset + 4 + e.stored_size]
    if not e.compressed:
        return stored
    if not stored.startswith(ZSTD_MAGIC):
        return b""  # some other encoding - never holds links in practice
    if zstandard is None:
        raise AffinityFormatError("the zstandard package is not installed (pip install zstandard)")
    return zstandard.ZstdDecompressor().decompressobj().decompress(stored)


def _relink_fields(data: bytes, new_path: str, rel_path: Optional[str] = None) -> Tuple[bytes, int]:
    """Point every linked-resource record in `data` at `new_path` (and its
    path relative to the document at `rel_path`, when given). Returns the
    new data and the number of links changed."""
    path_b = new_path.encode("utf-8")
    rel_b = rel_path.encode("utf-8") if rel_path else None
    name_b = os.path.basename(new_path).encode("utf-8")
    out = bytearray()
    i = 0
    count = 0
    while True:
        j = data.find(TAG_PATH, i)
        if j < 0:
            break
        (n,) = struct.unpack_from("<I", data, j + 5)
        out += data[i:j + 5] + struct.pack("<I", len(path_b)) + path_b
        i = j + 9 + n
        count += 1
        # The document stream follows the path with name, size and time.
        q = data.find(TAG_NAME, i, i + 16)
        if q < 0:
            continue
        (m,) = struct.unpack_from("<I", data, q + 5)
        out += data[i:q + 5] + struct.pack("<I", len(name_b)) + name_b
        i = q + 9 + m
        for tag in (TAG_SIZE, TAG_MTIME):
            q = data.find(tag, i, i + 16)
            if q >= 0:
                out += data[i:q + 4] + struct.pack("<Q", 0)
                i = q + 12
        # ... then the file type and the path relative to the document.
        q = data.find(TAG_REL_PATH, i, i + 64)
        if q >= 0 and rel_b is not None:
            (m,) = struct.unpack_from("<I", data, q + 5)
            out += data[i:q + 5] + struct.pack("<I", len(rel_b)) + rel_b
            i = q + 9 + m
    out += data[i:]
    return bytes(out), count


def linked_paths(path) -> List[str]:
    """Paths of the linked images in the document's main stream."""
    d = Path(path).read_bytes()
    ft, thmb = _file_table(d)
    found = []
    for e in _entries(d, ft, thmb):
        data = _read_block(d, e)
        i = 0
        while (i := data.find(TAG_PATH, i)) >= 0:
            (n,) = struct.unpack_from("<I", data, i + 5)
            p = data[i + 9:i + 9 + n].decode("utf-8", "replace")
            if p not in found:
                found.append(p)
            i += 9 + n
    return found


def relink_document(src, dst, new_image) -> int:
    """Write a copy of the Affinity document `src` to `dst` with every linked
    image pointing at `new_image` (an absolute path). Returns the number of
    link records changed; raises AffinityFormatError when the document has
    no linked image or cannot be read. `dst` is only written on success."""
    new_image = os.path.abspath(str(new_image))
    try:
        rel_path = os.path.relpath(new_image, os.path.dirname(os.path.abspath(str(dst))))
    except ValueError:  # different drive: no relative path
        rel_path = None
    d = bytearray(Path(src).read_bytes())
    ft, thmb = _file_table(d)

    blob = bytearray()
    links = 0
    for e in _entries(d, ft, thmb):
        data = _read_block(d, e)
        if TAG_PATH not in data:
            continue
        new_data, n = _relink_fields(data, new_image, rel_path)
        links += n
        if e.compressed:
            stored = zstandard.ZstdCompressor(level=3, write_content_size=False).compress(new_data)
        else:
            stored = new_data
        new_offset = ft + len(blob)
        blob += BLOCK_TAG + stored + BLOCK_END
        crc_data = zlib.crc32(new_data)
        crc_stored = zlib.crc32(stored)
        struct.pack_into("<QQQI", d, e.pos + 5, new_offset, len(new_data), len(stored), crc_data)
        struct.pack_into("<I", d, e.pos + 38, crc_stored)

    if links == 0:
        raise AffinityFormatError("the document has no linked image to replace")

    delta = len(blob)
    struct.pack_into("<Q", d, 0x10, ft + delta)
    struct.pack_into("<Q", d, 0x18, thmb + delta)
    struct.pack_into("<Q", d, ft + 20, thmb + delta)
    out = bytes(d[:ft]) + bytes(blob) + bytes(d[ft:])

    dst = Path(dst)
    tmp = dst.with_name(dst.name + ".tmp")
    tmp.write_bytes(out)
    os.replace(tmp, dst)
    return links

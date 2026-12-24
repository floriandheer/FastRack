"""Tests for modules/shared_affinity_doc.py (relinking photos in .af files).

Builds a minimal file with the same container layout Affinity 3 writes:
header, #Fil blocks, #FT file table, Thmb and Meta trailer.
"""

from __future__ import annotations

import os
import struct
import sys
import zlib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_affinity_doc as sad  # noqa: E402

zstandard = pytest.importorskip("zstandard")

OLD = r"I:\Photo\_Personal\2026-10-26_Amsterdam_ADE\_export\P1240454.jpg"


def _link_record(path: str, full: bool) -> bytes:
    rec = b"\x02+nliF" + struct.pack("<I", len(path)) + path.encode()
    if full:
        name = path.rsplit("\\", 1)[-1].encode()
        rec += b"\x00+NFRI" + struct.pack("<I", len(name)) + name
        rec += b"\x04zslF" + struct.pack("<Q", 1374811)
        rec += b"\x08mTfM" + struct.pack("<Q", 0x6ADF22EA)
        rel = b"..\\_export\\" + name
        rec += b"+NyTF\x04\x00\x00\x00JPEG2htPR\x01ThtP\x01\x00+htaP" + struct.pack("<I", len(rel)) + rel
    return rec + b"\x00+NyTF\x04\x00\x00\x00JPEG"


def _build(tmp_path: Path, mark: int = 0x21) -> Path:
    doc = b"document-start" * 50 + _link_record(OLD, True) + b"layers" * 50
    raw = b"\x00\xffKS)kniL\x01\x08doML" + struct.pack("<Q", 1) + _link_record(OLD, False)
    other = b"tile" * 100
    blocks = [  # (id, kind, name, data, compress)
        (1, 1, None, doc, True),
        (153, 0, b"c/3", raw, False),
        (224, 0, b"d/cd", other, True),
    ]
    head = bytearray(b"\x00\xffKA\x0c\x00\x00\x00nsrP#Inf" + b"\x00" * 40)
    body = bytearray()
    table = []
    for eid, kind, name, data, compress in blocks:
        stored = zstandard.ZstdCompressor().compress(data) if compress else data
        off = len(head) + len(body)
        body += b"#Fil" + stored + b"\xff\xff\xff\xff"
        ent = struct.pack("<IBQQQIBII", eid, kind, off, len(data), len(stored),
                          zlib.crc32(data), 2 if compress else 0, mark, zlib.crc32(stored))
        if kind == 0:
            ent += struct.pack("<H", len(name)) + name
        table.append(ent)
    ft = len(head) + len(body)
    ft_head = b"#FT4" + b"\x00" * 8 + b"\xbc\x99\xe0\x6a" + b"\x00" * 4
    ft_blob = ft_head + b"\x00" * 8 + b"\x00" * 16 + struct.pack("<Q", len(table)) \
        + b"\x88\x00\x00\x00\x02" + b"".join(table)
    thmb = ft + len(ft_blob)
    struct.pack_into("<Q", ft_blob := bytearray(ft_blob), 20, thmb)
    struct.pack_into("<QQ", head, 0x10, ft, thmb)
    tail = b"\xff\xff\xff\xffThmb" + b"\x89PNG" * 10 + b"\xff\xff\xff\xffMeta{}"
    path = tmp_path / "template.af"
    path.write_bytes(bytes(head) + bytes(body) + bytes(ft_blob) + tail)
    return path


def _check_consistent(path: Path):
    """Every live block's offset, sizes and CRCs match what is on disk."""
    d = path.read_bytes()
    ft, thmb = sad._file_table(d)
    assert d[thmb:thmb + 8] == b"\xff\xff\xff\xffThmb"
    assert struct.unpack_from("<Q", d, ft + 20)[0] == thmb
    for e in sad._entries(d, ft, thmb):
        stored = d[e.offset + 4:e.offset + 4 + e.stored_size]
        _, _, _, _, _, crc, _, _, crc2 = sad._ENTRY.unpack_from(d, e.pos)
        assert zlib.crc32(stored) == crc2
        assert zlib.crc32(sad._read_block(d, e)) == crc
        assert d[e.offset + 4 + e.stored_size:e.offset + 8 + e.stored_size] == b"\xff\xff\xff\xff"


@pytest.mark.parametrize("mark", [0x21, 0x22])  # Affinity 3.3.1 / 3.3.3
def test_relink_points_every_link_at_new_picture(tmp_path, mark):
    src = _build(tmp_path, mark)
    new = tmp_path / "project" / "_export" / "DSC_0060.jpg"
    (tmp_path / "project" / "_aff").mkdir(parents=True)
    dst = tmp_path / "project" / "_aff" / "DSC_0060.af"

    assert sad.linked_paths(src) == [OLD]
    assert sad.relink_document(src, dst, new) == 2  # document stream + raw block

    assert sad.linked_paths(dst) == [str(new)]
    _check_consistent(dst)
    d = dst.read_bytes()
    ft, thmb = sad._file_table(d)
    doc = next(sad._read_block(d, e) for e in sad._entries(d, ft, thmb) if e.kind == 1)
    assert b"+NFRI\x0c\x00\x00\x00DSC_0060.jpg" in doc
    rel = os.path.join("..", "_export", "DSC_0060.jpg").encode()
    assert b"+htaP" + struct.pack("<I", len(rel)) + rel in doc
    i = doc.find(b"zslF")
    assert struct.unpack_from("<Q", doc, i + 4)[0] == 0  # size/time zeroed -> "Modified"
    i = doc.find(b"mTfM")
    assert struct.unpack_from("<Q", doc, i + 4)[0] == 0
    assert src.read_bytes() != d  # source untouched, copy changed
    assert sad.linked_paths(src) == [OLD]


def test_relink_twice_still_consistent(tmp_path):
    src = _build(tmp_path)
    a, b = tmp_path / "a.af", tmp_path / "b.af"
    sad.relink_document(src, a, tmp_path / "one.jpg")
    sad.relink_document(a, b, tmp_path / "a much longer folder name" / "two.jpg")
    _check_consistent(b)
    assert sad.linked_paths(b) == [str(tmp_path / "a much longer folder name" / "two.jpg")]


def test_no_links_and_not_affinity(tmp_path):
    bad = tmp_path / "x.af"
    bad.write_bytes(b"not an affinity file" * 10)
    with pytest.raises(sad.AffinityFormatError):
        sad.relink_document(bad, tmp_path / "y.af", tmp_path / "p.jpg")
    assert not (tmp_path / "y.af").exists()

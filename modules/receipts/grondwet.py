"""
De volledige Belgische Grondwet (gecoördineerde tekst van 17 februari 1994),
in het Nederlands, als één heel lange bon. Reken op zo'n 14 meter papier.

Tekst: geconsolideerde versie uit de Justel-databank (ejustice.just.fgov.be),
zonder de wijzigingsverwijzingen. Officiële wetteksten zijn vrij van
auteursrecht (art. XI.172 WER).
"""

import re
from datetime import datetime
from typing import List

import shared_receipt_printer as rp
from shared_receipt_printer import BIG, TALL, Line

from receipts import DATA_DIR

NAME = "De Grondwet"
ICON = "📜"
DESCRIPTION = "De volledige Belgische Grondwet, alle artikels, in het Nederlands"
REROLL = False

_TEXT = DATA_DIR / "grondwet_nl.txt"
_TITEL = re.compile(r"^TITEL [IVX]+(bis)?\.")
_SECTION = re.compile(r"^(HOOFDSTUK|Afdeling|Onderafdeling) ")
_ARTICLE = re.compile(r"^((?:Art\.|Artikel) [0-9IVX]+(?:bis|ter|quater)?\.)\s*(.*)$")


def _heading(lines: List[Line], text: str, columns: int, **style) -> None:
    """'TITEL II. - DE BELGEN EN HUN RECHTEN.' -> 'TITEL II.' over the name."""
    label, _, rest = text.partition(" - ")
    rp._blank(lines)
    rp._add(lines, label, columns, center=True, **style)
    if rest:
        rp._add(lines, rest.rstrip("."), columns, center=True, bold=True)


def build(columns: int = rp.DEFAULT_COLUMNS) -> rp.Receipt:
    text = _TEXT.read_text(encoding="utf-8")
    lines: List[Line] = []
    rp._add(lines, "DE", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "GRONDWET", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "Koninkrijk België", columns, center=True)
    rp._add(lines, "Gecoördineerde tekst van 17 februari 1994", columns, center=True)
    lines.append(Line("=" * columns))

    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        if _TITEL.match(raw):
            if lines[-1].text != "=" * columns:  # not right under the cover
                lines.append(Line(""))
                lines.append(Line("=" * columns))
            _heading(lines, raw, columns, bold=True, size=TALL)
            lines.append(Line("=" * columns))
            continue
        if _SECTION.match(raw):
            _heading(lines, raw, columns, bold=True)
            lines.append(Line("-" * columns))
            continue
        art = _ARTICLE.match(raw)
        if art:
            rp._blank(lines)
            rp._add(lines, art.group(1), columns, bold=True)
            if art.group(2):
                rp._add(lines, rp.printable(art.group(2)), columns)
            continue
        # A further paragraph of the same article, indented like a new "lid".
        rp._add(lines, rp.printable(raw), columns, first="  ")

    lines.append(Line(""))
    lines.append(Line("=" * columns))
    rp._add(lines, "EINDE", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "Eendracht maakt macht.", columns, center=True)
    lines.append(Line(""))
    rp._add(lines, f"Afgedrukt op {datetime.now():%d-%m-%Y om %H:%M}", columns, center=True)
    return rp.Receipt("Grondwet", lines)

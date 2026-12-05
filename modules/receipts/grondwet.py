"""
De Belgische Grondwet (gecoördineerde tekst van 17 februari 1994) in het
Nederlands, ingekort tot de essentie: de staatsstructuur, de grondrechten,
wie welke macht heeft, en de kleuren, het wapen en de hoofdstad. Elk
gekozen artikel staat er volledig en woordelijk op, onder zijn eigen titel
en hoofdstuk. Ongeveer een meter bon.

Wil je toch de hele Grondwet (~17 m), zet ESSENTIALS_ONLY op False.

Tekst: geconsolideerde versie uit de Justel-databank (ejustice.just.fgov.be),
zonder de wijzigingsverwijzingen. Officiële wetteksten zijn vrij van
auteursrecht (art. XI.172 WER).
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Set

import shared_receipt_printer as rp
from shared_receipt_printer import BIG, TALL, Line

from receipts import DATA_DIR

NAME = "De Grondwet"
ICON = "📜"
DESCRIPTION = "De essentie van de Belgische Grondwet, in het Nederlands"
REROLL = False

ESSENTIALS_ONLY = True

# De essentie, per titel (artikelnummers):
ESSENTIALS: Set[str] = {
    # I - federale staat, gemeenschappen, gewesten
    "1", "2", "3",
    # Ibis - duurzaamheid en dierenwelzijn
    "7bis",
    # II - de Belgen en hun rechten
    "10", "11", "12", "13", "14", "14bis", "15", "16", "17", "19", "20",
    "22", "25", "26", "27", "28", "30", "32",
    # III - de machten
    "33", "36", "37", "40", "42", "61", "88", "99", "105", "106", "144", "159",
    # V en VII - financiën, algemene bepalingen
    "172", "187", "190", "193", "194",
}

_TEXT = DATA_DIR / "grondwet_nl.txt"
_TITEL = re.compile(r"^TITEL [IVX]+(bis)?\.")
_SECTION = re.compile(r"^(HOOFDSTUK|Afdeling|Onderafdeling) ")
_ARTICLE = re.compile(r"^((?:Art\.|Artikel) ([0-9IVX]+(?:bis|ter|quater)?)\.)\s*(.*)$")
_LEVEL = {"HOOFDSTUK": 1, "Afdeling": 2, "Onderafdeling": 3}


@dataclass
class Block:
    kind: str                      # "titel", "section" or "article"
    label: str                     # heading text, or "Art. 12."
    number: str = ""               # article number, e.g. "14bis"
    paragraphs: List[str] = field(default_factory=list)


def _parse(text: str) -> List[Block]:
    blocks: List[Block] = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        if _TITEL.match(raw):
            blocks.append(Block("titel", raw))
        elif _SECTION.match(raw):
            blocks.append(Block("section", raw))
        else:
            art = _ARTICLE.match(raw)
            if art:
                blocks.append(Block("article", art.group(1), art.group(2),
                                    [art.group(3)] if art.group(3) else []))
            elif blocks and blocks[-1].kind == "article":
                blocks[-1].paragraphs.append(raw)
    return blocks


def _select(blocks: List[Block], keep: Optional[Set[str]]) -> List[Block]:
    """Only the kept articles, each under the titel/hoofdstuk/afdeling it
    belongs to; a heading is printed only if something under it is."""
    if keep is None:
        return blocks
    out: List[Block] = []
    pending = {}  # heading level -> heading not printed yet
    for block in blocks:
        if block.kind == "titel":
            pending = {0: block}
        elif block.kind == "section":
            level = _LEVEL[block.label.split()[0]]
            pending = {k: v for k, v in pending.items() if k < level}
            pending[level] = block
        elif block.number in keep:
            out.extend(pending[k] for k in sorted(pending))
            pending = {}
            out.append(block)
    return out


def _heading(lines: List[Line], text: str, columns: int, **style) -> None:
    """'TITEL II. - DE BELGEN EN HUN RECHTEN.' -> 'TITEL II.' over the name."""
    label, _, rest = text.partition(" - ")
    rp._blank(lines)
    rp._add(lines, label, columns, center=True, **style)
    if rest:
        rp._add(lines, rest.rstrip("."), columns, center=True, bold=True)


def build(columns: int = rp.DEFAULT_COLUMNS) -> rp.Receipt:
    blocks = _select(_parse(_TEXT.read_text(encoding="utf-8")),
                     ESSENTIALS if ESSENTIALS_ONLY else None)

    lines: List[Line] = []
    rp._add(lines, "DE", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "GRONDWET", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "Koninkrijk België", columns, center=True)
    rp._add(lines, "Gecoördineerde tekst van 17 februari 1994", columns, center=True)
    lines.append(Line("=" * columns))

    for block in blocks:
        if block.kind == "titel":
            if lines[-1].text != "=" * columns:  # not right under the cover
                lines.append(Line(""))
                lines.append(Line("=" * columns))
            _heading(lines, block.label, columns, bold=True, size=TALL)
            lines.append(Line("=" * columns))
        elif block.kind == "section":
            _heading(lines, block.label, columns, bold=True)
            lines.append(Line("-" * columns))
        else:
            rp._blank(lines)
            rp._add(lines, block.label, columns, bold=True)
            for n, para in enumerate(block.paragraphs):
                # Further paragraphs ("leden") are indented.
                rp._add(lines, rp.printable(para), columns, first="  " if n else "")

    lines.append(Line(""))
    lines.append(Line("=" * columns))
    rp._add(lines, "EINDE", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "Eendracht maakt macht.", columns, center=True)
    lines.append(Line(""))
    rp._add(lines, f"Afgedrukt op {datetime.now():%d-%m-%Y om %H:%M}", columns, center=True)
    return rp.Receipt("Grondwet", lines)

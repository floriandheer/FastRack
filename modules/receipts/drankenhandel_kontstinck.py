"""
Kasticket van Drankenhandel Bontinck in Zele (Elststraat 33): twee flessen
Dame Jeanne, een Brut d'Anvers en een Brut Royal Bourbon. Ticketnummer,
bediende en betaalwijze verschillen per afdruk. Puur voor de fun: onderaan
staat dat het geen geldig BTW-kasticket is, en er staat bewust geen
BTW-nummer op.

Prijzen: Belgian Beer Heaven, december 2026 (Brut d'Anvers 15,46,
Brut Royal Bourbon 16,79, per fles van 75cl, BTW incl.).
"""

import random
from datetime import datetime
from typing import List, Optional, Tuple

import shared_receipt_printer as rp
from shared_receipt_printer import BIG, Line

NAME = "Drankenhandel Kontstinck"
ICON = "🍾"
DESCRIPTION = "Prank Kasticket van Kontstinck in Zele: 2 flessen Dame Jeanne"
REROLL = True

# (naam, aantal, prijs per stuk incl. 21% BTW)
_ARTIKELS: List[Tuple[str, int, float]] = [
    ("Dame Jeanne Brut d'Anvers 75cl", 1, 15.46),
    ("Dame Jeanne Brut Royal Bourbon 75cl", 1, 16.79),
]
_BTW = 21
# Teruggebracht leeggoed (geen BTW): (naam, aantal, statiegeld per stuk)
_LEEGGOED: List[Tuple[str, int, float]] = [
    ("Leeggoed terug: bakken", 7, 1.50),
    ("Leeggoed terug: flesjes", 183, 0.10),
]
_BEDIENDEN = ["UW MAMA"]


def _eur(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _row(lines: List[Line], left: str, right: str, columns: int, **style) -> None:
    """Left text, right-aligned amount; long names wrap above the price."""
    width = rp.line_width(columns, style.get("size", rp.NORMAL))
    room = width - len(right) - 1
    if len(left) > room:
        rp._add(lines, left, columns, **style)
        lines.append(Line(right.rjust(width), **style))
    else:
        lines.append(Line(f"{left:<{room}} {right}", **style))


def build(columns: int = rp.DEFAULT_COLUMNS, seed: Optional[int] = None) -> rp.Receipt:
    rnd = random.Random(seed)
    now = datetime.now()
    lines: List[Line] = []

    rp._add(lines, "KONTSTINCK", columns, bold=True, size=BIG, center=True)
    rp._add(lines, "DRANKENHANDEL", columns, bold=True, center=True)
    rp._add(lines, "Elststraat 33", columns, center=True)
    rp._add(lines, "9240 Zele", columns, center=True)
    rp._add(lines, "Tel. 052 45 86 60", columns, center=True)
    lines.append(Line("=" * columns))

    lines.append(Line(f"Ticket {rnd.randint(10000, 99999)}  Kassa 1  {now:%d/%m/%Y %H:%M}"))
    lines.append(Line(f"U werd geholpen door: {rnd.choice(_BEDIENDEN)}"))
    lines.append(Line("-" * columns))

    totaal = 0.0
    for naam, aantal, prijs in _ARTIKELS:
        bedrag = round(aantal * prijs, 2)
        _row(lines, naam, f"{_eur(bedrag)} A", columns)
        if aantal > 1:
            lines.append(Line(f"   {aantal} x {_eur(prijs)}"))
        totaal += bedrag

    # Teruggebracht leeggoed gaat van het totaal af.
    lines.append(Line(""))
    for naam, aantal, statiegeld in _LEEGGOED:
        bedrag = round(aantal * statiegeld, 2)
        _row(lines, naam, f"-{_eur(bedrag)} C", columns)
        lines.append(Line(f"   {aantal} x {_eur(statiegeld)}"))
        totaal -= bedrag
    totaal = round(totaal, 2)

    lines.append(Line("-" * columns))
    _row(lines, "TOTAAL", f"EUR {_eur(totaal)}", columns, bold=True, size=BIG)
    lines.append(Line("-" * columns))

    if totaal <= 0:
        # Meer leeggoed terug dan gekocht: de winkel betaalt het verschil.
        _row(lines, "Contant terugbetaald", _eur(-totaal), columns)
    elif rnd.random() < 0.65:
        _row(lines, "Bancontact", _eur(totaal), columns)
        rp._add(lines, f"Kaart **** **** **** {rnd.randint(1000, 9999)}", columns)
        rp._add(lines, f"Autorisatie {rnd.randint(100000, 999999)}  -  AKKOORD", columns)
    else:
        contant = float(rnd.choice([40, 50]))
        _row(lines, "Contant", _eur(contant), columns)
        _row(lines, "Terug", _eur(contant - totaal), columns)


    lines.append(Line("=" * columns))
    rp._add(lines, "Bedankt en tot ziens!", columns, bold=True, center=True)
    rp._add(lines, "Santé!", columns, center=True)
    rp._add(lines, "Ur momma gé", columns, center=True)
    lines.append(Line(""))
    rp._add(lines, "*** Dit is een geldig BTW-kasticket ***", columns, center=True)
    rp._add(lines, "* Als je naam niet Sander is", columns, center=True)
    lines.append(Line(""))
    rp._add(lines, "Proficiat met je 30ste verjaardag makker!", columns, center=True)
    return rp.Receipt("Drankenhandel Bontinck", lines)

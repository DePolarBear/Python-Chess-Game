"""
vyrob_knihu.py - vyrobí knihu otvorení kniha.bin (formát Polyglot) a súbor
otvorenia.json s názvami otvorení.

Zdroj: databáza pomenovaných otvorení Lichess
https://github.com/lichess-org/chess-openings (CC0 - voľné dielo, dá sa použiť na čokoľvek).

Každé pomenované otvorenie je postupnosť ťahov (napr. "Sicilian Defense: Najdorf Variation").
Ťah v knihe dostane váhu podľa toho, v koľkých pomenovaných otvoreniach sa vyskytuje.
Hlavné línie ako 1.e4 alebo 1.d4 majú stovky variantov, čudné ťahy len pár,
takže bot bude hrať hlavne bežné otvorenia.

Potrebuje knižnicu python-chess:  python -m pip install chess
Spustenie:
    python vyrob_knihu.py              stiahne dáta z GitHubu
    python vyrob_knihu.py priecinok    použije už stiahnuté súbory a.tsv ... e.tsv
"""

import json
import os
import struct
import sys
import urllib.request

import chess
import chess.polyglot

PRIECINOK = os.path.dirname(os.path.abspath(__file__))
URL = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"


def nacitaj_otvorenia(priecinok=None):
    """Vráti zoznam (eco, nazov, tahy_v_pgn) zo súborov a.tsv ... e.tsv."""
    otvorenia = []
    for pismeno in "abcde":
        if priecinok:
            with open(os.path.join(priecinok, pismeno + ".tsv"), encoding="utf-8") as subor:
                text = subor.read()
        else:
            print(f"Sťahujem {URL.format(pismeno)}")
            with urllib.request.urlopen(URL.format(pismeno), timeout=30) as odpoved:
                text = odpoved.read().decode("utf-8")
        for riadok in text.splitlines()[1:]:           # prvý riadok je hlavička
            if riadok.strip():
                eco, nazov, pgn = riadok.split("\t")
                otvorenia.append((eco, nazov, pgn))
    return otvorenia


def polyglot_tah(board, move):
    """Zakóduje ťah do 16 bitov tak, ako to chce formát Polyglot:
    bity 0-5 cieľové políčko, 6-11 východzie políčko, 12-14 premena.
    Rošáda sa v Polyglote zapisuje ako "kráľ ide na políčko svojej veže"."""
    ciel = move.to_square
    if board.is_castling(move):
        rad = chess.square_rank(move.from_square)
        if board.is_kingside_castling(move):
            ciel = chess.square(7, rad)
        else:
            ciel = chess.square(0, rad)
    premena = 0
    if move.promotion:
        premena = move.promotion - 1                   # kôň=1, strelec=2, veža=3, dáma=4
    return ciel | (move.from_square << 6) | (premena << 12)


def kluc_nazvu(board):
    """Rozloženie figúrok + kto je na ťahu + rošády (bez en passant, aby sedeli aj transpozície)."""
    return " ".join(board.fen().split()[:3])


def main():
    priecinok = sys.argv[1] if len(sys.argv) > 1 else None
    otvorenia = nacitaj_otvorenia(priecinok)
    print(f"Načítaných {len(otvorenia)} pomenovaných otvorení.")

    pocty = {}          # (kľúč pozície, ťah) -> v koľkých otvoreniach sa ťah hrá
    nazvy = {}          # pozícia -> názov otvorenia
    for eco, nazov, pgn in otvorenia:
        board = chess.Board()
        for slovo in pgn.split():
            if slovo.endswith("."):
                continue                               # čísla ťahov "1." "2." preskočíme
            move = board.parse_san(slovo)
            kluc = (chess.polyglot.zobrist_hash(board), polyglot_tah(board, move))
            pocty[kluc] = pocty.get(kluc, 0) + 1
            board.push(move)
        nazvy[kluc_nazvu(board)] = f"{eco} {nazov}"

    # Polyglot chce záznamy zoradené podľa kľúča pozície; každý záznam má 16 bajtov
    cesta_knihy = os.path.join(PRIECINOK, "kniha.bin")
    with open(cesta_knihy, "wb") as subor:
        for (kluc, tah), pocet in sorted(pocty.items()):
            subor.write(struct.pack(">QHHI", kluc, tah, min(pocet, 65535), 0))
    print(f"Uložená kniha {cesta_knihy}: {len(pocty)} ťahov.")

    cesta_nazvov = os.path.join(PRIECINOK, "otvorenia.json")
    with open(cesta_nazvov, "w", encoding="utf-8") as subor:
        json.dump(nazvy, subor, ensure_ascii=False, indent=0, sort_keys=True)
    print(f"Uložené názvy {cesta_nazvov}: {len(nazvy)} pozícií.")


if __name__ == "__main__":
    main()

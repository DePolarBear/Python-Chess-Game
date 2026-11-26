"""
databaza.py - ťahy z databáz namiesto premýšľania.

1) KNIHA OTVORENÍ (súbor kniha.bin vo formáte Polyglot): pre známe pozície zo začiatku
   partie obsahuje ťahy a ich váhu (ako často sa hrajú). Číta ju knižnica python-chess
   (python -m pip install chess). Knihu vyrába vyrob_knihu.py z databázy pomenovaných
   otvorení Lichess. Namiesto nej môžeš dať aj inú knihu .bin stiahnutú z internetu.

2) DATABÁZA KONCOVIEK (Syzygy tablebázy) na serveri Lichess: pre pozície s najviac
   7 figúrkami (aj s kráľmi) presne vie, kto vyhrá a ktorý ťah je najlepší.
   Treba internet, účet netreba.

Ak niečo chýba (python-chess, súbor alebo internet), funkcie vrátia None
a bot jednoducho premýšľa sám (minimax).
"""

import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request

from pravidla import na_fen, vsetky_tahy

try:
    import chess
    import chess.polyglot
except ImportError:
    chess = None            # python-chess nie je nainštalovaný - kniha otvorení nebude fungovať

PRIECINOK = os.path.dirname(os.path.abspath(__file__))
CESTA_KNIHY = os.path.join(PRIECINOK, "kniha.bin")
CESTA_NAZVOV = os.path.join(PRIECINOK, "otvorenia.json")
# oficiálna adresa podľa dokumentácie Lichess; tá druhá je staršia, skúsi sa, keby prvá nešla
TABLEBAZA_ADRESY = ["https://tablebase.lichess.org/standard", "https://tablebase.lichess.ovh/standard"]
MAX_FIGUROK = 7             # tablebázy na Lichess majú všetky pozície do 7 figúrok
MIN_PODIEL = 0.05           # ťahy z knihy s váhou pod 5 % najčastejšieho ťahu vynecháme

# výsledok pozície z pohľadu hráča na ťahu (v našej hre nie je pravidlo 50 ťahov,
# preto "cursed-win" je pre nás výhra a "blessed-loss" prehra)
VYSLEDKY = {
    "win": "výhra", "syzygy-win": "výhra", "maybe-win": "výhra", "cursed-win": "výhra",
    "draw": "remíza",
    "loss": "prehra", "syzygy-loss": "prehra", "maybe-loss": "prehra", "blessed-loss": "prehra",
}


def uci_na_tah(uci):
    """"e2e4" -> (6, 4, 4, 4). Riadok 0 je 8. rad, preto 8 - číslo radu."""
    fs = "abcdefgh".index(uci[0])
    fr = 8 - int(uci[1])
    cs = "abcdefgh".index(uci[2])
    cr = 8 - int(uci[3])
    return (fr, fs, cr, cs)


def tah_na_uci(tah):
    fr, fs, cr, cs = tah
    return "abcdefgh"[fs] + str(8 - fr) + "abcdefgh"[cs] + str(8 - cr)


# ---------------------------------------------------------------------------
# Kniha otvorení
# ---------------------------------------------------------------------------

def kniha_dostupna():
    return chess is not None and os.path.exists(CESTA_KNIHY)


def tah_z_knihy(stav, nahoda=random):
    """Náhodný ťah z knihy (častejšie ťahy majú väčšiu šancu). None = pozícia nie je v knihe."""
    if not kniha_dostupna():
        return None
    board = chess.Board(na_fen(stav))
    with chess.polyglot.open_reader(CESTA_KNIHY) as kniha:
        zaznamy = list(kniha.find_all(board))
    if not zaznamy:
        return None

    najvacsia = max(z.weight for z in zaznamy)
    dobre = [z for z in zaznamy if z.weight >= najvacsia * MIN_PODIEL]
    vahy = [max(z.weight, 1) for z in dobre]
    zaznam = nahoda.choices(dobre, weights=vahy)[0]

    tah = uci_na_tah(zaznam.move.uci())
    if tah in vsetky_tahy(stav):           # pre istotu over, že ťah je naozaj legálny
        return tah
    return None


_nazvy = None


def nazov_otvorenia(stav):
    """Názov otvorenia, ak je pozícia pomenovaná (napr. "B90 Sicilian Defense: Najdorf Variation")."""
    global _nazvy
    if _nazvy is None:
        _nazvy = {}
        if os.path.exists(CESTA_NAZVOV):
            with open(CESTA_NAZVOV, encoding="utf-8") as subor:
                _nazvy = json.load(subor)
    kluc = " ".join(na_fen(stav).split()[:3])     # figúrky, kto je na ťahu, rošády
    return _nazvy.get(kluc)


# ---------------------------------------------------------------------------
# Databáza koncoviek (Lichess)
# ---------------------------------------------------------------------------

_pamat = {}             # už stiahnuté odpovede (pozícia -> odpoveď), aby sme sa nepýtali dvakrát
_offline_do = 0.0       # keď nejde internet, chvíľu sa nepýtame, nech bot zbytočne nečaká


def pocet_figurok(doska):
    return sum(1 for riadok in doska for f in riadok if f != ".")


def opytaj_sa_lichess(fen):
    """Pošle pozíciu na Lichess a vráti odpoveď (slovník) alebo None."""
    global _offline_do
    if fen in _pamat:
        return _pamat[fen]
    if time.time() < _offline_do:
        return None

    for adresa in TABLEBAZA_ADRESY:
        url = adresa + "?" + urllib.parse.urlencode({"fen": fen})
        poziadavka = urllib.request.Request(url, headers={
            "User-Agent": "Python-Chess-Game (github.com/DePolarBear/Python-Chess-Game)",
        })
        try:
            with urllib.request.urlopen(poziadavka, timeout=5) as odpoved:
                data = json.load(odpoved)
            break                                # podarilo sa
        except urllib.error.HTTPError as chyba:
            if chyba.code == 429:                # príliš veľa požiadaviek - chvíľu počkaj
                _offline_do = time.time() + 60
            return None                          # server odpovedal, ale pozíciu nemá
        except Exception:
            continue                             # adresa nejde, skús ďalšiu
    else:
        _offline_do = time.time() + 60           # nejde ani jedna - minútu to neskúšaj
        return None

    _pamat[fen] = data
    return data


def tah_z_tablebazy(stav, info=None):
    """Najlepší ťah podľa databázy koncoviek. None = veľa figúrok alebo nejde internet.
    Do `info` zapíše výsledok pozície ("výhra", "remíza", "prehra") z pohľadu hráča na ťahu."""
    if pocet_figurok(stav.doska) > MAX_FIGUROK:
        return None
    if stav.rosady:
        return None                          # pozície s možnosťou rošády v tablebázach nie sú
    data = opytaj_sa_lichess(na_fen(stav))
    if data is None:
        return None

    legalne = vsetky_tahy(stav)
    for m in data.get("moves", []):          # Lichess posiela ťahy od najlepšieho
        if m.get("category") == "unknown":
            return None
        uci = m["uci"]
        if len(uci) == 5 and uci[4] != "q":
            continue                         # premieňame len na dámu, iné premeny nevieme zahrať
        tah = uci_na_tah(uci)
        if tah in legalne:
            if info is not None:
                info["vysledok"] = VYSLEDKY.get(data.get("category"), "?")
            return tah
    return None

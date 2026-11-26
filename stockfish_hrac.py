"""
stockfish_hrac.py - Stockfish ako súper.

Stockfish je najsilnejší voľne dostupný šachový engine. Je to samostatný program,
s ktorým sa rozprávame protokolom UCI cez knižnicu python-chess (python -m pip install chess).

Inštalácia: stiahni Stockfish zo https://stockfishchess.org/download/
(pre Windows .zip) a rozbaľ ho do priečinka s hrou. Program si .exe nájde sám,
aj v podpriečinkoch (hľadá aj v PATH).

Sila sa nastavuje cez UCI_LimitStrength + UCI_Elo. Najnižšie Elo je 1320,
najvyššie okolo 3190 (presný rozsah zistíme priamo od Stockfishu).
"""

import glob
import os
import shutil
import sys
import threading

from pravidla import na_fen
from databaza import uci_na_tah

try:
    import chess
    import chess.engine
except ImportError:
    chess = None

PRIECINOK = os.path.dirname(os.path.abspath(__file__))
NIE_SU_PROGRAMY = (".py", ".md", ".txt", ".json", ".zip", ".tar", ".nnue", ".h", ".cpp", ".pdf")


def najdi_stockfish():
    """Cesta k programu Stockfish alebo None."""
    # hľadá v celom priečinku hry, aj v podpriečinkoch (napr. stockfish/ alebo
    # stockfish-windows-x86-64-avx2/stockfish/, podľa toho, ako sa .zip rozbalil)
    kandidati = glob.glob(os.path.join(PRIECINOK, "**", "stockfish*"), recursive=True)
    for cesta in sorted(kandidati, key=len):
        if not os.path.isfile(cesta) or cesta.lower().endswith(NIE_SU_PROGRAMY):
            continue
        if sys.platform.startswith("win"):
            if cesta.lower().endswith(".exe"):
                return cesta
        elif os.access(cesta, os.X_OK):
            return cesta
    for meno in ("stockfish", "/usr/games/stockfish"):
        cesta = shutil.which(meno)
        if cesta:
            return cesta
    return None


class Stockfish:
    def __init__(self, cesta=None):
        if chess is None:
            raise RuntimeError("Chýba knižnica python-chess (python -m pip install chess).")
        cesta = cesta or najdi_stockfish()
        if cesta is None:
            raise RuntimeError("Stockfish som nenašiel. Stiahni ho zo stockfishchess.org a rozbaľ do priečinka stockfish/.")
        self.cesta = cesta
        self.engine = chess.engine.SimpleEngine.popen_uci(cesta)
        moznost = self.engine.options["UCI_Elo"]
        self.min_elo = moznost.min
        self.max_elo = moznost.max
        self.zamok = threading.Lock()        # aby sa Stockfishu naraz nepýtali dve vlákna
        self.elo = None
        self.nastav_elo(self.min_elo)

    def nastav_elo(self, elo):
        elo = max(self.min_elo, min(self.max_elo, int(elo)))
        if elo != self.elo:
            with self.zamok:
                self.engine.configure({"UCI_LimitStrength": True, "UCI_Elo": elo})
            self.elo = elo
        return elo

    def tah(self, stav, cas=0.3):
        """Ťah Stockfishu v našom formáte (riadok, stĺpec, riadok, stĺpec)."""
        board = chess.Board(na_fen(stav))
        with self.zamok:
            vysledok = self.engine.play(board, chess.engine.Limit(time=cas))
        # naša hra pozná len premenu na dámu, ak by Stockfish premenil na inú figúrku, bude to dáma
        return uci_na_tah(vysledok.move.uci()[:4])

    def zavri(self):
        try:
            self.engine.quit()
        except Exception:
            pass


def spusti_stockfish():
    """Spustí Stockfish, alebo vráti None a vypíše prečo to nejde."""
    try:
        return Stockfish()
    except Exception as chyba:
        print("Stockfish nie je k dispozícii:", chyba)
        return None

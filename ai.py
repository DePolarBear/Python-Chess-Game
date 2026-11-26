"""
ai.py - počítačový súper.

Dve časti:
1) HODNOTENIE pozície - jedno číslo, ako dobre na tom je biely.
   Je to súčet hodnôt figúrok na doske: každá figúrka má hodnotu (materiál)
   plus bonus/postih podľa políčka, na ktorom stojí (tabuľka políčok).
   Čierne figúrky sa odčítajú. Tieto čísla sú "váhy":
   - ručné váhy: nastavil ich človek (klasické hodnoty zo šachovej teórie)
   - naučené váhy: našiel ich tréning (trening.py) a sú uložené vo vahy.json

2) HĽADANIE - minimax s alfa-beta orezávaním. Bot skúša ťahy niekoľko
   polťahov dopredu, predpokladá, že súper odpovie najlepšie, ako vie,
   a vyberie ťah, po ktorom mu vyjde najlepšie hodnotenie.
"""

import json
import os
import time

from pravidla import vsetky_tahy, urob_tah, je_sach

TYPY = "pnbrqk"            # pešiak, kôň, strelec, veža, dáma, kráľ
MAT = 1_000_000            # skóre za mat (oveľa viac ako akýkoľvek materiál)
NEKONECNO = 10 * MAT
MAX_BRANIA = 6             # ako hlboko sa ešte dopočítavajú výmeny na konci hľadania

# Hodnoty na zoraďovanie ťahov (najprv skúšame branie veľkých figúrok malými).
PORADIE_HODNOTA = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9, "k": 0}


# ---------------------------------------------------------------------------
# Váhy
# ---------------------------------------------------------------------------

def rucne_vahy():
    """Klasické ručné hodnoty v centipešiakoch (100 = jeden pešiak).
    Tabuľky sú zo "Simplified Evaluation Function" (Tomasz Michniewski,
    chessprogramming.org). Riadok 0 je hore, z pohľadu bieleho."""
    material = {"p": 100, "n": 320, "b": 330, "r": 500, "q": 900}
    tabulky = {
        "p": [
            [0, 0, 0, 0, 0, 0, 0, 0],
            [50, 50, 50, 50, 50, 50, 50, 50],
            [10, 10, 20, 30, 30, 20, 10, 10],
            [5, 5, 10, 25, 25, 10, 5, 5],
            [0, 0, 0, 20, 20, 0, 0, 0],
            [5, -5, -10, 0, 0, -10, -5, 5],
            [5, 10, 10, -20, -20, 10, 10, 5],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ],
        "n": [
            [-50, -40, -30, -30, -30, -30, -40, -50],
            [-40, -20, 0, 0, 0, 0, -20, -40],
            [-30, 0, 10, 15, 15, 10, 0, -30],
            [-30, 5, 15, 20, 20, 15, 5, -30],
            [-30, 0, 15, 20, 20, 15, 0, -30],
            [-30, 5, 10, 15, 15, 10, 5, -30],
            [-40, -20, 0, 5, 5, 0, -20, -40],
            [-50, -40, -30, -30, -30, -30, -40, -50],
        ],
        "b": [
            [-20, -10, -10, -10, -10, -10, -10, -20],
            [-10, 0, 0, 0, 0, 0, 0, -10],
            [-10, 0, 5, 10, 10, 5, 0, -10],
            [-10, 5, 5, 10, 10, 5, 5, -10],
            [-10, 0, 10, 10, 10, 10, 0, -10],
            [-10, 10, 10, 10, 10, 10, 10, -10],
            [-10, 5, 0, 0, 0, 0, 5, -10],
            [-20, -10, -10, -10, -10, -10, -10, -20],
        ],
        "r": [
            [0, 0, 0, 0, 0, 0, 0, 0],
            [5, 10, 10, 10, 10, 10, 10, 5],
            [-5, 0, 0, 0, 0, 0, 0, -5],
            [-5, 0, 0, 0, 0, 0, 0, -5],
            [-5, 0, 0, 0, 0, 0, 0, -5],
            [-5, 0, 0, 0, 0, 0, 0, -5],
            [-5, 0, 0, 0, 0, 0, 0, -5],
            [0, 0, 0, 5, 5, 0, 0, 0],
        ],
        "q": [
            [-20, -10, -10, -5, -5, -10, -10, -20],
            [-10, 0, 0, 0, 0, 0, 0, -10],
            [-10, 0, 5, 5, 5, 5, 0, -10],
            [-5, 0, 5, 5, 5, 5, 0, -5],
            [0, 0, 5, 5, 5, 5, 0, -5],
            [-10, 5, 5, 5, 5, 5, 0, -10],
            [-10, 0, 5, 0, 0, 0, 0, -10],
            [-20, -10, -10, -5, -5, -10, -10, -20],
        ],
        "k": [
            [-30, -40, -40, -50, -50, -40, -40, -30],
            [-30, -40, -40, -50, -50, -40, -40, -30],
            [-30, -40, -40, -50, -50, -40, -40, -30],
            [-30, -40, -40, -50, -50, -40, -40, -30],
            [-20, -30, -30, -40, -40, -30, -30, -20],
            [-10, -20, -20, -20, -20, -20, -20, -10],
            [20, 20, 0, 0, 0, 0, 20, 20],
            [20, 30, 10, 0, 0, 10, 30, 20],
        ],
    }
    return {"popis": "ručné váhy (centipešiaky)", "material": material, "tabulky": tabulky}


def prazdne_vahy():
    """Samé nuly - z toho začína tréning, ak sa učí úplne od nuly."""
    material = {t: 0.0 for t in "pnbrq"}
    tabulky = {t: [[0.0] * 8 for _ in range(8)] for t in TYPY}
    return {"popis": "naučené váhy (TD-learning)", "material": material, "tabulky": tabulky}


def nacitaj_vahy(cesta):
    """Načíta naučené váhy zo súboru. Ak súbor neexistuje, vráti None."""
    if not os.path.exists(cesta):
        return None
    with open(cesta, encoding="utf-8") as subor:
        return json.load(subor)


def uloz_vahy(vahy, cesta):
    docasny = cesta + ".tmp"
    with open(docasny, "w", encoding="utf-8") as subor:
        json.dump(vahy, subor, ensure_ascii=False, indent=1)
    os.replace(docasny, cesta)     # prepíše naraz, aby sa súbor nikdy nepokazil v polovici


def priprav_tabulku(vahy):
    """Z váh vyrobí slovník: písmeno figúrky -> 8x8 hodnôt so znamienkom.
    Biela figúrka +, čierna -. Čierna používa zrkadlovo otočenú tabuľku."""
    tabulka = {}
    for t in TYPY:
        material = vahy["material"].get(t, 0.0)
        policka = vahy["tabulky"][t]
        biela = [[material + policka[r][s] for s in range(8)] for r in range(8)]
        cierna = [[-(material + policka[7 - r][s]) for s in range(8)] for r in range(8)]
        tabulka[t.upper()] = biela
        tabulka[t] = cierna
    return tabulka


def ohodnot_bieleho(doska, tabulka):
    """Hodnotenie z pohľadu bieleho (kladné = lepšie pre bieleho)."""
    skore = 0.0
    for r in range(8):
        riadok = doska[r]
        for s in range(8):
            f = riadok[s]
            if f != ".":
                skore += tabulka[f][r][s]
    return skore


def ohodnot(stav, tabulka):
    """Hodnotenie z pohľadu toho, kto je na ťahu (to potrebuje negamax)."""
    skore = ohodnot_bieleho(stav.doska, tabulka)
    if stav.na_tahu == "w":
        return skore
    return -skore


# ---------------------------------------------------------------------------
# Hľadanie
# ---------------------------------------------------------------------------

class CasVyprsal(Exception):
    pass


def je_branie(doska, tah):
    fr, fs, cr, cs = tah
    figurka = doska[fr][fs]
    if doska[cr][cs] != ".":
        return True
    if figurka in "Pp" and (fs != cs or cr == 0 or cr == 7):
        return True        # en passant alebo premena
    return False


def zorad(doska, tahy):
    """Dobré ťahy (branie, premena) dopredu - alfa-beta potom oreže oveľa viac."""
    def kluc(tah):
        fr, fs, cr, cs = tah
        figurka = doska[fr][fs]
        ciel = doska[cr][cs]
        k = 0
        if ciel != ".":
            k = 100 + 10 * PORADIE_HODNOTA[ciel.lower()] - PORADIE_HODNOTA[figurka.lower()]
        if figurka in "Pp" and (cr == 0 or cr == 7):
            k += 90
        return -k
    return sorted(tahy, key=kluc)


class Hladac:
    def __init__(self, tabulka, cas_limit):
        self.tabulka = tabulka
        self.koniec = time.perf_counter() + cas_limit
        self.uzly = 0

    def skontroluj_cas(self):
        self.uzly += 1
        if self.uzly % 256 == 0 and time.perf_counter() > self.koniec:
            raise CasVyprsal()

    def negamax(self, stav, hlbka, alfa, beta, ply):
        """Najlepšie skóre pre hráča na ťahu, ak sa pozrieme `hlbka` polťahov dopredu."""
        self.skontroluj_cas()
        tahy = vsetky_tahy(stav)
        if len(tahy) == 0:
            if je_sach(stav.doska, stav.na_tahu):
                return -MAT + ply           # dostal som mat (skorší mat je horší)
            return 0                        # pat = remíza
        if hlbka <= 0:
            return self.dopocitaj_brania(stav, alfa, beta, ply, tahy, 0)

        for tah in zorad(stav.doska, tahy):
            skore = -self.negamax(urob_tah(stav, tah), hlbka - 1, -beta, -alfa, ply + 1)
            if skore >= beta:
                return skore                # súper by sem nedovolil prísť, ďalej netreba
            if skore > alfa:
                alfa = skore
        return alfa

    def dopocitaj_brania(self, stav, alfa, beta, ply, tahy, kolo):
        """Na konci hľadania ešte dohráme brania, aby bot neskončil
        uprostred výmeny (napr. zobral pešiaka a nevidel, že príde o dámu)."""
        if tahy is None:
            self.skontroluj_cas()
            tahy = vsetky_tahy(stav)
            if len(tahy) == 0:
                if je_sach(stav.doska, stav.na_tahu):
                    return -MAT + ply
                return 0

        stoj = ohodnot(stav, self.tabulka)     # skóre, keby som už nič nebral
        if stoj >= beta:
            return stoj
        if stoj > alfa:
            alfa = stoj
        if kolo >= MAX_BRANIA:
            return alfa

        brania = [t for t in tahy if je_branie(stav.doska, t)]
        for tah in zorad(stav.doska, brania):
            skore = -self.dopocitaj_brania(urob_tah(stav, tah), -beta, -alfa, ply + 1, None, kolo + 1)
            if skore >= beta:
                return skore
            if skore > alfa:
                alfa = skore
        return alfa


def najlepsi_tah(stav, tabulka, cas_limit=1.5, max_hlbka=8, info=None):
    """Vyberie ťah pre hráča na ťahu.
    Hľadá postupne do hĺbky 1, 2, 3, ... kým nevyprší čas
    (iterative deepening) a vráti výsledok poslednej dokončenej hĺbky.
    Ak dostane slovník `info`, zapíše doň dosiahnutú hĺbku a počet pozícií."""
    if info is None:
        info = {}
    info["hlbka"] = 0
    tahy = vsetky_tahy(stav)
    if len(tahy) == 0:
        return None
    if len(tahy) == 1:
        return tahy[0]

    hladac = Hladac(tabulka, cas_limit)
    poradie = zorad(stav.doska, tahy)
    najlepsi = poradie[0]

    for hlbka in range(1, max_hlbka + 1):
        try:
            alfa = -NEKONECNO
            najlepsi_v_hlbke = None
            for tah in poradie:
                skore = -hladac.negamax(urob_tah(stav, tah), hlbka - 1, -NEKONECNO, -alfa, 1)
                if skore > alfa:
                    alfa = skore
                    najlepsi_v_hlbke = tah
        except CasVyprsal:
            break
        najlepsi = najlepsi_v_hlbke
        info["hlbka"] = hlbka
        info["skore"] = alfa
        poradie.remove(najlepsi)
        poradie.insert(0, najlepsi)        # v ďalšej hĺbke skúsime najlepší ťah ako prvý
        if alfa > MAT - 1000:
            break                           # našiel mat, netreba hľadať ďalej

    info["uzly"] = hladac.uzly
    return najlepsi

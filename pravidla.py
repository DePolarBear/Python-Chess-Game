"""
pravidla.py - šachové pravidlá bez grafiky (bez pygame).

Hra (PythonChessGameSK.py), bot (ai.py) aj tréning (trening.py) používajú
tieto funkcie, takže pravidlá sú na jednom mieste.

Doska: zoznam 8 zoznamov po 8 znakov. Veľké písmená = biele figúrky,
malé = čierne, "." = prázdne políčko. Riadok 0 je hore (strana čierneho).

Ťah: štvorica (stary_riadok, stary_stlpec, novy_riadok, novy_stlpec).
- rošáda = kráľ sa pohne o 2 stĺpce (veža sa presunie sama v urob_tah)
- en passant = pešiak ide šikmo na prázdne políčko stav.en_passant
- pešiak sa na poslednom riadku vždy premení na dámu

Spustenie `python pravidla.py` overí pravidlá testom "perft"
(spočíta všetky možné partie do určitej hĺbky a porovná so známymi číslami).
"""

KON_SKOKY = [(-2, -1), (-2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2), (2, -1), (2, 1)]
KRAL_KROKY = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
VEZA_SMERY = [(-1, 0), (1, 0), (0, -1), (0, 1)]
STRELEC_SMERY = [(-1, -1), (-1, 1), (1, -1), (1, 1)]


class Stav:
    """Všetko, čo treba vedieť o pozícii: doska, kto je na ťahu,
    kto ešte smie robiť rošádu a kam sa dá brať en passant."""

    def __init__(self, doska, na_tahu="w", rosady="KQkq", en_passant=None):
        self.doska = doska
        self.na_tahu = na_tahu          # "w" alebo "b"
        self.rosady = rosady            # K/Q = biely krátka/dlhá, k/q = čierny
        self.en_passant = en_passant    # None alebo (riadok, stlpec) preskočeného políčka

    def kopia(self):
        return Stav([riadok[:] for riadok in self.doska], self.na_tahu, self.rosady, self.en_passant)

    def kluc(self):
        """Text, ktorý jednoznačne opisuje pozíciu (na hľadanie opakovaní)."""
        return "".join("".join(r) for r in self.doska) + self.na_tahu + self.rosady + str(self.en_passant)


def nova_doska():
    return [
        ["r", "n", "b", "q", "k", "b", "n", "r"],
        ["p"] * 8,
        ["."] * 8,
        ["."] * 8,
        ["."] * 8,
        ["."] * 8,
        ["P"] * 8,
        ["R", "N", "B", "Q", "K", "B", "N", "R"],
    ]


def novy_stav():
    return Stav(nova_doska())


def super_farba(farba):
    if farba == "w":
        return "b"
    return "w"


def farba_figurky(f):
    if f.isupper():
        return "w"
    return "b"


def najdi_krala(doska, farba):
    kral = "K" if farba == "w" else "k"
    for r in range(8):
        for s in range(8):
            if doska[r][s] == kral:
                return r, s
    return None


def je_napadnute(doska, r, s, utocnik):
    """Útočí niektorá figúrka farby `utocnik` na políčko (r, s)?
    Namiesto skúšania všetkých figúrok sa pozeráme z políčka von:
    kde by musel stáť pešiak, kôň, kráľ, a čo vidíme po priamkach a uhlopriečkach."""
    if utocnik == "w":
        pesiak, kon, strelec, veza, dama, kral = "P", "N", "B", "R", "Q", "K"
        pr = r + 1      # biely pešiak útočí smerom hore, takže stojí o riadok nižšie
    else:
        pesiak, kon, strelec, veza, dama, kral = "p", "n", "b", "r", "q", "k"
        pr = r - 1

    if 0 <= pr < 8:
        if s - 1 >= 0 and doska[pr][s - 1] == pesiak:
            return True
        if s + 1 < 8 and doska[pr][s + 1] == pesiak:
            return True

    for dr, ds in KON_SKOKY:
        rr, ss = r + dr, s + ds
        if 0 <= rr < 8 and 0 <= ss < 8 and doska[rr][ss] == kon:
            return True

    for dr, ds in KRAL_KROKY:
        rr, ss = r + dr, s + ds
        if 0 <= rr < 8 and 0 <= ss < 8 and doska[rr][ss] == kral:
            return True

    for dr, ds in VEZA_SMERY:
        rr, ss = r + dr, s + ds
        while 0 <= rr < 8 and 0 <= ss < 8:
            f = doska[rr][ss]
            if f != ".":
                if f == veza or f == dama:
                    return True
                break           # niečo stojí v ceste, ďalej sa nepozeráme
            rr += dr
            ss += ds

    for dr, ds in STRELEC_SMERY:
        rr, ss = r + dr, s + ds
        while 0 <= rr < 8 and 0 <= ss < 8:
            f = doska[rr][ss]
            if f != ".":
                if f == strelec or f == dama:
                    return True
                break
            rr += dr
            ss += ds

    return False


def je_sach(doska, farba):
    """Je kráľ farby `farba` v šachu?"""
    kde = najdi_krala(doska, farba)
    if kde is None:
        return False
    return je_napadnute(doska, kde[0], kde[1], super_farba(farba))


def pseudo_tahy(stav):
    """Všetky ťahy podľa pohybu figúrok, zatiaľ bez kontroly,
    či po nich neostane vlastný kráľ v šachu."""
    doska = stav.doska
    biely = stav.na_tahu == "w"
    tahy = []

    for r in range(8):
        for s in range(8):
            f = doska[r][s]
            if f == "." or f.isupper() != biely:
                continue
            typ = f.lower()

            if typ == "p":
                if biely:
                    smer, start = -1, 6
                else:
                    smer, start = 1, 1
                r1 = r + smer
                if 0 <= r1 < 8:
                    if doska[r1][s] == ".":
                        tahy.append((r, s, r1, s))
                        r2 = r + 2 * smer
                        if r == start and doska[r2][s] == ".":
                            tahy.append((r, s, r2, s))
                    for s1 in (s - 1, s + 1):
                        if 0 <= s1 < 8:
                            ciel = doska[r1][s1]
                            if ciel != "." and ciel.isupper() != biely:
                                tahy.append((r, s, r1, s1))
                            elif (r1, s1) == stav.en_passant:
                                tahy.append((r, s, r1, s1))

            elif typ == "n" or typ == "k":
                kroky = KON_SKOKY if typ == "n" else KRAL_KROKY
                for dr, ds in kroky:
                    rr, ss = r + dr, s + ds
                    if 0 <= rr < 8 and 0 <= ss < 8:
                        ciel = doska[rr][ss]
                        if ciel == "." or ciel.isupper() != biely:
                            tahy.append((r, s, rr, ss))
                if typ == "k":
                    tahy.extend(rosady(stav, r, s))

            else:
                if typ == "r":
                    smery = VEZA_SMERY
                elif typ == "b":
                    smery = STRELEC_SMERY
                else:
                    smery = VEZA_SMERY + STRELEC_SMERY
                for dr, ds in smery:
                    rr, ss = r + dr, s + ds
                    while 0 <= rr < 8 and 0 <= ss < 8:
                        ciel = doska[rr][ss]
                        if ciel == ".":
                            tahy.append((r, s, rr, ss))
                        else:
                            if ciel.isupper() != biely:
                                tahy.append((r, s, rr, ss))   # môžem zobrať súpera
                            break                              # ďalej sa nedá
                        rr += dr
                        ss += ds
    return tahy


def rosady(stav, r, s):
    """Rošády, ktoré sú teraz možné. Podmienky:
    kráľ ani veža sa nehýbali (stav.rosady), políčka medzi sú prázdne,
    kráľ nie je v šachu a neprejde ani nepristane na napadnutom políčku."""
    doska = stav.doska
    farba = stav.na_tahu
    if farba == "w":
        riadok, kratka, dlha, veza = 7, "K", "Q", "R"
    else:
        riadok, kratka, dlha, veza = 0, "k", "q", "r"
    if (r, s) != (riadok, 4):
        return []
    super = super_farba(farba)
    if je_napadnute(doska, riadok, 4, super):
        return []

    tahy = []
    if kratka in stav.rosady and doska[riadok][7] == veza:
        if doska[riadok][5] == "." and doska[riadok][6] == ".":
            if not je_napadnute(doska, riadok, 5, super) and not je_napadnute(doska, riadok, 6, super):
                tahy.append((riadok, 4, riadok, 6))
    if dlha in stav.rosady and doska[riadok][0] == veza:
        if doska[riadok][1] == "." and doska[riadok][2] == "." and doska[riadok][3] == ".":
            if not je_napadnute(doska, riadok, 3, super) and not je_napadnute(doska, riadok, 2, super):
                tahy.append((riadok, 4, riadok, 2))
    return tahy


def vsetky_tahy(stav):
    """Všetky legálne ťahy hráča na ťahu.
    Každý ťah skúsi nanečisto, pozrie, či vlastný kráľ nie je v šachu, a vráti dosku späť."""
    doska = stav.doska
    farba = stav.na_tahu
    super = super_farba(farba)
    kral = najdi_krala(doska, farba)
    legalne = []

    for tah in pseudo_tahy(stav):
        fr, fs, cr, cs = tah
        figurka = doska[fr][fs]
        ciel = doska[cr][cs]

        doska[cr][cs] = figurka
        doska[fr][fs] = "."
        en_passant_obet = None
        if (figurka == "P" or figurka == "p") and fs != cs and ciel == ".":
            en_passant_obet = doska[fr][cs]       # pešiak, ktorého berieme en passant
            doska[fr][cs] = "."

        if figurka == "K" or figurka == "k":
            kr, ks = cr, cs
        else:
            kr, ks = kral
        if not je_napadnute(doska, kr, ks, super):
            legalne.append(tah)

        doska[fr][fs] = figurka
        doska[cr][cs] = ciel
        if en_passant_obet is not None:
            doska[fr][cs] = en_passant_obet

    return legalne


def urob_tah(stav, tah):
    """Vráti NOVÝ stav po ťahu (pôvodný stav sa nemení).
    Rieši aj rošádu, en passant, premenu pešiaka a práva na rošádu."""
    fr, fs, cr, cs = tah
    novy = stav.kopia()
    d = novy.doska
    figurka = d[fr][fs]
    ciel = d[cr][cs]

    d[cr][cs] = figurka
    d[fr][fs] = "."

    # en passant: pešiak ide šikmo na prázdne políčko -> zober pešiaka vedľa
    if (figurka == "P" or figurka == "p") and fs != cs and ciel == ".":
        d[fr][cs] = "."

    # rošáda: kráľ ide o 2 stĺpce -> presuň aj vežu
    if (figurka == "K" or figurka == "k") and abs(cs - fs) == 2:
        if cs == 6:
            d[fr][5] = d[fr][7]
            d[fr][7] = "."
        else:
            d[fr][3] = d[fr][0]
            d[fr][0] = "."

    # premena pešiaka na dámu
    if figurka == "P" and cr == 0:
        d[cr][cs] = "Q"
    if figurka == "p" and cr == 7:
        d[cr][cs] = "q"

    # po dvojkroku pešiaka si zapamätaj preskočené políčko
    if (figurka == "P" or figurka == "p") and abs(cr - fr) == 2:
        novy.en_passant = ((fr + cr) // 2, fs)
    else:
        novy.en_passant = None

    # práva na rošádu: pohyb kráľa zruší obe, pohyb z rohu alebo branie v rohu zruší jednu
    rosady_text = novy.rosady
    if figurka == "K":
        rosady_text = rosady_text.replace("K", "").replace("Q", "")
    if figurka == "k":
        rosady_text = rosady_text.replace("k", "").replace("q", "")
    for (r, s, znak) in ((7, 7, "K"), (7, 0, "Q"), (0, 7, "k"), (0, 0, "q")):
        if (fr, fs) == (r, s) or (cr, cs) == (r, s):
            rosady_text = rosady_text.replace(znak, "")
    novy.rosady = rosady_text

    novy.na_tahu = super_farba(stav.na_tahu)
    return novy


def nedostatok_materialu(doska):
    """Remíza, ak ostali len králi, prípadne jeden kôň alebo strelec navyše."""
    ostatne = []
    for riadok in doska:
        for f in riadok:
            if f != "." and f not in "Kk":
                ostatne.append(f.lower())
    if len(ostatne) == 0:
        return True
    if len(ostatne) == 1 and ostatne[0] in "nb":
        return True
    return False


def koniec_hry(stav, tahy=None):
    """None = hra pokračuje, inak "mat", "pat" alebo "material"."""
    if tahy is None:
        tahy = vsetky_tahy(stav)
    if len(tahy) == 0:
        if je_sach(stav.doska, stav.na_tahu):
            return "mat"
        return "pat"
    if nedostatok_materialu(stav.doska):
        return "material"
    return None


def zo_fen(fen):
    """Načíta pozíciu zo zápisu FEN (používa sa v testoch)."""
    casti = fen.split()
    doska = []
    for riadok_text in casti[0].split("/"):
        riadok = []
        for znak in riadok_text:
            if znak.isdigit():
                riadok.extend(["."] * int(znak))
            else:
                riadok.append(znak)
        doska.append(riadok)
    na_tahu = casti[1]
    rosady_text = "" if casti[2] == "-" else casti[2]
    en_passant = None
    if casti[3] != "-":
        en_passant = (8 - int(casti[3][1]), "abcdefgh".index(casti[3][0]))
    return Stav(doska, na_tahu, rosady_text, en_passant)


def na_fen(stav):
    """Zapíše pozíciu ako FEN (tak ju chápu databázy a iné šachové programy).
    Počítadlá ťahov nesledujeme, preto je na konci vždy "0 1"."""
    riadky = []
    for riadok in stav.doska:
        text = ""
        prazdne = 0
        for f in riadok:
            if f == ".":
                prazdne += 1
            else:
                if prazdne > 0:
                    text += str(prazdne)
                    prazdne = 0
                text += f
        if prazdne > 0:
            text += str(prazdne)
        riadky.append(text)
    rosady_text = stav.rosady if stav.rosady else "-"
    if stav.en_passant is None:
        en_passant = "-"
    else:
        r, s = stav.en_passant
        en_passant = "abcdefgh"[s] + str(8 - r)
    return "/".join(riadky) + " " + stav.na_tahu + " " + rosady_text + " " + en_passant + " 0 1"


def perft(stav, hlbka):
    """Počet všetkých možných pozícií po `hlbka` polťahoch."""
    tahy = vsetky_tahy(stav)
    if hlbka == 1:
        return len(tahy)
    spolu = 0
    for tah in tahy:
        spolu += perft(urob_tah(stav, tah), hlbka - 1)
    return spolu


if __name__ == "__main__":
    import time
    # Známe správne čísla (chessprogramming.org). Do týchto hĺbok sa ešte nevyskytne
    # premena pešiaka, takže sedia aj s pravidlom "pešiak sa mení len na dámu".
    testy = [
        ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -", 4, 197281),
        ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -", 3, 97862),
        ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -", 4, 43238),
    ]
    vsetko_ok = True
    for fen, hlbka, spravne in testy:
        t = time.perf_counter()
        vysledok = perft(zo_fen(fen), hlbka)
        ok = vysledok == spravne
        vsetko_ok = vsetko_ok and ok
        print(f"perft {hlbka}: {vysledok:>7} (má byť {spravne:>7}) {'OK' if ok else 'CHYBA'}  {time.perf_counter() - t:.1f} s")
    print("Pravidlá sú v poriadku." if vsetko_ok else "Niekde je chyba v pravidlách!")

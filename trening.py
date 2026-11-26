"""
trening.py - reinforcement learning: bot sa učí hodnotiť pozície tak,
že hrá sám so sebou (self-play) a učí sa z výsledkov partií (TD-learning).

Ako to funguje:
1) Bot má váhy (hodnota každej figúrky + bonus za každé políčko). Na začiatku
   sú to samé nuly, takže nevie nič a ťahá v podstate náhodne.
2) Odohrá partiu sám so sebou. Pri každom ťahu skúsi všetky ťahy, pre každý
   sa pozrie, či mu súper hneď potom nemôže niečo zobrať, ohodnotí pozíciu
   a vyberie najlepší ťah (občas náhodný, aby skúšal nové veci).
3) Po partii vie výsledok: 1 = vyhral biely, 0 = vyhral čierny, 0.5 = remíza.
   Hodnotenie pozície prevedie na "pravdepodobnosť výhry bieleho" cez sigmoid.
   Každú pozíciu v partii posunie trochu bližšie k cieľu: zmesi toho,
   čo si myslí o nasledujúcej pozícii, a skutočného výsledku partie.
   To je TD(lambda) - temporal difference learning.
4) Opakuje tisíce partií. Postupne sám zistí, že mať viac materiálu
   znamená častejšie výhry, ktorá figúrka má akú cenu a kde má stáť.
5) Váhy po každej partii trochu poskočia (šum), preto sa ukladá aj ich
   kĺzavý priemer z posledných ~2000 partií. Ten potom používa hra.

Žiadne šachové znalosti sa mu nedajú, okrem pravidiel.

Spustenie:
    python trening.py                 pokračuje z vahy.json (ak existuje), inak od nuly
    python trening.py --od-nuly       začne úplne od nuly
    python trening.py --partii 5000   koľko partií odohrať (predvolené 20000)
Kedykoľvek sa dá prerušiť cez Ctrl+C, váhy sa uložia.
"""

import argparse
import math
import multiprocessing
import os
import random
import signal
import time

import ai
from pravidla import novy_stav, vsetky_tahy, pseudo_tahy, urob_tah, je_sach, koniec_hry

CESTA_VAH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vahy.json")
NAZVY = {"p": "pešiak", "n": "kôň", "b": "strelec", "r": "veža", "q": "dáma"}
OKNO_PRIEMERU = 2000    # z koľkých posledných partií (zhruba) sa robí priemer váh


def sigmoid(x):
    if x > 30:
        return 1.0
    if x < -30:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


# ---------------------------------------------------------------------------
# Jedna partia sama so sebou (beží v samostatnom procese)
# ---------------------------------------------------------------------------

def ignoruj_ctrl_c():
    # pomocné procesy Ctrl+C ignorujú, prerušenie rieši hlavný proces (a uloží váhy)
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def hraj_partiu(argumenty):
    """Odohrá jednu partiu. Vráti zoznam pozícií (ako text 64 znakov) a výsledok."""
    tabulka, epsilon, max_poltahov, seed = argumenty
    nahoda = random.Random(seed)
    stav = novy_stav()
    pozicie = []

    for _ in range(max_poltahov):
        pozicie.append("".join("".join(r) for r in stav.doska))
        tahy = vsetky_tahy(stav)
        koniec = koniec_hry(stav, tahy)
        if koniec == "mat":
            return pozicie, (0.0 if stav.na_tahu == "w" else 1.0), "mat"
        if koniec is not None:
            return pozicie, 0.5, koniec

        if nahoda.random() < epsilon:
            tah = nahoda.choice(tahy)            # prieskum: náhodný ťah
        else:
            tah = vyber_tah(stav, tahy, tabulka, nahoda)
        stav = urob_tah(stav, tah)

    return pozicie, 0.5, "dlha partia"


def vyber_tah(stav, tahy, tabulka, nahoda):
    """Najlepší ťah podľa hodnotenia. Pre každý ťah pozrie aj odpovede súpera,
    ktoré niečo berú, a počíta s tou najhoršou (aby bot zbytočne nevešal figúrky).
    Ak niektorý ťah dáva mat, zahrá ho."""
    znamienko = 1 if stav.na_tahu == "w" else -1     # hodnotenie je z pohľadu bieleho
    najlepsie = None
    kandidati = []
    for tah in tahy:
        novy = urob_tah(stav, tah)
        if je_sach(novy.doska, novy.na_tahu) and len(vsetky_tahy(novy)) == 0:
            return tah                            # mat jedným ťahom
        skore = znamienko * ai.ohodnot_bieleho(novy.doska, tabulka)
        # súper môže niečo zobrať - počítaj s tou najhoršou možnosťou
        for odpoved in pseudo_tahy(novy):
            if novy.doska[odpoved[2]][odpoved[3]] != ".":
                po_brani = znamienko * ai.ohodnot_bieleho(urob_tah(novy, odpoved).doska, tabulka)
                if po_brani < skore:
                    skore = po_brani
        if najlepsie is None or skore > najlepsie + 1e-9:
            najlepsie = skore
            kandidati = [tah]
        elif abs(skore - najlepsie) <= 1e-9:
            kandidati.append(tah)                 # rovnako dobré ťahy - vyber náhodne
    return nahoda.choice(kandidati)


# ---------------------------------------------------------------------------
# Učenie
# ---------------------------------------------------------------------------

def vlastnosti(pozicia):
    """Ktoré váhy sa v pozícii použili a s akým znamienkom.
    Vráti zoznam (typ, "m" alebo (riadok, stlpec), +1/-1)."""
    zoznam = []
    for i, f in enumerate(pozicia):
        if f == ".":
            continue
        r, s = divmod(i, 8)
        t = f.lower()
        if f.isupper():
            znamienko = 1.0
            rr = r
        else:
            znamienko = -1.0
            rr = 7 - r                            # čierny sa pozerá na zrkadlovú tabuľku
        if t != "k":
            zoznam.append((t, "m", znamienko))
        zoznam.append((t, (rr, s), znamienko))
    return zoznam


def hodnota(vahy, zoznam):
    x = 0.0
    for t, kde, znamienko in zoznam:
        if kde == "m":
            x += znamienko * vahy["material"][t]
        else:
            x += znamienko * vahy["tabulky"][t][kde[0]][kde[1]]
    return x


def uc_sa_z_partie(vahy, pozicie, vysledok, alfa, lam):
    """TD(lambda): pre každú pozíciu spočíta cieľ (lambda-návratnosť) odzadu
    a posunie váhy tak, aby sa odhad pozície priblížil k cieľu."""
    zoznamy = [vlastnosti(p) for p in pozicie]
    odhady = [sigmoid(hodnota(vahy, z)) for z in zoznamy]

    ciele = [0.0] * len(pozicie)
    ciel = vysledok
    for t in range(len(pozicie) - 1, -1, -1):
        ciele[t] = ciel
        # cieľ pre predchádzajúcu pozíciu: zmes odhadu tejto pozície a doterajšieho cieľa
        ciel = (1 - lam) * odhady[t] + lam * ciel

    for t in range(len(pozicie)):
        p = odhady[t]
        chyba = ciele[t] - p
        krok = alfa * chyba * p * (1 - p)        # derivácia sigmoidu
        if krok == 0.0:
            continue
        for typ, kde, znamienko in zoznamy[t]:
            if kde == "m":
                vahy["material"][typ] += krok * znamienko
            else:
                vahy["tabulky"][typ][kde[0]][kde[1]] += krok * znamienko


def hodnoty_figurok(vahy):
    """Priemerná naučená hodnota figúrky (materiál + priemerný bonus za políčko),
    prepočítaná na pešiakov. Pešiak sa meria na 2. až 4. rade, kde stojí na začiatku
    partie (pešiak tesne pred premenou má prirodzene oveľa vyššiu hodnotu)."""
    surove = {}
    for t in "pnbrq":
        if t == "p":
            riadky = vahy["tabulky"]["p"][4:7]          # riadky 4, 5, 6 = 4., 3. a 2. rad
        else:
            riadky = vahy["tabulky"][t]
        policka = [v for riadok in riadky for v in riadok]
        surove[t] = vahy["material"][t] + sum(policka) / len(policka)
    if surove["p"] > 0.001:
        return {t: surove[t] / surove["p"] for t in "pnbrq"}, True
    return surove, False


def vypis_stav(vahy, statistika, zaciatok):
    hodnoty, v_pesiakoch = hodnoty_figurok(vahy)
    n = sum(statistika.values())
    text = "  ".join(f"{NAZVY[t]} {hodnoty[t]:.2f}" for t in "pnbrq")
    jednotka = "(v pešiakoch)" if v_pesiakoch else "(surové)"
    dovody = ", ".join(f"{k} {100 * v / n:.0f}%" for k, v in sorted(statistika.items(), key=lambda x: -x[1]))
    print(f"[{vahy.get('partii', 0):>6} partií, {time.time() - zaciatok:5.0f} s] {text} {jednotka}")
    print(f"         konce partií: {dovody}")


def kopia_vah(vahy):
    return {
        "material": dict(vahy["material"]),
        "tabulky": {t: [riadok[:] for riadok in vahy["tabulky"][t]] for t in vahy["tabulky"]},
    }


def posun_priemer(priemer, vahy, beta):
    """Kĺzavý priemer váh. Váhy po každej partii trochu poskočia (šum),
    priemer z posledných ~2000 partií je pokojnejší a hrá lepšie."""
    for t in priemer["material"]:
        priemer["material"][t] += beta * (vahy["material"][t] - priemer["material"][t])
    for t in priemer["tabulky"]:
        for r in range(8):
            riadok_p = priemer["tabulky"][t][r]
            riadok_v = vahy["tabulky"][t][r]
            for s in range(8):
                riadok_p[s] += beta * (riadok_v[s] - riadok_p[s])


def uloz(vahy, priemer, cesta):
    """Do súboru ide priemer (ten používa hra a zápas) a pod kľúčom "trening"
    aj aktuálne váhy, aby sa dalo v tréningu pokračovať."""
    data = {
        "popis": "naučené váhy (TD-learning, self-play od nuly)",
        "partii": vahy["partii"],
        "material": priemer["material"],
        "tabulky": priemer["tabulky"],
        "trening": {"material": vahy["material"], "tabulky": vahy["tabulky"]},
    }
    ai.uloz_vahy(data, cesta)


def nacitaj(cesta):
    data = ai.nacitaj_vahy(cesta)
    if data is None:
        return None, None
    if "trening" in data:
        vahy = kopia_vah(data["trening"])
    else:
        vahy = kopia_vah(data)
    vahy["partii"] = data.get("partii", 0)
    return vahy, kopia_vah(data)


def main():
    parser = argparse.ArgumentParser(description="TD-learning tréning šachového bota")
    parser.add_argument("--partii", type=int, default=20000, help="koľko partií odohrať")
    parser.add_argument("--od-nuly", action="store_true", help="začať od nulových váh")
    parser.add_argument("--alfa", type=float, default=0.02, help="rýchlosť učenia na začiatku (postupne klesá)")
    parser.add_argument("--lam", type=float, default=0.7, help="lambda v TD(lambda)")
    parser.add_argument("--epsilon", type=float, default=0.1, help="podiel náhodných ťahov")
    parser.add_argument("--max-poltahov", type=int, default=200, help="potom je partia remíza")
    parser.add_argument("--procesy", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                        help="koľko partií hrať naraz (jadrá procesora)")
    parser.add_argument("--subor", default=CESTA_VAH, help="kam ukladať váhy")
    args = parser.parse_args()

    vahy, priemer = (None, None) if args.od_nuly else nacitaj(args.subor)
    if vahy is None:
        print("Začínam od nuly (všetky váhy = 0).")
        vahy = kopia_vah(ai.prazdne_vahy())
        vahy["partii"] = 0
        priemer = kopia_vah(vahy)
    else:
        print(f"Pokračujem z {args.subor} ({vahy.get('partii', 0)} partií).")

    print(f"Hrám {args.partii} partií na {args.procesy} procesoch. Ctrl+C = ulož a skonči.\n")
    zaciatok = time.time()
    statistika = {}
    odohrane = 0
    davka = args.procesy * 4                       # koľko partií sa odohrá s tými istými váhami

    with multiprocessing.Pool(args.procesy, initializer=ignoruj_ctrl_c) as pool:
        try:
            while odohrane < args.partii:
                kolko = min(davka, args.partii - odohrane)
                tabulka = ai.priprav_tabulku(vahy)
                ulohy = [(tabulka, args.epsilon, args.max_poltahov, random.random()) for _ in range(kolko)]
                # rýchlosť učenia postupne klesá, aby sa váhy na konci ustálili
                alfa = args.alfa / (1 + vahy.get("partii", 0) / 5000)
                for pozicie, vysledok, dovod in pool.imap_unordered(hraj_partiu, ulohy):
                    uc_sa_z_partie(vahy, pozicie, vysledok, alfa, args.lam)
                    statistika[dovod] = statistika.get(dovod, 0) + 1
                    vahy["partii"] = vahy.get("partii", 0) + 1
                    odohrane += 1
                    posun_priemer(priemer, vahy, 1 / min(vahy["partii"], OKNO_PRIEMERU))
                if odohrane % 200 < davka:
                    priemer["partii"] = vahy["partii"]
                    vypis_stav(priemer, statistika, zaciatok)
                    statistika = {}
                    uloz(vahy, priemer, args.subor)
        except KeyboardInterrupt:
            print("\nPrerušené.")

    uloz(vahy, priemer, args.subor)
    print(f"\nUložené do {args.subor}")
    hodnoty, v_pesiakoch = hodnoty_figurok(priemer)
    if v_pesiakoch:
        print("Naučené hodnoty figúrok (pešiak = 1):")
        for t in "pnbrq":
            print(f"  {NAZVY[t]:8} {hodnoty[t]:.2f}")
        print("Pre porovnanie, šachová teória hovorí: pešiak 1, kôň 3, strelec 3, veža 5, dáma 9.")


if __name__ == "__main__":
    main()

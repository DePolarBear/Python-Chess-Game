"""
zapas.py - zápas dvoch botov, aby sa dalo porovnať, kto hrá lepšie.

Hráči:
    rucny    - minimax s ručnými váhami (klasické šachové hodnoty)
    naucny   - minimax s naučenými váhami z vahy.json (výsledok trening.py)
    nula     - minimax so samými nulami (vidí len maty, inak nevie nič)
    nahodny  - ťahá úplne náhodne

Spustenie:
    python zapas.py                            naucny proti rucny, 10 partií
    python zapas.py --a naucny --b nula        čo sa bot naučil oproti "nevedomosti"
    python zapas.py --partii 20 --cas 0.3      viac partií, kratšie premýšľanie

Partie idú v pároch: rovnaké náhodné otvorenie (pár ťahov), raz hrá hráč A bielymi,
raz čiernymi. Tak je zápas férový, aj keď sú boti inak stále rovnakí.
"""

import argparse
import os
import random
import time

import ai
from pravidla import novy_stav, vsetky_tahy, urob_tah, koniec_hry

CESTA_VAH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vahy.json")


def priprav_hraca(meno, cesta_vah):
    if meno == "nahodny":
        return None
    if meno == "rucny":
        return ai.priprav_tabulku(ai.rucne_vahy())
    if meno == "nula":
        return ai.priprav_tabulku(ai.prazdne_vahy())
    vahy = ai.nacitaj_vahy(cesta_vah)
    if vahy is None:
        raise SystemExit(f"Nenašiel som {cesta_vah}. Najprv spusti trening.py.")
    return ai.priprav_tabulku(vahy)


def zahraj(stav, hrac, cas, nahoda):
    if hrac is None:
        return nahoda.choice(vsetky_tahy(stav))
    return ai.najlepsi_tah(stav, hrac, cas)


def partia(biely, cierny, otvorenie, cas, max_poltahov, nahoda):
    """Vráti 1 (vyhral biely), 0 (vyhral čierny) alebo 0.5 (remíza) a dôvod."""
    stav = novy_stav()
    for tah in otvorenie:
        stav = urob_tah(stav, tah)
    opakovania = {}

    for _ in range(max_poltahov):
        koniec = koniec_hry(stav)
        if koniec == "mat":
            return (0.0 if stav.na_tahu == "w" else 1.0), "mat"
        if koniec is not None:
            return 0.5, koniec
        kluc = stav.kluc()
        opakovania[kluc] = opakovania.get(kluc, 0) + 1
        if opakovania[kluc] >= 3:
            return 0.5, "opakovanie"
        hrac = biely if stav.na_tahu == "w" else cierny
        stav = urob_tah(stav, zahraj(stav, hrac, cas, nahoda))
    return 0.5, "dlha partia"


def nahodne_otvorenie(nahoda, poltahov):
    stav = novy_stav()
    tahy = []
    for _ in range(poltahov):
        tah = nahoda.choice(vsetky_tahy(stav))
        tahy.append(tah)
        stav = urob_tah(stav, tah)
    return tahy


def main():
    parser = argparse.ArgumentParser(description="Zápas dvoch šachových botov")
    parser.add_argument("--a", default="naucny", choices=["rucny", "naucny", "nula", "nahodny"])
    parser.add_argument("--b", default="rucny", choices=["rucny", "naucny", "nula", "nahodny"])
    parser.add_argument("--partii", type=int, default=10, help="počet partií (párne číslo)")
    parser.add_argument("--cas", type=float, default=0.5, help="sekundy na ťah")
    parser.add_argument("--max-poltahov", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--vahy", default=CESTA_VAH)
    args = parser.parse_args()

    nahoda = random.Random(args.seed)
    hrac_a = priprav_hraca(args.a, args.vahy)
    hrac_b = priprav_hraca(args.b, args.vahy)
    body_a = 0.0
    vyhry = remizy = prehry = 0
    zaciatok = time.time()

    print(f"Zápas: {args.a} (A) proti {args.b} (B), počet partií: {args.partii}, {args.cas} s na ťah\n")
    for i in range(args.partii):
        if i % 2 == 0:
            otvorenie = nahodne_otvorenie(nahoda, 4)
        a_je_biely = i % 2 == 0
        if a_je_biely:
            vysledok, dovod = partia(hrac_a, hrac_b, otvorenie, args.cas, args.max_poltahov, nahoda)
            pre_a = vysledok
        else:
            vysledok, dovod = partia(hrac_b, hrac_a, otvorenie, args.cas, args.max_poltahov, nahoda)
            pre_a = 1 - vysledok
        body_a += pre_a
        if pre_a == 1:
            vyhry += 1
            text = "vyhral A"
        elif pre_a == 0:
            prehry += 1
            text = "vyhral B"
        else:
            remizy += 1
            text = "remíza"
        farba = "bielymi" if a_je_biely else "čiernymi"
        print(f"Partia {i + 1:>2} (A {farba}): {text:9} ({dovod})   priebežne A {body_a:.1f} : {i + 1 - body_a:.1f} B")

    print(f"\nVýsledok za {time.time() - zaciatok:.0f} s:")
    print(f"  {args.a}: výhry {vyhry}, remízy {remizy}, prehry {prehry}")
    print(f"  skóre {args.a} {body_a:.1f} : {args.partii - body_a:.1f} {args.b}")


if __name__ == "__main__":
    main()

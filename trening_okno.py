"""
trening_okno.py - tréning nášho bota proti Stockfishu, s vizualizáciou.

Na doske vidíš práve hranú tréningovú partiu: náš naučený bot (minimax s váhami
z vahy.json) proti Stockfishu s obmedzenou silou. Po každej partii sa bot z nej
učí (TD-learning, rovnako ako v trening.py) a váhy sa hneď uložia, takže
"PC naučený" v hre hrá vždy s najnovšími váhami.

Vpravo sú grafy:
- hodnoty figúrok v pešiakoch (ako sa menia učením, prerušované čiary = šachová teória)
- Elo Stockfishu a odhad Elo nášho bota

Automatické zvyšovanie sily: keď bot uhrá aspoň 50 % z posledných 10 partií
na danej úrovni, Stockfish sa zosilní o 100 Elo.

Ochrana pred pokazením (prvá verzia tréningu ukázala, že učenie len z partií
proti silnejšiemu súperovi postupne znižuje hodnotu pešiaka a bot slabne):
- po každej partii so Stockfishom odohrá bot niekoľko rýchlych partií sám so sebou
  (samohra ako v trening.py), ktoré držia rozumné hodnoty figúrok
- kontrolné body: každých 20 partií sa spočíta výkon bota v Elo. Najlepšie váhy sa
  uložia do vahy_najlepsie.json a keď výkon klesne o viac ako 150 Elo pod najlepší,
  tréning sa k najlepším váham vráti
- pri každom štarte sa váhy zálohujú do priečinka zalohy/ (s dátumom, nič sa neprepisuje)

Ovládanie: medzerník alebo tlačidlo Pauza, tlačidlá Elo - / Elo +, Auto Elo zap/vyp.

Spustenie:  python trening_okno.py
            python trening_okno.py --cas 1.0 --cas-sf 0.3    (bot premýšľa dlhšie)
            python trening_okno.py --od-zaciatku             (vymaže históriu grafov a najlepší výkon)
Potrebuje Stockfish (priečinok stockfish/) a python-chess.
"""

import argparse
import copy
import json
import math
import os
import random
import shutil
import threading
import time

import pygame

import ai
import databaza
import stockfish_hrac
import trening
from pravidla import novy_stav, vsetky_tahy, urob_tah, koniec_hry

PRIECINOK = os.path.dirname(os.path.abspath(__file__))
CESTA_VAH = os.path.join(PRIECINOK, "vahy.json")
PRIECINOK_ZALOH = os.path.join(PRIECINOK, "zalohy")
CESTA_NAJLEPSICH = os.path.join(PRIECINOK, "vahy_najlepsie.json")
CESTA_HISTORIE = os.path.join(PRIECINOK, "trening_stockfish.json")

STVOREC = 80
DOSKA = STVOREC * 8              # 640
SIRKA = 1280
VYSKA = 720
MAX_POLTAHOV = 300

SVETLA = (240, 217, 181)
TMAVA = (181, 136, 99)
POZADIE = (30, 30, 35)
FARBY_FIGUROK = {"n": (90, 200, 120), "b": (90, 160, 255), "r": (255, 170, 60), "q": (230, 90, 200)}
NAZVY = {"n": "kôň", "b": "strelec", "r": "veža", "q": "dáma"}
TEORIA = {"n": 3, "b": 3, "r": 5, "q": 9}


# ---------------------------------------------------------------------------
# Spoločné dáta medzi tréningovým vláknom a oknom
# ---------------------------------------------------------------------------

class Zdielane:
    def __init__(self):
        self.zamok = threading.Lock()
        self.stav = novy_stav()          # pozícia, ktorú práve kreslíme
        self.posledny_tah = None
        self.nasa_farba = "w"            # za ktorú farbu hrá náš bot
        self.historia = []               # jeden záznam za každú odohranú partiu
        self.elo = 0                     # aktuálna sila Stockfishu
        self.vysledky_urovne = []        # výsledky na aktuálnej úrovni (pre automatické Elo)
        self.auto_elo = True
        self.pauza = False
        self.bezi = True
        self.sprava = ""                 # text do stavového riadku (napr. chyba)
        self.najlepsi_vykon = None       # najlepší výkon bota v Elo (z jedného kontrolného bloku)
        self.v_bloku = 0                 # koľko partií je odohraných v aktuálnom kontrolnom bloku
        self.samohra_partii = 0          # koľko partií samohry sa odohralo v tomto spustení
        self.navraty = 0                 # koľkokrát sa tréning vrátil k najlepším váham


def vykon_elo(zaznamy):
    """Výkon bota v Elo: priemerné Elo súpera + korekcia podľa skóre.
    Je to rovnaký vzorec, aký sa používa pri výpočte "performance rating"."""
    skore = sum(z["vysledok"] for z in zaznamy) / len(zaznamy)
    skore = min(0.95, max(0.05, skore))      # pri 0 % alebo 100 % by vyšla nekonečná hodnota
    priemer_super = sum(z["elo_sf"] for z in zaznamy) / len(zaznamy)
    return round(priemer_super + 400 * math.log10(skore / (1 - skore)))


def odhad_elo(historia, poslednych=20):
    """Výkon z posledných partií (na graf a do hlavičky)."""
    zaznamy = historia[-poslednych:]
    if len(zaznamy) < 6:
        return None
    return vykon_elo(zaznamy)


def uloz_historiu(zdielane):
    with zdielane.zamok:
        data = {"elo": zdielane.elo, "najlepsi_vykon": zdielane.najlepsi_vykon, "historia": list(zdielane.historia)}
    docasny = CESTA_HISTORIE + ".tmp"
    with open(docasny, "w", encoding="utf-8") as subor:
        json.dump(data, subor, ensure_ascii=False)
    os.replace(docasny, CESTA_HISTORIE)


# ---------------------------------------------------------------------------
# Tréning (beží vo vlákne)
# ---------------------------------------------------------------------------

def pockaj_ak_pauza(zdielane):
    while zdielane.pauza and zdielane.bezi:
        time.sleep(0.1)


def hraj_partiu(zdielane, sf, tabulka, nasa_farba, args, nahoda):
    """Odohrá jednu partiu nášho bota proti Stockfishu.
    Vráti (pozície, výsledok z pohľadu bieleho) alebo None, keď sa okno zavrelo."""
    stav = novy_stav()
    with zdielane.zamok:
        zdielane.stav = stav
        zdielane.posledny_tah = None
        zdielane.nasa_farba = nasa_farba
    pozicie = []
    opakovania = {}

    for _ in range(MAX_POLTAHOV):
        pockaj_ak_pauza(zdielane)
        if not zdielane.bezi:
            return None
        pozicie.append("".join("".join(r) for r in stav.doska))
        tahy = vsetky_tahy(stav)
        koniec = koniec_hry(stav, tahy)
        if koniec == "mat":
            return pozicie, (0.0 if stav.na_tahu == "w" else 1.0)
        if koniec is not None:
            return pozicie, 0.5
        kluc = stav.kluc()
        opakovania[kluc] = opakovania.get(kluc, 0) + 1
        if opakovania[kluc] >= 3:
            return pozicie, 0.5                  # trojnásobné opakovanie = remíza

        if stav.na_tahu == nasa_farba:
            tah = databaza.tah_z_knihy(stav, nahoda)          # pestrejšie otvorenia
            if tah is None:
                # kópia, lebo hľadanie ťahov na chvíľu mení dosku a okno ju práve kreslí
                tah = ai.najlepsi_tah(stav.kopia(), tabulka, args.cas)
        else:
            tah = sf.tah(stav, args.cas_sf)
            if tah not in tahy:
                tah = nahoda.choice(tahy)        # pre istotu (nemalo by sa stať)

        stav = urob_tah(stav, tah)
        with zdielane.zamok:
            zdielane.stav = stav
            zdielane.posledny_tah = tah

    return pozicie, 0.5                          # príliš dlhá partia = remíza


def samohra(vahy, args, nahoda):
    """Niekoľko rýchlych partií bota proti sebe samému (rovnako ako v trening.py).
    Držia rozumné hodnoty figúrok, aby ich partie proti silnejšiemu Stockfishu
    nepokrivili, napríklad aby bot nezačal podceňovať pešiakov."""
    tabulka = ai.priprav_tabulku(vahy)
    for _ in range(args.samohra):
        pozicie, z_bieleho, _ = trening.hraj_partiu((tabulka, 0.1, 200, nahoda.random()))
        trening.uc_sa_z_partie(vahy, pozicie, z_bieleho, args.alfa, 0.7)
        vahy["partii"] = vahy.get("partii", 0) + 1


def nahrad(ciel, zdroj):
    """Prepíše obsah slovníka váh kópiou iného (počítadlo partií ostane)."""
    partii = ciel.get("partii", 0)
    ciel.clear()
    ciel.update(copy.deepcopy(zdroj))
    ciel["partii"] = partii


def treningove_vlakno(zdielane, sf, vahy, priemer, najlepsie, args):
    nahoda = random.Random()
    tabulka = ai.priprav_tabulku(priemer)
    blok = []                                                   # partie aktuálneho kontrolného bloku
    zaciatok_bloku = (copy.deepcopy(vahy), copy.deepcopy(priemer))   # váhy, s ktorými blok začal

    while zdielane.bezi:
        with zdielane.zamok:
            nasa_farba = "w" if len(zdielane.historia) % 2 == 0 else "b"    # farby sa striedajú
            elo = zdielane.elo
        sf.nastav_elo(elo)

        try:
            vysledok = hraj_partiu(zdielane, sf, tabulka, nasa_farba, args, nahoda)
        except Exception as chyba:
            zdielane.sprava = f"Chyba v partii: {chyba}"
            time.sleep(1)
            continue
        if vysledok is None:
            return
        pozicie, z_bieleho = vysledok
        nase_skore = z_bieleho if nasa_farba == "w" else 1 - z_bieleho

        # 1) učenie z partie so Stockfishom: TD(lambda) z pozícií bieleho aj čierneho
        trening.uc_sa_z_partie(vahy, pozicie, z_bieleho, args.alfa, 0.7)
        vahy["partii"] = vahy.get("partii", 0) + 1
        # 2) samohra, ktorá drží hodnoty figúrok v rozumných medziach
        if args.samohra > 0:
            samohra(vahy, args, nahoda)
            zdielane.samohra_partii += args.samohra
        # 3) priemer váh - s ním bot hrá ďalšiu partiu
        trening.posun_priemer(priemer, vahy, 1 / args.okno_priemeru)

        hodnoty, _ = trening.hodnoty_figurok(priemer)
        zaznam = {
            "elo_sf": elo,
            "vysledok": nase_skore,
            "farba": nasa_farba,
            "hodnoty": {t: round(hodnoty[t], 3) for t in "nbrq"},
        }

        # 4) kontrolný bod: porovnaj výkon posledného bloku partií s najlepším
        blok.append(zaznam)
        if len(blok) >= args.kontrola:
            vykon = vykon_elo(blok)
            if zdielane.najlepsi_vykon is None or vykon > zdielane.najlepsi_vykon:
                # najlepšie sú váhy, s ktorými blok začal (s nimi bot tento výkon dosiahol)
                najlepsie[0], najlepsie[1] = zaciatok_bloku
                trening.uloz(najlepsie[0], najlepsie[1], CESTA_NAJLEPSICH)
                zdielane.najlepsi_vykon = vykon
                zdielane.sprava = f"Nový najlepší výkon ~{vykon} Elo, váhy uložené do vahy_najlepsie.json"
            elif vykon < zdielane.najlepsi_vykon - args.tolerancia and najlepsie[0] is not None:
                nahrad(vahy, najlepsie[0])
                nahrad(priemer, najlepsie[1])
                zdielane.navraty += 1
                zdielane.sprava = (f"Výkon klesol na ~{vykon} Elo (najlepší ~{zdielane.najlepsi_vykon}), "
                                   f"vraciam najlepšie váhy")
                zaznam["navrat"] = True
            blok = []
            zaciatok_bloku = (copy.deepcopy(vahy), copy.deepcopy(priemer))
        zdielane.v_bloku = len(blok)

        trening.uloz(vahy, priemer, CESTA_VAH)
        tabulka = ai.priprav_tabulku(priemer)              # ďalšiu partiu hrá s novými váhami

        with zdielane.zamok:
            zdielane.historia.append(zaznam)
            zdielane.vysledky_urovne.append(nase_skore)
            # automatické zosilnenie Stockfishu
            posledne = zdielane.vysledky_urovne[-args.okno:]
            if zdielane.auto_elo and len(posledne) >= args.okno and sum(posledne) / len(posledne) >= 0.5:
                zdielane.elo = min(sf.max_elo, zdielane.elo + args.krok)
                zdielane.vysledky_urovne = []
                zdielane.sprava = f"Bot uhral aspoň 50 %, Stockfish zosilnený na {zdielane.elo} Elo"
        uloz_historiu(zdielane)


# ---------------------------------------------------------------------------
# Kreslenie
# ---------------------------------------------------------------------------

def nacitaj_obrazky():
    priecinok = os.path.join(PRIECINOK, "chess_pieces")
    for moznost in ("figurky", "chess_pieces"):
        if os.path.isdir(os.path.join(PRIECINOK, moznost)):
            priecinok = os.path.join(PRIECINOK, moznost)
            break
    obrazky = {}
    for pismeno in "PRNBQKprnbqk":
        farba = "w" if pismeno.isupper() else "b"
        nazov = os.path.join(priecinok, farba + pismeno.upper() + ".svg")
        obrazky[pismeno] = pygame.image.load_sized_svg(nazov, (STVOREC, STVOREC)).convert_alpha()
    return obrazky


def nakresli_dosku(screen, obrazky, stav, posledny_tah):
    for r in range(8):
        for s in range(8):
            farba = SVETLA if (r + s) % 2 == 0 else TMAVA
            pygame.draw.rect(screen, farba, (s * STVOREC, r * STVOREC, STVOREC, STVOREC))
    if posledny_tah is not None:
        zvyraznenie = pygame.Surface((STVOREC, STVOREC))
        zvyraznenie.set_alpha(80)
        zvyraznenie.fill((255, 230, 0))
        fr, fs, cr, cs = posledny_tah
        screen.blit(zvyraznenie, (fs * STVOREC, fr * STVOREC))
        screen.blit(zvyraznenie, (cs * STVOREC, cr * STVOREC))
    for r in range(8):
        for s in range(8):
            f = stav.doska[r][s]
            if f != ".":
                screen.blit(obrazky[f], (s * STVOREC, r * STVOREC))


def text(screen, font, retazec, x, y, farba=(220, 220, 220), stred=False):
    obr = font.render(retazec, True, farba)
    if stred:
        x = x - obr.get_width() // 2
    screen.blit(obr, (x, y))
    return obr


def zaokruhli_krok(rozsah, pocet=5):
    """Pekný krok osi (1, 2, 5, 10, 20, 50, ...), aby bolo zhruba `pocet` značiek."""
    surovy = rozsah / pocet if rozsah > 0 else 1
    rad = 10 ** math.floor(math.log10(surovy))
    for nasobok in (1, 2, 5, 10):
        if nasobok * rad >= surovy:
            return nasobok * rad
    return 10 * rad


def nakresli_graf(screen, fonty, plocha, serie, nadpis, popis_x, popis_y, referencie=None):
    """Čiarový graf. serie = zoznam (názov, farba, hodnoty); x = číslo partie (1, 2, 3, ...).
    referencie = {farba: hodnota} - vodorovné prerušované čiary (napr. šachová teória)."""
    font, maly = fonty
    pygame.draw.rect(screen, (40, 40, 48), plocha)
    text(screen, font, nadpis, plocha.left, plocha.top - 28, (255, 255, 255))

    # popisy osí: x pod grafom, y otočené o 90 stupňov vľavo
    text(screen, maly, popis_x, plocha.centerx, plocha.bottom + 22, stred=True)
    obr_y = pygame.transform.rotate(maly.render(popis_y, True, (220, 220, 220)), 90)
    screen.blit(obr_y, (plocha.left - 58, plocha.centery - obr_y.get_height() // 2))

    n = max((len(h) for _, _, h in serie), default=0)
    if n == 0:
        text(screen, maly, "zatiaľ žiadna odohraná partia", plocha.centerx, plocha.centery - 8, stred=True)
        return

    hodnoty = [v for _, _, h in serie for v in h if v is not None]
    if referencie:
        hodnoty += list(referencie.values())
    y_min, y_max = min(hodnoty), max(hodnoty)
    if y_max - y_min < 1e-9:
        y_min, y_max = y_min - 1, y_max + 1
    okraj = (y_max - y_min) * 0.1
    y_min, y_max = y_min - okraj, y_max + 3 * okraj        # hore viac miesta na legendu
    x_max = max(n, 2)

    def bod(i, v):          # i = číslo partie od 1
        x = plocha.left + (i - 1) / (x_max - 1) * plocha.width
        y = plocha.bottom - (v - y_min) / (y_max - y_min) * plocha.height
        return int(x), int(y)

    # značky na osi y
    krok = zaokruhli_krok(y_max - y_min)
    v = math.ceil(y_min / krok) * krok
    while v <= y_max:
        _, y = bod(1, v)
        pygame.draw.line(screen, (60, 60, 70), (plocha.left, y), (plocha.right, y))
        popis = f"{v:g}" if krok >= 1 else f"{v:.1f}"
        obr = maly.render(popis, True, (180, 180, 180))
        screen.blit(obr, (plocha.left - obr.get_width() - 6, y - obr.get_height() // 2))
        v += krok
    # značky na osi x
    krok_x = max(1, int(zaokruhli_krok(x_max - 1, 6)))
    i = krok_x
    while i <= x_max:
        x, _ = bod(i, y_min)
        pygame.draw.line(screen, (90, 90, 100), (x, plocha.bottom), (x, plocha.bottom + 4))
        text(screen, maly, str(i), x, plocha.bottom + 4, (180, 180, 180), stred=True)
        i += krok_x

    # referenčné (teoretické) hodnoty ako prerušované čiary
    for farba, hodnota in (referencie or {}).items():
        _, y = bod(1, hodnota)
        for x in range(plocha.left, plocha.right, 12):
            pygame.draw.line(screen, farba, (x, y), (min(x + 6, plocha.right), y), 1)

    # samotné čiary
    for nazov, farba, h in serie:
        body = [bod(i + 1, v) for i, v in enumerate(h) if v is not None]
        if len(body) >= 2:
            pygame.draw.lines(screen, farba, False, body, 2)
        elif len(body) == 1:
            pygame.draw.circle(screen, farba, body[0], 3)

    # osi a legenda
    pygame.draw.line(screen, (200, 200, 200), plocha.bottomleft, plocha.bottomright, 1)
    pygame.draw.line(screen, (200, 200, 200), plocha.bottomleft, plocha.topleft, 1)
    x = plocha.left + 8
    for nazov, farba, _ in serie:
        pygame.draw.rect(screen, farba, (x, plocha.top + 8, 12, 12))
        obr = maly.render(nazov, True, (230, 230, 230))
        screen.blit(obr, (x + 16, plocha.top + 4))
        x += obr.get_width() + 34


def nakresli_tlacidlo(screen, font, rect, popis, aktivne=False):
    pygame.draw.rect(screen, (90, 120, 90) if aktivne else (70, 70, 70), rect)
    obr = font.render(popis, True, (255, 255, 255))
    screen.blit(obr, (rect.centerx - obr.get_width() // 2, rect.centery - obr.get_height() // 2))


# ---------------------------------------------------------------------------
# Hlavný program
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Tréning bota proti Stockfishu s vizualizáciou")
    parser.add_argument("--cas", type=float, default=0.5, help="sekundy na ťah pre nášho bota")
    parser.add_argument("--cas-sf", type=float, default=0.2, help="sekundy na ťah pre Stockfish")
    parser.add_argument("--elo", type=int, default=None, help="začiatočné Elo Stockfishu")
    parser.add_argument("--krok", type=int, default=100, help="o koľko zvýšiť Elo po úspechu")
    parser.add_argument("--okno", type=int, default=10, help="z koľkých partií sa počíta úspech (50 %%)")
    parser.add_argument("--alfa", type=float, default=0.002, help="rýchlosť učenia")
    parser.add_argument("--okno-priemeru", type=int, default=50, help="z koľkých partií sa robí priemer váh")
    parser.add_argument("--samohra", type=int, default=10, help="partie samohry po každej partii so Stockfishom (0 = vypnuté)")
    parser.add_argument("--kontrola", type=int, default=20, help="po koľkých partiách sa porovnáva výkon s najlepším")
    parser.add_argument("--tolerancia", type=int, default=150, help="o koľko Elo môže výkon klesnúť pod najlepší")
    parser.add_argument("--od-zaciatku", action="store_true", help="vymazať históriu grafov a najlepší výkon, začať od najnižšieho Elo")
    args = parser.parse_args()

    sf = stockfish_hrac.spusti_stockfish()
    if sf is None:
        print("Bez Stockfishu sa tréning nedá spustiť.")
        return

    # váhy: pokračujeme z vahy.json, inak od nuly. Záloha s dátumom, nič sa neprepisuje.
    if os.path.exists(CESTA_VAH):
        os.makedirs(PRIECINOK_ZALOH, exist_ok=True)
        meno = time.strftime("vahy_%Y-%m-%d_%H-%M-%S.json")
        shutil.copyfile(CESTA_VAH, os.path.join(PRIECINOK_ZALOH, meno))
        print(f"Záloha váh: zalohy/{meno}")
    vahy, priemer = trening.nacitaj(CESTA_VAH)
    if vahy is None:
        print("vahy.json neexistuje, začínam od nulových váh (bot bude spočiatku veľmi slabý).")
        vahy = trening.kopia_vah(ai.prazdne_vahy())
        vahy["partii"] = 0
        priemer = trening.kopia_vah(vahy)

    zdielane = Zdielane()
    zdielane.elo = sf.min_elo
    if os.path.exists(CESTA_HISTORIE) and not args.od_zaciatku:
        with open(CESTA_HISTORIE, encoding="utf-8") as subor:
            data = json.load(subor)
        zdielane.historia = data.get("historia", [])
        zdielane.elo = data.get("elo", sf.min_elo)
        zdielane.najlepsi_vykon = data.get("najlepsi_vykon")
    najlepsie = [None, None]                         # [váhy, priemer] s najlepším výkonom
    if zdielane.najlepsi_vykon is not None:
        najlepsie[0], najlepsie[1] = trening.nacitaj(CESTA_NAJLEPSICH)
        if najlepsie[0] is None:
            zdielane.najlepsi_vykon = None           # súbor chýba, začneme merať odznova
    if args.elo is not None:
        zdielane.elo = args.elo
    zdielane.elo = max(sf.min_elo, min(sf.max_elo, zdielane.elo))

    pygame.init()
    screen = pygame.display.set_mode((SIRKA, VYSKA))
    pygame.display.set_caption("Tréning proti Stockfishu")
    clock = pygame.time.Clock()
    obrazky = nacitaj_obrazky()
    font_velky = pygame.font.SysFont("Arial", 26, bold=True)
    font = pygame.font.SysFont("Arial", 20)
    maly = pygame.font.SysFont("Arial", 16)

    x0 = DOSKA + 30
    pauza_btn = pygame.Rect(x0, 98, 120, 32)
    minus_btn = pygame.Rect(x0 + 130, 98, 100, 32)
    plus_btn = pygame.Rect(x0 + 240, 98, 100, 32)
    auto_btn = pygame.Rect(x0 + 350, 98, 240, 32)
    graf1 = pygame.Rect(x0 + 60, 188, SIRKA - x0 - 80, 192)
    graf2 = pygame.Rect(x0 + 60, 460, SIRKA - x0 - 80, 195)

    vlakno = threading.Thread(target=treningove_vlakno, args=(zdielane, sf, vahy, priemer, najlepsie, args), daemon=True)
    vlakno.start()

    while zdielane.bezi:
        clock.tick(30)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                zdielane.bezi = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
                zdielane.pauza = not zdielane.pauza
            elif event.type == pygame.MOUSEBUTTONDOWN:
                mx, my = event.pos
                with zdielane.zamok:
                    if pauza_btn.collidepoint(mx, my):
                        zdielane.pauza = not zdielane.pauza
                    elif minus_btn.collidepoint(mx, my) or plus_btn.collidepoint(mx, my):
                        zmena = args.krok if plus_btn.collidepoint(mx, my) else -args.krok
                        zdielane.elo = max(sf.min_elo, min(sf.max_elo, zdielane.elo + zmena))
                        zdielane.vysledky_urovne = []
                        zdielane.sprava = f"Elo Stockfishu od ďalšej partie: {zdielane.elo}"
                    elif auto_btn.collidepoint(mx, my):
                        zdielane.auto_elo = not zdielane.auto_elo

        with zdielane.zamok:
            stav = zdielane.stav
            posledny_tah = zdielane.posledny_tah
            nasa_farba = zdielane.nasa_farba
            historia = list(zdielane.historia)
            elo = zdielane.elo
            uroven = list(zdielane.vysledky_urovne)

        screen.fill(POZADIE)
        nakresli_dosku(screen, obrazky, stav, posledny_tah)

        # pod doskou: kto je kto a výsledky posledných partií (zelená výhra, sivá remíza, červená prehra)
        farba_text = "bielymi (dole)" if nasa_farba == "w" else "čiernymi (hore)"
        text(screen, font, f"Partia {len(historia) + 1}: náš bot hrá {farba_text}", 10, DOSKA + 8)
        x = 10
        for z in historia[-40:]:
            farba = (80, 200, 90) if z["vysledok"] == 1 else (150, 150, 150) if z["vysledok"] == 0.5 else (220, 70, 70)
            pygame.draw.rect(screen, farba, (x, DOSKA + 44, 12, 18))
            x += 15
        vyhry = sum(1 for z in historia if z["vysledok"] == 1)
        remizy = sum(1 for z in historia if z["vysledok"] == 0.5)
        prehry = len(historia) - vyhry - remizy
        text(screen, maly, f"výhry {vyhry}, remízy {remizy}, prehry {prehry}", x + 8, DOSKA + 45)

        # hlavička vpravo
        text(screen, font_velky, "Náš bot proti Stockfishu", x0, 10, (255, 255, 255))
        odhad = odhad_elo(historia)
        odhad_text = f"~{odhad}" if odhad is not None else "?"
        na_urovni = f"{sum(uroven):g}/{len(uroven)}" if uroven else "0/0"
        text(screen, font, f"Stockfish {elo} Elo   |   na tejto úrovni {na_urovni}   |   odhad Elo bota {odhad_text}", x0, 44)
        najlepsi_text = f"~{zdielane.najlepsi_vykon}" if zdielane.najlepsi_vykon is not None else "?"
        text(screen, maly, f"najlepší výkon {najlepsi_text}   |   do kontroly {args.kontrola - zdielane.v_bloku}   |   "
                           f"partie samohry: {zdielane.samohra_partii}   |   návraty k najlepším: {zdielane.navraty}", x0, 72)
        nakresli_tlacidlo(screen, font, pauza_btn, "Pokračuj" if zdielane.pauza else "Pauza", zdielane.pauza)
        nakresli_tlacidlo(screen, font, minus_btn, f"Elo -{args.krok}")
        nakresli_tlacidlo(screen, font, plus_btn, f"Elo +{args.krok}")
        nakresli_tlacidlo(screen, font, auto_btn, "Auto Elo: " + ("zapnuté" if zdielane.auto_elo else "vypnuté"), zdielane.auto_elo)
        if zdielane.sprava:
            text(screen, maly, zdielane.sprava, x0, 136, (255, 220, 0))

        # graf 1: hodnoty figúrok
        serie = [(NAZVY[t], FARBY_FIGUROK[t], [z["hodnoty"][t] for z in historia]) for t in "nbrq"]
        referencie = {FARBY_FIGUROK[t]: TEORIA[t] for t in "nbrq"}
        nakresli_graf(screen, (font, maly), graf1, serie, "Naučené hodnoty figúrok (prerušovane = teória)",
                      "odohrané partie", "hodnota (pešiak = 1)", referencie)

        # graf 2: Elo Stockfishu a odhad Elo nášho bota
        odhady = [odhad_elo(historia[:i + 1]) for i in range(len(historia))]
        serie = [("Elo Stockfishu", (255, 170, 60), [z["elo_sf"] for z in historia]),
                 ("odhad Elo bota (posl. 20 partií)", (90, 200, 255), odhady)]
        referencie = {}
        if zdielane.najlepsi_vykon is not None:
            referencie[(120, 220, 120)] = zdielane.najlepsi_vykon
        nakresli_graf(screen, (font, maly), graf2, serie, "Sila súpera a odhad sily bota (zelená = najlepší výkon)",
                      "odohrané partie", "Elo", referencie)

        pygame.display.flip()

    vlakno.join(timeout=3)
    sf.zavri()
    pygame.quit()


if __name__ == "__main__":
    main()

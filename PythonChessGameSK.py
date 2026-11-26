import os
import threading

import pygame

import ai
import databaza
import stockfish_hrac
from pravidla import novy_stav, vsetky_tahy, urob_tah, je_sach, koniec_hry, farba_figurky

pygame.init()

# --- Konštanty (veci, ktoré sa nemenia) ---
STVOREC = 100
DOSKA = STVOREC * 8          # 800 - rozmer dosky (šírka aj výška)
PANEL = 200                  # šírka bočného panelu
SIRKA = DOSKA + PANEL        # celková šírka okna
VYSKA = DOSKA                # výška okna = výška dosky
CAS_NA_TAH = 1.5             # koľko sekúnd premýšľa počítač nad jedným ťahom
CAS_STOCKFISH = 0.5          # koľko sekúnd premýšľa Stockfish
KROK_ELO = 100               # o koľko sa mení sila Stockfishu tlačidlami - a +
CASY = [1, 3, 5, 10, 15, 30, 60, None]   # hrací čas v minútach na hráča, None = bez časového limitu

# Farby políčok (RGB)
SVETLA = (240, 217, 181)        # svetlé pole
TMAVA  = (181, 136, 99)         # tmavé pole

pismo = pygame.font.SysFont("Arial", 60)
male_pismo = pygame.font.SysFont("Arial", 40)
mini_pismo = pygame.font.SysFont("Arial", 26)
info_pismo = pygame.font.SysFont("Arial", 22)

screen = pygame.display.set_mode((SIRKA, VYSKA))
pygame.display.set_caption("Python Chess")
clock = pygame.time.Clock()

# priečinok, v ktorom leží tento súbor (aby hra fungovala, nech ju spustíš odkiaľkoľvek)
PRIECINOK = os.path.dirname(os.path.abspath(__file__))

# obrázky figúrok: v repozitári je priečinok chess_pieces, doma možno figurky
priecinok_figurok = os.path.join(PRIECINOK, "chess_pieces")
for moznost in ("figurky", "chess_pieces"):
    if os.path.isdir(os.path.join(PRIECINOK, moznost)):
        priecinok_figurok = os.path.join(PRIECINOK, moznost)
        break

obrazky = {}                          # prázdny slovník, naplníme ho
for pismeno in "PRNBQKprnbqk":        # prejdi všetkých 12 písmen
    if pismeno.isupper():
        farba = "w"
    else:
        farba = "b"
    nazov = os.path.join(priecinok_figurok, farba + pismeno.upper() + ".svg")   # napr. figurky/wP.svg
    obr = pygame.image.load_sized_svg(nazov, (STVOREC, STVOREC))
    obr = obr.convert_alpha()
    obrazky[pismeno] = obr

# --- Počítačový súper ---
# "rucny" = klasické šachové hodnoty, "naucny" = váhy, ktoré sa bot naučil sám (trening.py)
tabulky_pc = {"rucny": ai.priprav_tabulku(ai.rucne_vahy())}
naucene_vahy = ai.nacitaj_vahy(os.path.join(PRIECINOK, "vahy.json"))
if naucene_vahy is not None:
    tabulky_pc["naucny"] = ai.priprav_tabulku(naucene_vahy)
# váhy s najlepším výkonom z tréningu proti Stockfishu (trening_okno.py)
najlepsie_vahy = ai.nacitaj_vahy(os.path.join(PRIECINOK, "vahy_najlepsie.json"))
if najlepsie_vahy is not None:
    tabulky_pc["najlepsi"] = ai.priprav_tabulku(najlepsie_vahy)

# Stockfish (ak je stiahnutý v priečinku stockfish/ a je nainštalovaný python-chess)
sf = stockfish_hrac.spusti_stockfish()

MOZNOSTI_HRACA = ["clovek"] + list(tabulky_pc.keys())     # medzi týmito sa prepína tlačidlom
if sf is not None:
    MOZNOSTI_HRACA.append("stockfish")
NAZVY_HRACOV = {"clovek": "Človek", "rucny": "PC ručný", "naucny": "PC naučený", "najlepsi": "PC najlepší",
                "stockfish": "Stockfish"}


def nakresli_dosku():
    for riadok in range(8):             # 0 až 7 (osem riadkov)
        for stlpec in range(8):         # 0 až 7 (osem stĺpcov)
            # striedanie farieb: keď je súčet párny -> svetlá, inak tmavá
            if (riadok + stlpec) % 2 == 0:
                farba = SVETLA
            else:
                farba = TMAVA
            # obdĺžnik: (x, y, šírka, výška)
            x = stlpec * STVOREC
            y = riadok * STVOREC
            pygame.draw.rect(screen, farba, (x, y, STVOREC, STVOREC))

def nakresli_figurku():
    for riadok in range(8):             # 0 až 7 (osem riadkov)
        for stlpec in range(8):         # 0 až 7 (osem stĺpcov)
            figurka = stav.doska[riadok][stlpec]
            if figurka != ".":  # Podmienka vykreslenia
                obrazok = obrazky[figurka]
                x = stlpec * STVOREC
                y = riadok * STVOREC
                screen.blit(obrazok, (x, y))

def nakresli_vyber():
    if vybrane is None:
        return
    riadok, stlpec = vybrane
    x = stlpec * STVOREC
    y = riadok * STVOREC
    pygame.draw.rect(screen, (0, 150, 0), (x, y, STVOREC, STVOREC), 2)

def nakresli_moznosti():
    if vybrane is None:
        return
    zvyraznenie = pygame.Surface((STVOREC, STVOREC))   # malá plocha veľkosti políčka
    zvyraznenie.set_alpha(50)                          # priehľadnosť: 0 = neviditeľné, 255 = plné
    zvyraznenie.fill((0, 200, 0))                       # vyplň zelenou

    # legalne = všetky legálne ťahy (aj rošáda a en passant), vyberieme tie z vybraného políčka
    for fr, fs, cr, cs in legalne:
        if (fr, fs) == vybrane:
            screen.blit(zvyraznenie, (cs * STVOREC, cr * STVOREC))

def nakresli_posledny_tah():
    # žlté podfarbenie, odkiaľ a kam išiel posledný ťah (hlavne aby bolo vidno ťah počítača)
    if posledny_tah is None:
        return
    fr, fs, cr, cs = posledny_tah
    zvyraznenie = pygame.Surface((STVOREC, STVOREC))
    zvyraznenie.set_alpha(80)
    zvyraznenie.fill((255, 230, 0))
    screen.blit(zvyraznenie, (fs * STVOREC, fr * STVOREC))
    screen.blit(zvyraznenie, (cs * STVOREC, cr * STVOREC))

def nakresli_koniec():
    if koniec is None:
        return
    pruh = pygame.Surface((DOSKA, 100))    # široký ako doska, vysoký 100 px
    pruh.set_alpha(200)                     # dosť nepriehľadný, nech text vynikne
    pruh.fill((0, 0, 0))                    # čierny podklad
    screen.blit(pruh, (0, VYSKA // 2 - 50)) # zvisle na stred (polovica výšky mínus pol pruhu)
    obrazok = pismo.render(koniec, True, (255, 255, 255))
    sirka = obrazok.get_width()
    vyska = obrazok.get_height()
    x = DOSKA // 2 - sirka // 2
    y = VYSKA // 2 - vyska // 2
    screen.blit(obrazok, (x, y))

def nakresli_sach():
    # v šachu môže byť len ten, kto je na ťahu
    if je_sach(stav.doska, stav.na_tahu):
        if stav.na_tahu == "w":
            kral = "K"
        else:
            kral = "k"
        # nájdi kráľa na doske a zvýrazni jeho políčko
        for r in range(8):
            for s in range(8):
                if stav.doska[r][s] == kral:
                    x = s * STVOREC
                    y = r * STVOREC
                    pygame.draw.rect(screen, (200, 0, 0), (x, y, STVOREC, STVOREC), 2)

def nakresli_na_tahu():
    if stav.na_tahu == "w":
        # biely je dole - pruh dole
        pygame.draw.rect(screen, (0, 200, 0), (0, VYSKA - 4, DOSKA, 4))
    else:
        # čierny je hore - pruh hore
        pygame.draw.rect(screen, (0, 200, 0), (0, 0, DOSKA, 4))

def nakresli_tlacidlo(rect, text):
    pygame.draw.rect(screen, (70, 70, 70), rect)
    obr = mini_pismo.render(text, True, (255, 255, 255))
    tx = rect.centerx - obr.get_width() // 2
    ty = rect.centery - obr.get_height() // 2
    screen.blit(obr, (tx, ty))

def nakresli_text_v_paneli(text, y, farba=(200, 200, 200), font=None):
    if font is None:
        font = mini_pismo
    obr = font.render(text, True, farba)
    screen.blit(obr, (DOSKA + PANEL // 2 - obr.get_width() // 2, y))

def format_casu(cas):
    if cas is None:
        return "--:--"                  # hra bez časového limitu
    sekundy = int(cas)
    return f"{sekundy // 60}:{sekundy % 60:02d}"

def popis_casu(minuty):
    if minuty is None:
        return "bez limitu"
    return f"{minuty} min"

def zaciatocny_cas():
    # čas na hráča v sekundách podľa nastavenia (None = bez limitu)
    minuty = CASY[cas_index]
    if minuty is None:
        return None
    return minuty * 60.0

def nakresli_cas():
    # čierny - úplne hore, vycentrovaný
    text_b = format_casu(cas_b)
    obr_b = pismo.render(text_b, True, (255, 255, 255))
    xb = DOSKA + PANEL // 2 - obr_b.get_width() // 2
    screen.blit(obr_b, (xb, 20))

    # biely - úplne dole, vycentrovaný
    text_w = format_casu(cas_w)
    obr_w = pismo.render(text_w, True, (255, 255, 255))
    xw = DOSKA + PANEL // 2 - obr_w.get_width() // 2
    yw = VYSKA - 20 - obr_w.get_height()
    screen.blit(obr_w, (xw, yw))

    # Restart - vertikálne v strede panelu
    pygame.draw.rect(screen, (70, 70, 70), restart_btn)
    text_btn = male_pismo.render("Restart", True, (255, 255, 255))
    tx = restart_btn.centerx - text_btn.get_width() // 2
    ty = restart_btn.centery - text_btn.get_height() // 2
    screen.blit(text_btn, (tx, ty))

    # nastavenie hracieho času (kliknutím sa prepína)
    nakresli_tlacidlo(cas_btn, "Čas: " + popis_casu(CASY[cas_index]))
    if hra_bezi and CASY[cas_index] != cas_partie:
        nakresli_text_v_paneli("platí od Restartu", cas_btn.bottom + 2, (255, 220, 0), info_pismo)

def nakresli_elo(farba, minus_btn, plus_btn):
    # pod tlačidlom Stockfishu: [-] Elo [+]
    if hraci[farba] != "stockfish":
        return
    nakresli_tlacidlo(minus_btn, "-")
    nakresli_tlacidlo(plus_btn, "+")
    obr = mini_pismo.render(f"Elo {sf_elo[farba]}", True, (255, 255, 255))
    screen.blit(obr, (DOSKA + PANEL // 2 - obr.get_width() // 2, minus_btn.centery - obr.get_height() // 2))

def nakresli_hracov():
    # kto hrá za čierneho (hore) a za bieleho (dole) - kliknutím sa prepína
    nakresli_text_v_paneli("Čierny:", cierny_btn.top - 32)
    nakresli_tlacidlo(cierny_btn, NAZVY_HRACOV[hraci["b"]])
    nakresli_elo("b", cierny_minus, cierny_plus)
    nakresli_text_v_paneli("Biely:", biely_btn.top - 32)
    nakresli_tlacidlo(biely_btn, NAZVY_HRACOV[hraci["w"]])
    nakresli_elo("w", biely_minus, biely_plus)

    # odkiaľ bol posledný ťah počítača (kniha otvorení, databáza koncoviek, alebo minimax)
    if posledny_zdroj is not None:
        nakresli_text_v_paneli("Posledný ťah PC:", restart_btn.bottom + 20, font=info_pismo)
        nakresli_text_v_paneli(posledny_zdroj, restart_btn.bottom + 46, (255, 255, 255), info_pismo)

    pc_na_tahu = hraci[stav.na_tahu] != "clovek"
    if pc_na_tahu and pc_vlakno is not None and pc_vlakno.is_alive() and koniec is None:
        if stav.na_tahu == "b":
            nakresli_text_v_paneli("PC premýšľa...", cierny_minus.bottom + 8, (255, 220, 0))
        else:
            nakresli_text_v_paneli("PC premýšľa...", biely_btn.top - 66, (255, 220, 0))

def vykonaj_tah(tah):
    # global = meníme premenné z hlavnej časti programu, nie nové lokálne
    global stav, legalne, vybrane, koniec, hra_bezi, posledny_tah, otvorenie
    stav = urob_tah(stav, tah)          # nový stav (rošádu, en passant aj premenu rieši pravidla.py)
    nazov = databaza.nazov_otvorenia(stav)
    if nazov is not None:
        otvorenie = nazov               # pamätáme si posledné pomenované otvorenie
    legalne = vsetky_tahy(stav)         # ťahy, ktoré má teraz súper
    vybrane = None
    hra_bezi = True
    posledny_tah = tah
    vysledok = koniec_hry(stav, legalne)
    if vysledok == "mat":
        koniec = "MAT - vyhral " + ("cierny" if stav.na_tahu == "w" else "biely")
    elif vysledok == "pat":
        koniec = "PAT - remiza"
    elif vysledok == "material":
        koniec = "REMIZA - malo figurok"

def pc_premysla(kopia_stavu, hrac, elo, vysledok):
    # beží v samostatnom vlákne, aby okno počas premýšľania nezamrzlo
    if hrac == "stockfish":
        sf.nastav_elo(elo)
        vysledok["zdroj"] = f"Stockfish, Elo {elo}"
        vysledok["tah"] = sf.tah(kopia_stavu, CAS_STOCKFISH)
        return

    # náš bot: 1) kniha otvorení, 2) databáza koncoviek na Lichess, 3) až potom vlastné premýšľanie
    tabulka = tabulky_pc[hrac]
    tah = databaza.tah_z_knihy(kopia_stavu)
    if tah is not None:
        vysledok["zdroj"] = "kniha otvorení"
    else:
        info = {}
        tah = databaza.tah_z_tablebazy(kopia_stavu, info)
        if tah is not None:
            vysledok["zdroj"] = "koncovky: " + info["vysledok"]
        else:
            info = {}
            tah = ai.najlepsi_tah(kopia_stavu, tabulka, CAS_NA_TAH, info=info)
            if info["hlbka"] > 0:
                vysledok["zdroj"] = f"minimax, hĺbka {info['hlbka']}"
            else:
                vysledok["zdroj"] = "jediný možný ťah"
    vysledok["tah"] = tah


stav = novy_stav()                 # doska, kto je na ťahu, rošády, en passant
legalne = vsetky_tahy(stav)        # legálne ťahy hráča na ťahu
hra_bezi = False      # časovač beží až po prvom ťahu
cas_index = CASY.index(10)      # predvolený čas: 10 minút
cas_partie = CASY[cas_index]    # s akým časom sa hrá práve rozohraná partia
cas_w = zaciatocny_cas()        # biely - zostávajúci čas v sekundách (None = bez limitu)
cas_b = zaciatocny_cas()        # čierny
running = True
vybrane = None
posledny_tah = None
posledny_zdroj = None   # odkiaľ bol posledný ťah počítača (text do panelu)
otvorenie = None        # názov otvorenia, ak je pozícia v databáze pomenovaných otvorení
koniec = None      # kým hra beží; keď skončí, dáme sem text výsledku

# kto hrá za ktorú farbu: "clovek", "rucny" alebo "naucny"
hraci = {"w": "clovek", "b": "naucny" if "naucny" in tabulky_pc else "rucny"}
if sf is not None:
    sf_elo = {"w": sf.min_elo, "b": sf.min_elo}     # sila Stockfishu za každú farbu
else:
    sf_elo = {"w": 0, "b": 0}
pc_vlakno = None       # vlákno, v ktorom práve premýšľa počítač
pc_vysledok = {}       # sem vlákno zapíše vybraný ťah
pc_pre_stav = None     # pre ktorý stav počítač premýšľa (keby medzitým niekto dal Restart)

restart_btn = pygame.Rect(DOSKA + PANEL // 2 - 80, VYSKA // 2 - 25, 160, 50)
cas_btn = pygame.Rect(DOSKA + 10, restart_btn.top - 64, PANEL - 20, 40)
cierny_btn = pygame.Rect(DOSKA + 10, 150, PANEL - 20, 44)
biely_btn = pygame.Rect(DOSKA + 10, VYSKA - 180, PANEL - 20, 44)
# malé tlačidlá na silu Stockfishu (pod tlačidlom hráča, kreslia sa len pri Stockfishe)
cierny_minus = pygame.Rect(DOSKA + 10, cierny_btn.bottom + 6, 36, 32)
cierny_plus = pygame.Rect(DOSKA + PANEL - 46, cierny_btn.bottom + 6, 36, 32)
biely_minus = pygame.Rect(DOSKA + 10, biely_btn.bottom + 6, 36, 32)
biely_plus = pygame.Rect(DOSKA + PANEL - 46, biely_btn.bottom + 6, 36, 32)

while running:
    ms = clock.tick(60)
    sekundy = ms / 1000
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.MOUSEBUTTONDOWN:
            mysx, mysy = pygame.mouse.get_pos()
            if restart_btn.collidepoint(mysx, mysy):
                stav = novy_stav()
                legalne = vsetky_tahy(stav)
                vybrane = None
                posledny_tah = None
                posledny_zdroj = None
                otvorenie = None
                koniec = None
                hra_bezi = False
                cas_partie = CASY[cas_index]
                cas_w = zaciatocny_cas()
                cas_b = zaciatocny_cas()
            elif cas_btn.collidepoint(mysx, mysy):
                # ďalší hrací čas v poradí; ak sa ešte nehrá, platí hneď, inak od Restartu
                cas_index = (cas_index + 1) % len(CASY)
                if not hra_bezi:
                    cas_partie = CASY[cas_index]
                    cas_w = zaciatocny_cas()
                    cas_b = zaciatocny_cas()
            elif cierny_btn.collidepoint(mysx, mysy) or biely_btn.collidepoint(mysx, mysy):
                # prepni na ďalšiu možnosť v poradí (človek -> PC ručný -> PC naučený -> človek)
                farba = "b" if cierny_btn.collidepoint(mysx, mysy) else "w"
                index = MOZNOSTI_HRACA.index(hraci[farba])
                hraci[farba] = MOZNOSTI_HRACA[(index + 1) % len(MOZNOSTI_HRACA)]
                vybrane = None
            elif sf is not None and (cierny_minus.collidepoint(mysx, mysy) or cierny_plus.collidepoint(mysx, mysy)) and hraci["b"] == "stockfish":
                zmena = KROK_ELO if cierny_plus.collidepoint(mysx, mysy) else -KROK_ELO
                sf_elo["b"] = max(sf.min_elo, min(sf.max_elo, sf_elo["b"] + zmena))
            elif sf is not None and (biely_minus.collidepoint(mysx, mysy) or biely_plus.collidepoint(mysx, mysy)) and hraci["w"] == "stockfish":
                zmena = KROK_ELO if biely_plus.collidepoint(mysx, mysy) else -KROK_ELO
                sf_elo["w"] = max(sf.min_elo, min(sf.max_elo, sf_elo["w"] + zmena))
            elif koniec is None and hraci[stav.na_tahu] == "clovek":
                stlpec = mysx // STVOREC
                riadok = mysy // STVOREC
                if riadok < 8 and stlpec < 8:
                    klik = stav.doska[riadok][stlpec]
                    vlastna = klik != "." and farba_figurky(klik) == stav.na_tahu
                    if vybrane is not None and (vybrane[0], vybrane[1], riadok, stlpec) in legalne:
                        vykonaj_tah((vybrane[0], vybrane[1], riadok, stlpec))
                    elif vlastna:
                        vybrane = (riadok, stlpec)      # výber (alebo prepnutie na inú vlastnú figúrku)
                    else:
                        vybrane = None

    # --- ťah počítača ---
    if koniec is None and hraci[stav.na_tahu] != "clovek":
        if pc_vlakno is None:
            pc_vysledok = {}
            pc_pre_stav = stav
            # počítač dostane kópiu, aby pri skúšaní ťahov nemenil dosku, ktorú práve kreslíme
            pc_vlakno = threading.Thread(target=pc_premysla, args=(stav.kopia(), hraci[stav.na_tahu], sf_elo[stav.na_tahu], pc_vysledok), daemon=True)
            pc_vlakno.start()
        elif not pc_vlakno.is_alive():
            if pc_pre_stav is stav and pc_vysledok.get("tah") is not None:
                vykonaj_tah(pc_vysledok["tah"])
                posledny_zdroj = pc_vysledok["zdroj"]
            pc_vlakno = None

    nakresli_dosku()
    pygame.draw.rect(screen, (50, 50, 55), (DOSKA, 0, PANEL, VYSKA))
    nakresli_cas()
    nakresli_hracov()
    if stav.na_tahu == "w":
        titulok = "Na tahu: biely"
    else:
        titulok = "Na tahu: cierny"
    if otvorenie is not None:
        titulok = titulok + "   |   " + otvorenie
    if koniec is None and hra_bezi and cas_w is not None:
        if stav.na_tahu == "w":
            cas_w = cas_w - sekundy
        else:
            cas_b = cas_b - sekundy
        if cas_w <= 0:
            koniec = "CAS VYPRSAL - vyhral cierny"
        if cas_b <= 0:
            koniec = "CAS VYPRSAL - vyhral biely"
    pygame.display.set_caption(titulok)
    nakresli_posledny_tah()
    nakresli_sach()
    nakresli_na_tahu()
    nakresli_moznosti()
    nakresli_figurku()
    nakresli_vyber()
    nakresli_koniec()

    pygame.display.flip()

pygame.quit()
if sf is not None:
    sf.zavri()
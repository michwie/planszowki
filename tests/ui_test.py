"""Testy interfejsu Planszomatu (Playwright + atrapa Firebase z tests/fbmock.js).

Uruchomienie:  python3 tests/ui_test.py
Zmienna CHROME może wskazać przeglądarkę (domyślnie Chromium z Playwrighta).
"""
import json, os, shutil, sys, tempfile, traceback
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "app/src/main/assets/www"
DAY = 86400000
NOW = 1794600000000

def build_site():
    d = Path(tempfile.mkdtemp(prefix="planszomat-ui-"))
    shutil.copytree(WWW, d / "www", ignore=shutil.ignore_patterns("vendor"))
    v = d / "www/vendor"; v.mkdir()
    shutil.copy(ROOT / "tests/fbmock.js", v / "firebase-app-compat.js")
    (v / "firebase-auth-compat.js").write_text(" ")
    (v / "firebase-firestore-compat.js").write_text(" ")
    if (WWW / "vendor/fonts").exists():
        shutil.copytree(WWW / "vendor/fonts", v / "fonts")
    return d / "www/index.html"

def play(gid, name, at, scores, by="uA"):
    return {"gameId": gid, "gameName": name, "at": at, "mode": "max", "scores": scores,
            "winners": [s["p"] for s in scores if s.get("win")],
            "viewers": sorted({s["uid"] for s in scores if s.get("uid")} | {by}), "createdBy": by, "exps": []}

# 1x1 JPEG
JPG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbd3ffd9")

M = {"p": "Michał", "uid": "uA"}
K = {"p": "Kasia", "uid": "uK"}

def seed(cur="a@x", role_k="player", verified=True):
    return {"docs": {
        "groups/G1": {"name": "Dom", "ownerId": "uA", "members": {"uA": "owner", "uK": role_k},
                      "memberIds": ["uA", "uK"], "memberNames": {"uA": "Michał", "uK": "Kasia stara"}, "createdAtMs": 1},
        "groups/G1/shelf/main": {"games": [{"id": "a1", "name": "Azul"}, {"id": "w1", "name": "Wiedźmin", "exps": [{"id": "e1", "name": "Magowie"}]},
                                            {"id": "c1", "name": "Catan"}], "players": ["Marta <3"], "editorCode": "A", "playerCode": "B"},
        "groups/G1/plays/p1": play("a1", "Azul", NOW - 3 * DAY, [dict(M, pts=10, win=True), dict(K, pts=7, win=False)]),
        "groups/G1/plays/p2": play("a1", "Azul", NOW - 2 * DAY, [dict(M, pts=5, win=False), dict(K, pts=9, win=True)]),
        "groups/G1/plays/p3": play("w1", "Wiedźmin", NOW - DAY, [dict(M, pts=3, win=True), {"p": "Marta <3", "pts": 1, "win": False}]),
        "registrations/uA": {"name": "Michał", "at": 1},
        "registrations/uK": {"name": "Kasia Nowak", "at": 1},
    }, "users": {
        "a@x": {"uid": "uA", "email": "a@x", "pass": "haslo123", "displayName": "Michał", "verified": verified},
        "k@x": {"uid": "uK", "email": "k@x", "pass": "haslo123", "displayName": "Kasia Nowak"},
    }, "cur": cur}

class Ctx:
    def __init__(self, browser, url):
        self.b, self.url = browser, url
    def open(self, data):
        pg = self.b.new_page(viewport={"width": 390, "height": 844})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.goto(self.url)
        pg.evaluate("s => { localStorage.clear(); localStorage.setItem('__fbmock', s); localStorage.setItem('pl-tour-uA', '1'); localStorage.setItem('pl-tour-uK', '1'); }", json.dumps(data))
        pg.reload(); pg.wait_for_timeout(1500)
        return pg

def docs(pg):
    return pg.evaluate("JSON.parse(localStorage.getItem('__fbmock')).docs")

def visible(pg, sel):
    return pg.is_visible(sel)

TESTS = []
def test(fn): TESTS.append(fn); return fn

@test
def ekran_logowania_i_logowanie(c):
    pg = c.open(seed(cur=None))
    assert visible(pg, "#authView"), "brak ekranu logowania"
    pg.fill("#aEmail", "a@x"); pg.fill("#aPass", "zle-haslo"); pg.click("#aSubmit"); pg.wait_for_timeout(400)
    assert pg.inner_text("#aErr").strip(), "brak komunikatu o złym haśle"
    pg.fill("#aPass", "haslo123"); pg.click("#aSubmit"); pg.wait_for_timeout(1200)
    assert visible(pg, "#appView"), "po zalogowaniu nie widać aplikacji"
    return pg

@test
def niepotwierdzony_email_zatrzymuje(c):
    pg = c.open(seed(verified=False))
    assert visible(pg, "#verifyView"), "konto bez potwierdzenia powinno widzieć ekran potwierdzenia"
    assert not visible(pg, "#appView"), "aplikacja nie może być dostępna bez potwierdzenia"
    return pg

@test
def ekran_startowy(c):
    pg = c.open(seed())
    assert visible(pg, "#v-home"), "po starcie powinien być ekran startowy"
    assert not pg.query_selector_all("#tabbar .tb.on"), "na ekranie startowym żadna zakładka nie jest zaznaczona"
    t = pg.inner_text("#drawStats")
    assert "Azul" in t and "Catan" in t, "statystyki: " + t
    return pg

@test
def losowanie(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=draw]"); pg.wait_for_timeout(200)
    pg.click("#drawBtn"); pg.wait_for_timeout(4500)
    t = pg.inner_text("#stage")
    assert any(n in t for n in ("Azul", "Wiedźmin", "Catan")), "nic nie wylosowano: " + t
    return pg

@test
def dodanie_wyniku(c):
    pg = c.open(seed())
    before = len([k for k in docs(pg) if "/plays/" in k])
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(200)
    pg.click("#addResult"); pg.wait_for_timeout(300)
    pg.select_option("#rfGame", "G1|c1")
    pg.select_option("#rfPick", "u:uA"); pg.fill("#rfPlayers .pl >> nth=0 >> input", "12")
    pg.fill("#rfNewPl", "Zosia"); pg.press("#rfNewPl", "Enter"); pg.fill("#rfPlayers .pl >> nth=1 >> input", "8")
    assert "Michał" in pg.inner_text("#rfPreview"), "podgląd zwycięzcy: " + pg.inner_text("#rfPreview")
    pg.click("#rfSave"); pg.wait_for_timeout(600)
    d = docs(pg)
    plays = {k: v for k, v in d.items() if "/plays/" in k}
    assert len(plays) == before + 1, "wynik się nie zapisał"
    new = [v for v in plays.values() if v["gameId"] == "c1"][0]
    assert new["winners"] == ["Michał"], new
    assert new["viewers"] == ["uA"], "viewers: %s" % new["viewers"]
    assert "Zosia" in d["groups/G1/shelf/main"]["players"], "nowy gracz nie trafił na listę"
    assert "c1" in d["groups/G1/userState/uA"]["played"], "gra nie oznaczona jako rozegrana"
    return pg

@test
def okno_potwierdzenia_usuwania_wyniku(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(200)
    live = lambda: len([k for k, v in docs(pg).items() if "/plays/" in k and not v.get("deletedAt")])
    before = live(); items = len(pg.query_selector_all("#resList > li"))
    pg.click("#resList .del >> nth=0"); pg.wait_for_timeout(200)
    assert visible(pg, "#cf"), "brak okna potwierdzenia"
    pg.click("#cfNo"); pg.wait_for_timeout(200)
    assert not visible(pg, "#cf") and live() == before, "Anuluj nie powinno nic usuwać"
    pg.click("#resList .del >> nth=0"); pg.click("#cfYes"); pg.wait_for_timeout(600)
    assert live() == before - 1, "wynik nie trafił do kosza"
    assert len(pg.query_selector_all("#resList > li")) == items - 1, "wynik w koszu nie powinien być widoczny"
    return pg

@test
def kosz_na_wyniki(c):
    d = seed()
    d["docs"]["groups/G1/plays/old"] = dict(play("c1", "Catan", NOW - 50*DAY, [dict(M, pts=1, win=True)]), deletedAt=1)
    pg = c.open(d); pg.wait_for_timeout(800)
    assert "groups/G1/plays/old" not in docs(pg), "wynik w koszu dłużej niż 30 dni nie został usunięty"
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(200)
    # p3: Wiedźmin (Michał i Marta <3) – po usunięciu Wiedźmin wraca do losowania
    li = pg.locator("#resList > li", has_text="Wiedźmin").first
    li.locator(".del").click(); pg.click("#cfYes"); pg.wait_for_timeout(600)
    assert docs(pg)["groups/G1/plays/p3"].get("deletedAt"), "brak oznaczenia kosza"
    assert "w1" not in docs(pg).get("groups/G1/userState/uA", {}).get("played", {}), "gra nie wróciła do losowania"
    pg.click("#tabbar .tb[data-view=more]"); pg.wait_for_timeout(200)
    assert "(1)" in pg.inner_text("#trashCount")
    pg.click("#openTrash"); pg.wait_for_timeout(300)
    assert "Wiedźmin" in pg.inner_text("#trashPlays")
    pg.click("#trashPlays .trest"); pg.wait_for_timeout(600)
    assert not docs(pg)["groups/G1/plays/p3"].get("deletedAt"), "wynik nie został przywrócony"
    assert "w1" in docs(pg)["groups/G1/userState/uA"]["played"], "po przywróceniu gra powinna znów być rozegrana"
    # usunięcie na zawsze
    pg.click("[data-close=trashOv]"); pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    pg.locator("#resList > li", has_text="Wiedźmin").first.locator(".del").click(); pg.click("#cfYes"); pg.wait_for_timeout(600)
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTrash"); pg.wait_for_timeout(300)
    pg.click("#trashPlays .tdel"); pg.click("#cfYes"); pg.wait_for_timeout(600)
    assert "groups/G1/plays/p3" not in docs(pg), "wynik nie został usunięty na zawsze"
    return pg

@test
def usuniety_z_rozgrywki_traci_widocznosc(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(200)
    # edycja najnowszego wyniku z Kasią (p2): usuwamy Kasię
    li = pg.locator("#resList li", has_text="Kasia").first
    li.locator(".ed").click(); pg.wait_for_timeout(300)
    rows = pg.locator("#rfPlayers .pl")
    for i in range(rows.count()):
        if "Kasia" in rows.nth(i).inner_text():
            rows.nth(i).locator(".rm").click(); break
    pg.click("#rfSave"); pg.wait_for_timeout(600)
    d = docs(pg)
    edited = [v for k, v in d.items() if "/plays/" in k and v["gameId"] == "a1" and not any(s.get("uid") == "uK" for s in v["scores"])]
    assert edited and edited[0]["viewers"] == ["uA"], "viewers po edycji: %s" % [v.get("viewers") for v in edited]
    return pg

@test
def imiona_z_rejestracji(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    t = pg.inner_text("#v-results")
    assert "Kasia Nowak" in t, "powinno być imię z rejestracji"
    assert "Kasia stara" not in t, "stare imię z grupy nie powinno się pokazywać"
    return pg

@test
def pojedynki(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    assert visible(pg, "#openH2h"), "brak przycisku Pojedynki"
    pg.click("#openH2h"); pg.wait_for_timeout(300)
    assert visible(pg, "#h2hOv"), "nie otwiera się okno Pojedynki"
    assert pg.inner_text("#h2hBody").strip(), "puste okno Pojedynki"
    assert visible(pg, ".h2hleg"), "brak legendy paska"
    return pg

@test
def pojedynki_kooperacje_remisy_lista(c):
    d = seed(); D = d["docs"]
    D["groups/G1/plays/q1"] = play("a1", "Azul", NOW - 4 * DAY, [dict(M, pts=1, win=False), dict(K, pts=5, win=True)])
    D["groups/G1/plays/q2"] = play("a1", "Azul", NOW - int(1.8 * DAY), [dict(M, pts=4, win=True), dict(K, pts=4, win=True)])
    D["groups/G1/plays/q3"] = play("a1", "Azul", NOW - int(1.5 * DAY), [dict(M, pts=2, win=False), dict(K, pts=6, win=True)])
    co = play("w1", "Wiedźmin", NOW - int(1.2 * DAY), [dict(M, win=True), dict(K, win=True)]); co["mode"] = "coop"; co["coopWin"] = True
    D["groups/G1/plays/q4"] = co
    pg = c.open(d)
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    pg.click("#openH2h"); pg.wait_for_timeout(400)
    t = pg.inner_text("#h2hBody")
    assert pg.inner_text(".h2hscore .a") == "1" and pg.inner_text(".h2hscore .b") == "3", t
    tiles = [x.inner_text() for x in pg.query_selector_all(".h2htile")]
    assert any("RAZEM PRZECIW GRZE" in x.upper() and "1 partia" in x and "wspólne wygrane: 1 z 1" in x for x in tiles), tiles
    assert any("NAJDŁUŻSZA SERIA" in x.upper() and "1 : 2" in x for x in tiles), tiles          # remis nie przerywa serii Kasi
    assert any("AKTUALNA SERIA" in x.upper() and "2×" in x for x in tiles), tiles
    assert not visible(pg, ".h2ht"), "bilans gier powinien być zwinięty"
    pg.click(".h2hfold:has-text('Bilans gier')"); pg.wait_for_timeout(200)
    assert visible(pg, ".h2ht") and "WIEDŹMIN" not in pg.inner_text(".h2ht").upper(), "kooperacja nie powinna być w tabeli pojedynku"
    pg.click(".h2hfold:has-text('Serie wygranych')"); pg.wait_for_timeout(200)
    ser = [x.inner_text() for x in pg.query_selector_all(".h2hser li")]
    assert len(ser) == 2 and all("Kasia" in x for x in ser) and "PARTIE PO KOLEI" in pg.inner_text(".h2hser").upper(), ser
    return pg

@test
def polka_liczba_dodatkow(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.wait_for_timeout(300)
    t = pg.inner_text(".gtc")
    assert "(1 dodatek)" in t, t
    return pg

@test
def gracz_bez_uprawnien(c):
    pg = c.open(seed(cur="k@x"))
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    assert not visible(pg, "#addResult"), "gracz nie może dodawać wyników"
    assert not pg.query_selector_all("#resList .del"), "gracz nie może usuwać wyników"
    return pg

@test
def wylogowanie_z_potwierdzeniem(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=more]"); pg.wait_for_timeout(200)
    pg.click("#logout"); pg.wait_for_timeout(200)
    assert visible(pg, "#cf"), "brak okna potwierdzenia wylogowania"
    pg.click("#cfYes"); pg.wait_for_timeout(600)
    assert visible(pg, "#authView"), "po wylogowaniu powinien być ekran logowania"
    return pg


@test
def edycja_gry_w_oknie(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Wiedźmin') .xed"); pg.wait_for_timeout(300)
    assert visible(pg, "#ge"), "brak okna edycji gry"
    assert pg.input_value("#geName") == "Wiedźmin"
    assert "Magowie" in pg.inner_text("#geExps")
    # Anuluj nic nie zmienia
    pg.fill("#geName", "Zmienione"); pg.click("#geCancel"); pg.wait_for_timeout(300)
    assert not visible(pg, "#ge")
    g = lambda: {x["id"]: x for x in docs(pg)["groups/G1/shelf/main"]["games"]}
    assert g()["w1"]["name"] == "Wiedźmin", "Anuluj zapisało zmiany"
    # zmiana nazwy, nowe rozszerzenie, usunięcie starego
    pg.click("#allList li.game:has-text('Wiedźmin') .xed"); pg.wait_for_timeout(300)
    pg.fill("#geName", "Wiedźmin: Gra Przygodowa")
    pg.fill("#geNew", "Szkoła Wilka"); pg.press("#geNew", "Enter"); pg.wait_for_timeout(100)
    pg.click("#geExps li:has-text('Magowie') .gedel"); pg.wait_for_timeout(200)
    assert visible(pg, "#cf"), "usunięcie rozszerzenia bez potwierdzenia"
    pg.click("#cfYes"); pg.wait_for_timeout(200)
    assert visible(pg, "#ge"), "okno edycji powinno zostać otwarte"
    pg.click("#geSave"); pg.wait_for_timeout(500)
    w = g()["w1"]
    assert w["name"] == "Wiedźmin: Gra Przygodowa", w
    assert [e["name"] for e in w["exps"]] == ["Szkoła Wilka"], w["exps"]
    return pg

@test
def wykluczenie_i_usuniecie_gry_w_oknie(c):
    pg = c.open(seed())
    g = lambda: {x["id"]: x for x in docs(pg)["groups/G1/shelf/main"]["games"]}
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    assert not pg.query_selector_all("#allList .nd, #allList li.game .del, #allList .xoff"), "na liście zostały przyciski ⊘/🗑"
    pg.click("#allList li.game:has-text('Wiedźmin') .xed"); pg.wait_for_timeout(300)
    pg.click("#geExps li:has-text('Magowie') .geoff"); pg.wait_for_timeout(100)
    assert "Przywróć" in pg.inner_text("#geExps li:has-text('Magowie') .geoff")
    pg.click("#geSave"); pg.wait_for_timeout(500)
    w = g()["w1"]
    assert w["exps"][0].get("off") is True and not w.get("off"), w
    pg.click("#allList li.game:has-text('Catan') .xed"); pg.wait_for_timeout(300)
    pg.click("#geExps li .geoff"); pg.click("#geSave"); pg.wait_for_timeout(500)
    assert g()["c1"].get("off") is True, g()["c1"]
    pg.click("#allList li.game:has-text('Azul') .xed"); pg.wait_for_timeout(300)
    pg.click("#geDelGame"); pg.wait_for_timeout(200)
    assert visible(pg, "#cf"), "usunięcie gry bez potwierdzenia"
    pg.click("#cfYes"); pg.wait_for_timeout(500)
    assert "a1" not in g() and not visible(pg, "#ge"), "gra nie usunięta"
    return pg

@test
def przeniesienie_gry_w_oknie(c):
    d = seed()
    d["docs"]["groups/G2"] = {"name": "Praca", "ownerId": "uA", "members": {"uA": "owner"}, "memberIds": ["uA"], "memberNames": {"uA": "Michał"}, "createdAtMs": 2}
    d["docs"]["groups/G2/shelf/main"] = {"games": [], "players": [], "editorCode": "C", "playerCode": "D"}
    pg = c.open(d)
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    assert not pg.query_selector_all("#allList .move"), "na liście został przycisk ⇄"
    pg.click("#allList li.game:has-text('Catan') .xed"); pg.wait_for_timeout(300)
    assert visible(pg, "#geMoveBox"), "brak przenoszenia w oknie"
    pg.click("#geMove .gemv:has-text('Praca')"); pg.wait_for_timeout(200)
    assert visible(pg, "#cf"), "przeniesienie bez potwierdzenia"
    pg.click("#cfYes"); pg.wait_for_timeout(600)
    dd = docs(pg)
    assert any(x["id"] == "c1" for x in dd["groups/G2/shelf/main"]["games"]), "gra nie trafiła do nowej grupy"
    assert not any(x["id"] == "c1" for x in dd["groups/G1/shelf/main"]["games"]), "gra została w starej grupie"
    return pg

@test
def profil_gracza(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    assert visible(pg, "#openPf") and "Wyniki gracza" in pg.inner_text("#openPf"), "brak przycisku Wyniki gracza"
    pg.click("#openPf"); pg.wait_for_timeout(300)
    assert visible(pg, "#pfOv")
    t = pg.inner_text("#pfBody")
    # Michał: 3 partie (p1 wygrana, p2 przegrana, p3 wygrana)
    assert "PARTIE\n3" in t.upper() and "67%" in t, t
    assert "Kasia Nowak" in t, "brak rywala"
    assert not pg.query_selector("#pfOv select"), "w Wynikach gracza nie powinno być wyboru innego gracza"
    assert "Michał" in pg.inner_text("#pfN")
    return pg

@test
def rekordy_w_grach(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.wait_for_timeout(200)
    assert visible(pg, "#openRec"), "brak przycisku Rekordy w grach"
    pg.click("#openRec"); pg.wait_for_timeout(300)
    t = pg.inner_text("#recBody")
    assert "Azul" in t and "10 pkt" in t and "Wiedźmin" in t, t
    pg.fill("#recSearch", "wied"); pg.wait_for_timeout(200)
    t = pg.inner_text("#recBody")
    assert "Wiedźmin" in t and "Azul" not in t, t
    return pg

@test
def kosz_i_potwierdzenie_nazwa(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openGm"); pg.wait_for_timeout(300)
    pg.click("#gmDelete"); pg.wait_for_timeout(200)
    assert visible(pg, "#cfTypeBox"), "brak pola na nazwę grupy"
    assert pg.is_disabled("#cfYes"), "przycisk powinien być zablokowany"
    pg.fill("#cfType", "Zła nazwa"); assert pg.is_disabled("#cfYes")
    pg.fill("#cfType", " dom "); assert not pg.is_disabled("#cfYes"), "nazwa bez względu na wielkość liter powinna odblokować"
    pg.click("#cfYes"); pg.wait_for_timeout(600)
    g = docs(pg)["groups/G1"]
    assert g.get("deletedAt"), "grupa nie trafiła do kosza"
    assert "groups/G1/plays/p1" in docs(pg), "wyniki nie mogą zniknąć przy przeniesieniu do kosza"
    assert "dom" not in pg.inner_text("#tabs").lower(), "grupa w koszu nie powinna być widoczna"
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTrash"); pg.wait_for_timeout(300)
    assert "Dom" in pg.inner_text("#trashList")
    pg.click("#trashList .trest"); pg.wait_for_timeout(600)
    assert not docs(pg)["groups/G1"].get("deletedAt"), "grupa nie została przywrócona"
    assert "Kosz jest pusty" in pg.inner_text("#trashOv")
    pg.click("[data-close=trashOv]"); pg.click("#tabbar .tb[data-view=games]"); pg.wait_for_timeout(300)
    assert "dom" in pg.inner_text("#tabs").lower(), "przywrócona grupa nie wróciła"
    return pg

@test
def kosz_usun_na_zawsze_i_po_30_dniach(c):
    d = seed()
    d["docs"]["groups/G1"]["deletedAt"] = 1  # dawno temu -> powinna zniknąć sama
    d["docs"]["groups/G2"] = {"name": "Praca", "ownerId": "uA", "members": {"uA": "owner"}, "memberIds": ["uA"], "memberNames": {"uA": "Michał"}, "createdAtMs": 2,
                              "deletedAt": 1794600000000 + 10**12}  # świeżo w koszu
    d["docs"]["groups/G2/shelf/main"] = {"games": [], "players": [], "editorCode": "C", "playerCode": "D"}
    pg = c.open(d)
    pg.wait_for_timeout(800)
    assert "groups/G1" not in docs(pg), "grupa starsza niż 30 dni nie została usunięta"
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTrash"); pg.wait_for_timeout(300)
    pg.click("#trashList .tdel"); pg.wait_for_timeout(200)
    assert pg.is_disabled("#cfYes")
    pg.fill("#cfType", "Praca"); pg.click("#cfYes"); pg.wait_for_timeout(800)
    assert "groups/G2" not in docs(pg), "grupa nie została usunięta na zawsze"
    return pg

@test
def kopia_do_pliku_i_import_z_pliku(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openBk"); pg.wait_for_timeout(300)
    assert not pg.query_selector("#bkText") and not pg.query_selector("#bkCopy"), "zostało kopiowanie przez schowek"
    with pg.expect_download() as dl:
        pg.click("#bkSave")
    path = dl.value.path(); text = open(path, encoding="utf-8").read()
    assert dl.value.suggested_filename.startswith("Planszomat-kopia-") and dl.value.suggested_filename.endswith(".txt"), dl.value.suggested_filename
    assert text.startswith("PLANSZOWKI-KOPIA") and "Wiedźmin" in text, "zła treść kopii"
    before = len([k for k in docs(pg) if k.startswith("groups/") and k.count("/") == 1])
    with pg.expect_file_chooser() as fc:
        pg.click("#bkImport")
    fc.value.set_files(path); pg.wait_for_timeout(400)
    assert visible(pg, "#cf") and "Zaimportować" in pg.inner_text("#cf"), "brak potwierdzenia importu"
    pg.click("#cfYes"); pg.wait_for_timeout(1500)
    after = len([k for k in docs(pg) if k.startswith("groups/") and k.count("/") == 1])
    assert after == before + 1, "import nie utworzył grupy (%d -> %d)" % (before, after)
    return pg

@test
def kopie_na_serwerze(c):
    pg = c.open(seed())
    pg.wait_for_timeout(9000)   # automatyczna kopia po starcie
    snaps = [k for k in docs(pg) if k.startswith("backups/uA/snaps/") and k.count("/") == 3]
    assert len(snaps) == 1, "brak automatycznej kopii: %s" % snaps
    parts = [k for k in docs(pg) if k.startswith(snaps[0] + "/parts/")]
    assert parts and docs(pg)[parts[0]]["t"].startswith("PLANSZOWKI-KOPIA")
    # ponowne uruchomienie tego samego dnia nie robi drugiej kopii
    pg.reload(); pg.wait_for_timeout(9000)
    assert len([k for k in docs(pg) if k.startswith("backups/uA/snaps/") and k.count("/") == 3]) == 1, "druga kopia tego samego dnia"
    # stare kopie: zostają 3 najnowsze
    pg.evaluate("""() => { const S = JSON.parse(localStorage.getItem('__fbmock'));
      for (const k of Object.keys(S.docs)) if (k.startsWith('backups/')) delete S.docs[k];
      [1,2,3].forEach(i => { S.docs['backups/uA/snaps/' + i] = {at: i * 86400000, parts: 1, size: 5, groups: 1, plays: 0};
                             S.docs['backups/uA/snaps/' + i + '/parts/0'] = {t: 'x'}; });
      localStorage.setItem('__fbmock', JSON.stringify(S)); }""")
    pg.reload(); pg.wait_for_timeout(9000)
    snaps = sorted(k for k in docs(pg) if k.startswith("backups/uA/snaps/") and k.count("/") == 3)
    assert len(snaps) == 3 and "backups/uA/snaps/1" not in snaps, snaps
    assert "backups/uA/snaps/1/parts/0" not in docs(pg), "nie usunięto części starej kopii"
    # przywracanie z listy w oknie kopii
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openBk"); pg.wait_for_timeout(600)
    assert len(pg.query_selector_all("#snapList li")) == 3
    before = len([k for k in docs(pg) if k.startswith("groups/") and k.count("/") == 1])
    pg.click("#snapList li >> nth=0 >> .srest"); pg.wait_for_timeout(600)
    assert visible(pg, "#cf"), "brak potwierdzenia przywrócenia"
    pg.click("#cfYes"); pg.wait_for_timeout(1500)
    assert len([k for k in docs(pg) if k.startswith("groups/") and k.count("/") == 1]) == before + 1, "przywrócenie nie utworzyło grupy"
    return pg

@test
def nowa_grupa_w_oknie_z_unikalna_nazwa(c):
    pg = c.open(seed())
    n = lambda: len([k for k in docs(pg) if k.startswith("groups/") and k.count("/") == 1])
    before = n()
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#groupActs .addg"); pg.wait_for_timeout(300)
    assert visible(pg, "#ngOv"), "brak okna nowej grupy"
    assert n() == before, "grupa nie może powstać bez potwierdzenia"
    pg.click("#ngBtn"); pg.wait_for_timeout(200)
    assert "nazwę" in pg.inner_text("#ngErr"), "pusta nazwa powinna być odrzucona"
    pg.fill("#ngName", " dom "); pg.click("#ngBtn"); pg.wait_for_timeout(200)
    assert "już półkę" in pg.inner_text("#ngErr") and n() == before, "powtórzona nazwa powinna być odrzucona"
    pg.fill("#ngName", "Klub planszówkowy"); pg.click("#ngBtn"); pg.wait_for_timeout(800)
    assert n() == before + 1 and not visible(pg, "#ngOv"), "grupa nie została utworzona"
    assert any(v.get("name") == "Klub planszówkowy" for k, v in docs(pg).items() if k.startswith("groups/") and k.count("/") == 1)
    pg.click("#groupActs .addg"); pg.wait_for_timeout(200); pg.click("#ngCancel"); pg.wait_for_timeout(200)
    assert not visible(pg, "#ngOv") and n() == before + 1, "Anuluj nie powinno tworzyć grupy"
    return pg

@test
def powiekszenie_okladki(c):
    d = seed()
    import base64
    d["docs"]["groups/G1/covers/a1"] = {"img": "data:image/jpeg;base64," + base64.b64encode(JPG).decode(), "by": "uA", "updatedAt": 1}
    pg = c.open(d)
    pg.click("#tabbar .tb[data-view=games]"); pg.wait_for_timeout(300)
    pg.click("#list li.game:has-text('Azul') .gcov"); pg.wait_for_timeout(300)
    assert visible(pg, "#imgOv") and pg.inner_text("#imgCap") == "Azul", "brak powiększonej okładki"
    pg.click("#imgOv"); pg.wait_for_timeout(300)
    assert not visible(pg, "#imgOv"), "okno okładki się nie zamyka"
    pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Azul') .gcov"); pg.wait_for_timeout(300)
    assert docs(pg).get("groups/G1/thumbs/a1", {}).get("img", "").startswith("data:image/jpeg"), "brak miniatury dla starej okładki"
    assert pg.get_attribute("#imgBig", "src").startswith("data:image/jpeg"), "brak pełnej okładki w powiększeniu"
    assert visible(pg, "#imgOv"), "brak powiększenia na liście gier"
    return pg

@test
def historia_partii_w_oknie_gry(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Azul') .info"); pg.wait_for_timeout(300)
    t = pg.inner_text("#giBody")
    assert "HISTORIA PARTII (2)" in t.upper(), t
    rows = pg.query_selector_all("#giBody .gihist li")
    assert len(rows) == 2 and "Kasia Nowak 9" in rows[0].inner_text(), [r.inner_text() for r in rows]
    pg.click("#giBody .gimore"); pg.wait_for_timeout(400)
    assert visible(pg, "#ar") and pg.input_value("#arGame") == "G1|a1", "nie otworzono wyników przefiltrowanych do gry"
    assert len(pg.query_selector_all("#arList > li")) == 2
    return pg

@test
def udostepnianie_obrazka(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    with pg.expect_download() as dl:
        pg.click("#resList .sh >> nth=0")
    data = open(dl.value.path(), "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 5000, "obrazek wyniku nie powstał"
    pg.click("#openH2h"); pg.wait_for_timeout(300)
    with pg.expect_download() as dl2:
        pg.click("#h2hBody .h2hshare")
    import shutil; shutil.copy(dl2.value.path(), "/tmp/h2h_share.png"); shutil.copy(dl.value.path(), "/tmp/res_share.png")
    assert open(dl2.value.path(), "rb").read()[:4] == b"\x89PNG", "obrazek pojedynku nie powstał"
    return pg

@test
def notatka_do_gry(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Catan') .xed"); pg.wait_for_timeout(300)
    pg.fill("#geNote", "Złodziej zaczyna na pustyni.\nRunda bez handlu."); pg.click("#geSave"); pg.wait_for_timeout(500)
    games = {x["id"]: x for x in docs(pg)["groups/G1/shelf/main"]["games"]}
    assert games["c1"].get("note", "").startswith("Złodziej"), games["c1"]
    pg.click("#allList li.game:has-text('Catan') .info"); pg.wait_for_timeout(300)
    assert "Złodziej zaczyna" in pg.inner_text("#giBody"), "brak notatki w oknie gry"
    pg.click("[data-close=gi]"); pg.click("[data-close=ov]")
    # wykluczamy pozostałe gry, żeby wylosować Catan
    pg.evaluate("""() => { const S = JSON.parse(localStorage.getItem('__fbmock'));
      S.docs['groups/G1/shelf/main'].games.forEach(g => { if (g.id !== 'c1') { g.off = true; (g.exps||[]).forEach(e => e.off = true); } });
      localStorage.setItem('__fbmock', JSON.stringify(S)); }""")
    pg.reload(); pg.wait_for_timeout(1500)
    pg.click("#tabbar .tb[data-view=draw]"); pg.click("#drawBtn"); pg.wait_for_timeout(4500)
    assert "Złodziej zaczyna" in pg.inner_text("#stage"), "brak notatki po wylosowaniu: " + pg.inner_text("#stage")
    pg.click("#playBtn"); pg.wait_for_timeout(300)
    assert "Złodziej zaczyna" in pg.inner_text("#stage"), "brak notatki po Gramy"
    return pg

@test
def miejsce_i_czas_partii(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.click("#addResult"); pg.wait_for_timeout(300)
    pg.select_option("#rfGame", "G1|c1")
    pg.fill("#rfPlace", "u Michała"); pg.fill("#rfDur", "75")
    pg.select_option("#rfPick", "u:uA"); pg.fill("#rfPlayers .pl >> nth=0 >> input", "10")
    pg.select_option("#rfPick", "u:uK"); pg.fill("#rfPlayers .pl >> nth=1 >> input", "8")
    pg.click("#rfSave"); pg.wait_for_timeout(600)
    new = [v for k, v in docs(pg).items() if "/plays/" in k and v["gameId"] == "c1"][0]
    assert new.get("place") == "u Michała" and new.get("duration") == 75, new
    t = pg.inner_text("#resList")
    assert "u Michała" in t and "1 h 15 min" in t, t
    pg.click("#addResult"); pg.wait_for_timeout(300)
    assert pg.input_value("#rfPlace") == "u Michała", "ostatnie miejsce nie zostało zapamiętane"
    pg.click("[data-close=rf]")
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Catan') .info"); pg.wait_for_timeout(300)
    assert "1 h 15 min" in pg.inner_text("#giBody"), "brak średniego czasu w oknie gry"
    return pg

@test
def samouczek(c):
    pg = c.open(seed())
    pg.evaluate("localStorage.removeItem('pl-tour-uA')"); pg.reload(); pg.wait_for_timeout(4500)
    assert visible(pg, "#tour"), "samouczek nie uruchomił się po pierwszym starcie"
    seen = []
    for _ in range(30):
        seen.append(pg.inner_text("#tourTitle"))
        if pg.inner_text("#tourNext") == "Zakończ": break
        pg.click("#tourNext"); pg.wait_for_timeout(250)
    assert "Lista gier" in seen and "Pojedynki" in seen and "To wszystko!" in seen, seen
    pg.click("#tourNext"); pg.wait_for_timeout(300)
    assert not visible(pg, "#tour"), "samouczek się nie zamknął"
    pg.reload(); pg.wait_for_timeout(4000)
    assert not visible(pg, "#tour"), "samouczek uruchomił się drugi raz"
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTour"); pg.wait_for_timeout(300)
    assert visible(pg, "#tour"), "nie można uruchomić samouczka z menu"
    pg.click("#tourSkip"); pg.wait_for_timeout(300)
    assert not visible(pg, "#tour")
    return pg

@test
def samouczek_dla_gracza_pomija_niedostepne(c):
    pg = c.open(seed(cur="k@x"))
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTour"); pg.wait_for_timeout(300)
    seen = []
    for _ in range(30):
        seen.append(pg.inner_text("#tourTitle"))
        if pg.inner_text("#tourNext") == "Zakończ": break
        pg.click("#tourNext"); pg.wait_for_timeout(250)
    assert "Dodawanie wyniku" not in seen and "Lista gier" not in seen, seen
    return pg

@test
def wynik_w_trybie_miejsca(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.click("#addResult"); pg.wait_for_timeout(300)
    pg.select_option("#rfGame", "G1|c1")
    pg.click("#rfMode .chip:has-text('Miejsca')"); pg.wait_for_timeout(100)
    pg.select_option("#rfPick", "u:uA"); pg.select_option("#rfPick", "u:uK")
    pg.fill("#rfNewPl", "Zosia"); pg.press("#rfNewPl", "Enter"); pg.wait_for_timeout(100)
    assert len(pg.query_selector_all("#rfPlayers select.plc")) == 3, "brak wyboru miejsca"
    # Kasia 1., Zosia 2., Michał 3.
    pg.select_option("#rfPlayers .pl >> nth=1 >> select", "1")
    pg.select_option("#rfPlayers .pl >> nth=2 >> select", "2")
    pg.select_option("#rfPlayers .pl >> nth=0 >> select", "3")
    assert "Kasia" in pg.inner_text("#rfPreview"), pg.inner_text("#rfPreview")
    pg.click("#rfSave"); pg.wait_for_timeout(600)
    new = [v for k, v in docs(pg).items() if "/plays/" in k and v["gameId"] == "c1"][0]
    assert new["mode"] == "place" and new["winners"] == ["Kasia Nowak"], new
    assert {s["p"]: s["place"] for s in new["scores"]} == {"Michał": 3, "Kasia Nowak": 1, "Zosia": 2}, new["scores"]
    assert all("pts" not in s for s in new["scores"])
    first = pg.query_selector("#resList > li")
    t = first.inner_text()
    assert t.index("Kasia") < t.index("Zosia") < t.index("Michał") and "1." in t and "3." in t, t
    assert len(first.query_selector_all(".cup")) == 3, "brak trzech pucharów"
    # kolejny wynik tej gry: tryb Miejsca zapamiętany
    pg.click("#addResult"); pg.wait_for_timeout(300); pg.select_option("#rfGame", "G1|c1"); pg.wait_for_timeout(100)
    assert "on" in pg.get_attribute("#rfMode .chip:has-text('Miejsca')", "class"), "tryb nie został zapamiętany"
    pg.click("[data-close=rf]")
    # pojedynek liczy miejsca (Kasia wyżej niż Michał)
    pg.click("#openH2h"); pg.wait_for_timeout(300)
    pg.click(".h2hfold:has-text('Bilans gier')"); pg.wait_for_timeout(200)
    assert "CATAN (1)" in pg.inner_text("#h2hBody").upper()
    return pg

@test
def nowa_gra_z_punktowaniem(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#openNewGame"); pg.wait_for_timeout(300)
    assert visible(pg, "#ngmOv"), "brak okna Nowa gra"
    assert not pg.query_selector_all("#ngModes .chip.on"), "punktowanie nie powinno być wybrane z góry"
    pg.fill("#ngGame", "Wsiąść do pociągu"); pg.click("#ngmBtn"); pg.wait_for_timeout(200)
    assert "punktowania" in pg.inner_text("#ngErr2"), "gra bez punktowania nie powinna się dodać"
    pg.fill("#ngGame", "azul"); pg.click("#ngModes .chip:has-text('Najwięcej')"); pg.click("#ngmBtn"); pg.wait_for_timeout(200)
    assert "już na półce" in pg.inner_text("#ngErr2"), "powtórzona nazwa powinna być odrzucona"
    pg.fill("#ngGame", "Wsiąść do pociągu"); pg.click("#ngModes .chip:has-text('Miejsca')"); pg.click("#ngmBtn"); pg.wait_for_timeout(600)
    g = [x for x in docs(pg)["groups/G1/shelf/main"]["games"] if x["name"] == "Wsiąść do pociągu"]
    assert g and g[0].get("mode") == "place", g
    # formularz wyniku: punktowanie z gry
    pg.click("[data-close=ov]"); pg.click("#tabbar .tb[data-view=results]"); pg.click("#addResult"); pg.wait_for_timeout(300)
    pg.select_option("#rfGame", "G1|" + g[0]["id"]); pg.wait_for_timeout(100)
    assert "on" in pg.get_attribute("#rfMode .chip:has-text('Miejsca')", "class"), "punktowanie gry nie zostało wybrane"
    pg.click("[data-close=rf]")
    # edycja: zmiana punktowania
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Wsiąść') .xed"); pg.wait_for_timeout(300)
    assert "on" in pg.get_attribute("#geModes .chip:has-text('Miejsca')", "class")
    pg.click("#geModes .chip:has-text('Kooperacja')"); pg.click("#geSave"); pg.wait_for_timeout(500)
    g = [x for x in docs(pg)["groups/G1/shelf/main"]["games"] if x["name"] == "Wsiąść do pociągu"]
    assert g[0].get("mode") == "coop", g
    return pg

@test
def punktowanie_istniejacych_gier_z_ostatniego_wyniku(c):
    d = seed()
    d["docs"]["groups/G1/plays/p9"] = play("w1", "Wiedźmin", NOW, [dict(M, pts=1, win=True)])
    d["docs"]["groups/G1/plays/p9"]["mode"] = "min"
    pg = c.open(d); pg.wait_for_timeout(1500)
    games = {x["id"]: x for x in docs(pg)["groups/G1/shelf/main"]["games"]}
    assert games["a1"].get("mode") == "max" and games["w1"].get("mode") == "min", games
    assert "mode" not in games["c1"], "gra bez wyników nie powinna dostać punktowania"
    return pg

@test
def nowe_motywy(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTheme"); pg.wait_for_timeout(300)
    t = pg.inner_text("#themeList")
    assert "Stół" in t and "Wieczór planszówek" in t, t
    pg.click("#themeList .theme-opt:has-text('Stół')"); pg.wait_for_timeout(300)
    assert pg.evaluate("document.documentElement.dataset.theme") == "table"
    bg = pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()")
    assert bg == "#f4efe6", bg
    pg.click("#themeList .theme-opt:has-text('Wieczór')"); pg.wait_for_timeout(300)
    assert pg.evaluate("document.documentElement.dataset.theme") == "evening"
    for v in ("draw", "games", "results", "news", "more"):
        pg.click("[data-close=th]") if visible(pg, "#th") else None
        pg.click(f"#tabbar .tb[data-view={v}]"); pg.wait_for_timeout(200)
    return pg

@test
def wynik_w_trybie_zwyciezca(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.click("#addResult"); pg.wait_for_timeout(300)
    pg.select_option("#rfGame", "G1|c1")
    pg.click("#rfMode .chip:has-text('Zwycięzca')"); pg.wait_for_timeout(100)
    pg.select_option("#rfPick", "u:uA"); pg.select_option("#rfPick", "u:uK")
    pg.fill("#rfNewPl", "Zosia"); pg.press("#rfNewPl", "Enter"); pg.wait_for_timeout(100)
    pg.click("#rfSave"); pg.wait_for_timeout(200)
    assert "kto wygrał" in pg.inner_text("#rfErr"), "bez zwycięzcy nie powinno się zapisać"
    pg.click("#rfPlayers .pl >> nth=2 >> .wl"); pg.wait_for_timeout(100)
    assert "Zosia" in pg.inner_text("#rfPreview")
    pg.click("#rfSave"); pg.wait_for_timeout(600)
    new = [v for k, v in docs(pg).items() if "/plays/" in k and v["gameId"] == "c1"][0]
    assert new["mode"] == "win" and new["winners"] == ["Zosia"], new
    assert all("pts" not in s and "place" not in s for s in new["scores"])
    first = pg.query_selector("#resList > li")
    assert first.inner_text().index("Zosia") < first.inner_text().index("Michał")
    assert len(first.query_selector_all(".cup")) == 1, "tylko zwycięzca dostaje puchar"
    # edycja zachowuje zwycięzcę
    first.query_selector(".ed").click(); pg.wait_for_timeout(300)
    assert "on" in pg.get_attribute("#rfPlayers .pl:has-text('Zosia') .wl", "class")
    return pg

@test
def usuniety_motyw_neon(c):
    pg = c.open(seed())
    pg.evaluate("localStorage.setItem('pl-theme', JSON.stringify('neon'))"); pg.reload(); pg.wait_for_timeout(1500)
    assert pg.evaluate("document.documentElement.dataset.theme || 'matrix'") == "evening", "Neon powinien zostać zastąpiony motywem domyślnym"
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTheme"); pg.wait_for_timeout(300)
    assert "Neon" not in pg.inner_text("#themeList")
    return pg

@test
def ranking_wedlug_procentu(c):
    d = seed()
    for k in list(d["docs"]):
        if "/plays/" in k: del d["docs"][k]
    Z = {"p": "Zosia"}
    # Michał: 8 partii, 5 wygranych (62%); Kasia: 5 partii, 4 wygrane (80%); Zosia: 1 partia, 1 wygrana (100%)
    res = [(1,0)]*1 + [(0,1)]*4   # (Michał wygrał, Kasia wygrała) – 5 wspólnych partii
    i = 0
    for mw, kw in res:
        d["docs"][f"groups/G1/plays/r{i}"] = play("a1", "Azul", NOW - i*DAY, [dict(M, win=bool(mw)), dict(K, win=bool(kw))]); i += 1
    for _ in range(3):
        d["docs"][f"groups/G1/plays/r{i}"] = play("a1", "Azul", NOW - i*DAY, [dict(M, win=True), dict(Z, win=False) if False else {"p": "Kuba", "win": False}]); i += 1
    d["docs"][f"groups/G1/plays/r{i}"] = play("a1", "Azul", NOW - i*DAY, [dict(M, win=True), {"p": "Kuba", "win": False}]); i += 1
    d["docs"][f"groups/G1/plays/r{i}"] = play("a1", "Azul", NOW - i*DAY, [{"p": "Zosia", "win": True}, {"p": "Kuba", "win": False}])
    pg = c.open(d)
    pg.evaluate("localStorage.removeItem('pl-rank-sort')")
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    first = lambda: pg.inner_text("#rank tr:nth-child(2) td:first-child").strip()
    assert first().startswith("Michał"), "domyślnie według wygranych: " + first()
    pg.click("#rankSort .chip:has-text('%')"); pg.wait_for_timeout(300)
    assert first().startswith("Kasia"), "według % pierwsza powinna być Kasia: " + first()
    t = pg.inner_text("#rank")
    assert "Zosia" in t and "za mało partii" in t, t
    last = pg.inner_text("#rank tr:last-child td:first-child")
    assert "Zosia" in last or "Kuba" in last, "gracze poniżej progu powinni być na dole"
    assert visible(pg, "#rankNote")
    pg.reload(); pg.wait_for_timeout(1500); pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    assert first().startswith("Kasia"), "wybór sortowania nie został zapamiętany"
    return pg

@test
def motywy_alfabetycznie_i_domyslny(c):
    pg = c.open(seed())
    pg.evaluate("localStorage.removeItem('pl-theme')"); pg.reload(); pg.wait_for_timeout(1500)
    assert pg.evaluate("document.documentElement.dataset.theme") == "evening", "domyślny motyw powinien być Wieczór planszówek"
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openTheme"); pg.wait_for_timeout(300)
    names = [e.inner_text() for e in pg.query_selector_all("#themeList .tn")]
    names = [n.replace("✓", "").strip() for n in names]
    assert names == ["Galaktyka", "Gęś Wyścigowa", "Matrix", "Stół", "Szkoła Magii", "Wieczór planszówek"], names
    return pg

@test
def kalendarz_gier(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.wait_for_timeout(300)
    assert visible(pg, "#openCal"), "brak przycisku Kalendarz"
    pg.click("#openCal"); pg.wait_for_timeout(400)
    yr = pg.inner_text("#calYear")
    pg.evaluate("y => {}", yr)
    # dane testowe są z 2026 r.
    while pg.inner_text("#calYear") != "2026" and not pg.is_disabled("#calPrev"): pg.click("#calPrev"); pg.wait_for_timeout(200)
    assert "3 partie" in pg.inner_text("#calSum"), pg.inner_text("#calSum")
    pg.locator("#calGrid .cald.l1").first.click(); pg.wait_for_timeout(400)
    assert visible(pg, "#calDayOv"), "dzień nie otworzył się w osobnym oknie"
    assert len(pg.query_selector_all("#calDayList > li")) == 1
    pg.click("[data-close=calDayOv]"); pg.wait_for_timeout(200)
    pg.select_option("#calPlayer", "n:Marta <3"); pg.wait_for_timeout(200)
    assert "1 partia" in pg.inner_text("#calSum"), pg.inner_text("#calSum")
    return pg

@test
def komentarz_do_wyniku(c):
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=results]"); pg.click("#addResult"); pg.wait_for_timeout(300)
    pg.select_option("#rfGame", "G1|c1")
    pg.select_option("#rfPick", "u:uA"); pg.fill("#rfPlayers .pl >> nth=0 >> input", "10")
    pg.select_option("#rfPick", "u:uK"); pg.fill("#rfPlayers .pl >> nth=1 >> input", "8")
    pg.fill("#rfNote", "Pierwsza gra Kasi")
    pg.click("#rfSave"); pg.wait_for_timeout(600)
    new = [v for k, v in docs(pg).items() if "/plays/" in k and v["gameId"] == "c1"][0]
    assert new.get("note") == "Pierwsza gra Kasi", new
    assert "💬 Pierwsza gra Kasi" in pg.inner_text("#resList > li >> nth=0")
    pg.click("#resList > li >> nth=0 >> .ed"); pg.wait_for_timeout(300)
    assert pg.input_value("#rfNote") == "Pierwsza gra Kasi", "komentarz nie wczytał się do edycji"
    pg.fill("#rfNote", ""); pg.click("#rfSave"); pg.wait_for_timeout(600)
    new = [v for k, v in docs(pg).items() if "/plays/" in k and v["gameId"] == "c1"][0]
    assert "note" not in new, "pusty komentarz powinien usunąć komentarz"
    pg.click("#addResult"); pg.wait_for_timeout(300)
    assert pg.input_value("#rfNote") == "", "nowy wynik powinien mieć puste pole komentarza"
    return pg

@test
def kopia_zawiera_wszystkie_dane(c):
    import base64
    d = seed()
    sh = d["docs"]["groups/G1/shelf/main"]
    for x in sh["games"]:
        x["added"] = 1700000000000
        if x["id"] == "a1": x["mode"] = "max"; x["note"] = "Zasady domowe"
        if x["id"] == "w1": x["mode"] = "place"; x["exps"][0]["added"] = 1710000000000; x["exps"][0]["off"] = True
    img = "data:image/jpeg;base64," + base64.b64encode(JPG).decode()
    d["docs"]["groups/G1/covers/a1"] = {"img": img, "by": "uA", "updatedAt": 1}
    d["docs"]["groups/G1/plays/p2"].update({"note": "Remis po dogrywce", "place": "u Michała", "duration": 55})
    pg = c.open(d); pg.wait_for_timeout(500)
    pg.click("#tabbar .tb[data-view=more]"); pg.click("#openBk"); pg.wait_for_timeout(300)
    with pg.expect_download() as dl: pg.click("#bkSave")
    path = dl.value.path()
    data = json.loads(open(path, encoding="utf-8").read().split("\n", 1)[1])
    g = data["groups"][0]
    assert g["covers"].get("a1") == img, "brak okładki w kopii"
    gm = {x["id"]: x for x in g["games"]}
    assert gm["a1"]["mode"] == "max" and gm["w1"]["mode"] == "place" and gm["a1"]["added"] == 1700000000000, gm
    assert gm["w1"]["expansions"][0]["added"] == 1710000000000 and gm["w1"]["expansions"][0]["off"] is True
    assert gm["a1"]["note"] == "Zasady domowe"
    p2 = [p for p in data["plays"] if p["id"] == "p2"][0]
    assert p2["note"] == "Remis po dogrywce" and p2["place"] == "u Michała" and p2["duration"] == 55
    assert "Marta <3" in g["players"]
    # import i sprawdzenie nowej półki
    before = set(k for k in docs(pg) if k.startswith("groups/") and k.count("/") == 1)
    with pg.expect_file_chooser() as fc: pg.click("#bkImport")
    fc.value.set_files(path); pg.wait_for_timeout(400); pg.click("#cfYes"); pg.wait_for_timeout(2000)
    dd = docs(pg)
    new = [k for k in dd if k.startswith("groups/") and k.count("/") == 1 and k not in before]
    assert len(new) == 1, new
    ng = new[0]
    ngames = {x["id"]: x for x in dd[ng + "/shelf/main"]["games"]}
    assert ngames["a1"]["mode"] == "max" and ngames["w1"]["mode"] == "place", ngames
    assert ngames["a1"]["added"] == 1700000000000 and ngames["w1"]["exps"][0]["added"] == 1710000000000
    assert ngames["w1"]["exps"][0].get("off") is True and ngames["a1"]["note"] == "Zasady domowe"
    assert dd.get(ng + "/covers/a1", {}).get("img") == img, "okładka nie wróciła z kopii"
    assert dd.get(ng + "/thumbs/a1", {}).get("img"), "brak miniatury po imporcie"
    nplays = [v for k, v in dd.items() if k.startswith(ng + "/plays/")]
    assert len(nplays) == 3, len(nplays)
    np2 = [v for v in nplays if v.get("note")][0]
    assert np2["place"] == "u Michała" and np2["duration"] == 55 and np2["note"] == "Remis po dogrywce"
    assert "Marta <3" in dd[ng + "/shelf/main"]["players"]
    return pg

@test
def okladka_bez_ponownej_kompresji(c):
    import base64, tempfile
    pg = c.open(seed())
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Catan') .xed"); pg.wait_for_timeout(300)
    f = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False); f.write(JPG); f.close()
    with pg.expect_file_chooser() as fc: pg.click("#geCovAdd")
    fc.value.set_files(f.name); pg.wait_for_timeout(1200)
    img = docs(pg).get("groups/G1/covers/c1", {}).get("img", "")
    assert img == "data:image/jpeg;base64," + base64.b64encode(JPG).decode(), "mały JPEG nie powinien być kompresowany ponownie"
    assert docs(pg).get("groups/G1/thumbs/c1", {}).get("img"), "brak miniatury nowej okładki"
    return pg

@test
def duza_okladka_miniatura_i_pelna(c):
    # duża okładka: na liście mała miniatura, w powiększeniu pełny obrazek z covers
    import base64, tempfile
    pg = c.open(seed())
    big = pg.evaluate("() => { const c = document.createElement('canvas'); c.width = 1200; c.height = 900; const x = c.getContext('2d'); for (let i = 0; i < 60; i++) { x.fillStyle = 'hsl(' + i * 6 + ',70%,50%)'; x.fillRect(i * 20, 0, 20, 900); } return c.toDataURL('image/jpeg', 0.9); }")
    f = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False); f.write(base64.b64decode(big.split(",", 1)[1])); f.close()
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Catan') .xed"); pg.wait_for_timeout(300)
    with pg.expect_file_chooser() as fc: pg.click("#geCovAdd")
    fc.value.set_files(f.name); pg.wait_for_timeout(1500)
    dd = docs(pg)
    full, th = dd["groups/G1/covers/c1"]["img"], dd["groups/G1/thumbs/c1"]["img"]
    assert len(th) < 60000 and len(th) < len(full), (len(th), len(full))
    w = pg.evaluate("s => new Promise(r => { const i = new Image(); i.onload = () => r([i.width, i.height]); i.src = s; })", th)
    assert max(w) == 240, w
    pg.reload(); pg.wait_for_selector("#appView:not([hidden])"); pg.wait_for_timeout(500)
    pg.click("#tabbar .tb[data-view=games]"); pg.wait_for_timeout(300)
    assert pg.get_attribute("#list li.game:has-text('Catan') .gcov", "src") == th, "lista powinna pokazywać miniaturę"
    pg.click("#list li.game:has-text('Catan') .gcov"); pg.wait_for_timeout(500)
    assert pg.get_attribute("#imgBig", "src") == full, "powiększenie powinno pokazywać pełną okładkę"
    pg.click("#imgOv"); pg.wait_for_timeout(200)
    # usunięcie okładki usuwa też miniaturę
    pg.click("#openList"); pg.wait_for_timeout(300)
    pg.click("#allList li.game:has-text('Catan') .xed"); pg.wait_for_timeout(300)
    pg.click("#geCovDel"); pg.wait_for_timeout(200); pg.click("#cfYes"); pg.wait_for_timeout(500)
    dd = docs(pg)
    assert "groups/G1/covers/c1" not in dd and "groups/G1/thumbs/c1" not in dd, "okładka lub miniatura nie usunięta"
    return pg

@test
def animacje_losowania_stol_i_wieczor(c):
    for th, sel in (("table", ".rv-dice .die"), ("evening", ".rv-cards .cw")):
        d = seed(); d["docs"]["prefs/uA"] = {"theme": th, "fx": True, "updatedAt": 1}
        pg = c.open(d)
        assert pg.evaluate("document.documentElement.dataset.theme") == th, th
        pg.click("#tabbar .tb[data-view=draw]"); pg.click("#drawBtn"); pg.wait_for_timeout(700)
        assert pg.query_selector(sel), "brak animacji losowania w motywie " + th
        pg.wait_for_timeout(4500)
        assert not pg.query_selector(sel) and pg.inner_text("#stage .name").strip(), "animacja " + th + " nie kończy się nazwą gry"
        assert visible(pg, "#afterDraw"), "po animacji " + th + " brak przycisków"
        if th == "table": pg.close()
    return pg

@test
def wszystkie_zakladki_bez_bledow(c):
    pg = c.open(seed())
    for v in ("draw", "games", "news", "results", "more"):
        pg.click(f"#tabbar .tb[data-view={v}]"); pg.wait_for_timeout(250)
        assert visible(pg, f"#v-{v}"), "nie otwiera się zakładka " + v
    pg.click("#tabbar .tb[data-view=games]"); pg.click("#openList"); pg.wait_for_timeout(300)
    assert visible(pg, "#ov"), "nie otwiera się lista gier"
    return pg

def main():
    url = build_site().as_uri()
    fails = 0
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        c = Ctx(b, url)
        only = os.environ.get("ONLY")
        for t in [t for t in TESTS if not only or only in t.__name__]:
            pg = None
            try:
                pg = t(c)
                if pg is not None and pg.errors:
                    raise AssertionError("błędy JS: " + "; ".join(pg.errors))
                print("OK    ", t.__name__)
            except Exception as e:
                fails += 1
                print("BŁĄD  ", t.__name__, "→", e)
                if not isinstance(e, AssertionError): traceback.print_exc()
                if pg is not None:
                    os.makedirs("test-shots", exist_ok=True)
                    try: pg.screenshot(path=f"test-shots/{t.__name__}.png")
                    except Exception: pass
            finally:
                if pg is not None: pg.close()
        b.close()
    n = len([t for t in TESTS if not os.environ.get("ONLY") or os.environ["ONLY"] in t.__name__])
    print(f"\n{n - fails}/{n} testów przeszło")
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    main()

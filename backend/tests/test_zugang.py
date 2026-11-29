"""Task 30: Workflow Zugang (Spec §23). Miniwelt, Start Sa 28.11. 10:00, R8 in N1, ETA 23:30."""
from pipeline import eingang, praedikat
from pipeline.kern import bauen
from tests.conftest import N1, R8, SN1, t

TUER = "zugang:apartment_door"
BATTERIE = f"objektbetreuung/batterien/{SN1}#1"
ERSATZ = f"gaestekommunikation/ersatzzugang/{R8}#1"
TUER_ZU = {"probleme": [{"fallart": "zugang", "symptom": "kein_zugang", "objekt": TUER,
                         "meldungen": [["defekt", "ja"]]}]}


def neu():
    return bauen("mini", t("2026-11-28T10:00"), stufe2=False)


def geraet(p, zeit, ereignis, prozent=None):
    p.vorspulen(t(zeit))
    return p.einliefern(eingang.geraet(t(zeit), ereignis, SN1, p.welt, prozent=prozent))


def tuer(p):
    treffer = [v for v in p.vorgaenge.values() if v.fallart == "zugang" and v.objekt == TUER]
    assert len(treffer) == 1
    return treffer[0]


def ersatz_nachrichten(p):
    return [n for n in p.aw.gast_nachrichten.get(R8, []) if "{geheim:ersatz:" in n["text"]]


def bestaetigen(p, v, rolle="lead_objektbetreuung"):
    return p.fakt(v.id, "code_bestaetigt", "ja", bezug=f"ersatz:{N1}", rolle=rolle)


def test_akku_ticket_vor_anreise():
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    v = tuer(p)
    tk = v.tickets[BATTERIE]
    assert tk.soll.vor_ort and tk.soll.abteilung == "objektbetreuung"
    assert tk.soll.frist == t("2026-11-28T21:30")        # ETA 23:30 − 2 Std.
    zeilen = geraet(p, "2026-11-28T18:30", "akku", prozent=5)
    assert any(z.art == "GEÄNDERT" and BATTERIE in z.text for z in zeilen)
    assert tuer(p) is v
    assert [k for k in v.tickets if "/batterien/" in k] == [BATTERIE]
    assert "5 %" in v.tickets[BATTERIE].soll.ergebnis


def test_fehlgeschlagen_ersatzzugang_sofort():
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    v = tuer(p)
    bestaetigen(p, v)
    assert v.wert("code_bestaetigt", f"ersatz:{N1}") == "ja"
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    tk = v.tickets[ERSATZ]
    assert tk.status == "erledigt"
    assert tk.ausgefuehrt_um == t("2026-11-28T23:46")
    assert "{geheim:ersatz:" + N1 + "}" in tk.soll.detail("text")
    assert len(ersatz_nachrichten(p)) == 1
    assert not any(k.startswith("objektbetreuung/aufschliessen#") for k in v.tickets)
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund


def test_ersatzcode_nur_bestaetigt():
    p = neu()
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    v = tuer(p)
    zeilen = bestaetigen(p, v, rolle="gast")                # R46: der Gast bestätigt keinen Code
    assert any(z.art == "IGNORIERT" and "code_bestaetigt" in z.text for z in zeilen)
    auf = v.tickets["objektbetreuung/aufschliessen#1"]
    assert auf.soll.vor_ort and auf.status != "zurueckgezogen"
    assert ERSATZ not in v.tickets
    assert ersatz_nachrichten(p) == []
    eta = [k for k in v.tickets if k.startswith(f"gaestekommunikation/info/{R8}/aufschliessen#")]
    assert eta and v.tickets[eta[0]].status == "erledigt"


def test_kein_doppel_bei_gastnachricht():
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    bestaetigen(p, tuer(p))
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    p.vorspulen(t("2026-11-28T23:47"))
    p.einliefern(eingang.nachricht(t("2026-11-28T23:47"), "gast", "Gast", "Tür geht nicht",
                                   p.welt, reservierung=R8, verstanden=TUER_ZU))
    v = tuer(p)
    assert len(ersatz_nachrichten(p)) == 1
    assert [k for k in v.tickets if "/ersatzzugang/" in k] == [ERSATZ]


def test_schluessel_rueckgabe_folgeaufgabe():
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    v = tuer(p)
    bestaetigen(p, v)
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    p.vorspulen(t("2026-11-28T23:55"))
    p.fakt(v.id, "gast_drin", "ja", bezug=R8, rolle="gast")
    assert v.status == "offen"                              # Schloss noch nicht geprüft
    p.vorspulen(t("2026-11-29T09:00"))
    p.erledigt(v.tickets[BATTERIE].id, absender="Objektbetreuung")
    assert v.status in ("geloest", "erledigt")
    folge = [f for f in p.folgeaufgaben if f.aus_vorgang == v.id]
    assert any(f.abteilung == "reinigung" and "Ersatzschlüssel" in f.text for f in folge)


def test_nacht_telefon_rueckruf():
    p = neu()
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    p.vorspulen(t("2026-11-28T23:52"))
    p.einliefern(eingang.telefon(t("2026-11-28T23:52"), "gast", "Gast", "Ich komme nicht rein",
                                 p.welt, reservierung=R8, verstanden=TUER_ZU))
    v = tuer(p)
    tk = v.tickets[f"telefonservice_extern/rueckruf/{R8}#1"]
    assert tk.soll.abteilung == "telefonservice_extern"
    assert tk.status not in ("zurueckgezogen", "erledigt")


def test_kein_rueckruf_ohne_anruf():
    p = neu()
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    assert not any("/rueckruf/" in k for k in tuer(p).tickets)


def test_ankunft_wache_eta():
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    v = tuer(p)
    p.vorspulen(t("2026-11-28T12:00"))
    p.einliefern(eingang.nachricht(t("2026-11-28T12:00"), "gast", "Gast", "Wir sind 23:40 da",
                                   p.welt, reservierung=R8, vorgang=v.id,
                                   verstanden={"fallart": "zugang",
                                               "meldungen": [["ankunft_eta", "23:40"]]}))
    assert v.wert("ankunft_eta", R8) == "23:40"
    assert v.tickets[BATTERIE].soll.frist == t("2026-11-28T21:30")


NACHFRAGE = {"probleme": [{"fallart": "zugang", "symptom": "zugang_fehlgeschlagen", "objekt": TUER}]}


def _nachfrage(p, zeit, text, merkmale=()):
    p.vorspulen(t(zeit))
    p.einliefern(eingang.nachricht(t(zeit), "gast", "Gast", text, p.welt, reservierung=R8,
                                   verstanden={**NACHFRAGE, "merkmale": list(merkmale)}))


def test_nachfrage_kurz_und_erneut():
    """K6, S02#8/#9: Nachfrage ohne neuen Stand → Code-Nachricht erneut (Platzhalter);
    Merkmal `kurz` → kurze Form (≤ 300 Zeichen). Eine Meldung mit Fakt schickt nichts doppelt."""
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    bestaetigen(p, tuer(p))
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    p.vorspulen(t("2026-11-28T23:47"))
    p.einliefern(eingang.nachricht(t("2026-11-28T23:47"), "gast", "Gast", "Tür geht nicht",
                                   p.welt, reservierung=R8, verstanden=TUER_ZU))
    assert len(ersatz_nachrichten(p)) == 1
    _nachfrage(p, "2026-11-28T23:58", "Handy fast leer, bitte kurz", merkmale=["kurz"])
    nachrichten = ersatz_nachrichten(p)
    assert len(nachrichten) == 2
    assert len(nachrichten[-1]["text"]) <= 300 and "{geheim:ersatz:" + N1 + "}" in nachrichten[-1]["text"]
    assert len(nachrichten[-1]["text"]) < len(nachrichten[0]["text"])
    _nachfrage(p, "2026-11-29T00:15", "Bin an der Box, welcher Code?")
    assert len(ersatz_nachrichten(p)) == 3
    assert sorted(k for k in tuer(p).tickets if "/ersatzzugang/" in k) == [ERSATZ, ERSATZ + ".n1",
                                                                         ERSATZ + ".n2"]
    ok, grund = praedikat.pruefen({"geheim_sauber": True}, p, p.welt)
    assert ok, grund


def test_nachfrage_vor_versand_zaehlt_nicht():
    """Nachfragen vor dem ersten Versand lösen keine zweite Code-Nachricht aus."""
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    _nachfrage(p, "2026-11-28T20:00", "Wie komme ich rein?")
    bestaetigen(p, tuer(p))
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    assert len(ersatz_nachrichten(p)) == 1


def test_kein_neuer_code_wenn_gast_drin():
    """Review K6: Ist der Gast drin, löst ein „Danke“ keine weitere Code-Nachricht aus."""
    p = neu()
    geraet(p, "2026-11-28T10:00", "akku", prozent=9)
    bestaetigen(p, tuer(p))
    geraet(p, "2026-11-28T23:46", "code_ohne_schloss")
    assert len(ersatz_nachrichten(p)) == 1
    p.vorspulen(t("2026-11-28T23:55"))
    p.fakt(tuer(p).id, "gast_drin", "ja", bezug=R8, rolle="gast")
    _nachfrage(p, "2026-11-28T23:58", "Danke, wir sind drin!")
    assert len(ersatz_nachrichten(p)) == 1

"""Task 37: Ursache, Serie, Kostenträger (Spec §30). Alles auf der Miniwelt.

Der Kern ruft `ursache.pruefen(p, v)` nach dem Durchrechnen eines Defekt-Vorgangs, sobald der
Haken in `pipeline/kern.py` steht (Bericht Task 37). Jeder Test aus dem Bauplan steht zweimal:
einmal wörtlich ohne eigenen Aufruf (braucht den Haken, sonst `skipif`) und einmal mit
`pruefen` von Hand (`_direkt`), damit die Logik schon ohne Haken geprüft wird.
"""
import pytest

from pipeline import eingang, kern, kostentraeger, ursache
from pipeline.kern import bauen
from pipeline.modell import Vorgang
from pipeline.workflows import ursache as workflow
from tests.conftest import M1, M2, M3, N3, R1, t

HAKEN = hasattr(kern, "ursache")
braucht_haken = pytest.mark.skipif(
    not HAKEN, reason="Kern-Haken fehlt: kern.py ruft ursache.pruefen nach dem Durchrechnen")

THERME = {"fallart": "defekt", "symptom": "therme_stoerung", "meldungen": [["defekt", "ja"]]}
SCHIMMEL = {"fallart": "defekt", "symptom": "schimmel", "meldungen": [["defekt", "ja"]]}
RAUCHMELDER = {"fallart": "defekt", "symptom": "rauchmelder", "meldungen": [["defekt", "ja"]]}
ANGEBOT = {"fallart": "ursache", "symptom": "therme_stoerung",
           "meldungen": [["angebot_eur", "3800"]]}


def neu(start="2026-11-28T10:00"):
    return bauen("mini", t(start), stufe2=False)


def melde(p, zeit, verstanden, wohnung, direkt, rolle="gast", absender="Gast", quelle="chat",
          text="Es geht nicht"):
    p.vorspulen(t(zeit))
    p.einliefern(eingang.nachricht(t(zeit), rolle, absender, text, p.welt, wohnung=wohnung,
                                   verstanden=verstanden, quelle=quelle))
    v = max((x for x in p.vorgaenge.values() if x.fallart == "defekt"), key=lambda x: x.id,
            default=None)
    if direkt and v is not None:
        ursache.pruefen(p, v)
    return v


def vorgaenge(p, fallart):
    return [v for v in p.vorgaenge.values() if v.fallart == fallart]


# ---------- frühere Meldungen ----------

def _fruehere(direkt):
    p = neu()
    p.archiv.eintragen(N3, t("2026-11-11T10:00"), "heizung", "auftrag:maintenance",
                       "Therme gereinigt, Tausch empfohlen")
    v = melde(p, "2026-11-28T10:05", THERME, N3, direkt)
    assert v.wert("fruehere_meldungen") == "1"
    u = vorgaenge(p, "ursache")
    assert len(u) == 1
    u = u[0]
    assert u.wohnung_ids == [N3] and u.symptom == "heizung"
    assert v.id in u.verknuepft and u.id in v.verknuepft
    assert v.ursache is None                      # `ursache` bleibt dem Haus-Vorgang vorbehalten
    belege = workflow.belege(u)
    assert len(belege) == 2                       # Archiv (11.11.) und die neue Meldung
    assert belege[0].startswith("11.11.26") and "Tausch empfohlen" in belege[0]
    return p, v, u


@braucht_haken
def test_fruehere_meldungen_zaehlen():
    _fruehere(False)


def test_fruehere_meldungen_zaehlen_direkt():
    p, v, u = _fruehere(True)
    ursache.pruefen(p, v)                         # idempotent
    assert len(vorgaenge(p, "ursache")) == 1
    assert len(workflow.belege(u)) == 2


def test_erste_meldung_ist_keine_ursache():
    p = neu()
    v = melde(p, "2026-11-28T10:05", THERME, N3, True)
    assert v.wert("fruehere_meldungen") is None
    assert vorgaenge(p, "ursache") == []


def test_zweiter_defekt_haengt_am_selben_ursache_vorgang():
    p = neu()
    p.archiv.eintragen(N3, t("2026-11-11T10:00"), "heizung", "auftrag:maintenance", "Tausch empfohlen")
    melde(p, "2026-11-28T10:05", THERME, N3, True)
    melde(p, "2026-11-28T10:10", {**THERME, "symptom": "keine_heizung"}, N3, True)
    assert len(vorgaenge(p, "ursache")) == 1       # eine Ursache je Wohnung und Familie


def test_vorgang_ausserhalb_der_familie_ohne_ursache():
    p = neu()
    p.archiv.eintragen(N3, t("2026-11-11T10:00"), "heizung", "auftrag:maintenance", "x")
    v = melde(p, "2026-11-28T10:05", {**THERME, "symptom": "kein_wc"}, N3, True)
    assert v.wert("fruehere_meldungen") is None and vorgaenge(p, "ursache") == []


# ---------- Angebot, Eigentümer, Schimmel ----------

def _angebot(direkt):
    p = neu()
    p.archiv.eintragen(N3, t("2026-11-11T10:00"), "heizung", "auftrag:maintenance",
                       "Therme gereinigt, Tausch empfohlen")
    melde(p, "2026-11-28T10:05", THERME, N3, direkt)
    melde(p, "2026-11-28T10:10", ANGEBOT, N3, direkt, rolle="handwerker",
          absender="Heizung Beispiel", quelle="mail",
          text="Angebot Therme Lindenweg Hinterhaus\nNeue Therme inkl. Montage: 3800 EUR.")
    u = vorgaenge(p, "ursache")
    assert len(u) == 1                            # das Angebot hängt am selben Vorgang
    u = u[0]
    assert u.wert("angebot_eur") == "3800"
    ticket = u.tickets["objektbetreuung/eigentuemer_anruf#1"]
    assert ticket.soll.detail("angebot_eur") == "3800"
    assert "Tausch empfohlen" in ticket.soll.detail("belege")
    assert ticket.soll.abteilung == "objektbetreuung"


def _schimmel(direkt):
    p = neu()
    p.archiv.eintragen(M3, t("2026-10-20T10:00"), "schimmel", "gespraech", "Feuchte Wand im Bad")
    melde(p, "2026-11-28T10:05", SCHIMMEL, M3, direkt)
    fotos = [f for f in p.folgeaufgaben if f.abteilung == "reinigung"]
    assert len(fotos) == 1 and "fotografieren" in fotos[0].text
    assert fotos[0].wohnung_id == M3


@braucht_haken
def test_ursache_ticket_mit_angebot():
    _angebot(False)
    _schimmel(False)


def test_ursache_ticket_mit_angebot_direkt():
    _angebot(True)
    _schimmel(True)


def test_angebot_vor_dem_defekt():
    """Die Mail kommt zuerst: sie legt den Ursache-Vorgang an, der Defekt findet ihn."""
    p = neu()
    p.archiv.eintragen(N3, t("2026-11-11T10:00"), "heizung", "auftrag:maintenance", "x")
    melde(p, "2026-11-28T10:00", ANGEBOT, N3, True, rolle="handwerker",
          absender="Heizung Beispiel", quelle="mail", text="Neue Therme: 3800 EUR")
    melde(p, "2026-11-28T10:05", THERME, N3, True)
    u = vorgaenge(p, "ursache")
    assert len(u) == 1 and "objektbetreuung/eigentuemer_anruf#1" in u[0].tickets


def test_limit_des_eigentuemers_entscheidet_ueber_den_anruf():
    p = neu()
    v = Vorgang(id=90, fallart="ursache", symptom="heizung", wohnung_ids=[N3], haus_id="h",
                eroeffnet_um=t("2026-11-28T10:00"))
    p.vorgaenge[v.id] = v
    schluessel = "objektbetreuung/eigentuemer_anruf#1"
    p.fakt(v.id, "angebot_eur", "3800")
    assert v.tickets[schluessel].status != "zurueckgezogen"        # kein Limit bekannt
    p.fakt(v.id, "eigentuemer_limit_eur", "5000")
    assert v.tickets[schluessel].status == "zurueckgezogen"        # unter dem Limit
    p.fakt(v.id, "eigentuemer_limit_eur", "2000")
    assert v.tickets[schluessel].status != "zurueckgezogen"


# ---------- Eigentümer lehnt ab ----------

def _lehnt_ab(direkt):
    p = neu()
    p.archiv.eintragen(M3, t("2026-10-20T10:00"), "schimmel", "gespraech", "Feuchte Wand im Bad")
    v = melde(p, "2026-11-28T10:05", SCHIMMEL, M3, direkt)
    u = vorgaenge(p, "ursache")[0]
    k = p._kontext()
    assert kostentraeger.traeger(v, k, "Anfahrt", "reparatur_spaeter") == "eigentuemer"
    p.vorspulen(t("2026-11-28T10:30"))
    p.fakt(u.id, "eigentuemer_lehnt_ab", "ja", rolle="objektbetreuung", absender="Objektbetreuung")
    ticket = u.tickets["lead_objektbetreuung/kosten_klaeren#1"]
    assert ticket.soll.abteilung == "lead_objektbetreuung"
    assert "Feuchte Wand" in ticket.soll.detail("belege")      # Belegliste liegt bei
    assert ticket.soll.detail("traeger") == "arbio"
    assert kostentraeger.traeger(v, p._kontext(), "Anfahrt", "reparatur_spaeter") == "arbio"
    p.durchrechnen(v, p.uhr.jetzt())
    assert v.weg.kosten and {tr for _, tr in v.weg.kosten_traeger} == {"arbio"}


@braucht_haken
def test_eigentuemer_lehnt_ab_belege():
    _lehnt_ab(False)


def test_eigentuemer_lehnt_ab_belege_direkt():
    _lehnt_ab(True)


# ---------- Serie ----------

def _serie(direkt):
    p = neu()
    melde(p, "2026-11-28T10:05", RAUCHMELDER, M2, direkt)
    aufgaben = [f for f in p.folgeaufgaben if f.abteilung == "objektbetreuung"]
    assert len(aufgaben) == 1
    assert "2 weitere Geräte gleichen Typs" in aufgaben[0].text
    assert "Musterhof" in aufgaben[0].text and "Smoke detector" in aufgaben[0].text
    assert M1 in p.welt.in_anlage(p.welt.wohnung(M2).anlage)
    if direkt:
        ursache.pruefen(p, p.vorgaenge[aufgaben[0].aus_vorgang])
        assert len([f for f in p.folgeaufgaben if f.abteilung == "objektbetreuung"]) == 1


@braucht_haken
def test_serie_im_haus():
    _serie(False)


def test_serie_im_haus_direkt():
    _serie(True)


def test_serie_ohne_gleiches_geraet_keine_aufgabe():
    p = neu()
    v = melde(p, "2026-11-28T10:05", {**RAUCHMELDER, "symptom": "geraet_defekt"}, M2, True)
    assert ursache.serie(p, v) == [] and p.folgeaufgaben == []


# ---------- Kostenträger ----------

def test_kostentraeger_regeln():
    p = neu()
    k = p._kontext()
    zeit = t("2026-11-28T10:00")

    def vorgang(fallart, symptom, **kw):
        return Vorgang(id=91, fallart=fallart, symptom=symptom, wohnung_ids=[M1], haus_id="h",
                       eroeffnet_um=zeit, **kw)

    reparatur = vorgang("defekt", "dusche_defekt")
    assert kostentraeger.traeger(reparatur, k, "Anfahrt", "reparatur_jetzt") == "eigentuemer"
    assert kostentraeger.traeger(vorgang("defekt", "schaden_gast"), k, "Schaden") == "gast"
    assert kostentraeger.traeger(vorgang("wissenskonflikt", None), k, "Gutschrift") == "arbio"
    assert kostentraeger.traeger(vorgang("gebaeude", "kein_warmwasser", umfang="haus"), k,
                                 "Notdienst") == "hausverwaltung"
    assert kostentraeger.traeger(reparatur, k, "Hold blockiert", "umzug") == "arbio"
    assert set(kostentraeger.TRAEGER) == {"arbio", "eigentuemer", "gast", "plattform",
                                          "hausverwaltung"}


def test_wegwahl_setzt_kosten_traeger():
    p = neu("2026-12-03T08:55")
    p.einliefern(eingang.nachricht(
        t("2026-12-03T09:00"), "gast", "Gast", "Dusche kaputt", p.welt, reservierung=R1,
        verstanden={"fallart": "defekt", "symptom": "dusche_defekt",
                    "meldungen": [["defekt", "ja"]]}))
    v = next(x for x in p.vorgaenge.values() if x.fallart == "defekt")
    assert v.weg.kosten
    assert [text for text, _ in v.weg.kosten_traeger] == [text for text, _ in v.weg.kosten]
    erwartet = "arbio" if v.weg.name in kostentraeger.ARBIO_WEGE else "eigentuemer"
    assert {tr for _, tr in v.weg.kosten_traeger} == {erwartet}
    for weg in v.karte:                            # jede Zeile jeder Karte hat einen Träger
        assert len(weg.kosten_traeger) == len(weg.kosten)
        assert all(tr in kostentraeger.TRAEGER for _, tr in weg.kosten_traeger)

"""Task 33: Wünsche (Spec §26): Artikel, Parken, Gepäck, Wäsche. Alles auf der Miniwelt."""
from pipeline import eingang, praedikat
from pipeline.kern import bauen
from pipeline.workflows import wunsch
from tests.conftest import K4, M1, M2, M4, N1, R1, R3, R7, R8, t


def neu(start):
    return bauen("mini", t(start), stufe2=False)


def sag(p, zeit, text, anliegen, reservierung):
    p.vorspulen(t(zeit))
    s = eingang.nachricht(t(zeit), "gast", "Gast", text, p.welt, reservierung=reservierung,
                          verstanden={"anliegen": anliegen})
    return p.einliefern(s)


def wunsch_vorgang(p):
    liste = [v for v in p.vorgaenge.values() if v.fallart == "wunsch"]
    assert len(liste) == 1
    return liste[0]


def texte(p, res):
    return [n["text"] for n in p.aw.gast_nachrichten.get(res, [])]


def test_gegenstand_aus_nachbarwohnung():
    p = neu("2026-12-03T09:00")
    sag(p, "2026-12-03T09:00", "Wir brauchen ein Babybett.",
        [{"art": "gegenstand", "gegenstand": "Baby cot"}], R7)
    v = wunsch_vorgang(p)
    assert v.wohnung_ids == [M4] and v.geschichte == R7
    tk = v.tickets[f"reinigung/bringen/Baby cot/{R7}#1"]
    assert tk.soll.frist == t("2026-12-04T12:00")
    assert tk.soll.detail("von") == M2 and tk.soll.detail("nach") == M4
    assert tk.soll.vor_ort and tk.status == "ausgefuehrt"
    assert p.aw.posteingang["reinigung"][-1]["ticket"] == tk.id
    assert not [s for s in v.tickets if s.startswith("lager/kauf")]


def test_gegenstand_nur_in_anderer_stadt_ist_absage():
    """R19 wohnt in N1 (Nordstadt); das Babybett in M2 liegt in der Südstadt: Absage."""
    p = neu("2026-12-01T09:00")
    sag(p, "2026-12-01T09:00", "Babybett?", [{"art": "gegenstand", "gegenstand": "Baby cot"}],
        "rsv-mini00000019")
    v = wunsch_vorgang(p)
    assert not [s for s in v.tickets if s.startswith(("reinigung/bringen", "lager/"))]
    assert [s for s in v.tickets if "wunsch_absage" in s]


def test_gegenstand_kaufen():
    p = neu("2026-12-03T09:00")
    sag(p, "2026-12-03T09:00", "Hochstuhl?", [{"art": "gegenstand", "gegenstand": "High chair"}],
        R1)
    v = wunsch_vorgang(p)
    kauf = v.tickets["lager/kauf/High chair#1"]
    assert kauf.soll.betrag_eur == 35
    assert kauf.status == "ausgefuehrt" and kauf.freigabe_bei is None
    assert p.aw.posteingang["lager"][-1]["ticket"] == kauf.id
    bringen = v.tickets[f"reinigung/bringen/High chair/{R1}#1"]
    assert bringen.status == "offen"                 # wartet auf die Lieferung
    p.erledigt(kauf.id, "geliefert")
    assert v.wert("geliefert", "High chair") == "ja"
    assert kauf.status == "erledigt" and bringen.status == "ausgefuehrt"


def test_gegenstand_unbekannt_absage():
    p = neu("2026-12-03T09:00")
    sag(p, "2026-12-03T09:00", "Eine Spielkonsole?",
        [{"art": "gegenstand", "gegenstand": "Spielkonsole"}], R1)
    v = wunsch_vorgang(p)
    assert [s for s in v.tickets if "wunsch_absage" in s]
    assert not [s for s in v.tickets if s.startswith(("lager/", "reinigung/"))]
    assert "Spielkonsole" in texte(p, R1)[-1]


def test_gegenstand_steht_schon_da_nach_umzug():
    p = neu("2026-12-03T09:00")
    p.kalender.umbuchen(R7, M2)                      # Umzug: das Babybett steht in M2 bereit
    sag(p, "2026-12-03T09:00", "Babybett?", [{"art": "gegenstand", "gegenstand": "Baby cot"}], R7)
    v = wunsch_vorgang(p)
    assert not [s for s in v.tickets if s.startswith(("reinigung/bringen", "lager/"))]
    assert f"reinigung/aufbauen/{R7}#1" in v.tickets
    assert [s for s in v.tickets if "wunsch_aufbau" in s]


def test_parken_erst_nach_zahlung():
    p = neu("2026-12-01T09:00")
    sag(p, "2026-12-01T09:00", "Wir kommen mit dem Auto.", [{"art": "parken", "wert": "Auto"}], R1)
    v = wunsch_vorgang(p)
    hold = v.tickets["zentrale_planung/stellplatz#1"]
    assert hold.soll.aktion == "hold" and hold.status == "ausgefuehrt"
    assert hold.soll.detail("von") == "2026-12-02" and hold.soll.detail("bis") == "2026-12-06"
    link = v.tickets[f"gaestekommunikation/zahlungslink/{R1}/parken#1"]
    assert link.status == "erledigt"
    assert [z["betrag"] for z in p.aw.zahlungslinks.values()] == ["60"]      # 15 × 4 Nächte
    assert not [s for s in v.tickets if "parken_zufahrt" in s]               # erst nach Zahlung
    # Fernbedienung liegt in der Wohnung: Hinweis jetzt, Folgeaufgabe an die Reinigung
    assert [s for s in v.tickets if "parken_hinweis" in s]
    assert any("Küchenschublade" in x for x in texte(p, R1))
    assert wunsch.folgeaufgaben(v, p._kontext()) == [
        ("reinigung", "Garagen-Fernbedienung ins Schlüsselfach legen", None)]
    assert v.status == "offen"

    p.fakt(v.id, "bezahlt", "ja", R1)
    assert [s for s in v.tickets if "parken_zufahrt" in s]
    assert hold.status == "erledigt"
    assert any("confirmed" in x for x in texte(p, R1))   # R1: Gast spricht Italienisch, Vorlage englisch
    assert len(p.aw.zahlungslinks) == 1              # kein zweiter Link


def test_parken_gast_hat_selbst_geparkt():
    p = neu("2026-12-03T09:00")
    sag(p, "2026-12-03T09:00", "Parken?", [{"art": "parken"}], R1)
    v = wunsch_vorgang(p)
    p.fakt(v.id, "gast_selbsthilfe", "strasse", R1, rolle="gast")
    assert v.tickets["zentrale_planung/stellplatz#1"].status == "zurueckgezogen"


def test_kein_parkplatz_wissensluecke():
    p = neu("2026-11-28T10:00")
    sag(p, "2026-11-28T10:00", "Gibt es einen Parkplatz?", [{"art": "parken"}], R8)
    v = wunsch_vorgang(p)
    assert v.wohnung_ids == [N1]
    assert [s for s in v.tickets if "parken_absage" in s]
    assert not [s for s in v.tickets if s.startswith(("zentrale_planung/", "gaestekommunikation/zahlungslink"))]
    luecke = v.tickets["objektbetreuung/wissen/parken#1"]
    assert luecke.soll.abteilung == "objektbetreuung" and luecke.soll.nachweis == "antwort"
    assert "parking space at Lindenweg 11" in texte(p, R8)[-1]   # R8: englische Vorlage
    p.erledigt(luecke.id, "Parkhaus an der Ecke")
    assert luecke.status == "erledigt"


def test_gepaeck_tipp():
    p = neu("2026-11-28T09:00")
    sag(p, "2026-11-28T09:00", "Können wir das Gepäck früher abgeben?", [{"art": "gepaeck"}], R3)
    k4 = next(e["text"] for e in p.welt.wissen if e["id"] == K4)
    assert k4 in texte(p, R3)[-1]                    # Tipp aus dem Stadtwissen
    v = wunsch_vorgang(p)
    assert not [s for s in v.tickets if s.startswith("objektbetreuung/wissen")]
    assert not [s for s in v.tickets if "gepaeck_ja" in s]


def test_gepaeck_frei_und_sauber():
    p = neu("2026-12-02T10:00")
    sag(p, "2026-12-02T10:00", "Gepäck schon abstellen?", [{"art": "gepaeck"}], R1)
    assert "vacant and cleaned" in texte(p, R1)[-1]


def test_abruf_artikel_nach_belegung():
    p = neu("2026-11-28T09:00")
    sag(p, "2026-11-28T09:00", "Napf für den Hund?",
        [{"art": "gegenstand", "gegenstand": "Dog bowl"}], R3)
    v = wunsch_vorgang(p)
    tk = v.tickets[f"reinigung/aufbauen/{R3}#1"]
    assert "Dog bowl aufstellen" in tk.soll.detail("aufbauen")
    assert "Baby cot" not in tk.soll.detail("aufbauen")      # R3 hat kein Baby
    assert tk.soll.vor_ort and tk.soll.detail("wohnung") == M2


def test_waesche_service_unter_schwelle():
    p = neu("2026-12-03T09:00")
    sag(p, "2026-12-03T09:00", "Trikots waschen?", [{"art": "waesche"}], R1)
    v = wunsch_vorgang(p)
    tk = v.tickets[f"reinigung/waesche/{R1}#1"]
    assert tk.soll.betrag_eur == 25 and tk.status == "ausgefuehrt" and tk.freigabe_bei is None


def test_zwei_wuensche_eine_geschichte():
    p = neu("2026-12-03T09:00")
    sag(p, "2026-12-03T09:00", "Hochstuhl und Parken?",
        [{"art": "gegenstand", "gegenstand": "High chair"}, {"art": "parken"}], R1)
    # K6 (ABDECKUNG S05#P2): Parken ist ein eigener Vorgang am Objekt `zugang:garage`,
    # beide Vorgänge gehören zur selben Gastgeschichte.
    liste = {v.objekt: v for v in p.vorgaenge.values() if v.fallart == "wunsch"}
    assert set(liste) == {"wohnung", "zugang:garage"}
    assert "lager/kauf/High chair#1" in liste["wohnung"].tickets
    assert "zentrale_planung/stellplatz#1" in liste["zugang:garage"].tickets
    assert liste["wohnung"].geschichte == liste["zugang:garage"].geschichte == R1


def test_keine_codes_und_ziffern_im_protokoll():
    p = neu("2026-12-01T09:00")
    sag(p, "2026-12-01T09:00", "Alles Mögliche",
        [{"art": "parken"}, {"art": "gepaeck"}, {"art": "gegenstand", "gegenstand": "High chair"}],
        R1)
    assert praedikat.ziffern_verstoesse(
        "\n".join(z.text for z in p.protokoll.zeilen)) == []
    assert [z for z in p.protokoll.zeilen if z.art == "BLOCKER"] == []
    assert M1 in p.welt.wohnungen


def test_parken_eigenes_objekt_und_nachfrage():
    """K6, S05#P2/#4: Parken am Objekt `zugang:garage`; die Zahlung landet dort; eine spätere
    Nachfrage derselben Buchung (auch nach Ablauf des 7-Tage-Fensters) wird beantwortet,
    ohne neuen Hold und ohne neuen Zahlungslink."""
    p = neu("2026-12-01T09:00")
    sag(p, "2026-12-01T09:00", "Wir kommen mit dem Auto.", [{"art": "parken", "wert": "Auto"}], R1)
    v = wunsch_vorgang(p)
    assert v.objekt == "zugang:garage"
    p.vorspulen(t("2026-12-01T09:30"))
    p.einliefern(eingang.nachricht(t("2026-12-01T09:30"), "team", "Team", "bezahlt", p.welt,
                                   reservierung=R1,
                                   verstanden={"fallart": "wunsch", "meldungen": [["bezahlt", "ja"]]}))
    assert wunsch_vorgang(p) is v and v.wert("bezahlt") == "ja"
    sag(p, "2026-12-09T15:12", "Wo ist die Fernbedienung?", [{"art": "parken", "wert": "Auto"}], R1)
    assert wunsch_vorgang(p) is v
    hinweise = [s for s in v.tickets if "parken_hinweis" in s]
    assert len(hinweise) == 2 and any(":nachfrage1#" in s for s in hinweise)
    assert [s for s in v.tickets if s.startswith("zentrale_planung/")] == ["zentrale_planung/stellplatz#1"]
    assert len([s for s in v.tickets if "zahlungslink" in s]) == 1
